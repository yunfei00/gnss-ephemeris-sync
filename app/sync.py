from pathlib import Path
from datetime import datetime, timezone
import gzip
import hashlib
import json
import tempfile
from filelock import FileLock
from app.downloader import FileDownloader
from app.models import DownloadTask
from app.tls import TLSClient

def inspect_nav(data):
    lines = data.decode("ascii").splitlines()
    if not lines or "RINEX VERSION / TYPE" not in lines[0] or lines[0][20:21] != "N":
        raise ValueError("Not a RINEX navigation file")
    version = float(lines[0][:9])
    if not 2 <= version < 4:
        raise ValueError("Only RINEX 2/3 supported")
    end = next(i for i, line in enumerate(lines) if "END OF HEADER" in line)
    records = {}
    i = end + 1
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        gps = version < 3 or line.startswith("G")
        count = 4 if version >= 3 and line[0] in "RS" else 8
        block = lines[i:i+count]
        if len(block) != count:
            raise ValueError("Truncated navigation record")
        i += count
        if not gps:
            continue
        fields = line[:23 if version >= 3 else 22].split()
        prn = int(fields[0].lstrip("G"))
        year, month, day, hour, minute = map(int, fields[1:6])
        if year < 100:
            year += 1900 if year >= 80 else 2000
        epoch = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
        health = float(block[6][42 if version >= 3 else 41:61 if version >= 3 else 60].replace("D", "E"))
        if health == 0:
            records[prn] = max(epoch, records.get(prn, epoch))
    if not records:
        raise ValueError("No healthy GPS records")
    return records

def _sync_file(root, url, verify=True, log=print, cancel=lambda: False):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(str(root / ".sync.lock"), timeout=0):
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            client = TLSClient(base_url=url, verify=verify)
            try:
                task = DownloadTask(0, "source", url)
                FileDownloader(client=client).download(task, Path(tmp), cancel, lambda *a: None, lambda *a: None, lambda *a: None, log)
            finally:
                client.close()
            data = (Path(tmp)/"source").read_bytes()
            if data.startswith(b"\x1f\x8b"):
                data = gzip.decompress(data)
            from app.rinex import parse, valid_records, export_gps
            _, parsed = parse(data)
            now = datetime.now(timezone.utc)
            fresh = valid_records(parsed, now)
            data = export_gps(data)
            records = inspect_nav(data)
            if len(fresh) < 8:
                raise ValueError("Fewer than eight recent healthy GPS records")
            latest = root / "latest"
            latest.mkdir(exist_ok=True)
            target = latest / "latest_gps.nav"
            digest = hashlib.sha256(data).hexdigest()
            if target.exists():
                old = target.read_bytes()
                if hashlib.sha256(old).hexdigest() == digest:
                    return "unchanged"
                if max(inspect_nav(old).values()) > max(records.values()):
                    raise ValueError("Navigation epoch regression")
            if cancel():
                raise RuntimeError("Cancelled")
            staged = Path(tmp)/"validated.nav"
            staged.write_bytes(data)
            history = root / "history"
            history.mkdir(exist_ok=True)
            (history / (now.strftime("%Y%m%dT%H%M%SZ") + "-" + digest[:12] + ".nav")).write_bytes(data)
            staged.replace(target)
            meta = {"source":url,"sha256":digest,"synced_at":now.isoformat(),"recent_healthy_gps":len(fresh),"latest_toc":max(records.values()).isoformat()}
            staged = Path(tmp)/"manifest.json"
            staged.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            staged.replace(latest/"manifest.json")
            return "updated"


def sync(root, url, verify=True, log=print, cancel=lambda: False):
    from app.providers import discover
    client = TLSClient(base_url=url, verify=verify)
    try:
        candidates = discover(url, client)
    finally:
        client.close()
    errors = []
    for candidate in candidates:
        if cancel():
            raise RuntimeError("Cancelled")
        try:
            return _sync_file(root, candidate, verify, log, cancel)
        except Exception as exc:
            errors.append(str(exc))
            log(str(exc))
    raise RuntimeError("; ".join(errors))
