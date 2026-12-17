# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Session-authorized routes for tenant hosting tools."""
import re
import secrets
import sqlite3
import time
from urllib.parse import parse_qs

from backend import core as c

FILE_READS = {'list', 'list_page', 'read', 'search', 'download', 'archive_contents', 'trash_list', 'backups', 'backup_read',
              'backup_contents', 'backup_verify'}
FILE_WRITES = {'write', 'mkdir', 'rename', 'delete', 'copy', 'chmod', 'trash', 'trash_restore',
               'trash_purge', 'archive', 'extract', 'copy_tree',
               'upload_start', 'upload_chunk', 'upload_finish', 'upload_cancel',
               'backup_create', 'backup_restore', 'backup_restore_file', 'backup_delete'}


def allowed(body, names):
    action = body.get('action')
    if not isinstance(action, str) or action not in names:
        raise c.Problem('Choose a supported operation.')
    return action


def text_field(body, name, *, maximum=255):
    value = body.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise c.Problem(f'Enter a valid {name.replace("_", " ")}.')
    return value.strip()


def files(db, user, account, method, env, body, ip):
    query = parse_qs(env.get('QUERY_STRING', '')) if method == 'GET' else {}
    request = {'action': 'list', 'path': query.get('path', [''])[0]} if method == 'GET' else body
    action = allowed(request, FILE_READS | FILE_WRITES)
    result = c.rpc('files', name=account['name'], request=request)
    if action in FILE_WRITES and action != 'upload_chunk':
        c.audit(db, user['id'], f'files.{action}', account['id'], ip)
    return result


def find_domain(db, account, host):
    if not db.execute("SELECT id FROM domains WHERE name=? AND account_id=? AND state='active'",
                      (host, account['id'])).fetchone():
        raise c.Problem('Active domain not found in this account.', 404)


def domains(db, user, account, method, body, ip):
    if method == 'GET':
        return [dict(row) for row in db.execute(
            """SELECT d.*,COALESCE(p.verified,0) AS dns_verified FROM domains d
               LEFT JOIN domain_proofs p ON p.account_id=d.account_id AND p.host=d.name
               WHERE d.account_id=? ORDER BY d.id""", (account['id'],))]
    action = body.get('action', 'create')
    if action not in ('create', 'edit', 'primary', 'remove', 'challenge', 'verify'):
        raise c.Problem('Choose a supported domain operation.')
    host = c.domain(body.get('domain'))
    if action == 'challenge':
        if db.execute('SELECT 1 FROM domains WHERE name=? AND account_id<>?', (host, account['id'])).fetchone():
            raise c.Problem('This domain is already assigned.', 409)
        # Active, verified websites can keep their proof when the TXT record is removed.
        existing = db.execute('SELECT 1 FROM domains WHERE name=? AND account_id=?', (host, account['id'])).fetchone()
        prior = db.execute('SELECT verified FROM domain_proofs WHERE host=? AND account_id=?', (host, account['id'])).fetchone()
        if existing and prior and prior[0]:
            raise c.Problem('This domain is already verified.', 409)
        return issue_domain_proof(db, account, host)
    if action == 'verify':
        return verify_domain_proof(db, account, host)
    db.execute('BEGIN IMMEDIATE')
    if db.execute("""SELECT 1 FROM jobs WHERE account_id=?
                     AND state IN ('queued', 'running') AND operation IN
                     ('account.state', 'domain.edit', 'domain.primary', 'domain.remove', 'tls.issue')""",
                  (account['id'],)).fetchone():
        raise c.Problem('Wait for the pending account or site operation.', 409)
    if action == 'create':
        require_domain_proof(db, user, account, host, current=True)
        limit = db.execute('SELECT max_domains FROM packages WHERE id=?',
                           (account['package_id'],)).fetchone()[0]
        if db.execute('SELECT count(*) FROM domains WHERE account_id=?', (account['id'],)).fetchone()[0] >= limit:
            raise c.Problem('Package domain limit reached.', 409)
        db.execute("INSERT INTO domains(account_id,name,state,created) VALUES(?,?,'provisioning',?)",
                   (account['id'], host, int(time.time())))
    else:
        entry = db.execute('SELECT state FROM domains WHERE name=? AND account_id=?',
                           (host, account['id'])).fetchone()
        if not entry or entry['state'] not in ('active', 'failed'):
            raise c.Problem('Domain not found or still provisioning.', 404)
        if action == 'remove' and body.get('confirm') != host:
            raise c.Problem('Type the domain name to confirm removal.')
        if action == 'remove' and entry['state'] == 'failed':
            # The agent still checks its own inventory in case provisioning completed
            # before the worker could record the result.
            payload = {'name': account['name'], 'domain': host, 'missing_ok': True}
            return c.enqueue(db, user, account['id'], 'domain.remove', payload, ip)
    payload = {'name': account['name'], 'domain': host}
    if action in ('create', 'edit'):
        payload.update(kind=body.get('kind', 'site'), root=body.get('root', ''), target=body.get('target', ''))
    return c.enqueue(db, user, account['id'], f'domain.{action}', payload, ip)


def tls(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('domain.list', name=account['name'])
    action = allowed(body, {'issue', 'upload', 'redirect'})
    host = c.domain(body.get('domain'))
    find_domain(db, account, host)
    require_domain_proof(db, user, account, host)
    fields = {'name': account['name'], 'domain': host}
    if action == 'issue':
        if body.get('agree') is not True:
            raise c.Problem('Accept the Let’s Encrypt Subscriber Agreement to continue.')
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM jobs WHERE account_id=? AND state IN ('queued','running')",
                      (account['id'],)).fetchone():
            raise c.Problem('Wait for the pending account or site operation.', 409)
        return c.enqueue(db, user, account['id'], 'tls.issue', {**fields, 'email': body.get('email')}, ip)
    # Private key material is passed directly over the Unix socket. Jobs and audit
    # events record the hostname and operation only.
    if action == 'upload':
        fields.update(certificate=body.get('certificate'), key=body.get('key'))
    else:
        fields.update(enabled=body.get('enabled'))
    result = c.rpc(f'tls.{action}', **fields)
    c.audit(db, user['id'], f'tls.{action}', host, ip)
    return result


# Each database action receives only the fields it uses.
DATABASE_FIELDS = {
    'create': ('label', 'engine'), 'password': ('label', 'password'), 'delete': ('label', 'confirm'),
    'usage': ('label',), 'rename': ('label', 'new_label'), 'check': ('label',), 'repair': ('label',),
    'grant': ('label', 'user', 'privileges'), 'revoke': ('label', 'user'),
    'import': ('label', 'username', 'password', 'confirm', 'content'), 'export': ('label', 'username', 'password'),
    'download': ('file', 'offset', 'revision'), 'export_delete': ('file',),
    'user_create': ('username', 'engine', 'password'), 'user_password': ('user', 'password'),
    'user_rename': ('user', 'new_username'), 'user_delete': ('user', 'confirm'), 'phpmyadmin': (),
}


def databases(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('database.list', name=account['name'])
    action = allowed(body, {'create', 'password', 'delete', 'usage', 'import', 'export', 'download', 'export_delete',
                            'rename', 'check', 'repair', 'grant', 'revoke',
                            'user_create', 'user_password', 'user_rename', 'user_delete', 'phpmyadmin'})
    fields = {key: body.get(key) for key in DATABASE_FIELDS.get(action, ())}
    result = c.rpc(f'database.{action}', name=account['name'], **fields)
    if action not in ('usage', 'download', 'check'):
        c.audit(db, user['id'], f'database.{action}', account['id'], ip)
    return result


def malware_scanner(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('malware.status', name=account['name'])
    action = allowed(body, {'scan', 'schedule', 'quarantine'})
    fields = {'scan': (), 'schedule': ('weekly',), 'quarantine': ('paths',)}[action]
    result = c.rpc('malware.' + action, name=account['name'], **{key: body.get(key) for key in fields})
    c.audit(db, user['id'], 'malware.' + action, account['id'], ip)
    return result


def web_disk(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('webdisk.get', name=account['name'])
    action = allowed(body, {'enable', 'disable'})
    fields = {key: body.get(key) for key in ('username', 'password', 'folder')} if action == 'enable' else {}
    result = c.rpc('webdisk.' + action, name=account['name'], **fields)
    c.audit(db, user['id'], 'webdisk.' + action, account['id'], ip)
    return result


def ftp_accounts(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('ftp.list', name=account['name'])
    action = allowed(body, {'create', 'password', 'delete'})
    fields = {'create': ('label', 'folder', 'password', 'write'), 'password': ('login', 'password'),
              'delete': ('login',)}[action]
    result = c.rpc('ftp.' + action, name=account['name'], **{key: body.get(key) for key in fields})
    c.audit(db, user['id'], 'ftp.' + action, body.get('login') or body.get('label'), ip)
    return result


def remote_databases(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('remote_db.list', name=account['name'])
    allowed(body, {'save'})
    hosts = body.get('hosts')
    if not isinstance(hosts, list) or len(hosts) > 10 or not all(isinstance(item, str) and len(item) <= 49 for item in hosts):
        raise c.Problem('Enter up to 10 addresses or networks.')
    result = c.rpc('remote_db.save', name=account['name'], hosts=hosts)
    c.audit(db, user['id'], 'remote_db.save', account['id'], ip)
    return result


def dns(db, user, account, method, env, body, ip):
    admin = user['role'] == 'admin'
    action = 'get' if method == 'GET' else allowed(body, {'save', 'remove'})
    if action == 'remove' and not admin:
        raise c.Problem('Only administrators can delete a managed zone.', 403)
    query = parse_qs(env.get('QUERY_STRING', '')) if action == 'get' else {}
    host = c.domain(query.get('domain', [''])[0] if action == 'get' else body.get('domain'))
    find_domain(db, account, host)
    require_domain_proof(db, user, account, host)
    prefix = 'dns' if admin else 'dns.tenant'
    if action == 'get':
        return c.rpc(f'{prefix}.get', name=account['name'], domain=host)
    revision = body.get('revision')
    if not admin and (not isinstance(revision, str) or len(revision) != 64):
        raise c.Problem('Load the current DNS revision before publishing.', 409)
    result = c.rpc(f'{prefix}.{action}', name=account['name'], domain=host, records=body.get('records'),
                   confirm=body.get('confirm'), revision=revision)
    c.audit(db, user['id'], f'dns.{action}', host, ip)
    return result

def git_release(db, user, account, body, ip):
    db.execute('BEGIN IMMEDIATE')
    if db.execute("SELECT 1 FROM jobs WHERE account_id=? AND state IN ('queued','running')",
                  (account['id'],)).fetchone():
        raise c.Problem('Wait for the pending account operation.', 409)
    fields = {'name': account['name']}
    for key in ('repository', 'branch', 'destination'):
        value = body.get(key)
        if not isinstance(value, str) or not 1 <= len(value) <= 350:
            raise c.Problem('Enter a repository URL, branch and new destination folder.')
        fields[key] = value
    # The queued payload is readable in operational records. Validate the public
    # URL here as well so credentials cannot enter job storage.
    from agent.deployments import source_repository, branch_name
    fields['repository'] = source_repository(fields['repository'])
    fields['branch'] = branch_name(fields['branch'])
    return c.enqueue(db, user, account['id'], 'git.release', fields, ip)

GIT_FIELDS = {'key': (), 'add': ('name', 'url', 'branch', 'path'), 'fetch': ('name',), 'branch': ('name', 'branch'),
              'deploy': ('name', 'commit'), 'rollback': ('name', 'release'), 'remove': ('name', 'confirm')}


def git_version_control(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('git_vc', name=account['name'], request={'action': 'git_vc_list'})
    action = allowed(body, set(GIT_FIELDS))
    request = {'action': 'git_vc_' + action}
    for key in GIT_FIELDS[action]:
        value = body.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > 350):
            raise c.Problem(f'Enter a valid {key}.')
        request[key] = value
    if action == 'add':
        # Validate before the URL reaches the audit log.
        from agent.git_vc import repository_url
        try:
            request['url'] = repository_url(request['url'])
        except ValueError as error:
            raise c.Problem(str(error)) from None
    result = c.rpc('git_vc', name=account['name'], request=request)
    c.audit(db, user['id'], 'git_vc.' + action, request.get('name') or account['id'], ip)
    return result


def metrics(db, account, env):
    query = parse_qs(env.get('QUERY_STRING', ''))
    value = query.get('domain', [''])[0]
    if not value:
        return c.rpc('metrics.processes', name=account['name'])
    host = c.domain(value)
    find_domain(db, account, host)
    return c.rpc('metrics.web', name=account['name'], domain=host)

LOG_VIEWS = {'visitors', 'errors', 'statistics', 'files'}


def site_logs(db, user, account, method, env, body):
    """Visitors, Errors, Visitor Statistics, Raw Access Logs and Bandwidth."""
    if method == 'POST':
        allowed(body, {'download'})
        host = c.domain(body.get('domain'))
        find_domain(db, account, host)
        return c.rpc('logs.download', name=account['name'], domain=host, file=body.get('file'),
                     offset=body.get('offset', 0), revision=body.get('revision', ''))
    query = parse_qs(env.get('QUERY_STRING', ''))
    view = query.get('view', [''])[0]
    if view == 'bandwidth':
        return c.rpc('logs.bandwidth', name=account['name'])
    if view == 'resources':
        try:
            hours = int(query.get('hours', ['24'])[0])
        except ValueError:
            raise c.Problem('Choose 6, 24, 72 or 168 hours.') from None
        return c.rpc('resources.history', name=account['name'], hours=hours)
    if view not in LOG_VIEWS:
        raise c.Problem('Choose a supported log view.')
    host = c.domain(query.get('domain', [''])[0])
    find_domain(db, account, host)
    return c.rpc(f'logs.{view}', name=account['name'], domain=host, query=query.get('query', [''])[0])


CMS_FIELDS = ('label', 'destination', 'title', 'username', 'email', 'password', 'db_password', 'db_user')


def cms_install(db, user, account, body, ip, operation):
    host = c.domain(body.get('domain'))
    find_domain(db, account, host)
    require_domain_proof(db, user, account, host)
    values = {key: body.get(key) for key in CMS_FIELDS}
    result = c.rpc(operation, name=account['name'], domain=host, **values)
    c.audit(db, user['id'], operation, host, ip)
    return result


def wordpress(db, user, account, body, ip):
    return cms_install(db, user, account, body, ip, 'wordpress.install')


def easy_web(db, user, account, body, ip):
    return cms_install(db, user, account, body, ip, 'easy_web.install')


def classicpress(db, user, account, body, ip):
    return cms_install(db, user, account, body, ip, 'classicpress.install')


def php(db, user, account, method, env, body, ip):
    if method == 'GET':
        query = parse_qs(env.get('QUERY_STRING', ''))
        return c.rpc('php.log' if query.get('view') == ['log'] else 'php.get', name=account['name'])
    fields = {key: body.get(key) for key in ('memory_mib', 'upload_mib', 'execution_seconds', 'show_errors')}
    result = c.rpc('php.settings', name=account['name'], settings=fields)
    c.audit(db, user['id'], 'php.settings', account['id'], ip)
    return result


def php_versions(db, user, account, method, body, ip):
    if method == 'GET':
        settings = c.rpc('php.get', name=account['name'])
        capabilities = c.rpc('runtime.list')
        return {'versions': capabilities['php'],
                'sites': [{'domain': host, 'version': version}
                          for host, version in settings.get('sites', {}).items()]}
    host = c.domain(body.get('domain'))
    find_domain(db, account, host)
    version = text_field(body, 'version', maximum=32)
    if not re.fullmatch(r'[0-9][0-9A-Za-z._-]{0,31}', version):
        raise c.Problem('Choose a supported PHP version.')
    result = c.rpc('php.version', name=account['name'], domain=host, version=version)
    c.audit(db, user['id'], 'php.version', host, ip)
    return result


APPLICATION_FIELDS = {
    'create': ('runtime', 'app', 'entry', 'version', 'domain'),
    'remove': ('app',), 'start': ('app',), 'stop': ('app',),
    'restart': ('app',), 'status': ('app',), 'logs': ('app',),
}
APPLICATION_MUTATIONS = {'create', 'remove', 'start', 'stop', 'restart'}


def applications(db, user, account, method, body, ip):
    if method == 'GET':
        result = c.rpc('app.list', name=account['name'])
        capabilities = c.rpc('runtime.list')
        return {'applications': result.get('apps', []),
                'domains': result.get('domains', []),
                'runtimes': {'node': capabilities['node'], 'python': capabilities['python']}}
    action = allowed(body, set(APPLICATION_FIELDS))
    fields = {key: text_field(body, key, maximum=256 if key == 'entry' else 255)
              for key in APPLICATION_FIELDS[action]}
    if action == 'create':
        if fields['runtime'] not in ('node', 'python'):
            raise c.Problem('Choose Node.js or Python.')
        if not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', fields['app']):
            raise c.Problem('Application names use lowercase letters, numbers and hyphens.')
        if not re.fullmatch(r'[0-9][0-9A-Za-z._-]{0,31}', fields['version']):
            raise c.Problem('Choose a valid runtime version.')
        fields['domain'] = c.domain(fields['domain'])
        find_domain(db, account, fields['domain'])
    result = c.rpc(f'app.{action}', name=account['name'], **fields)
    if action in APPLICATION_MUTATIONS:
        c.audit(db, user['id'], f'app.{action}', fields['app'], ip)
    return result


def packages(db, user, account, method, body, ip, kind):
    if method == 'GET':
        return c.rpc(f'{kind}.list', name=account['name'])
    action = allowed(body, {'install', 'remove'} if kind == 'pear' else {'install'})
    package = text_field(body, 'package', maximum=180)
    pattern = (r'[A-Za-z][A-Za-z0-9_]{0,63}' if kind == 'pear' else
               r'[A-Z][A-Za-z0-9_]*(?:::[A-Z][A-Za-z0-9_]*){0,15}')
    if not re.fullmatch(pattern, package):
        raise c.Problem(f'Enter a valid {"PEAR package" if kind == "pear" else "Perl module"} name.')
    result = c.rpc(f'{kind}.{action}', name=account['name'], package=package)
    c.audit(db, user['id'], f'{kind}.{action}', package, ip)
    return result


def processes(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('process.list', name=account['name'])
    allowed(body, {'signal'})
    result = c.rpc('process.signal', name=account['name'], pids=body.get('pids'), signal=body.get('signal'))
    c.audit(db, user['id'], 'process.' + str(body.get('signal')), account['id'], ip)
    return result


def package_columns(db):
    # alpha.34: disk and inode limits per package, 0 meaning unlimited.
    existing = {row[1] for row in db.execute('PRAGMA table_info(packages)')}
    for column in ('disk_mib', 'inode_limit'):
        if column not in existing:
            db.execute(f'ALTER TABLE packages ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0')


def apply_quota(db, account_id, only_limited=False):
    row = db.execute('''SELECT a.name, a.state, p.disk_mib, p.inode_limit FROM accounts a JOIN packages p ON p.id=a.package_id
                        WHERE a.id=?''', (account_id,)).fetchone()
    if only_limited and row and not (row['disk_mib'] or row['inode_limit']):
        return None
    if row and row['state'] in ('active', 'suspended'):
        return c.rpc('quota.apply', name=row['name'], disk_mib=row['disk_mib'], inodes=row['inode_limit'])
    return None


def save_package(db, user, body, ip):
    label = body.get('name', '')
    limit = body.get('max_domains')
    disk = body.get('disk_mib', 0)
    inodes = body.get('inode_limit', 0)
    if not isinstance(label, str) or not 1 <= len(label) <= 64 or type(limit) is not int or not 1 <= limit <= 100:
        raise c.Problem('Provide a package name and domain limit between 1 and 100.')
    if type(disk) is not int or not 0 <= disk <= 16 * 1024 * 1024 or type(inodes) is not int or not 0 <= inodes <= 100_000_000:
        raise c.Problem('Disk (MiB) and inode limits must be whole numbers; 0 means unlimited.')
    package_id = body.get('id')
    if package_id is None:
        db.execute('INSERT INTO packages(name,owner_id,max_domains,disk_mib,inode_limit) VALUES(?,?,?,?,?)',
                   (label, None if user['role'] == 'admin' else user['id'], limit, disk, inodes))
        c.audit(db, user['id'], 'package.created', label, ip)
        return {'message': 'Package created.'}
    row = db.execute('SELECT * FROM packages WHERE id=?', (package_id,)).fetchone()
    if not row or (user['role'] != 'admin' and row['owner_id'] != user['id']):
        raise c.Problem('Package not found.', 404)
    db.execute('UPDATE packages SET name=?, max_domains=?, disk_mib=?, inode_limit=? WHERE id=?', (label, limit, disk, inodes, row['id']))
    c.audit(db, user['id'], 'package.updated', row['id'], ip)
    enforced, failed = 0, []
    for account in db.execute("SELECT id, name FROM accounts WHERE package_id=? AND state IN ('active','suspended')", (row['id'],)).fetchall():
        try:
            result = apply_quota(db, account['id'])
            enforced += bool(result and result['enforced'])
        except c.Problem:
            failed.append(account['name'])
    message = 'Package saved.'
    if failed:
        message += f" Limits could not be applied to: {', '.join(failed)}."
    elif not enforced and (disk or inodes):
        message += ' Disk and inode limits are recorded but not enforced until the server administrator runs installer/enable-quotas.sh.'
    return {'message': message}


def archive_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS account_archives (
        account_id INTEGER PRIMARY KEY REFERENCES accounts(id),
        archive TEXT NOT NULL,
        created INTEGER NOT NULL,
        purged INTEGER
    )""")


def finish_termination(db, account_id, result):
    """Called by the worker after the agent removed the account from the server."""
    db.execute("UPDATE accounts SET state='terminated' WHERE id=?", (account_id,))
    db.execute('UPDATE users SET enabled=0 WHERE id=(SELECT user_id FROM accounts WHERE id=?)', (account_id,))
    db.execute('DELETE FROM sessions WHERE user_id=(SELECT user_id FROM accounts WHERE id=?)', (account_id,))
    db.execute('DELETE FROM domain_proofs WHERE account_id=?', (account_id,))
    db.execute('DELETE FROM domains WHERE account_id=?', (account_id,))
    for table in ('php_schedules', 'ddns_hosts', 'backup_schedules'):
        try:
            db.execute(f'DELETE FROM {table} WHERE account_id=?', (account_id,))
        except sqlite3.OperationalError:
            pass
    db.execute('INSERT OR REPLACE INTO account_archives VALUES(?,?,?,NULL)', (account_id, result['archive'], int(time.time())))


def purge_account(db, user, account, body, ip):
    if account['state'] != 'terminated':
        raise c.Problem('Only terminated accounts have an archive to purge.', 409)
    if body.get('confirm') != account['name']:
        raise c.Problem('Type the account name to confirm.')
    row = db.execute('SELECT archive FROM account_archives WHERE account_id=? AND purged IS NULL', (account['id'],)).fetchone()
    if row:
        c.rpc('account.purge', archive=row['archive'])
    db.execute('UPDATE account_archives SET purged=? WHERE account_id=?', (int(time.time()), account['id']))
    suffix = f"~{account['id']}"
    # Rename rather than delete, so jobs and audit rows keep their references and the names can be reused.
    db.execute("UPDATE accounts SET name=name||?, state='purged' WHERE id=?", (suffix, account['id']))
    db.execute('UPDATE users SET username=username||?, enabled=0 WHERE id=?', (suffix, account['user_id']))
    c.audit(db, user['id'], 'account.purge', account['id'], ip)
    return {'message': 'Archive deleted. The account and login names can be used again.'}


def ddns_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ddns_hosts (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        domain TEXT NOT NULL,
        label TEXT NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,
        last_ip TEXT,
        updated INTEGER,
        created INTEGER NOT NULL,
        UNIQUE(account_id, domain, label)
    )""")


def ddns_token(raw):
    import hashlib
    return hashlib.sha256(raw.encode()).hexdigest()


def dynamic_dns(db, user, account, method, body, ip):
    if method == 'GET':
        return [dict(row) for row in db.execute(
            'SELECT id,domain,label,last_ip,updated,created FROM ddns_hosts WHERE account_id=? ORDER BY domain,label',
            (account['id'],))]
    action = allowed(body, {'create', 'rotate', 'remove'})
    if action == 'create':
        host = c.domain(body.get('domain'))
        find_domain(db, account, host)
        label = body.get('label')
        if not isinstance(label, str) or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?){0,3}', label):
            raise c.Problem('Enter a host name relative to the domain, such as home or office.')
        if db.execute('SELECT count(*) FROM ddns_hosts WHERE account_id=?', (account['id'],)).fetchone()[0] >= 10:
            raise c.Problem('An account can have up to 10 dynamic DNS host names.', 409)
        zone = c.rpc('dns.tenant.get', name=account['name'], domain=host)
        if not zone['active'] or not zone['editable']:
            raise c.Problem(zone['reason'] or 'Ask the server administrator to create a managed DNS zone for this domain first.', 409)
        raw = 'ddns-' + secrets.token_urlsafe(32)
        db.execute('INSERT INTO ddns_hosts(account_id,domain,label,token_hash,created) VALUES(?,?,?,?,?)',
                   (account['id'], host, label, ddns_token(raw), int(time.time())))
        c.audit(db, user['id'], 'ddns.create', f'{label}.{host}', ip)
        return {'message': 'Dynamic DNS host created. Copy the update URL now; it is shown only once.', 'token': raw}
    row = db.execute('SELECT * FROM ddns_hosts WHERE id=? AND account_id=?', (body.get('id'), account['id'])).fetchone()
    if not row:
        raise c.Problem('Dynamic DNS host not found.', 404)
    if action == 'remove':
        db.execute('DELETE FROM ddns_hosts WHERE id=?', (row['id'],))
        c.audit(db, user['id'], 'ddns.remove', f"{row['label']}.{row['domain']}", ip)
        return {'message': 'Dynamic DNS host removed. Its DNS record was left in the zone.'}
    raw = 'ddns-' + secrets.token_urlsafe(32)
    db.execute('UPDATE ddns_hosts SET token_hash=? WHERE id=?', (ddns_token(raw), row['id']))
    c.audit(db, user['id'], 'ddns.rotate', f"{row['label']}.{row['domain']}", ip)
    return {'message': 'New update URL created. The old one no longer works.', 'token': raw}


def ddns_update(db, env, ip):
    """Public endpoint for routers and scripts. The token selects exactly one host name."""
    query = parse_qs(env.get('QUERY_STRING', ''))
    header = env.get('HTTP_AUTHORIZATION', '')
    raw = header[7:] if header.startswith('Bearer ') else query.get('token', [''])[0]
    if not isinstance(raw, str) or not re.fullmatch(r'ddns-[A-Za-z0-9_-]{43}', raw):
        raise c.Problem('badauth', 401)
    row = db.execute('''SELECT h.*, a.name AS account, a.state FROM ddns_hosts h JOIN accounts a ON a.id=h.account_id
                        WHERE h.token_hash=?''', (ddns_token(raw),)).fetchone()
    if not row or row['state'] != 'active':
        raise c.Problem('badauth', 401)
    address = query.get('ip', [''])[0] or ip
    if row['updated'] and time.time() - row['updated'] < 60 and row['last_ip'] == address:
        return {'result': 'nochg', 'ip': address}
    try:
        result = c.rpc('dns.dynamic', name=row['account'], domain=row['domain'], label=row['label'], ip=address)
    except c.Problem as error:
        raise c.Problem(str(error), 400 if error.status == 502 else error.status) from None
    db.execute('UPDATE ddns_hosts SET last_ip=?, updated=? WHERE id=?', (result['ip'], int(time.time()), row['id']))
    c.audit(db, None, 'ddns.update', f"{row['label']}.{row['domain']}", ip)
    return result


def domain_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS domain_proofs (
        account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        host TEXT NOT NULL,
        token TEXT NOT NULL,
        expires INTEGER NOT NULL,
        verified INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(account_id,host)
    )""")


def issue_domain_proof(db, account, host):
    token = 'almapanel-' + secrets.token_urlsafe(24)
    expires = int(time.time()) + 86400
    db.execute("""DELETE FROM domain_proofs WHERE expires<=? AND NOT EXISTS(
        SELECT 1 FROM domains WHERE account_id=domain_proofs.account_id AND name=domain_proofs.host)""", (int(time.time()),))
    pending = db.execute('SELECT count(*) FROM domain_proofs WHERE account_id=? AND verified=0',
                         (account['id'],)).fetchone()[0]
    old = db.execute('SELECT 1 FROM domain_proofs WHERE account_id=? AND host=?', (account['id'], host)).fetchone()
    if pending >= 20 and not old:
        raise c.Problem('Finish or let an existing verification expire before generating another record.', 409)
    db.execute('''INSERT INTO domain_proofs(account_id,host,token,expires) VALUES(?,?,?,?)
        ON CONFLICT(account_id,host) DO UPDATE SET token=excluded.token,expires=excluded.expires,verified=0''',
        (account['id'], host, token, expires))
    return {'name': '_almapanel.' + host, 'type': 'TXT', 'value': token, 'expires': expires}


def verify_domain_proof(db, account, host):
    now = int(time.time())
    proof = db.execute('SELECT * FROM domain_proofs WHERE account_id=? AND host=? AND expires>?',
                       (account['id'], host, now)).fetchone()
    if not proof:
        raise c.Problem('Generate a fresh DNS verification record first.', 409)
    c.rpc('dns.verify', domain=host, token=proof['token'])
    result = db.execute('UPDATE domain_proofs SET verified=? WHERE account_id=? AND host=? AND token=?',
                        (now, account['id'], host, proof['token']))
    if result.rowcount != 1:
        raise c.Problem('The verification record changed. Verify the current record.', 409)
    return {'message': 'Domain ownership verified. You can save this domain now.'}


def require_domain_proof(db, user, account, host, *, current=False):
    if user['role'] == 'admin':
        return
    proof = db.execute('SELECT verified,expires FROM domain_proofs WHERE account_id=? AND host=?',
                       (account['id'], host)).fetchone()
    if not proof or not proof['verified'] or (current and proof['expires'] <= time.time()):
        raise c.Problem('Verify the domain’s DNS TXT record before continuing.', 409)

def site_security(db, user, account, method, env, body, ip):
    query = parse_qs(env.get('QUERY_STRING', ''))
    host = c.domain(query.get('domain', [''])[0] if method == 'GET' else body.get('domain'))
    find_domain(db, account, host)
    if method == 'GET':
        return c.rpc('site_security.get', name=account['name'], domain=host)
    action = allowed(body, {'set', 'remove', 'blocklist'})
    result = c.rpc(f'site_security.{action}', name=account['name'], domain=host,
                   path=body.get('path'), username=body.get('username'), password=body.get('password'),
                   addresses=body.get('addresses'))
    c.audit(db, user['id'], f'site_security.{action}', host, ip)
    return result


def leech_protection(db, user, account, method, env, body, ip):
    query = parse_qs(env.get('QUERY_STRING', ''))
    host = c.domain(query.get('domain', [''])[0] if method == 'GET' else body.get('domain'))
    find_domain(db, account, host)
    if method == 'GET':
        return c.rpc('leech.list', name=account['name'], domain=host)
    action = allowed(body, {'set', 'unlock'})
    result = c.rpc('leech.' + action, name=account['name'], domain=host, path=body.get('path'), limit=body.get('limit'))
    c.audit(db, user['id'], 'leech.' + action, host, ip)
    return result


def modsecurity(db, user, account, method, env, body, ip):
    query = parse_qs(env.get('QUERY_STRING', ''))
    host = c.domain(query.get('domain', [''])[0] if method == 'GET' else body.get('domain'))
    find_domain(db, account, host)
    if method == 'GET':
        return c.rpc('modsec.get', name=account['name'], domain=host)
    allowed(body, {'set'})
    result = c.rpc('modsec.set', name=account['name'], domain=host, settings=body.get('settings'))
    c.audit(db, user['id'], 'modsec.set', host, ip)
    return result


def site_options(db, user, account, method, env, body, ip):
    query = parse_qs(env.get('QUERY_STRING', ''))
    host = c.domain(query.get('domain', [''])[0] if method == 'GET' else body.get('domain'))
    find_domain(db, account, host)
    if method == 'GET':
        return c.rpc('site_options.get', name=account['name'], domain=host)
    allowed(body, {'set'})
    section = body.get('section')
    if section not in ('indexes', 'error_pages', 'hotlink', 'mime', 'optimize'):
        raise c.Problem('Choose indexes, error pages, hotlink protection or MIME types.')
    result = c.rpc('site_options.set', name=account['name'], domain=host, section=section, values=body.get('values'))
    c.audit(db, user['id'], f'site_options.{section}', host, ip)
    return result


def ssh(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('ssh.list', name=account['name'])
    action = allowed(body, {'add', 'remove'})
    result = c.rpc(f'ssh.{action}', name=account['name'], public_key=body.get('public_key'),
                   label=body.get('label'), fingerprint=body.get('fingerprint'))
    c.audit(db, user['id'], f'ssh.{action}', account['id'], ip)
    return result


def sftp(db, user, account, method, body, ip):
    if method == 'GET':
        return c.rpc('sftp.list', name=account['name'])
    action = allowed(body, {'add', 'remove'})
    result = c.rpc(f'sftp.{action}', name=account['name'], public_key=body.get('public_key'),
                   label=body.get('label'), fingerprint=body.get('fingerprint'))
    c.audit(db, user['id'], f'sftp.{action}', account['id'], ip)
    return result


MAIL_VIEWS = {'rules', 'usage', 'track', 'deliverability'}
MAIL_EXTRA_FIELDS = {
    'import': ('content',), 'list_save': ('address', 'settings'), 'list_remove': ('address',),
    'greylisting': ('enabled',), 'hold': ('address', 'settings'), 'held': ('address',),
    'held_release': ('address', 'ids', 'allow'), 'held_delete': ('address', 'ids'),
    'keys': ('address',), 'key_generate': ('address', 'passphrase'), 'key_import': ('address', 'key'),
    'key_export': ('address', 'fingerprint', 'secret', 'passphrase'), 'key_delete': ('address', 'fingerprint'),
}


def mail(db, user, account, method, body, ip, env=None):
    if method == 'GET':
        query = parse_qs((env or {}).get('QUERY_STRING', ''))
        tool = query.get('tool', [''])[0]
        if not tool:
            return c.rpc('mail.list', name=account['name'])
        if tool not in MAIL_VIEWS:
            raise c.Problem('Choose a supported mail view.')
        return c.rpc(f'mail.{tool}', name=account['name'], domain=query.get('domain', [None])[0],
                     query=query.get('query', [''])[0])
    action = allowed(body, {'domain', 'create', 'password', 'quota', 'state', 'retire', 'restore',
                            'forward', 'unforward', 'default', 'autoresponder', 'filters', 'spam',
                            'import', 'list_save', 'list_remove', 'greylisting', 'hold', 'held', 'held_release',
                            'held_delete', 'keys', 'key_generate', 'key_import', 'key_export', 'key_delete'})
    if action in MAIL_EXTRA_FIELDS:
        fields = {key: body.get(key) for key in MAIL_EXTRA_FIELDS[action]}
        result = c.rpc(f'mail.{action}', name=account['name'], **fields)
        if action not in ('held', 'keys', 'key_export'):
            c.audit(db, user['id'], f'mail.{action}', account['id'], ip)
        return result
    if action in ('default', 'autoresponder', 'filters', 'spam'):
        if action == 'default':
            host = c.domain(body.get('domain'))
            find_domain(db, account, host)
        result = c.rpc(f'mail.{action}', name=account['name'], domain=body.get('domain'), address=body.get('address'),
                       target=body.get('target'), settings=body.get('settings'), scope=body.get('scope'),
                        rules=body.get('rules'), enabled=body.get('enabled'))
        c.audit(db, user['id'], f'mail.{action}', account['id'], ip)
        return result
    if action == 'domain':
        host = c.domain(body.get('domain'))
        find_domain(db, account, host)
        if body.get('enabled') is True:
            require_domain_proof(db, user, account, host)
    fields = {key: body.get(key) for key in ('domain', 'address', 'target', 'password', 'quota_mib',
                                            'enabled', 'confirm')}
    result = c.rpc(f'mail.{action}', name=account['name'], **fields)
    c.audit(db, user['id'], f'mail.{action}', account['id'], ip)
    return result
