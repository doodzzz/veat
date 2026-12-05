"""Configuration loading: the INI file written by install.sh, development mode and environment overrides."""

from __future__ import annotations

from veat import config

INI = """
[server]
port = 9443
http_redirect_port = 8080
tls_cert = /etc/veat/tls/veat.crt
tls_key = /etc/veat/tls/veat.key
[security]
session_hours = 4
[limits]
max_upload_mb = 256
[reference]
mode = online
"""


def test_explicit_file_is_read(tmp_path, monkeypatch):
    f = tmp_path / "veat.conf"
    f.write_text(INI)
    monkeypatch.delenv("VEAT_MODE", raising=False)
    cfg = config.load(str(f))
    assert (cfg.port, cfg.http_redirect_port, cfg.session_hours, cfg.max_upload_mb, cfg.mode) == (9443, 8080, 4, 256, "online")
    assert cfg.tls_key == "/etc/veat/tls/veat.key" and cfg.path == str(f)


def test_dev_mode_ignores_installed_file(tmp_path, monkeypatch):
    f = tmp_path / "veat.conf"
    f.write_text(INI)
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", str(f))
    monkeypatch.delenv("VEAT_CONFIG", raising=False)
    monkeypatch.setenv("VEAT_DEV", "1")
    cfg = config.load()
    assert cfg.dev and cfg.port == 8443 and cfg.path == "" and cfg.tls_cert == ""
    monkeypatch.setenv("VEAT_DEV", "0")
    assert config.load().port == 9443


def test_environment_overrides(tmp_path, monkeypatch):
    f = tmp_path / "veat.conf"
    f.write_text(INI)
    monkeypatch.setenv("VEAT_PORT", "10443")
    monkeypatch.setenv("VEAT_DATA_DIR", str(tmp_path / "data"))
    cfg = config.load(str(f))
    assert cfg.port == 10443 and cfg.data_dir == tmp_path / "data" and cfg.projects_dir == tmp_path / "data" / "projects"
