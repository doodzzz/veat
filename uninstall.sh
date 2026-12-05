#!/usr/bin/env bash
# Remove VEAT. By default configuration and data (projects, imported exports, reference pack) are kept.
#   sudo ./uninstall.sh            remove the application and service
#   sudo ./uninstall.sh --purge    also delete /etc/veat, /var/lib/veat and the service account
set -euo pipefail
PURGE=0
[[ "${1:-}" == "--purge" ]] && PURGE=1
[[ $EUID -eq 0 ]] || { echo "Run as root" >&2; exit 1; }

PORT="$(sed -n 's/^port *= *//p' /etc/veat/veat.conf 2>/dev/null | head -1)"
HTTP_PORT="$(sed -n 's/^http_redirect_port *= *//p' /etc/veat/veat.conf 2>/dev/null | head -1)"

systemctl disable --now veat >/dev/null 2>&1 || true
rm -f /etc/systemd/system/veat.service /usr/local/bin/veat-admin /usr/local/bin/veat
[[ -L /usr/sbin/veat-admin ]] && rm -f /usr/sbin/veat-admin
systemctl daemon-reload || true
rm -rf /opt/veat
echo "Removed application files and service."

for p in ${PORT:-443} ${HTTP_PORT:-80}; do
  [[ "$p" == "0" ]] && continue
  iptables -D INPUT -p tcp --dport "$p" -j ACCEPT 2>/dev/null || true
  [[ -f /etc/systemd/scripts/ip4save ]] && sed -i "/-A INPUT -p tcp -m tcp --dport $p -j ACCEPT/d" /etc/systemd/scripts/ip4save
done

if [[ $PURGE -eq 1 ]]; then
  rm -rf /etc/veat /var/lib/veat
  userdel veat 2>/dev/null || true
  groupdel veat 2>/dev/null || true
  echo "Purged configuration, data and the service account."
else
  echo "Kept /etc/veat and /var/lib/veat (use --purge to delete them)."
fi
