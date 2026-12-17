# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Serialized root broker. Only a dedicated local UID can call fixed operations.
Registry and generated service configs are root-owned. Never executes a shell.
"""
import fcntl
import grp
import json
import logging
import os
from pathlib import Path
import pwd
import socket
import socketserver
import stat
import struct
import subprocess
import tempfile
import time
import re
import shutil
import sys
from backend.core import name,domain,Problem
from agent import cron_exec, databases, dns, files, file_tools, ftp, leech, mail, mail_rules, malware, modsecurity, metrics, php_settings, process_manager, quotas, remote_db, resource_history, runtimes, sftp_access, ssh_access, site_logs, site_options, site_security, sites, webdisk

BASE=Path('/srv/almapanel/accounts')
REGISTRY=Path('/var/lib/almapanel-agent/registry.json')
ROOT=Path(__file__).resolve().parents[1]
PHP_UNIT = os.environ.get('ALMA_PHP_UNIT', 'php8.3-fpm')
PHP_BIN = os.environ.get('ALMA_PHP_BIN', '/usr/sbin/php-fpm8.3')
PHP_POOL = Path(os.environ.get('ALMA_PHP_POOL', '/etc/php/8.3/fpm/pool.d'))
PHP_RUN = os.environ.get('ALMA_PHP_RUN', '/run/php')
WEB_USER = os.environ.get('ALMA_WEB_USER', 'www-data')
SERVICES = {'nginx', PHP_UNIT}


def runtime_capabilities():
    legacy = runtimes.fallback(PHP_UNIT, PHP_BIN, PHP_POOL, PHP_RUN, WEB_USER)
    return runtimes.load(runtimes.CAPABILITIES, legacy, WEB_USER)

def run(argv, *, timeout=120, **kw):
    environment = kw.pop('env', {'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8'})
    return subprocess.run(argv,check=True,capture_output=True,text=True,timeout=timeout,
                          env=environment,**kw).stdout

def atomic(path,content,mode=0o600, *, group=None):
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.alma-')
    try:
        if group is not None:
            os.fchown(fd, 0, group)
        os.fchmod(fd,mode)
        with os.fdopen(fd,'w') as f: f.write(content);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def registry():
    return json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {}

def save(data): atomic(REGISTRY,json.dumps(data,indent=2))

def vhost(account,host,suspended=False):
    return sites.render(BASE, PHP_RUN, account, host, {}, suspended)

def php_pool(account, settings=None, version=None, capabilities=None):
    name(account)
    values = php_settings.settings(settings) if settings else php_settings.DEFAULTS
    if capabilities is None:
        socket_path = f'{PHP_RUN}/alma-{account}.sock'
    else:
        version = runtimes.php_version(version, capabilities)
        socket_path = runtimes.php_socket(account, version, capabilities)
    return f"""[alma-{account}]
user = ap_{account}
group = ap_{account}
listen = {socket_path}
listen.owner = {WEB_USER}
listen.group = {WEB_USER}
listen.mode = 0600
pm = ondemand
pm.max_children = 2
pm.process_idle_timeout = 10s
pm.max_requests = 300
clear_env = yes
chdir = {BASE}/{account}/public_html
php_admin_value[memory_limit] = {values['memory_mib']}M
php_admin_value[upload_max_filesize] = {values['upload_mib']}M
php_admin_value[post_max_size] = {values['upload_mib'] + 1}M
php_admin_value[max_execution_time] = {values['execution_seconds']}
request_terminate_timeout = {values['execution_seconds'] + 5}s
php_admin_flag[display_errors] = {'on' if values['show_errors'] else 'off'}
php_admin_value[session.save_path] = {BASE}/{account}/runtime
php_admin_value[upload_tmp_dir] = {BASE}/{account}/runtime
php_admin_value[open_basedir] = {BASE}/{account}:/usr/share/php
php_admin_flag[log_errors] = on
php_admin_value[error_log] = {BASE}/{account}/runtime/php-error.log
security.limit_extensions = .php
"""

def configs(changes,service,validator):
    originals={p:p.read_text() if p.exists() else None for p in changes}
    try:
        for p,content in changes.items():
            if content is None:
                p.unlink(missing_ok=True)
            else:
                atomic(p,content,0o644)
        run(validator)
        run(['/usr/bin/systemctl','reload',service])
    except BaseException:
        for p,content in originals.items():
            if content is None: p.unlink(missing_ok=True)
            else: atomic(p,content,0o644)
        try: run(validator);run(['/usr/bin/systemctl','reload',service])
        except Exception: logging.exception('Configuration rollback reload failed')
        raise


def php_configs(changes, versions, capabilities):
    """Validate every affected FPM daemon before reloading any of them."""
    originals = {path: path.read_text() if path.exists() else None for path in changes}
    profiles = [capabilities['php'][version] for version in sorted(set(versions))]
    try:
        for path, content in changes.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, content, 0o644)
        for profile in profiles:
            run([profile['binary'], '-t'])
        for unit in dict.fromkeys(profile['unit'] for profile in profiles):
            run(['/usr/bin/systemctl', 'reload', unit])
    except BaseException:
        for path, content in originals.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, content, 0o644)
        try:
            for profile in profiles:
                run([profile['binary'], '-t'])
            for unit in dict.fromkeys(profile['unit'] for profile in profiles):
                run(['/usr/bin/systemctl', 'reload', unit])
        except Exception:
            logging.exception('PHP configuration rollback reload failed')
        raise


def unit_config(path, content):
    original = path.read_text() if path.exists() else None
    try:
        if content is None:
            path.unlink(missing_ok=True)
        else:
            atomic(path, content, 0o644)
        run(['/usr/bin/systemctl', 'daemon-reload'])
    except BaseException:
        if original is None:
            path.unlink(missing_ok=True)
        else:
            atomic(path, original, 0o644)
        try:
            run(['/usr/bin/systemctl', 'daemon-reload'])
        except Exception:
            logging.exception('Systemd unit rollback reload failed')
        raise

def account_create(account, *, retry=False):
    name(account)
    data=registry()
    previous = data.get(account)
    if previous:
        if previous['state'] == 'active':
            return {'message': 'Account already provisioned.'}
        if (not retry or previous['state'] not in ('failed', 'provisioning') or previous.get('domains')
                or set(previous) - {'state', 'domains'}):
            raise ValueError('Account requires administrator recovery; inspect the agent registry.')
    username='ap_'+account
    try: pwd.getpwnam(username)
    except KeyError: pass
    else: raise ValueError('Linux user already exists. Reconcile the account on the server before retrying.')
    try: grp.getgrnam(username)
    except KeyError: pass
    else: raise ValueError('Linux group already exists. Reconcile the account on the server before retrying.')
    home=BASE/account
    capabilities = runtime_capabilities()
    version = capabilities['default_php']
    pool = runtimes.php_pool_path(account, version, capabilities)
    socket_path = Path(runtimes.php_socket(account, version, capabilities))
    if any(os.path.lexists(path) for path in (home, pool, socket_path)):
        raise ValueError('Account home or PHP pool already exists. Reconcile it on the server before retrying.')
    if not account_files_writable():
        raise ValueError('The agent sees /etc as read-only. Apply the provisioning service update before retrying.')
    data[account]={'state':'provisioning','domains':[]};save(data)
    # Failures deliberately retain customer state; recovery is explicit, never recursive userdel.
    try:
        try:
            run(['/usr/sbin/useradd','--user-group','--no-create-home','--home-dir',str(home),'--shell','/usr/sbin/nologin',username])
        except subprocess.CalledProcessError as error:
            logging.error('useradd for %s exited %s: %r', username, error.returncode, (error.stderr or '')[:500])
            raise ValueError(f'Linux useradd exited with status {error.returncode}. Review the almapanel-agent journal.') from None
        p=pwd.getpwnam(username)
        home.mkdir(mode=0o750)
        os.chown(home, 0, p.pw_gid)
        # Systemd's umask enters this block with the home private to root.
        home.chmod(0o750)
        for child in ('public_html','runtime'):
            path=home/child;path.mkdir(mode=0o750);os.chown(path,p.pw_uid,p.pw_gid)
        # Grant only the web-server read/traverse ACL; other tenants have no access.
        run(['/usr/bin/setfacl','-m',f'u:{WEB_USER}:--x',str(home)])
        run(['/usr/bin/setfacl','-m',f'u:{WEB_USER}:r-x,d:u:{WEB_USER}:r-x',str(home/'public_html')])
        php_configs({pool: php_pool(account, version=version, capabilities=capabilities)},
                    [version], capabilities)
        data[account]['state']='active';save(data)
        return {'message':'Linux account and PHP-FPM pool provisioned.'}
    except Exception:
        data[account]['state']='failed';save(data);raise


TERMINATED = Path(os.environ.get('ALMA_TERMINATED', '/srv/almapanel/terminated'))


def account_terminate(account, data, args):
    """Remove a suspended account from every service, keeping an archive for recovery.

    Each step tolerates having run before, so a failed termination can be retried.
    The archive holds the home folder, mail, database dumps and DNS zones.
    """
    meta = data[account]
    if meta['state'] != 'suspended':
        raise ValueError('Suspend the account before terminating it.')
    if args.get('confirm') != account:
        raise ValueError('Type the account name to confirm termination.')
    username = 'ap_' + account
    TERMINATED.mkdir(mode=0o700, parents=True, exist_ok=True)
    archive = TERMINATED / meta.get('terminating', f"{account}-{time.strftime('%Y%m%d%H%M%S', time.gmtime())}")
    archive.mkdir(mode=0o700, exist_ok=True)
    meta['terminating'] = archive.name
    save(data)
    manifest = {'account': account, 'started': int(time.time()), 'domains': list(meta.get('domains', [])),
                'databases': [], 'zones': sorted(meta.get('zones', {})), 'mail': bool(meta.get('mail'))}
    # 1. Stop and remove services that run as the account.
    sync_apps(account, meta, False)
    for app in list(meta.get('apps', {})):
        unit_config(runtimes.SYSTEMD / runtimes.app_unit_name(account, app), None)
    if meta.get('webdisk') or (webdisk.SYSTEMD / webdisk.unit_name(account)).exists():
        try:
            run(['/usr/bin/systemctl', 'disable', '--now', webdisk.unit_name(account)], timeout=30)
        except subprocess.SubprocessError:
            pass
        location = webdisk.NGINX_DIR / f'{account}.conf'
        if location.exists():
            configs({location: None}, 'nginx', ['/usr/sbin/nginx', '-t'])
        unit_config(webdisk.SYSTEMD / webdisk.unit_name(account), None)
        (webdisk.AUTH_DIR / account).unlink(missing_ok=True)
    # 2. Remove every way in.
    meta['ssh_keys'], meta['sftp_keys'] = [], []
    ssh_access.sync(account, meta, atomic, run)
    sftp_access.sync(account, meta, atomic)
    if meta.pop('ftp_accounts', None) and ftp.profile():
        ftp.apply(data, atomic)
    if meta.get('remote_db_hosts'):
        meta['remote_db_hosts'] = []
        remote_db.sync(account, meta, run)
        remote_db.apply_firewall(data, run, atomic, remote_db.profile())
    # 3. Databases: dump into the archive, then drop.
    for slug, item in sorted(meta.get('databases', {}).items()):
        engine = item['engine']
        bare = databases.db_name(account, slug, item)
        target = archive / f"{bare}.{'sql' if engine == 'mariadb' else 'pgdump'}"
        if not target.exists():
            command = (['/usr/bin/mariadb-dump', '--no-defaults', '--user=root', '--protocol=socket',
                        '--single-transaction', '--routines', '--triggers', '--databases', bare] if engine == 'mariadb' else
                       ['/usr/sbin/runuser', '-u', 'postgres', '--', '/usr/bin/pg_dump', '-Fc', bare])
            with open(target.with_suffix('.partial'), 'wb') as stream:
                subprocess.run(command, stdout=stream, stderr=subprocess.PIPE, check=True, timeout=1800)
            target.with_suffix('.partial').rename(target)
        manifest['databases'].append({'name': bare, 'engine': engine, 'dump': target.name})
        databases.drop(engine, bare, run, owner_role='name' in item)
        del meta['databases'][slug]
        save(data)
    for user, entry in sorted(meta.get('database_users', {}).items()):
        databases.drop_user(entry['engine'], user, run)
        del meta['database_users'][user]
        save(data)
    # 4. DNS zones.
    settings = dns.profile()
    if meta.get('zones') and settings:
        (archive / 'zones.json').write_text(json.dumps(meta['zones'], indent=1))
        include = settings['directory'] / 'almapanel-zones.conf'
        removed = {settings['directory'] / f'alma-{host}.zone': None for host in meta['zones']}
        meta['zones'] = {}
        checker = next(path for path in ('/usr/bin/named-checkconf', '/usr/sbin/named-checkconf') if Path(path).is_file())
        configs({**removed, include: dns.inventory(settings, data)}, settings['service'], [checker, '-z'])
        save(data)
    # 5. Mail: archive the mail store, then rewrite the maps without this account.
    if meta.get('mail'):
        (archive / 'mail.json').write_text(json.dumps(meta['mail'], indent=1))
        store = mail_rules.VMAIL / account
        if store.is_dir() and not store.is_symlink():
            os.rename(store, archive / 'mail')
        meta.pop('mail')
        mail_settings = mail.profile()
        if mail_settings:
            mail.apply(data, mail_settings, run, atomic, save)
    # 6. Websites and PHP pools.
    configs({path: None for path in site_configs(account, meta)}, 'nginx', ['/usr/sbin/nginx', '-t'])
    capabilities = runtime_capabilities()
    versions = account_php_versions(meta, capabilities)
    pools = {runtimes.php_pool_path(account, version, capabilities): None for version in versions}
    php_configs(pools, versions, capabilities)
    # 7. Processes, Linux user and files.
    try:
        run(['/usr/bin/pkill', '-KILL', '-u', username], timeout=15)
    except subprocess.CalledProcessError:
        pass
    try:
        pwd.getpwnam(username)
    except KeyError:
        pass
    else:
        run(['/usr/sbin/userdel', username], timeout=30)
    try:
        grp.getgrnam(username)
        run(['/usr/sbin/groupdel', username], timeout=30)
    except KeyError:
        pass
    home = BASE / account
    if home.is_dir() and not home.is_symlink():
        os.rename(home, archive / 'home')
    manifest['finished'] = int(time.time())
    (archive / 'manifest.json').write_text(json.dumps(manifest, indent=1))
    del data[account]
    save(data)
    return {'message': 'Account terminated. An archive is kept until it is purged.', 'archive': archive.name}


def archive_purge(args):
    """Delete one termination archive permanently."""
    entry = args.get('archive')
    if not isinstance(entry, str) or not re.fullmatch(r'[a-z][a-z0-9]{2,15}-[0-9]{14}', entry):
        raise ValueError('Choose a termination archive.')
    path = TERMINATED / entry
    if not path.is_dir() or path.is_symlink():
        return {'message': 'The archive was already removed.'}
    shutil.rmtree(path)
    return {'message': 'Archive deleted permanently.'}


def quota_bytes(meta):
    value = meta.get('quota', {}).get('disk_mib')
    return value * 1048576 if value else None


def quota_note(meta):
    if not meta.get('quota', {}).get('disk_mib') and not meta.get('quota', {}).get('inodes'):
        return 'This package has no disk or inode limit.'
    if quotas.profile():
        return 'Disk and inode limits are enforced by the filesystem.'
    return 'Disk and inode limits are recorded but not yet enforced on this server.'


def account_files_writable():
    return not os.statvfs('/etc').f_flag & os.ST_RDONLY

def ensure_account_private(home, tenant):
    private = home / 'panel-files'
    # Only root can create or replace a direct child of the account home.
    try:
        private.mkdir(mode=0o700)
    except FileExistsError:
        if private.is_symlink() or not private.is_dir() or private.stat().st_uid != tenant.pw_uid:
            raise ValueError('Invalid account storage. Ask the server administrator to inspect it.')
    else:
        os.chown(private, tenant.pw_uid, tenant.pw_gid)
    return private


def files_argv(account, home, request):
    argv = [sys.executable, '-I', str(ROOT / 'agent/files.py'), str(home)]
    if request.get('action') in files.PRIVATE_ACTIONS | files.GIT_ACTIONS | {'sql_import', 'sql_export', 'sql_download', 'sql_delete'}:
        argv.append(str(ensure_account_private(BASE / account, pwd.getpwnam('ap_' + account))))
    return argv


def tenant_files(account, tenant, home, request):
    timeout = 140 if request.get('action') in ('wordpress_install', 'easy_web_install', 'classicpress_install', 'git_vc_add', 'git_vc_fetch', 'git_vc_deploy') else 90
    child = subprocess.run(
        files_argv(account, home, request), input=json.dumps(request), capture_output=True,
        text=True, timeout=timeout, user=tenant.pw_uid, group=tenant.pw_gid, extra_groups=[],
        umask=0o027, cwd=home, env={'PATH': '/usr/bin:/bin', 'HOME': str(home.parent), 'LANG': 'C.UTF-8'},
    )
    result = json.loads(child.stdout)
    if not result['ok']:
        raise ValueError(result['error'])
    return result['data']


def site_configs(account, meta, suspended=False):
    metrics.LOG_DIR.mkdir(exist_ok=True, mode=0o750)
    capabilities = runtime_capabilities()
    sockets = {version: runtimes.php_socket(account, version, capabilities)
               for version in capabilities['php']}
    sockets[None] = sockets[capabilities['default_php']]
    return {sites.site_path(host): sites.render(BASE, sockets, account, host, meta, suspended)
            for host in meta['domains']}


def account_php_versions(meta, capabilities):
    versions = {capabilities['default_php']}
    versions.update(site.get('php_version') for site in meta.get('sites', {}).values()
                    if site.get('php_version'))
    return versions


def php_pool_changes(account, before, after, capabilities, settings=None):
    old = account_php_versions(before, capabilities)
    new = account_php_versions(after, capabilities)
    values = settings if settings is not None else after.get('php')
    configure = new if settings is not None else new - old
    changes = {runtimes.php_pool_path(account, version, capabilities):
               php_pool(account, values, version, capabilities) for version in configure}
    for version in old - new:
        changes[runtimes.php_pool_path(account, version, capabilities)] = None
    return changes, old | new


def apply_sites(account, data, before):
    changes = site_configs(account, data[account])
    for removed in set(before['domains']) - set(data[account]['domains']):
        changes[sites.site_path(removed)] = None
    configs(changes, 'nginx', ['/usr/sbin/nginx', '-t'])
    try:
        save(data)
    except OSError:
        restore = site_configs(account, before)
        for added in set(data[account]['domains']) - set(before['domains']):
            restore[sites.site_path(added)] = None
        configs(restore, 'nginx', ['/usr/sbin/nginx', '-t'])
        raise


def validate_site_root(account, settings):
    if settings['kind'] != 'site' or not settings['root']:
        return
    tenant = pwd.getpwnam('ap_' + account)
    home = BASE / account / 'public_html'
    tenant_files(account, tenant, home, {'action': 'folder_check', 'path': settings['root']})


def manage_site(operation, account, data, args):
    from copy import deepcopy

    meta = data[account]
    if operation == 'domain.list':
        return {'primary': sites.primary(meta), 'acme_available': sites.CERTBOT.is_file(),
                'sites': [{'name': host, **sites.site_for(meta, host),
                           'certificate': sites.certificate_status(host, meta, run)}
                          for host in meta['domains']]}
    host = domain(args.get('domain'))
    before = deepcopy(meta)
    site = meta.setdefault('sites', {}).setdefault(host, {})
    if operation == 'domain.create':
        if host in meta['domains']:
            return {'message': 'Domain already configured.'}
        if (sites.LE_DIR / host / 'fullchain.pem').exists():
            raise ValueError('A previous certificate for this name remains. Ask the server administrator to clear the old lineage.')
        if any(host in other['domains'] for other in data.values()):
            raise ValueError('Domain belongs to another account.')
        path = sites.site_path(host)
        if path.exists() or path.is_symlink():
            raise ValueError('Unmanaged configuration exists; manual recovery required.')
        meta['sites'][host] = sites.settings(meta, host, args)
        validate_site_root(account, meta['sites'][host])
        meta['domains'].append(host)
    else:
        if host not in meta['domains']:
            if operation == 'domain.remove' and args.get('missing_ok') is True:
                return {'message': 'Unprovisioned domain reservation released.'}
            raise ValueError('Domain does not belong to this account.')
        if operation == 'domain.edit':
            if site.get('proxy_app') and args.get('kind', 'site') != 'site':
                raise ValueError('Remove the attached application before changing this website type.')
            meta['sites'][host] = sites.settings(meta, host, args)
            validate_site_root(account, meta['sites'][host])
        elif operation == 'domain.primary':
            if site.get('kind', 'site') != 'site':
                raise ValueError('Choose a website as the primary domain.')
            meta['primary'] = host
        elif operation == 'domain.remove':
            if site.get('proxy_app'):
                raise ValueError('Remove the attached application before removing this website.')
            if any(sites.site_for(meta, other).get('kind') == 'alias' and
                   sites.site_for(meta, other).get('target') == host for other in meta['domains']):
                raise ValueError('Remove the aliases for this website first.')
            if host in meta.get('mail', {}).get('domains', []):
                raise ValueError('Disable local mail for this domain first.')
            if host in meta.get('zones', {}):
                raise ValueError('Remove its managed DNS zone before removing the domain.')
            meta['domains'].remove(host)
            del meta['sites'][host]
        elif operation == 'tls.issue':
            if not sites.CERTBOT.is_file():
                raise ValueError('Install Certbot through the server administration guide first.')
            challenge_dir = sites.ACME_ROOT / host / '.well-known' / 'acme-challenge'
            challenge_dir.mkdir(parents=True, exist_ok=True, mode=0o755)
            for path in (sites.ACME_ROOT, sites.ACME_ROOT / host, challenge_dir.parent, challenge_dir):
                path.chmod(0o755)
            run(sites.acme_argv(host, args.get('email')), timeout=105)
            site['tls'] = 'acme'
        elif operation == 'tls.upload':
            return install_site_certificate(account, host, data, before, args)
        elif operation == 'tls.redirect':
            if not site.get('tls') or type(args.get('enabled')) is not bool:
                raise ValueError('Install a site certificate before enabling an HTTPS redirect.')
            site['force_https'] = args['enabled']
        else:
            raise ValueError('Domain operation not allowed.')
    meta['primary'] = sites.primary(meta)
    capabilities = runtime_capabilities()
    changes, affected = php_pool_changes(account, before, meta, capabilities)
    if changes:
        php_configs(changes, affected, capabilities)
    try:
        apply_sites(account, data, before)
    except Exception:
        if changes:
            rollback, affected = php_pool_changes(account, meta, before, capabilities)
            php_configs(rollback, affected, capabilities)
        raise
    if operation == 'domain.remove':
        for rule in site.get('privacy', {}).values():
            (site_security.AUTH_ROOT / host / (rule['id'] + '.passwd')).unlink(missing_ok=True)
    return {'message': 'Website configuration applied.'}


def install_site_certificate(account, host, data, before, args):
    certificate, key = args.get('certificate'), args.get('key')
    sites.validate_certificate(host, certificate, key, run)
    path = sites.TLS_DIR / host
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = {path / 'chain.pem': certificate, path / 'key.pem': key}
    previous = {file: file.read_text() if file.exists() else None for file in files}
    try:
        for file, contents in files.items():
            atomic(file, contents)
        data[account]['sites'][host]['tls'] = 'custom'
        apply_sites(account, data, before)
    except Exception:
        for file, contents in previous.items():
            if contents is None:
                file.unlink(missing_ok=True)
            else:
                atomic(file, contents)
        try:
            configs(site_configs(account, before), 'nginx', ['/usr/sbin/nginx', '-t'])
        except Exception:
            logging.exception('Site TLS rollback reload failed')
        raise
    return {'message': 'Site certificate installed.'}


def protect_site(operation, account, data, args):
    from copy import deepcopy
    from hashlib import sha256

    host = domain(args.get('domain'))
    meta = data[account]
    if host not in meta['domains']:
        raise ValueError('Domain does not belong to this account.')
    site = meta.setdefault('sites', {}).setdefault(host, {})
    if site.get('kind', 'site') != 'site':
        raise ValueError('Choose a website instead of an alias or redirect.')
    if operation == 'site_security.get':
        return {'blocked': site.get('blocked', []), 'tls': bool(site.get('tls')),
                'privacy': [{**entry, 'path': path} for path, entry in sorted(site.get('privacy', {}).items())]}
    before = deepcopy(meta)
    if operation == 'site_security.blocklist':
        site['blocked'] = site_security.networks(args.get('addresses'))
        apply_sites(account, data, before)
        return {'message': 'Website IP blocklist saved.'}
    path = site_security.rules_path(args.get('path'))
    rules = site.setdefault('privacy', {})
    if operation == 'site_security.remove':
        if path not in rules:
            raise ValueError('Directory privacy rule not found.')
        old = rules.pop(path)
        apply_sites(account, data, before)
        (site_security.AUTH_ROOT / host / (old['id'] + '.passwd')).unlink(missing_ok=True)
        return {'message': 'Directory privacy rule removed.'}
    if operation != 'site_security.set':
        raise ValueError('Website security operation not allowed.')
    if not site.get('tls'):
        raise ValueError('Install a site certificate before adding directory privacy.')
    if any(sites.site_for(meta, alias).get('target') == host and
           sites.site_for(meta, alias).get('kind') == 'alias' for alias in meta['domains']):
        raise ValueError('Remove aliases pointing to this website before adding directory privacy.')
    # Alternative roots in this account can expose the same content at another
    # hostname. Full-site authentication is the supported isolated arrangement.
    root = site.get('root', '')
    for other in data[account]['domains']:
        if other == host:
            continue
        peer = sites.site_for(meta, other)
        if peer.get('kind', 'site') != 'site':
            continue
        other_root = peer.get('root', '')
        if sites.overlaps(root, other_root):
            raise ValueError('Directory privacy requires a document root that does not overlap another website.')
    if path not in rules and len(rules) >= site_security.MAX_RULES:
        raise ValueError('This website can have up to 10 directory privacy rules.')
    record = site_security.password_line(args.get('username'), args.get('password'), run)
    scope = site_security.AUTH_ROOT / host
    scope.mkdir(parents=True, exist_ok=True, mode=0o750)
    web_gid = grp.getgrnam(WEB_USER).gr_gid
    for folder in (scope, site_security.AUTH_ROOT):
        os.chown(folder, 0, web_gid)
        folder.chmod(0o750)
    hash_id = sha256((host + path).encode()).hexdigest()[:24]
    credential = scope / (hash_id + '.passwd')
    prior = credential.read_text() if credential.is_file() else None
    try:
        atomic(credential, record, 0o640)
        os.chown(credential, 0, web_gid)
        # A new password keeps the Leech Protection limit and clears any lock.
        kept = {'leech': rules[path]['leech']} if rules.get(path, {}).get('leech') else {}
        rules[path] = {'id': hash_id, 'username': args['username'], **kept}
        apply_sites(account, data, before)
    except Exception:
        if prior is None:
            credential.unlink(missing_ok=True)
        else:
            atomic(credential, prior, 0o640)
            os.chown(credential, 0, web_gid)
        raise
    return {'message': 'Directory password protection saved.'}


def website_options(operation, account, data, args):
    from copy import deepcopy

    host = domain(args.get('domain'))
    meta = data[account]
    if host not in meta['domains']:
        raise ValueError('Domain does not belong to this account.')
    site = meta.setdefault('sites', {}).setdefault(host, {})
    if site.get('kind', 'site') != 'site':
        raise ValueError('Choose a website instead of an alias or redirect.')
    if operation == 'site_options.get':
        return {'domain': host, **site_options.current(site)}
    if operation != 'site_options.set':
        raise ValueError('Website option operation not allowed.')
    section = args.get('section')
    if section not in site_options.SECTIONS:
        raise ValueError('Choose indexes, error pages, hotlink protection or MIME types.')
    value = site_options.validate(section, args.get('values'))
    before = deepcopy(meta)
    site.setdefault('options', {})[section] = value
    apply_sites(account, data, before)
    labels = {'indexes': 'Directory index settings', 'error_pages': 'Error pages',
              'hotlink': 'Hotlink protection', 'mime': 'MIME types', 'optimize': 'Website optimization'}
    return {'message': labels[section] + ' applied.', section: value}


def website_firewall(operation, account, data, args):
    from copy import deepcopy

    host = domain(args.get('domain'))
    meta = data[account]
    if host not in meta['domains'] or sites.site_for(meta, host).get('kind', 'site') != 'site':
        raise ValueError('Choose a website owned by this account.')
    site = meta.setdefault('sites', {}).setdefault(host, {})
    if operation == 'modsec.get':
        return {'domain': host, 'available': modsecurity.available(),
                'settings': site.get('modsecurity', {'mode': 'off', 'disabled_rules': []}),
                'events': modsecurity.events(host)}
    if operation != 'modsec.set':
        raise ValueError('ModSecurity operation not allowed.')
    if not modsecurity.available():
        raise ValueError('The server administrator needs to run installer/enable-modsecurity.sh first.')
    before = deepcopy(meta)
    site['modsecurity'] = modsecurity.settings(args.get('settings'))
    apply_sites(account, data, before)
    return {'message': 'ModSecurity settings applied.', 'settings': site['modsecurity']}


def install_wordpress(account, data, args, application='wordpress'):
    from copy import deepcopy
    if application == 'easy-web':
        from agent.easy_web import SOURCE_COMMIT, VERSION
        product = 'Easy Web'
        action = 'easy_web_install'
        source = 'allanalmatech/easyWeb'
    elif application == 'classicpress':
        from agent.classicpress import SOURCE_COMMIT, VERSION
        product = 'ClassicPress'
        action = 'classicpress_install'
        source = 'ClassicPress/ClassicPress-release'
    else:
        from agent.wordpress import VERSION
        product = 'WordPress'
        action = 'wordpress_install'
        source = None
    import re

    host = domain(args.get('domain'))
    meta = data[account]
    setting = sites.site_for(meta, host)
    if host not in meta['domains'] or setting.get('kind', 'site') != 'site':
        raise ValueError('Select a website you own.')
    if setting.get('proxy_app'):
        raise ValueError('Remove the attached application before installing a CMS on this website.')
    if setting.get('privacy'):
        raise ValueError('Remove directory privacy rules before switching this document root.')
    certificate = sites.certificate_status(host, meta, run)
    if not setting.get('tls') or certificate['state'] not in ('active', 'expiring'):
        raise ValueError(f'Install a valid TLS certificate before configuring {product}.')
    root = sites.docroot(args.get('destination'))
    if not root:
        raise ValueError('Choose a new folder within public_html.')
    sites.settings(meta, host, {'kind': 'site', 'root': root})
    slug = databases.label(args.get('label'))
    item = meta.get('databases', {}).get(slug)
    if not item or item['engine'] != 'mariadb':
        raise ValueError('Select a MariaDB database owned by this account.')
    login = databases.credentials(account, meta, slug, args.get('db_user'), require_all=True)
    db = login['database']
    if databases.mariadb(run, f"SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA='{databases.checked(db)}';").strip() != '0':
        raise ValueError(f'{product} needs an empty, dedicated database.')
    password = args.get('db_password')
    if not password:
        raise ValueError('Supply the current database password.')
    password = databases.new_password(password)
    title = args.get('title')
    username = args.get('username')
    email = args.get('email')
    secret = args.get('password')
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
        raise ValueError('Enter a site title of 1–120 characters.')
    if not isinstance(username, str) or not re.fullmatch(r'[a-zA-Z0-9_.@-]{3,40}', username):
        raise ValueError(f'Enter a {product} administrator username of 3–40 characters.')
    if (not isinstance(email, str) or len(email) > 254 or
            not re.fullmatch(r'[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}', email)):
        raise ValueError(f'Enter a valid {product} administrator email address.')
    if not isinstance(secret, str) or not 16 <= len(secret) <= 128:
        raise ValueError(f'Use 16–128 characters for the {product} password.')
    tenant = pwd.getpwnam('ap_' + account)
    home = BASE / account / 'public_html'
    tenant_files(account, tenant, home, {
        'action': action, 'destination': root,
        'database': db, 'db_user': login['username'], 'db_password': password, 'url': 'https://' + host,
        'admin': {'title': title, 'username': username, 'email': email, 'password': secret},
    })
    before = deepcopy(meta)
    app_meta = {'type': application, 'version': VERSION}
    if source:
        app_meta.update({'source': source, 'commit': SOURCE_COMMIT})
    meta.setdefault('sites', {})[host] = {**setting, 'root': root, 'force_https': True,
                                        'application': app_meta}
    try:
        apply_sites(account, data, before)
    except Exception:
        raise ValueError(f'{product} files and database were created. The domain could not be switched. Review the Nginx log and set the root manually.') from None
    return {'message': f'{product} {VERSION} installed.', 'url': 'https://' + host + '/wp-admin/'}


def validate_owned_entry(root, entry, uid, suffix):
    entry = runtimes.relative_file(entry, suffix)
    rootfd = os.open(root, file_tools.NOFOLLOW_DIR)
    try:
        parts = file_tools.components(entry)
        parent = file_tools.directory(rootfd, parts[:-1])
        try:
            fd = os.open(parts[-1], file_tools.NOFOLLOW_FILE, dir_fd=parent)
            try:
                details = file_tools.regular(fd)
                if details.st_uid != uid:
                    raise ValueError('Application entry file must be owned by the account.')
            finally:
                os.close(fd)
        finally:
            os.close(parent)
    finally:
        os.close(rootfd)
    return entry


def app_definition(args, capabilities, root, tenant):
    kind = args.get('runtime')
    version = args.get('version')
    if kind not in ('node', 'python') or version not in capabilities[kind]:
        raise ValueError('Choose an installed Node or Python runtime.')
    entry = args.get('entry')
    if kind == 'node':
        entry = validate_owned_entry(root, entry, tenant.pw_uid, '.js')
    else:
        module, callable_name = runtimes.python_entry(entry)
        validate_owned_entry(root, module.replace('.', '/') + '.py', tenant.pw_uid, '.py')
    if type(args.get('enabled', True)) is not bool:
        raise ValueError('App enabled state must be on or off.')
    host = domain(args.get('domain'))
    return {'runtime': kind, 'version': version, 'entry': entry, 'domain': host,
            'enabled': args.get('enabled', True)}


def app_details(account, app, definition):
    return {'name': app, **definition, 'proxy': runtimes.proxy_metadata(account, app)}


def sync_apps(account, meta, active):
    for app, definition in sorted(meta.get('apps', {}).items()):
        unit = runtimes.app_unit_name(account, app)
        action = 'start' if active and definition.get('enabled', True) else 'stop'
        run(['/usr/bin/systemctl', action, unit], timeout=30)


def manage_app(operation, account, data, args):
    from copy import deepcopy
    meta = data[account]
    apps = meta.setdefault('apps', {})
    if operation == 'app.list':
        return {'apps': [app_details(account, app, definition)
                         for app, definition in sorted(apps.items())],
                'domains': [host for host in meta['domains']
                            if sites.site_for(meta, host).get('kind', 'site') == 'site'
                            and not sites.site_for(meta, host).get('application')
                            and not sites.site_for(meta, host).get('proxy_app')]}
    app = runtimes.slug(args.get('app'))
    unit = runtimes.app_unit_name(account, app)
    path = runtimes.SYSTEMD / unit
    if operation in ('app.start', 'app.stop', 'app.restart'):
        if app not in apps:
            raise ValueError('Application not found.')
        action = operation.split('.')[1]
        before = deepcopy(meta)
        apps[app]['enabled'] = action != 'stop'
        changed = deepcopy(meta)
        try:
            if action == 'start':
                run(['/usr/bin/systemctl', action, unit], timeout=30)
                apply_sites(account, data, before)
            else:
                apply_sites(account, data, before)
                run(['/usr/bin/systemctl', action, unit], timeout=30)
        except Exception:
            meta.clear(); meta.update(before)
            try:
                if action == 'start': run(['/usr/bin/systemctl', 'stop', unit], timeout=30)
                apply_sites(account, data, changed)
            except Exception: logging.exception('Application site rollback failed')
            raise
        return {'message': f'Application {action} requested.'}
    if operation == 'app.status':
        if app not in apps:
            raise ValueError('Application not found.')
        try:
            state = run(['/usr/bin/systemctl', 'is-active', unit], timeout=10).strip()
        except subprocess.CalledProcessError:
            state = 'inactive'
        return {**app_details(account, app, apps[app]), 'state': state}
    if operation == 'app.logs':
        if app not in apps:
            raise ValueError('Application not found.')
        count = args.get('lines', 100)
        if type(count) is not int or not 1 <= count <= 200:
            raise ValueError('Log line count must be between 1 and 200.')
        output = run(['/usr/bin/journalctl', '--no-pager', '-o', 'short-iso', '-n', str(count),
                      '--unit', unit], timeout=15)
        return {'lines': output[-65536:].splitlines()[-count:]}
    before_meta = deepcopy(meta)
    before = dict(apps)
    if operation == 'app.remove':
        if app not in apps:
            raise ValueError('Application not found.')
        original_unit = path.read_text() if path.exists() else None
        was_enabled = apps[app].get('enabled', True)
        run(['/usr/bin/systemctl', 'stop', unit], timeout=30)
        host = apps[app]['domain']
        del apps[app]
        meta.setdefault('sites', {}).setdefault(host, {}).pop('proxy_app', None)
        try:
            apply_sites(account, data, before_meta)
            unit_config(path, None)
        except Exception:
            meta.clear(); meta.update(before_meta)
            try:
                unit_config(path, original_unit)
                if was_enabled:
                    run(['/usr/bin/systemctl', 'start', unit], timeout=30)
                apply_sites(account, data, {**meta, 'apps': before})
            except Exception:
                logging.exception('Application removal rollback failed')
            raise
        return {'message': 'Application removed.'}
    if operation not in ('app.create', 'app.edit'):
        raise ValueError('Application operation not allowed.')
    if (operation == 'app.create') == (app in apps):
        raise ValueError('Application already exists.' if app in apps else 'Application not found.')
    tenant = pwd.getpwnam('ap_' + account)
    root = BASE / account / 'public_html'
    capabilities = runtime_capabilities()
    definition = app_definition(args, capabilities, root, tenant)
    host = definition['domain']
    if host not in meta['domains'] or sites.site_for(meta, host).get('kind', 'site') != 'site':
        raise ValueError('Choose a website owned by this account.')
    current = sites.site_for(meta, host)
    if current.get('application') or any(item.get('domain') == host and name_ != app
                                         for name_, item in apps.items()):
        raise ValueError('That website already has an application.')
    content = runtimes.render_unit(account, app, definition, capabilities, root,
                                   ROOT / 'agent/wsgi_runner.py')
    original_unit = path.read_text() if path.exists() else None
    if operation == 'app.edit':
        old_host = apps[app]['domain']
        meta.setdefault('sites', {}).setdefault(old_host, {}).pop('proxy_app', None)
    apps[app] = definition
    meta.setdefault('sites', {}).setdefault(host, {})['proxy_app'] = app
    changed = deepcopy(meta)
    try:
        unit_config(path, content)
        action = ('restart' if operation == 'app.edit' else 'start') if definition['enabled'] else 'stop'
        run(['/usr/bin/systemctl', action, unit], timeout=30)
        apply_sites(account, data, before_meta)
    except Exception:
        meta.clear(); meta.update(before_meta)
        try:
            run(['/usr/bin/systemctl', 'stop', unit], timeout=30)
            unit_config(path, original_unit)
            if operation == 'app.edit' and before[app].get('enabled', True):
                run(['/usr/bin/systemctl', 'start', unit], timeout=30)
            apply_sites(account, data, changed)
        except Exception:
            logging.exception('Application rollback failed')
        raise
    return {'message': 'Application configuration applied.',
            'app': app_details(account, app, definition)}


def local_package_root(account, kind, tenant):
    root = BASE / account / 'runtime' / kind
    try:
        root.mkdir(mode=0o750)
    except FileExistsError:
        details = root.lstat()
        if not stat.S_ISDIR(details.st_mode) or details.st_uid != tenant.pw_uid:
            raise ValueError('Invalid account package storage.')
    else:
        os.chown(root, tenant.pw_uid, tenant.pw_gid)
    return root


def package_run(account, kind, action, args):
    capabilities = runtime_capabilities()
    tool = capabilities.get(kind)
    if not tool:
        raise ValueError(f'{kind.title()} package management is not installed.')
    tenant = pwd.getpwnam('ap_' + account)
    root = local_package_root(account, kind, tenant)
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root), 'LANG': 'C.UTF-8'}
    if kind == 'pear':
        directories = ('php_dir', 'data_dir', 'doc_dir', 'test_dir', 'cache_dir', 'download_dir', 'temp_dir', 'bin_dir')
        argv = [tool['binary']]
        for setting in directories:
            argv.extend(['-d', f'{setting}={root / setting}'])
        if action == 'list':
            argv.append('list')
        elif action in ('install', 'remove'):
            argv.extend([action, runtimes.package(args.get('package'), 'pear')])
        else:
            raise ValueError('PEAR operation not allowed.')
        argv = ['/usr/bin/timeout', '--signal=TERM', '--kill-after=5', '115', *argv]
        output = run(argv, timeout=125, user=tenant.pw_uid, group=tenant.pw_gid,
                     extra_groups=[], cwd=root, env=env)
        return {'output': output[-65536:]}
    if action == 'remove':
        raise ValueError('Safe local Perl package removal is not supported.')
    if action == 'install':
        package = runtimes.package(args.get('package'), 'perl')
        env.update({'SHELL': '/bin/sh', 'PERL_MM_USE_DEFAULT': '1', 'NONINTERACTIVE_TESTING': '1',
                    'AUTOMATED_TESTING': '1'})
        if Path(tool['binary']).name == 'cpan':
            argv = [tool['binary'], '-T', '-I', package]
        else:
            argv = [tool['binary'], '--notest', '--local-lib-contained', str(root), package]
        argv = ['/usr/bin/timeout', '--signal=TERM', '--kill-after=5', '115', *argv]
        output = run(argv,
                     timeout=125, user=tenant.pw_uid, group=tenant.pw_gid,
                     extra_groups=[], cwd=root, env=env)
        return {'output': output[-65536:]}
    if action != 'list':
        raise ValueError('Perl operation not allowed.')
    indexes = []
    for parent, directories, names in os.walk(root, followlinks=False):
        directories[:] = [item for item in directories if not (Path(parent) / item).is_symlink()]
        if 'perllocal.pod' in names:
            indexes.append(Path(parent) / 'perllocal.pod')
    output = bytearray()
    for listing in sorted(indexes):
        fd = os.open(listing, file_tools.NOFOLLOW_FILE)
        with os.fdopen(fd, 'rb') as source:
            details = file_tools.regular(source.fileno())
            if details.st_uid != tenant.pw_uid:
                raise ValueError('Perl package index has unexpected ownership.')
            source.seek(max(0, details.st_size - 65536))
            output.extend(source.read(65536))
            output.extend(b'\n')
    return {'output': bytes(output[-65536:]).decode(errors='replace')}


REMOTE_DB_SYNC = {'database.grant', 'database.revoke', 'database.user_create', 'database.user_password',
                  'database.user_rename', 'database.user_delete', 'database.delete', 'database.rename'}


def dispatch(operation,args):
    if operation == 'dns.lookup':
        return dns.lookup(args.get('domain'), args.get('kind'), run)
    if operation == 'dns.verify':
        return dns.verify_txt(args.get('domain'), args.get('token'), run)
    if operation == 'update.trigger':
        if not Path('/etc/almapanel/update-public.pem').is_file():
            raise ValueError('Enroll a release verification key on the server first.')
        run(['/usr/bin/systemctl', '--no-block', 'start', 'almapanel-update.service'])
        return {'message': 'Update check requested. Refresh status shortly.'}
    if operation == 'backup.offsite.trigger':
        if not Path('/etc/almapanel/offsite-backup/repository.json').is_file():
            raise ValueError('Configure the off-site repository first.')
        run(['/usr/bin/systemctl', '--no-block', 'start', 'almapanel-offsite-backup.service'], timeout=10)
        return {'message': 'Off-site backup requested. Refresh status to track the run.'}
    if operation == 'mail.policy_sync':
        settings = mail.profile()
        if not settings:
            raise ValueError('Managed mail is not installed.')
        mail.apply(registry(), settings, run, atomic)
        return {'message': 'Mail maps and policy rules rewritten.'}
    if operation == 'leech.enforce':
        data = registry()
        return leech.enforce(data, atomic, lambda: save(data), WEB_USER)
    if operation == 'runtime.list':
        capabilities = runtime_capabilities()
        return {'default_php': capabilities['default_php'],
                'php': sorted(capabilities['php']), 'node': sorted(capabilities['node']),
                'python': sorted(capabilities['python']),
                'pear': capabilities['pear'] is not None, 'perl': capabilities['perl'] is not None}
    if operation=='system.stats':
        import shutil
        mem={k:int(v.split()[0])*1024 for k,v in (line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())}
        disk=shutil.disk_usage(BASE)
        states={}
        for service in sorted(SERVICES):
            try: states[service]=run(['/usr/bin/systemctl','is-active',service]).strip()
            except subprocess.CalledProcessError: states[service]='inactive or failed'
        return {'load_average':os.getloadavg(),'memory_total':mem['MemTotal'],'memory_available':mem['MemAvailable'],
                'disk_total':disk.total,'disk_used':disk.used,'services':states,'hostname':socket.gethostname(),
                'account_files_writable':account_files_writable()}
    if operation=='service.restart':
        if args.get('service') not in SERVICES: raise ValueError('Service not allowed.')
        service=args['service']
        run(['/usr/sbin/nginx','-t'] if service=='nginx' else [PHP_BIN,'-t'])
        run(['/usr/bin/systemctl','restart',service]);return {'message':'Service restarted.'}
    if operation == 'account.purge':
        return archive_purge(args)
    account=name(args.get('name'))
    if operation=='account.create': return account_create(account, retry=args.get('retry') is True)
    data=registry()
    if account not in data or data[account]['state'] not in ('active','suspended'):
        raise ValueError('Account not provisioned.')
    if operation in ('process.list', 'process.signal'):
        tenant = pwd.getpwnam('ap_' + account)
        if operation == 'process.list':
            return process_manager.listing(tenant.pw_uid)
        return process_manager.send(tenant.pw_uid, args.get('pids'), args.get('signal'))
    if operation == 'quota.apply':
        result = quotas.apply(account, data[account], args.get('disk_mib'), args.get('inodes'), run)
        save(data)
        return result
    if operation == 'quota.usage':
        return quotas.usage(account, data[account], run)
    if operation == 'account.terminate':
        return account_terminate(account, data, args)
    if operation=='account.state':
        state=args.get('state')
        if state not in ('active','suspended'): raise ValueError('Invalid state.')
        meta = data[account]
        previous = meta['state']
        mail_settings = mail.profile() if meta.get('mail') else None
        configs(site_configs(account, meta, suspended=state == 'suspended'), 'nginx', ['/usr/sbin/nginx', '-t'])
        meta['state'] = state
        try:
            sftp_access.sync(account, meta, atomic)
            ssh_access.sync(account, meta, atomic, run)
            sync_apps(account, meta, state == 'active')
            webdisk.sync_state(account, meta, state == 'active', run)
            if meta.get('ftp_accounts') and ftp.profile():
                ftp.apply(data, atomic)
            if meta.get('remote_db_hosts'):
                remote_db.sync(account, meta if state == 'active' else {**meta, 'remote_db_hosts': []}, run)
                remote_db.apply_firewall(data, run, atomic, remote_db.profile())
            if mail_settings:
                mail.apply(data, mail_settings, run, atomic, save)
            else:
                save(data)
        except Exception:
            meta['state'] = previous
            try:
                sftp_access.sync(account, meta, atomic)
                sync_apps(account, meta, previous == 'active')
            finally:
                configs(site_configs(account, meta, suspended=previous == 'suspended'), 'nginx', ['/usr/sbin/nginx', '-t'])
            raise
        return {'message': 'Hosting access changed. Existing sessions may finish.'}
    if data[account]['state']!='active': raise ValueError('Account suspended.')
    if operation in ('php.get', 'php.settings', 'php.version', 'php.log'):
        meta = data[account]
        capabilities = runtime_capabilities()
        if operation == 'php.get':
            return {'settings': meta.get('php', php_settings.DEFAULTS),
                    'version': capabilities['default_php'],
                    'versions': sorted(capabilities['php']),
                    'sites': {host: sites.site_for(meta, host).get('php_version', capabilities['default_php'])
                              for host in meta['domains']
                              if sites.site_for(meta, host).get('kind', 'site') == 'site'
                              and not sites.site_for(meta, host).get('proxy_app')}}
        if operation == 'php.log':
            tenant = pwd.getpwnam('ap_' + account)
            return php_settings.error_tail(BASE / account, tenant.pw_uid)
        if operation == 'php.version':
            from copy import deepcopy
            host = domain(args.get('domain'))
            if host not in meta['domains'] or sites.site_for(meta, host).get('kind', 'site') != 'site':
                raise ValueError('Select a website owned by this account.')
            version = runtimes.php_version(args.get('version'), capabilities)
            before = deepcopy(meta)
            meta.setdefault('sites', {}).setdefault(host, {})['php_version'] = version
            changes, affected = php_pool_changes(account, before, meta, capabilities)
            php_configs(changes, affected, capabilities)
            try:
                apply_sites(account, data, before)
            except Exception:
                rollback, affected = php_pool_changes(account, meta, before, capabilities)
                php_configs(rollback, affected, capabilities)
                raise
            return {'message': 'Website PHP version applied.', 'version': version}
        values = php_settings.settings(args.get('settings'))
        original = meta.get('php')
        changes, affected = php_pool_changes(account, meta, meta, capabilities, values)
        php_configs(changes, affected, capabilities)
        meta['php'] = values
        try:
            apply_sites(account, data, {**meta, 'php': original})
        except Exception:
            rollback, affected = php_pool_changes(account, meta, meta, capabilities,
                                                   original or php_settings.DEFAULTS)
            php_configs(rollback, affected, capabilities)
            raise
        return {'message': 'PHP settings applied.'}
    if operation in {'app.list', 'app.create', 'app.edit', 'app.remove', 'app.start',
                     'app.stop', 'app.restart', 'app.status', 'app.logs'}:
        return manage_app(operation, account, data, args)
    if operation in {'pear.list', 'pear.install', 'pear.remove'}:
        return package_run(account, 'pear', operation.split('.', 1)[1], args)
    if operation in {'perl.list', 'perl.install'}:
        return package_run(account, 'perl', operation.split('.', 1)[1], args)
    if operation.startswith('mail.'):
        return mail.manage(operation, account, data, args, run, atomic, save)
    if operation.startswith('ssh.'):
        return ssh_access.manage(operation, account, data, args, atomic, lambda: save(data), run)
    if operation.startswith('sftp.'):
        return sftp_access.manage(operation, account, data, args, atomic, save)
    if operation.startswith('site_security.'):
        return protect_site(operation, account, data, args)
    if operation.startswith('leech.'):
        return leech.manage(operation, account, data, args, atomic, lambda: save(data), WEB_USER)
    if operation.startswith('modsec.'):
        return website_firewall(operation, account, data, args)
    if operation.startswith('site_options.'):
        return website_options(operation, account, data, args)
    if operation == 'sites.refresh':
        # Re-render every website of the account with the current templates.
        apply_sites(account, data, data[account])
        return {'message': 'Website configuration refreshed.'}
    if operation.startswith('logs.'):
        meta = data[account]
        if operation == 'logs.bandwidth':
            return site_logs.bandwidth(account, list(meta['domains']))
        host = domain(args.get('domain'))
        if host not in meta['domains']:
            raise ValueError('Domain does not belong to this account.')
        if operation == 'logs.visitors':
            return site_logs.visitors(account, host, args.get('query') or '')
        if operation == 'logs.errors':
            return site_logs.errors(account, host)
        if operation == 'logs.statistics':
            return site_logs.statistics(account, host)
        if operation == 'logs.files':
            return site_logs.files_view(account, host)
        if operation == 'logs.download':
            return site_logs.download(account, host, args)
        raise ValueError('Log operation not allowed.')
    if operation == 'resources.history':
        return resource_history.history(account, data[account], args.get('hours'))
    if operation == 'metrics.web':
        host = domain(args.get('domain'))
        if host not in data[account]['domains']:
            raise ValueError('Domain does not belong to this account.')
        return metrics.web_requests(account, host)
    if operation == 'dns.dynamic':
        return dns.dynamic_update(account, data, args, run, configs, lambda: save(data))
    if operation.startswith('dns.'):
        return dns.replace(operation, account, data, args, run, configs, lambda: save(data))
    if operation == 'wordpress.install':
        return install_wordpress(account, data, args)
    if operation == 'easy_web.install':
        return install_wordpress(account, data, args, application='easy-web')
    if operation == 'classicpress.install':
        return install_wordpress(account, data, args, application='classicpress')
    if operation in ('database.export', 'database.import', 'database.download', 'database.export_delete'):
        tenant = pwd.getpwnam('ap_' + account)
        home = BASE / account / 'public_html'
        if operation in ('database.download', 'database.export_delete'):
            return tenant_files(account, tenant, home, {
                'action': 'sql_download' if operation == 'database.download' else 'sql_delete',
                'path': args.get('file'), 'offset': args.get('offset'), 'revision': args.get('revision'),
            })
        slug = databases.label(args.get('label'))
        login = databases.credentials(account, data[account], slug, args.get('username'))
        password = args.get('password')
        if not password:
            raise ValueError('Supply the current database password.')
        password = databases.new_password(password)
        if operation == 'database.import' and args.get('confirm') != slug:
            raise ValueError('Confirm which database should receive the import.')
        return tenant_files(account, tenant, home, {
            'action': 'sql_export' if operation == 'database.export' else 'sql_import',
            'engine': login['engine'], 'database': login['database'], 'username': login['username'],
            'password': password, 'content': args.get('content', ''),
        })
    if operation.startswith('malware.'):
        tenant = pwd.getpwnam('ap_' + account)
        public = BASE / account / 'public_html'
        trash = lambda path: tenant_files(account, tenant, public, {'action': 'trash', 'path': path})
        return malware.manage(operation, account, data[account], args, run, lambda: save(data), trash)
    if operation.startswith('webdisk.'):
        return webdisk.manage(operation, account, data, args, run, atomic, configs, unit_config, WEB_USER,
                              lambda: save(data))
    if operation.startswith('ftp.'):
        if operation == 'ftp.sync':
            if ftp.profile():
                ftp.apply(data, atomic)
            return {'message': 'FTP logins synchronized.'}
        tenant = pwd.getpwnam('ap_' + account)
        public = BASE / account / 'public_html'
        check = lambda path: tenant_files(account, tenant, public, {'action': 'folder_check', 'path': path})
        return ftp.manage(operation, account, data, args, atomic, lambda: save(data), check)
    if operation.startswith('remote_db.'):
        return remote_db.manage(operation, account, data, args, run, atomic, lambda: save(data))
    if operation.startswith('database.'):
        result = databases.manage(operation, account, data[account], args, run, lambda: save(data))
        if operation in REMOTE_DB_SYNC and data[account].get('remote_db_hosts'):
            try:
                remote_db.sync(account, data[account], run)
            except Exception:
                logging.exception('Remote database access sync failed')
                raise ValueError('The change was saved, but remote access could not be updated. Save Remote Database Access again.') from None
        return result
    if operation.startswith('domain.') or operation.startswith('tls.'):
        return manage_site(operation, account, data, args)
    p = pwd.getpwnam('ap_' + account)
    home = BASE / account / 'public_html'
    if operation == 'cron.exec':
        return cron_exec.start(account, args, run, '/usr/bin/php')
    if operation == 'cron.output':
        return cron_exec.output(account, args.get('job'), run)
    if operation in ('cron.validate', 'cron.run'):
        return tenant_files(account, p, home, {
            'action': 'cron_validate' if operation == 'cron.validate' else 'cron_execute',
            'path': args.get('path'),
        })
    if operation == 'backup.scheduled':
        return tenant_files(account, p, home, {'action': 'backup_scheduled', 'retain': args.get('retain')})
    if operation == 'git_vc':
        request = args.get('request') or {}
        if not isinstance(request, dict) or request.get('action') not in files.GIT_ACTIONS:
            raise ValueError('Git operation not allowed.')
        return tenant_files(account, p, home, request)
    if operation == 'git.release':
        request = {key: args.get(key) for key in ('repository', 'branch', 'destination')}
        request['action'] = 'git_release'
        return tenant_files(account, p, home, request)
    if operation == 'files':
        return tenant_files(account, p, home, args.get('request', {}))
    if operation == 'metrics.processes':
        return metrics.processes(p.pw_uid)
    if operation=='account.stats':
        output=run(['/usr/bin/du','-sb',str(BASE/account)],user=p.pw_uid,group=p.pw_gid,extra_groups=[])
        inodes = run(['/usr/bin/du', '--inodes', '-s', str(BASE / account)],
                     user=p.pw_uid, group=p.pw_gid, extra_groups=[])
        details = metrics.processes(p.pw_uid)
        mailboxes = data[account].get('mail', {}).get('mailboxes', {})
        return {'home':str(BASE/account),'disk_bytes':int(output.split()[0]),'domains':len(data[account]['domains']),
                'disk_quota_bytes':quota_bytes(data[account]), 'inode_quota':data[account].get('quota', {}).get('inodes') or None,
                'cpu_percent':None, 'memory_bytes':details['process_rss'],
                'bandwidth_bytes':None, 'inodes':int(inodes.split()[0]), 'processes':details['process_count'],
                'primary_domain':sites.primary(data[account]), 'databases':len(data[account].get('databases',{})),
                'mailboxes': sum(not item.get('retired') for item in mailboxes.values()) if mail.PROFILE.is_file() else None,
                'quota_note':quota_note(data[account])}
    raise ValueError('Operation not allowlisted.')

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        uid=struct.unpack('3i',self.request.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]
        if uid!=pwd.getpwnam('almapanel').pw_uid: return
        self.request.settimeout(10)
        try:
            raw=self.rfile.readline(1_600_001)
            if len(raw)>1_600_000 or not raw.endswith(b'\n'): raise ValueError('Request too large.')
            obj=json.loads(raw)
            result=dispatch(obj['operation'],obj['args'])
            reply={'ok':True,'data':result}
            logging.info('operation=%s success',obj['operation'])
        except (ValueError,TypeError,KeyError,Problem) as e:
            reply={'ok':False,'error':str(e)}
        except Exception as e:
            # Client subprocess failures can include SQL or tenant input.
            logging.error('Agent operation failed (%s)', type(e).__name__)
            reply={'ok':False,'error':'System operation failed. Review almapanel-agent journal and registry.'}
        self.wfile.write(json.dumps(reply).encode()+b'\n')

def main():
    if os.geteuid()!=0: raise SystemExit('Agent must run as root.')
    logging.basicConfig(level=logging.INFO)
    REGISTRY.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock=open(REGISTRY.parent/'lock','w')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    BASE.mkdir(mode=0o711,parents=True,exist_ok=True)
    path=Path('/run/almapanel/agent.sock');path.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(path),Handler) as server:
        os.chown(path,0,grp.getgrnam('almapanel').gr_gid)
        # Dedicated broker group; SO_PEERCRED also validates the caller UID.
        os.chmod(path,0o660)  # nosec B103
        server.serve_forever()

if __name__=='__main__': main()
