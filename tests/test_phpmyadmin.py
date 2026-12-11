# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""phpMyAdmin single sign-on: the agent's token and the PHP sign-on script."""
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from agent import databases as sql

ROOT = Path(__file__).resolve().parent.parent
SIGNON = ROOT / 'services' / 'phpmyadmin' / 'almapanel-signon.php'


class AgentToken(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.folder / 'sso').mkdir()
        self.enterContext(patch.object(sql, 'PMA_PROFILE', self.folder / 'profile.json'))
        self.enterContext(patch.object(sql, 'PMA_TOKENS', self.folder / 'sso'))
        self.enterContext(patch.object(sql, 'installed', return_value=['mariadb']))
        self.enterContext(patch.object(sql.grp, 'getgrnam', return_value=type('G', (), {'gr_gid': 0})))
        self.enterContext(patch.object(sql.os, 'fchown'))
        self.statements = []
        # The agent service runs with UMask=0077; tokens must still be group-readable.
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)

    def run_sql(self, argv, input=None, timeout=None):
        self.statements.append(input)
        return ''

    def test_requires_installation_and_grants_only_account_databases(self):
        meta = {'databases': {'shop': {'engine': 'mariadb', 'label': 'shop', 'name': 'hosting_shop'},
                              'crm': {'engine': 'postgresql', 'label': 'crm', 'name': 'hosting_crm'}}}
        with self.assertRaisesRegex(ValueError, 'enable-phpmyadmin'):
            sql.phpmyadmin_login('hosting', meta, self.run_sql)
        (self.folder / 'profile.json').write_text('{"version": "5.2.3", "port": 8444}')
        result = sql.phpmyadmin_login('hosting', meta, self.run_sql)
        self.assertEqual(result['port'], 8444)
        self.assertRegex(result['path'], r'^/almapanel-signon\.php\?token=[a-f0-9]{64}$')
        statements = self.statements[-1]
        self.assertIn("'ap_pma_hosting'@'localhost'", statements)
        self.assertIn(r'GRANT ALL PRIVILEGES ON `hosting\_shop`.*', statements)
        self.assertNotIn('hosting_crm', statements)
        self.assertIn('REVOKE ALL PRIVILEGES, GRANT OPTION', statements)
        token = json.loads(next((self.folder / 'sso').glob('*.json')).read_text())
        self.assertEqual(token['user'], 'ap_pma_hosting')
        self.assertLessEqual(token['expires'] - time.time(), sql.PMA_TOKEN_SECONDS)
        self.assertEqual(next((self.folder / 'sso').glob('*.json')).stat().st_mode & 0o777, 0o640)


@unittest.skipUnless(shutil.which('php'), 'PHP CLI is not installed.')
class SignonScript(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tokens = self.folder / 'sso'
        self.sessions = self.folder / 'sessions'
        root = self.folder / 'www'
        for path in (self.tokens, self.sessions, root):
            path.mkdir()
        (root / 'almapanel-signon.php').write_text(
            SIGNON.read_text().replace("'/etc/almapanel-phpmyadmin/sso'", repr(str(self.tokens))))
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        self.server = subprocess.Popen(['php', '-d', f'session.save_path={self.sessions}', '-S', f'127.0.0.1:{self.port}',
                                        '-t', str(root)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.server.wait)
        self.addCleanup(self.server.terminate)
        for _ in range(50):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)

    def get(self, path, cookie=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        connection.request('GET', path, headers={'Cookie': cookie} if cookie else {})
        response = connection.getresponse()
        body = response.read().decode()
        connection.close()
        return response.status, dict(response.getheaders()), body

    def token(self, **fields):
        token = 'a' * 63 + str(len(list(self.tokens.iterdir())))
        payload = {'user': 'ap_pma_hosting', 'password': 'x' * 32, 'expires': int(time.time()) + 60, **fields}
        (self.tokens / f'{token}.json').write_text(json.dumps(payload))
        return token

    def test_single_use_token_starts_session(self):
        token = self.token()
        status, headers, _ = self.get('/almapanel-signon.php?token=' + token)
        self.assertEqual(status, 303)
        self.assertEqual(headers['Location'], 'index.php')
        cookie = headers['Set-Cookie']
        for flag in ('AlmaPanelSSO=', 'secure', 'HttpOnly', 'SameSite=Strict'):
            self.assertIn(flag, cookie)
        self.assertFalse((self.tokens / f'{token}.json').exists())
        session = next(self.sessions.iterdir()).read_text()
        self.assertIn('PMA_single_signon_user|s:14:"ap_pma_hosting"', session)
        status, _, body = self.get('/almapanel-signon.php?token=' + token)
        self.assertEqual(status, 403)
        self.assertIn('already been used', body)
        # The same browser reloading the used link goes on to phpMyAdmin.
        status, headers, _ = self.get('/almapanel-signon.php?token=' + token, cookie.split(';')[0])
        self.assertEqual(status, 303)
        self.assertEqual(headers['Location'], 'index.php')
        self.assertEqual(self.get('/almapanel-signon.php?token=' + token, 'AlmaPanelSSO=forged')[0], 403)

    def test_rejects_expired_malformed_and_foreign_logins(self):
        for fields in ({'expires': int(time.time()) - 1}, {'user': 'root'}, {'password': "x'; DROP"}):
            token = self.token(**fields)
            status, _, _ = self.get('/almapanel-signon.php?token=' + token)
            self.assertEqual(status, 403, fields)
            self.assertFalse((self.tokens / f'{token}.json').exists())
        for bad in ('../../etc/passwd', 'A' * 64, ''):
            self.assertEqual(self.get('/almapanel-signon.php?token=' + bad)[0], 403)
        self.assertEqual(list(self.sessions.iterdir()), [])
        status, _, body = self.get('/almapanel-signon.php?signed_out=1')
        self.assertEqual(status, 200)
        self.assertIn('signed out', body)


if __name__ == '__main__':
    unittest.main()
