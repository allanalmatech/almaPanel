#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Greylisting and members-only/announcement mailing lists: enable | disable | status
set -Eeuo pipefail
[[ $EUID -eq 0 && -f /etc/almapanel/mail/profile.json ]] || { echo 'Run as root on a host with managed mail.' >&2; exit 1; }
[[ ${1:-} == enable || ${1:-} == disable || ${1:-} == status ]] || { echo 'Usage: enable-mail-policy.sh enable|disable|status' >&2; exit 2; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
if [[ $1 == enable ]] && ! getent passwd almapanel-policy >/dev/null; then
 useradd --system --no-create-home --home-dir /var/lib/almapanel-policy --shell /usr/sbin/nologin --gid postfix almapanel-policy
fi
PANEL_PY=$PANEL_PY exec "$PANEL_PY" -I "$ROOT/installer/mail_policy.py" "$1"
