# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Database users and privileges without a SQL server (see tests/integration/database_users.py)."""
import unittest
from unittest.mock import Mock, patch

from agent import databases as sql
from backend import core as c, hosting


class Names(unittest.TestCase):
    def test_labels_users_and_legacy_identifiers(self):
        self.assertEqual(sql.label('shop_2026'), 'shop_2026')
        self.assertEqual(sql.user_label('wp_admin'), 'wp_admin')
        for bad in ('', '_shop', 'Shop', 'a' * 41, 'shop;drop', "shop'"):
            with self.assertRaises(ValueError):
                sql.label(bad)
        for bad in ('a' * 16, '-x', 'x y'):
            with self.assertRaises(ValueError):
                sql.user_label(bad)
        # Pre-alpha.20 names stay stable.
        self.assertRegex(sql.identifier('hosting', 'app'), r'ap[a-f0-9]{24}\Z')
        with self.assertRaises(ValueError):
            sql.identifier('hosting', 'shop_2026')

    def test_grant_target_escapes_wildcards_and_checks_names(self):
        self.assertEqual(sql.maria_target('dax_shop'), r'`dax\_shop`.*')
        self.assertEqual(sql.maria_user('dax_admin'), "'dax_admin'@'localhost'")
        for bad in ('dax`shop', "dax'", 'Dax', 'dax shop'):
            with self.assertRaises(ValueError):
                sql.maria_target(bad)

    def test_privileges(self):
        self.assertEqual(sql.privileges_for('mariadb', None), [sql.ALL])
        self.assertEqual(sql.privileges_for('mariadb', ['UPDATE', 'SELECT']), ['SELECT', 'UPDATE'])
        self.assertEqual(sql.privileges_for('mariadb', list(sql.MARIA_PRIVILEGES)), [sql.ALL])
        self.assertEqual(sql.privileges_for('postgresql', None), [sql.ALL])
        for engine, bad in (('mariadb', []), ('mariadb', ['GRANT OPTION']), ('mariadb', 'SELECT'),
                            ('postgresql', ['SELECT'])):
            with self.assertRaises(ValueError):
                sql.privileges_for(engine, bad)


class Registry(unittest.TestCase):
    def setUp(self):
        self.meta = {'databases': {'old': {'engine': 'mariadb', 'label': 'old'}}}
        self.statements = []
        self.enterContext(patch.object(sql, 'installed', return_value=['mariadb']))

    def run_sql(self, argv, input=None, timeout=None):
        self.statements.append(input or '')
        return '0\n' if 'COUNT(*)' in (input or '') else ''

    def call(self, operation, **args):
        return sql.manage('database.' + operation, 'hosting', self.meta, args, self.run_sql, Mock())

    def test_legacy_login_becomes_a_user_once(self):
        legacy = sql.identifier('hosting', 'old')
        listing = self.call('list')
        self.assertEqual(listing['users'], [{'user': legacy, 'engine': 'mariadb', 'legacy': True, 'databases': ['old']}])
        self.assertEqual(listing['databases'][0]['users'], [{'user': legacy, 'privileges': [sql.ALL]}])
        # Deleting the old login is respected: it is not recreated later.
        self.call('user_delete', user=legacy, confirm=legacy)
        self.assertEqual(self.call('list')['users'], [])

    def test_create_grant_rename_and_delete_statements(self):
        created = self.call('create', label='shop', engine='mariadb')
        self.assertEqual(created['database'], 'hosting_shop')
        user = self.call('user_create', username='admin', engine='mariadb', password='')
        self.assertEqual(user['user'], 'hosting_admin')
        self.assertEqual(len(user['password']), 32)
        self.call('grant', label='shop', user='hosting_admin', privileges=['SELECT'])
        self.assertIn(r"GRANT SELECT ON `hosting\_shop`.* TO 'hosting_admin'@'localhost';", self.statements[-1])
        self.call('grant', label='shop', user='hosting_admin')
        self.assertIn('REVOKE ALL PRIVILEGES', self.statements[-2])
        self.assertIn('GRANT ALL PRIVILEGES', self.statements[-1])
        with self.assertRaisesRegex(ValueError, 'confirm'):
            self.call('delete', label='shop', confirm='nope')
        self.call('delete', label='shop', confirm='hosting_shop')
        self.assertTrue(any('REVOKE ALL PRIVILEGES' in item for item in self.statements[-3:]))
        self.assertIn('DROP DATABASE IF EXISTS `hosting_shop`', self.statements[-1])
        self.assertEqual(self.meta['database_users']['hosting_admin']['grants'], {})

    def test_limits_and_cross_account_names(self):
        with self.assertRaisesRegex(ValueError, 'not found'):
            self.call('user_password', user='other_admin', password='')
        with self.assertRaisesRegex(ValueError, 'does not belong'):
            self.call('grant', label='missing', user='x')
        with self.assertRaisesRegex(ValueError, 'enable this engine'):
            self.call('user_create', username='pg', engine='postgresql', password='')

    def test_credentials_require_access(self):
        self.call('create', label='blog', engine='mariadb')
        self.call('user_create', username='reader', engine='mariadb', password='')
        with self.assertRaisesRegex(ValueError, 'Add this user'):
            sql.credentials('hosting', self.meta, 'blog', 'hosting_reader')
        self.call('grant', label='blog', user='hosting_reader', privileges=['SELECT'])
        self.assertEqual(sql.credentials('hosting', self.meta, 'blog', 'hosting_reader')['database'], 'hosting_blog')
        with self.assertRaisesRegex(ValueError, 'ALL PRIVILEGES'):
            sql.credentials('hosting', self.meta, 'blog', 'hosting_reader', require_all=True)
        # Pre-alpha.20 databases default to their own login.
        legacy = sql.credentials('hosting', self.meta, 'old', None)
        self.assertEqual(legacy['username'], legacy['database'])


class Backend(unittest.TestCase):
    def test_each_action_receives_only_its_fields(self):
        sent = []
        body = {'action': 'grant', 'label': 'shop', 'user': 'hosting_admin', 'privileges': ['SELECT'],
                'password': 'not-for-grant', 'engine': 'mariadb'}
        with patch.object(c, 'rpc', side_effect=lambda operation, **fields: sent.append((operation, fields)) or {}), \
                patch.object(c, 'audit'):
            hosting.databases(Mock(), {'id': 1}, {'id': 2, 'name': 'hosting'}, 'POST', body, '127.0.0.1')
        self.assertEqual(sent, [('database.grant', {'name': 'hosting', 'label': 'shop', 'user': 'hosting_admin',
                                                    'privileges': ['SELECT']})])
        with self.assertRaises(c.Problem):
            hosting.databases(Mock(), {'id': 1}, {'id': 2, 'name': 'hosting'}, 'POST', {'action': 'drop_all'}, '127.0.0.1')


if __name__ == '__main__':
    unittest.main()
