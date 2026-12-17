# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""FTP Accounts: registry rendering, validation and the PAM password checker."""
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent import ftp
from backend.core import password_hash

ROOT = Path(__file__).resolve().parents[1]


def checker():
    spec = importlib.util.spec_from_file_location('ftp_auth', ROOT / 'services/ftp/ftp-auth.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Rendering(unittest.TestCase):
    def setUp(self):
        self.hash = password_hash('correct horse battery staple')
        self.data = {'dax': {'state': 'active', 'ftp_accounts': {
                         'dax_web': {'hash': self.hash, 'folder': 'site/uploads', 'write': False}}},
                     'old': {'state': 'suspended', 'ftp_accounts': {'old_x': {'hash': self.hash, 'folder': ''}}}}

    def test_render_maps_to_account_uid_and_folder(self):
        passwd, users = ftp.render(self.data)
        self.assertEqual(passwd, f'dax_web:{self.hash}\n')
        self.assertEqual(users, {'dax_web': 'guest_username=ap_dax\nlocal_root=/srv/almapanel/accounts/dax/public_html/site/uploads\nwrite_enable=NO\n'})

    def test_render_rejects_cross_account_login_and_bad_hash(self):
        self.data['dax']['ftp_accounts']['old_web'] = {'hash': self.hash, 'folder': ''}
        with self.assertRaises(ValueError):
            ftp.render(self.data)
        del self.data['dax']['ftp_accounts']['old_web']
        self.data['dax']['ftp_accounts']['dax_web']['hash'] = 'plain'
        with self.assertRaises(ValueError):
            ftp.render(self.data)

    def test_folder_rules(self):
        self.assertEqual(ftp.folder(''), '')
        self.assertEqual(ftp.folder('site/uploads'), 'site/uploads')
        for bad in ('/etc', '../x', 'a/../b', '.ssh', 'a//b', 'x' * 201, 'a b', 7):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ftp.folder(bad)

    def test_apply_removes_stale_user_files(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            with patch.object(ftp, 'PASSWD', base / 'passwd'), patch.object(ftp, 'USER_DIR', base / 'users.d'):
                (base / 'users.d').mkdir()
                (base / 'users.d' / 'dax_gone').write_text('x')
                (base / 'users.d' / 'README').write_text('keep')
                write = lambda path, content, mode: path.write_text(content)
                ftp.apply(self.data, write)
                self.assertEqual(sorted(p.name for p in (base / 'users.d').iterdir()), ['README', 'dax_web'])

    def test_manage_create_validates_and_rolls_back(self):
        data = {'dax': {'state': 'active'}}
        saved = []
        with patch.object(ftp, 'profile', lambda: {'port': 21, 'passive_min': 1, 'passive_max': 2}), \
                patch.object(ftp, 'apply', lambda data, atomic: None):
            ftp.manage('ftp.create', 'dax', data, {'label': 'web', 'password': 'p' * 16, 'folder': 'site'},
                       None, lambda: saved.append(1), lambda path: None)
            self.assertIn('dax_web', data['dax']['ftp_accounts'])
            with self.assertRaises(ValueError):
                ftp.manage('ftp.create', 'dax', data, {'label': 'Bad!', 'password': 'p' * 16}, None, lambda: None, lambda p: None)
            def missing(path):
                raise ValueError('Folder not found.')
            with self.assertRaises(ValueError):
                ftp.manage('ftp.create', 'dax', data, {'label': 'two', 'password': 'p' * 16, 'folder': 'nope'}, None, lambda: None, missing)
            self.assertEqual(list(data['dax']['ftp_accounts']), ['dax_web'])


class PamChecker(unittest.TestCase):
    def run_checker(self, user, password, passwd):
        module = checker()
        with tempfile.NamedTemporaryFile('w', delete=False) as stream:
            stream.write(passwd)
        try:
            with patch.object(module, 'PASSWD', stream.name), patch.dict(os.environ, {'PAM_USER': user}), \
                    patch('sys.stdin', io.TextIOWrapper(io.BytesIO(password + b'\0'))):
                return module.main()
        finally:
            os.unlink(stream.name)

    def test_accepts_only_matching_password(self):
        digest = password_hash('correct horse battery staple')
        passwd = f'dax_web:{digest}\n'
        self.assertEqual(self.run_checker('dax_web', b'correct horse battery staple', passwd), 0)
        self.assertEqual(self.run_checker('dax_web', b'wrong horse battery staple', passwd), 1)
        self.assertEqual(self.run_checker('dax_other', b'correct horse battery staple', passwd), 1)
        self.assertEqual(self.run_checker('root', b'correct horse battery staple', passwd), 1)


if __name__ == '__main__':
    unittest.main()
