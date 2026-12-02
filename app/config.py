from dataclasses import dataclass, asdict
from pathlib import Path
import json
import os
import tempfile

CONFIG = Path(os.environ.get("APPDATA", str(Path.home()/".config"))) / "gnss-ephemeris-sync" / "config.json"

@dataclass
class Settings:
    directory: str = str(Path.home() / "GNSS" / "Ephemeris")
    url: str = "https://igs.bkg.bund.de/root_ftp/IGS/BRDC/"
    interval: int = 30
    verify: bool = True
    automatic: bool = True
    retention_days: int = 7
    ca_path: str = ""
    proxy_mode: str = "auto"
    proxy_url: str = ""
    allow_direct: bool = False
    proxy_auth: str = "auto"
    proxy_user: str = ""

    def tls_verify(self):
        if not self.verify:
            return False
        if self.ca_path and not Path(self.ca_path).is_file():
            raise ValueError("CA certificate file does not exist")
        return self.ca_path or True

    @classmethod
    def load(cls):
        if not CONFIG.exists():
            return cls()
        return cls(**json.loads(CONFIG.read_text(encoding="utf-8")))

    def save(self):
        if not 5 <= self.interval <= 1440 or not 1 <= self.retention_days <= 365:
            raise ValueError("Invalid interval or retention")
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG.parent, delete=False) as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
            name = f.name
        try:
            Path(name).replace(CONFIG)
        finally:
            Path(name).unlink(missing_ok=True)
