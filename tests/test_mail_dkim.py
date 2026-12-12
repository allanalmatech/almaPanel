# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = load('mail_dkim', 'installer/mail_dkim.py')
guard = load('dkim_guard', 'services/mail/dkim-guard.py')


class DkimTests(unittest.TestCase):
    def test_only_dns_labels_fit_record_and_key_path(self):
        self.assertEqual(tool.identifiers('mail.example.test', 'alma-1'), 'alma-1._domainkey.mail.example.test')
        for host, selector in [('example.test', '../key'), ('example\n.test', 'key'), ('example.test', '*'),
                               ('example.test', 'part.two'), ('a.' * 120 + 'test', 'toolong')]:
            with self.subTest(host=host, selector=selector), self.assertRaises(ValueError):
                tool.identifiers(host, selector)

    def test_dns_requires_one_matching_record_and_rejoins_txt_segments(self):
        expected = 'v=DKIM1; k=rsa; p=Ab+/c='
        self.assertTrue(tool.matches_dns('canonical.example.test.\n"v=DKIM1; k=rsa; p=Ab" "+/c="', expected))
        for answer in ('', '"v=DKIM1; k=rsa; p="', '"v=DKIM1; k=rsa; p=wrong"',
                       f'"{expected}"\n"p=wrong"', f'"{expected}"\n"{expected}"'):
            self.assertFalse(tool.matches_dns(answer, expected), answer)

    def test_visible_from_accepts_only_authenticated_mailbox(self):
        auth = b'test@example.test'
        for field in (auth, b'First Last <TEST@example.test>', b'"Last, First"\r\n <test@example.test>'):
            self.assertTrue(guard.authorized(auth, [field]))
        for fields in ([], [auth, auth], [b'else@example.test'], [b'foo@a.example.test'],
                       [b'Identity: ' + auth + b';'], [auth + b', ' + auth],
                       [b'Display (comment) <' + auth + b'>'], [b'Name\rBad <' + auth + b'>']):
            self.assertFalse(guard.authorized(auth, fields), fields)
        self.assertFalse(guard.authorized(b'', [auth]))

    def test_failed_first_attach_restores_master_and_disables_services(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            master = state / 'master.cf'
            master.write_bytes(b'original\n')
            save = lambda path, content, **_: path.write_bytes(content)
            commands = Mock()

            def failed_attach(_):
                master.write_bytes(b'partial edit\n')
                raise RuntimeError('failed attach')

            with patch.multiple(tool, STATE=state, UNIT_DIR=state, POSTFIX=master, put=save, run=commands,
                                verify_postfix=Mock(), configure_signer=Mock(), postfix_attach=failed_attach):
                with self.assertRaisesRegex(RuntimeError, 'failed attach'):
                    tool.apply({}, {'example.test': 'first'}, 0)
            self.assertEqual(master.read_bytes(), b'original\n')
            self.assertEqual(list(state.iterdir()), [master])
            commands.assert_any_call('/usr/sbin/postfix', 'reload')
            commands.assert_any_call('/usr/bin/systemctl', 'disable', '--now', *tool.UNITS)
