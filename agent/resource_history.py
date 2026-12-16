# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Sample each hosting account's processes and keep a bounded history.

Run as root by almapanel-resources.timer. CPU is measured as the change in
cumulative CPU time of the account's processes between two samples, which
undercounts processes that start and exit between samples. Nothing here
enforces a limit; the panel shows the limits that are actually enforced.
"""
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile
import time

from backend.core import name

HISTORY = Path('/var/lib/almapanel-resources')
REGISTRY = Path('/var/lib/almapanel-agent/registry.json')
BASE = Path('/srv/almapanel/accounts')
KEEP_SECONDS = 7 * 86400
DISK_INTERVAL = 3600


def cpu_ticks(uid):
    """Map pid -> (start tick, cumulative user+system ticks) for one effective UID."""
    result = {}
    for directory in Path('/proc').iterdir():
        if not directory.name.isdecimal():
            continue
        try:
            with (directory / 'status').open() as status:
                ids = next(line.split()[1:] for line in status if line.startswith('Uid:'))
            if int(ids[1]) != uid:
                continue
            details = (directory / 'stat').read_text()
            fields = details[details.rindex(')') + 2:].split()
            result[directory.name] = (int(fields[19]), int(fields[11]) + int(fields[12]), max(0, int(fields[21])))
        except (OSError, ValueError, StopIteration, IndexError):
            continue
    return result


def cpu_percent(previous, current, elapsed, ticks, previous_boot_tick):
    if not previous or elapsed <= 0:
        return None
    used = 0
    for pid, (start, total, _) in current.items():
        earlier = previous.get(pid)
        if earlier and earlier[0] == start:
            used += max(0, total - earlier[1])
        elif start >= previous_boot_tick:
            used += total
    return round(used / ticks / elapsed * 100, 1)


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {'samples': [], 'pids': {}, 'sampled': 0, 'disk_checked': 0}


def write(path, value):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.alma-')
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, separators=(',', ':'))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def disk_usage(account, uid, gid):
    home = BASE / account
    try:
        size = subprocess.run(['/usr/bin/du', '-sb', str(home)], capture_output=True, text=True, timeout=120,
                              user=uid, group=gid, extra_groups=[], check=True).stdout.split()[0]
        inodes = subprocess.run(['/usr/bin/du', '--inodes', '-s', str(home)], capture_output=True, text=True,
                                timeout=120, user=uid, group=gid, extra_groups=[], check=True).stdout.split()[0]
        return int(size), int(inodes)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None, None


def sample(now=None):
    now = now or time.time()
    HISTORY.mkdir(mode=0o700, exist_ok=True)
    registry = json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {}
    ticks = os.sysconf('SC_CLK_TCK')
    uptime = float(Path('/proc/uptime').read_text().split()[0])
    page = os.sysconf('SC_PAGE_SIZE')
    for account, meta in registry.items():
        try:
            name(account)
            tenant = pwd.getpwnam('ap_' + account)
        except (ValueError, KeyError, TypeError):
            continue
        if meta.get('state') not in ('active', 'suspended'):
            continue
        path = HISTORY / f'{account}.json'
        state = load(path)
        current = cpu_ticks(tenant.pw_uid)
        elapsed = now - state.get('sampled', 0)
        previous_tick = (uptime - elapsed) * ticks
        point = {'t': int(now), 'cpu': cpu_percent(state.get('pids'), current, elapsed, ticks, previous_tick),
                 'rss': sum(item[2] for item in current.values()) * page, 'procs': len(current)}
        if now - state.get('disk_checked', 0) >= DISK_INTERVAL:
            point['disk'], point['inodes'] = disk_usage(account, tenant.pw_uid, tenant.pw_gid)
            state['disk_checked'] = int(now)
        samples = [item for item in state.get('samples', []) if item['t'] >= now - KEEP_SECONDS]
        samples.append(point)
        write(path, {'samples': samples, 'pids': {pid: list(value) for pid, value in current.items()},
                     'sampled': now, 'disk_checked': state.get('disk_checked', 0)})


def history(account, meta, hours):
    name(account)
    if type(hours) is not int or hours not in (6, 24, 72, 168):
        raise ValueError('Choose 6, 24, 72 or 168 hours.')
    state = load(HISTORY / f'{account}.json')
    since = time.time() - hours * 3600
    php = meta.get('php') or {}
    return {'samples': [item for item in state.get('samples', []) if item['t'] >= since],
            'sampler': bool(state.get('sampled')), 'hours': hours,
            'limits': [
                {'name': 'PHP workers per website pool', 'value': '2 concurrent processes', 'enforced': True},
                {'name': 'PHP memory per request', 'value': f"{php.get('memory_mib', 96)} MiB", 'enforced': True},
                {'name': 'PHP execution time', 'value': f"{php.get('execution_seconds', 30)} seconds", 'enforced': True},
                {'name': 'Account CPU, memory and disk quotas', 'value': 'Not enforced in this release', 'enforced': False},
            ]}


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] != 'sample' or os.geteuid():
        raise SystemExit('Usage (as root): python3 -m agent.resource_history sample')
    sample()
