# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Billing: prices, invoices, payments, roles and automatic monthly invoices."""
import time
import unittest

from backend import billing, core as c
from backend.core import Problem
import tests.test_core as core_tests


class Amounts(unittest.TestCase):
    def test_minor_units(self):
        self.assertEqual(billing.minor('25,000', 'UGX'), 25000)
        self.assertEqual(billing.minor('12.50', 'USD'), 1250)
        for value, currency in (('12.5', 'UGX'), ('1.005', 'USD'), ('-1', 'USD'), ('abc', 'USD'), ('1e20', 'USD')):
            with self.subTest(value=value), self.assertRaises(Problem):
                billing.minor(value, currency)


class Flow(unittest.TestCase):
    setUp, tearDown, request = core_tests.API.setUp, core_tests.API.tearDown, core_tests.API.request
    setup_admin, login = core_tests.API.setup_admin, core_tests.API.login
    package, seed_account = core_tests.API.package, core_tests.API.seed_account

    def test_invoice_payment_and_customer_view(self):
        self.setup_admin()
        package = self.package()
        account = self.seed_account('dax', 1, package)
        self.seed_account('other', 1, package)
        api = lambda body: self.request('/api/billing', body)
        self.assertEqual(api({'action': 'settings', 'settings': {'business': 'Alma Hosting', 'currency': 'UGX', 'tax_percent': '18',
                                                                  'due_days': 7, 'instructions': 'Mobile money 0700 000000'}})['status'], 200)
        self.assertEqual(api({'action': 'price', 'package_id': package, 'amount': '50000', 'period': 'monthly'})['status'], 200)
        self.assertEqual(api({'action': 'generate', 'period': '2026-12'})['body']['message'], 'Created 2 invoices.')
        self.assertIn('already', api({'action': 'generate', 'period': '2026-12'})['body']['message'])
        listing = self.request('/api/billing')['body']
        invoice = next(item for item in listing['invoices'] if item['account'] == 'dax')
        self.assertEqual((invoice['subtotal'], invoice['tax'], invoice['total']), (50000, 9000, 59000))
        self.assertEqual(api({'action': 'pay', 'invoice_id': invoice['id'], 'amount': '30000', 'method': 'mobile money', 'reference': 'MM123'})['status'], 200)
        self.assertIn('paid', api({'action': 'pay', 'invoice_id': invoice['id'], 'amount': '29000', 'method': 'cash'})['body']['message'])
        self.assertEqual(api({'action': 'pay', 'invoice_id': invoice['id'], 'amount': '1', 'method': 'cash'})['status'], 409)
        self.assertEqual(api({'action': 'cancel', 'invoice_id': invoice['id']})['status'], 409)
        self.assertEqual(api({'action': 'charge', 'account_id': account, 'description': 'Domain renewal', 'amount': '40000'})['status'], 200)
        # The customer sees only their own invoices and cannot change anything.
        self.cookie = ''
        self.login('dax')
        mine = self.request('/api/billing')['body']
        self.assertEqual(mine['role'], 'customer')
        self.assertEqual({item['account'] for item in mine['invoices']}, {'dax'})
        self.assertEqual(len(mine['invoices']), 2)
        self.assertEqual(mine['sellers'][str(1)]['business'] if '1' in mine['sellers'] else mine['sellers'][1]['business'], 'Alma Hosting')
        self.assertEqual(self.request('/api/billing', {'action': 'cancel', 'invoice_id': invoice['id']})['status'], 403)

    def test_reseller_cannot_touch_admin_invoices_and_automatic_invoicing(self):
        self.setup_admin()
        package = self.package()
        self.seed_account('dax', 1, package)
        self.request('/api/billing', {'action': 'settings', 'settings': {'currency': 'USD', 'auto_invoice': True}})
        self.request('/api/billing', {'action': 'price', 'package_id': package, 'amount': '9.99', 'period': 'monthly'})
        with c.connect() as db:
            billing.automatic(db, time.time())
            billing.automatic(db, time.time())
        invoices = self.request('/api/billing')['body']['invoices']
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices[0]['total'], 999)
        self.assertEqual(self.request('/api/resellers', {'username': 'seller', 'password': 'correct horse battery', 'max_accounts': 2})['status'], 200)
        self.cookie = ''
        self.login('seller')
        self.assertEqual(self.request('/api/billing')['body']['invoices'], [])
        self.assertEqual(self.request('/api/billing', {'action': 'cancel', 'invoice_id': invoices[0]['id']})['status'], 404)


if __name__ == '__main__':
    unittest.main()
