#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Install vsftpd for almaPanel FTP Accounts. TLS is required for sign-in and data.
#   enable fullchain.pem privkey.pem [--port 21] [--passive 40000-40100]
#   disable | status
# Open the control port and the passive range in the firewall or security group.
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel server.' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
state=/etc/almapanel/ftp
action=${1:-}
case $action in
 enable)
  [[ $# -ge 3 ]] || { echo 'Usage: enable-ftp.sh enable fullchain.pem privkey.pem [--port N] [--passive LOW-HIGH]' >&2; exit 2; }
  chain=$2 key=$3; shift 3
  port=21 low=40000 high=40100
  while (($#)); do
   case $1 in
    --port) port=$2; shift 2 ;;
    --passive) low=${2%-*}; high=${2#*-}; shift 2 ;;
    *) echo "Unknown option $1" >&2; exit 2 ;;
   esac
  done
  for value in "$port" "$low" "$high"; do [[ $value =~ ^[0-9]{1,5}$ ]] && ((value >= 1 && value <= 65535)) || { echo 'Ports must be 1-65535.' >&2; exit 2; }; done
  ((low <= high && high - low <= 1000)) || { echo 'Use a passive range of at most 1000 ports.' >&2; exit 2; }
  ((port != 8443 && port != 22)) || { echo 'Choose a different FTP port.' >&2; exit 2; }
  [[ -r $chain && -r $key ]] || { echo 'Supply a readable certificate chain and private key.' >&2; exit 2; }
  openssl x509 -in "$chain" -noout -checkend 0
  cmp <(openssl x509 -in "$chain" -noout -pubkey) <(openssl pkey -in "$key" -passin pass: -pubout) || { echo 'The certificate and key do not match.' >&2; exit 1; }
  if systemctl cat vsftpd.service >/dev/null 2>&1 && [[ ! -f $state/profile.json ]]; then
   echo 'An existing vsftpd installation needs a migration plan.' >&2; exit 1
  fi
  if ss -H -ltn "sport = :$port" | grep -q . && [[ ! -f $state/profile.json ]]; then
   echo "Port $port is already in use." >&2; exit 1
  fi
  if [[ $ID == amzn ]]; then dnf install -y vsftpd; else DEBIAN_FRONTEND=noninteractive apt-get install -y vsftpd; fi
  install -d -m 700 "$state" "$state/users.d"
  install -d -m 755 /usr/libexec/almapanel /var/empty/almapanel-ftp
  install -m 600 -- "$chain" "$state/fullchain.pem"
  install -m 600 -- "$key" "$state/private.pem"
  install -m 755 "$ROOT/services/ftp/ftp-auth.py" /usr/libexec/almapanel/ftp-auth
  install -m 644 "$ROOT/services/ftp/pam-almapanel-ftp" /etc/pam.d/almapanel-ftp
  [[ -f $state/passwd ]] || install -m 600 /dev/null "$state/passwd"
  if [[ $ID == amzn ]]; then conf=/etc/vsftpd/vsftpd.conf; else conf=/etc/vsftpd.conf; fi
  [[ -f $conf.almapanel-original ]] || cp -p "$conf" "$conf.almapanel-original"
  sed -e "s/@PORT@/$port/" -e "s/@PASV_MIN@/$low/" -e "s/@PASV_MAX@/$high/" "$ROOT/services/ftp/vsftpd.conf" > "$conf"
  chmod 600 "$conf"
  printf '{"port":%d,"passive_min":%d,"passive_max":%d}\n' "$port" "$low" "$high" > "$state/profile.json"
  chmod 644 "$state/profile.json"
  systemctl enable vsftpd.service
  systemctl restart vsftpd.service
  # Write the current logins from the agent registry.
  runuser -u almapanel -- env PYTHONPATH=/opt/almapanel "$PANEL_PY" -c '
from backend.core import connect, rpc
with connect() as db:
    names = [row[0] for row in db.execute("SELECT name FROM accounts WHERE state=\"active\"")]
for name in names[:1]:
    rpc("ftp.sync", name=name)
'
  echo "FTP is enabled on port $port with passive ports $low-$high. TLS (explicit FTPS) is required."
  ;;
 disable)
  systemctl disable --now vsftpd.service 2>/dev/null || true
  rm -f "$state/profile.json" /etc/pam.d/almapanel-ftp
  echo 'FTP is disabled. Logins are kept in the registry and return when FTP is enabled again.'
  ;;
 status)
  [[ -f $state/profile.json ]] && { cat "$state/profile.json"; systemctl is-active vsftpd.service || true; } || echo '{"enabled":false}'
  ;;
 *) echo 'Usage: enable-ftp.sh enable fullchain.pem privkey.pem [--port N] [--passive LOW-HIGH] | disable | status' >&2; exit 2 ;;
esac
