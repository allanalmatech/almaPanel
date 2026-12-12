# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Read the administrator-selected DKIM key and report only public information."""
import json
from pathlib import Path
import re
import shlex
import subprocess

from backend.core import domain

STATE = Path('/etc/almapanel-dkim')
SELECTOR = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')


def selector_for(host):
    domain(host)
    try:
        current = json.loads((STATE / 'active.json').read_text()).get(host)
    except FileNotFoundError:
        return None
    if current is not None and (not isinstance(current, str) or not SELECTOR.fullmatch(current)
                                or len(f'{current}._domainkey.{host}') > 253):
        raise ValueError('The managed DKIM selector is invalid. Contact the server administrator.')
    return current


def check(host, run):
    from agent import dns
    result = {'name': 'DKIM', 'state': 'info', 'found': [], 'suggested': '',
              'detail': 'No managed selector is active. Ask the server administrator to enable DKIM.'}
    try:
        selector = selector_for(host)
        if not selector:
            return result
        label = f'{selector}._domainkey'
        key = STATE / f'{label}.{host}.pem'
        # OpenSSL prints only the public key. The private PEM never crosses the agent socket.
        public = run(['/usr/bin/openssl', 'pkey', '-in', str(key), '-pubout'], timeout=4)
        match = re.fullmatch(r'-----BEGIN PUBLIC KEY-----\s+([A-Za-z0-9+/=\r\n]+)\s*-----END PUBLIC KEY-----\s*', public)
        if not match:
            raise ValueError('Invalid DKIM public key output.')
        expected = 'v=DKIM1; k=rsa; p=' + ''.join(match[1].split())
        result.update(selector=selector, suggested=f'{label}.{host}. TXT "{expected}"')
        answers = dns.lookup_txt(host, label, run)
        found = []
        for line in answers:
            fields = line.split(None, 4)
            if len(fields) == 5 and fields[3] == 'TXT':
                text = ''.join(shlex.split(fields[4]))
                if re.search(r'(?:^|;)\s*(?:v\s*=\s*DKIM1|p\s*=)', text, re.IGNORECASE):
                    found.append(text)
        result['found'] = found
        if not found:
            result.update(state='fail', detail='The active selector’s TXT record was not found by the server resolver.')
        elif len(found) != 1 or re.sub(r'[ \t]', '', found[0]) != expected.replace(' ', ''):
            result.update(state='warn', detail='The published TXT record does not match the active selector, or more than one record was found.')
        else:
            result.update(state='pass', detail='DNS matches the active selector. Confirm signing with a message to an independent mailbox.')
    except (OSError, ValueError, subprocess.SubprocessError):
        result.update(state='warn', detail='Could not check the managed DKIM record. Try again or contact the server administrator.')
    return result
