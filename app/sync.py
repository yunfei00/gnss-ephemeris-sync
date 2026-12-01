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
    from app.rinex import parse
    _, parsed = parse(data)
    records = {}
    for r in parsed:
        if r["health"] == 0:
            p, t = r["prn"], r["toc"]
            records[p] = max(t, records.get(p,t))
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
            raw_data = data
            data = export_gps(data)
            records = inspect_nav(data)
            if len(fresh) < 8:
                raise ValueError(f"有效 GPS 星历不足: {len(fresh)}/8; 总记录={len(parsed)}; 最新 TOC={max(r['toc'] for r in parsed).isoformat()}; 当前 UTC={now.isoformat()}")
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
            (history / (now.strftime("%Y%m%dT%H%M%SZ") + "-" + digest[:12] + ".raw")).write_bytes(raw_data)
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
            errors.append(f"{candidate}: {type(exc).__name__}: {exc}")
            log(errors[-1])
    raise RuntimeError("; ".join(errors))
