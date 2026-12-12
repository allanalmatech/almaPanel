# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Root-only DKIM key staging and authenticated Postfix submission integration."""
import argparse
import base64
import fcntl
import grp
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
STATE = Path('/etc/almapanel-dkim')
MAIL = Path('/etc/almapanel/mail')
POSTFIX = Path('/etc/postfix/master.cf')
UNITS = ('almapanel-dkim.service', 'almapanel-dkim-guard.service')
UNIT_DIR = Path('/etc/systemd/system')
SOCKET = '/run/almapanel-dkim/milter.sock'
GUARD = '/run/almapanel-dkim-guard/milter.sock'
MIL = {'submission/inet/smtpd_milters': f'unix:{GUARD},unix:{SOCKET}',
       'submission/inet/milter_default_action': 'tempfail'}
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z', re.ASCII)


def identifiers(host, selector):
    if not LABEL.fullmatch(selector or '') or not all(map(LABEL.fullmatch, host.split('.'))) or '.' not in host:
        raise ValueError('Use a lowercase DNS domain and a single lowercase selector label.')
    name = f'{selector}._domainkey.{host}'
    if len(name) > 253:
        raise ValueError('The DKIM record name exceeds the DNS length limit.')
    return name


def run(*args, binary=False):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=40,
                            text=not binary, check=False)
    if result.returncode:
        details = result.stderr.decode(errors='replace') if binary else result.stderr
        raise RuntimeError(f'{args[0]} failed: {details.strip() or result.returncode}')
    return result.stdout if binary else result.stdout.strip()


def put(path, content, mode=0o640, gid=0):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.dkim-', delete=False) as stream:
        temp = Path(stream.name)
        try:
            os.fchown(stream.fileno(), 0, gid)
            os.fchmod(stream.fileno(), mode)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def key_path(host, selector):
    identifiers(host, selector)
    return STATE / f'{selector}._domainkey.{host}.pem'


def txt_record(key):
    public = run('/usr/bin/openssl', 'pkey', '-in', str(key), '-pubout', '-outform', 'DER', binary=True)
    return 'v=DKIM1; k=rsa; p=' + base64.b64encode(public).decode('ascii')


def matches_dns(answer, expected):
    # dig emits one quoted TXT RR per line, splitting long records into strings.
    # Ignore CNAME answer lines and unrelated TXT records, but reject ambiguous DKIM records.
    records = [''.join(shlex.split(line)) for line in answer.splitlines() if line.startswith('"')]
    compact = lambda value: re.sub(r'[ \t]', '', value)
    candidates = [compact(record) for record in records
                  if re.search(r'(?:^|;)\s*(?:v\s*=\s*DKIM1|p\s*=)', record, re.IGNORECASE)]
    return candidates == [compact(expected)]


def generate(key, gid):
    if key.exists():
        raise ValueError('This selector exists. Use show or choose a new selector for rotation.')
    with tempfile.TemporaryDirectory(dir=STATE) as folder:
        private = Path(folder) / 'private.pem'
        run('/usr/bin/openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(private))
        put(key, private.read_bytes(), gid=gid)


def read_active():
    path = STATE / 'active.json'
    return json.loads(path.read_text()) if path.exists() else {}


def render(active):
    key_table, signing_table = [], []
    for host, selector in sorted(active.items()):
        key_table.append(f'{host} {host}:{selector}:{key_path(host, selector)}\n')
        signing_table.append(f'{host} {host}\n')
    return {
        STATE / 'KeyTable': ''.join(key_table).encode(),
        STATE / 'SigningTable': ''.join(signing_table).encode(),
        STATE / 'guard.py': (ROOT / 'services/mail/dkim-guard.py').read_bytes(),
        STATE / 'opendkim.conf': f'''Mode s
Socket local:{SOCKET}
Syslog yes
SyslogSuccess yes
Canonicalization relaxed/relaxed
SignatureAlgorithm rsa-sha256
OversignHeaders From
On-SignatureError tempfail
KeyTable file:{STATE}/KeyTable
SigningTable file:{STATE}/SigningTable
MacroList csl:{{auth_authen}}
'''.encode(),
        STATE / 'active.json': (json.dumps(active, sort_keys=True) + '\n').encode(),
    }


def verify_postfix(attached):
    for setting in ('smtpd_milters', 'smtpd_milter_maps', 'non_smtpd_milters'):
        if run('/usr/sbin/postconf', '-h', setting):
            raise ValueError(f'Existing Postfix {setting} needs a separate migration.')
    overrides = dict(line.split(' = ', 1) for line in run('/usr/sbin/postconf', '-P').splitlines() if ' = ' in line)
    for setting, value in MIL.items():
        if overrides.get(setting) != (value if attached else None):
            raise ValueError('Existing submission Milter settings differ from managed DKIM state.')
    if 'submission/inet/smtpd_milter_maps' in overrides or '{auth_authen}' not in (
            overrides.get('submission/inet/milter_mail_macros') or run('/usr/sbin/postconf', '-h', 'milter_mail_macros')).split():
        raise ValueError('Submission must provide the authenticated mailbox to the DKIM Milter.')
    service = run('/usr/sbin/postconf', '-M', 'submission/inet').split()
    if (service[:5] != ['submission', 'inet', 'n', '-', 'n']
            or overrides.get('submission/inet/smtpd_sasl_auth_enable') != 'yes'
            or overrides.get('submission/inet/smtpd_sender_restrictions') != 'reject_authenticated_sender_login_mismatch'):
        raise ValueError('Run the managed mail setup before enabling DKIM on submission.')


def signer_ready(path):
    for _ in range(40):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            try:
                connection.settimeout(0.25)
                connection.connect(path)
                return
            except OSError:
                time.sleep(0.1)
    raise RuntimeError(f'DKIM service did not open {path}. Check journalctl -u almapanel-dkim -u almapanel-dkim-guard.')


def configure_signer():
    run('/usr/sbin/opendkim', '-n', '-x', str(STATE / 'opendkim.conf'))
    run('/usr/bin/systemctl', 'restart', *UNITS)
    signer_ready(GUARD)
    signer_ready(SOCKET)
    run('/usr/bin/systemctl', 'enable', *UNITS)


def postfix_attach(attach):
    for setting, value in MIL.items():
        if attach:
            run('/usr/sbin/postconf', '-P', f'{setting}={value}')
        else:
            run('/usr/sbin/postconf', '-PX', setting)
    run('/usr/sbin/postfix', 'check')
    run('/usr/sbin/postfix', 'reload')


def apply(previous, active, gid):
    if previous == active:
        return
    verify_postfix(bool(previous))
    files = render(active)
    units = {UNIT_DIR / unit: (ROOT / 'services/systemd' / unit).read_bytes() for unit in UNITS}
    for path, value in units.items():
        if path.exists() and path.read_bytes() != value:
            raise ValueError(f'{path} differs from the packaged unit. Review it before proceeding.')
    original = {path: path.read_bytes() if path.exists() else None for path in files}
    master = POSTFIX.read_bytes()
    master_stat = POSTFIX.stat()
    new_units = {path: value for path, value in units.items() if not path.exists()}
    postfix_changed = False
    try:
        if active:
            if new_units:
                for path, value in new_units.items():
                    put(path, value, mode=0o644)
                run('/usr/bin/systemctl', 'daemon-reload')
            for path, value in files.items():
                if path.name != 'active.json':
                    put(path, value, gid=gid)
            configure_signer()
        if bool(previous) != bool(active):
            postfix_changed = True
            postfix_attach(bool(active))
        if not active:
            run('/usr/bin/systemctl', 'disable', '--now', *UNITS)
            for path in files.keys() - {STATE / 'active.json'}:
                path.unlink(missing_ok=True)
        put(STATE / 'active.json', files[STATE / 'active.json'], mode=0o600)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        try:
            for path, value in original.items():
                if value is None:
                    path.unlink(missing_ok=True)
                elif path.name == 'active.json':
                    put(path, value, mode=0o600)
                else:
                    put(path, value, gid=gid)
            if previous:
                configure_signer()
            if postfix_changed:
                put(POSTFIX, master, mode=master_stat.st_mode & 0o777, gid=master_stat.st_gid)
                run('/usr/sbin/postfix', 'reload')
            if not previous:
                installed = [path.name for path in units if path.exists()]
                if installed:
                    run('/usr/bin/systemctl', 'disable', '--now', *installed)
                if new_units:
                    for path in new_units:
                        path.unlink(missing_ok=True)
                    run('/usr/bin/systemctl', 'daemon-reload')
        except (OSError, RuntimeError, subprocess.SubprocessError) as rollback:
            raise RuntimeError(f'{error}; DKIM rollback also failed: {rollback}') from rollback
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('generate', 'show', 'activate', 'disable', 'status'):
        cmd = sub.add_parser(action)
        if action != 'status':
            cmd.add_argument('domain')
        if action in ('generate', 'show', 'activate'):
            cmd.add_argument('selector')
    args = parser.parse_args(argv)
    if os.geteuid() != 0 or not (MAIL / 'profile.json').is_file():
        parser.exit(1, 'Run as root on a host with managed mail installed.\n')
    os.umask(0o077)
    try:
        with (MAIL / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            active = read_active()
            if args.action == 'status':
                print(json.dumps(active, sort_keys=True))
                return
            host = args.domain
            name = identifiers(host, getattr(args, 'selector', 'validate'))
            if args.action == 'disable' and host not in active:
                print(f'{host} is not signing.')
                return
            gid = grp.getgrnam('opendkim').gr_gid
            STATE.mkdir(mode=0o750, exist_ok=True)
            os.chown(STATE, 0, gid)
            STATE.chmod(0o750)
            if args.action == 'disable':
                apply(active, {k: v for k, v in active.items() if k != host}, gid)
                print(f'{host} is not signing. Keep its old DNS key through the delivery overlap.')
                return
            key = key_path(host, args.selector)
            if args.action == 'generate':
                generate(key, gid)
            if not key.is_file():
                raise ValueError('Generate this selector first.')
            record = txt_record(key)
            if args.action == 'activate':
                if run('/usr/sbin/postmap', '-q', host, 'texthash:/etc/postfix/almapanel/domains') != '1':
                    raise ValueError('Enable local mail for this domain before activating DKIM.')
                if not matches_dns(run('/usr/bin/dig', '+short', '+time=3', '+tries=2', name + '.', 'TXT'), record):
                    raise ValueError(f'Publish the matching, unambiguous TXT record for {name} before activating.')
                apply(active, {**active, host: args.selector}, gid)
                print(f'{host} is signing with {args.selector}.')
            else:
                print(f'Name: {name}\nType: TXT\nValue: {record}')
    except BlockingIOError:
        parser.exit(1, 'Mail maintenance is in progress. Try again shortly.\n')
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f'DKIM operation stopped: {error}\n')


if __name__ == '__main__':
    main()
