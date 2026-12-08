#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
#
# Enable "Check and apply updates" in the almaPanel dashboard.
#
# The dashboard updater installs only GitHub releases signed with your release key.
# This script enrolls the public half of that key at /etc/almapanel/update-public.pem
# and turns on the 15-minute update timer.
#
# Usage (on the server):
#   sudo bash installer/enable-dashboard-updates.sh                    # create a new key pair here
#   sudo bash installer/enable-dashboard-updates.sh --public-key FILE  # enroll an existing public key
#   sudo bash installer/enable-dashboard-updates.sh --checkout ~/almaPanel  # also install the updater
#                                                                         # controls
#   Add --replace to swap out a key that is already enrolled.
#
# The private key signs releases. It must not stay on this server: download it to
# your own computer, back it up, then delete the copy here (the script prints how).
# Release steps: docs/RELEASING.md.
set -Eeuo pipefail

KEY=/etc/almapanel/update-public.pem
TIMER=almapanel-update.timer
SERVICE=almapanel-update.service
STATUS=/var/lib/almapanel-update-status/status.json

PUBLIC=''
CHECKOUT=''
REPLACE=0

die() { printf '\nError: %s\n' "$*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }

while [[ $# -gt 0 ]]; do
  case $1 in
    --public-key) [[ $# -ge 2 ]] || die '--public-key needs a file.'; PUBLIC=$2; shift 2 ;;
    --checkout)   [[ $# -ge 2 ]] || die '--checkout needs a folder.'; CHECKOUT=$2; shift 2 ;;
    --replace)    REPLACE=1; shift ;;
    -h|--help)    sed -n '4,19p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "Unknown option: $1 (see --help)" ;;
  esac
done

[[ $EUID -eq 0 ]] || die 'Run with sudo: sudo bash installer/enable-dashboard-updates.sh'
[[ -f /opt/almapanel/VERSION && -d /etc/almapanel ]] || die 'almaPanel is not installed on this server.'
command -v openssl >/dev/null || die 'openssl is not installed. Install it with: sudo dnf install -y openssl'

say "almaPanel $(cat /opt/almapanel/VERSION) — enabling dashboard updates"

# 1. Updater controls and timer (installed by installer/enable-updates.sh).
if [[ -n $CHECKOUT ]]; then
  [[ -f $CHECKOUT/installer/enable-updates.sh ]] || die "$CHECKOUT is not an almaPanel checkout."
  say '- Installing updater controls from the checkout'
  bash "$CHECKOUT/installer/enable-updates.sh"
fi
if [[ ! -f /etc/systemd/system/$SERVICE || ! -f /etc/systemd/system/$TIMER ]]; then
  die "The updater is not installed yet. From your almaPanel checkout run:
  sudo bash installer/enable-updates.sh
or rerun this script with --checkout /path/to/almaPanel"
fi
say '- Updater controls are installed'

# 2. Public key.
if [[ -f $KEY && $REPLACE -eq 0 ]]; then
  say "- A release key is already enrolled at $KEY (use --replace to change it)"
  NEW_PRIVATE=''
else
  WORK=$(mktemp -d)
  trap 'rm -rf "$WORK"' EXIT
  chmod 700 "$WORK"
  NEW_PRIVATE=''
  if [[ -n $PUBLIC ]]; then
    [[ -f $PUBLIC ]] || die "Public key not found: $PUBLIC"
    grep -q 'PRIVATE KEY' "$PUBLIC" && die "$PUBLIC is a PRIVATE key. Give the public key (almapanel-release-public.pem)."
    cp "$PUBLIC" "$WORK/public.pem"
    say "- Using the public key from $PUBLIC"
  else
    say '- Creating a new Ed25519 release key pair'
    (umask 077; openssl genpkey -algorithm ED25519 -out "$WORK/private.pem")
    openssl pkey -in "$WORK/private.pem" -pubout -out "$WORK/public.pem"
  fi
  # The updater verifies Ed25519 signatures with `openssl pkeyutl -rawin`; check the key type.
  openssl pkey -pubin -in "$WORK/public.pem" -noout -text 2>/dev/null | grep -q 'ED25519' \
    || die 'The public key is not a valid Ed25519 key. Create one with: openssl genpkey -algorithm ED25519'
  if [[ -f $KEY ]]; then
    cp -p "$KEY" "$KEY.replaced-$(date +%Y%m%d%H%M%S)"
    say '- Kept a copy of the previous key next to it'
  fi
  install -o root -g root -m 644 "$WORK/public.pem" "$KEY"
  say "- Enrolled the public key at $KEY"

  if [[ -f $WORK/private.pem ]]; then
    OWNER=${SUDO_USER:-root}
    HOME_DIR=$(getent passwd "$OWNER" | cut -d: -f6)
    NEW_PRIVATE=$HOME_DIR/almapanel-release-private.pem
    [[ -e $NEW_PRIVATE ]] && NEW_PRIVATE=$HOME_DIR/almapanel-release-private-$(date +%Y%m%d%H%M%S).pem
    install -o "$OWNER" -g "$(id -gn "$OWNER")" -m 600 "$WORK/private.pem" "$NEW_PRIVATE"
  fi
fi

# 3. Turn on the timer and request a first check.
systemctl daemon-reload
systemctl enable --now "$TIMER" >/dev/null 2>&1
systemctl is-active --quiet "$TIMER" || die "$TIMER did not start. Check: systemctl status $TIMER"
say "- Automatic checks are on (every 15 minutes): $(systemctl show -p NextElapseUSecRealtime --value "$TIMER" 2>/dev/null || true)"
systemctl --no-block start "$SERVICE" || true
say '- Requested a first update check'

FINGERPRINT=$(openssl pkey -pubin -in "$KEY" -outform DER 2>/dev/null | sha256sum | cut -c1-16)

sleep 6
STATE='(no status yet)'
if [[ -f $STATUS ]]; then
  STATE=$(python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); print(s.get("state",""), "-", s.get("message",""))' "$STATUS" 2>/dev/null || cat "$STATUS")
fi

cat <<EOF

Done. Dashboard updates are enabled.
  Key fingerprint : $FINGERPRINT
  First check     : $STATE

If the first check reports a download error, that is expected until a signed
release has been published on GitHub (see docs/RELEASING.md).
EOF

if [[ -n $NEW_PRIVATE ]]; then
  IP=$(curl -fsS -m 3 https://checkip.amazonaws.com 2>/dev/null | tr -d '[:space:]' || true)
  [[ $IP =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || IP=YOUR_SERVER_IP
  cat <<EOF

IMPORTANT: your release signing key was saved to
  $NEW_PRIVATE

It signs every future release. Move it off this server now.
On your PC (PowerShell), download it:
  scp -i .\\your-server-key.pem ${SUDO_USER:-root}@${IP}:$NEW_PRIVATE .\\almapanel-release-private.pem
Back it up somewhere safe (a password manager is ideal), then delete it here:
  shred -u $NEW_PRIVATE
If you lose it, run this script again with --replace to enroll a new key.
EOF
fi
