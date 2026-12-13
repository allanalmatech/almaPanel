# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Strict complete-account descriptor validation and empty-destination preflight."""
from contextlib import contextmanager
from copy import deepcopy
import fcntl
import json
import os
from pathlib import Path
import pwd
import secrets
import shutil
import sqlite3
import stat
import tempfile
import time
import zipfile

from agent import databases, dns, file_tools, mail, php_settings, runtimes, sftp_access, sites
from backend.core import domain, name
from installer import offsite_database

PANEL_DB = Path('/var/lib/almapanel/panel.sqlite3')
REGISTRY = Path('/var/lib/almapanel-agent/registry.json')
ACCOUNTS = Path('/srv/almapanel/accounts')
VMAIL = Path('/var/vmail')
AGENT_LOCK = REGISTRY.parent / 'lock'


def file_entry(value, label):
    if (not isinstance(value, dict) or not isinstance(value.get('path'), str)
            or not value['path'] or Path(value['path']).is_absolute() or '..' in Path(value['path']).parts
            or type(value.get('size')) is not int or value['size'] < 22
            or not isinstance(value.get('sha256'), str) or len(value['sha256']) != 64
            or any(char not in '0123456789abcdef' for char in value['sha256'])):
        raise ValueError(f'The complete-account {label} entry is invalid.')
    return value


def descriptor(manifest, account):
    account = name(account)
    if (not isinstance(manifest, dict) or manifest.get('format') != 4
            or manifest.get('scope') != 'complete-accounts' or not isinstance(manifest.get('accounts'), dict)):
        raise ValueError('Choose a complete-account format-4 snapshot.')
    value = manifest['accounts'].get(account)
    if not isinstance(value, dict) or value.get('state') not in ('active', 'suspended'):
        raise ValueError('That account is unavailable in the complete snapshot.')
    file_entry(value.get('website'), 'website')
    meta = value.get('registry')
    if not isinstance(meta, dict) or meta.get('state') != value['state']:
        raise ValueError('The account registry descriptor is invalid.')
    domains = meta.get('domains')
    if (not isinstance(domains, list) or len(domains) > 100
            or len(set(domains)) != len(domains)):
        raise ValueError('The account domain inventory is invalid.')
    domains = [domain(host) for host in domains]
    if meta.get('primary') not in (None, *domains):
        raise ValueError('The account primary domain is invalid.')
    configured = meta.get('sites', {})
    if not isinstance(configured, dict) or set(configured) - set(domains):
        raise ValueError('The account website inventory is invalid.')
    # Certificates and directory password files are not account snapshot members.
    sanitized = {**meta, 'state': 'suspended', 'sites': {}}
    for host in domains:
        raw = configured.get(host, {})
        if not isinstance(raw, dict) or raw.get('privacy'):
            raise ValueError('Remove directory privacy before taking a complete-account snapshot.')
        site = sites.settings({**sanitized, 'sites': {**sanitized['sites'], **configured}}, host, raw)
        site.pop('tls', None)
        site['force_https'] = False
        version = site.get('php_version')
        if version is not None and (not isinstance(version, str) or not runtimes.VERSION.fullmatch(version)):
            raise ValueError('The account PHP version inventory is invalid.')
        sanitized['sites'][host] = site
    apps = meta.get('apps', {})
    if not isinstance(apps, dict) or len(apps) > 32:
        raise ValueError('The account application inventory is invalid.')
    cleaned_apps = {}
    assigned = set()
    for app, raw in apps.items():
        runtimes.slug(app)
        if (not isinstance(raw, dict)
                or set(raw) != {'runtime', 'version', 'entry', 'domain', 'enabled'}
                or raw['runtime'] not in ('node', 'python')
                or not isinstance(raw['version'], str) or not runtimes.VERSION.fullmatch(raw['version'])
                or type(raw['enabled']) is not bool):
            raise ValueError('The account application inventory is invalid.')
        host = domain(raw['domain'])
        if (host not in domains or host in assigned
                or sanitized['sites'][host].get('kind', 'site') != 'site'
                or sanitized['sites'][host].get('application')):
            raise ValueError('The account application website assignment is invalid.')
        if raw['runtime'] == 'node':
            entry = runtimes.relative_file(raw['entry'], '.js')
        else:
            runtimes.python_entry(raw['entry'])
            entry = raw['entry']
        assigned.add(host)
        cleaned_apps[app] = {**raw, 'entry': entry, 'domain': host}
    for host, site in sanitized['sites'].items():
        expected = next((app for app, item in cleaned_apps.items() if item['domain'] == host), None)
        if site.get('proxy_app') != expected:
            raise ValueError('The account application website assignment is invalid.')
    sanitized['apps'] = cleaned_apps
    sanitized['php'] = php_settings.settings(meta.get('php') or php_settings.DEFAULTS)
    keys = meta.get('sftp_keys', [])
    if not isinstance(keys, list) or len(keys) > sftp_access.MAX_KEYS:
        raise ValueError('The account SFTP key inventory is invalid.')
    if any(not isinstance(item, dict) for item in keys):
        raise ValueError('The account SFTP key inventory is invalid.')
    sanitized['sftp_keys'] = [sftp_access.parse_key(item.get('key'), item.get('label')) for item in keys]
    credentials = value.get('database_credentials')
    inventory = meta.get('databases', {})
    users = meta.get('database_users', {})
    if not isinstance(credentials, list) or len(credentials) != len(inventory):
        raise ValueError('The account database recovery credentials are incomplete.')
    seen = set()
    recovery_users = set()
    for item in credentials:
        if not isinstance(item, dict):
            raise ValueError('The account database recovery credentials are invalid.')
        label = databases.label(item.get('label'))
        db = inventory.get(label)
        username = item.get('username')
        password = databases.new_password(item.get('password'))
        if (not db or db.get('engine') != item.get('engine') or db.get('name') != f'{account}_{label}'
                or username not in users or users[username].get('engine') != db['engine']
                or users[username].get('grants') != {label: [databases.ALL]} or label in seen
                or username in recovery_users):
            raise ValueError('The account database recovery credentials do not match its registry.')
        seen.add(label)
        recovery_users.add(username)
        item['password'] = password
    if set(users) != recovery_users:
        raise ValueError('Every managed database user must have complete recovery credentials.')
    zones = meta.get('zones', {})
    if not isinstance(zones, dict) or set(zones) - set(domains):
        raise ValueError('The account managed DNS inventory is invalid.')
    for host, zone in zones.items():
        dns.integer(zone.get('serial'), 1, 2**32 - 1)
        dns.records(zone.get('records'), host)
    if meta.get('mail'):
        file_entry(value.get('mail'), 'Maildir')
        mail.configuration({account: sanitized}, {'uid': 1, 'gid': 1})
    elif value.get('mail') is not None:
        raise ValueError('The complete-account Maildir entry is unexpected.')
    schedules = value.get('schedules', {})
    backup = schedules.get('backup') if isinstance(schedules, dict) else None
    php = schedules.get('php', []) if isinstance(schedules, dict) else None
    if (set(schedules) - {'backup', 'php'} or
            backup is not None and (not isinstance(backup, dict)
                                    or backup.get('interval_hours') not in (24, 168)
                                    or type(backup.get('retain')) is not int
                                    or not 1 <= backup['retain'] <= 10)
            or not isinstance(php, list) or len(php) > 10):
        raise ValueError('The account schedule inventory is invalid.')
    cleaned_php = []
    for item in php:
        path = item.get('path') if isinstance(item, dict) else None
        interval = item.get('interval_minutes') if isinstance(item, dict) else None
        if (not isinstance(path, str) or len(path) > 512 or path.startswith('/')
                or '..' in Path(path).parts or not path.lower().endswith('.php')
                or interval not in (15, 30, 60, 360, 1440)):
            raise ValueError('The account PHP schedule inventory is invalid.')
        cleaned_php.append({'path': path, 'interval_minutes': interval})
    value['schedules'] = {'backup': backup, 'php': cleaned_php}
    return {**value, 'registry': sanitized}


def snapshot_schedules(accounts, *, panel_db=PANEL_DB):
    """Capture portable schedule settings without source IDs or stale run times."""
    result = {account: {'backup': None, 'php': []} for account in accounts}
    with sqlite3.connect(panel_db) as db:
        for account in accounts:
            row = db.execute('''SELECT s.interval_hours,s.retain FROM backup_schedules s
                JOIN accounts a ON a.id=s.account_id WHERE a.name=?''', (account,)).fetchone()
            if row:
                result[account]['backup'] = {'interval_hours': row[0], 'retain': row[1]}
            result[account]['php'] = [
                {'path': row[0], 'interval_minutes': row[1]} for row in db.execute(
                    '''SELECT s.path,s.interval_minutes FROM php_schedules s
                       JOIN accounts a ON a.id=s.account_id WHERE a.name=? ORDER BY s.id''', (account,))]
    return result


def preflight(value, account, *, panel_db=PANEL_DB, registry=REGISTRY, accounts=ACCOUNTS, vmail=VMAIL):
    """Prove the same-name destination is newly provisioned; make no changes."""
    account = name(account)
    with sqlite3.connect(panel_db) as db:
        db.row_factory = sqlite3.Row
        row = db.execute('''SELECT a.id,a.user_id,a.state,p.max_domains,u.enabled FROM accounts a
            JOIN packages p ON p.id=a.package_id JOIN users u ON u.id=a.user_id WHERE a.name=?''', (account,)).fetchone()
        if not row or row['state'] != 'active':
            raise ValueError('Create the same-name destination account successfully before recovery.')
        if db.execute('SELECT 1 FROM domains WHERE account_id=?', (row['id'],)).fetchone():
            raise ValueError('The destination account already has domains.')
        if db.execute("SELECT 1 FROM jobs WHERE account_id=? AND state IN ('queued','running')", (row['id'],)).fetchone():
            raise ValueError('Wait for destination account jobs to finish before recovery.')
        if (db.execute('SELECT 1 FROM backup_schedules WHERE account_id=?', (row['id'],)).fetchone()
                or db.execute('SELECT 1 FROM php_schedules WHERE account_id=?', (row['id'],)).fetchone()):
            raise ValueError('Remove destination account schedules before recovery.')
        if row['max_domains'] < len(value['registry']['domains']):
            raise ValueError('The destination package does not allow all recovered domains.')
        conflicts = [host for host in value['registry']['domains']
                     if db.execute('SELECT 1 FROM domains WHERE name=?', (host,)).fetchone()]
        if conflicts:
            raise ValueError('A recovered domain is already assigned on the destination server.')
    data = json.loads(registry.read_text()) if registry.is_file() else {}
    if data.get(account) != {'state': 'active', 'domains': []}:
        raise ValueError('The destination root registry is not an empty provisioned account.')
    home = accounts / account
    for child in ('public_html', 'runtime'):
        path = home / child
        if path.is_symlink() or not path.is_dir() or any(path.iterdir()):
            raise ValueError(f'The destination {child} directory is not empty.')
    private = home / 'panel-files'
    if private.exists() and (private.is_symlink() or not private.is_dir() or any(private.iterdir())):
        raise ValueError('The destination private account storage is not empty.')
    mail_path = vmail / account
    if mail_path.exists() or mail_path.is_symlink():
        raise ValueError('The destination account mail store already exists.')
    return {'account_id': row['id'], 'user_id': row['user_id'], 'user_enabled': bool(row['enabled'])}


def marker(stage, phase, error=None):
    path = stage / 'recovery.json'
    value = json.loads(path.read_text())
    value['phase'] = phase
    value['updated_at'] = int(time.time())
    if error:
        value['error'] = str(error)[:500]
    else:
        value.pop('error', None)
    with tempfile.NamedTemporaryFile(mode='w', dir=stage, prefix='.recovery-', delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(value, output, indent=2)
            output.write('\n')
            output.flush()
            os.fsync(output.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def audit_descriptor(value):
    cleaned = deepcopy(value)
    for item in cleaned.get('database_credentials', []):
        item.pop('password', None)
    return cleaned


def begin(value, destination, account, *, panel_db=PANEL_DB):
    """Disable the destination and reserve domains in one short SQLite transaction."""
    now = int(time.time())
    with sqlite3.connect(panel_db) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT state,user_id FROM accounts WHERE id=? AND name=?',
                         (destination['account_id'], account)).fetchone()
        if not row or row[0] != 'active' or row[1] != destination['user_id']:
            raise ValueError('The destination account changed after recovery preflight.')
        if db.execute('SELECT 1 FROM domains WHERE account_id=?', (destination['account_id'],)).fetchone():
            raise ValueError('The destination gained a domain after recovery preflight.')
        if db.execute("SELECT 1 FROM jobs WHERE account_id=? AND state IN ('queued','running')",
                      (destination['account_id'],)).fetchone():
            raise ValueError('The destination gained a pending job after recovery preflight.')
        if (db.execute('SELECT 1 FROM backup_schedules WHERE account_id=?',
                       (destination['account_id'],)).fetchone()
                or db.execute('SELECT 1 FROM php_schedules WHERE account_id=?',
                              (destination['account_id'],)).fetchone()):
            raise ValueError('The destination gained a schedule after recovery preflight.')
        capacity = db.execute('''SELECT p.max_domains FROM accounts a JOIN packages p ON p.id=a.package_id
            WHERE a.id=?''', (destination['account_id'],)).fetchone()
        if not capacity or capacity[0] < len(value['registry']['domains']):
            raise ValueError('The destination package changed after recovery preflight.')
        db.execute("UPDATE accounts SET state='recovering' WHERE id=?", (destination['account_id'],))
        db.execute('UPDATE users SET enabled=0 WHERE id=?', (destination['user_id'],))
        for host in value['registry']['domains']:
            db.execute("INSERT INTO domains(account_id,name,state,created) VALUES(?,?,'provisioning',?)",
                       (destination['account_id'], host, now))


def finish(value, destination, *, panel_db=PANEL_DB, enable_login=True):
    with sqlite3.connect(panel_db) as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT state FROM accounts WHERE id=?', (destination['account_id'],)).fetchone() != ('recovering',):
            raise ValueError('The destination is no longer in the expected recovery state.')
        db.execute("UPDATE domains SET state='active' WHERE account_id=?", (destination['account_id'],))
        db.execute('UPDATE accounts SET state=? WHERE id=?', (value['state'], destination['account_id']))
        db.execute('UPDATE users SET enabled=? WHERE id=?',
                   (1 if enable_login and value['state'] == 'active' else 0, destination['user_id']))


def complete_login(value, destination, *, panel_db=PANEL_DB):
    with sqlite3.connect(panel_db) as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT state FROM accounts WHERE id=?', (destination['account_id'],)).fetchone() != (value['state'],):
            raise ValueError('The recovered account changed before login activation.')
        db.execute('UPDATE users SET enabled=? WHERE id=?',
                   (1 if value['state'] == 'active' else 0, destination['user_id']))


def fail(destination, error, *, panel_db=PANEL_DB):
    with sqlite3.connect(panel_db) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("UPDATE accounts SET state='recovery_failed' WHERE id=?", (destination['account_id'],))
        db.execute("UPDATE domains SET state='recovery_failed' WHERE account_id=?", (destination['account_id'],))
        db.execute('UPDATE users SET enabled=0 WHERE id=?', (destination['user_id'],))
    return str(error)[:500]


def restore_website(archive, account, *, accounts=ACCOUNTS):
    """Extract into a sibling stage and atomically replace only an empty public_html."""
    tenant = pwd.getpwnam('ap_' + name(account))
    home = accounts / account
    destination = home / 'public_html'
    if destination.is_symlink() or not destination.is_dir() or any(destination.iterdir()):
        raise ValueError('The destination website root is no longer empty.')
    stage = Path(tempfile.mkdtemp(prefix='.recovery-public-', dir=home))
    previous = home / ('.recovery-empty-' + secrets.token_hex(8))
    published = False
    try:
        with archive.open('rb') as raw:
            file_tools.check_zip_directory(raw, archive.stat().st_size)
            raw.seek(0)
            with zipfile.ZipFile(raw) as source:
                budget = file_tools.Budget(file_tools.BACKUP_BYTES)
                seen = set()
                for item in source.infolist():
                    parts = file_tools.member_path(item)
                    budget.entry(len(parts))
                    if parts in seen:
                        raise ValueError('ZIP contains duplicate paths.')
                    seen.add(parts)
                    target = stage.joinpath(*parts)
                    if item.is_dir():
                        target.mkdir(mode=0o750, parents=True, exist_ok=False)
                        continue
                    target.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
                    with source.open(item) as incoming, target.open('xb') as output:
                        file_tools.copy_member(source, item, output, budget)
        for folder, directories, files in os.walk(stage):
            os.chown(folder, tenant.pw_uid, tenant.pw_gid)
            os.chmod(folder, 0o750)
            for filename in files:
                path = Path(folder) / filename
                os.chown(path, tenant.pw_uid, tenant.pw_gid)
                os.chmod(path, 0o640)
        destination.replace(previous)
        stage.replace(destination)
        published = True
        shutil.rmtree(previous)
    except BaseException:
        if not published and previous.exists() and not destination.exists():
            previous.replace(destination)
        shutil.rmtree(stage, ignore_errors=True)
        raise


def restore_databases(stage, value, account, run, *, db_api=databases, import_dump=offsite_database.import_dump):
    """Recreate supported database resources, compensating all new objects on failure."""
    created_databases = []
    created_users = []
    credentials = {item['label']: item for item in value['database_credentials']}
    try:
        for label, item in sorted(value['registry'].get('databases', {}).items()):
            engine = item['engine']
            bare = item['name']
            credential = credentials[label]
            user = credential['username']
            db_api.create(engine, bare, run)
            created_databases.append((engine, bare))
            db_api.create_user(engine, user, credential['password'], run)
            created_users.append((engine, user))
            owner = db_api.owner_of(account, label, item)
            db_api.grant(engine, user, bare, owner, [db_api.ALL], None, run)
            db = {'account': account, 'label': label, 'engine': engine,
                  'database': bare, 'username': user}
            import_dump(db, credential['password'], stage / offsite_database.archive_path(db))
    except BaseException:
        cleanup = []
        for engine, bare in reversed(created_databases):
            try:
                db_api.drop(engine, bare, run)
            except Exception:
                cleanup.append(f'{engine} database {bare}')
        for engine, user in reversed(created_users):
            try:
                db_api.drop_user(engine, user, run)
            except Exception:
                cleanup.append(f'{engine} user {user}')
        if cleanup:
            raise ValueError(f'Database recovery failed. Cleanup also failed for: {", ".join(cleanup)}.') from None
        raise ValueError('Database recovery failed; newly created SQL resources were removed.') from None


def validate_environment(value, account):
    """Validate local adapters and unmanaged path conflicts before mutation."""
    from agent import mail as mail_api, server
    capabilities = server.runtime_capabilities()
    versions = server.account_php_versions(value['registry'], capabilities)
    if versions - set(capabilities['php']):
        raise ValueError('Install every PHP runtime required by the complete snapshot.')
    for definition in value['registry'].get('apps', {}).values():
        if definition['version'] not in capabilities[definition['runtime']]:
            raise ValueError('Install every application runtime required by the complete snapshot.')
    required = {item['engine'] for item in value['registry'].get('databases', {}).values()}
    if required - set(databases.installed()):
        raise ValueError('Install every database engine required by the complete snapshot.')
    for host in value['registry']['domains']:
        path = sites.site_path(host)
        if path.exists() or path.is_symlink():
            raise ValueError(f'An unmanaged web configuration exists for {host}.')
    settings = mail_api.profile()
    if value['registry'].get('mail'):
        if not settings:
            raise ValueError('Enable managed mail before recovering this account.')
        active = deepcopy(server.registry())
        active[account] = {**value['registry'], 'state': 'active'}
        mail_api.configuration(active, settings)
        mail_api.validate_forwarders(active)
        mail_api.prepare_scripts(account, value['registry']['mail'], settings, server.run)
    dns_settings = dns.profile()
    if value['registry'].get('zones') and not dns_settings:
        raise ValueError('Enable managed authoritative DNS before recovering these zones.')
    if dns_settings:
        for host in value['registry'].get('zones', {}):
            path = dns_settings['directory'] / f'alma-{host}.zone'
            if path.exists() or path.is_symlink():
                raise ValueError(f'An unmanaged DNS zone file exists for {host}.')


@contextmanager
def agent_maintenance(run):
    """Stop the broker, hold its registry lock, and always restart it."""
    run(['/usr/bin/systemctl', 'stop', 'almapanel-worker.service', 'almapanel-agent.service'])
    try:
        with AGENT_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
    finally:
        run(['/usr/bin/systemctl', 'start', 'almapanel-agent.service', 'almapanel-worker.service'])


def apply_services(data, account, meta, *, server_api=None):
    """Apply generated configuration for one recovered registry state."""
    from agent import mail as mail_api, server
    server_api = server_api or server
    effective = deepcopy(data)
    effective[account] = meta
    capabilities = server_api.runtime_capabilities()
    before = data.get(account, {'state': 'active', 'domains': []})
    changes, affected = server_api.php_pool_changes(account, before, meta, capabilities, meta['php'])
    server_api.php_configs(changes, affected, capabilities)
    old_apps = before.get('apps', {})
    new_apps = meta.get('apps', {})
    for app in set(old_apps) - set(new_apps):
        server_api.run(['/usr/bin/systemctl', 'stop', runtimes.app_unit_name(account, app)], timeout=30)
    for app in sorted(set(old_apps) | set(new_apps)):
        path = runtimes.SYSTEMD / runtimes.app_unit_name(account, app)
        content = None
        if app in new_apps:
            content = runtimes.render_unit(account, app, new_apps[app], capabilities,
                                           server_api.BASE / account / 'public_html',
                                           server_api.ROOT / 'agent/wsgi_runner.py')
        server_api.unit_config(path, content)
    server_api.sync_apps(account, meta, meta['state'] == 'active')
    server_api.configs(server_api.site_configs(account, meta, suspended=meta['state'] != 'active'),
                       'nginx', ['/usr/sbin/nginx', '-t'])
    dns_settings = dns.profile()
    if dns_settings and meta.get('zones'):
        changes = {dns_settings['directory'] / f'alma-{host}.zone':
                   dns.render(host, dns_settings['nameservers'], zone['serial'], zone['records'])
                   for host, zone in meta['zones'].items()}
        changes[dns_settings['directory'] / 'almapanel-zones.conf'] = dns.inventory(dns_settings, effective)
        checker = next((path for path in ('/usr/bin/named-checkconf', '/usr/sbin/named-checkconf')
                        if Path(path).is_file()), None)
        if not checker:
            raise ValueError('named-checkconf is unavailable.')
        server_api.configs(changes, dns_settings['service'], [checker, '-z'])
    mail_settings = mail_api.profile()
    if mail_settings:
        mail_api.apply(effective, mail_settings, server_api.run, server_api.atomic)
    sftp_access.sync(account, meta, server_api.atomic)
    server_api.save(effective)
    return effective


def restore_schedules(value, destination, account, *, panel_db=PANEL_DB, validate=None):
    from agent import server
    validate = validate or (lambda path: server.tenant_files(
        account, pwd.getpwnam('ap_' + account), ACCOUNTS / account / 'public_html',
        {'action': 'cron_validate', 'path': path})['path'])
    schedules = value['schedules']
    checked = [(validate(item['path']), item['interval_minutes']) for item in schedules['php']]
    now = int(time.time())
    with sqlite3.connect(panel_db) as db:
        db.execute('BEGIN IMMEDIATE')
        if schedules['backup']:
            item = schedules['backup']
            db.execute('INSERT INTO backup_schedules(account_id,interval_hours,retain,next_run) VALUES(?,?,?,?)',
                       (destination['account_id'], item['interval_hours'], item['retain'],
                        now + item['interval_hours'] * 3600))
        for path, interval in checked:
            db.execute('''INSERT INTO php_schedules(account_id,actor_id,path,interval_minutes,next_run)
                VALUES(?,?,?,?,?)''', (destination['account_id'], destination['user_id'], path, interval,
                                      now + interval * 60))


def recover(stage, value, destination, account, *, panel_db=PANEL_DB, run=None):
    """Apply one verified complete snapshot, retaining failed state for reconciliation."""
    from agent import mail as mail_api, server
    from installer import offsite_mail
    run = run or server.run
    begin(value, destination, account, panel_db=panel_db)
    try:
        marker(stage, 'applying')
        with agent_maintenance(run):
            try:
                data = server.registry()
                if data.get(account) != {'state': 'active', 'domains': []}:
                    raise ValueError('The destination root registry changed after recovery preflight.')
                suspended = deepcopy(value['registry'])
                suspended['state'] = 'suspended'
                data = apply_services(data, account, suspended)
                restore_website(stage / 'website.zip', account)
                for site in suspended.get('sites', {}).values():
                    server.validate_site_root(account, site)
                if suspended.get('apps'):
                    capabilities = server.runtime_capabilities()
                    tenant = pwd.getpwnam('ap_' + account)
                    root = ACCOUNTS / account / 'public_html'
                    for app, definition in suspended['apps'].items():
                        server.app_definition(definition, capabilities, root, tenant)
                marker(stage, 'website-restored')
                restore_databases(stage, value, account, run)
                marker(stage, 'databases-restored')
                settings = mail_api.profile()
                if value.get('mail'):
                    offsite_mail.restore(stage / 'mail.zip', VMAIL / account, value['mail'],
                                         settings['uid'], settings['gid'])
                    planned = mail_api.prepare_scripts(account, suspended['mail'], settings, run)
                    mail_api.write_scripts(account, planned, settings)
                restore_schedules(value, destination, account, panel_db=panel_db)
                finish(value, destination, panel_db=panel_db, enable_login=False)
                final = deepcopy(suspended)
                final['state'] = value['state']
                apply_services(data, account, final)
                marker(stage, 'services-configured')
            except BaseException:
                try:
                    current = server.registry()
                    if account in current:
                        safe = deepcopy(value['registry'])
                        safe['state'] = 'suspended'
                        apply_services(current, account, safe)
                except Exception:
                    pass
                raise
        complete_login(value, destination, panel_db=panel_db)
        marker(stage, 'completed')
        for child in stage.iterdir():
            if child.name == 'recovery.json':
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    except BaseException as error:
        try:
            with agent_maintenance(run):
                current = server.registry()
                if account in current:
                    safe = deepcopy(value['registry'])
                    safe['state'] = 'suspended'
                    apply_services(current, account, safe)
        except Exception:
            pass
        fail(destination, error, panel_db=panel_db)
        marker(stage, 'failed', error)
        raise
