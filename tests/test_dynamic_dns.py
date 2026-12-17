# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Dynamic DNS: record updates in the agent and the token-authenticated public endpoint."""
import time
import unittest
from unittest.mock import patch

from agent import dns
from backend import core as c
import tests.test_core as core_tests


class AgentUpdate(unittest.TestCase):
    def setUp(self):
        self.saved = []
        self.view = {'active': True, 'editable': True, 'reason': '', 'revision': 'r' * 64,
                     'protected_names': ['mail._domainkey'],
                     'records': [{'name': 'www', 'type': 'CNAME', 'ttl': 3600, 'value': 'example.com.'},
                                 {'name': 'home', 'type': 'A', 'ttl': 60, 'value': '198.51.100.1'}]}

        def fake_replace(operation, account, data, args, run, configs, persist):
            if operation == 'dns.tenant.get':
                return self.view
            self.saved.append(args)
            return {'message': 'ok'}
        self.patch = patch.object(dns, 'replace', fake_replace)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def update(self, **args):
        return dns.dynamic_update('dax', {}, {'domain': 'example.com', 'label': 'home', 'ip': '9.9.9.9', **args},
                                  None, None, None)

    def test_replaces_only_the_matching_address_record(self):
        self.assertEqual(self.update(), {'result': 'good', 'ip': '9.9.9.9'})
        records = self.saved[0]['records']
        self.assertIn({'name': 'home', 'type': 'A', 'ttl': 60, 'value': '9.9.9.9'}, records)
        self.assertNotIn({'name': 'home', 'type': 'A', 'ttl': 60, 'value': '198.51.100.1'}, records)
        self.assertEqual(self.saved[0]['revision'], 'r' * 64)
        self.update(ip='2001:4860::8888')
        self.assertIn({'name': 'home', 'type': 'AAAA', 'ttl': 60, 'value': '2001:4860::8888'}, self.saved[1]['records'])

    def test_unchanged_address_is_not_republished(self):
        self.view['records'][1]['value'] = '9.9.9.9'
        self.assertEqual(self.update()['result'], 'nochg')
        self.assertEqual(self.saved, [])

    def test_refusals(self):
        for args in ({'ip': '10.0.0.1'}, {'ip': '127.0.0.1'}, {'label': '@'}, {'label': '_dmarc'},
                     {'label': 'www'}, {'label': 'mail._domainkey'}, {'ip': 'not-an-ip'}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.update(**args)
        self.view['editable'] = False
        self.view['reason'] = 'An administrator manages this zone.'
        with self.assertRaises(ValueError):
            self.update()


class Endpoint(unittest.TestCase):
    # Borrow the API harness without inheriting the core test methods.
    setUp, tearDown, request = core_tests.API.setUp, core_tests.API.tearDown, core_tests.API.request
    setup_admin, login = core_tests.API.setup_admin, core_tests.API.login
    package, seed_account = core_tests.API.package, core_tests.API.seed_account

    def test_create_update_rotate_remove(self):
        self.setup_admin()
        account = self.seed_account('dax', 1, self.package())
        with c.connect() as db:
            db.execute("INSERT INTO domains(account_id,name,state,created) VALUES(?,?,'active',?)", (account, 'example.com', int(time.time())))
        calls = []

        def rpc(operation, **args):
            calls.append((operation, args))
            if operation == 'dns.tenant.get':
                return {'active': True, 'editable': True, 'reason': ''}
            return {'result': 'good', 'ip': args['ip']}
        with patch.object(c, 'rpc', rpc):
            created = self.request(f'/api/accounts/{account}/dynamic-dns', {'action': 'create', 'domain': 'example.com', 'label': 'home'})
            self.assertEqual(created['status'], 200, created)
            token = created['body']['token']
            listing = self.request(f'/api/accounts/{account}/dynamic-dns')['body']
            self.assertNotIn('token_hash', listing[0])
            result = self.request('/api/ddns/update?token=' + token, cookie='', csrf='')
            self.assertEqual(result['body'], {'result': 'good', 'ip': '203.0.113.7'})
            self.assertEqual(calls[-1], ('dns.dynamic', {'name': 'dax', 'domain': 'example.com', 'label': 'home', 'ip': '203.0.113.7'}))
            self.assertEqual(self.request('/api/ddns/update?token=' + token, cookie='', csrf='')['body']['result'], 'nochg')
            self.assertEqual(self.request('/api/ddns/update?token=ddns-' + 'x' * 43, cookie='', csrf='')['status'], 401)
            rotated = self.request(f'/api/accounts/{account}/dynamic-dns', {'action': 'rotate', 'id': listing[0]['id']})['body']['token']
            self.assertEqual(self.request('/api/ddns/update?token=' + token, cookie='', csrf='')['status'], 401)
            self.assertEqual(self.request('/api/ddns/update?token=' + rotated + '&ip=198.51.100.20', cookie='', csrf='')['body']['ip'], '198.51.100.20')
            self.request(f'/api/accounts/{account}/dynamic-dns', {'action': 'remove', 'id': listing[0]['id']})
            self.assertEqual(self.request('/api/ddns/update?token=' + rotated, cookie='', csrf='')['status'], 401)

    def test_public_endpoint_is_throttled(self):
        statuses = [self.request('/api/ddns/update?token=bad', cookie='', csrf='')['status'] for _ in range(31)]
        self.assertEqual(statuses[0], 401)
        self.assertEqual(statuses[-1], 429)


if __name__ == '__main__':
    unittest.main()
