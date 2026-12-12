# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Install the private SpamAssassin scanner and inbound Postfix Milter."""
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
STATE = Path('/etc/almapanel-spam')
MASTER = Path('/etc/postfix/master.cf')
UNIT_DIR = Path('/etc/systemd/system')
UNITS = ('almapanel-spamd.service', 'almapanel-spam-filter.service')
SOCKET = '/run/almapanel-spam/milter.sock'
MIL = {'smtp/inet/smtpd_milters': f'unix:{SOCKET}', 'smtp/inet/milter_default_action': 'accept'}


def run(*args, input=None):
    result = subprocess.run(args, input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=45, text=True, check=False)
    if result.returncode:
        raise RuntimeError(f'{args[0]} failed: {result.stderr.strip() or result.stdout.strip() or result.returncode}')
    return result.stdout.strip()


def put(path, content, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.spam-', delete=False) as stream:
        temp = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def attached():
    overrides = dict(line.split(' = ', 1) for line in run('/usr/sbin/postconf', '-P').splitlines() if ' = ' in line)
    values = [overrides.get(key) for key in MIL]
    if any(values) and values != list(MIL.values()):
        raise ValueError('Existing inbound SMTP Milter settings need a separate migration.')
    for setting in ('smtpd_milters', 'smtpd_milter_maps', 'non_smtpd_milters'):
        if run('/usr/sbin/postconf', '-h', setting):
            raise ValueError(f'Existing Postfix {setting} needs a separate migration.')
    return values == list(MIL.values())


def postfix_attach(enable):
    for setting, value in MIL.items():
        if enable:
            run('/usr/sbin/postconf', '-P', f'{setting}={value}')
        else:
            run('/usr/sbin/postconf', '-PX', setting)
    run('/usr/sbin/postfix', 'check')
    run('/usr/sbin/postfix', 'reload')


def ready():
    for family, address in ((socket.AF_INET, ('127.0.0.1', 1783)), (socket.AF_UNIX, SOCKET)):
        for _ in range(40):
            with socket.socket(family, socket.SOCK_STREAM) as connection:
                try:
                    connection.settimeout(0.25)
                    connection.connect(address)
                    break
                except OSError:
                    time.sleep(0.1)
        else:
            raise RuntimeError(f'Spam filtering service did not open {address}.')


def scanner_check():
    message = ('From: sender@example.net\nTo: user@example.test\nSubject: test\n\n'
               'XJS*C4JDBQADN1.NSBN3*2IDNEN*GTUBE-STANDARD-ANTI-UBE-TEST-EMAIL*C.34X\n')
    result = subprocess.run(['/usr/bin/spamc', '-c', '-d', '127.0.0.1', '-p', '1783'], input=message,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=20, text=True, check=False)
    if result.returncode != 1:
        raise RuntimeError(f'SpamAssassin did not classify its standard test message: {result.stderr.strip() or result.returncode}')


def profile(enabled):
    path = MAIL / 'profile.json'
    item = json.loads(path.read_text())
    if enabled and item.get('sieve') is not True:
        raise ValueError('Install the Dovecot mail filter plugin before enabling spam filing.')
    item['spam'] = enabled
    put(path, (json.dumps(item, separators=(',', ':')) + '\n').encode(), mode=0o600)


def enable():
    if not Path('/usr/bin/spamd').is_file() or not Path('/usr/bin/spamc').is_file():
        raise ValueError('Install the operating system SpamAssassin package first.')
    was_attached = attached()
    STATE.mkdir(mode=0o755, exist_ok=True)
    STATE.chmod(0o755)
    files = {STATE / 'filter.py': (ROOT / 'services/mail/spam-filter.py').read_bytes()}
    files.update({UNIT_DIR / unit: (ROOT / 'services/systemd' / unit).read_bytes() for unit in UNITS})
    for path, value in files.items():
        if path.parent == UNIT_DIR and path.exists() and path.read_bytes() != value:
            raise ValueError(f'{path} differs from the packaged file. Review it before proceeding.')
    original_profile = (MAIL / 'profile.json').read_bytes()
    master = MASTER.read_bytes()
    created = [path for path in files if not path.exists()]
    try:
        for path, value in files.items():
            put(path, value)
        run('/usr/bin/systemctl', 'daemon-reload')
        run('/usr/bin/systemctl', 'restart', *UNITS)
        ready()
        scanner_check()
        if not was_attached:
            postfix_attach(True)
        profile(True)
        run('/usr/bin/systemctl', 'enable', *UNITS)
    except Exception:
        put(MAIL / 'profile.json', original_profile, mode=0o600)
        if not was_attached:
            put(MASTER, master, mode=MASTER.stat().st_mode & 0o777)
            try:
                run('/usr/sbin/postfix', 'reload')
            except RuntimeError:
                pass
        try:
            run('/usr/bin/systemctl', 'disable', '--now', *UNITS)
        except RuntimeError:
            pass
        for path in created:
            path.unlink(missing_ok=True)
        run('/usr/bin/systemctl', 'daemon-reload')
        raise


def disable():
    if attached():
        postfix_attach(False)
    if any((UNIT_DIR / unit).exists() for unit in UNITS):
        run('/usr/bin/systemctl', 'disable', '--now', *UNITS)
    profile(False)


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
                print('Inbound SpamAssassin classification is enabled; SMTP remains fail-open.')
            elif args.action == 'disable':
                disable()
                print('Inbound spam classification is disabled.')
            else:
                item = json.loads((MAIL / 'profile.json').read_text())
                print(json.dumps({'enabled': item.get('spam') is True, 'postfix_attached': attached()}))
    except BlockingIOError:
        parser.exit(1, 'Mail maintenance is in progress. Try again shortly.\n')
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as error:
        parser.exit(1, f'Spam filtering operation stopped: {error}\n')


if __name__ == '__main__':
    main()
