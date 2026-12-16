# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Web Disk management: one WebDAV service per account behind the Web Disk Nginx server.

installer/enable-webdisk.sh adds an Nginx TLS server on its own port that
includes /etc/nginx/almapanel-webdisk.d. Enabling Web Disk for an account
writes an htpasswd file, a systemd unit running agent/webdav_server.py as the
account UID, and an Nginx location /ACCOUNT/ that proxies to its socket.
"""
import json
import os
from pathlib import Path
import re
import sys

from backend.core import name
from agent.site_security import password_hash

PROFILE = Path('/etc/almapanel/webdisk/profile.json')
AUTH_DIR = Path('/etc/almapanel/webdisk/auth')
NGINX_DIR = Path('/etc/nginx/almapanel-webdisk.d')
SYSTEMD = Path('/etc/systemd/system')
BASE = Path('/srv/almapanel/accounts')
ROOT = Path(__file__).resolve().parents[1]
FOLDER_PART = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z')


def profile():
    if not PROFILE.is_file():
        return None
    item = json.loads(PROFILE.read_text())
    if type(item.get('port')) is not int or not 1 <= item['port'] <= 65535:
        raise ValueError('Invalid Web Disk profile.')
    return {'port': item['port'], 'hostname': item.get('hostname', '')}


def unit_name(account):
    return f'almapanel-webdisk-{name(account)}.service'


def socket_path(account):
    return f'/run/almapanel-webdisk-{name(account)}/dav.sock'


def folder(value):
    if value in (None, ''):
        return ''
    if not isinstance(value, str) or len(value) > 200 or \
            not all(FOLDER_PART.fullmatch(part) and not part.startswith('.') for part in value.split('/')):
        raise ValueError('Choose a visible folder inside public_html, or leave it empty for all of public_html.')
    return value


def render_unit(account, settings, web_user, python=sys.executable):
    root = BASE / account / 'public_html'
    if settings.get('folder'):
        root /= folder(settings['folder'])
    user = 'ap_' + name(account)
    return f"""[Unit]
Description=almaPanel Web Disk for {account}
After=network.target

[Service]
Type=simple
User={user}
Group={user}
ExecStart={python} -I {ROOT}/agent/webdav_server.py {root} {socket_path(account)}
ExecStartPost=+{python} -I {ROOT}/agent/app_socket_acl.py --webdisk {account} {web_user}
RuntimeDirectory=almapanel-webdisk-{account}
RuntimeDirectoryMode=0700
UMask=0027
Restart=on-failure
RestartSec=3s
NoNewPrivileges=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths={BASE / account / 'public_html'}
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX
RestrictSUIDSGID=yes
LockPersonality=yes
MemoryMax=256M
TasksMax=32

[Install]
WantedBy=multi-user.target
"""


def render_location(account):
    name(account)
    return (f'location = /{account} {{ return 301 /{account}/; }}\n'
            f'location /{account}/ {{\n'
            f'  auth_basic "Web Disk {account}";\n'
            f'  auth_basic_user_file {AUTH_DIR / account};\n'
            '  client_max_body_size 1024m;\n'
            '  proxy_http_version 1.1;\n'
            '  proxy_read_timeout 600s;\n'
            '  proxy_send_timeout 600s;\n'
            '  proxy_set_header Host $host;\n'
            f'  proxy_set_header X-Forwarded-Prefix /{account};\n'
            '  proxy_set_header Destination $http_destination;\n'
            '  proxy_set_header Authorization "";\n'
            f'  proxy_pass http://unix:{socket_path(account)}:/;\n'
            '}\n')


def view(account, meta):
    settings = profile()
    state = meta.get('webdisk')
    return {'available': settings is not None, 'enabled': bool(state),
            'username': state.get('username') if state else None, 'folder': state.get('folder', '') if state else '',
            'url': f"https://{settings['hostname'] or 'SERVER'}:{settings['port']}/{account}/" if settings else None}


def manage(operation, account, data, args, run, atomic, configs, unit_config, web_user, persist):
    meta = data[account]
    if operation == 'webdisk.get':
        return view(account, meta)
    if not profile():
        raise ValueError('The server administrator needs to enable Web Disk first.')
    unit = SYSTEMD / unit_name(account)
    location = NGINX_DIR / f'{account}.conf'
    credential = AUTH_DIR / account
    previous = meta.get('webdisk')
    if operation == 'webdisk.disable':
        run(['/usr/bin/systemctl', 'disable', '--now', unit_name(account)], timeout=30)
        configs({location: None}, 'nginx', ['/usr/sbin/nginx', '-t'])
        unit_config(unit, None)
        credential.unlink(missing_ok=True)
        meta.pop('webdisk', None)
        persist()
        return {'message': 'Web Disk turned off.'}
    if operation != 'webdisk.enable':
        raise ValueError('Web Disk operation not allowed.')
    username = args.get('username')
    if not isinstance(username, str) or not re.fullmatch(r'[a-z][a-z0-9_]{2,31}', username):
        raise ValueError('Use a Web Disk username of 3–32 lowercase letters, numbers and underscores.')
    settings = {'username': username, 'folder': folder(args.get('folder'))}
    line = f'{username}:{password_hash(args.get("password"), run)}\n'
    AUTH_DIR.mkdir(parents=True, exist_ok=True, mode=0o750)
    import grp
    web_gid = grp.getgrnam(web_user).gr_gid
    os.chown(AUTH_DIR, 0, web_gid)
    prior_credential = credential.read_text() if credential.exists() else None
    NGINX_DIR.mkdir(parents=True, exist_ok=True, mode=0o755)
    try:
        atomic(credential, line, 0o640, group=web_gid)
        unit_config(unit, render_unit(account, settings, web_user))
        run(['/usr/bin/systemctl', 'enable', unit_name(account)], timeout=30)
        run(['/usr/bin/systemctl', 'restart', unit_name(account)], timeout=30)
        configs({location: render_location(account)}, 'nginx', ['/usr/sbin/nginx', '-t'])
        meta['webdisk'] = settings
        persist()
    except Exception:
        if prior_credential is None:
            credential.unlink(missing_ok=True)
        else:
            atomic(credential, prior_credential, 0o640, group=web_gid)
        if previous is None:
            try:
                run(['/usr/bin/systemctl', 'disable', '--now', unit_name(account)], timeout=30)
            except Exception:
                pass
            unit_config(unit, None)
        else:
            unit_config(unit, render_unit(account, previous, web_user))
            run(['/usr/bin/systemctl', 'restart', unit_name(account)], timeout=30)
        meta['webdisk'] = previous
        if previous is None:
            meta.pop('webdisk', None)
        raise
    return {'message': 'Web Disk is on.', **view(account, meta)}


def sync_state(account, meta, active, run):
    """Stop Web Disk while an account is suspended."""
    if meta.get('webdisk'):
        run(['/usr/bin/systemctl', 'start' if active else 'stop', unit_name(account)], timeout=30)
