#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Enforce hosting package disk and inode limits with Linux user quotas on the
# filesystem that holds /srv/almapanel.
#   enable | status | disable
# ext4: turned on in place. XFS: needs the uquota mount option; for the root
# filesystem (Amazon Linux 2023) this script adds rootflags=uquota and asks for
# one reboot, after which `enable` is run again to finish.
set -Eeuo pipefail
umask 022
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel server.' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
data=/srv/almapanel/accounts
profile=/etc/almapanel/quotas.json
target=$(findmnt -n -o TARGET --target "$data")
fstype=$(findmnt -n -o FSTYPE --target "$data")
options=$(findmnt -n -o OPTIONS --target "$data")

active() {
 case $fstype in
  xfs) [[ ,$options, == *,usrquota,* || ,$options, == *,uquota,* ]] ;;
  ext4) quotaon -pu "$target" 2>/dev/null | grep -q ' is on' ;;
  *) return 1 ;;
 esac
}

apply_all() {
 runuser -u almapanel -- env PYTHONPATH=/opt/almapanel "$PANEL_PY" - <<'PY'
from backend.core import connect
from backend.hosting import apply_quota
with connect() as db:
    ids = [row[0] for row in db.execute("SELECT id FROM accounts WHERE state IN ('active','suspended')")]
    for account_id in ids:
        apply_quota(db, account_id)
print(f'Applied package limits to {len(ids)} accounts.')
PY
}

case ${1:-} in
 enable)
  if [[ $ID == amzn ]]; then dnf install -y quota; else DEBIAN_FRONTEND=noninteractive apt-get install -y quota; fi
  case $fstype in
   ext4)
    if ! active; then
     cp -p /etc/fstab "/etc/fstab.almapanel-$(date +%Y%m%d%H%M%S)"
     # Add journaled user quota options to this mount's fstab entry.
     awk -v mp="$target" 'BEGIN{OFS="\t"} $2==mp && $4 !~ /usrjquota/ {$4=$4",usrjquota=aquota.user,jqfmt=vfsv1"} {print}' /etc/fstab > /etc/fstab.almapanel-new
     findmnt --verify --tab-file /etc/fstab.almapanel-new >/dev/null
     mv /etc/fstab.almapanel-new /etc/fstab
     mount -o remount,usrjquota=aquota.user,jqfmt=vfsv1 "$target"
     quotacheck -cum "$target"
     quotaon -u "$target"
    fi
    ;;
   xfs)
    if ! active; then
     if [[ $target == / ]]; then
      command -v grubby >/dev/null || { echo 'grubby is required to set rootflags=uquota.' >&2; exit 1; }
      grubby --update-kernel=ALL --args=rootflags=uquota
      echo 'Added rootflags=uquota to the kernel command line. Reboot the server, then run this script again to finish.'
      exit 0
     fi
     cp -p /etc/fstab "/etc/fstab.almapanel-$(date +%Y%m%d%H%M%S)"
     awk -v mp="$target" 'BEGIN{OFS="\t"} $2==mp && $4 !~ /uquota|usrquota/ {$4=$4",uquota"} {print}' /etc/fstab > /etc/fstab.almapanel-new
     findmnt --verify --tab-file /etc/fstab.almapanel-new >/dev/null
     mv /etc/fstab.almapanel-new /etc/fstab
     echo "Added uquota for $target in /etc/fstab. XFS needs a fresh mount: unmount and mount $target, or reboot, then run this script again."
     exit 0
    fi
    ;;
   *) echo "Quotas are supported on ext4 and XFS; $target is $fstype." >&2; exit 1 ;;
  esac
  active || { echo 'User quotas did not turn on.' >&2; exit 1; }
  printf '{"filesystem":"%s","type":"%s"}\n' "$target" "$fstype" > "$profile"
  chmod 644 "$profile"
  apply_all
  echo "Quotas are enforced on $target ($fstype)."
  ;;
 status)
  echo "filesystem=$target type=$fstype quotas=$(active && echo on || echo off) profile=$([[ -f $profile ]] && echo present || echo absent)"
  ;;
 disable)
  rm -f "$profile"
  echo 'Package disk and inode limits are no longer applied. Existing filesystem limits stay until you run: setquota -u ap_NAME 0 0 0 0 '"$target"
  ;;
 *) echo 'Usage: enable-quotas.sh enable|status|disable' >&2; exit 2 ;;
esac
