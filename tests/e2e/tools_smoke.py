#!/usr/bin/env python3
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Chromium smoke test for the alpha.33 tools: every new page loads without errors.

The panel runs for real (HTTPS, WSGI, SQLite, frontend). Only the root agent is
replaced by canned responses, so this checks the interface, routing and API
wiring, not Linux services. Usage: CHROMIUM_PATH=/path/to/chrome python3 tests/e2e/tools_smoke.py [screenshot-dir]
"""
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from wsgiref.simple_server import WSGIRequestHandler, make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from playwright.sync_api import sync_playwright  # noqa: E402
from backend import core as c  # noqa: E402
from backend.app import application  # noqa: E402

NOW = int(time.time())
ROWS = [{'time': '2026-12-16T10:00:00+00:00', 'client': '198.51.100.7', 'method': 'GET', 'path': '/', 'status': 200,
         'bytes': 5120, 'referrer': 'https://search.example.net/', 'agent': 'Mozilla/5.0 Firefox/120.0', 'user': '-'}]
MAIL = {'available': True, 'filters_available': True, 'spam_available': False, 'spam_filter': False, 'hostname': 'mail.example.com',
        'website_domains': ['shop.example.com'], 'domains': ['shop.example.com'], 'defaults': {}, 'mailboxes': ['me@shop.example.com'],
        'forwarders': [], 'global_filters': [], 'filters': {}, 'autoresponders': {}, 'policy_available': True, 'greylisting': False,
        'lists': [{'address': 'team@shop.example.com', 'mode': 'discussion', 'members': ['me@shop.example.com'], 'posters': [], 'description': 'Staff'}],
        'hold': {}}


def fake_rpc(operation, **args):
    answers = {
        'account.stats': {'disk_bytes': 1048576, 'domains': 1, 'primary_domain': 'shop.example.com'},
        'logs.visitors': {'domain': 'shop.example.com', 'visitors': ROWS, 'scanned': 1},
        'logs.errors': {'domain': 'shop.example.com', 'errors': [{'time': '2026/12/16 10:00:00', 'level': 'error', 'message': 'open() failed', 'client': '198.51.100.7', 'request': 'GET /x HTTP/1.1'}]},
        'logs.statistics': {'domain': 'shop.example.com', 'days': [{'day': f'2026-12-{d:02d}', 'hits': d * 10, 'pages': d * 4, 'bytes': d * 9000, 'visitors': d} for d in range(3, 17)],
                            'top_pages': [['/', 40]], 'top_referrers': [['search.example.net', 3]], 'statuses': {'2xx': 50}, 'browsers': [['Firefox', 20]]},
        'logs.files': {'domain': 'shop.example.com', 'files': [{'file': 'dax--shop.example.com.log', 'generation': 0, 'compressed': False, 'bytes': 2048, 'modified': NOW, 'kind': 'access'}]},
        'logs.bandwidth': {'sites': [{'domain': 'shop.example.com', 'days': [{'day': '2026-12-16', 'bytes': 900000}], 'total': 900000}], 'month': '2026-12', 'month_total': 900000, 'retention_days': 14},
        'resources.history': {'samples': [{'t': NOW - i * 300, 'cpu': i % 7, 'rss': 50_000_000 + i * 10000, 'procs': 3, 'disk': 1048576, 'inodes': 40} for i in range(30, 0, -1)],
                              'sampler': True, 'hours': 24, 'limits': [{'name': 'PHP workers per website pool', 'value': '2 concurrent processes', 'enforced': True}]},
        'remote_db.list': {'available': True, 'firewall': True, 'require_tls': False, 'hosts': ['203.0.113.0/24'], 'users': ['dax_app']},
        'git_vc': {'key': None, 'repositories': [{'name': 'site', 'url': 'git@github.com:owner/site.git', 'branch': 'main', 'path': 'app', 'private': True,
                   'deployed': None, 'branches': ['main'], 'commits': [{'commit': 'a' * 40, 'author': 'Dax', 'time': NOW, 'subject': 'First'}], 'releases': []}]},
        'ftp.list': {'available': True, 'port': 21, 'accounts': [{'login': 'dax_web', 'folder': 'site', 'write': True}], 'prefix': 'dax_'},
        'webdisk.get': {'available': True, 'enabled': False, 'username': None, 'folder': '', 'url': 'https://shop.example.com:2078/dax/'},
        'dns.tenant.get': {'active': True, 'editable': True, 'reason': ''},
        'domain.list': {'primary': 'shop.example.com', 'acme_available': False, 'sites': [{'name': 'shop.example.com', 'kind': 'site', 'root': '', 'certificate': {'state': 'none'}}]},
        'mail.rules': MAIL, 'mail.held': {'messages': [], 'hold': None}, 'mail.keys': {'keys': [], 'available': True},
        'ssh.list': {'available': True, 'port': 2223, 'listen': '0.0.0.0', 'username': 'ap_dax', 'keys': []},
        'leech.list': {'domain': 'shop.example.com', 'rules': [{'path': '/members', 'username': 'member', 'limit': 3, 'locked': None}]},
        'modsec.get': {'domain': 'shop.example.com', 'available': True, 'settings': {'mode': 'detect', 'disabled_rules': []},
                       'events': [{'time': 'now', 'client': '198.51.100.7', 'request': 'GET /?id=1', 'status': 403, 'messages': [{'rule': '942100', 'message': 'SQL Injection'}]}]},
        'process.list': {'processes': [{'pid': 4242, 'name': 'php-fpm', 'command': 'php-fpm: pool dax', 'cpu_lifetime_percent': 0.4, 'rss': 30_000_000}],
                         'process_count': 1, 'process_rss': 30_000_000},
        'malware.status': {'available': True, 'status': 'finished', 'started': NOW, 'weekly': False, 'findings': [{'path': 'x/eicar.php', 'signature': 'Eicar-Signature'}]},
    }
    if operation == 'files':
        if args['request'].get('action') == 'list':
            return []
        raise c.Problem('No such file.', 502)
    if operation in answers:
        return answers[operation]
    raise c.Problem(f'Unexpected agent operation {operation}', 502)


PAGES = ['visitors', 'errors', 'visitor-statistics', 'raw-access', 'bandwidth', 'resource-usage', 'backup-wizard', 'remote-database',
         'git-version-control', 'ftp-accounts', 'web-disk', 'dynamic-dns', 'site-publisher', 'website-builder', 'address-importer',
         'mailing-lists', 'greylisting', 'challenge-response', 'encryption', 'ssh-access', 'leech-protection', 'modsecurity',
         'malware-scanner', 'language', 'billing', 'processes', 'cron', 'branding', 'packages', 'accounts']


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def main():
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    failures = []
    with tempfile.TemporaryDirectory() as temp, patch.object(c, 'rpc', fake_rpc):
        c.STATE = Path(temp) / 'state'
        c.initialize()
        cert, key = Path(temp) / 'cert.pem', Path(temp) / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-keyout', str(key), '-out', str(cert),
                        '-subj', '/CN=localhost'], check=True, capture_output=True)
        server = make_server('127.0.0.1', 0, application, handler_class=Quiet)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        origin = f'https://localhost:{server.server_port}'
        os.environ['ALMA_ORIGIN'] = origin
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with c.connect() as db:
            db.execute("INSERT INTO users(username,password,role,created,enabled) VALUES('admin',?,'admin',?,1)", (c.password_hash('correct horse battery'), NOW))
            db.execute("INSERT INTO packages(name,max_domains) VALUES('Small',3)")
            db.execute("INSERT INTO users(username,password,role,owner_id,created,enabled) VALUES('dax',?,'user',1,?,1)", (c.password_hash('correct horse battery'), NOW))
            db.execute("INSERT INTO accounts(user_id,name,owner_id,package_id,state,created) VALUES(2,'dax',1,1,'active',?)", (NOW,))
            db.execute("INSERT INTO domains(account_id,name,state,created) VALUES(1,'shop.example.com','active',?)", (NOW,))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH', '/usr/bin/chromium'), headless=True, args=['--no-sandbox'])
            page = browser.new_context(ignore_https_errors=True, viewport={'width': 1440, 'height': 1000}).new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
            page.goto(origin)
            page.fill('input[name=username]', 'admin')
            page.fill('input[name=password]', 'correct horse battery')
            page.click('#login-form button[type=submit]')
            page.wait_for_selector('#shell:not([hidden])')
            page.select_option('#account-select', '1')
            dashboard = page.inner_text('#main')
            if 'Planned' in dashboard.split('Tools marked Planned')[0]:
                failures.append('dashboard still shows a Planned badge')
            for name in PAGES:
                errors.clear()
                page.goto(f'{origin}/#{name}')
                page.wait_for_timeout(250)
                for selector in ('#log-domain', '#modsec-domain', '#leech-domain', '#cr-mailbox', '#enc-mailbox'):
                    if page.query_selector(selector):
                        options = page.eval_on_selector(selector, 'e => [...e.options].map(o => o.value).filter(Boolean)')
                        if options:
                            page.select_option(selector, options[0])
                            page.wait_for_timeout(300)
                text = page.inner_text('#main')
                if 'Unable to load tool' in text or 'Page unavailable' in text:
                    failures.append(f'{name}: {text[:160]!r}')
                bad = [e for e in errors if 'favicon' not in e]
                if bad:
                    failures.append(f'{name}: browser error {bad[:2]}')
                if shots and name in ('visitor-statistics', 'website-builder', 'billing', 'resource-usage', 'backup-wizard', 'site-publisher', 'modsecurity'):
                    page.screenshot(path=str(shots / f'{name}.png'), full_page=True)
            # Website Builder: drag a block from the palette onto the canvas.
            page.goto(f'{origin}/#website-builder')
            page.wait_for_selector('#b-canvas .builder-block')
            before = page.locator('#b-canvas .builder-block').count()
            page.drag_and_drop('[data-add="image"]', '#b-canvas')
            after = page.locator('#b-canvas .builder-block').count()
            if after != before + 1:
                failures.append(f'builder drag-and-drop: {before} -> {after} blocks')
            # Change Language: the dashboard renders in French after switching.
            page.goto(f'{origin}/#language')
            page.wait_for_selector('#language-form')
            page.select_option('#language-form select[name=language]', 'fr')
            with page.expect_navigation():
                page.click('#language-form button[type=submit]')
            page.wait_for_selector('#shell:not([hidden])')
            page.goto(f'{origin}/#dashboard')
            page.wait_for_timeout(400)
            if 'Bases de données' not in page.inner_text('#main'):
                failures.append('French translation did not apply to the dashboard')
            elif shots:
                page.screenshot(path=str(shots / 'dashboard-fr.png'))
            browser.close()
    if failures:
        print('FAILED:\n' + '\n'.join(failures))
        sys.exit(1)
    print(f'OK: {len(PAGES)} tool pages, builder drag-and-drop and French translation')


if __name__ == '__main__':
    main()
