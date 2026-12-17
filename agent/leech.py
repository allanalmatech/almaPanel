# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Leech Protection: lock a Directory Privacy login shared too widely.

For each protected folder with a limit, enforce() counts the distinct client
addresses that signed in successfully during the last two hours, using the
user field of the managed access log. Above the limit the login is locked by
disabling its password hash; the website owner unlocks it in the panel, and a
new password also unlocks it. almapanel-leech.timer calls enforce through the
broker every five minutes.
"""
from datetime import datetime, timedelta, timezone
import grp
import os

from agent import site_logs, site_security

WINDOW = timedelta(hours=2)


def limit(value):
    if value in (None, 0):
        return None
    if type(value) is not int or not 2 <= value <= 50:
        raise ValueError('Allow between 2 and 50 addresses, or 0 to turn Leech Protection off.')
    return value


def credential(host, rule):
    return site_security.AUTH_ROOT / host / (rule['id'] + '.passwd')


def set_locked(host, rule, locked, atomic, web_user):
    path = credential(host, rule)
    line = path.read_text().strip()
    username, _, digest = line.partition(':')
    if username != rule['username'] or not digest:
        raise ValueError('The protected folder’s password file is not in the expected format.')
    digest = digest.lstrip('!')
    atomic(path, f"{username}:{'!' if locked else ''}{digest}\n", 0o640, group=grp.getgrnam(web_user).gr_gid)


def addresses(account, host, rule, now):
    since = now - WINDOW
    seen = set()
    prefix = rule['path'].rstrip('/') + '/' if rule['path'] != '/' else '/'
    for row in site_logs.requests(account, host, files=2, budget=16 * 1024 * 1024):
        if row['when'] < since:
            break
        path = row.get('path', '')
        if (row.get('user') == rule['username'] and row['status'] < 400 and
                (path + '/').startswith(prefix)):
            seen.add(row.get('client'))
    return seen


def enforce(data, atomic, persist, web_user, now=None):
    now = now or datetime.now(timezone.utc)
    locked = []
    for account, meta in data.items():
        if meta.get('state') != 'active':
            continue
        for host, site in meta.get('sites', {}).items():
            for path, rule in site.get('privacy', {}).items():
                maximum = rule.get('leech')
                if not maximum or rule.get('locked'):
                    continue
                if len(addresses(account, host, {**rule, 'path': path}, now)) > maximum:
                    set_locked(host, rule, True, atomic, web_user)
                    rule['locked'] = int(now.timestamp())
                    locked.append(f'{host}{path}')
    if locked:
        persist()
    return {'locked': locked}


def manage(operation, account, data, args, atomic, persist, web_user):
    from backend.core import domain
    meta = data[account]
    host = domain(args.get('domain'))
    if host not in meta['domains']:
        raise ValueError('Domain does not belong to this account.')
    rules = meta.get('sites', {}).get(host, {}).get('privacy', {})
    if operation == 'leech.list':
        return {'domain': host, 'rules': [{'path': path, 'username': rule['username'], 'limit': rule.get('leech'),
                                            'locked': rule.get('locked')} for path, rule in sorted(rules.items())]}
    path = site_security.rules_path(args.get('path'))
    if path not in rules:
        raise ValueError('Protected folder not found. Add it in Directory Privacy first.')
    rule = rules[path]
    if operation == 'leech.set':
        value = limit(args.get('limit'))
        if value is None:
            rule.pop('leech', None)
        else:
            rule['leech'] = value
        persist()
        return {'message': 'Leech Protection saved.' if value else 'Leech Protection turned off for this folder.'}
    if operation == 'leech.unlock':
        if not rule.get('locked'):
            return {'message': 'This login is not locked.'}
        set_locked(host, rule, False, atomic, web_user)
        rule.pop('locked', None)
        persist()
        return {'message': 'Login unlocked. Consider changing its password in Directory Privacy.'}
    raise ValueError('Leech Protection operation not allowed.')
