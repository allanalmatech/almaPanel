# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Billing: package prices, invoices and recorded payments.

The account's owner (the administrator or reseller who created it) bills it.
Owners set business details and a price per hosting package, create invoices
for a month by hand or automatically, and record payments received by bank
transfer, mobile money, card or cash. Customers see their own invoices. No
payment is taken online and no account is suspended automatically.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import re
import time

from backend import core as c

ZERO_DECIMAL = {'BIF', 'CLP', 'DJF', 'GNF', 'ISK', 'JPY', 'KMF', 'KRW', 'PYG', 'RWF', 'UGX', 'VND', 'VUV', 'XAF', 'XOF', 'XPF'}
METHODS = ('bank transfer', 'mobile money', 'card', 'cash', 'other')
MAX_AMOUNT = 10 ** 12


def setup_tables(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS billing_settings (
            owner_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            settings TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS billing_prices (
            owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            package_id INTEGER NOT NULL REFERENCES packages(id) ON DELETE CASCADE,
            amount INTEGER NOT NULL,
            period TEXT NOT NULL CHECK(period IN ('monthly', 'yearly')),
            PRIMARY KEY(owner_id, package_id)
        );
        CREATE TABLE IF NOT EXISTS billing_invoices (
            id INTEGER PRIMARY KEY,
            owner_id INTEGER NOT NULL REFERENCES users(id),
            account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            number TEXT NOT NULL UNIQUE,
            period TEXT,
            lines TEXT NOT NULL,
            subtotal INTEGER NOT NULL,
            tax INTEGER NOT NULL,
            total INTEGER NOT NULL,
            currency TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('unpaid', 'paid', 'cancelled')),
            created INTEGER NOT NULL,
            due INTEGER NOT NULL,
            paid_at INTEGER
        );
        CREATE UNIQUE INDEX IF NOT EXISTS billing_period ON billing_invoices(account_id, period) WHERE period IS NOT NULL AND status <> 'cancelled';
        CREATE TABLE IF NOT EXISTS billing_payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES billing_invoices(id) ON DELETE CASCADE,
            amount INTEGER NOT NULL,
            method TEXT NOT NULL,
            reference TEXT NOT NULL,
            paid_on INTEGER NOT NULL,
            recorded_by INTEGER NOT NULL REFERENCES users(id),
            created INTEGER NOT NULL
        );
    """)


DEFAULTS = {'business': '', 'address': '', 'instructions': '', 'currency': 'UGX', 'tax_label': '', 'tax_percent': '0',
            'due_days': 14, 'auto_invoice': False}


def exponent(currency):
    return 0 if currency in ZERO_DECIMAL else 2


def minor(value, currency):
    """Parse a decimal amount such as '25000' or '12.50' into minor units."""
    try:
        amount = Decimal(str(value).replace(',', '').strip())
    except InvalidOperation:
        raise c.Problem('Enter an amount such as 25000 or 12.50.') from None
    places = exponent(currency)
    if amount < 0 or amount != amount.quantize(Decimal(1).scaleb(-places)):
        raise c.Problem(f'Use a positive amount with at most {places} decimal places for {currency}.')
    result = int(amount.scaleb(places))
    if result > MAX_AMOUNT:
        raise c.Problem('The amount is too large.')
    return result


def settings_for(db, owner_id):
    row = db.execute('SELECT settings FROM billing_settings WHERE owner_id=?', (owner_id,)).fetchone()
    return {**DEFAULTS, **(json.loads(row[0]) if row else {})}


def clean_settings(body):
    value = {}
    for key, limit in (('business', 120), ('address', 400), ('instructions', 800), ('tax_label', 30)):
        text = body.get(key, '')
        if not isinstance(text, str) or len(text) > limit or any(ord(ch) < 32 and ch not in '\n\r\t' for ch in text):
            raise c.Problem(f'Enter at most {limit} characters for {key.replace("_", " ")}.')
        value[key] = text.strip()
    currency = body.get('currency', 'UGX')
    if not isinstance(currency, str) or not re.fullmatch(r'[A-Z]{3}', currency):
        raise c.Problem('Enter a three-letter currency code such as UGX, KES or USD.')
    value['currency'] = currency
    try:
        tax = Decimal(str(body.get('tax_percent', '0')))
    except InvalidOperation:
        raise c.Problem('Enter a tax rate from 0 to 50 percent.') from None
    if not 0 <= tax <= 50 or tax != tax.quantize(Decimal('0.01')):
        raise c.Problem('Enter a tax rate from 0 to 50 percent, with up to two decimals.')
    value['tax_percent'] = str(tax)
    due = body.get('due_days', 14)
    if type(due) is not int or not 0 <= due <= 90:
        raise c.Problem('Choose 0 to 90 days to pay.')
    value['due_days'] = due
    if type(body.get('auto_invoice', False)) is not bool:
        raise c.Problem('Choose whether invoices are created automatically.')
    value['auto_invoice'] = body.get('auto_invoice', False)
    return value


def next_number(db, owner_id, now):
    year = time.strftime('%Y', time.gmtime(now))
    count = db.execute("SELECT count(*) FROM billing_invoices WHERE owner_id=? AND number LIKE ?",
                       (owner_id, f'INV-{owner_id}-{year}-%')).fetchone()[0]
    return f'INV-{owner_id}-{year}-{count + 1:05d}'


def create_invoice(db, owner_id, account, lines, period, now):
    settings = settings_for(db, owner_id)
    subtotal = sum(line['amount'] for line in lines)
    tax = int((Decimal(subtotal) * Decimal(settings['tax_percent']) / 100).quantize(Decimal(1), ROUND_HALF_UP))
    number = next_number(db, owner_id, now)
    db.execute("""INSERT INTO billing_invoices(owner_id,account_id,number,period,lines,subtotal,tax,total,currency,status,created,due)
                  VALUES(?,?,?,?,?,?,?,?,?,'unpaid',?,?)""",
               (owner_id, account['id'], number, period, json.dumps(lines), subtotal, tax, subtotal + tax,
                settings['currency'], now, now + settings['due_days'] * 86400))
    return number


def period_invoices(db, owner_id, period, now):
    """Invoices for every priced account of one owner that has none for the period."""
    if not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])', period or ''):
        raise c.Problem('Choose a month such as 2026-12.')
    settings = settings_for(db, owner_id)
    created = []
    rows = db.execute("""SELECT a.id, a.name, a.created, p.name AS package, b.amount, b.period AS cycle FROM accounts a
                         JOIN packages p ON p.id=a.package_id JOIN billing_prices b ON b.package_id=a.package_id AND b.owner_id=?
                         WHERE a.owner_id=? AND a.state IN ('active','suspended')""", (owner_id, owner_id)).fetchall()
    for row in rows:
        if row['cycle'] == 'yearly':
            month = time.strftime('%m', time.gmtime(row['created']))
            if period[5:] != month:
                continue
        if db.execute("SELECT 1 FROM billing_invoices WHERE account_id=? AND period=? AND status<>'cancelled'",
                      (row['id'], period)).fetchone():
            continue
        label = 'year' if row['cycle'] == 'yearly' else 'month'
        lines = [{'description': f"Hosting package {row['package']} ({row['name']}) for the {label} starting {period}",
                  'amount': row['amount']}]
        created.append(create_invoice(db, owner_id, row, lines, period, now))
    return created, settings


def automatic(db, now=None):
    """Called by the worker every minute: create this month's invoices for owners who opted in."""
    now = int(now or time.time())
    period = time.strftime('%Y-%m', time.gmtime(now))
    owners = [row[0] for row in db.execute('SELECT owner_id, settings FROM billing_settings').fetchall()
              if json.loads(row[1]).get('auto_invoice')]
    for owner in owners:
        period_invoices(db, owner, period, now)


def invoice_view(db, row, with_payments=True):
    item = dict(row)
    item['lines'] = json.loads(item['lines'])
    item['exponent'] = exponent(item['currency'])
    if with_payments:
        item['payments'] = [dict(p) for p in db.execute(
            'SELECT amount,method,reference,paid_on FROM billing_payments WHERE invoice_id=? ORDER BY id', (row['id'],))]
        item['paid'] = sum(p['amount'] for p in item['payments'])
    item['overdue'] = item['status'] == 'unpaid' and item['due'] < time.time()
    return item


def owned_invoice(db, user, invoice_id):
    row = db.execute('SELECT i.*, a.name AS account FROM billing_invoices i JOIN accounts a ON a.id=i.account_id WHERE i.id=?',
                     (invoice_id,)).fetchone()
    if not row or (user['role'] != 'admin' and row['owner_id'] != user['id']):
        raise c.Problem('Invoice not found.', 404)
    return row


def handle(db, user, method, body, ip):
    now = int(time.time())
    manager = user['role'] in ('admin', 'reseller')
    if method == 'GET':
        if not manager:
            rows = db.execute("""SELECT i.*, a.name AS account FROM billing_invoices i JOIN accounts a ON a.id=i.account_id
                                 WHERE a.user_id=? AND i.status<>'cancelled' ORDER BY i.id DESC LIMIT 200""", (user['id'],)).fetchall()
            sellers = {row['owner_id'] for row in rows}
            return {'role': 'customer', 'invoices': [invoice_view(db, row) for row in rows],
                    'sellers': {owner: settings_for(db, owner) for owner in sellers}}
        scope = '1=1' if user['role'] == 'admin' else 'i.owner_id=?'
        params = () if user['role'] == 'admin' else (user['id'],)
        rows = db.execute(f"""SELECT i.*, a.name AS account FROM billing_invoices i JOIN accounts a ON a.id=i.account_id
                              WHERE {scope} ORDER BY i.id DESC LIMIT 300""", params).fetchall()
        packages = db.execute('SELECT id,name FROM packages WHERE owner_id IS NULL OR owner_id=?', (user['id'],)).fetchall()
        prices = {row['package_id']: dict(row) for row in db.execute('SELECT * FROM billing_prices WHERE owner_id=?', (user['id'],))}
        accounts = db.execute("SELECT id,name FROM accounts WHERE owner_id=? ORDER BY name", (user['id'],)).fetchall()
        settings = settings_for(db, user['id'])
        return {'role': 'manager', 'settings': settings, 'exponent': exponent(settings['currency']),
                'invoices': [invoice_view(db, row) for row in rows],
                'sellers': {owner: settings_for(db, owner) for owner in {row['owner_id'] for row in rows}},
                'packages': [{'id': row['id'], 'name': row['name'], 'price': prices.get(row['id'])} for row in packages],
                'accounts': [dict(row) for row in accounts]}
    if not manager:
        raise c.Problem('Only administrators and resellers manage billing.', 403)
    action = body.get('action')
    if action == 'settings':
        value = clean_settings(body.get('settings') or {})
        db.execute('INSERT INTO billing_settings VALUES(?,?) ON CONFLICT(owner_id) DO UPDATE SET settings=excluded.settings',
                   (user['id'], json.dumps(value)))
        c.audit(db, user['id'], 'billing.settings', user['id'], ip)
        return {'message': 'Billing details saved.'}
    settings = settings_for(db, user['id'])
    if action == 'price':
        package = db.execute('SELECT id FROM packages WHERE id=? AND (owner_id IS NULL OR owner_id=?)',
                             (body.get('package_id'), user['id'])).fetchone()
        if not package:
            raise c.Problem('Package not found.', 404)
        if body.get('amount') in (None, ''):
            db.execute('DELETE FROM billing_prices WHERE owner_id=? AND package_id=?', (user['id'], package['id']))
            return {'message': 'Price removed.'}
        period = body.get('period')
        if period not in ('monthly', 'yearly'):
            raise c.Problem('Choose monthly or yearly billing.')
        db.execute('''INSERT INTO billing_prices VALUES(?,?,?,?) ON CONFLICT(owner_id,package_id)
                      DO UPDATE SET amount=excluded.amount, period=excluded.period''',
                   (user['id'], package['id'], minor(body.get('amount'), settings['currency']), period))
        c.audit(db, user['id'], 'billing.price', package['id'], ip)
        return {'message': 'Price saved.'}
    if action == 'generate':
        db.execute('BEGIN IMMEDIATE')
        created, _ = period_invoices(db, user['id'], body.get('period'), now)
        c.audit(db, user['id'], 'billing.generate', body.get('period'), ip)
        return {'message': f'Created {len(created)} invoices.' if created else 'Every priced account already has an invoice for that month.'}
    if action == 'charge':
        account = db.execute('SELECT * FROM accounts WHERE id=? AND owner_id=?', (body.get('account_id'), user['id'])).fetchone()
        if not account:
            raise c.Problem('Account not found.', 404)
        description = body.get('description')
        if not isinstance(description, str) or not 1 <= len(description.strip()) <= 200:
            raise c.Problem('Describe the charge in 1–200 characters.')
        amount = minor(body.get('amount'), settings['currency'])
        if not amount:
            raise c.Problem('Enter an amount above zero.')
        db.execute('BEGIN IMMEDIATE')
        number = create_invoice(db, user['id'], account, [{'description': description.strip(), 'amount': amount}], None, now)
        c.audit(db, user['id'], 'billing.charge', number, ip)
        return {'message': f'Invoice {number} created.'}
    invoice = owned_invoice(db, user, body.get('invoice_id'))
    if action == 'cancel':
        if invoice['status'] != 'unpaid' or db.execute('SELECT 1 FROM billing_payments WHERE invoice_id=?', (invoice['id'],)).fetchone():
            raise c.Problem('Only unpaid invoices without payments can be cancelled.', 409)
        db.execute("UPDATE billing_invoices SET status='cancelled' WHERE id=?", (invoice['id'],))
        c.audit(db, user['id'], 'billing.cancel', invoice['number'], ip)
        return {'message': f"Invoice {invoice['number']} cancelled."}
    if action == 'pay':
        if invoice['status'] != 'unpaid':
            raise c.Problem('This invoice is not open for payments.', 409)
        amount = minor(body.get('amount'), invoice['currency'])
        method_name = body.get('method')
        reference = body.get('reference', '')
        if not amount or method_name not in METHODS:
            raise c.Problem('Enter the amount received and how it was paid.')
        if not isinstance(reference, str) or len(reference) > 120:
            raise c.Problem('Use up to 120 characters for the payment reference.')
        paid_on = body.get('paid_on') or now
        if type(paid_on) is not int or not 0 < paid_on <= now + 86400:
            raise c.Problem('Choose the payment date.')
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT INTO billing_payments(invoice_id,amount,method,reference,paid_on,recorded_by,created) VALUES(?,?,?,?,?,?,?)',
                   (invoice['id'], amount, method_name, reference.strip(), paid_on, user['id'], now))
        paid = db.execute('SELECT sum(amount) FROM billing_payments WHERE invoice_id=?', (invoice['id'],)).fetchone()[0]
        if paid >= invoice['total']:
            db.execute("UPDATE billing_invoices SET status='paid', paid_at=? WHERE id=?", (paid_on, invoice['id']))
        c.audit(db, user['id'], 'billing.payment', invoice['number'], ip)
        return {'message': 'Payment recorded.' + (' The invoice is paid.' if paid >= invoice['total'] else '')}
    raise c.Problem('Choose a supported billing action.')
