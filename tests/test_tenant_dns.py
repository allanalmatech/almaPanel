# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from agent import dkim_status, dns
from backend import core as c
from tests import test_core


HOST = 'example.com'
SELECTOR = 'alma-test'
LABEL = SELECTOR + '._domainkey'
ADDRESS = {'name': '@', 'type': 'A', 'value': '192.0.2.10', 'ttl': 300}
TXT = {'name': LABEL, 'type': 'TXT', 'value': 'v=DKIM1; k=rsa; p=' + 'a' * 392, 'ttl': 300}


class TenantZone(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(dns, 'profile', return_value={
            'directory': directory, 'nameservers': ['ns.example.net'], 'service': 'named'}))
        self.enterContext(patch.object(dkim_status, 'selector_for', return_value=SELECTOR))
        self.configs = Mock()
        self.persist = Mock()
        self.registry = {'tenant': {'domains': [HOST], 'zones': {HOST: {'serial': 1, 'records': [ADDRESS, TXT]}}},
                         'other': {'domains': ['other.example.net']}}

    def call(self, action, **args):
        return dns.replace('dns.tenant.' + action, 'tenant', self.registry,
                           {'domain': HOST, **args}, Mock(), self.configs, self.persist)

    def test_refuses_stale_drafts_and_active_dkim_removal(self):
        zone = self.call('get')
        self.assertTrue(zone['editable'])
        self.assertEqual(zone['protected_names'], [LABEL])
        with self.assertRaisesRegex(ValueError, 'zone changed'):
            self.call('save', records=[ADDRESS, TXT], revision='stale')
        with self.assertRaisesRegex(ValueError, 'active DKIM'):
            self.call('save', records=[ADDRESS], revision=zone['revision'])
        self.configs.assert_not_called()
        self.persist.assert_not_called()

    def test_cross_account_and_uncreated_zones_are_read_only(self):
        self.registry['other']['domains'].append('child.' + HOST)
        zone = self.call('get')
        self.assertFalse(zone['editable'])
        with self.assertRaisesRegex(ValueError, 'another account'):
            self.call('save', records=[], revision=zone['revision'])
        self.registry['tenant']['zones'].clear()
        zone = self.call('get')
        self.assertFalse(zone['editable'])
        with self.assertRaisesRegex(ValueError, 'create the managed zone'):
            self.call('save', records=[ADDRESS], revision=None)
        self.configs.assert_not_called()

    @unittest.skipUnless(shutil.which('named-checkzone'), 'Requires BIND tools.')
    def test_edit_renders_a_long_dkim_record_as_one_valid_txt_rr(self):
        revision = self.call('get')['revision']
        updated = {**ADDRESS, 'value': '192.0.2.11'}
        # Replace the live reload with named-checkzone on the exact generated zone.
        def validate(changes, *_):
            path, content = next(iter(changes.items()))
            path.write_text(content)
            output = subprocess.run(['named-checkzone', '-D', HOST, str(path)], check=True,
                                    capture_output=True, text=True).stdout
            rows = [row for row in output.splitlines() if ' TXT ' in ' ' + row.replace('\t', ' ') + ' ']
            self.assertEqual(len(rows), 1)
            self.assertIn(TXT['value'][255:], rows[0])
        self.configs.side_effect = validate
        with patch.object(dns, 'Path', return_value=Mock(is_file=Mock(return_value=True))):
            self.call('save', records=[updated, TXT], revision=revision)
        self.persist.assert_called_once()
        self.assertEqual(self.call('get')['records'], [updated, TXT])


class DkimVisibility(unittest.TestCase):
    def test_matching_missing_duplicate_and_inactive_selectors(self):
        public = 'AAAABBBB'
        pem = f'-----BEGIN PUBLIC KEY-----\n{public}\n-----END PUBLIC KEY-----\n'
        row = f'{LABEL}.{HOST}. 300 IN TXT "v=DKIM1; k=rsa; p=AAAA" "BBBB"'
        with patch.object(dkim_status, 'selector_for', return_value=SELECTOR), patch.object(dns, 'lookup_txt') as lookup:
            for answers, state in [([row], 'pass'), ([], 'fail'), ([row, row], 'warn'),
                                   ([row.replace('BBBB', 'CCCC')], 'warn')]:
                lookup.return_value = answers
                report = dkim_status.check(HOST, Mock(return_value=pem))
                self.assertEqual(report['state'], state)
                self.assertIn(public, report['suggested'])
                self.assertEqual(report['selector'], SELECTOR)
                lookup.assert_called_with(HOST, LABEL, unittest.mock.ANY)
        with patch.object(dkim_status, 'selector_for', return_value=None):
            run = Mock()
            self.assertEqual(dkim_status.check(HOST, run)['state'], 'info')
            run.assert_not_called()

    def test_underscore_txt_lookup_uses_a_zone_relative_owner(self):
        run = Mock(return_value='')
        dns.lookup_txt(HOST, '_dmarc', run)
        self.assertIn('_dmarc.example.com.', run.call_args.args[0])


class ZoneAPI(unittest.TestCase):
    setUp = test_core.API.setUp
    tearDown = test_core.API.tearDown
    request = test_core.API.request
    setup_admin = test_core.API.setup_admin
    login = test_core.API.login
    package = test_core.API.package
    seed_account = test_core.API.seed_account

    def test_verified_tenant_can_get_and_save_but_not_create_or_delete_a_zone(self):
        self.setup_admin()
        package = self.package()
        account = self.seed_account('hosting', 1, package)
        other = self.seed_account('second', 1, package)
        now = int(time.time())
        with c.connect() as db:
            db.execute("INSERT INTO domains(account_id,name,state,created) VALUES(?,?,'active',?)", (account, HOST, now))
        self.login('hosting')
        path = f'/api/accounts/{account}/dns'
        with patch.object(c, 'rpc', return_value={'active': True}) as rpc:
            self.assertEqual(self.request(f'/api/accounts/{other}/dns?domain={HOST}')['status'], 404)
            self.assertEqual(self.request(f'{path}?domain={HOST}')['status'], 409)
            self.assertEqual(self.request(path, {'action': 'remove', 'domain': HOST})['status'], 403)
            rpc.assert_not_called()
            with c.connect() as db:
                db.execute('INSERT INTO domain_proofs(account_id,host,token,expires,verified) VALUES(?,?,?,?,?)',
                           (account, HOST, 'proof', now + 3600, now))
            self.assertEqual(self.request(f'{path}?domain={HOST}')['status'], 200)
            rpc.assert_called_once_with('dns.tenant.get', name='hosting', domain=HOST)
            self.assertEqual(self.request(path, {'action': 'save', 'domain': HOST, 'records': []})['status'], 409)
            self.assertEqual(self.request(path, {'action': 'save', 'domain': HOST, 'records': [], 'revision': '1' * 64})['status'], 200)
            self.assertEqual(rpc.call_args.args, ('dns.tenant.save',))
