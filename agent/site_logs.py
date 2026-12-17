# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Account-scoped views of the managed Nginx access and error logs.

Logs live in a root-owned directory that tenants cannot write. Every reader
opens files with O_NOFOLLOW, accepts only regular single-link files owned by
root or the web server, and bounds the bytes it decompresses and parses.
"""
from collections import Counter
from datetime import datetime, timezone
import base64
import gzip
import json
import os
import pwd
import re
import stat
import time
from urllib.parse import urlsplit

from backend.core import domain, name
from agent import metrics

WEB_USER = os.environ.get('ALMA_WEB_USER', 'www-data')
MAX_FILES = 15
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 96 * 1024 * 1024
CHUNK = 512 * 1024
ROTATED = re.compile(r'(?:\.([1-9][0-9]?)(\.gz)?)?\Z')
ASSET = re.compile(r'\.(?:css|js|mjs|map|png|jpe?g|gif|webp|avif|svg|ico|woff2?|ttf|otf|eot|mp4|webm|mp3|ogg|pdf|zip|txt|xml|json)\Z', re.I)
BOT = re.compile(r'bot|crawl|spider|slurp|fetch|monitor|preview|curl|wget|python-requests|httpclient', re.I)
ERROR_LINE = re.compile(r'(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) \[(\w+)\] \d+#\d+: (?:\*\d+ )?(.*)\Z')


def trusted_owner(uid):
    allowed = {0}
    try:
        allowed.add(pwd.getpwnam(WEB_USER).pw_uid)
    except KeyError:
        pass
    return uid in allowed


def base_name(account, host, kind):
    name(account)
    domain(host)
    if kind not in ('access', 'error'):
        raise ValueError('Choose the access or error log.')
    return f'{account}--{host}' + ('.log' if kind == 'access' else '.error.log')


def error_path(account, host):
    return metrics.LOG_DIR / base_name(account, host, 'error')


def inventory(account, host, kind):
    """Current and rotated log files, newest first."""
    stem = base_name(account, host, kind)
    found = []
    try:
        names = os.listdir(metrics.LOG_DIR)
    except FileNotFoundError:
        return []
    for entry in names:
        if not entry.startswith(stem):
            continue
        match = ROTATED.fullmatch(entry[len(stem):])
        if not match:
            continue
        details = os.stat(metrics.LOG_DIR / entry, follow_symlinks=False)
        if not stat.S_ISREG(details.st_mode) or details.st_nlink != 1 or not trusted_owner(details.st_uid):
            continue
        found.append({'file': entry, 'generation': int(match.group(1) or 0), 'compressed': bool(match.group(2)),
                      'bytes': details.st_size, 'modified': int(details.st_mtime)})
    return sorted(found, key=lambda item: item['generation'])[:MAX_FILES]


def open_log(entry):
    fd = os.open(metrics.LOG_DIR / entry, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    details = os.fstat(fd)
    if not stat.S_ISREG(details.st_mode) or details.st_nlink != 1 or not trusted_owner(details.st_uid):
        os.close(fd)
        raise ValueError('Managed log has unexpected ownership or type.')
    return fd, details


def read_file(item, budget):
    """Bounded contents of one log file, oldest line first."""
    fd, details = open_log(item['file'])
    with os.fdopen(fd, 'rb') as raw:
        if item['compressed']:
            with gzip.GzipFile(fileobj=raw) as stream:
                data = stream.read(min(budget, MAX_FILE_BYTES) + 1)
            if len(data) > min(budget, MAX_FILE_BYTES):
                data = data[-min(budget, MAX_FILE_BYTES):]
                data = data[data.find(b'\n') + 1:]
            return data
        limit = min(budget, MAX_FILE_BYTES)
        start = max(0, details.st_size - limit)
        raw.seek(start)
        data = raw.read(limit)
        return data[data.find(b'\n') + 1:] if start else data


def lines(account, host, kind, *, files=MAX_FILES, budget=MAX_TOTAL_BYTES):
    """Yield raw lines newest first across the current and rotated logs."""
    for item in inventory(account, host, kind)[:files]:
        if budget <= 0:
            return
        data = read_file(item, budget)
        budget -= len(data)
        yield from reversed(data.splitlines())


def requests(account, host, **limits):
    for line in lines(account, host, 'access', **limits):
        try:
            row = json.loads(line)
            row['status'] = int(row['status'])
            row['bytes'] = int(row['bytes'])
            row['when'] = datetime.fromisoformat(row['time'])
        except (ValueError, KeyError, TypeError):
            continue
        yield row


def clean(value, limit=512):
    return str(value or '')[:limit]


def visitors(account, host, query=''):
    if not isinstance(query, str) or len(query) > 120:
        raise ValueError('Search with up to 120 characters.')
    needle = query.lower()
    result = []
    scanned = 0
    for row in requests(account, host, files=2, budget=16 * 1024 * 1024):
        scanned += 1
        record = {'time': row['time'], 'client': clean(row.get('client'), 64), 'method': clean(row.get('method'), 16),
                  'path': clean(row.get('path')), 'status': row['status'], 'bytes': row['bytes'],
                  'referrer': clean(row.get('referer')), 'agent': clean(row.get('agent'), 300),
                  'user': clean(row.get('user'), 64)}
        if needle and not any(needle in str(value).lower() for value in record.values()):
            continue
        result.append(record)
        if len(result) >= 250:
            break
    return {'domain': host, 'visitors': result, 'scanned': scanned}


def errors(account, host):
    entries = []
    for line in lines(account, host, 'error', files=3, budget=8 * 1024 * 1024):
        match = ERROR_LINE.fullmatch(line.decode('utf-8', 'replace'))
        if not match:
            continue
        stamp, level, message = match.groups()
        client = re.search(r', client: ([0-9a-fA-F:.]{2,45})', message)
        request = re.search(r', request: "([^"]{1,600})"', message)
        text = message.split(', client: ')[0]
        entries.append({'time': stamp, 'level': level, 'message': text[:800],
                        'client': client.group(1) if client else '',
                        'request': request.group(1) if request else ''})
        if len(entries) >= 200:
            break
    return {'domain': host, 'errors': entries}


def day_of(when):
    return when.astimezone(timezone.utc).strftime('%Y-%m-%d')


def bandwidth(account, hosts):
    sites = []
    for host in hosts:
        days = Counter()
        for row in requests(account, host):
            days[day_of(row['when'])] += row['bytes']
        sites.append({'domain': host, 'days': [{'day': day, 'bytes': total} for day, total in sorted(days.items())],
                      'total': sum(days.values())})
    month = time.strftime('%Y-%m', time.gmtime())
    return {'sites': sites, 'month': month,
            'month_total': sum(day['bytes'] for site in sites for day in site['days'] if day['day'].startswith(month)),
            'retention_days': MAX_FILES - 1}


def referrer_host(value, host):
    if not value or value == '-':
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    other = (parsed.hostname or '').lower()
    if not other or other == host or other.endswith('.' + host):
        return None
    return other[:253]


def statistics(account, host):
    days = {}
    pages, referrers, statuses, browsers = Counter(), Counter(), Counter(), Counter()
    for row in requests(account, host):
        key = day_of(row['when'])
        entry = days.setdefault(key, {'hits': 0, 'pages': 0, 'bytes': 0, 'visitors': set()})
        agent = clean(row.get('agent'), 300)
        entry['hits'] += 1
        entry['bytes'] += row['bytes']
        statuses[str(row['status'])[0] + 'xx'] += 1
        path = clean(row.get('path'))
        if row['status'] < 400 and not ASSET.search(path):
            entry['pages'] += 1
            if not BOT.search(agent):
                entry['visitors'].add((row.get('client'), agent))
                pages[path] += 1
        origin = referrer_host(row.get('referer'), host)
        if origin:
            referrers[origin] += 1
        browsers['Automated' if BOT.search(agent) else browser_family(agent)] += 1
    return {'domain': host,
            'days': [{'day': day, 'hits': item['hits'], 'pages': item['pages'], 'bytes': item['bytes'],
                      'visitors': len(item['visitors'])} for day, item in sorted(days.items())],
            'top_pages': pages.most_common(15), 'top_referrers': referrers.most_common(15),
            'statuses': dict(sorted(statuses.items())), 'browsers': browsers.most_common(8)}


def browser_family(agent):
    for label, needle in (('Edge', 'Edg/'), ('Opera', 'OPR/'), ('Chrome', 'Chrome/'), ('Firefox', 'Firefox/'),
                          ('Safari', 'Safari/')):
        if needle in agent:
            return label
    return 'Other' if agent and agent != '-' else 'Unknown'


def download(account, host, request):
    """Chunked download pinned to the inode and size seen on the first chunk."""
    entry = request.get('file')
    if not isinstance(entry, str) or entry not in {item['file'] for kind in ('access', 'error')
                                                   for item in inventory(account, host, kind)}:
        raise ValueError('Log file not found.')
    offset = request.get('offset', 0)
    revision = request.get('revision') or ''
    if type(offset) is not int or offset < 0:
        raise ValueError('Invalid download offset.')
    fd, details = open_log(entry)
    with os.fdopen(fd, 'rb') as stream:
        if offset or revision:
            try:
                inode, size = (int(part) for part in revision.split(':'))
            except ValueError:
                raise ValueError('Restart the download.') from None
            if inode != details.st_ino or size > details.st_size:
                raise ValueError('The log rotated during the download. Restart it.')
        else:
            inode, size = details.st_ino, details.st_size
        if size > 512 * 1024 * 1024 or offset > size:
            raise ValueError('Log exceeds the download limit.')
        stream.seek(offset)
        data = stream.read(min(CHUNK, size - offset))
    return {'content': base64.b64encode(data).decode(), 'size': size, 'revision': f'{inode}:{size}',
            'done': offset + len(data) >= size}


def files_view(account, host):
    return {'domain': host, 'files': [{**item, 'kind': kind} for kind in ('access', 'error')
                                      for item in inventory(account, host, kind)]}
