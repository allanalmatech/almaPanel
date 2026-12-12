#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
set -Eeuo pipefail
[[ $EUID -eq 0 && -f /etc/almapanel/mail/profile.json ]] || { echo 'Run as root on a host with managed mail.' >&2; exit 1; }
[[ ${1:-} == enable || ${1:-} == disable || ${1:-} == status ]] || { echo 'Usage: enable-spam.sh enable|disable|status' >&2; exit 2; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
if [[ $1 == enable ]]; then
 if [[ $ID == amzn ]]; then
  dnf install -y --setopt=install_weak_deps=False spamassassin
 else
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends spamassassin spamc
 fi
 systemctl disable --now spamassassin.service spamd.service 2>/dev/null || true
 if ! getent passwd almapanel-spam >/dev/null; then
  useradd --system --user-group --create-home --home-dir /var/lib/almapanel-spam --shell /usr/sbin/nologin almapanel-spam
 fi
fi
exec "$PANEL_PY" -I "$ROOT/installer/mail_spam.py" "$1"
