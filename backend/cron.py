# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Cron jobs with standard five-field schedules: PHP scripts and shell commands.

Schedules use minute, hour, day of month, month and day of week, with lists,
ranges, steps, month and weekday names, and @hourly/@daily/@weekly/@monthly/
@yearly. As in Vixie cron, when both day fields are restricted a day matches
either of them. Times are evaluated in the job's IANA time zone.
"""
from datetime import datetime, timedelta, timezone
import json
import re
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend import core as c

FIELDS = (('minute', 0, 59), ('hour', 0, 23), ('day', 1, 31), ('month', 1, 12), ('weekday', 0, 6))
NAMES = {3: ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'],
         4: ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat']}
MACROS = {'@hourly': '0 * * * *', '@daily': '0 0 * * *', '@midnight': '0 0 * * *', '@weekly': '0 0 * * 0',
          '@monthly': '0 0 1 * *', '@yearly': '0 0 1 1 *', '@annually': '0 0 1 1 *'}
MAX_JOBS = 20
MIN_SPACING = 5 * 60


def parse_field(text, index):
    _, low, high = FIELDS[index]
    values = set()
    for part in text.lower().split(','):
        match = re.fullmatch(r'(\*|[a-z0-9]+(?:-[a-z0-9]+)?)(?:/([0-9]{1,2}))?', part)
        if not match:
            raise c.Problem(f'Invalid {FIELDS[index][0]} field: {text[:20]}')
        span, step = match.group(1), int(match.group(2) or 1)

        def number(token):
            if index in NAMES and token in NAMES[index]:
                return NAMES[index].index(token) + (1 if index == 3 else 0)
            if not token.isdigit():
                raise c.Problem(f'Invalid {FIELDS[index][0]} value: {token[:10]}')
            value = int(token)
            return 0 if index == 4 and value == 7 else value
        if span == '*':
            start, end = low, high
        elif '-' in span:
            start, end = (number(token) for token in span.split('-'))
        else:
            start = end = number(span)
            if match.group(2):
                end = high
        if not (low <= start <= high and low <= end <= high and start <= end) or step < 1:
            raise c.Problem(f'{FIELDS[index][0].capitalize()} values must be {low}–{high}.')
        values.update(range(start, end + 1, step))
    return values


def parse(expression):
    if not isinstance(expression, str) or len(expression) > 100:
        raise c.Problem('Enter a cron schedule such as */15 * * * * or @daily.')
    text = MACROS.get(expression.strip().lower(), expression.strip())
    parts = text.split()
    if len(parts) != 5:
        raise c.Problem('A cron schedule has five fields: minute hour day month weekday.')
    sets = [parse_field(part, index) for index, part in enumerate(parts)]
    return {'sets': sets, 'day_star': parts[2] == '*', 'weekday_star': parts[4] == '*'}


def matches(spec, moment):
    minute, hour, day, month, weekday = spec['sets']
    if moment.minute not in minute or moment.hour not in hour or moment.month not in month:
        return False
    day_ok = moment.day in day
    weekday_ok = (moment.isoweekday() % 7) in weekday
    if spec['day_star'] or spec['weekday_star']:
        return day_ok and weekday_ok
    return day_ok or weekday_ok


def zone(name):
    try:
        return ZoneInfo(name) if isinstance(name, str) and len(name) <= 64 else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def next_run(expression, zone_name, after):
    """The first matching minute strictly after `after` (a Unix time)."""
    spec = parse(expression)
    tz = zone(zone_name)
    if tz is None:
        raise c.Problem('Choose a valid time zone such as Africa/Kampala or UTC.')
    moment = datetime.fromtimestamp(after, tz).replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = moment + timedelta(days=366 * 5)
    while moment < limit:
        if moment.month not in spec['sets'][3]:
            moment = (moment.replace(day=1, hour=0, minute=0) + timedelta(days=32)).replace(day=1)
            continue
        day_ok = matches({**spec, 'sets': [set(range(60)), set(range(24))] + spec['sets'][2:]}, moment)
        if not day_ok:
            moment = moment.replace(hour=0, minute=0) + timedelta(days=1)
            continue
        if moment.hour not in spec['sets'][1]:
            moment = moment.replace(minute=0) + timedelta(hours=1)
            continue
        if moment.minute in spec['sets'][0]:
            # Convert back through UTC so daylight-saving gaps cannot produce a past time.
            return int(moment.astimezone(timezone.utc).timestamp())
        moment += timedelta(minutes=1)
    raise c.Problem('This schedule never runs.')


def spacing_ok(expression, zone_name):
    """Refuse schedules that run more often than every five minutes."""
    moment = next_run(expression, zone_name, int(time.time()))
    for _ in range(12):
        following = next_run(expression, zone_name, moment)
        if following - moment < MIN_SPACING:
            return False
        moment = following
    return True


def setup_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS cron_jobs (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        actor_id INTEGER NOT NULL REFERENCES users(id),
        kind TEXT NOT NULL CHECK(kind IN ('php', 'command')),
        target TEXT NOT NULL,
        expression TEXT NOT NULL,
        timezone TEXT NOT NULL,
        timeout INTEGER NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,
        next_run INTEGER NOT NULL,
        last_run INTEGER,
        created INTEGER NOT NULL
    )""")


def jobs(db, user, account, method, body, ip):
    if method == 'GET':
        return [dict(row) for row in db.execute(
            'SELECT id,kind,target,expression,timezone,timeout,enabled,next_run,last_run FROM cron_jobs WHERE account_id=? ORDER BY id',
            (account['id'],))]
    action = body.get('action')
    if action in ('delete', 'toggle', 'run', 'output'):
        row = db.execute('SELECT * FROM cron_jobs WHERE id=? AND account_id=?', (body.get('id'), account['id'])).fetchone()
        if not row:
            raise c.Problem('Cron job not found.', 404)
        if action == 'output':
            return c.rpc('cron.output', name=account['name'], job=row['id'])
        if action == 'delete':
            db.execute('DELETE FROM cron_jobs WHERE id=?', (row['id'],))
            c.audit(db, user['id'], 'cron.delete', row['id'], ip)
            return {'message': 'Cron job removed.'}
        if action == 'toggle':
            db.execute('UPDATE cron_jobs SET enabled=1-enabled WHERE id=?', (row['id'],))
            return {'message': 'Cron job paused.' if row['enabled'] else 'Cron job resumed.'}
        result = c.rpc('cron.exec', **payload(account, row))
        db.execute('UPDATE cron_jobs SET last_run=? WHERE id=?', (int(time.time()), row['id']))
        c.audit(db, user['id'], 'cron.run', row['id'], ip)
        return result
    if action != 'save':
        raise c.Problem('Choose a cron action.')
    kind = body.get('kind')
    target = body.get('target')
    expression = (body.get('expression') or '').strip()
    zone_name = body.get('timezone') or 'UTC'
    timeout = body.get('timeout', 300)
    if kind not in ('php', 'command') or not isinstance(target, str) or not 1 <= len(target) <= 1000 or '\n' in target or '\0' in target:
        raise c.Problem('Enter a PHP script path or a single-line command of up to 1000 characters.')
    if type(timeout) is not int or not 30 <= timeout <= 3600:
        raise c.Problem('Choose a time limit from 30 seconds to one hour.')
    if not spacing_ok(expression, zone_name):
        raise c.Problem('Schedules may run at most every five minutes.')
    if kind == 'php':
        target = c.rpc('cron.validate', name=account['name'], path=target)['path']
    db.execute('BEGIN IMMEDIATE')
    if db.execute('SELECT count(*) FROM cron_jobs WHERE account_id=?', (account['id'],)).fetchone()[0] >= MAX_JOBS:
        raise c.Problem(f'An account can have up to {MAX_JOBS} cron jobs.', 409)
    now = int(time.time())
    db.execute('''INSERT INTO cron_jobs(account_id,actor_id,kind,target,expression,timezone,timeout,next_run,created)
                  VALUES(?,?,?,?,?,?,?,?,?)''', (account['id'], user['id'], kind, target, expression, zone_name, timeout,
                                                 next_run(expression, zone_name, now), now))
    c.audit(db, user['id'], 'cron.save', account['id'], ip)
    return {'message': 'Cron job scheduled.'}


def payload(account, row):
    return {'name': account['name'], 'job': row['id'], 'kind': row['kind'], 'target': row['target'], 'timeout': row['timeout']}


def queue(db, now):
    """Start due jobs directly: the agent hands them to systemd and returns at once."""
    due = db.execute("""SELECT j.*, a.name FROM cron_jobs j JOIN accounts a ON a.id=j.account_id JOIN users u ON u.id=j.actor_id
                        WHERE a.state='active' AND u.enabled=1 AND j.enabled=1 AND j.next_run<=?
                        AND (u.role='admin' OR u.id=a.user_id OR (u.role='reseller' AND a.owner_id=u.id))
                        ORDER BY j.next_run LIMIT 20""", (now,)).fetchall()
    for row in due:
        try:
            upcoming = next_run(row['expression'], row['timezone'], now)
        except c.Problem:
            db.execute('UPDATE cron_jobs SET enabled=0 WHERE id=?', (row['id'],))
            continue
        db.execute('UPDATE cron_jobs SET next_run=?, last_run=? WHERE id=?', (upcoming, now, row['id']))
        try:
            c.rpc('cron.exec', **payload({'name': row['name']}, row))
        except c.Problem as error:
            c.audit(db, row['actor_id'], 'cron.failed', json.dumps({'job': row['id'], 'error': str(error)[:200]}), 'worker')
