# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Remote Database Access: let chosen addresses reach an account's MariaDB users.

Each account keeps a list of allowed IP addresses or IPv4 networks. For every
MariaDB user of the account, sync() recreates `user`@`host` entries that copy
the local entry's authentication and database grants, and drops entries that
are no longer wanted. Recreating instead of patching keeps remote grants exactly
equal to local grants after every rename, password change, grant or revoke.

PostgreSQL remote access is not offered: its tenant authentication rules are
guarded by a fixed rule count, and changing them needs a separate review.
"""
import ipaddress
import json
from pathlib import Path
import re
import subprocess

from agent import databases
from backend.core import name

PROFILE = Path('/etc/almapanel/remote-databases.json')
NFT_FILE = Path('/etc/almapanel/remote-databases.nft')
MAX_HOSTS = 10
CREATE = re.compile(r"CREATE USER `([a-z0-9_]{1,63})`@`localhost` IDENTIFIED "
                    r"(BY PASSWORD '\*[0-9A-F]{40}'|VIA ed25519 USING '[A-Za-z0-9+/]{43}')\Z")
GRANT = re.compile(r"GRANT ([A-Z ,]{3,400}) ON `([a-z0-9_\\]{1,80})`\.\* TO `([a-z0-9_]{1,63})`@`localhost`\Z")
USAGE = re.compile(r"GRANT USAGE ON \*\.\* TO `[a-z0-9_]{1,63}`@`localhost`(?: IDENTIFIED .*)?\Z")


def profile():
    if not PROFILE.is_file():
        return None
    item = json.loads(PROFILE.read_text())
    return {'firewall': item.get('firewall') is True, 'require_tls': item.get('require_tls') is True}


def host(value):
    """Return (display value, MariaDB host string) for an address or IPv4 network."""
    if not isinstance(value, str) or not 2 <= len(value.strip()) <= 49:
        raise ValueError('Enter an IP address or an IPv4 network such as 203.0.113.0/24.')
    text = value.strip()
    try:
        network = ipaddress.ip_network(text, strict=True)
    except ValueError:
        raise ValueError(f'{text[:49]} is not an IP address or a network with no host bits set.') from None
    if network.is_loopback or network.is_unspecified or network.is_multicast or network.is_link_local:
        raise ValueError('Loopback, unspecified, link-local and multicast addresses are not allowed.')
    if network.version == 6:
        if network.prefixlen != 128:
            raise ValueError('Enter single IPv6 addresses. MariaDB accepts networks only for IPv4.')
        return str(network.network_address), str(network.network_address)
    if network.prefixlen < 16:
        raise ValueError('IPv4 networks larger than /16 are not allowed.')
    if network.prefixlen == 32:
        return str(network.network_address), str(network.network_address)
    return network.with_prefixlen, f'{network.network_address}/{network.netmask}'


def hosts(values):
    if not isinstance(values, list) or len(values) > MAX_HOSTS:
        raise ValueError(f'Enter at most {MAX_HOSTS} addresses or networks.')
    result = {}
    for value in values:
        shown, entry = host(value)
        result[shown] = entry
    return sorted(result)


def maria_users(meta):
    return sorted(user for user, entry in meta.get('database_users', {}).items() if entry.get('engine') == 'mariadb')


def quoted(user, entry):
    return f"'{databases.checked(user)}'@'{entry}'"


def batch_text(value):
    """Undo the escaping of mariadb --batch output (backslash, tab, newline)."""
    return re.sub(r'\\(.)', lambda match: {'t': '\t', 'n': '\n', '0': '\0'}.get(match.group(1), match.group(1)), value)


def local_definition(user, run, account):
    statement = databases.mariadb(run, f"SHOW CREATE USER {databases.maria_user(user)};").strip()
    match = CREATE.fullmatch(statement)
    if not match or match.group(1) != user:
        raise ValueError(f'Database user {user} uses an authentication method that cannot be copied to remote hosts.')
    grants = []
    for line in databases.mariadb(run, f'SHOW GRANTS FOR {databases.maria_user(user)};').splitlines():
        line = line.strip()
        if not line or USAGE.fullmatch(line):
            continue
        found = GRANT.fullmatch(line)
        if not found or found.group(3) != user:
            raise ValueError(f'Database user {user} has a grant that remote access cannot copy.')
        privileges = [item.strip() for item in found.group(1).split(',')]
        if privileges != [databases.ALL] and any(item not in databases.MARIA_PRIVILEGES for item in privileges):
            raise ValueError(f'Database user {user} has a privilege that remote access cannot copy.')
        target = batch_text(found.group(2))
        if (not re.fullmatch(r'(?:[a-z0-9]|\\_)+', target) or
                not target.replace('\\_', '_').startswith(name(account) + '_')):
            raise ValueError(f'Database user {user} has a grant outside this account.')
        grants.append((found.group(1), target))
    return match.group(2), grants


def existing(account, run):
    prefix = name(account) + '\\_'
    output = databases.mariadb(run, f"SELECT User, Host FROM mysql.user WHERE User LIKE '{prefix}%' AND Host <> 'localhost';")
    return {tuple(line.split('\t', 1)) for line in output.splitlines() if '\t' in line}


def sync(account, meta, run, settings=None):
    """Make remote entries match the account's users and allowed hosts."""
    settings = settings if settings is not None else profile()
    if 'mariadb' not in databases.installed():
        return
    wanted_hosts = [host(value)[1] for value in meta.get('remote_db_hosts', [])] if settings else []
    users = maria_users(meta)
    known = set(users)
    for user, entry in existing(account, run) | {(user, entry) for user in known for entry in wanted_hosts}:
        if not re.fullmatch(r'[a-z0-9_]{1,63}', user) or not re.fullmatch(r'[0-9a-f.:/]{2,49}', entry):
            continue
        databases.mariadb(run, f'DROP USER IF EXISTS {quoted(user, entry)};')
    tls = ' REQUIRE SSL' if settings and settings['require_tls'] else ''
    for user in users:
        if not wanted_hosts:
            break
        identified, grants = local_definition(user, run, account)
        for entry in wanted_hosts:
            databases.mariadb(run, f'CREATE USER {quoted(user, entry)} IDENTIFIED {identified}{tls};')
            for privileges, target in grants:
                databases.mariadb(run, f'GRANT {privileges} ON `{target}`.* TO {quoted(user, entry)};')


def firewall_rules(data):
    """nftables ruleset admitting only allowed addresses to the MariaDB port."""
    v4, v6 = set(), set()
    for meta in data.values():
        if meta.get('state') != 'active':
            continue
        for value in meta.get('remote_db_hosts', []):
            network = ipaddress.ip_network(host(value)[0])
            (v4 if network.version == 4 else v6).add(str(network))
    elements = lambda items: ('elements = { ' + ', '.join(sorted(items)) + ' }\n  ') if items else ''
    return ('table inet almapanel_db\ndelete table inet almapanel_db\n'
            'table inet almapanel_db {\n'
            f' set allowed4 {{ type ipv4_addr; flags interval;\n  {elements(v4)}}}\n'
            f' set allowed6 {{ type ipv6_addr; flags interval;\n  {elements(v6)}}}\n'
            ' chain input {\n  type filter hook input priority -5; policy accept;\n'
            '  iifname "lo" accept\n'
            '  tcp dport 3306 ip saddr @allowed4 accept\n'
            '  tcp dport 3306 ip6 saddr @allowed6 accept\n'
            '  tcp dport 3306 drop\n }\n}\n')


def apply_firewall(data, run, atomic, settings):
    if not settings or not settings['firewall']:
        return
    previous = NFT_FILE.read_text() if NFT_FILE.exists() else None
    atomic(NFT_FILE, firewall_rules(data), 0o600)
    try:
        run(['/usr/sbin/nft', '-c', '-f', str(NFT_FILE)], timeout=15)
        run(['/usr/sbin/nft', '-f', str(NFT_FILE)], timeout=15)
    except Exception:
        if previous is None:
            NFT_FILE.unlink(missing_ok=True)
        else:
            atomic(NFT_FILE, previous, 0o600)
        raise


def manage(operation, account, data, args, run, atomic, persist):
    meta = data[account]
    settings = profile()
    if operation == 'remote_db.list':
        return {'available': settings is not None and 'mariadb' in databases.installed(),
                'firewall': bool(settings and settings['firewall']),
                'require_tls': bool(settings and settings['require_tls']),
                'hosts': meta.get('remote_db_hosts', []), 'users': maria_users(meta)}
    if operation == 'remote_db.resync':
        try:
            sync(account, meta, run, settings)
            apply_firewall(data, run, atomic, settings)
        except subprocess.SubprocessError:
            databases.sql_error()
        return {'message': 'Remote database access synchronized.'}
    if operation != 'remote_db.save':
        raise ValueError('Remote database operation not allowed.')
    if not settings or 'mariadb' not in databases.installed():
        raise ValueError('The server administrator needs to enable remote MariaDB access first.')
    previous = meta.get('remote_db_hosts', [])
    meta['remote_db_hosts'] = hosts(args.get('hosts'))
    try:
        sync(account, meta, run, settings)
        apply_firewall(data, run, atomic, settings)
        persist()
    except Exception as error:
        meta['remote_db_hosts'] = previous
        try:
            sync(account, meta, run, settings)
            apply_firewall(data, run, atomic, settings)
        except Exception:
            pass
        if isinstance(error, subprocess.SubprocessError):
            databases.sql_error()
        raise
    return {'message': 'Remote database access saved.' if meta['remote_db_hosts'] else 'Remote database access removed.',
            'hosts': meta['remote_db_hosts']}
