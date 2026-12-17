#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Background services for alpha.33 tools: site log rotation (Raw Access Logs,
# Bandwidth, Visitor Statistics), the Resource Usage sampler and Leech Protection.
# Safe to run again after updates.
set -Eeuo pipefail
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel server.' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
if [[ $ID == amzn ]]; then dnf install -y logrotate; else DEBIAN_FRONTEND=noninteractive apt-get install -y logrotate; fi
install -m 644 "$ROOT/services/logrotate/almapanel-sites" /etc/logrotate.d/almapanel-sites
logrotate --debug /etc/logrotate.d/almapanel-sites >/dev/null
install -d -m 700 /var/lib/almapanel-resources
for unit in almapanel-resources.service almapanel-resources.timer almapanel-leech.service almapanel-leech.timer; do
 sed -e "s@^ExecStart=/usr/bin/python3 @ExecStart=$PANEL_PY @" "$ROOT/services/systemd/$unit" > "/etc/systemd/system/$unit"
 chmod 644 "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable --now almapanel-resources.timer almapanel-leech.timer
# Rewrite every website so Nginx writes the extended access log fields and per-site error logs.
runuser -u almapanel -- env PYTHONPATH=/opt/almapanel "$PANEL_PY" - <<'PY'
from backend.core import connect, rpc
with connect() as db:
    names = [row[0] for row in db.execute("SELECT name FROM accounts WHERE state='active'")]
for name in names:
    rpc('sites.refresh', name=name)
print(f'Refreshed website configuration for {len(names)} accounts.')
PY
echo 'Log rotation, Resource Usage sampling and Leech Protection checks are on.'
