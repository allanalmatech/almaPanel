# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""ModSecurity with the OWASP Core Rule Set, per website.

installer/enable-modsecurity.sh installs the Nginx connector and the rule set
(Ubuntu 24.04) and writes PROFILE and the shared rules file. Each website
chooses off, detection only (log) or on (block), and may disable rules by ID.
Directives are rendered only when the profile exists, so Nginx never sees an
unknown directive.
"""
import json
import os
from pathlib import Path
import re

from backend.core import domain

PROFILE = Path('/etc/almapanel/modsecurity/profile.json')
RULES = Path('/etc/almapanel/modsecurity/main.conf')
AUDIT = Path('/var/log/almapanel-modsec/audit.log')
MODES = ('off', 'detect', 'on')
MAX_DISABLED = 50
MAX_AUDIT_BYTES = 4 * 1024 * 1024


def available():
    return PROFILE.is_file()


def settings(value):
    if not isinstance(value, dict) or value.get('mode') not in MODES:
        raise ValueError('Choose off, detection only or on.')
    disabled = value.get('disabled_rules', [])
    if not isinstance(disabled, list) or len(disabled) > MAX_DISABLED:
        raise ValueError(f'Disable at most {MAX_DISABLED} rules.')
    ids = set()
    for item in disabled:
        text = str(item).strip()
        if not re.fullmatch(r'[1-9][0-9]{2,6}', text):
            raise ValueError(f'{text[:20]} is not a rule ID.')
        ids.add(int(text))
    return {'mode': value['mode'], 'disabled_rules': sorted(ids)}


def render(site):
    """Server-level directives for one website."""
    config = site.get('modsecurity')
    if not config or config.get('mode', 'off') == 'off' or not available():
        return ''
    lines = [' modsecurity on;', f' modsecurity_rules_file {RULES};']
    inline = []
    if config['mode'] == 'detect':
        inline.append('SecRuleEngine DetectionOnly')
    if config.get('disabled_rules'):
        inline.append('SecRuleRemoveById ' + ' '.join(str(int(rule)) for rule in config['disabled_rules']))
    if inline:
        lines.append(" modsecurity_rules '" + '\n'.join(inline) + "';")
    return '\n'.join(lines) + '\n'


def events(host, limit=100):
    """Recent audit entries for one website, newest first."""
    domain(host)
    try:
        fd = os.open(AUDIT, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return []
    with os.fdopen(fd, 'rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        stream.seek(max(0, size - MAX_AUDIT_BYTES))
        data = stream.read(MAX_AUDIT_BYTES)
    found = []
    for line in reversed(data.splitlines()):
        try:
            transaction = json.loads(line)['transaction']
        except (ValueError, KeyError, TypeError):
            continue
        request = transaction.get('request', {})
        headers = {key.lower(): value for key, value in (request.get('headers') or {}).items()}
        if str(headers.get('host', '')).split(':')[0].lower() != host:
            continue
        messages = []
        for message in transaction.get('messages', [])[:10]:
            details = message.get('details', {})
            messages.append({'rule': str(details.get('ruleId', ''))[:10], 'message': str(message.get('message', ''))[:300]})
        found.append({'time': str(transaction.get('time_stamp', ''))[:40], 'client': str(transaction.get('client_ip', ''))[:45],
                      'request': f"{str(request.get('method', ''))[:10]} {str(request.get('uri', ''))[:300]}",
                      'status': (transaction.get('response') or {}).get('http_code'), 'messages': messages})
        if len(found) >= limit:
            break
    return found
