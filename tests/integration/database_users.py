# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Real-service test of database users and privileges.

Runs the agent's database module against local MariaDB and PostgreSQL servers.
PostgreSQL must use the managed pg_hba rules (samerole) and have the
almapanel_tenants role. Run as root on a disposable machine:

    ALMA_REAL_SQL=1 python3 -m unittest tests.integration.database_users
"""
import os
import secrets
import subprocess
import unittest
from unittest.mock import patch

from agent import databases as sql

ACCOUNT = 'qa' + secrets.token_hex(3)


def run(argv, input=None, timeout=60):
    return subprocess.run(argv, input=input, capture_output=True, text=True, check=True, timeout=timeout).stdout


def maria_as(user, password, statement, database=None):
    argv = [sql.MARIA, '--no-defaults', '--protocol=socket', '--user=' + user, '--batch', '--skip-column-names',
            '--execute', statement]
    if database:
        argv.append(database)
    return subprocess.run(argv, env={**os.environ, 'MYSQL_PWD': password}, capture_output=True, text=True, timeout=30)


def pg_as(user, password, statement, database):
    return subprocess.run([sql.PGSQL, '--no-psqlrc', '--tuples-only', '--no-align', '--set=ON_ERROR_STOP=1',
                           '--host=127.0.0.1', '--username=' + user, '--dbname=' + database, '--command', statement],
                          env={**os.environ, 'PGPASSWORD': password}, capture_output=True, text=True, timeout=30)


@unittest.skipUnless(os.environ.get('ALMA_REAL_SQL') == '1', 'Set ALMA_REAL_SQL=1 on a disposable host.')
class RealDatabaseUsers(unittest.TestCase):
    def setUp(self):
        self.meta = {'databases': {}}
        self.saves = 0
        engines = [engine for engine in ('mariadb', 'postgresql')]
        self.enterContext(patch.object(sql, 'installed', return_value=engines))

    def persist(self):
        self.saves += 1

    def call(self, operation, **args):
        return sql.manage('database.' + operation, ACCOUNT, self.meta, args, run, self.persist)

    def test_mariadb_users_privileges_and_lifecycle(self):
        # A database created the pre-alpha.20 way keeps its own login after migration.
        legacy = sql.identifier(ACCOUNT, 'old')
        legacy_password = sql.new_password(None)
        sql.mariadb(run, f"CREATE DATABASE `{legacy}`; CREATE USER '{legacy}'@'localhost' IDENTIFIED BY '{legacy_password}';"
                         f" GRANT ALL PRIVILEGES ON `{legacy}`.* TO '{legacy}'@'localhost';")
        self.meta['databases']['old'] = {'engine': 'mariadb', 'label': 'old'}
        listing = self.call('list')
        self.assertIn(legacy, [item['user'] for item in listing['users']])
        self.assertEqual(listing['databases'][0]['users'], [{'user': legacy, 'privileges': ['ALL PRIVILEGES']}])
        self.assertEqual(maria_as(legacy, legacy_password, 'SELECT 1', legacy).returncode, 0)

        shop = f'{ACCOUNT}_shop'
        self.assertEqual(self.call('create', label='shop', engine='mariadb')['database'], shop)
        created = self.call('user_create', username='admin', engine='mariadb', password='')
        admin, password = created['user'], created['password']
        self.assertEqual(admin, f'{ACCOUNT}_admin')
        # Not added to the database yet: no access.
        self.assertNotEqual(maria_as(admin, password, 'SELECT 1', shop).returncode, 0)
        self.call('grant', label='shop', user=admin, privileges=['ALL PRIVILEGES'])
        result = maria_as(admin, password, 'CREATE TABLE items (id INT PRIMARY KEY) ENGINE=MyISAM; INSERT INTO items VALUES (1);', shop)
        self.assertEqual(result.returncode, 0, result.stderr)

        # `_` is a GRANT wildcard: the grant on dax_shop must not reach a look-alike name.
        lookalike = f'{ACCOUNT}xshop'
        sql.mariadb(run, f'CREATE DATABASE `{lookalike}`;')
        try:
            self.assertNotEqual(maria_as(admin, password, 'SELECT 1', lookalike).returncode, 0)
        finally:
            sql.mariadb(run, f'DROP DATABASE `{lookalike}`;')

        # Selected privileges replace ALL PRIVILEGES.
        self.call('grant', label='shop', user=admin, privileges=['SELECT'])
        self.assertEqual(maria_as(admin, password, 'SELECT COUNT(*) FROM items', shop).stdout.strip(), '1')
        self.assertNotEqual(maria_as(admin, password, 'INSERT INTO items VALUES (2)', shop).returncode, 0)

        # Check and repair report every table.
        self.assertTrue(any(row['table'] == 'items' for row in self.call('check', label='shop')['results']))
        self.assertTrue(self.call('repair', label='shop')['results'])

        # Rename keeps tables and grants.
        self.call('rename', label='shop', new_label='store')
        store = f'{ACCOUNT}_store'
        self.assertEqual(maria_as(admin, password, 'SELECT COUNT(*) FROM items', store).stdout.strip(), '1')
        self.assertFalse(sql.maria_schema_exists(run, shop))

        # Password change and user rename.
        changed = self.call('user_password', user=admin, password='')['password']
        self.assertNotEqual(maria_as(admin, password, 'SELECT 1', store).returncode, 0)
        self.assertEqual(maria_as(admin, changed, 'SELECT 1', store).returncode, 0)
        self.call('user_rename', user=admin, new_username='owner')
        owner = f'{ACCOUNT}_owner'
        self.assertEqual(maria_as(owner, changed, 'SELECT COUNT(*) FROM items', store).returncode, 0)

        # Revoke removes access; delete leaves no grant behind for a recreated name.
        self.call('revoke', label='store', user=owner)
        self.assertNotEqual(maria_as(owner, changed, 'SELECT 1', store).returncode, 0)
        self.call('grant', label='store', user=owner)
        self.call('delete', label='store', confirm=store)
        sql.mariadb(run, f'CREATE DATABASE `{store}`;')
        try:
            self.assertNotEqual(maria_as(owner, changed, 'SELECT 1', store).returncode, 0)
        finally:
            sql.mariadb(run, f'DROP DATABASE `{store}`;')
        self.assertEqual([item['user'] for item in self.call('list')['users']], sorted([legacy, owner]))

        self.call('user_delete', user=owner, confirm=owner)
        self.assertFalse(sql.maria_user_exists(run, owner))
        self.call('delete', label='old', confirm='old')
        self.call('user_delete', user=legacy, confirm=legacy)
        self.assertEqual(self.call('list')['users'], [])

    def test_phpmyadmin_login_sees_only_the_account(self):
        import json
        import tempfile
        from pathlib import Path
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / 'profile.json').write_text('{"version": "5.2.3", "port": 8444}')
        (folder / 'sso').mkdir()
        self.enterContext(patch.object(sql, 'PMA_PROFILE', folder / 'profile.json'))
        self.enterContext(patch.object(sql, 'PMA_TOKENS', folder / 'sso'))
        self.call('create', label='crm', engine='mariadb')
        other = 'zz' + secrets.token_hex(3) + '_crm'
        sql.mariadb(run, f'CREATE DATABASE `{other}`; CREATE DATABASE `{ACCOUNT}xcrm`;')
        try:
            self.assertTrue(self.call('list')['phpmyadmin'])
            first = self.call('phpmyadmin')
            token = first['path'].rsplit('=', 1)[1]
            login = json.loads((folder / 'sso' / f'{token}.json').read_text())
            self.assertEqual(login['user'], f'ap_pma_{ACCOUNT}')
            self.assertEqual(maria_as(login['user'], login['password'], 'SELECT 1', f'{ACCOUNT}_crm').returncode, 0)
            for denied in (other, f'{ACCOUNT}xcrm', 'mysql'):
                self.assertNotEqual(maria_as(login['user'], login['password'], 'SELECT 1', denied).returncode, 0, denied)
            # Each sign-in rotates the password; the previous one stops working.
            second = self.call('phpmyadmin')
            renewed = json.loads((folder / 'sso' / (second['path'].rsplit('=', 1)[1] + '.json')).read_text())
            self.assertNotEqual(maria_as(login['user'], login['password'], 'SELECT 1', f'{ACCOUNT}_crm').returncode, 0)
            self.assertEqual(maria_as(renewed['user'], renewed['password'], 'SELECT 1', f'{ACCOUNT}_crm').returncode, 0)
            # A deleted database leaves the phpMyAdmin login at the next sign-in.
            self.call('delete', label='crm', confirm=f'{ACCOUNT}_crm')
            self.call('phpmyadmin')
            grants = sql.mariadb(run, f"SHOW GRANTS FOR 'ap_pma_{ACCOUNT}'@'localhost';")
            self.assertNotIn('crm', grants)
        finally:
            sql.mariadb(run, f"DROP DATABASE IF EXISTS `{other}`; DROP DATABASE IF EXISTS `{ACCOUNT}xcrm`; "
                             f"DROP USER IF EXISTS 'ap_pma_{ACCOUNT}'@'localhost';")

    def test_postgresql_shared_database(self):
        self.assertTrue(sql.pg_shared(run))
        app = f'{ACCOUNT}_app'
        self.call('create', label='app', engine='postgresql')
        first = self.call('user_create', username='one', engine='postgresql', password='')
        second = self.call('user_create', username='two', engine='postgresql', password='')
        with self.assertRaisesRegex(ValueError, 'share its name'):
            self.call('user_create', username='app', engine='postgresql', password='')
        self.assertNotEqual(pg_as(first['user'], first['password'], 'SELECT 1', app).returncode, 0)
        self.call('grant', label='app', user=first['user'])
        self.call('grant', label='app', user=second['user'])
        made = pg_as(first['user'], first['password'], 'CREATE TABLE notes (body text); INSERT INTO notes VALUES (\'hi\');', app)
        self.assertEqual(made.returncode, 0, made.stderr)
        # The second user can use what the first created: objects belong to the database owner.
        read = pg_as(second['user'], second['password'], 'INSERT INTO notes VALUES (\'there\'); SELECT count(*) FROM notes;', app)
        self.assertEqual(read.stdout.strip().split('\n')[-1], '2', read.stderr)
        self.call('revoke', label='app', user=second['user'])
        self.assertNotEqual(pg_as(second['user'], second['password'], 'SELECT 1', app).returncode, 0)

        self.call('rename', label='app', new_label='crm')
        crm = f'{ACCOUNT}_crm'
        moved = pg_as(first['user'], first['password'], 'INSERT INTO notes VALUES (\'again\'); SELECT count(*) FROM notes;', crm)
        self.assertEqual(moved.stdout.strip().split('\n')[-1], '3', moved.stderr)

        changed = self.call('user_password', user=first['user'], password='')['password']
        self.assertEqual(pg_as(first['user'], changed, 'SELECT 1', crm).returncode, 0)
        self.call('delete', label='crm', confirm=crm)
        self.assertFalse(sql.pg_role_exists(run, crm))
        for user in (first['user'], second['user']):
            self.call('user_delete', user=user, confirm=user)
            self.assertFalse(sql.pg_role_exists(run, user))


if __name__ == '__main__':
    unittest.main()
