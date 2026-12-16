#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# ModSecurity with the OWASP Core Rule Set for almaPanel websites: enable | disable | status
# Ubuntu 24.04 packages the Nginx connector. Amazon Linux 2023 has no package for it.
set -Eeuo pipefail
umask 022
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel server.' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
state=/etc/almapanel/modsecurity
case ${1:-} in
 enable)
  if [[ $ID != ubuntu ]]; then
   echo 'Amazon Linux 2023 has no ModSecurity package for Nginx. Building the connector from source is not supported by this script.' >&2
   exit 1
  fi
  DEBIAN_FRONTEND=noninteractive apt-get install -y libnginx-mod-http-modsecurity modsecurity-crs
  install -d -m 755 "$state"
  install -d -m 750 /var/log/almapanel-modsec
  install -m 644 "$ROOT/services/modsecurity/main.conf" "$state/main.conf"
  # Prove the module and rule set load before any website uses them.
  test_conf=$(mktemp -d)
  trap 'rm -rf "$test_conf"' EXIT
  printf 'pid %s/pid;\nerror_log %s/error.log;\ninclude /etc/nginx/modules-enabled/*.conf;\nevents {}\nhttp {\n server {\n  listen 127.0.0.1:1;\n  modsecurity on;\n  modsecurity_rules_file %s/main.conf;\n }\n}\n' "$test_conf" "$test_conf" "$state" > "$test_conf/nginx.conf"
  nginx -t -c "$test_conf/nginx.conf"
  cat > /etc/logrotate.d/almapanel-modsec <<'ROT'
/var/log/almapanel-modsec/audit.log {
    daily
    rotate 7
    missingok
    notifempty
    compress
    delaycompress
    create 0600 root root
    postrotate
        /usr/bin/systemctl reload nginx.service >/dev/null 2>&1 || true
    endscript
}
ROT
  printf '{"rules":"OWASP CRS"}\n' > "$state/profile.json"
  echo 'ModSecurity is available. Websites turn it on in Security → ModSecurity; start with Detection only.'
  ;;
 disable)
  if grep -lq 'modsecurity on;' /etc/nginx/conf.d/alma-*.conf 2>/dev/null; then
   echo 'Turn ModSecurity off for every website first:' >&2
   grep -l 'modsecurity on;' /etc/nginx/conf.d/alma-*.conf >&2
   exit 1
  fi
  rm -f "$state/profile.json"
  echo 'ModSecurity is no longer offered to websites. Packages were left installed.'
  ;;
 status)
  [[ -f $state/profile.json ]] && cat "$state/profile.json" || echo '{"enabled":false}'
  ;;
 *) echo 'Usage: enable-modsecurity.sh enable|disable|status' >&2; exit 2 ;;
esac
