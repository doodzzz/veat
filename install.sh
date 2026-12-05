#!/usr/bin/env bash
# =====================================================================================
#  VEAT installer for VMware Photon OS (5.x recommended, 4.x supported)
#
#  Installs every prerequisite automatically:
#    * OS packages through tdnf (openssl, tar, iptables, curl, ...)
#    * its own Python runtime (version pinned in packaging/python-runtime.txt) into /opt/veat/python,
#      from ./runtime in the bundle - the system python3 is not used, whatever its version
#    * Python dependencies from the bundled offline wheelhouse (./wheels), built for that runtime
#    * a dedicated 'veat' service account, systemd unit, self-signed TLS certificate,
#      firewall rules and the administrator password
#
#  Usage:  sudo ./install.sh [options]
#     --port N               HTTPS port (default 443)
#     --http-port N          HTTP->HTTPS redirect port (default 80, 0 disables)
#     --admin-password PW    administrator password (prompted / generated when omitted)
#     --hostname NAME        extra DNS name for the TLS certificate
#     --mode online|offline  reference-data mode of the application (default offline)
#     --offline              never try to reach package repositories or PyPI
#     --no-firewall          do not touch iptables
#     --upgrade              upgrade an existing installation (keeps config, data, password)
#     -y | --yes             non interactive
# =====================================================================================
set -euo pipefail
# Photon OS login shells run with umask 027: without this, everything created below /opt/veat would be
# unreadable for the unprivileged service account.
umask 022

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_VERSION="$(cat "$SRC_DIR/VERSION" 2>/dev/null || echo 0.0.0)"
PREFIX=/opt/veat
ETC=/etc/veat
DATA=/var/lib/veat
SVC_USER=veat
PORT=443
HTTP_PORT=80
ADMIN_PW="${VEAT_ADMIN_PASSWORD:-}"
EXTRA_NAME=""
APP_MODE=offline
OFFLINE=0
FIREWALL=1
UPGRADE=0
ASSUME_YES=0
MIN_PW_LEN=10

c_ok=$'\e[32m'; c_warn=$'\e[33m'; c_err=$'\e[31m'; c_dim=$'\e[2m'; c_b=$'\e[1m'; c_0=$'\e[0m'
step() { echo "${c_b}==>${c_0} $*"; }
ok()   { echo "    ${c_ok}✔${c_0} $*"; }
warn() { echo "    ${c_warn}!${c_0} $*"; }
die()  { echo "${c_err}✘ $*${c_0}" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --http-port) HTTP_PORT="$2"; shift 2 ;;
    --admin-password) ADMIN_PW="$2"; shift 2 ;;
    --hostname) EXTRA_NAME="$2"; shift 2 ;;
    --mode) APP_MODE="$2"; shift 2 ;;
    --offline) OFFLINE=1; shift ;;
    --no-firewall) FIREWALL=0; shift ;;
    --upgrade) UPGRADE=1; shift ;;
    -y|--yes) ASSUME_YES=1; shift ;;
    -h|--help) sed -n '2,23p' "$0"; exit 0 ;;
    *) die "Unknown option: $1 (see --help)" ;;
  esac
done

[[ $EUID -eq 0 ]] || die "Run as root (sudo ./install.sh)"
[[ "$PORT" =~ ^[0-9]+$ && "$HTTP_PORT" =~ ^[0-9]+$ ]] || die "--port / --http-port must be numbers"
[[ "$APP_MODE" == "online" || "$APP_MODE" == "offline" ]] || die "--mode must be online or offline"
[[ -d "$SRC_DIR/backend/veat" ]] || die "Run install.sh from the extracted VEAT directory"
[[ -f "$SRC_DIR/frontend/dist/index.html" ]] || die "frontend/dist is missing - use a release bundle or run scripts/build-release.sh"
RT_LOCK="$SRC_DIR/packaging/python-runtime.txt"
[[ -f "$RT_LOCK" ]] || die "packaging/python-runtime.txt is missing - use a release bundle"
rt() { sed -n "s/^$1=//p" "$RT_LOCK" | head -n 1; }
RT_VERSION="$(rt version)"; RT_FILE="$(rt file)"; RT_URL="$(rt url)"; RT_SHA="$(rt sha256)"
[[ -n "$RT_VERSION" && -n "$RT_FILE" && ${#RT_SHA} -eq 64 ]] || die "packaging/python-runtime.txt is incomplete"
RT_TGZ="$SRC_DIR/runtime/$RT_FILE"
if [[ ! -f "$RT_TGZ" && $OFFLINE -eq 1 && "$(cat "$PREFIX/python/.veat-runtime" 2>/dev/null)" != "$RT_SHA" ]]; then
  die "runtime/$RT_FILE is missing - an offline install needs the release bundle, which carries Python $RT_VERSION"
fi
if [[ -n "$ADMIN_PW" && ${#ADMIN_PW} -lt $MIN_PW_LEN ]]; then
  die "--admin-password must be at least $MIN_PW_LEN characters"
fi
if [[ -f "$ETC/veat.conf" && $UPGRADE -eq 0 ]]; then
  warn "An existing installation was found - switching to upgrade mode (config and data are kept)"
  UPGRADE=1
fi

echo
echo "${c_b}VEAT ${APP_VERSION} installer${c_0}"
echo "${c_dim}----------------------------------------------------------------${c_0}"

# -------------------------------------------------------------------------------- OS checks
step "Checking the operating system"
OS_ID="$(. /etc/os-release 2>/dev/null; echo "${ID:-}")"
OS_VER="$(. /etc/os-release 2>/dev/null; echo "${VERSION_ID:-?}")"
OS_NAME="$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown}")"
if [[ "$OS_ID" == "photon" ]]; then
  ok "VMware Photon OS $OS_VER detected"
else
  warn "This installer targets VMware Photon OS; detected '$OS_NAME'. Continuing anyway."
fi
ARCH="$(uname -m)"
[[ "$ARCH" == "x86_64" ]] || die "VEAT's Python runtime and wheels are built for x86_64 (this host is $ARCH)"

# -------------------------------------------------------------------------------- OS packages
step "Installing OS prerequisites"
PKGS=(openssl tar gzip coreutils shadow iptables curl util-linux ca-certificates iproute2)
host_ipv4s() {   # global IPv4 addresses, one per line, first = primary
  local out=""
  out="$(ip -o -4 addr show scope global 2>/dev/null | grep -ao 'inet [0-9.]*' | cut -d' ' -f2)" || true
  if [[ -z "$out" ]]; then
    local a
    for a in $(hostname -I 2>/dev/null || true); do
      [[ "$a" =~ ^[0-9]+(\.[0-9]+){3}$ && "$a" != 127.* ]] && out="$out$a"$'\n'
    done
  fi
  printf '%s\n' "$out" | grep -v '^$' || true
}
pkg_installed() {
  if command -v rpm >/dev/null 2>&1; then rpm -q "$1" >/dev/null 2>&1
  else $PM list installed "$1" 2>/dev/null | grep -q "^$1\."; fi
}
have_pm=0
if command -v tdnf >/dev/null 2>&1; then PM=tdnf; have_pm=1
elif command -v dnf >/dev/null 2>&1; then PM=dnf; have_pm=1
elif command -v apt-get >/dev/null 2>&1; then PM=apt-get; have_pm=1
fi
if [[ $have_pm -eq 1 && $OFFLINE -eq 0 ]]; then
  if [[ "$PM" == "apt-get" ]]; then
    apt-get update -qq || true
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssl tar gzip iptables curl ca-certificates >/dev/null \
      || warn "some packages could not be installed"
  else
    for p in "${PKGS[@]}"; do
      if pkg_installed "$p"; then continue; fi
      if $PM install -y -q "$p" >/dev/null 2>&1; then ok "installed $p"; else
        case "$p" in
          openssl|tar|gzip|coreutils|shadow) warn "could not install required package $p" ;;
          *) echo "    ${c_dim}- optional package $p not available${c_0}" ;;
        esac
      fi
    done
  fi
else
  warn "package manager unavailable or --offline given - relying on packages already installed"
fi
for bin in openssl tar gzip sha256sum useradd groupadd usermod; do
  case "$bin" in *add|usermod) rpm=shadow ;; sha256sum) rpm=coreutils ;; *) rpm="$bin" ;; esac
  command -v "$bin" >/dev/null 2>&1 || die "'$bin' is required but not installed (tdnf install -y $rpm)"
done
ok "required tools present (the system python3 is not needed)"

# -------------------------------------------------------------------------------- account + layout
step "Creating service account and directories"
# Photon OS does not create a user-private group with useradd, so the group is created explicitly.
if ! getent group "$SVC_USER" >/dev/null 2>&1; then
  groupadd --system "$SVC_USER"
  ok "group '$SVC_USER' created"
fi
if ! id "$SVC_USER" >/dev/null 2>&1; then
  useradd --system --gid "$SVC_USER" --home-dir "$DATA" --shell /sbin/nologin --comment "VEAT service" "$SVC_USER"
  ok "user '$SVC_USER' created"
else
  # repairs an account created by the 1.0.0 installer, which left it in the default 'users' group
  if [[ "$(id -gn "$SVC_USER")" != "$SVC_USER" ]]; then
    usermod --gid "$SVC_USER" "$SVC_USER"
    ok "user '$SVC_USER' exists - primary group set to '$SVC_USER'"
  else
    ok "user '$SVC_USER' exists"
  fi
fi
# explicit owner + mode on every directory (never rely on the caller's umask or on `install -m`)
mkdir -p "$DATA/projects" "$DATA/tmp" "$ETC/tls" "$PREFIX/releases"
chown "$SVC_USER:$SVC_USER" "$DATA" "$DATA/projects" "$DATA/tmp"
chmod 0750 "$DATA" "$DATA/projects" "$DATA/tmp"
chown root:"$SVC_USER" "$ETC" "$ETC/tls"
chmod 0750 "$ETC" "$ETC/tls"
chown root:root "$PREFIX" "$PREFIX/releases"
chmod 0755 "$PREFIX" "$PREFIX/releases"
ok "data: $DATA   config: $ETC   application: $PREFIX"
FREE_KB=""
read -r _ _ _ FREE_KB _ < <(df -Pk "$DATA" 2>/dev/null | tail -n 1) || true
FREE_GB=-1
[[ "$FREE_KB" =~ ^[0-9]+$ ]] && FREE_GB=$(( FREE_KB / 1024 / 1024 ))
if [[ $FREE_GB -ge 0 && $FREE_GB -lt 5 ]]; then
  warn "only ${FREE_GB} GB free in $DATA - large RVTools exports need a few hundred MB each while importing"
elif [[ $FREE_GB -ge 0 ]]; then
  ok "${FREE_GB} GB free for project data"
fi

# Remove what the 1.0.0 installer left behind (different layout: veat.env, cert.pem, /usr/local/bin/veat).
if [[ -f "$ETC/veat.env" || -L /usr/local/bin/veat || -f /usr/local/bin/veat ]]; then
  [[ -f "$ETC/veat.env" ]] && mv -f "$ETC/veat.env" "$ETC/veat.env.1.0.0"
  [[ -s "$ETC/tls/cert.pem" && ! -e "$ETC/tls/veat.crt" ]] && mv "$ETC/tls/cert.pem" "$ETC/tls/veat.crt"
  [[ -s "$ETC/tls/key.pem" && ! -e "$ETC/tls/veat.key" ]] && mv "$ETC/tls/key.pem" "$ETC/tls/veat.key"
  rm -f /usr/local/bin/veat
  [[ -d "$PREFIX/venv" ]] && rm -rf "$PREFIX/venv"
  ok "cleaned up files from the 1.0.0 installer"
fi

# -------------------------------------------------------------------------------- application files
step "Installing application files"
REL="$PREFIX/releases/$APP_VERSION"
rm -rf "$REL.new"
mkdir -p "$REL.new"
tar -C "$SRC_DIR" --exclude='./wheels' --exclude='./runtime' --exclude='./.venv' --exclude='./frontend/node_modules' \
    --exclude='./.veat-dev' --exclude='./dist' --exclude='./examples' --exclude='*/__pycache__' \
    --exclude='*/.pytest_cache' --exclude='*/.ruff_cache' -cf - . | tar -C "$REL.new" -xf -
rm -rf "$REL"
mv "$REL.new" "$REL"
# the bundle may have been copied with a restrictive umask (scp/tar as root on Photon): the service account
# must be able to read the code and the web UI
chown -R root:root "$REL"
chmod -R u+rwX,go+rX,go-w "$REL"
ln -sfn "$REL" "$PREFIX/current"
ok "release $APP_VERSION -> $PREFIX/current"
for old in $(ls -1dt "$PREFIX"/releases/*/ 2>/dev/null | tail -n +4); do
  [[ "${old%/}" == "$REL" ]] || rm -rf "$old"
done

# -------------------------------------------------------------------------------- python runtime
step "Installing Python $RT_VERSION (bundled runtime) and the dependencies"
PYHOME="$PREFIX/python"
VENV="$PREFIX/venv"
PY="$PYHOME/bin/python3"
if [[ "$(cat "$PYHOME/.veat-runtime" 2>/dev/null)" != "$RT_SHA" ]] || ! "$PY" -c 'import sys' >/dev/null 2>&1; then
  RT_TMP=""
  if [[ ! -f "$RT_TGZ" ]]; then
    # a tree without runtime/ (e.g. a source checkout): fetch the pinned build - the checksum below still applies
    RT_TMP="$(mktemp /tmp/veat-python.XXXXXX)"
    curl -fsSL --retry 3 -o "$RT_TMP" "$RT_URL" || { rm -f "$RT_TMP"; die "could not download Python $RT_VERSION ($RT_URL)"; }
    RT_TGZ="$RT_TMP"
    ok "downloaded Python $RT_VERSION"
  fi
  [[ "$(sha256sum "$RT_TGZ" | cut -d' ' -f1)" == "$RT_SHA" ]] \
    || { [[ -n "$RT_TMP" ]] && rm -f "$RT_TMP"; die "checksum mismatch for $RT_FILE - the bundle is damaged"; }
  rm -rf "$PYHOME.new" "$PYHOME.old"
  mkdir -p "$PYHOME.new"
  tar -C "$PYHOME.new" --strip-components=1 --no-same-owner -xzf "$RT_TGZ" || die "could not unpack $RT_FILE"
  [[ -n "$RT_TMP" ]] && rm -f "$RT_TMP"
  "$PYHOME.new/bin/python3" -c 'import ssl, sqlite3, hashlib, venv, ensurepip' >/dev/null 2>&1 \
    || die "the bundled Python $RT_VERSION does not run on this host (it needs x86_64 with glibc 2.17 or later)"
  systemctl stop veat >/dev/null 2>&1 || true   # an upgrade: the running service still uses the old interpreter
  [[ -d "$PYHOME" ]] && mv "$PYHOME" "$PYHOME.old"
  mv "$PYHOME.new" "$PYHOME"
  rm -rf "$PYHOME.old" "$VENV"
  printf '%s\n' "$RT_SHA" > "$PYHOME/.veat-runtime"
  ok "Python $RT_VERSION installed in $PYHOME"
else
  ok "Python $RT_VERSION already installed in $PYHOME"
fi
chown -R root:root "$PYHOME"
chmod -R u+rwX,go+rX,go-w "$PYHOME"
# the virtualenv must belong to this runtime (1.0.1 and earlier built it from the system python3)
if ! grep -qx "home = $PYHOME/bin" "$VENV/pyvenv.cfg" 2>/dev/null || ! "$VENV/bin/python" -c 'import sys' >/dev/null 2>&1; then
  rm -rf "$VENV"
  "$PY" -m venv "$VENV" || die "could not create the virtualenv in $VENV"
  ok "virtualenv created"
fi
WHEELS="$SRC_DIR/wheels"
REQ="$REL/backend/requirements.txt"
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INPUT=1
PIPLOG="$(mktemp /tmp/veat-pip.XXXXXX)"
if [[ -d "$WHEELS" ]] && "$VENV/bin/python" -m pip install -q --no-index --find-links "$WHEELS" -r "$REQ" >"$PIPLOG" 2>&1; then
  ok "dependencies installed from the offline wheelhouse"
  rm -f "$PIPLOG"
elif [[ $OFFLINE -eq 0 ]]; then
  warn "the bundled wheels are incomplete - downloading the missing packages from PyPI"
  if "$VENV/bin/python" -m pip install -q ${WHEELS:+--find-links "$WHEELS"} -r "$REQ" >>"$PIPLOG" 2>&1; then
    ok "dependencies installed (bundled wheels + PyPI)"
    rm -f "$PIPLOG"
  else
    tail -n 15 "$PIPLOG" | sed 's/^/      /'
    die "dependency installation failed - check PyPI access or use the release bundle (log: $PIPLOG)"
  fi
else
  tail -n 15 "$PIPLOG" | sed 's/^/      /'
  die "dependencies could not be installed offline - use the release bundle, its wheels/ match Python $RT_VERSION (log: $PIPLOG)"
fi
# also repairs a virtualenv left behind by an earlier run under umask 027
chown -R root:root "$VENV"
chmod -R u+rwX,go+rX,go-w "$VENV"
PYTHONPATH="$REL/backend" "$VENV/bin/python" -c "import sqlite3, ssl, hashlib, multiprocessing
import duckdb, python_calamine, xlsxwriter, fastapi, uvicorn, veat.app" \
  || die "import check failed (see the error above)"
ok "import check passed"

# -------------------------------------------------------------------------------- configuration
step "Writing configuration"
if [[ ! -f "$ETC/veat.conf" ]]; then
  sed -e "s#@PORT@#$PORT#" -e "s#@HTTP_PORT@#$HTTP_PORT#" -e "s#@MODE@#$APP_MODE#" \
      "$REL/packaging/veat.conf.template" > "$ETC/veat.conf"
  ok "created $ETC/veat.conf"
else
  PORT="$(sed -n 's/^port *= *//p' "$ETC/veat.conf" | head -1)"; PORT="${PORT:-443}"
  HTTP_PORT="$(sed -n 's/^http_redirect_port *= *//p' "$ETC/veat.conf" | head -1)"; HTTP_PORT="${HTTP_PORT:-0}"
  sed -i "s#^static_dir *=.*#static_dir = $PREFIX/current/frontend/dist#" "$ETC/veat.conf"
  ok "kept existing $ETC/veat.conf (port $PORT)"
fi
chown root:"$SVC_USER" "$ETC/veat.conf"; chmod 0640 "$ETC/veat.conf"

if [[ ! -s "$ETC/tls/veat.crt" || ! -s "$ETC/tls/veat.key" ]]; then
  HN="$(hostname -f 2>/dev/null || hostname)"
  SANS=("DNS:$HN" "DNS:$(hostname -s 2>/dev/null || hostname)" "DNS:localhost" "IP:127.0.0.1")
  [[ -n "$EXTRA_NAME" ]] && SANS+=("DNS:$EXTRA_NAME")
  for ip in $(host_ipv4s); do SANS+=("IP:$ip"); done
  SAN=""
  for e in "${SANS[@]}"; do
    [[ "$e" == *: || ",$SAN," == *",$e,"* ]] && continue
    SAN="${SAN:+$SAN,}$e"
  done
  openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 825 \
    -keyout "$ETC/tls/veat.key" -out "$ETC/tls/veat.crt" \
    -subj "/CN=$HN/O=VEAT" -addext "subjectAltName=$SAN" -addext "extendedKeyUsage=serverAuth" >/dev/null 2>&1 \
    || openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 825 -keyout "$ETC/tls/veat.key" \
         -out "$ETC/tls/veat.crt" -subj "/CN=$HN/O=VEAT" >/dev/null 2>&1 \
    || true
  if [[ ! -s "$ETC/tls/veat.crt" || ! -s "$ETC/tls/veat.key" ]]; then
    rm -f "$ETC/tls/veat.crt" "$ETC/tls/veat.key"
    die "openssl could not create the TLS certificate (try: tdnf install -y openssl)"
  fi
  ok "self-signed TLS certificate created ($SAN)"
else
  ok "keeping existing TLS certificate"
fi
chown root:"$SVC_USER" "$ETC/tls/veat.key" "$ETC/tls/veat.crt"
chmod 0640 "$ETC/tls/veat.key"; chmod 0644 "$ETC/tls/veat.crt"

# -------------------------------------------------------------------------------- admin CLI wrapper
mkdir -p /usr/local/bin
cat > /usr/local/bin/veat-admin <<EOF
#!/usr/bin/env bash
# VEAT administration CLI (set-password, info, check, import, refdata).
# Run with sudo: commands that touch /var/lib/veat switch to the '$SVC_USER' account themselves.
# 'veat-admin check' verifies what that account can read and write.
export VEAT_CONFIG=$ETC/veat.conf VEAT_RUN_AS=$SVC_USER PYTHONPATH=$PREFIX/current/backend PYTHONDONTWRITEBYTECODE=1
exec $VENV/bin/python -m veat.cli "\$@"
EOF
chmod 0755 /usr/local/bin/veat-admin
# Photon adds /usr/local/bin to PATH only when it existed at login - /usr/sbin is always on root's PATH
if [[ ! -e /usr/sbin/veat-admin || -L /usr/sbin/veat-admin ]]; then
  ln -sfn /usr/local/bin/veat-admin /usr/sbin/veat-admin
fi
ok "installed veat-admin (/usr/local/bin, /usr/sbin)"

# -------------------------------------------------------------------------------- systemd
step "Configuring the systemd service"
UNIT=/etc/systemd/system/veat.service
cp "$REL/packaging/veat.service" "$UNIT"
chmod 0644 "$UNIT"
systemctl daemon-reload
systemctl enable veat >/dev/null 2>&1 || die "systemctl enable veat failed (systemctl status veat)"
ok "veat.service enabled"

# -------------------------------------------------------------------------------- service account access
# Everything above ran as root. veat.service runs as '$SVC_USER': verify - as that account - that it can
# read the application and write its data before anything depends on it.
step "Checking access for the service account"
chown -R "$SVC_USER:$SVC_USER" "$DATA" 2>/dev/null || true
CHECK_OUT=""
for _ in 1 2 3 4 5 6 7 8; do
  if CHECK_OUT="$(/usr/local/bin/veat-admin check 2>&1)"; then break; fi
  FIXED=0
  while read -r kind dir; do
    [[ "$kind" == "TRAVERSE" && -d "$dir" ]] || continue
    case "$dir" in
      /root|/root/*|/home/*)
        die "the '$SVC_USER' account cannot enter $dir - VEAT, its data and the python3 interpreter must not live under /root or /home" ;;
    esac
    chmod o+x "$dir"
    ok "allowed '$SVC_USER' to pass through $dir (chmod o+x) to reach its files"
    FIXED=1
  done <<< "$CHECK_OUT"
  [[ $FIXED -eq 1 ]] || break
done
if ! /usr/local/bin/veat-admin check >/dev/null 2>&1; then
  printf '%s\n' "$CHECK_OUT" | sed 's/^/      /'
  die "the '$SVC_USER' service account cannot access everything it needs (see above; re-check with: veat-admin check)"
fi
ok "'$SVC_USER' can read the application and write to $DATA"

# -------------------------------------------------------------------------------- administrator
step "Administrator password"
INFO="$(/usr/local/bin/veat-admin info 2>&1)" || { printf '%s\n' "$INFO" | sed 's/^/      /'; die "veat-admin cannot open the data directory (see above)"; }
if printf '%s\n' "$INFO" | grep -q '"passwordSet": true' && [[ -z "$ADMIN_PW" ]]; then
  ok "existing password kept (reset with: veat-admin set-password)"
else
  GENERATED=0
  if [[ -z "$ADMIN_PW" && -t 0 && $ASSUME_YES -eq 0 ]]; then
    while true; do
      read -r -s -p "    Administrator password for VEAT (min $MIN_PW_LEN chars): " P1; echo
      read -r -s -p "    Repeat password: " P2; echo
      [[ "$P1" == "$P2" && ${#P1} -ge $MIN_PW_LEN ]] && { ADMIN_PW="$P1"; break; }
      warn "passwords do not match or are shorter than $MIN_PW_LEN characters"
    done
  fi
  if [[ -z "$ADMIN_PW" ]]; then
    ADMIN_PW="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(12))')"
    GENERATED=1
  fi
  if ! printf '%s\n' "$ADMIN_PW" | /usr/local/bin/veat-admin set-password --password-stdin >/dev/null; then
    die "could not set the administrator password (see the error above)"
  fi
  if [[ $GENERATED -eq 1 ]]; then
    (umask 077; printf '%s\n' "$ADMIN_PW" > "$DATA/initial-admin-password")
    chown "$SVC_USER:$SVC_USER" "$DATA/initial-admin-password"
    ok "generated administrator password (also saved to $DATA/initial-admin-password)"
  else
    ok "administrator password set"
  fi
fi

chown -R "$SVC_USER:$SVC_USER" "$DATA" 2>/dev/null || true

# -------------------------------------------------------------------------------- firewall
if [[ $FIREWALL -eq 1 ]] && command -v iptables >/dev/null 2>&1; then
  step "Opening firewall ports"
  for p in "$PORT" "$HTTP_PORT"; do
    [[ "$p" == "0" || -z "$p" ]] && continue
    iptables -C INPUT -p tcp --dport "$p" -j ACCEPT 2>/dev/null || iptables -I INPUT -p tcp --dport "$p" -j ACCEPT
    # Photon OS persists iptables rules in /etc/systemd/scripts/ip4save
    SAVE=/etc/systemd/scripts/ip4save
    if [[ -f "$SAVE" ]] && ! grep -q -- "--dport $p -j ACCEPT" "$SAVE"; then
      sed -i "/^COMMIT/i -A INPUT -p tcp -m tcp --dport $p -j ACCEPT" "$SAVE"
    fi
    ok "tcp/$p allowed"
  done
fi

if [[ $FIREWALL -eq 0 ]] && command -v iptables >/dev/null 2>&1 \
   && ! iptables -C INPUT -p tcp --dport "$PORT" -j ACCEPT 2>/dev/null \
   && iptables -S INPUT 2>/dev/null | grep -q -- '-P INPUT DROP'; then
  FW_HINT="iptables -I INPUT -p tcp --dport $PORT -j ACCEPT"
fi

# -------------------------------------------------------------------------------- start
step "Starting VEAT"
systemctl restart veat
URL="https://127.0.0.1:$PORT/api/health"
for i in $(seq 1 40); do
  if curl -sk --max-time 2 "$URL" 2>/dev/null | grep -q '"ok"'; then
    ok "service is healthy"
    break
  fi
  sleep 1
  if [[ $i -eq 40 ]]; then
    journalctl -u veat -n 30 --no-pager || true
    die "VEAT did not become healthy - see the log above (journalctl -u veat)"
  fi
done

IP="$(host_ipv4s | head -n 1)"
SUFFIX=""; [[ "$PORT" != "443" ]] && SUFFIX=":$PORT"
echo
echo "${c_ok}${c_b}VEAT $APP_VERSION is running${c_0}"
echo "  URL        : https://${IP:-$(hostname -f)}$SUFFIX"
if [[ "${GENERATED:-0}" -eq 1 ]]; then
  echo "  Password   : $ADMIN_PW   ${c_dim}(change it under System after the first login)${c_0}"
fi
echo "  Data       : $DATA   ${c_dim}(back this directory up)${c_0}"
echo "  Python     : $RT_VERSION in $PYHOME   ${c_dim}(bundled; the system python3 is not used)${c_0}"
echo "  Logs       : journalctl -u veat -f"
echo "  Admin CLI  : veat-admin --help   ${c_dim}(veat-admin check verifies the service account's access)${c_0}"
if [[ -n "${FW_HINT:-}" ]]; then
  echo "  ${c_warn}Firewall   : not changed (--no-firewall) and tcp/$PORT is not open - run: $FW_HINT${c_0}"
fi
echo
