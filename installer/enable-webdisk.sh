#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Add the Web Disk (WebDAV over HTTPS) server for almaPanel accounts.
#   enable HOSTNAME fullchain.pem privkey.pem [--port 2078] | disable | status
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel server.' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
state=/etc/almapanel/webdisk
site=/etc/nginx/conf.d/almapanel-webdisk.conf
case ${1:-} in
 enable)
  [[ $# -ge 4 ]] || { echo 'Usage: enable-webdisk.sh enable HOSTNAME fullchain.pem privkey.pem [--port N]' >&2; exit 2; }
  host=$2 chain=$3 key=$4 port=2078
  [[ ${5:-} == --port ]] && port=${6:?}
  [[ $port =~ ^[0-9]{2,5}$ ]] && ((port >= 1024 && port <= 65535 && port != 8443)) || { echo 'Use a port from 1024 to 65535 other than 8443.' >&2; exit 2; }
  [[ $host =~ ^[a-z0-9.-]{1,253}$ ]] || { echo 'Invalid hostname.' >&2; exit 2; }
  openssl x509 -in "$chain" -noout -checkhost "$host" | grep -q 'does match certificate' || { echo 'The certificate does not cover the hostname.' >&2; exit 1; }
  cmp <(openssl x509 -in "$chain" -noout -pubkey) <(openssl pkey -in "$key" -passin pass: -pubout) || { echo 'The certificate and key do not match.' >&2; exit 1; }
  install -d -m 750 -o root -g "$WEB_USER" "$state" "$state/auth"
  install -d -m 755 /etc/nginx/almapanel-webdisk.d
  install -m 644 -- "$chain" "$state/fullchain.pem"
  install -m 600 -- "$key" "$state/private.pem"
  previous=$(cat "$site" 2>/dev/null || true)
  sed -e "s/@PORT@/$port/" -e "s/@HOST@/$host/" "$ROOT/services/nginx/webdisk.conf" > "$site"
  chmod 644 "$site"
  if ! nginx -t; then
   if [[ -n $previous ]]; then printf '%s\n' "$previous" > "$site"; else rm -f "$site"; fi
   exit 1
  fi
  systemctl reload nginx
  printf '{"port":%d,"hostname":"%s"}\n' "$port" "$host" > "$state/profile.json"
  chmod 644 "$state/profile.json"
  echo "Web Disk is available at https://$host:$port/ACCOUNT/. Open TCP $port in the firewall or security group."
  ;;
 disable)
  for unit in /etc/systemd/system/almapanel-webdisk-*.service; do
   [[ -e $unit ]] && systemctl disable --now "${unit##*/}" || true
  done
  rm -f "$site" "$state/profile.json"
  nginx -t && systemctl reload nginx
  echo 'Web Disk is disabled. Account settings are kept; accounts turn it on again after it is re-enabled.'
  ;;
 status)
  [[ -f $state/profile.json ]] && cat "$state/profile.json" || echo '{"enabled":false}'
  ;;
 *) echo 'Usage: enable-webdisk.sh enable HOSTNAME fullchain.pem privkey.pem [--port N] | disable | status' >&2; exit 2 ;;
esac
