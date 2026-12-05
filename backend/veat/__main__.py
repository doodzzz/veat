"""`python -m veat` - run the VEAT server (TLS when certificates are configured)."""

from __future__ import annotations

import logging
import os
import sys

import uvicorn


def main() -> None:
    from .config import get_config
    cfg = get_config()
    logging.basicConfig(level=getattr(logging, cfg.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    kwargs: dict = {"host": cfg.host, "port": cfg.port, "log_level": cfg.log_level, "proxy_headers": False,
                    "timeout_keep_alive": 30, "access_log": False,
                    "workers": 1}  # one process owns the DuckDB files; concurrency comes from the thread pool
    if cfg.tls_cert and cfg.tls_key and os.path.exists(cfg.tls_cert) and os.path.exists(cfg.tls_key):
        kwargs.update(ssl_certfile=cfg.tls_cert, ssl_keyfile=cfg.tls_key)
    elif not cfg.dev:
        print("WARNING: TLS certificate not found - serving plain HTTP", file=sys.stderr)
    if cfg.http_redirect_port:
        _start_redirector(cfg.host, cfg.http_redirect_port, cfg.port)
    uvicorn.run("veat.app:app", **kwargs)


def _start_redirector(host: str, port: int, https_port: int) -> None:
    """Tiny HTTP -> HTTPS redirector on a background thread."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hostname = (self.headers.get("Host") or "").split(":")[0] or "localhost"
            target = f"https://{hostname}" + ("" if https_port == 443 else f":{https_port}") + self.path
            self.send_response(301)
            self.send_header("Location", target)
            self.end_headers()

        do_HEAD = do_GET

        def log_message(self, *args):
            pass

    try:
        srv = ThreadingHTTPServer((host, port), Handler)
    except OSError as exc:
        print(f"HTTP redirector disabled: {exc}", file=sys.stderr)
        return
    threading.Thread(target=srv.serve_forever, daemon=True, name="http-redirect").start()


if __name__ == "__main__":
    main()
