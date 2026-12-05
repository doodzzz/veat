"""Administrative CLI: `veat-admin <command>` (installed by install.sh)."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

# Commands that touch the data directory run as the service account, so files they create stay
# writable for veat.service.
_SERVICE_COMMANDS = {"set-password", "info", "import", "refdata"}

_CHECK_MODULES = ("sqlite3", "ssl", "hashlib", "multiprocessing", "concurrent.futures", "duckdb", "python_calamine",
                  "xlsxwriter", "fastapi", "uvicorn", "uvloop", "httptools", "multipart", "veat.app",
                  "veat.analysis.engine", "veat.rvtools.stage")


def drop_privileges(user: str | None) -> None:
    """When started as root (e.g. `sudo veat-admin`), switch to the service account.

    Done in-process on purpose: Photon OS ships util-linux without PAM, so neither `runuser` nor
    `setpriv` exist there, and `su`/`sudo` are not guaranteed either."""
    if not user or os.geteuid() != 0:
        return
    import pwd

    try:
        pw = pwd.getpwnam(user)
    except KeyError:
        raise SystemExit(f"veat-admin: service account '{user}' does not exist") from None
    os.initgroups(user, pw.pw_gid)
    os.setgid(pw.pw_gid)
    os.setuid(pw.pw_uid)
    os.environ.update(HOME=pw.pw_dir or "/", USER=user, LOGNAME=user)
    os.umask(0o027)


def _blocked_ancestor(path: str) -> str | None:
    """First directory on the way to `path` that the current user cannot enter (None when reachable)."""
    chain = []
    cur = os.path.abspath(path)
    while True:
        chain.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    for d in reversed(chain[1:]):                      # ancestors, from / downwards
        if not os.access(d, os.X_OK):
            return d
    return None


def _link_chain(path: str) -> list[str]:
    """`path` followed by every symlink hop to the real file (a venv's bin/python links to the system python3)."""
    chain = [os.path.abspath(path)]
    while len(chain) < 40:
        try:
            target = os.readlink(chain[-1])
        except OSError:                                # not a link (or not reachable - reported by the caller)
            break
        chain.append(os.path.normpath(os.path.join(os.path.dirname(chain[-1]), target)))
    return chain


def check(run_as: str | None) -> int:
    """Verify - as the service account - everything veat.service needs: readable code, Python packages,
    configuration, TLS material and web assets, and a writable data directory.

    Output (one finding per line):  TRAVERSE <dir>  a directory the account cannot enter
                                    PROBLEM <text>  anything else
    """
    import importlib
    import pwd
    import sysconfig
    import tempfile

    drop_privileges(run_as)
    who = pwd.getpwuid(os.getuid()).pw_name
    blocked: list[str] = []
    problems: list[str] = []

    def reach(label: str, path: str, mode: int, what: str) -> bool:
        b = _blocked_ancestor(path)
        if b:
            if b not in blocked:
                blocked.append(b)
            return False
        if not os.path.exists(path):
            problems.append(f"{label}: {path} does not exist")
            return False
        if not os.access(path, mode):
            problems.append(f"{label}: '{who}' cannot {what} {path}")
            return False
        return True

    backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code_ok = reach("application code", os.path.join(backend, "veat"), os.R_OK | os.X_OK, "read")
    # veat.service starts the interpreter as this account - this process was started by root, so check every hop
    chain = _link_chain(sys.executable)
    for hop in chain:
        b = _blocked_ancestor(hop)
        if b:
            if b not in blocked:
                blocked.append(b)
            code_ok = False
            break
    else:
        if not os.access(chain[-1], os.X_OK):
            problems.append(f"python interpreter: '{who}' cannot execute {chain[-1]}")
            code_ok = False
    # the interpreter's standard library first: sysconfig itself imports from it
    pkgs_ok = reach("python standard library", os.path.dirname(os.__file__), os.R_OK | os.X_OK, "read")
    if pkgs_ok:
        try:
            purelib = sysconfig.get_paths()["purelib"]
        except Exception as exc:  # noqa: BLE001
            problems.append(f"python installation: {exc.__class__.__name__}: {exc}")
            pkgs_ok = False
        else:
            pkgs_ok = reach("python packages", purelib, os.R_OK | os.X_OK, "read")
    if code_ok and pkgs_ok:
        for mod in _CHECK_MODULES:
            try:
                importlib.import_module(mod)
            except Exception as exc:  # noqa: BLE001 - report every reason
                problems.append(f"python module {mod}: {exc.__class__.__name__}: {exc}")
        try:
            import hashlib
            hashlib.scrypt(b"x", salt=b"y", n=2, r=1, p=1)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"hashlib.scrypt unavailable (Python built without OpenSSL 1.1+): {exc}")

    cfg = None
    cfg_path = os.environ.get("VEAT_CONFIG") or "/etc/veat/veat.conf"
    if not os.environ.get("VEAT_DEV") and reach("configuration", cfg_path, os.R_OK, "read"):
        try:
            from . import config
            cfg = config.load(cfg_path)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"configuration: {exc.__class__.__name__}: {exc}")
    if cfg is not None:
        if cfg.tls_cert:
            reach("TLS certificate", cfg.tls_cert, os.R_OK, "read")
            reach("TLS private key", cfg.tls_key, os.R_OK, "read")
        reach("web UI", os.path.join(cfg.static_dir, "index.html"), os.R_OK, "read")
        for label, d in (("data directory", cfg.data_dir), ("projects directory", cfg.projects_dir),
                         ("temporary directory", cfg.tmp_dir)):
            d = str(d)
            if not _blocked_ancestor(d) and not os.path.exists(d):
                try:
                    os.makedirs(d, exist_ok=True)      # the service creates missing directories the same way
                except OSError as exc:
                    problems.append(f"{label}: '{who}' cannot create {d} ({exc.strerror})")
                    continue
            if not reach(label, d, os.R_OK | os.W_OK | os.X_OK, "write to"):
                continue
            try:
                with tempfile.NamedTemporaryFile(dir=d, prefix=".veat-check-"):
                    pass
            except OSError as exc:
                problems.append(f"{label}: '{who}' cannot create files in {d} ({exc.strerror})")
        if not blocked and not problems:
            try:
                import duckdb

                from . import meta
                meta.get_setting("mode")                # opens / creates the metadata database
                with tempfile.TemporaryDirectory(dir=str(cfg.tmp_dir)) as t:
                    duckdb.connect(os.path.join(t, "check.duckdb")).execute("SELECT 1").fetchone()
            except Exception as exc:  # noqa: BLE001
                problems.append(f"database: {exc.__class__.__name__}: {exc}")

    for d in blocked:
        print(f"TRAVERSE {d}")
    for msg in problems:
        print(f"PROBLEM {msg}")
    if blocked or problems:
        return 1
    print(f"OK - '{who}' can read the application and write its data")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="veat-admin", description="VEAT administration")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("set-password", help="Set or reset the administrator password")
    sp.add_argument("--password", help="the new password (prompted when omitted)")
    sp.add_argument("--password-stdin", action="store_true", help="read the password from the first line of stdin")
    sub.add_parser("info", help="Show the effective configuration")
    sub.add_parser("check", help="Verify that the service account can read the application and write its data")
    im = sub.add_parser("import", help="Import RVTools exports into a project (stop the service first)")
    im.add_argument("project", help="project name (created when missing)")
    im.add_argument("files", nargs="+")
    rd = sub.add_parser("refdata", help="Show the active reference pack, or install one from a JSON file")
    rd.add_argument("file", nargs="?")
    args = p.parse_args(argv)

    run_as = os.environ.get("VEAT_RUN_AS")
    if args.cmd == "check":
        try:
            return check(run_as)
        except Exception as exc:  # noqa: BLE001 - the installer parses this output; never end in a traceback
            print(f"PROBLEM unexpected error: {exc.__class__.__name__}: {exc}")
            return 1
    if args.cmd in _SERVICE_COMMANDS:
        drop_privileges(run_as)
    try:
        from . import __version__, auth, meta
        from .config import get_config
        cfg = get_config()
    except ImportError as exc:
        print(f"veat-admin: {exc}\nveat-admin: run 'veat-admin check' to see what the service account cannot access",
              file=sys.stderr)
        return 2
    except PermissionError as exc:
        print(f"veat-admin: {exc} (run with sudo)", file=sys.stderr)
        return 2

    if args.cmd == "set-password":
        pw = args.password
        if args.password_stdin:
            pw = sys.stdin.readline().rstrip("\n")
        if not pw:
            pw = getpass.getpass("New administrator password: ")
            if pw != getpass.getpass("Repeat password: "):
                print("Passwords do not match", file=sys.stderr)
                return 1
        try:
            auth.set_password(pw)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        print("Administrator password updated (existing sessions were signed out)")
    elif args.cmd == "info":
        from .analysis import refdata
        print(json.dumps({
            "version": __version__, "config": cfg.path or "(development defaults)", "port": cfg.port,
            "httpRedirectPort": cfg.http_redirect_port, "tls": bool(cfg.tls_cert), "dataDir": str(cfg.data_dir),
            "staticDir": str(cfg.static_dir), "mode": meta.get_setting("mode", cfg.mode),
            "passwordSet": auth.password_is_set(), "projects": len(meta.list_projects()),
            "refdata": refdata.load()["version"],
        }, indent=2))
    elif args.cmd == "import":
        return _import(args.project, args.files)
    elif args.cmd == "refdata":
        from pathlib import Path

        from .analysis import refdata
        if args.file:
            try:
                pack = refdata.install(Path(args.file).read_bytes())
            except (OSError, refdata.RefPackError) as exc:
                print(f"veat-admin: {exc}", file=sys.stderr)
                return 1
            print(f"Reference pack {pack['version']} installed; projects are re-analysed when next opened.")
        else:
            print(json.dumps(refdata.info(), indent=2))
    return 0


def _import(project_name: str, files: list[str]) -> int:
    from pathlib import Path

    import duckdb

    from . import meta, store
    from .analysis import engine
    from .rvtools import importer

    project = next((p for p in meta.list_projects() if p["name"] == project_name), None)
    if project is None:
        project = meta.create_project(project_name, "", "", {})
    for file in files:
        try:
            with store.writer(project["id"]) as cur:
                result = importer.import_file(cur, Path(file), Path(file).name)
                stats = engine.analyze(cur, project["settings"])
        except duckdb.IOException:
            print("veat-admin: the project database is in use by the running service. Import through the web UI, "
                  "or stop the service first (systemctl stop veat).", file=sys.stderr)
            return 1
        except (OSError, importer.ImportError_) as exc:
            print(f"veat-admin: {file}: {exc}", file=sys.stderr)
            return 1
        meta.update_project(project["id"], stats=stats)
        print(f"{file}: {result.vcenter}, {sum(result.tabs.values())} rows in {result.seconds}s; "
              f"analysis {stats['analysis_seconds']}s, {stats['vcf_blockers']} VCF blockers")
    store.close_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
