# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Account disk and inode quotas through Linux filesystem user quotas.

installer/enable-quotas.sh turns on user quotas for the filesystem that holds
/srv/almapanel and writes PROFILE. Limits come from the hosting package; 0
means unlimited. The soft limit is 95% of the hard limit so the owner gets a
grace period warning before writes fail. Without the profile, limits are
recorded and shown but not enforced.
"""
import json
from pathlib import Path
import subprocess

from backend.core import name

PROFILE = Path('/etc/almapanel/quotas.json')
SETQUOTA = '/usr/sbin/setquota'
QUOTA = '/usr/bin/quota'
MAX_DISK_MIB = 16 * 1024 * 1024
MAX_INODES = 100_000_000


def profile():
    if not PROFILE.is_file():
        return None
    item = json.loads(PROFILE.read_text())
    if not isinstance(item.get('filesystem'), str) or not item['filesystem'].startswith('/'):
        raise ValueError('Invalid quota profile.')
    return item


def limits(disk_mib, inodes):
    for value, maximum, label in ((disk_mib, MAX_DISK_MIB, 'disk'), (inodes, MAX_INODES, 'inode')):
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError(f'Choose a {label} limit from 0 (unlimited) to {maximum}.')
    return disk_mib, inodes


def apply(account, meta, disk_mib, inodes, run):
    disk_mib, inodes = limits(disk_mib, inodes)
    meta['quota'] = {'disk_mib': disk_mib, 'inodes': inodes}
    settings = profile()
    if not settings:
        return {'enforced': False, **meta['quota']}
    blocks = disk_mib * 1024
    run([SETQUOTA, '-u', 'ap_' + name(account), str(blocks * 95 // 100), str(blocks),
         str(inodes * 95 // 100), str(inodes), settings['filesystem']], timeout=30)
    return {'enforced': True, **meta['quota']}


def usage(account, meta, run):
    settings = profile()
    result = {'enforced': bool(settings), **meta.get('quota', {'disk_mib': 0, 'inodes': 0})}
    if not settings:
        return result
    try:
        output = run([QUOTA, '--no-wrap', '--raw-grace', '-u', 'ap_' + name(account), '-f', settings['filesystem']], timeout=15)
    except subprocess.CalledProcessError as error:
        output = error.output or ''
    for line in output.splitlines():
        fields = line.replace('*', '').split()
        if len(fields) >= 7 and fields[0].startswith('/'):
            result['used_kib'] = int(fields[1])
            result['used_inodes'] = int(fields[5])
    return result
