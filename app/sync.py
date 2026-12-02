from pathlib import Path
from datetime import datetime, timezone
import gzip
import hashlib
import json
import tempfile
import re
from urllib.parse import urlsplit
from urllib.parse import unquote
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

def _sync_file(root, url, verify=True, log=print, cancel=lambda: False, client=None):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(str(root / ".sync.lock"), timeout=0):
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            owned = client is None
            client = client or TLSClient(base_url=url, verify=verify)
            try:
                task = DownloadTask(0, "source", url)
                FileDownloader(client=client).download(task, Path(tmp), cancel, lambda *a: None, lambda *a: None, lambda *a: None, log)
            finally:
                if owned:
                    client.close()
            raw = (Path(tmp)/"source").read_bytes()
            name = re.sub(r"[^A-Za-z0-9._-]", "_", unquote(urlsplit(url).path.rsplit("/",1)[-1])) or "source"
            return process_bytes(root, raw, name, url, log, cancel)

def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        staged = Path(f.name)
        f.write(data)
    try:
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)

def process_bytes(root, raw, name, source, log=print, cancel=lambda: False):
    from app.rinex import parse, valid_records, export_gps
    root = Path(root)
    now = datetime.now(timezone.utc)
    raw_digest = hashlib.sha256(raw).hexdigest()
    match = re.search(r"/BRDC/(\d{4})/(\d{3})/", urlsplit(source).path)
    if match:
        year, day = match.groups()
    else:
        year, day = now.strftime("%Y"), now.strftime("%j")
    archive = root / "raw" / year / day / name
    if not archive.exists() or archive.read_bytes() != raw:
        atomic_write(archive, raw)
    log(f"原始文件: {archive}")
    try:
        data = gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw
        _, parsed = parse(data)
        fresh = valid_records(parsed, now)
        data = export_gps(data)
        records = inspect_nav(data)
        epoch = max(records.values())
        filename = f"brdc{epoch:%j}0.{epoch:%y}n"
        processed = root / "processed" / year / day / (re.sub(r"(?i)\.gz$", "", name) + ".gps." + epoch.strftime("%y") + "n")
        atomic_write(processed, data)
        log(f"转换文件: {processed}")
        if len(fresh) < 8:
            raise ValueError(f"有效 GPS 星历不足: {len(fresh)}/8")
        latest = root / "latest"
        target = latest / "latest_gps.nav"
        digest = hashlib.sha256(data).hexdigest()
        if target.exists() and max(inspect_nav(target.read_bytes()).values()) > epoch:
            return "archived (older than latest)"
        if cancel():
            raise RuntimeError("Cancelled")
        atomic_write(latest / filename, data)
        atomic_write(target, data)
        atomic_write(latest / "manifest.json", json.dumps({"source":source,"raw_path":str(archive.relative_to(root)),"raw_mirror_path":str(archive.relative_to(root)),"processed_path":str(processed.relative_to(root)),"raw_sha256":raw_digest,"sha256":digest,"synced_at":now.isoformat(),"recent_healthy_gps":len(fresh),"latest_toc":epoch.isoformat(),"rinex_filename":filename}, indent=2).encode())
        return "updated"
    except Exception as exc:
        log(f"处理失败 {archive}: {exc}")
        raise

def reprocess(root, path, log=print):
    root, path = Path(root), Path(path)
    with FileLock(str(root / ".sync.lock"), timeout=0):
        return process_bytes(root, path.read_bytes(), path.name, str(path), log)


def sync(root, url, verify=True, log=print, cancel=lambda: False, settings=None):
    from app.providers import discover
    client = TLSClient(base_url=url, verify=verify, settings=settings, log=log)
    try:
        return _sync_candidates(root, discover(url, client), verify, log, cancel, client)
    finally:
        client.close()

def _sync_candidates(root, candidates, verify, log, cancel, client):
    errors = []
    successes = []
    for candidate in candidates:
        if cancel():
            raise RuntimeError("Cancelled")
        try:
            successes.append(_sync_file(root, candidate, verify, log, cancel, client))
        except Exception as exc:
            errors.append(f"{candidate}: {type(exc).__name__}: {exc}")
            log(errors[-1])
    if errors:
        raise RuntimeError(f"同步部分失败（成功 {len(successes)}/{len(candidates)}）: " + "; ".join(errors))
    return f"同步完成：{len(successes)}/{len(candidates)} 个文件"
