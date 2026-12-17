# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Address Importer, Mailing Lists, greylisting policy, Challenge-Response hold and policy service."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agent import mail, mail_extras, mail_rules
from backend.core import Problem

ROOT = Path(__file__).resolve().parents[1]
HASH = '$6$salt$' + 'a' * 86
local = mail.address


def policy_module():
    spec = importlib.util.spec_from_file_location('policy_service', ROOT / 'services/mail/policy-service.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Importer(unittest.TestCase):
    def test_parse_rows(self):
        rows = mail_extras.parse_import('type,address,secret,quota\nmailbox,Sales@Example.com,,128\n'
                                        '# comment\nforwarder,info@example.com,sales@example.com\n', local)
        self.assertEqual(rows, [{'type': 'mailbox', 'address': 'sales@example.com', 'password': '', 'quota_mib': 128},
                                {'type': 'forwarder', 'address': 'info@example.com', 'target': 'sales@example.com'}])

    def test_rejections_name_the_row(self):
        with self.assertRaisesRegex(ValueError, 'Row 2'):
            mail_extras.parse_import('mailbox,ok@example.com\nalias,x@example.com,y@example.com\n', local)
        with self.assertRaises(ValueError):
            mail_extras.parse_import('mailbox,a@example.com\nmailbox,a@example.com\n', local)
        with self.assertRaises(ValueError):
            mail_extras.parse_import('\n'.join(f'mailbox,u{n}@example.com' for n in range(51)), local)
        with self.assertRaises(ValueError):
            mail_extras.parse_import('', local)


class Lists(unittest.TestCase):
    state = {'lists': {'team@example.com': {}}}

    def test_settings(self):
        item = mail_extras.list_settings({'mode': 'announcement', 'members': ['B@x.org', 'a@x.org', 'a@x.org'],
                                          'posters': ['boss@example.com']}, local, self.state, 'news@example.com')
        self.assertEqual(item['members'], ['a@x.org', 'b@x.org'])
        for bad in ({'mode': 'announcement', 'members': ['a@x.org']}, {'mode': 'open', 'members': ['a@x.org']},
                    {'mode': 'discussion', 'members': []}, {'mode': 'discussion', 'members': ['team@example.com']},
                    {'mode': 'discussion', 'members': ['news@example.com']},
                    {'mode': 'discussion', 'members': [f'u{n}@x.org' for n in range(201)]}):
            with self.subTest(bad=str(bad)[:60]), self.assertRaises(ValueError):
                mail_extras.list_settings(bad, local, self.state, 'news@example.com')

    def test_configuration_expands_lists_and_renders_policy(self):
        data = {'dax': {'state': 'active', 'domains': ['example.com'], 'mail': {
            'domains': ['example.com'], 'mailboxes': {'me@example.com': {'hash': HASH, 'quota_mib': 10, 'enabled': True}},
            'forwarders': {}, 'greylisting': True,
            'lists': {'news@example.com': {'mode': 'announcement', 'members': ['me@example.com', 'x@other.org'], 'posters': ['me@example.com']},
                      'chat@example.com': {'mode': 'discussion', 'members': ['me@example.com'], 'posters': []}}}}}
        settings = {'uid': 5000, 'gid': 5000, 'policy': True}
        paths = mail.configuration(data, settings)
        self.assertIn('news@example.com me@example.com, x@other.org\n', paths[mail.MAP_DIR / 'aliases'])
        import json
        policy = json.loads(paths[mail_extras.POLICY])
        self.assertEqual(policy['greylist_domains'], ['example.com'])
        self.assertEqual(list(policy['lists']), ['news@example.com'])
        self.assertNotIn(mail_extras.POLICY, mail.configuration(data, {**settings, 'policy': False}))
        data['dax']['mail']['lists']['me@example.com'] = {'mode': 'discussion', 'members': ['x@other.org'], 'posters': []}
        with self.assertRaises(ValueError):
            mail.configuration(data, settings)


class HoldScript(unittest.TestCase):
    def test_script_holds_unknown_senders(self):
        script = mail_rules.script([], [], None, spam=True, hold={'enabled': True, 'allow': ['boss@x.org', '@partner.org']})
        self.assertIn('if not anyof(address :is "from" ["boss@x.org"], address :domain :is "from" ["partner.org"])'
                      ' { fileinto :create "Held"; stop; }', script)
        self.assertLess(script.index('Spam'), script.index('Held'))
        self.assertIn('if not false { fileinto :create "Held"; stop; }', mail_rules.script([], [], None, hold={'enabled': True, 'allow': []}))
        self.assertIsNone(mail_rules.script([], [], None, hold={'enabled': False, 'allow': ['a@b.org']}))

    @unittest.skipUnless(shutil.which('sievec'), 'sievec is required')
    def test_script_compiles(self):
        script = mail_rules.script([], [], None, spam=True, hold={'enabled': True, 'allow': ['boss@x.org', '@partner.org']})
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'a.sieve'
            source.write_text(script)
            subprocess.run(['sievec', str(source)], check=True, capture_output=True)

    def test_allow_list(self):
        self.assertEqual(mail_extras.allow_list(['B@x.org', '@Partner.org', ''], local), ['@partner.org', 'b@x.org'])
        for bad in (['not an address'], ['@'], 'a@b.org', [f'u{n}@x.org' for n in range(101)]):
            with self.subTest(bad=str(bad)[:30]), self.assertRaises((ValueError, Problem)):
                mail_extras.allow_list(bad, local)


class HeldMail(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.home = Path(self.folder.name)
        for sub in ('new', 'cur', 'tmp'):
            (self.home / 'Maildir' / sub).mkdir(parents=True)
            (self.home / 'Maildir' / '.Held' / sub).mkdir(parents=True)
        (self.home / 'Maildir' / '.Held' / 'new' / '1.host').write_bytes(b'From: Stranger <s@x.org>\nSubject: Hi\n\nbody')
        (self.home / 'Maildir' / '.Held' / 'cur' / '2.host:2,S').write_bytes(b'From: other@y.org\nSubject: Re\n\nbody')

    def tearDown(self):
        self.folder.cleanup()

    def test_list_release_and_delete(self):
        uid = os.getuid()
        messages = mail_extras.held_messages(self.home, uid)
        self.assertEqual({item['from'] for item in messages}, {'s@x.org', 'other@y.org'})
        self.assertEqual(mail_extras.release_held(self.home, uid, ['cur/2.host:2,S', '../../etc', 'new/missing']), 1)
        self.assertTrue((self.home / 'Maildir' / 'new' / '2.host').exists())
        self.assertEqual(mail_extras.release_held(self.home, uid, ['new/1.host'], delete=True), 1)
        self.assertEqual(mail_extras.held_messages(self.home, uid), [])

    def test_missing_folder_is_empty(self):
        shutil.rmtree(self.home / 'Maildir' / '.Held')
        self.assertEqual(mail_extras.held_messages(self.home, os.getuid()), [])


class PolicyService(unittest.TestCase):
    def setUp(self):
        self.module = policy_module()
        self.folder = tempfile.TemporaryDirectory()
        policy = Path(self.folder.name) / 'policy.json'
        policy.write_text('{"greylist_domains":["example.com"],"lists":{"news@example.com":{"mode":"announcement",'
                          '"posters":["boss@example.com"],"members":["a@x.org"]},"club@example.com":{"mode":"members",'
                          '"posters":[],"members":["a@x.org"]}}}')
        self.patch = patch.object(self.module, 'POLICY', policy)
        self.patch.start()
        self.rules = self.module.Rules()
        self.grey = self.module.Greylist(Path(self.folder.name) / 'g.sqlite3')

    def tearDown(self):
        self.patch.stop()
        self.folder.cleanup()

    def ask(self, now=1000, **fields):
        request = {'request': 'smtpd_access_policy', 'protocol_state': 'RCPT', 'client_address': '198.51.100.20',
                   'sender': 'someone@sender.org', 'recipient': 'me@example.com', **fields}
        return self.module.decide(request, self.rules, self.grey, now)

    def test_greylisting_defers_then_passes_and_trusts(self):
        self.assertTrue(self.ask(1000).startswith('DEFER_IF_PERMIT'))
        self.assertTrue(self.ask(1200).startswith('DEFER_IF_PERMIT'))
        self.assertEqual(self.ask(1400), 'DUNNO')
        self.assertEqual(self.ask(1500, client_address='198.51.100.99'), 'DUNNO')  # same /24, same triplet
        self.assertEqual(self.ask(1000, recipient='me@other.com'), 'DUNNO')        # domain not greylisted
        self.assertEqual(self.ask(1000, sasl_username='me@example.com', sender='x@y.org'), 'DUNNO')
        for n in range(5):
            sender = f's{n}@sender.org'
            self.ask(2000, sender=sender)
            self.ask(2400, sender=sender)
        self.assertEqual(self.ask(2500, sender='new@sender.org'), 'DUNNO')        # client now trusted

    def test_list_posting_rules(self):
        self.assertTrue(self.ask(recipient='news@example.com', sender='a@x.org').startswith('REJECT'))
        self.assertTrue(self.ask(recipient='news@example.com', sender='boss@example.com', sasl_username='boss').startswith('DUNNO'))
        self.assertTrue(self.ask(recipient='club@example.com', sender='stranger@z.org', sasl_username='x').startswith('REJECT'))
        self.assertEqual(self.ask(recipient='club@example.com', sender='a@x.org', sasl_username='a'), 'DUNNO')

    def test_other_states_and_bad_input_are_dunno(self):
        self.assertEqual(self.ask(protocol_state='DATA'), 'DUNNO')
        self.assertEqual(self.ask(client_address='not-an-ip'), 'DUNNO')


if __name__ == '__main__':
    unittest.main()
