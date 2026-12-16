#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Let hosting accounts allow chosen IP addresses to reach their MariaDB users.
#   enable [--firewall] [--require-tls]   listen on all IPv4/IPv6 addresses
#   disable                               listen on 127.0.0.1 again and drop remote users
#   status
# --firewall installs an nftables table that admits only the addresses accounts
# allow to port 3306. Without it, restrict port 3306 in the cloud security group.
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel server.' >&2; exit 1; }
action=${1:-}
shift || true
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
grep -qx mariadb /etc/almapanel/database-engines 2>/dev/null || { echo 'Enable MariaDB first: installer/enable-databases.sh mariadb' >&2; exit 1; }
if [[ $ID == amzn ]]; then config=/etc/my.cnf.d; else config=/etc/mysql/mariadb.conf.d; fi
dropin=$config/95-almapanel-remote.cnf
profile=/etc/almapanel/remote-databases.json
firewall=false
tls=false
for option in "$@"; do
 case $option in
  --firewall) firewall=true ;;
  --require-tls) tls=true ;;
  *) echo "Unknown option $option" >&2; exit 2 ;;
 esac
done
resync() {
 # The agent recreates or drops every account's remote MariaDB users.
 runuser -u almapanel -- env PYTHONPATH=/opt/almapanel "$PANEL_PY" - <<'PY'
from backend.core import connect, rpc
with connect() as db:
    for (name,) in db.execute("SELECT name FROM accounts WHERE state='active'"):
        rpc('remote_db.resync', name=name)
PY
}
case $action in
 enable)
  if [[ $tls == true ]]; then
   have=$(mariadb --no-defaults --user=root --protocol=socket --batch --skip-column-names -e "SHOW VARIABLES LIKE 'have_ssl'" | awk '{print $2}')
   [[ $have == YES ]] || { echo 'MariaDB has no TLS certificate configured. Configure ssl_cert and ssl_key first, or omit --require-tls.' >&2; exit 1; }
  fi
  if [[ $firewall == true ]]; then
   if [[ $ID == amzn ]]; then dnf install -y nftables; else DEBIAN_FRONTEND=noninteractive apt-get install -y nftables; fi
  fi
  printf '[mysqld]\nbind-address = *\nskip-name-resolve = 1\n' > "$dropin"
  chmod 644 "$dropin"
  printf '{"firewall":%s,"require_tls":%s}\n' "$firewall" "$tls" > "$profile"
  chmod 644 "$profile"
  if [[ $firewall == true ]]; then
   # Close the port before MariaDB starts listening publicly.
   printf 'table inet almapanel_db\ndelete table inet almapanel_db\ntable inet almapanel_db {\n chain input {\n  type filter hook input priority -5; policy accept;\n  iifname "lo" accept\n  tcp dport 3306 drop\n }\n}\n' > /etc/almapanel/remote-databases.nft
   nft -f /etc/almapanel/remote-databases.nft
   install -d -m 755 /etc/systemd/system
   cat > /etc/systemd/system/almapanel-remote-db-firewall.service <<'UNIT'
[Unit]
Description=almaPanel remote MariaDB address allowlist
Before=mariadb.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f /etc/almapanel/remote-databases.nft
[Install]
WantedBy=multi-user.target
UNIT
   systemctl daemon-reload
   systemctl enable almapanel-remote-db-firewall.service
  fi
  systemctl restart mariadb.service
  resync
  echo 'Remote MariaDB access is enabled. Accounts choose allowed addresses in Remote Database Access.'
  [[ $firewall == true ]] || echo 'Restrict TCP port 3306 in your cloud security group or host firewall.'
  ;;
 disable)
  rm -f "$profile"
  resync
  rm -f "$dropin"
  systemctl restart mariadb.service
  if systemctl cat almapanel-remote-db-firewall.service >/dev/null 2>&1; then
   systemctl disable almapanel-remote-db-firewall.service
   rm -f /etc/systemd/system/almapanel-remote-db-firewall.service
   systemctl daemon-reload
   nft delete table inet almapanel_db 2>/dev/null || true
   rm -f /etc/almapanel/remote-databases.nft
  fi
  echo 'MariaDB listens on 127.0.0.1 again. Remote users were removed; account address lists are kept.'
  ;;
 status)
  [[ -f $profile ]] && cat "$profile" || echo '{"enabled":false}'
  ;;
 *) echo 'Usage: enable-remote-databases.sh enable [--firewall] [--require-tls] | disable | status' >&2; exit 2 ;;
esac
