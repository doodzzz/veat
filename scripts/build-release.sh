#!/usr/bin/env bash
# Build a self-contained VEAT release bundle (run on any Linux/macOS box with Node 18+, Python 3 with pip, and curl).
#  1. builds the web UI (frontend/dist)
#  2. downloads the Python runtime pinned in packaging/python-runtime.txt into ./runtime (checksum verified) -
#     install.sh installs it into /opt/veat/python, so the appliance's own python3 version does not matter
#  3. downloads every Python dependency as wheels for that Python version (x86_64 Linux) into ./wheels -
#     one wheel per package, the installer never needs PyPI
#  4. installs the wheelhouse offline into the bundled runtime and regenerates the rule catalogue
#     (docs/RULES.md) with it (Linux x86_64 build hosts only)
#  5. writes veat-<version>.tar.gz and veat-<version>.SHA256SUMS next to this source tree
#     (override with OUT_DIR=/some/dir)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
VERSION="$(cat VERSION)"
PY="${PYTHON:-python3}"
OUT_DIR="$(mkdir -p "${OUT_DIR:-$ROOT/..}" && cd "${OUT_DIR:-$ROOT/..}" && pwd)"
NAME="veat-$VERSION"
case "$OUT_DIR/" in "$ROOT"/*) echo "OUT_DIR must be outside the source tree" >&2; exit 1 ;; esac

grep -q "__version__ = \"$VERSION\"" backend/veat/__init__.py \
  || { echo "VERSION ($VERSION) and backend/veat/__init__.py disagree" >&2; exit 1; }

echo "==> Building the UI"
(cd frontend && (npm ci --no-audit --no-fund || npm install --no-audit --no-fund) && npm run build)

lock() { sed -n "s/^$1=//p" packaging/python-runtime.txt | head -n 1; }
sha256() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
RT_VERSION="$(lock version)"; RT_FILE="$(lock file)"; RT_URL="$(lock url)"; RT_SHA="$(lock sha256)"
RT_MINOR="${RT_VERSION%.*}"                               # 3.14
[[ -n "$RT_VERSION" && -n "$RT_FILE" && -n "$RT_URL" && ${#RT_SHA} -eq 64 ]] \
  || { echo "packaging/python-runtime.txt is incomplete" >&2; exit 1; }

echo "==> Python runtime $RT_VERSION"
mkdir -p runtime
for f in runtime/*; do [[ -e "$f" && "$f" != "runtime/$RT_FILE" ]] && rm -f "$f"; done
if [[ ! -f "runtime/$RT_FILE" || "$(sha256 "runtime/$RT_FILE")" != "$RT_SHA" ]]; then
  curl -fsSL --retry 3 -o "runtime/$RT_FILE.part" "$RT_URL"
  mv "runtime/$RT_FILE.part" "runtime/$RT_FILE"
fi
[[ "$(sha256 "runtime/$RT_FILE")" == "$RT_SHA" ]] \
  || { rm -f "runtime/$RT_FILE"; echo "checksum mismatch for $RT_FILE" >&2; exit 1; }
echo "    ✔ runtime/$RT_FILE ($(du -h "runtime/$RT_FILE" | cut -f1))"

echo "==> Downloading wheels for Python $RT_MINOR"
# `pip download --python-version` evaluates environment markers against the *build* interpreter, which can drop
# version-specific dependencies. Resolve the full set for the runtime's version with uv first.
UV="$(command -v uv || true)"
if [[ -z "$UV" ]]; then
  "$PY" -m pip install -q --user uv >/dev/null 2>&1 || "$PY" -m pip install -q --break-system-packages uv >/dev/null
  UV="$("$PY" -c 'import uv, sys; sys.stdout.write(uv.find_uv_bin())')"
fi
RESOLVED="$(mktemp -d)"
rm -rf wheels && mkdir -p wheels
"$UV" pip compile -q backend/requirements.txt --python-version "$RT_MINOR" --python-platform x86_64-manylinux_2_28 \
  --no-header --no-annotate -o "$RESOLVED/requirements.txt"
"$PY" -m pip download -q -r "$RESOLVED/requirements.txt" --no-deps -d wheels --only-binary=:all: \
  --platform manylinux2014_x86_64 --platform manylinux_2_17_x86_64 --platform manylinux_2_28_x86_64 \
  --python-version "$RT_MINOR" --implementation cp --abi "cp${RT_MINOR/./}" --abi abi3 --abi none
rm -rf "$RESOLVED"
ls wheels | sed 's/^/    /'

if [[ "$(uname -s)-$(uname -m)" == "Linux-x86_64" ]]; then
  echo "==> Verifying the wheelhouse offline with the bundled runtime"
  T="$(mktemp -d)"
  tar -C "$T" -xzf "runtime/$RT_FILE"
  "$T/python/bin/python3" -m venv "$T/venv"
  if env -u HTTPS_PROXY -u https_proxy -u HTTP_PROXY -u http_proxy "$T/venv/bin/python" -m pip install -q --no-index \
       --find-links wheels -r backend/requirements.txt >"$T/log" 2>&1 \
     && PYTHONPATH="$ROOT/backend" "$T/venv/bin/python" -c 'import ssl, sqlite3, hashlib, multiprocessing
import fastapi, uvicorn, uvloop, httptools, multipart, duckdb, python_calamine, xlsxwriter, veat.app
hashlib.scrypt(b"x", salt=b"y", n=2, r=1, p=1)'; then
    echo "    ✔ python $("$T/venv/bin/python" -c 'import platform; print(platform.python_version())')"
  else
    tail -n 5 "$T/log"; echo "    ✘ the wheelhouse does not install on the bundled runtime" >&2; exit 1
  fi
  echo "==> Regenerating docs/RULES.md"
  PYTHONPATH="$ROOT/backend" "$T/venv/bin/python" scripts/gen_rules_doc.py > "$T/RULES.md"
  mv "$T/RULES.md" docs/RULES.md
  rm -rf "$T"
else
  echo "==> Not a Linux x86_64 host: wheelhouse not test-installed, docs/RULES.md not regenerated"
fi

echo "==> Packing"
STAGE="$(mktemp -d)"
mkdir -p "$STAGE/$NAME"
TAR_OWNER=()
tar --version 2>/dev/null | grep -q 'GNU tar' && TAR_OWNER=(--owner=0 --group=0 --numeric-owner)
export COPYFILE_DISABLE=1   # no AppleDouble (._*) files when built on macOS
tar -C "$ROOT" --exclude='./dist' --exclude='./.venv' --exclude='./frontend/node_modules' --exclude='./.veat-dev' \
    --exclude='*/__pycache__' --exclude='*/.pytest_cache' --exclude='*/.ruff_cache' --exclude='./.ruff_cache' \
    --exclude='./.git' --exclude='*.tsbuildinfo' --exclude='.DS_Store' -cf - . | tar -C "$STAGE/$NAME" -xf -
chmod -R u+rwX,go+rX,go-w "$STAGE/$NAME"
tar -C "$STAGE" ${TAR_OWNER[@]+"${TAR_OWNER[@]}"} -czf "$OUT_DIR/$NAME.tar.gz" "$NAME"
rm -rf "$STAGE"
(cd "$OUT_DIR" && printf '%s  %s\n' "$(sha256 "$NAME.tar.gz")" "$NAME.tar.gz" > "$NAME.SHA256SUMS")
echo "Release: $OUT_DIR/$NAME.tar.gz ($(du -h "$OUT_DIR/$NAME.tar.gz" | cut -f1))"
echo "         $OUT_DIR/$NAME.SHA256SUMS"
