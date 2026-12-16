# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""FTP Accounts: vsftpd virtual users mapped to the hosting UID and one folder.

installer/enable-ftp.sh installs vsftpd with TLS required for sign-in and data.
Passwords are checked by services/ftp/ftp-auth.py through pam_exec against a
root-only file of scrypt hashes. Each virtual user has a vsftpd per-user file
that maps it to ap_ACCOUNT and chroots it to the chosen folder.
"""
import json
from pathlib import Path
import re

from backend.core import name, password_hash

PROFILE = Path('/etc/almapanel/ftp/profile.json')
PASSWD = Path('/etc/almapanel/ftp/passwd')
USER_DIR = Path('/etc/almapanel/ftp/users.d')
BASE = Path('/srv/almapanel/accounts')
LABEL = re.compile(r'[a-z0-9][a-z0-9_]{0,15}\Z')
LOGIN = re.compile(r'[a-z][a-z0-9]{2,15}_[a-z0-9][a-z0-9_]{0,15}\Z')
FOLDER_PART = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z')
MAX_ACCOUNTS = 10


def profile():
    if not PROFILE.is_file():
        return None
    item = json.loads(PROFILE.read_text())
    port, low, high = item.get('port'), item.get('passive_min'), item.get('passive_max')
    if not all(type(value) is int and 1 <= value <= 65535 for value in (port, low, high)) or low > high:
        raise ValueError('Invalid FTP server profile.')
    return {'port': port, 'passive_min': low, 'passive_max': high}


def folder(value):
    if value in (None, ''):
        return ''
    if not isinstance(value, str) or len(value) > 200 or value.startswith('/') or \
            not all(FOLDER_PART.fullmatch(part) and not part.startswith('.') for part in value.split('/')):
        raise ValueError('Choose a visible folder inside public_html, or leave it empty for all of public_html.')
    return value


def render(data):
    """Password file and per-user vsftpd files for every active account."""
    lines, users = [], {}
    for account, meta in sorted(data.items()):
        name(account)
        if meta.get('state') != 'active':
            continue
        for login, item in sorted(meta.get('ftp_accounts', {}).items()):
            if not LOGIN.fullmatch(login) or not login.startswith(account + '_'):
                raise ValueError('The root registry contains an invalid FTP login.')
            if not re.fullmatch(r'[0-9a-f]{32}:[0-9a-f]{128}', item['hash']):
                raise ValueError('The root registry contains an invalid FTP password hash.')
            root = BASE / account / 'public_html'
            if item['folder']:
                root /= folder(item['folder'])
            lines.append(f"{login}:{item['hash']}\n")
            users[login] = (f'guest_username=ap_{account}\nlocal_root={root}\n'
                            f"write_enable={'YES' if item.get('write', True) else 'NO'}\n")
    return ''.join(lines), users


def apply(data, atomic):
    passwd, users = render(data)
    USER_DIR.mkdir(mode=0o700, exist_ok=True)
    atomic(PASSWD, passwd, 0o600)
    for login, content in users.items():
        atomic(USER_DIR / login, content, 0o600)
    for stale in USER_DIR.iterdir():
        if stale.name not in users and LOGIN.fullmatch(stale.name):
            stale.unlink()


def view(account, meta):
    settings = profile()
    return {'available': settings is not None, 'port': settings['port'] if settings else None,
            'accounts': [{'login': login, 'folder': item['folder'], 'write': item.get('write', True)}
                         for login, item in sorted(meta.get('ftp_accounts', {}).items())],
            'prefix': account + '_'}


def manage(operation, account, data, args, atomic, persist, check_folder):
    meta = data[account]
    if operation == 'ftp.list':
        return view(account, meta)
    if not profile():
        raise ValueError('The server administrator needs to enable FTP first.')
    entries = meta.setdefault('ftp_accounts', {})
    previous = {login: dict(item) for login, item in entries.items()}
    if operation == 'ftp.create':
        label = args.get('label')
        if not isinstance(label, str) or not LABEL.fullmatch(label):
            raise ValueError('FTP names use up to 16 lowercase letters, numbers and underscores.')
        login = f'{account}_{label}'
        if login in entries or len(entries) >= MAX_ACCOUNTS:
            raise ValueError('That FTP login exists or the account has 10 FTP logins.')
        path = folder(args.get('folder'))
        if path:
            check_folder(path)
        if type(args.get('write', True)) is not bool:
            raise ValueError('Choose whether the login can change files.')
        entries[login] = {'hash': password_hash(args.get('password')), 'folder': path, 'write': args.get('write', True)}
        message = f'FTP login {login} created.'
    else:
        login = args.get('login')
        if login not in entries:
            raise ValueError('FTP login not found.')
        if operation == 'ftp.password':
            entries[login]['hash'] = password_hash(args.get('password'))
            message = 'FTP password changed.'
        elif operation == 'ftp.delete':
            del entries[login]
            message = f'FTP login {login} deleted. Open sessions end when they disconnect.'
        else:
            raise ValueError('FTP operation not allowed.')
    try:
        apply(data, atomic)
        persist()
    except Exception:
        meta['ftp_accounts'] = previous
        apply(data, atomic)
        raise
    return {'message': message}
