# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Reseller branding: panel name, accent colour, logo and support contact.

A reseller's branding is shown to that reseller and to the customers whose
accounts they own. Administrators set the server-wide branding that everyone
else sees. Logos are PNG, JPEG or WebP up to 100 KB, identified by their file
signature; SVG is refused because it can carry scripts.
"""
import base64
import re
import time

from backend import core as c

MAX_LOGO = 100 * 1024
SIGNATURES = ((b'\x89PNG\r\n\x1a\n', 'image/png'), (b'\xff\xd8\xff', 'image/jpeg'))


def setup_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS branding (
        owner_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        scope TEXT NOT NULL CHECK(scope IN ('server', 'reseller')),
        panel_name TEXT NOT NULL,
        color TEXT NOT NULL,
        support_email TEXT NOT NULL,
        support_url TEXT NOT NULL,
        logo BLOB,
        logo_type TEXT,
        updated INTEGER NOT NULL
    )""")


def logo_type(data):
    for signature, kind in SIGNATURES:
        if data.startswith(signature):
            return kind
    if len(data) > 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    return None


def owner_for(db, user):
    """The branding row that applies to this user, or None for the built-in look."""
    candidates = []
    if user['role'] == 'reseller':
        candidates.append(user['id'])
    elif user['role'] == 'user':
        row = db.execute('''SELECT u.id, u.role FROM accounts a JOIN users u ON u.id=a.owner_id WHERE a.user_id=?''',
                         (user['id'],)).fetchone()
        if row and row['role'] == 'reseller':
            candidates.append(row['id'])
    for owner in candidates:
        if db.execute('SELECT 1 FROM branding WHERE owner_id=?', (owner,)).fetchone():
            return owner
    row = db.execute("SELECT owner_id FROM branding WHERE scope='server' ORDER BY updated DESC LIMIT 1").fetchone()
    return row['owner_id'] if row else None


def public(row):
    return {'panel_name': row['panel_name'], 'color': row['color'], 'support_email': row['support_email'],
            'support_url': row['support_url'], 'scope': row['scope'],
            'logo_url': f"/api/branding/logo/{row['owner_id']}?v={row['updated']}" if row['logo'] else None}


def handle(db, user, method, body, ip):
    if method == 'GET':
        owner = owner_for(db, user)
        row = db.execute('SELECT * FROM branding WHERE owner_id=?', (owner,)).fetchone() if owner else None
        result = {'active': public(row) if row else None}
        if user['role'] in ('admin', 'reseller'):
            mine = db.execute('SELECT * FROM branding WHERE owner_id=?', (user['id'],)).fetchone()
            result['mine'] = public(mine) if mine else None
        return result
    if user['role'] not in ('admin', 'reseller'):
        raise c.Problem('Only administrators and resellers set branding.', 403)
    if body.get('action') == 'reset':
        db.execute('DELETE FROM branding WHERE owner_id=?', (user['id'],))
        c.audit(db, user['id'], 'branding.reset', user['id'], ip)
        return {'message': 'Branding removed. The built-in look is shown again.'}
    name = body.get('panel_name', '')
    color = body.get('color', '')
    email = body.get('support_email', '')
    url = body.get('support_url', '')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40 or any(ord(ch) < 32 for ch in name):
        raise c.Problem('Use a panel name of 1–40 characters.')
    if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
        raise c.Problem('Choose an accent colour.')
    if not isinstance(email, str) or (email and not re.fullmatch(r'[^@\s]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,}', email)):
        raise c.Problem('Enter a valid support email or leave it empty.')
    if not isinstance(url, str) or (url and not re.fullmatch(r'https://[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?(?:/[^\s<>"]{0,300})?', url)):
        raise c.Problem('Enter a support link starting with https:// or leave it empty.')
    current = db.execute('SELECT logo, logo_type FROM branding WHERE owner_id=?', (user['id'],)).fetchone()
    logo, kind = (current['logo'], current['logo_type']) if current else (None, None)
    if body.get('remove_logo') is True:
        logo, kind = None, None
    elif body.get('logo') is not None:
        try:
            data = base64.b64decode(body['logo'], validate=True)
        except (ValueError, TypeError):
            raise c.Problem('The logo could not be read.') from None
        kind = logo_type(data)
        if not kind or len(data) > MAX_LOGO:
            raise c.Problem('Use a PNG, JPEG or WebP logo of up to 100 KB.')
        logo = data
    scope = 'server' if user['role'] == 'admin' else 'reseller'
    db.execute('''INSERT INTO branding VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(owner_id) DO UPDATE SET
                  scope=excluded.scope, panel_name=excluded.panel_name, color=excluded.color, support_email=excluded.support_email,
                  support_url=excluded.support_url, logo=excluded.logo, logo_type=excluded.logo_type, updated=excluded.updated''',
               (user['id'], scope, name.strip(), color.lower(), email, url, logo, kind, int(time.time())))
    c.audit(db, user['id'], 'branding.save', user['id'], ip)
    return {'message': 'Branding saved. Reload the page to see it everywhere.'}


def logo(db, user, owner_id, headers):
    allowed = owner_for(db, user)
    if user['role'] in ('admin', 'reseller') and owner_id == user['id']:
        allowed = owner_id
    row = db.execute('SELECT logo, logo_type FROM branding WHERE owner_id=?', (owner_id,)).fetchone()
    if owner_id != allowed or not row or not row['logo']:
        raise c.Problem('Logo not found.', 404)
    headers[0] = ('Content-Type', row['logo_type'])
    headers[1] = ('Cache-Control', 'private, max-age=300')
    return bytes(row['logo'])
