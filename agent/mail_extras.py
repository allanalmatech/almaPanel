# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Address Importer, Mailing Lists, greylisting settings and held-mail review.

Mailing lists expand through the Postfix virtual alias map. Posting rules for
announcement and members-only lists, and greylisting, are enforced by the
almaPanel Postfix policy service (services/mail/policy-service.py), which reads
the JSON rendered by policy_config(). The Challenge-Response Filter holds mail
from senders that are not on a mailbox's allow list in a Held folder for review;
it never emails a challenge, because forged senders would receive it.
"""
import csv
from email.parser import BytesHeaderParser
from email.utils import parseaddr
import io
import os
from pathlib import Path
import re
import secrets
import stat

from backend.core import domain, name

# Readable by the policy service, which runs with the postfix group.
POLICY = Path('/etc/postfix/almapanel/policy.json')
MAX_LISTS = 10
MAX_MEMBERS = 200
MAX_POSTERS = 20
MAX_IMPORT = 50
MAX_ALLOW = 100
MAX_HELD = 200
HELD = '.Held'
NO_DIR_FOLLOW = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
MESSAGE_NAME = re.compile(r'[A-Za-z0-9._,:=-]{1,255}\Z')


# ---- Address Importer --------------------------------------------------------

def parse_import(text, local_address):
    """Rows of mailbox,address,password,quota_mib or forwarder,address,target."""
    if not isinstance(text, str) or len(text) > 200_000:
        raise ValueError('Upload a CSV file of up to 200 KB.')
    rows = []
    for number, row in enumerate(csv.reader(io.StringIO(text)), start=1):
        if not row or not ''.join(row).strip() or row[0].strip().startswith('#'):
            continue
        kind = row[0].strip().lower()
        if number == 1 and kind in ('type', 'kind'):
            continue
        cells = [cell.strip() for cell in row] + ['', '', '']
        try:
            if kind == 'mailbox':
                quota = int(cells[3]) if cells[3] else 256
                rows.append({'type': 'mailbox', 'address': local_address(cells[1].lower()), 'password': cells[2], 'quota_mib': quota})
            elif kind == 'forwarder':
                rows.append({'type': 'forwarder', 'address': local_address(cells[1].lower()), 'target': local_address(cells[2].lower())})
            else:
                raise ValueError('The first column must be mailbox or forwarder.')
        except ValueError as error:
            raise ValueError(f'Row {number}: {error}') from None
        if len(rows) > MAX_IMPORT:
            raise ValueError(f'Import up to {MAX_IMPORT} rows at a time.')
    if not rows:
        raise ValueError('The file has no mailbox or forwarder rows.')
    addresses = [row['address'] for row in rows]
    if len(set(addresses)) != len(addresses):
        raise ValueError('The file lists an address more than once.')
    return rows


def generated_password():
    return secrets.token_urlsafe(18)


# ---- Mailing lists -----------------------------------------------------------

def list_settings(value, local_address, state, list_address):
    if not isinstance(value, dict):
        raise ValueError('Supply the list settings.')
    mode = value.get('mode')
    if mode not in ('discussion', 'members', 'announcement'):
        raise ValueError('Choose a discussion, members-only or announcement list.')
    members = value.get('members')
    posters = value.get('posters', [])
    if not isinstance(members, list) or not 1 <= len(members) <= MAX_MEMBERS:
        raise ValueError(f'A list needs 1 to {MAX_MEMBERS} member addresses.')
    if not isinstance(posters, list) or len(posters) > MAX_POSTERS:
        raise ValueError(f'Choose up to {MAX_POSTERS} approved senders.')
    members = sorted({local_address(item.strip().lower()) for item in members if isinstance(item, str) and item.strip()})
    posters = sorted({local_address(item.strip().lower()) for item in posters if isinstance(item, str) and item.strip()})
    if mode == 'announcement' and not posters:
        raise ValueError('An announcement list needs at least one approved sender.')
    lists = state.get('lists', {})
    if any(member in lists or member == list_address for member in members):
        raise ValueError('A list cannot contain itself or another list.')
    description = value.get('description', '')
    if not isinstance(description, str) or len(description) > 200:
        raise ValueError('Use up to 200 characters for the description.')
    return {'mode': mode, 'members': members, 'posters': posters, 'description': description.strip()}


def policy_config(data):
    """Rules for the policy service: greylisted domains and list posting rules."""
    greylist, lists = set(), {}
    for account, meta in data.items():
        name(account)
        if meta.get('state') != 'active':
            continue
        state = meta.get('mail', {})
        if state.get('greylisting'):
            greylist.update(domain(host) for host in state.get('domains', []))
        for address, item in state.get('lists', {}).items():
            if item['mode'] != 'discussion':
                lists[address] = {'mode': item['mode'], 'posters': item['posters'], 'members': item['members']}
    return {'version': 1, 'greylist_domains': sorted(greylist), 'lists': dict(sorted(lists.items()))}


# ---- Challenge-Response Filter (held mail) -------------------------------------

def allow_list(values, local_address):
    """Addresses or @domain entries that skip the Held folder."""
    if not isinstance(values, list) or len(values) > MAX_ALLOW:
        raise ValueError(f'Use up to {MAX_ALLOW} allowed senders.')
    result = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            continue
        text = value.strip().lower()
        result.add('@' + domain(text[1:]) if text.startswith('@') else local_address(text))
    return sorted(result)


def held_folder(home, uid):
    """Open Maildir/.Held without following links; None when it does not exist yet."""
    fd = os.open(home, NO_DIR_FOLLOW)
    try:
        for part in ('Maildir', HELD):
            try:
                next_fd = os.open(part, NO_DIR_FOLLOW, dir_fd=fd)
            except FileNotFoundError:
                return None
            os.close(fd)
            fd = next_fd
            if os.fstat(fd).st_uid not in (uid, 0):
                raise ValueError('Unexpected ownership in the mail store.')
        result, fd = fd, None
        return result
    finally:
        if fd is not None:
            os.close(fd)


def held_messages(home, uid):
    folder = held_folder(home, uid)
    if folder is None:
        return []
    messages = []
    try:
        for sub in ('new', 'cur'):
            try:
                sub_fd = os.open(sub, NO_DIR_FOLLOW, dir_fd=folder)
            except FileNotFoundError:
                continue
            try:
                for entry in sorted(os.listdir(sub_fd))[:MAX_HELD * 2]:
                    if not MESSAGE_NAME.fullmatch(entry):
                        continue
                    fd = os.open(entry, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=sub_fd)
                    with os.fdopen(fd, 'rb') as stream:
                        info = os.fstat(stream.fileno())
                        if not stat.S_ISREG(info.st_mode):
                            continue
                        headers = BytesHeaderParser().parsebytes(stream.read(32768))
                    sender = parseaddr(str(headers.get('From', '')))[1].lower()
                    messages.append({'id': f'{sub}/{entry}', 'from': sender[:254], 'subject': str(headers.get('Subject', ''))[:200],
                                     'date': str(headers.get('Date', ''))[:64], 'bytes': info.st_size, 'received': int(info.st_mtime)})
            finally:
                os.close(sub_fd)
    finally:
        os.close(folder)
    return sorted(messages, key=lambda item: item['received'], reverse=True)[:MAX_HELD]


def release_held(home, uid, ids, *, delete=False):
    """Move chosen held messages to the inbox (Maildir/new), or delete them."""
    folder = held_folder(home, uid)
    if folder is None:
        return 0
    count = 0
    inbox = os.open(Path(home) / 'Maildir' / 'new', NO_DIR_FOLLOW) if not delete else None
    try:
        for item in ids:
            sub, _, entry = item.partition('/')
            if sub not in ('new', 'cur') or not MESSAGE_NAME.fullmatch(entry):
                continue
            sub_fd = os.open(sub, NO_DIR_FOLLOW, dir_fd=folder)
            try:
                if delete:
                    os.unlink(entry, dir_fd=sub_fd)
                else:
                    # Maildir names keep their flags after ':'; new/ must not carry them.
                    os.rename(entry, entry.split(':', 1)[0], src_dir_fd=sub_fd, dst_dir_fd=inbox)
                count += 1
            except FileNotFoundError:
                pass
            finally:
                os.close(sub_fd)
    finally:
        os.close(folder)
        if inbox is not None:
            os.close(inbox)
    return count


# ---- Encryption (GnuPG keys per mailbox) ----------------------------------------

GPG = '/usr/bin/gpg'
GPGCONF = '/usr/bin/gpgconf'
GPG_ROOT = Path('/var/lib/almapanel-gpg')
FINGERPRINT = re.compile(r'[0-9A-F]{40}\Z')
MAX_SECRET_KEYS = 3
MAX_PUBLIC_KEYS = 50


def keyring(account, email, uid, gid):
    """A short per-mailbox GnuPG home, so agent socket paths stay within Unix limits."""
    import hashlib
    GPG_ROOT.mkdir(mode=0o711, exist_ok=True)
    path = GPG_ROOT / hashlib.sha256(f'{name(account)}:{email}'.encode()).hexdigest()[:20]
    try:
        path.mkdir(mode=0o700)
        os.chown(path, uid, gid)
    except FileExistsError:
        info = os.lstat(path)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid:
            raise ValueError('Unexpected ownership of the mailbox keyring.') from None
    return path


def gpg(home, uid, gid, args, *, stdin=None, run):
    import subprocess
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(home), 'GNUPGHOME': str(home), 'LANG': 'C.UTF-8'}
    try:
        return run([GPG, '--homedir', str(home), '--batch', '--no-tty', '--no-greeting', '--no-permission-warning',
                    *args], input=stdin, timeout=60, user=uid, group=gid, extra_groups=[], env=env)
    except subprocess.CalledProcessError:
        raise ValueError('GnuPG rejected the operation. Check the key, passphrase and fingerprint.') from None
    finally:
        try:
            run([GPGCONF, '--homedir', str(home), '--kill', 'gpg-agent'], timeout=15, user=uid, group=gid,
                extra_groups=[], env=env)
        except Exception:
            pass


def list_keys(home, uid, gid, run):
    keys = {}
    for secret in (False, True):
        output = gpg(home, uid, gid, ['--with-colons', '--fixed-list-mode',
                                      '--list-secret-keys' if secret else '--list-keys'], run=run)
        current = None
        for line in output.splitlines():
            fields = line.split(':')
            if fields[0] in ('pub', 'sec'):
                current = {'secret': secret, 'algorithm': fields[3], 'created': int(fields[5] or 0),
                           'expires': int(fields[6]) if fields[6] else None, 'uids': [], 'revoked': fields[1] == 'r'}
            elif fields[0] == 'fpr' and current is not None and 'fingerprint' not in current:
                current['fingerprint'] = fields[9]
                existing = keys.get(fields[9])
                keys[fields[9]] = {**current, 'secret': secret or (existing or {}).get('secret', False)}
            elif fields[0] == 'uid' and current is not None and 'fingerprint' in current:
                keys[current['fingerprint']]['uids'].append(fields[9][:200])
    return sorted(keys.values(), key=lambda item: (not item['secret'], item['created']))


def passphrase(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 128 or any(ord(char) < 32 for char in value):
        raise ValueError('Use a passphrase of 12–128 characters.')
    return value


def key_operation(action, account, email, uid, gid, args, run):
    home = keyring(account, email, uid, gid)
    if action == 'keys':
        return {'keys': list_keys(home, uid, gid, run), 'available': os.path.exists(GPG)}
    if not os.path.exists(GPG):
        raise ValueError('GnuPG is not installed on the server.')
    keys = list_keys(home, uid, gid, run)
    if action == 'key_generate':
        if sum(item['secret'] for item in keys) >= MAX_SECRET_KEYS:
            raise ValueError('A mailbox can have up to 3 key pairs.')
        secret = passphrase(args.get('passphrase')) + '\n'
        loopback = ['--pinentry-mode', 'loopback', '--passphrase-fd', '0']
        gpg(home, uid, gid, [*loopback, '--quick-generate-key', f'<{email}>', 'ed25519', 'sign,cert', '2y'], stdin=secret, run=run)
        created = [item for item in list_keys(home, uid, gid, run) if item['secret'] and item['fingerprint']
                   not in {key['fingerprint'] for key in keys}]
        if len(created) != 1:
            raise ValueError('The key pair was not created.')
        gpg(home, uid, gid, [*loopback, '--quick-add-key', created[0]['fingerprint'], 'cv25519', 'encr', '2y'], stdin=secret, run=run)
        return {'message': 'Key pair created. Download the public key and share it with your contacts.',
                'fingerprint': created[0]['fingerprint']}
    if action == 'key_import':
        text = args.get('key')
        if (not isinstance(text, str) or len(text) > 100_000 or '-----BEGIN PGP PUBLIC KEY BLOCK-----' not in text
                or 'PRIVATE KEY' in text):
            raise ValueError('Paste an ASCII-armored public key block. Private keys cannot be imported here.')
        if len(keys) >= MAX_PUBLIC_KEYS:
            raise ValueError('A mailbox keyring can hold up to 50 keys.')
        gpg(home, uid, gid, ['--import-options', 'import-minimal', '--import'], stdin=text, run=run)
        return {'message': 'Public key imported.'}
    fingerprint = args.get('fingerprint')
    if not isinstance(fingerprint, str) or not FINGERPRINT.fullmatch(fingerprint) or \
            fingerprint not in {item['fingerprint'] for item in keys}:
        raise ValueError('Key not found in this mailbox keyring.')
    if action == 'key_export':
        if args.get('secret') is True:
            secret = passphrase(args.get('passphrase')) + '\n'
            armored = gpg(home, uid, gid, ['--pinentry-mode', 'loopback', '--passphrase-fd', '0', '--armor',
                                           '--export-secret-keys', fingerprint], stdin=secret, run=run)
        else:
            armored = gpg(home, uid, gid, ['--armor', '--export', fingerprint], run=run)
        if 'BEGIN PGP' not in armored:
            raise ValueError('The key could not be exported.')
        return {'key': armored, 'fingerprint': fingerprint}
    if action == 'key_delete':
        gpg(home, uid, gid, ['--yes', '--delete-secret-and-public-key', fingerprint], run=run)
        return {'message': 'Key deleted.'}
    raise ValueError('Key operation not allowed.')
