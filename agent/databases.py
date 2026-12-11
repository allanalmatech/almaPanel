# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Account databases, database users and their privileges, managed through fixed SQL.

The model follows the familiar hosting-panel layout: databases and users are
separate, both carry the account name as a prefix (``dax_shop``, ``dax_admin``),
and a user is added to a database with ALL PRIVILEGES or chosen privileges.

Every name and password is validated against a strict pattern before it is
placed in SQL, so the statements below never carry tenant-controlled quoting.

Databases created before alpha.20 used one hashed name for the database and its
login. Those stay usable: normalize() records each old login as a user with ALL
PRIVILEGES on its database, so existing applications keep working.
"""
import grp
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

from backend.core import name

CONFIG = Path('/etc/almapanel/database-engines')
MARIA = '/usr/bin/mariadb'
PGSQL = '/usr/bin/psql'
ENGINES = {'mariadb': 3306, 'postgresql': 5432}
LEGACY_LABEL = re.compile(r'[a-z][a-z0-9]{0,23}\Z')
DB_SUFFIX = re.compile(r'[a-z0-9][a-z0-9_]{0,39}\Z')
USER_SUFFIX = re.compile(r'[a-z0-9][a-z0-9_]{0,14}\Z')
FULL_NAME = re.compile(r'[a-z0-9_]{1,63}\Z')
SECRET = re.compile(r'[A-Za-z0-9_~-]{16,96}\Z')
MAX_DATABASES = 10
MAX_USERS = 20
MAX_TABLES = 500
PMA_PROFILE = Path('/etc/almapanel/phpmyadmin.json')
PMA_TOKENS = Path('/etc/almapanel-phpmyadmin/sso')
PMA_TOKEN_SECONDS = 60
ALL = 'ALL PRIVILEGES'
# The privileges offered for MariaDB, as in familiar hosting panels.
MARIA_PRIVILEGES = ('ALTER', 'ALTER ROUTINE', 'CREATE', 'CREATE ROUTINE', 'CREATE TEMPORARY TABLES',
                    'CREATE VIEW', 'DELETE', 'DROP', 'EVENT', 'EXECUTE', 'INDEX', 'INSERT', 'LOCK TABLES',
                    'REFERENCES', 'SELECT', 'SHOW VIEW', 'TRIGGER', 'UPDATE')


def installed():
    if not CONFIG.is_file():
        return []
    return [engine for engine in CONFIG.read_text().splitlines() if engine in ENGINES]


def label(value):
    """A database label: the part of the name after the account prefix."""
    if not isinstance(value, str) or not DB_SUFFIX.fullmatch(value):
        raise ValueError('Use up to 40 lowercase letters, digits and underscores, starting with a letter or digit.')
    return value


def user_label(value):
    if not isinstance(value, str) or not USER_SUFFIX.fullmatch(value):
        raise ValueError('Use up to 15 lowercase letters, digits and underscores for a user name, starting with a letter or digit.')
    return value


def identifier(account, slug):
    """The hashed name of a database (and its login) created before alpha.20."""
    name(account)
    if not isinstance(slug, str) or not LEGACY_LABEL.fullmatch(slug):
        raise ValueError('Use 1–24 lowercase letters and digits, starting with a letter.')
    hashed = hashlib.sha256(f'{account}/{slug}'.encode()).hexdigest()[:24]
    return f'ap{hashed}'


def db_name(account, slug, item):
    return item.get('name') or identifier(account, slug)


def mariadb(run, sql):
    return run([MARIA, '--no-defaults', '--user=root', '--protocol=socket',
                '--batch', '--skip-column-names', '--binary-mode'], input=sql)


def postgres(run, sql, db='postgres'):
    return run(['/usr/sbin/runuser', '-u', 'postgres', '--', PGSQL,
                '--no-psqlrc', '--no-password', '--set=ON_ERROR_STOP=1',
                '--tuples-only', '--no-align', '--host=/var/run/postgresql', '--dbname', db], input=sql)


def new_password(value):
    if value is None or value == '':
        return secrets.token_urlsafe(24)
    if not isinstance(value, str) or not SECRET.fullmatch(value):
        raise ValueError('Use 16–96 letters, numbers, underscores, hyphens or tildes.')
    return value


def sql_error():
    # Client stderr and SQL bodies can contain credentials. Never return or log them.
    raise ValueError('Database server rejected the operation. Check the service and its configuration.') from None


def checked(value):
    """Defence in depth: only [a-z0-9_] names ever reach SQL text."""
    if not isinstance(value, str) or not FULL_NAME.fullmatch(value):
        raise ValueError('Invalid database or user name.')
    return value


# ---- MariaDB statements ----------------------------------------------------

def maria_user(user):
    return f"'{checked(user)}'@'localhost'"


def maria_target(database):
    # In GRANT, `_` and `%` are wildcards; escape them so dax_shop never matches daxXshop.
    return '`' + checked(database).replace('_', '\\_') + '`.*'


def maria_grant(privileges):
    if privileges == [ALL]:
        return ALL
    return ', '.join(privileges)


def maria_name_exists(run, bare):
    result = mariadb(run, f"""SELECT
      (SELECT COUNT(*) FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME='{checked(bare)}') +
      (SELECT COUNT(*) FROM mysql.user WHERE User='{bare}');""")
    return result.strip() != '0'


def maria_schema_exists(run, bare):
    return mariadb(run, f"SELECT COUNT(*) FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME='{checked(bare)}';").strip() != '0'


def maria_user_exists(run, user):
    return mariadb(run, f"SELECT COUNT(*) FROM mysql.user WHERE User='{checked(user)}';").strip() != '0'


def maria_tables(run, database, kind='BASE TABLE'):
    output = mariadb(run, f"""SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA='{checked(database)}' AND TABLE_TYPE='{kind}' ORDER BY TABLE_NAME LIMIT {MAX_TABLES + 1};""")
    tables = [line for line in output.split('\n') if line]
    if len(tables) > MAX_TABLES:
        raise ValueError(f'This database has more than {MAX_TABLES} tables.')
    return tables


def table_ref(database, table):
    return f"`{checked(database)}`.`{table.replace('`', '``')}`"


# ---- PostgreSQL statements --------------------------------------------------

def pg_guard(run):
    rules = postgres(run, """SELECT count(*) FROM pg_hba_file_rules
      WHERE error IS NULL AND 'almapanel_tenants' = ANY (
          ARRAY(SELECT replace(value, '+', '') FROM unnest(user_name) AS value))
      AND auth_method IN ('reject', 'scram-sha-256');""")
    if rules.strip() != '6':
        raise ValueError('The managed PostgreSQL tenant authentication rules are missing.')


def pg_shared(run):
    """True when pg_hba lets members of a database's owner role connect (samerole)."""
    rules = postgres(run, """SELECT count(*) FROM pg_hba_file_rules
      WHERE error IS NULL AND 'samerole' = ANY (database) AND auth_method = 'scram-sha-256';""")
    return rules.strip() == '3'


def pg_name_exists(run, bare):
    return postgres(run, f"""SELECT
      (SELECT COUNT(*) FROM pg_database WHERE datname='{checked(bare)}') +
      (SELECT COUNT(*) FROM pg_roles WHERE rolname='{bare}');""").strip() != '0'


def pg_role_exists(run, role):
    return postgres(run, f"SELECT COUNT(*) FROM pg_roles WHERE rolname='{checked(role)}';").strip() != '0'


def pg_disconnect(run, database):
    postgres(run, f"SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE datname='{checked(database)}';")


# ---- Engine operations --------------------------------------------------------

def create(engine, bare, run):
    """Create an empty database. PostgreSQL databases get a NOLOGIN owner role of the same name."""
    checked(bare)
    if engine == 'mariadb':
        if maria_schema_exists(run, bare):
            raise ValueError('A database with this name already exists.')
        mariadb(run, f'CREATE DATABASE `{bare}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;')
        return
    pg_guard(run)
    if pg_name_exists(run, bare):
        raise ValueError('A PostgreSQL database or user already uses this name.')
    postgres(run, f'CREATE ROLE "{bare}" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;')
    try:
        postgres(run, f'CREATE DATABASE "{bare}" OWNER "{bare}" TEMPLATE template0 ENCODING \'UTF8\';')
        postgres(run, f'REVOKE CONNECT, TEMPORARY ON DATABASE "{bare}" FROM PUBLIC;')
    except Exception:
        postgres(run, f'DROP DATABASE IF EXISTS "{bare}"; DROP ROLE IF EXISTS "{bare}";')
        raise


def create_user(engine, user, password, run):
    checked(user)
    if engine == 'mariadb':
        if maria_user_exists(run, user):
            raise ValueError('A database user with this name already exists.')
        mariadb(run, f"CREATE USER {maria_user(user)} IDENTIFIED BY '{password}';")
        return
    pg_guard(run)
    if pg_name_exists(run, user):
        raise ValueError('A PostgreSQL database or user already uses this name.')
    postgres(run, f"""CREATE ROLE "{user}" LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
             NOREPLICATION NOBYPASSRLS IN ROLE almapanel_tenants PASSWORD '{password}';""")


def set_password(engine, user, password, run):
    if engine == 'mariadb':
        mariadb(run, f"ALTER USER {maria_user(user)} IDENTIFIED BY '{password}';")
    else:
        postgres(run, f'ALTER ROLE "{checked(user)}" PASSWORD \'{password}\';')


def grant(engine, user, database, owner, privileges, previous, run):
    """Give a user privileges on a database, replacing any earlier grant."""
    if engine == 'mariadb':
        if previous:
            mariadb(run, f'REVOKE ALL PRIVILEGES ON {maria_target(database)} FROM {maria_user(user)};')
        mariadb(run, f'GRANT {maria_grant(privileges)} ON {maria_target(database)} TO {maria_user(user)};')
        return
    if previous:
        return
    # Members of the owner role inherit its rights. Defaulting the session role to the
    # owner inside this database keeps new objects shared by every assigned user.
    postgres(run, f'GRANT "{checked(owner)}" TO "{checked(user)}";')
    if owner != user:
        postgres(run, f'ALTER ROLE "{user}" IN DATABASE "{checked(database)}" SET role = \'{owner}\';')


def revoke(engine, user, database, owner, run):
    if engine == 'mariadb':
        mariadb(run, f'REVOKE ALL PRIVILEGES ON {maria_target(database)} FROM {maria_user(user)};')
        return
    if owner != user:
        postgres(run, f'ALTER ROLE "{checked(user)}" IN DATABASE "{checked(database)}" RESET role;')
        postgres(run, f'REVOKE "{checked(owner)}" FROM "{user}";')


def drop(engine, bare, run, owner_role=True):
    if engine == 'mariadb':
        mariadb(run, f'DROP DATABASE IF EXISTS `{checked(bare)}`;')
    else:
        postgres(run, f'DROP DATABASE IF EXISTS "{checked(bare)}" WITH (FORCE);')
        if owner_role:
            postgres(run, f'DROP ROLE IF EXISTS "{bare}";')


def drop_user(engine, user, run):
    if engine == 'mariadb':
        mariadb(run, f'DROP USER IF EXISTS {maria_user(user)};')
        return
    try:
        postgres(run, f'DROP ROLE IF EXISTS "{checked(user)}";')
    except subprocess.SubprocessError:
        raise ValueError('PostgreSQL refused to delete this user. It may still own tables; remove it from its databases first.') from None


def rename_user(engine, old, new, run):
    if engine == 'mariadb':
        if maria_user_exists(run, new):
            raise ValueError('A database user with this name already exists.')
        mariadb(run, f'RENAME USER {maria_user(old)} TO {maria_user(new)};')
    else:
        if pg_name_exists(run, new):
            raise ValueError('A PostgreSQL database or user already uses this name.')
        postgres(run, f'ALTER ROLE "{checked(old)}" RENAME TO "{checked(new)}";')


def rename(engine, old, new, grants, run):
    """Rename a database. grants maps each assigned user to its privileges."""
    checked(old), checked(new)
    if engine == 'mariadb':
        if maria_schema_exists(run, new):
            raise ValueError('A database with this name already exists.')
        others = mariadb(run, f"""SELECT
          (SELECT COUNT(*) FROM INFORMATION_SCHEMA.VIEWS WHERE TABLE_SCHEMA='{old}') +
          (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TRIGGERS WHERE TRIGGER_SCHEMA='{old}') +
          (SELECT COUNT(*) FROM INFORMATION_SCHEMA.ROUTINES WHERE ROUTINE_SCHEMA='{old}') +
          (SELECT COUNT(*) FROM INFORMATION_SCHEMA.EVENTS WHERE EVENT_SCHEMA='{old}');""")
        if others.strip() != '0':
            raise ValueError('This database has views, triggers, routines or events. Export it and import it into a new database instead.')
        tables = maria_tables(run, old)
        mariadb(run, f'CREATE DATABASE `{new}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;')
        try:
            if tables:
                mariadb(run, 'RENAME TABLE ' + ', '.join(
                    f'{table_ref(old, table)} TO {table_ref(new, table)}' for table in tables) + ';')
        except Exception:
            mariadb(run, f'DROP DATABASE IF EXISTS `{new}`;')
            raise
        for user, privileges in grants.items():
            mariadb(run, f'GRANT {maria_grant(privileges)} ON {maria_target(new)} TO {maria_user(user)};')
            mariadb(run, f'REVOKE ALL PRIVILEGES ON {maria_target(old)} FROM {maria_user(user)};')
        mariadb(run, f'DROP DATABASE `{old}`;')
        return
    if pg_name_exists(run, new):
        raise ValueError('A PostgreSQL database or user already uses this name.')
    pg_disconnect(run, old)
    postgres(run, f'ALTER DATABASE "{old}" RENAME TO "{new}";')
    postgres(run, f'ALTER ROLE "{old}" RENAME TO "{new}";')
    for user in grants:
        postgres(run, f'ALTER ROLE "{checked(user)}" IN DATABASE "{new}" SET role = \'{new}\';')


def maintain(engine, database, kind, run):
    """CHECK TABLE or REPAIR TABLE every table; returns one row per message."""
    if engine != 'mariadb':
        raise ValueError('Check and repair are available for MariaDB databases.')
    tables = maria_tables(run, database)
    if not tables:
        return []
    verb = 'CHECK' if kind == 'check' else 'REPAIR'
    output = mariadb(run, f'{verb} TABLE ' + ', '.join(table_ref(database, table) for table in tables) + ';')
    results = []
    for line in output.split('\n'):
        parts = line.split('\t')
        if len(parts) == 4:
            results.append({'table': parts[0].split('.', 1)[-1], 'type': parts[2], 'message': parts[3]})
    return results


def sizes(engine, names, run):
    if not names:
        return {}
    listed = ','.join(f"'{checked(item)}'" for item in names)
    if engine == 'mariadb':
        output = mariadb(run, f"""SELECT SCHEMA_NAME, IFNULL((SELECT SUM(DATA_LENGTH+INDEX_LENGTH) FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_SCHEMA=SCHEMA_NAME),0) FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME IN ({listed});""")
    else:
        output = postgres(run, f"SELECT datname || '|' || pg_database_size(datname) FROM pg_database WHERE datname IN ({listed});")
    result = {}
    for line in output.split('\n'):
        key, _, value = line.replace('|', '\t').partition('\t')
        if key and value.strip().isdigit():
            result[key] = int(value)
    return result


def usage(engine, bare, run):
    return sizes(engine, [bare], run).get(bare, 0)


# ---- phpMyAdmin single sign-on ---------------------------------------------------

def phpmyadmin_profile():
    if not PMA_PROFILE.is_file():
        return None
    item = json.loads(PMA_PROFILE.read_text())
    port = item.get('port')
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Invalid phpMyAdmin configuration.')
    return {'port': port, 'version': str(item.get('version', ''))}


def phpmyadmin_login(account, meta, run):
    """Refresh the account's phpMyAdmin login and return a one-time sign-in path.

    The login ap_pma_<account> is reserved (account names are at least three
    characters, so no tenant prefix can produce it). It gets a new password and
    exactly the account's MariaDB databases on every sign-in.
    """
    settings = phpmyadmin_profile()
    if not settings:
        raise ValueError('phpMyAdmin is not installed. Ask the server administrator to run installer/enable-phpmyadmin.sh.')
    if 'mariadb' not in installed():
        raise ValueError('phpMyAdmin needs MariaDB. Ask the server administrator to enable it.')
    user = checked('ap_pma_' + name(account))
    password = secrets.token_urlsafe(24)
    targets = sorted(db_name(account, slug, item) for slug, item in meta.get('databases', {}).items()
                     if item['engine'] == 'mariadb')
    statements = [f"CREATE USER IF NOT EXISTS {maria_user(user)} IDENTIFIED BY '{password}' WITH MAX_USER_CONNECTIONS 10;",
                  f"ALTER USER {maria_user(user)} IDENTIFIED BY '{password}' WITH MAX_USER_CONNECTIONS 10;",
                  f'REVOKE ALL PRIVILEGES, GRANT OPTION FROM {maria_user(user)};']
    statements += [f'GRANT ALL PRIVILEGES ON {maria_target(database)} TO {maria_user(user)};' for database in targets]
    mariadb(run, '\n'.join(statements))
    now = time.time()
    for old in PMA_TOKENS.glob('*.json'):
        try:
            if old.lstat().st_mtime < now - 2 * PMA_TOKEN_SECONDS:
                old.unlink()
        except FileNotFoundError:
            pass
    token = secrets.token_hex(32)
    fd = os.open(PMA_TOKENS / f'{token}.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o640)
    try:
        os.fchown(fd, 0, grp.getgrnam('almapanel-pma').gr_gid)
        os.fchmod(fd, 0o640)  # the agent runs with UMask=0077; phpMyAdmin's group must read this
        os.write(fd, json.dumps({'user': user, 'password': password, 'expires': int(now) + PMA_TOKEN_SECONDS}).encode())
    finally:
        os.close(fd)
    return {'port': settings['port'], 'path': f'/almapanel-signon.php?token={token}', 'databases': len(targets)}


# ---- Registry -------------------------------------------------------------------

def normalize(account, meta):
    """Record each pre-alpha.20 database login as a user with ALL PRIVILEGES on its database."""
    inventory = meta.setdefault('databases', {})
    users = meta.setdefault('database_users', {})
    changed = False
    for slug, item in inventory.items():
        if 'name' in item or item.get('login_recorded'):
            continue
        login = identifier(account, slug)
        users.setdefault(login, {'engine': item['engine'], 'grants': {}, 'legacy': True})['grants'][slug] = [ALL]
        item['login_recorded'] = True
        changed = True
    return changed


def owner_of(account, slug, item):
    """PostgreSQL owner role: the database name (the old login for pre-alpha.20 databases)."""
    return db_name(account, slug, item)


def grants_on(users, slug):
    return {user: entry['grants'][slug] for user, entry in users.items() if slug in entry.get('grants', {})}


def connection(account, slug, item, users=None):
    bare = db_name(account, slug, item)
    assigned = grants_on(users or {}, slug)
    return {'engine': item['engine'], 'label': slug, 'database': bare, 'legacy': 'name' not in item,
            'username': bare if 'name' not in item else (next(iter(assigned)) if len(assigned) == 1 else None),
            'users': [{'user': user, 'privileges': privileges} for user, privileges in sorted(assigned.items())],
            'host': 'localhost' if item['engine'] == 'mariadb' else '127.0.0.1',
            'database_port': ENGINES[item['engine']]}


def credentials(account, meta, slug, username, *, require_all=False):
    """Database name and validated login for exports, imports and application installers."""
    inventory = meta.get('databases', {})
    item = inventory.get(label(slug))
    if not item:
        raise ValueError('Database does not belong to this account.')
    normalize(account, meta)
    users = meta['database_users']
    bare = db_name(account, slug, item)
    if username in (None, ''):
        username = bare if 'name' not in item else None
    if not isinstance(username, str) or username not in users:
        raise ValueError('Choose a database user of this account that has access to the database.')
    privileges = users[username]['grants'].get(slug)
    if not privileges:
        raise ValueError('Add this user to the database first.')
    if require_all and privileges != [ALL]:
        raise ValueError('The user needs ALL PRIVILEGES on the database.')
    return {'engine': item['engine'], 'database': bare, 'username': username}


def privileges_for(engine, value):
    if engine == 'postgresql':
        if value not in (None, [ALL]):
            raise ValueError('PostgreSQL users are added with ALL PRIVILEGES.')
        return [ALL]
    if value == [ALL] or value is None:
        return [ALL]
    if not isinstance(value, list) or not value or any(item not in MARIA_PRIVILEGES for item in value):
        raise ValueError('Choose ALL PRIVILEGES or at least one listed privilege.')
    chosen = [item for item in MARIA_PRIVILEGES if item in value]
    return [ALL] if len(chosen) == len(MARIA_PRIVILEGES) else chosen


def full_user(account, users, value):
    if not isinstance(value, str) or value not in users:
        raise ValueError('Database user not found in this account.')
    return value


def manage(operation, account, meta, args, run, persist):
    inventory = meta.setdefault('databases', {})
    users = meta.setdefault('database_users', {})
    migrated = normalize(account, meta)
    enabled = installed()
    prefix = f'{name(account)}_'
    try:
        if operation == 'database.list':
            if migrated:
                persist()
            found = {}
            for engine in enabled:
                names = [db_name(account, slug, item) for slug, item in inventory.items() if item['engine'] == engine]
                try:
                    found.update(sizes(engine, names, run))
                except (subprocess.SubprocessError, OSError):
                    pass
            shared = {}
            if 'postgresql' in enabled:
                try:
                    shared['postgresql'] = pg_shared(run)
                except (subprocess.SubprocessError, OSError):
                    shared['postgresql'] = False
            pma = PMA_PROFILE.is_file() and 'mariadb' in enabled
            return {'engines': enabled, 'limit': MAX_DATABASES, 'user_limit': MAX_USERS, 'prefix': prefix, 'phpmyadmin': pma,
                    'privileges': list(MARIA_PRIVILEGES), 'postgresql_shared': shared.get('postgresql', False),
                    'databases': [{**connection(account, slug, item, users),
                                   'bytes': found.get(db_name(account, slug, item))}
                                  for slug, item in sorted(inventory.items())],
                    'users': [{'user': user, 'engine': entry['engine'], 'legacy': entry.get('legacy', False),
                               'databases': sorted(entry.get('grants', {}))}
                              for user, entry in sorted(users.items())]}

        if operation == 'database.phpmyadmin':
            return phpmyadmin_login(account, meta, run)
        if operation.startswith('database.user_'):
            return manage_user(operation, account, meta, args, run, persist, enabled, prefix)

        slug = label(args.get('label'))
        item = inventory.get(slug)
        if operation == 'database.create':
            engine = args.get('engine')
            if engine not in enabled:
                raise ValueError('The server administrator must enable this engine first.')
            if item:
                raise ValueError('This database name is already in use.')
            if len(inventory) >= MAX_DATABASES:
                raise ValueError('Account database limit reached.')
            bare = prefix + slug
            create(engine, bare, run)
            item = inventory[slug] = {'engine': engine, 'label': slug, 'name': bare}
            try:
                persist()
            except OSError:
                drop(engine, bare, run)
                raise
            return {**connection(account, slug, item, users), 'message': f'Database {bare} created.'}
        if not item:
            raise ValueError('Database does not belong to this account.')
        engine = item['engine']
        bare = db_name(account, slug, item)
        if operation == 'database.usage':
            return {'bytes': usage(engine, bare, run)}
        if operation in ('database.check', 'database.repair'):
            results = maintain(engine, bare, operation.removeprefix('database.'), run)
            return {'results': results, 'message': f'{"Checked" if operation == "database.check" else "Repaired"} {len({row["table"] for row in results})} tables.'}
        if operation == 'database.password':
            # Kept for older clients: change the password of a pre-alpha.20 database login.
            if 'name' in item or bare not in users:
                raise ValueError('Change passwords under Database users.')
            password = new_password(args.get('password'))
            set_password(engine, bare, password, run)
            return {**connection(account, slug, item, users), 'password': password}
        if operation in ('database.grant', 'database.revoke'):
            user = full_user(account, users, args.get('user'))
            entry = users[user]
            if entry['engine'] != engine:
                raise ValueError('The user and the database use different database engines.')
            previous = entry['grants'].get(slug)
            owner = owner_of(account, slug, item)
            if operation == 'database.revoke':
                if not previous:
                    raise ValueError('This user has no privileges on the database.')
                revoke(engine, user, bare, owner, run)
                del entry['grants'][slug]
                persist()
                return {'message': f'Removed {user} from {bare}.'}
            if engine == 'postgresql' and owner != user and not pg_shared(run):
                raise ValueError('Ask the server administrator to re-run installer/enable-databases.sh postgresql to allow several users per database.')
            privileges = privileges_for(engine, args.get('privileges'))
            grant(engine, user, bare, owner, privileges, previous, run)
            entry['grants'][slug] = privileges
            persist()
            return {'message': f'{user} now has {"ALL PRIVILEGES" if privileges == [ALL] else ", ".join(privileges)} on {bare}.'}
        if operation == 'database.rename':
            new_slug = label(args.get('new_label'))
            if new_slug in inventory:
                raise ValueError('This database name is already in use.')
            if 'name' not in item and engine == 'postgresql':
                raise ValueError('PostgreSQL databases created before alpha.20 cannot be renamed. Export it and import it into a new database.')
            new_bare = prefix + new_slug
            assigned = grants_on(users, slug)
            if engine == 'postgresql':
                assigned = {user: privileges for user, privileges in assigned.items() if user != bare}
            rename(engine, bare, new_bare, assigned, run)
            inventory[new_slug] = {'engine': engine, 'label': new_slug, 'name': new_bare}
            del inventory[slug]
            for entry in users.values():
                if slug in entry.get('grants', {}):
                    entry['grants'][new_slug] = entry['grants'].pop(slug)
            persist()
            return {'message': f'Renamed {bare} to {new_bare}.'}
        if operation == 'database.delete':
            if args.get('confirm') not in (slug, bare):
                raise ValueError('Type the database name to confirm deletion.')
            if engine == 'mariadb':
                # Dropping a database leaves its grants behind; remove them so a new
                # database with the same name does not inherit old access.
                for user in grants_on(users, slug):
                    try:
                        revoke(engine, user, bare, bare, run)
                    except subprocess.SubprocessError:
                        pass
            drop(engine, bare, run, owner_role='name' in item)
            del inventory[slug]
            for entry in users.values():
                entry.get('grants', {}).pop(slug, None)
            persist()
            return {'message': f'Database {bare} deleted. Its users were kept.'}
        raise ValueError('Database operation not allowed.')
    except subprocess.SubprocessError:
        sql_error()


def manage_user(operation, account, meta, args, run, persist, enabled, prefix):
    users = meta['database_users']
    inventory = meta['databases']
    if operation == 'database.user_create':
        engine = args.get('engine')
        if engine not in enabled:
            raise ValueError('The server administrator must enable this engine first.')
        user = prefix + user_label(args.get('username'))
        if user in users:
            raise ValueError('A database user with this name already exists.')
        if len(users) >= MAX_USERS:
            raise ValueError('Account database user limit reached.')
        if engine == 'postgresql' and any(db_name(account, slug, item) == user for slug, item in inventory.items()):
            raise ValueError('A PostgreSQL user cannot share its name with a database.')
        password = new_password(args.get('password'))
        create_user(engine, user, password, run)
        users[user] = {'engine': engine, 'grants': {}}
        try:
            persist()
        except OSError:
            drop_user(engine, user, run)
            raise
        return {'user': user, 'engine': engine, 'password': password, 'message': f'User {user} created.'}
    user = full_user(account, users, args.get('user'))
    entry = users[user]
    engine = entry['engine']
    if operation == 'database.user_password':
        password = new_password(args.get('password'))
        set_password(engine, user, password, run)
        return {'user': user, 'password': password, 'message': f'Password changed for {user}.'}
    if operation == 'database.user_rename':
        new = prefix + user_label(args.get('new_username'))
        if new in users:
            raise ValueError('A database user with this name already exists.')
        if engine == 'postgresql' and (entry.get('legacy') or any(
                db_name(account, slug, item) in (user, new) for slug, item in inventory.items())):
            raise ValueError('This PostgreSQL user cannot be renamed.')
        rename_user(engine, user, new, run)
        users[new] = {**entry, 'legacy': False}
        del users[user]
        persist()
        return {'message': f'Renamed {user} to {new}.'}
    if operation == 'database.user_delete':
        if args.get('confirm') != user:
            raise ValueError('Type the user name to confirm deletion.')
        if engine == 'postgresql' and any(db_name(account, slug, item) == user and 'name' not in item
                                          for slug, item in inventory.items()):
            raise ValueError('This user owns a PostgreSQL database created before alpha.20. Delete the database first.')
        if engine == 'postgresql':
            for slug in list(entry.get('grants', {})):
                item = inventory.get(slug)
                if item:
                    revoke(engine, user, db_name(account, slug, item), owner_of(account, slug, item), run)
        drop_user(engine, user, run)
        del users[user]
        persist()
        return {'message': f'User {user} deleted.'}
    raise ValueError('Database operation not allowed.')
