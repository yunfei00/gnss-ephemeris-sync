from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit
import re
from app.tls import TLSClient
from bs4 import BeautifulSoup

BKG_ROOT = "https://igs.bkg.bund.de/root_ftp/IGS/BRDC/"

def discover(url, client, now=None):
    if url.rstrip("/") != BKG_ROOT.rstrip("/") and not re.fullmatch(re.escape(BKG_ROOT)+r"\d{4}/?",url):
        return [url]
    now = now or datetime.now(timezone.utc)
    candidates = []
    for offset in (0,1):
        day = now - timedelta(days=offset)
        directory = f"{BKG_ROOT}{day.year}/{day:%j}/"
        with client.request("GET",directory,timeout=(8,30)) as response:
            if response.status_code == 404:
                continue
            response.raise_for_status()
            for a in BeautifulSoup(response.text,"html.parser").find_all("a",href=True):
                target = urljoin(directory,a["href"])
                if not target.startswith(directory):
                    continue
                name = urlsplit(target).path.rsplit("/",1)[-1]
                if re.fullmatch(r"[A-Z0-9_-]+\.\d{2}n(?:\.gz)?",name,re.I) or re.fullmatch(r"BRDC[A-Z0-9]+_[RSU]_\d{11}_\d{2}[DHM]_[GM]N\.rnx(?:\.gz)?",name,re.I):
                    candidates.append((offset,0 if re.search(r"\.\d{2}n|_GN\.",name,re.I) else 1,target))
        if candidates:
            break
    if not candidates:
        raise ValueError("No supported GPS navigation files found in BKG daily directories")
    return list(dict.fromkeys(t for _,__,t in sorted(candidates)))
