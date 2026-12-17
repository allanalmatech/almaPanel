# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""SSH Access: key-only shell logins on a separate sshd, inside a bubblewrap jail.

installer/enable-ssh.sh installs the listener and /usr/libexec/almapanel/jailsh.
An account's login shell is jailsh only while it has SSH keys and is active;
otherwise it is nologin, so no other SSH configuration can start a shell.
"""
import json
from pathlib import Path
import pwd

from agent.sftp_access import parse_key
from backend.core import name

PROFILE = Path('/etc/almapanel/ssh/profile.json')
KEYS = Path('/etc/almapanel-ssh-keys')
JAIL = '/usr/libexec/almapanel/jailsh'
NOLOGIN = '/usr/sbin/nologin'
MAX_KEYS = 10


def profile():
    if not PROFILE.is_file():
        return None
    data = json.loads(PROFILE.read_text())
    if type(data.get('port')) is not int or not 1024 <= data['port'] <= 65535 or data.get('listen') not in ('127.0.0.1', '0.0.0.0'):  # nosec B104
        raise ValueError('Invalid SSH profile.')
    return data


def sync(account, meta, atomic, run):
    user = 'ap_' + name(account)
    path = KEYS / user
    enabled = bool(profile()) and meta.get('state') == 'active' and bool(meta.get('ssh_keys'))
    shell = JAIL if enabled else NOLOGIN
    try:
        current = pwd.getpwnam(user).pw_shell
    except KeyError:
        return
    if enabled:
        # A pty is allowed; agent and port forwarding stay off.
        lines = ['restrict,pty ' + parse_key(row['key'], row['label'])['key'] for row in meta['ssh_keys']]
        atomic(path, '\n'.join(lines) + '\n', 0o644)
    else:
        path.unlink(missing_ok=True)
    if current != shell:
        run(['/usr/sbin/usermod', '--shell', shell, user], timeout=20)


def manage(operation, account, data, args, atomic, persist, run):
    meta = data[account]
    settings = profile()
    if operation == 'ssh.list':
        return {'available': settings is not None, 'port': settings['port'] if settings else None,
                'listen': settings['listen'] if settings else None, 'username': 'ap_' + account,
                'keys': [{'fingerprint': row['fingerprint'], 'label': row['label']} for row in meta.get('ssh_keys', [])]}
    if not settings:
        raise ValueError('The server administrator needs to run installer/enable-ssh.sh first.')
    previous = meta.get('ssh_keys', [])
    if operation == 'ssh.add':
        entry = parse_key(args.get('public_key'), args.get('label'))
        if len(previous) >= MAX_KEYS or any(row['fingerprint'] == entry['fingerprint'] for row in previous):
            raise ValueError('This key is already registered or the account has 10 SSH keys.')
        meta['ssh_keys'] = [*previous, entry]
    elif operation == 'ssh.remove':
        remain = [row for row in previous if row['fingerprint'] != args.get('fingerprint')]
        if len(remain) == len(previous):
            raise ValueError('SSH key not found on this account.')
        meta['ssh_keys'] = remain
    else:
        raise ValueError('SSH operation not allowed.')
    try:
        sync(account, meta, atomic, run)
        persist()
    except Exception:
        meta['ssh_keys'] = previous
        sync(account, meta, atomic, run)
        raise
    return {'message': 'SSH key added.' if operation == 'ssh.add' else 'SSH key removed. Open sessions continue until they disconnect.'}
