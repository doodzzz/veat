"""Runtime configuration: INI file (/etc/veat/veat.conf) with environment overrides.

Without a configuration file VEAT runs in development mode: plain HTTP on port 8443,
data in <repo>/.veat-dev and the UI from <repo>/frontend/dist.
"""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_CONFIG_PATH = "/etc/veat/veat.conf"
PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]


@dataclass(frozen=True)
class Config:
    host: str = "0.0.0.0"
    port: int = 443
    tls_cert: str = ""
    tls_key: str = ""
    http_redirect_port: int = 0
    log_level: str = "info"
    data_dir: Path = Path("/var/lib/veat")
    static_dir: Path = Path("/opt/veat/current/frontend/dist")
    session_hours: int = 12
    max_upload_mb: int = 1024
    duckdb_threads: int = 0
    duckdb_memory: str = ""
    mode: str = "offline"
    dev: bool = False
    path: str = ""

    @property
    def ui_dir(self) -> Path:
        return self.static_dir

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @property
    def meta_db(self) -> Path:
        return self.data_dir / "veat.db"

    @property
    def refpack_path(self) -> Path:
        """Active reference pack: an imported pack overrides the bundled baseline."""
        custom = self.data_dir / "refpack.json"
        return custom if custom.exists() else PACKAGE_DIR / "data" / "refpack.json"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.projects_dir, self.tmp_dir):
            d.mkdir(parents=True, exist_ok=True)


def load(path: str | None = None) -> Config:
    explicit = path or os.environ.get("VEAT_CONFIG")
    path = explicit or DEFAULT_CONFIG_PATH
    cp = configparser.ConfigParser()
    # VEAT_DEV=1 ignores the installed /etc/veat/veat.conf (unless VEAT_CONFIG names a file on purpose), so tests
    # and a development server on an appliance never pick up the production settings.
    exists = os.path.exists(path) and (bool(explicit) or os.environ.get("VEAT_DEV") != "1")
    if exists and not cp.read(path):
        # ConfigParser silently skips unreadable files - never fall back to defaults in that case
        raise PermissionError(f"cannot read {path}")
    dev = os.environ.get("VEAT_DEV") == "1" or not exists

    def g(section: str, key: str, default: str) -> str:
        return cp.get(section, key, fallback=default) if exists else default

    data = Path(os.environ.get("VEAT_DATA", str(REPO_ROOT / ".veat-dev"))) if dev else Path("/var/lib/veat")
    static = REPO_ROOT / "frontend" / "dist" if dev else Path("/opt/veat/current/frontend/dist")
    cfg = Config(
        host=g("server", "host", "127.0.0.1" if dev else "0.0.0.0"),
        port=int(g("server", "port", "8443" if dev else "443")),
        tls_cert=g("server", "tls_cert", ""),
        tls_key=g("server", "tls_key", ""),
        http_redirect_port=int(g("server", "http_redirect_port", "0")),
        log_level=g("server", "log_level", "info"),
        data_dir=Path(g("paths", "data_dir", str(data))),
        static_dir=Path(g("paths", "static_dir", str(static))),
        session_hours=int(g("security", "session_hours", "12")),
        max_upload_mb=int(g("limits", "max_upload_mb", "1024")),
        duckdb_threads=int(g("limits", "duckdb_threads", "0")),
        duckdb_memory=g("limits", "duckdb_memory", ""),
        mode=g("reference", "mode", "offline"),
        dev=dev,
        path=path if exists else "",
    )
    # environment overrides (development, tests)
    overrides = {k: os.environ[f"VEAT_{k.upper()}"] for k in ("data_dir", "static_dir", "port", "host", "mode")
                 if os.environ.get(f"VEAT_{k.upper()}")}
    if overrides:
        from dataclasses import replace
        cast = {"data_dir": Path, "static_dir": Path, "port": int, "host": str, "mode": str}
        cfg = replace(cfg, **{k: cast[k](v) for k, v in overrides.items()})
    return cfg


@lru_cache(maxsize=1)
def get_config() -> Config:
    cfg = load()
    cfg.ensure_dirs()
    return cfg
