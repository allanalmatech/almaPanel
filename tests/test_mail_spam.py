# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scanner = load('spam_filter', 'services/mail/spam-filter.py')
installer = load('mail_spam', 'installer/mail_spam.py')


class SpamFilterTests(unittest.TestCase):
    def test_scanner_exit_status_and_forged_marker_replacement(self):
        with tempfile.TemporaryFile() as message:
            for code, expected in ((0, False), (1, True), (74, None)):
                run = Mock(return_value=Mock(returncode=code))
                self.assertIs(scanner.classify(message, run), expected)
                self.assertIn(str(scanner.MESSAGE_LIMIT), run.call_args.args[0])
        removed = scanner.changes(2, None)
        self.assertEqual(len(removed), 2)
        self.assertTrue(all(item.startswith(b'm') and item.endswith(b'\0\0') for item in removed))
        trusted = scanner.changes(1, True)
        self.assertEqual(trusted[-1], b'hX-AlmaPanel-Spam\0Yes\0')
        self.assertNotIn(b'Yes', b''.join(scanner.changes(1, False)))

    def test_postfix_attachment_is_inbound_only_and_fail_open(self):
        self.assertEqual(installer.MIL, {
            'smtp/inet/smtpd_milters': 'unix:/run/almapanel-spam/milter.sock',
            'smtp/inet/milter_default_action': 'accept',
        })
        self.assertNotIn('submission', repr(installer.MIL))

    def test_scanner_unit_stays_in_foreground_without_nonportable_option(self):
        unit = (ROOT / 'services/systemd/almapanel-spamd.service').read_text()
        self.assertNotIn('--nofork', unit)
        self.assertIn('--listen=127.0.0.1 --port=1783', unit)
        milter = (ROOT / 'services/systemd/almapanel-spam-filter.service').read_text()
        self.assertIn('PartOf=almapanel-spamd.service', milter)
