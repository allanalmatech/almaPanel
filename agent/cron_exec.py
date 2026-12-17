# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Run cron jobs as the account's user in transient systemd units.

The broker only starts the unit and returns, so long jobs never block it. Each
run has a time limit, memory and task limits, idle I/O priority and no new
privileges. Output (stdout and stderr) replaces the job's root-owned log, of
which the panel shows the last 64 KiB.
"""
import os
from pathlib import Path
import subprocess

from backend.core import name

LOGS = Path('/var/lib/almapanel-agent/cron')
BASE = Path('/srv/almapanel/accounts')


def unit(account, job):
    return f'almapanel-cron-{name(account)}-{int(job)}'


def running(account, job, run):
    try:
        return run(['/usr/bin/systemctl', 'is-active', unit(account, job) + '.service'], timeout=10).strip() in ('active', 'activating')
    except subprocess.CalledProcessError:
        return False


def start(account, args, run, php_binary):
    job = args.get('job')
    if type(job) is not int or job < 1:
        raise ValueError('Invalid cron job.')
    kind, target, timeout = args.get('kind'), args.get('target'), args.get('timeout')
    if kind not in ('php', 'command') or not isinstance(target, str) or not 1 <= len(target) <= 1000 or '\0' in target or '\n' in target:
        raise ValueError('Invalid cron job.')
    if type(timeout) is not int or not 30 <= timeout <= 3600:
        raise ValueError('Invalid cron time limit.')
    if running(account, job, run):
        return {'message': 'The previous run is still going; this run was skipped.', 'skipped': True}
    LOGS.mkdir(mode=0o700, parents=True, exist_ok=True)
    home = BASE / account
    public = home / 'public_html'
    if kind == 'php':
        # cron.validate already resolved the path inside public_html; refuse anything else.
        script = (public / target).resolve()
        if not str(script).startswith(str(public.resolve()) + '/') or not script.is_file():
            raise ValueError('The PHP script no longer exists.')
        command = [php_binary, '-d', 'memory_limit=96M', '-f', str(script)]
    else:
        command = ['/usr/bin/bash', '-c', target]
    try:
        run(['/usr/bin/systemctl', 'reset-failed', unit(account, job) + '.service'], timeout=10)
    except subprocess.CalledProcessError:
        pass
    log = LOGS / f'{account}-{job}.log'
    run(['/usr/bin/systemd-run', '--unit', unit(account, job), '--collect', '--quiet',
         f'--uid=ap_{account}', f'--gid=ap_{account}', f'--working-directory={public}',
         '--setenv=HOME=' + str(home), '--setenv=PATH=/usr/local/bin:/usr/bin:/bin',
         '-p', f'RuntimeMaxSec={timeout}', '-p', 'MemoryMax=512M', '-p', 'TasksMax=64', '-p', 'Nice=10',
         '-p', 'IOSchedulingClass=best-effort', '-p', 'IOSchedulingPriority=7', '-p', 'NoNewPrivileges=yes',
         '-p', 'PrivateTmp=yes', '-p', 'ProtectSystem=strict', '-p', 'ProtectHome=yes',
         '-p', f'ReadWritePaths={public} {home / "runtime"}', '-p', 'UMask=0027',
         '-p', f'StandardOutput=truncate:{log}', '-p', 'StandardError=inherit', *command], timeout=30)
    return {'message': 'Cron job started.'}


def output(account, job, run):
    if type(job) is not int or job < 1:
        raise ValueError('Invalid cron job.')
    log = LOGS / f'{name(account)}-{job}.log'
    try:
        fd = os.open(log, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {'running': running(account, job, run), 'output': '', 'modified': None}
    with os.fdopen(fd, 'rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        stream.seek(max(0, size - 65536))
        text = stream.read().decode('utf-8', 'replace')
        modified = int(os.fstat(stream.fileno()).st_mtime)
    return {'running': running(account, job, run), 'output': text, 'truncated': size > 65536, 'modified': modified}
