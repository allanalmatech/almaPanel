# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
from pathlib import Path
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from installer import offsite_mail


class MailBackupTests(unittest.TestCase):
    def test_round_trip_excludes_transient_and_indexes_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            (source / 'example.test' / 'me' / 'Maildir' / 'new').mkdir(parents=True)
            (source / 'example.test' / 'me' / 'Maildir' / 'tmp').mkdir()
            message = source / 'example.test' / 'me' / 'Maildir' / 'new' / '123:2,'
            message.write_text('Subject: recovered\n\nBody\n')
            (source / 'example.test' / 'me' / 'Maildir' / 'dovecot.index.cache').write_text('cache')
            (source / 'example.test' / 'me' / 'Maildir' / 'tmp' / 'partial').write_text('partial')
            archive = root / 'mail.zip'
            entry = offsite_mail.capture(source, archive, os.getuid())
            self.assertEqual(entry['files'], 1)
            destination = root / 'destination'
            offsite_mail.restore(archive, destination, entry, os.getuid(), os.getgid())
            self.assertEqual((destination / message.relative_to(source)).read_text(), message.read_text())
            with self.assertRaisesRegex(ValueError, 'not empty'):
                offsite_mail.restore(archive, destination, entry, os.getuid(), os.getgid())

    def test_rejects_links_special_files_limits_and_manifest_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            (source / 'link').symlink_to('/etc/passwd')
            with self.assertRaisesRegex(ValueError, 'link or special'):
                offsite_mail.capture(source, root / 'bad.zip', os.getuid())
            (source / 'link').unlink()
            (source / 'message').write_bytes(b'1234')
            with patch.object(offsite_mail, 'LIMIT', 3), self.assertRaisesRegex(ValueError, 'backup limit'):
                offsite_mail.capture(source, root / 'large.zip', os.getuid())
            entry = offsite_mail.capture(source, root / 'mail.zip', os.getuid())
            entry['sha256'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'manifest'):
                offsite_mail.validate(root / 'mail.zip', entry)

    def test_rejects_unsafe_archive_member(self):
        with tempfile.TemporaryDirectory() as folder:
            for member in ('../escape', '/absolute', 'folder\\escape'):
                archive = Path(folder) / (str(len(member)) + '.zip')
                with zipfile.ZipFile(archive, 'w') as output:
                    output.writestr(member, 'x')
                entry = {'size': archive.stat().st_size, 'sha256': offsite_mail.digest(archive),
                         'files': 1, 'bytes': 1}
                with self.assertRaisesRegex(ValueError, 'unsafe'):
                    offsite_mail.validate(archive, entry)

    def test_absent_maildir_is_captured_as_an_empty_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / 'mail.zip'
            entry = offsite_mail.capture(root / 'not-created', archive, os.getuid())
            self.assertEqual((entry['files'], entry['bytes']), (0, 0))
            offsite_mail.validate(archive, entry)
