# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Install the almaPanel Postfix policy service for greylisting and mailing-list rules."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
MAIL = Path('/etc/almapanel/mail')
STATE = Path('/etc/almapanel-policy')
UNIT = Path('/etc/systemd/system/almapanel-mail-policy.service')
SOCKET = '/var/spool/postfix/private/almapanel-policy'
CHECK = 'check_policy_service unix:private/almapanel-policy'
MAIN = {'smtpd_recipient_restrictions': f'reject_unauth_destination, {CHECK}',
        'smtpd_policy_service_default_action': 'DUNNO', 'smtpd_policy_service_timeout': '10s'}
SUBMISSION = ('submission/inet/smtpd_recipient_restrictions', f'{CHECK},permit_sasl_authenticated,reject')
SAVED = STATE / 'postfix-before.json'


def run(*args):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45, text=True, check=False)
    if result.returncode:
        raise RuntimeError(f'{args[0]} failed: {result.stderr.strip() or result.returncode}')
    return result.stdout.strip()


def put(path, content, mode=0o644):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, prefix='.policy-', delete=False) as stream:
        temp = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(content)
            stream.flush()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def profile(enabled):
    path = MAIL / 'profile.json'
    item = json.loads(path.read_text())
    item['policy'] = enabled
    put(path, json.dumps(item, separators=(',', ':')) + '\n', mode=0o600)


def current_postfix():
    overrides = dict(line.split(' = ', 1) for line in run('/usr/sbin/postconf', '-P').splitlines() if ' = ' in line)
    return {'main': {key: run('/usr/sbin/postconf', '-h', key) for key in MAIN},
            'submission': overrides.get(SUBMISSION[0])}


def attach():
    if not SAVED.exists():
        put(SAVED, json.dumps(current_postfix()), mode=0o600)
    for key, value in MAIN.items():
        run('/usr/sbin/postconf', '-e', f'{key}={value}')
    run('/usr/sbin/postconf', '-P', f'{SUBMISSION[0]}={SUBMISSION[1]}')
    run('/usr/sbin/postfix', 'check')
    run('/usr/sbin/postfix', 'reload')


def detach():
    if not SAVED.exists():
        return
    before = json.loads(SAVED.read_text())
    for key, value in before['main'].items():
        run('/usr/sbin/postconf', '-e', f'{key}={value}')
    if before['submission']:
        run('/usr/sbin/postconf', '-P', f"{SUBMISSION[0]}={before['submission']}")
    run('/usr/sbin/postfix', 'check')
    run('/usr/sbin/postfix', 'reload')
    SAVED.unlink()


def ready():
    for _ in range(50):
        with socket.socket(socket.AF_UNIX) as connection:
            try:
                connection.connect(SOCKET)
                connection.sendall(b'request=smtpd_access_policy\nprotocol_state=RCPT\nrecipient=probe@invalid\n\n')
                if connection.recv(64).startswith(b'action='):
                    return
            except OSError:
                time.sleep(0.1)
    raise RuntimeError('The policy service did not answer on its socket.')


def sync():
    subprocess.run(['/usr/sbin/runuser', '-u', 'almapanel', '--', 'env', 'PYTHONPATH=/opt/almapanel',
                    os.environ.get('PANEL_PY', '/usr/bin/python3'), '-c',
                    "from backend.core import rpc; rpc('mail.policy_sync')"], check=True, timeout=60)


def enable():
    STATE.mkdir(mode=0o755, exist_ok=True)
    put(STATE / 'policy-service.py', (ROOT / 'services/mail/policy-service.py').read_text())
    unit = (ROOT / 'services/systemd/almapanel-mail-policy.service').read_text()
    if UNIT.exists() and UNIT.read_text() != unit:
        raise ValueError(f'{UNIT} differs from the packaged file. Review it before proceeding.')
    original = (MAIL / 'profile.json').read_text()
    try:
        put(UNIT, unit)
        run('/usr/bin/systemctl', 'daemon-reload')
        run('/usr/bin/systemctl', 'restart', UNIT.name)
        ready()
        profile(True)
        sync()
        attach()
        run('/usr/bin/systemctl', 'enable', UNIT.name)
    except Exception:
        put(MAIL / 'profile.json', original, mode=0o600)
        try:
            detach()
        except RuntimeError:
            pass
        subprocess.run(['/usr/bin/systemctl', 'disable', '--now', UNIT.name], check=False)
        raise


def disable():
    detach()
    if UNIT.exists():
        run('/usr/bin/systemctl', 'disable', '--now', UNIT.name)
    profile(False)
    sync()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('enable', 'disable', 'status'))
    args = parser.parse_args(argv)
    if os.geteuid() or not (MAIL / 'profile.json').is_file():
        parser.exit(1, 'Run as root on a host with managed mail installed.\n')
    os.umask(0o077)
    try:
        with (MAIL / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.action == 'enable':
                enable()
                print('The mail policy service is on. Accounts can turn on greylisting and restricted mailing lists.')
            elif args.action == 'disable':
                disable()
                print('The mail policy service is off. Lists accept mail from anyone; greylisting stopped.')
            else:
                item = json.loads((MAIL / 'profile.json').read_text())
                print(json.dumps({'enabled': item.get('policy') is True, 'postfix': current_postfix()}))
    except BlockingIOError:
        parser.exit(1, 'Mail maintenance is in progress. Try again shortly.\n')
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        parser.exit(1, f'Mail policy operation stopped: {error}\n')


if __name__ == '__main__':
    main()
