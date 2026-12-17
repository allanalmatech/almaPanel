# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Process Manager: list and stop an account's own processes.

A signal is sent only after the process is pinned with a pidfd and its real
and effective UIDs are re-read from /proc, so a recycled PID cannot redirect
the signal to another account's process.
"""
import os
from pathlib import Path
import signal

from agent import metrics

SIGNALS = {'term': signal.SIGTERM, 'kill': signal.SIGKILL}


def listing(uid):
    data = metrics.processes(uid)
    for item in data['processes']:
        try:
            raw = Path(f"/proc/{item['pid']}/cmdline").read_bytes()[:1000]
            item['command'] = raw.replace(b'\0', b' ').decode('utf-8', 'replace').strip() or item['name']
            started = int(Path(f"/proc/{item['pid']}/stat").read_text().rsplit(')', 1)[1].split()[19])
            item['started'] = started
        except (OSError, ValueError, IndexError):
            item['command'] = item['name']
    return data


def owned(pid, uid):
    with open(f'/proc/{pid}/status') as status:
        fields = {line.split(':', 1)[0]: line.split()[1:] for line in status if line.startswith('Uid:')}
    real, effective = (int(value) for value in fields['Uid'][:2])
    return real == uid and effective == uid


def send(uid, pids, kind):
    if kind not in SIGNALS:
        raise ValueError('Choose to stop (TERM) or force stop (KILL) processes.')
    if not isinstance(pids, list) or not 1 <= len(pids) <= 50 or not all(type(pid) is int and pid > 1 for pid in pids):
        raise ValueError('Choose up to 50 processes.')
    sent, skipped = 0, 0
    for pid in pids:
        try:
            fd = os.pidfd_open(pid)
        except (ProcessLookupError, OSError):
            skipped += 1
            continue
        try:
            # The pidfd pins this exact process; checking ownership after opening it closes the PID-reuse race.
            if not owned(pid, uid):
                skipped += 1
                continue
            signal.pidfd_send_signal(fd, SIGNALS[kind])
            sent += 1
        except (ProcessLookupError, FileNotFoundError):
            skipped += 1
        finally:
            os.close(fd)
    return {'message': f'Signal sent to {sent} processes.' + (f' {skipped} had already exited or were not yours.' if skipped else ''),
            'sent': sent, 'skipped': skipped}
