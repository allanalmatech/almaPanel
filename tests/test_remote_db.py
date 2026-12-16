# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Remote Database Access: host validation, mirrored users and the nftables allowlist."""
import re
import subprocess
import unittest
from unittest.mock import patch

from agent import databases, remote_db

HASH = '*' + 'A1' * 20


class FakeMaria:
    """Just enough of MariaDB's user table to exercise sync()."""
    def __init__(self):
        self.users = {('dax_app', 'localhost'): (f"BY PASSWORD '{HASH}'", [('SELECT, INSERT', 'dax\\_shop')]),
                      ('dax_old', '198.51.100.9'): ("BY PASSWORD 'x'", []),
                      ('other_app', '198.51.100.9'): ("BY PASSWORD 'x'", [])}
        self.statements = []

    def __call__(self, argv, input='', **_):
        sql = input.strip()
        self.statements.append(sql)
        if m := re.fullmatch(r"SHOW CREATE USER '(\w+)'@'localhost';", sql):
            ident = self.users[(m.group(1), 'localhost')][0]
            return f"CREATE USER `{m.group(1)}`@`localhost` IDENTIFIED {ident}\n"
        if m := re.fullmatch(r"SHOW GRANTS FOR '(\w+)'@'localhost';", sql):
            user = m.group(1)
            lines = [f"GRANT USAGE ON *.* TO `{user}`@`localhost` IDENTIFIED BY PASSWORD '{HASH}'"]
            # mariadb --batch doubles backslashes in its output.
            lines += [f"GRANT {p} ON `{t.replace(chr(92), chr(92) * 2)}`.* TO `{user}`@`localhost`"
                      for p, t in self.users[(user, 'localhost')][1]]
            return '\n'.join(lines) + '\n'
        if m := re.fullmatch(r"SELECT User, Host FROM mysql.user WHERE User LIKE '(\w+)\\_%' AND Host <> 'localhost';", sql):
            return ''.join(f'{u}\t{h}\n' for u, h in self.users if u.startswith(m.group(1) + '_') and h != 'localhost')
        if m := re.fullmatch(r"DROP USER IF EXISTS '(\w+)'@'([^']+)';", sql):
            self.users.pop((m.group(1), m.group(2)), None)
            return ''
        if m := re.fullmatch(r"CREATE USER '(\w+)'@'([^']+)' IDENTIFIED (.+?)( REQUIRE SSL)?;", sql):
            self.users[(m.group(1), m.group(2))] = (m.group(3), [])
            return ''
        if m := re.fullmatch(r"GRANT (.+) ON `(.+)`\.\* TO '(\w+)'@'([^']+)';", sql):
            self.users[(m.group(3), m.group(4))][1].append((m.group(1), m.group(2)))
            return ''
        raise AssertionError('Unexpected SQL: ' + sql)


class Hosts(unittest.TestCase):
    def test_valid_hosts(self):
        self.assertEqual(remote_db.host('203.0.113.7'), ('203.0.113.7', '203.0.113.7'))
        self.assertEqual(remote_db.host('203.0.113.0/24'), ('203.0.113.0/24', '203.0.113.0/255.255.255.0'))
        self.assertEqual(remote_db.host('2001:db8::5'), ('2001:db8::5', '2001:db8::5'))
        self.assertEqual(remote_db.hosts(['203.0.113.7', '203.0.113.7']), ['203.0.113.7'])

    def test_rejected_hosts(self):
        for bad in ('%', '0.0.0.0/0', '10.0.0.0/8', '203.0.113.1/24', '127.0.0.1', '::1', '2001:db8::/64',
                    'db.example.com', "1.2.3.4'; DROP", '', None, 'fe80::1', '224.0.0.1'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                remote_db.host(bad)
        with self.assertRaises(ValueError):
            remote_db.hosts([f'203.0.113.{n}' for n in range(11)])


class Sync(unittest.TestCase):
    def setUp(self):
        self.patch = patch.object(databases, 'installed', lambda: ['mariadb'])
        self.patch.start()
        self.maria = FakeMaria()
        self.meta = {'database_users': {'dax_app': {'engine': 'mariadb', 'grants': {'shop': ['SELECT', 'INSERT']}},
                                        'dax_pg': {'engine': 'postgresql', 'grants': {}}},
                     'remote_db_hosts': ['203.0.113.0/24']}

    def tearDown(self):
        self.patch.stop()

    def test_mirrors_authentication_and_grants_and_drops_stale_entries(self):
        remote_db.sync('dax', self.meta, self.maria, {'firewall': False, 'require_tls': False})
        remote = self.maria.users[('dax_app', '203.0.113.0/255.255.255.0')]
        self.assertEqual(remote, (f"BY PASSWORD '{HASH}'", [('SELECT, INSERT', 'dax\\_shop')]))
        self.assertNotIn(('dax_old', '198.51.100.9'), self.maria.users)       # stale entry of this account
        self.assertIn(('other_app', '198.51.100.9'), self.maria.users)        # another account is untouched
        self.assertFalse(any(user == 'dax_pg' for user, _ in self.maria.users))

    def test_require_tls_and_removal(self):
        remote_db.sync('dax', self.meta, self.maria, {'firewall': False, 'require_tls': True})
        self.assertTrue(any(s.endswith('REQUIRE SSL;') for s in self.maria.statements))
        remote_db.sync('dax', {**self.meta, 'remote_db_hosts': []}, self.maria, {'firewall': False, 'require_tls': False})
        self.assertEqual({k for k in self.maria.users if k[0].startswith('dax_')}, {('dax_app', 'localhost')})

    def test_disabled_profile_drops_everything(self):
        remote_db.sync('dax', self.meta, self.maria, {'firewall': False, 'require_tls': False})
        remote_db.sync('dax', self.meta, self.maria, None)
        self.assertEqual({k for k in self.maria.users if k[0].startswith('dax_')}, {('dax_app', 'localhost')})

    def test_uncopyable_authentication_or_grant_is_refused(self):
        self.maria.users[('dax_app', 'localhost')] = ('VIA unix_socket', [])
        with self.assertRaises(ValueError):
            remote_db.sync('dax', self.meta, self.maria, {'firewall': False, 'require_tls': False})
        self.maria.users[('dax_app', 'localhost')] = (f"BY PASSWORD '{HASH}'", [('SUPER', 'dax\\_shop')])
        with self.assertRaises(ValueError):
            remote_db.sync('dax', self.meta, self.maria, {'firewall': False, 'require_tls': False})
        self.maria.users[('dax_app', 'localhost')] = (f"BY PASSWORD '{HASH}'", [('SELECT', 'other\\_shop')])
        with self.assertRaises(ValueError):
            remote_db.sync('dax', self.meta, self.maria, {'firewall': False, 'require_tls': False})

    def test_save_rolls_back_on_failure(self):
        data = {'dax': {**self.meta, 'remote_db_hosts': ['203.0.113.0/24'], 'state': 'active'}}
        def broken(argv, input='', **kw):
            if input.startswith('CREATE USER') and '198.51.100.20' in input:
                raise subprocess.CalledProcessError(1, argv)
            return self.maria(argv, input, **kw)
        with patch.object(remote_db, 'profile', lambda: {'firewall': False, 'require_tls': False}):
            with self.assertRaises(ValueError):
                remote_db.manage('remote_db.save', 'dax', data, {'hosts': ['198.51.100.20']}, broken, None, lambda: None)
        self.assertEqual(data['dax']['remote_db_hosts'], ['203.0.113.0/24'])
        self.assertIn(('dax_app', '203.0.113.0/255.255.255.0'), self.maria.users)


class Firewall(unittest.TestCase):
    def test_rules_include_only_active_accounts(self):
        rules = remote_db.firewall_rules({
            'dax': {'state': 'active', 'remote_db_hosts': ['203.0.113.0/24', '2001:db8::5']},
            'old': {'state': 'suspended', 'remote_db_hosts': ['198.51.100.1']}})
        self.assertIn('elements = { 203.0.113.0/24 }', rules)
        self.assertIn('elements = { 2001:db8::5/128 }', rules)
        self.assertNotIn('198.51.100.1', rules)
        self.assertIn('tcp dport 3306 drop', rules)


if __name__ == '__main__':
    unittest.main()
