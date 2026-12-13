#!/usr/bin/env python3
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Real Chromium + HTTPS + WSGI + SQLite test. No Linux service simulation.
Requires playwright and Chromium. Screenshots are temporary QA output only.
"""
import io
import os
import json
import re
import time
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch
import wave
import zipfile
import zlib
import struct
from wsgiref.simple_server import make_server,WSGIRequestHandler
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from playwright.sync_api import sync_playwright
from agent.files import operate
from agent.file_tools import NOFOLLOW_DIR
from backend import core as c
from backend.app import application
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
with tempfile.TemporaryDirectory() as temp:
    c.STATE=Path(temp)/'state';c.initialize()
    cert=Path(temp)/'cert.pem';key=Path(temp)/'key.pem'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-keyout',str(key),'-out',str(cert),'-subj','/CN=localhost'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    server=make_server('127.0.0.1',0,application,handler_class=Quiet)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
    server.socket=ctx.wrap_socket(server.socket,server_side=True)
    origin=f'https://localhost:{server.server_port}'
    os.environ['ALMA_ORIGIN']=origin
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
            context=browser.new_context(ignore_https_errors=True,viewport={'width':1440,'height':1000})
            # Record whether a File Manager or editor tab ever shows the sign-in form or panel sidebar.
            context.add_init_script('''
                window.__flashes = [];
                const watch = () => {
                    if (/^#(filemanager|editor)/.test(location.hash)) {
                        for (const [id, label] of [['auth', 'sign-in'], ['sidebar', 'sidebar']]) {
                            const element = document.getElementById(id);
                            if (element?.checkVisibility() && !window.__flashes.includes(label)) window.__flashes.push(label);
                        }
                    }
                };
                // Timers keep running in background tabs, where animation frames pause.
                const timer = setInterval(watch, 10);
                setTimeout(() => clearInterval(timer), 15000);
            ''')

            def slow_session_check(route):
                # Simulate a remote server (for example an SSH tunnel) so a start-up flash would be painted.
                if re.search(r'#(filemanager|editor)', route.request.frame.url):
                    time.sleep(0.6)
                route.continue_()

            context.route('**/api/me', slow_session_check)
            page=context.new_page();errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(origin)
            page.get_by_role('button',name='First installation? Set up administrator').click()
            password=secrets.token_urlsafe(24)
            page.locator('#login-form input[name=username]').fill('browseradmin')
            page.locator('#login-form input[name=password]').fill(password)
            page.locator('#login-form input[name=token]').fill((c.STATE/'setup-token').read_text())
            page.get_by_role('button',name='Create administrator',exact=True).click()
            page.get_by_role('button',name='Sign in',exact=True).wait_for()
            page.get_by_role('button',name='Sign in',exact=True).click()
            page.locator('#dashboard-title').filter(has_text='browseradmin').wait_for()

            def open_tool(href):
                # Secondary tools live in dashboard groups rather than the short sidebar.
                page.locator('#nav a[href="#dashboard"]').click()
                page.locator(f'.tool[href="#{href}"]').click()

            def qa_shot(name):
                if os.environ.get('ALMA_QA_DIR'):
                    page.screenshot(path=str(Path(os.environ['ALMA_QA_DIR']) / f'{name}.png'))

            def sidebar_links():
                return page.locator('#nav a').evaluate_all('links => links.map(a => a.textContent.trim())')

            assert sidebar_links() == ['Dashboard', 'Hosting Accounts', 'File Manager', 'Domains', 'Preferences']
            open_tool('packages')
            page.locator('#package-form input[name=name]').fill('Browser package')
            page.locator('#package-form input[name=max_domains]').fill('3')
            page.get_by_role('button',name='Create package',exact=True).click()
            page.get_by_role('cell',name='Browser package',exact=True).wait_for()
            with c.connect() as db:
                actor = db.execute("SELECT id FROM users WHERE username='browseradmin'").fetchone()[0]
                package = db.execute("SELECT id FROM packages WHERE name='Browser package'").fetchone()[0]
                db.execute("""INSERT INTO accounts(user_id,name,owner_id,package_id,state,created)
                              VALUES(?, 'browserhost', ?, ?, 'active', 0)""", (actor, actor, package))
                user = db.execute("""INSERT INTO users(username,password,role,owner_id,enabled,created)
                    VALUES('retryhost',?,'user',?,0,0)""", (c.password_hash(password), actor)).lastrowid
                failed = db.execute("""INSERT INTO accounts(user_id,name,owner_id,package_id,state,created)
                    VALUES(?,'retryhost',?,?,'failed',0)""", (user, actor, package)).lastrowid
                db.execute("""INSERT INTO jobs(actor_id,account_id,operation,payload,state,created)
                    VALUES(?,?,'account.create','{}','failed',0)""", (actor, failed))
            def browser_mail(route):
                if route.request.method == 'GET':
                    route.fulfill(json={'available': True, 'hostname': 'mail.example.com', 'listen': 'loopback',
                                        'domains': ['example.com'], 'mailboxes': [], 'forwarders': []})
                else:
                    body = route.request.post_data_json
                    assert body['action'] == 'create' and body['address'] == 'hello@example.com'
                    assert body['quota_mib'] == 32
                    route.fulfill(json={'message': 'Mail configuration saved.'})
            page.route('**/api/accounts/*/mail', browser_mail)
            page.reload()
            page.get_by_role('link', name='Hosting Accounts', exact=True).click()
            page.get_by_role('row').filter(has_text='retryhost').get_by_role('button', name='Retry setup').click()
            page.get_by_role('button', name='Confirm', exact=True).click()
            page.get_by_role('heading', name='Operation history').wait_for()
            page.get_by_role('cell', name='queued', exact=True).wait_for()
            with c.connect() as db:
                queued = db.execute('SELECT payload FROM jobs WHERE account_id=? AND state=\'queued\'', (failed,)).fetchone()
                assert json.loads(queued['payload']) == {'name': 'retryhost', 'retry': True}
            open_tool('mail')
            page.get_by_role('heading',name='Email Accounts').wait_for()
            page.get_by_text('Mail listeners accept only local connections.',exact=False).wait_for()
            page.locator('#mail-create [name=local]').fill('hello')
            page.locator('#mail-create [name=password]').fill(password)
            page.locator('#mail-create [name=quota_mib]').fill('32')
            page.get_by_role('button',name='Create mailbox',exact=True).click()
            page.get_by_text('Mail configuration saved.',exact=True).wait_for()
            # Databases: separate databases and users, privileges, wizard (stateful API stand-in).
            sql_state = {'databases': [], 'users': [], 'calls': []}
            all_privileges = ['ALTER', 'ALTER ROUTINE', 'CREATE', 'CREATE ROUTINE', 'CREATE TEMPORARY TABLES', 'CREATE VIEW',
                              'DELETE', 'DROP', 'EVENT', 'EXECUTE', 'INDEX', 'INSERT', 'LOCK TABLES', 'REFERENCES', 'SELECT',
                              'SHOW VIEW', 'TRIGGER', 'UPDATE']

            def sql_listing():
                return {'engines': ['mariadb'], 'limit': 10, 'user_limit': 20, 'prefix': 'browserhost_', 'phpmyadmin': True,
                        'privileges': all_privileges, 'postgresql_shared': False,
                        'databases': [{**item, 'users': [{'user': user['user'], 'privileges': user['grants'][item['label']]}
                                                         for user in sql_state['users'] if item['label'] in user['grants']]}
                                      for item in sql_state['databases']],
                        'users': [{'user': user['user'], 'engine': 'mariadb', 'legacy': False, 'databases': sorted(user['grants'])}
                                  for user in sql_state['users']]}

            def browser_databases(route):
                if route.request.method == 'GET':
                    route.fulfill(json=sql_listing())
                    return
                body = route.request.post_data_json
                sql_state['calls'].append(body)
                action = body['action']
                if action == 'create':
                    item = {'label': body['label'], 'engine': 'mariadb', 'database': 'browserhost_' + body['label'], 'legacy': False,
                            'bytes': 16384, 'host': 'localhost', 'database_port': 3306}
                    sql_state['databases'].append(item)
                    route.fulfill(json={**item, 'message': f'Database {item["database"]} created.'})
                elif action == 'user_create':
                    assert len(body['password']) == 24 or body['password'] == ''
                    user = {'user': 'browserhost_' + body['username'], 'grants': {}}
                    sql_state['users'].append(user)
                    route.fulfill(json={'user': user['user'], 'engine': 'mariadb', 'password': body['password'] or 'generated-password-0000',
                                        'message': f'User {user["user"]} created.'})
                elif action == 'grant':
                    user = next(item for item in sql_state['users'] if item['user'] == body['user'])
                    user['grants'][body['label']] = body['privileges']
                    route.fulfill(json={'message': f'{body["user"]} now has {", ".join(body["privileges"])} on browserhost_{body["label"]}.'})
                elif action == 'check':
                    route.fulfill(json={'results': [{'table': 'orders', 'type': 'status', 'message': 'OK'}], 'message': 'Checked 1 tables.'})
                elif action == 'phpmyadmin':
                    route.fulfill(json={'port': 8444, 'path': '/almapanel-signon.php?token=' + 'b' * 64, 'databases': 1})
                elif action == 'user_password':
                    route.fulfill(json={'user': body['user'], 'password': body['password'], 'message': f'Password changed for {body["user"]}.'})
                else:
                    route.fulfill(status=400, json={'error': 'Unexpected action ' + action})
            page.route('**/api/accounts/*/databases', browser_databases)
            open_tool('databases')
            page.get_by_role('heading', name='Create new database').wait_for()
            page.locator('#database-form [name=label]').fill('shop')
            page.get_by_role('button', name='Create database', exact=True).click()
            page.get_by_text('Database browserhost_shop created.', exact=True).wait_for()
            page.get_by_role('cell', name='browserhost_shop').wait_for()
            page.locator('#user-form [name=username]').fill('admin')
            page.locator('#new-user-generate').click()
            assert len(page.locator('#new-user-password').input_value()) == 24
            assert page.locator('#new-user-strength-label').inner_text() in ('Strong', 'Very strong')
            page.get_by_role('button', name='Create user', exact=True).click()
            page.get_by_text('User browserhost_admin created.', exact=True).wait_for()
            assert len(page.locator('#database-secret').input_value()) == 24
            page.locator('#database-done').click()
            page.get_by_role('heading', name='Add user to database').wait_for()
            page.locator('#grant-form').get_by_role('button', name='Add', exact=True).click()
            page.get_by_role('heading', name='Manage user privileges').wait_for()
            assert page.locator('#privilege-form [name=all]').is_checked()
            page.locator('#privilege-form [name=all]').uncheck()
            for name in ('SELECT', 'INSERT', 'UPDATE'):
                page.locator(f'#privilege-form [name=privilege][value="{name}"]').check()
            if os.environ.get('ALMA_QA_DIR'):
                qa_shot('database-privileges')
            page.get_by_role('button', name='Make changes', exact=True).click()
            page.get_by_text('browserhost_admin now has INSERT, SELECT, UPDATE on browserhost_shop.', exact=True).wait_for()
            assert sql_state['calls'][-1] == {'action': 'grant', 'label': 'shop', 'user': 'browserhost_admin',
                                              'privileges': ['INSERT', 'SELECT', 'UPDATE']}
            page.locator('.privileged').filter(has_text='browserhost_admin').wait_for()
            page.locator('#check-form').get_by_role('button', name='Check database').click()
            page.get_by_role('cell', name='orders').wait_for()
            page.get_by_role('row').filter(has_text='browserhost_admin').get_by_role('button', name='Change password').click()
            page.locator('#change-password').fill('BrowserPassword-1234567')
            page.locator('#user-password-form [name=password_again]').fill('BrowserPassword-1234567')
            page.get_by_role('button', name='Change password', exact=True).last.click()
            page.get_by_text('Password changed for browserhost_admin.', exact=True).wait_for()
            if os.environ.get('ALMA_QA_DIR'):
                qa_shot('databases')
            # phpMyAdmin opens in a new tab at the one-time sign-in link on its own port.
            page.context.route('https://localhost:8444/**', lambda route: route.fulfill(
                status=200, content_type='text/html', body='<title>phpMyAdmin</title><h1>phpMyAdmin stand-in</h1>'))
            with page.expect_popup() as popup_info:
                page.locator('#db-phpmyadmin').click()
            popup = popup_info.value
            popup.wait_for_url('https://localhost:8444/almapanel-signon.php?token=' + 'b' * 64)
            assert popup.evaluate('window.opener') is None
            popup.close()
            open_tool('phpmyadmin')
            page.get_by_role('button', name='Open phpMyAdmin').wait_for()
            page.context.unroute('https://localhost:8444/**')
            open_tool('database-wizard')
            page.get_by_role('heading', name='Step 1: Create a database').wait_for()
            page.locator('#wizard-db [name=label]').fill('blog')
            page.get_by_role('button', name='Next step').click()
            page.get_by_role('heading', name='Step 2: Create a database user').wait_for()
            page.locator('#wizard-user [name=username]').fill('blog')
            page.get_by_role('button', name='Create user').click()
            page.get_by_role('heading', name='Step 3: Add user to the database').wait_for()
            page.get_by_role('button', name='Make changes', exact=True).click()
            page.get_by_role('heading', name='Step 4: Complete').wait_for()
            assert page.locator('#wizard-secret').input_value() == 'generated-password-0000'
            assert sql_state['calls'][-1]['privileges'] == ['ALL PRIVILEGES']
            page.unroute('**/api/accounts/*/databases')
            website = Path(temp) / 'website'
            private = Path(temp) / 'private'
            website.mkdir()
            (private / 'backups').mkdir(parents=True)
            (private / 'trash').mkdir()
            (website / 'page.html').write_text('Back up this page.')

            other_operations = c.rpc

            def local_files(operation, **args):
                if args.get('name') != 'browserhost' or operation not in ('files', 'account.stats'):
                    return other_operations(operation, **args)
                if operation == 'account.stats':
                    return {'disk_bytes': sum(item.stat().st_size for item in website.rglob('*') if item.is_file()),
                            'domains': 2, 'databases': 1, 'mailboxes': 3}
                root = os.open(website, NOFOLLOW_DIR)
                state = os.open(private, NOFOLLOW_DIR)
                try:
                    return operate(root, args['request'], state)
                except (OSError, ValueError) as error:
                    raise c.Problem(str(error), 502) from error
                finally:
                    os.close(state)
                    os.close(root)

            file_fixture = patch.object(c, 'rpc', side_effect=local_files)
            file_fixture.start()
            open_tool('backups')
            page.get_by_role('button',name='Create website backup').click()
            page.get_by_role('button',name='Browse files').click()
            page.get_by_role('cell',name='page.html').wait_for()
            page.get_by_role('button',name='Verify archive').click()
            page.get_by_text('ZIP integrity check passed. 1 file checked.',exact=True).wait_for()
            page.get_by_role('button',name='Restore file',exact=True).click()
            page.get_by_role('textbox',name='New path under public_html').fill('recovered.html')
            page.get_by_role('button',name='Restore to path').click()
            page.get_by_text('Restored to recovered.html.',exact=True).wait_for()
            assert (website / 'recovered.html').read_text() == 'Back up this page.'

            (website / 'assets' / 'icons').mkdir(parents=True)
            (website / '.settings').write_text('visible when requested')
            # File Manager opens in its own tab for the selected account, without the panel shell.
            fm_link = page.locator('#nav a[data-file-manager]')
            account_id = page.locator('#account-select').input_value()
            assert fm_link.get_attribute('href') == f'#filemanager?account={account_id}'
            assert fm_link.get_attribute('target') == f'alma-files-{account_id}'
            with page.expect_popup() as popup:
                fm_link.click()
            panel = page
            page = popup.value
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.get_by_role('heading', name='File Manager', exact=True).wait_for()
            assert not page.locator('#sidebar').is_visible() and not page.locator('.workspace > header').is_visible()
            assert page.evaluate('() => window.__flashes') == [], page.evaluate('() => window.__flashes')
            assert page.locator('.fm-account').inner_text() == 'browserhost'
            page.get_by_text('used in this account', exact=False).wait_for()
            actions = page.get_by_role('toolbar', name='File actions')
            folder_nav = page.get_by_role('toolbar', name='Folder navigation')
            crumbs_now = page.locator('#file-crumbs [aria-current=page]')

            def act(name):
                actions.get_by_role('button', name=name, exact=True).click()

            def enabled(name):
                return actions.get_by_role('button', name=name, exact=True).is_enabled()

            def row(name):
                return page.locator('#file-list tbody tr').filter(
                    has=page.locator('.fm-name-text').get_by_text(name, exact=True))

            def menu_item(name):
                return page.get_by_role('menu').get_by_role('menuitem', name=name, exact=True)

            def select_only(name, **click):
                # A plain click on a row selects only that item; Ctrl adds to the selection.
                row(name).locator('.fm-col-size').click(**click)

            # With nothing selected, only the creation tools are available.
            assert enabled('New file') and enabled('New folder') and enabled('Upload')
            assert not any(enabled(name) for name in ('Copy', 'Move', 'Download', 'Delete', 'Rename', 'Edit',
                                                       'Permissions', 'View', 'Extract', 'Compress'))
            settings_dialog = page.get_by_role('dialog', name='File Manager settings')
            page.get_by_role('button', name='Settings', exact=True).click()
            settings_dialog.get_by_role('checkbox', name='Show hidden files').check()
            settings_dialog.get_by_role('button', name='Save settings').click()
            row('.settings').wait_for()
            page.get_by_role('button', name='Settings', exact=True).click()
            settings_dialog.get_by_role('checkbox', name='Show hidden files').uncheck()
            settings_dialog.get_by_role('button', name='Save settings').click()
            row('.settings').wait_for(state='hidden')
            tree = page.get_by_role('navigation', name='Folder tree')
            tree.get_by_role('button', name='Expand assets', exact=True).click()
            tree.get_by_role('button', name='icons', exact=True).click()
            page.get_by_role('navigation', name='Current folder').get_by_role('button', name='icons').wait_for()
            assert folder_nav.get_by_role('button', name='Back').is_enabled()
            assert not folder_nav.get_by_role('button', name='Forward').is_enabled()

            big_file = b'a' * 520000 + b'b' * 600000
            php = b'\xef\xbb\xbf<?php\r\necho "before";\r\n'
            page.locator('#upload').set_input_files([
                {'name': 'large.bin', 'mimeType': 'application/octet-stream', 'buffer': big_file},
                {'name': 'file.php', 'mimeType': 'text/plain', 'buffer': php},
            ])
            page.get_by_text('file.php · Uploaded', exact=True).wait_for()
            folder = website / 'assets' / 'icons'
            assert (folder / 'large.bin').read_bytes() == big_file
            row('large.bin').wait_for()
            select_only('large.bin')
            assert enabled('Download') and enabled('Rename') and not enabled('Edit') and not enabled('Extract')
            with page.expect_download() as download:
                act('Download')
            assert download.value.path().read_bytes() == big_file
            # Double-clicking a file downloads it and does not start renaming.
            with page.expect_download() as download:
                row('file.php').get_by_text('file.php', exact=True).dblclick()
            assert download.value.path().read_bytes() == php
            page.wait_for_timeout(800)
            assert page.locator('.fm-rename').count() == 0
            assert page.locator('#file-list tr.chosen').count() == 1

            # Right-click opens the actions menu for that item.
            row('large.bin').click(button='right')
            menu = page.get_by_role('menu', name='Actions for large.bin')
            menu.wait_for()
            qa_shot('context-menu')
            labels = menu.get_by_role('menuitem').evaluate_all('items => items.filter(i => !i.hidden).map(i => i.textContent)')
            assert labels == ['Download', 'View', 'Edit', 'Move', 'Copy', 'Rename', 'Change Permissions', 'Delete', 'Compress'], labels
            assert menu_item('Download').is_enabled() and not menu_item('Edit').is_enabled()
            assert page.evaluate("document.activeElement.textContent") == 'Download'
            page.keyboard.press('ArrowDown')
            assert page.evaluate("document.activeElement.textContent") == 'View'
            page.keyboard.press('Escape')
            menu.wait_for(state='hidden')
            assert page.locator('#file-list tr.chosen').count() == 1 and 'chosen' in row('large.bin').get_attribute('class')
            row('large.bin').click(button='right')
            with page.expect_download() as download:
                menu_item('Download').click()
            assert download.value.path().read_bytes() == big_file
            menu.wait_for(state='hidden')
            # Clicking elsewhere closes the menu.
            row('file.php').click(button='right')
            page.get_by_role('menu', name='Actions for file.php').wait_for()
            page.locator('.fm-status').click()
            page.get_by_role('menu').wait_for(state='hidden')
            dropped = page.evaluate_handle('''() => {
                const transfer = new DataTransfer();
                transfer.items.add(new File(['dropped'], 'drop.txt', {type: 'text/plain'}));
                return transfer;
            }''')
            page.locator('#drop-files').dispatch_event('drop', {'dataTransfer': dropped})
            page.get_by_text('drop.txt · Uploaded', exact=True).wait_for()
            assert (folder / 'drop.txt').read_text() == 'dropped'

            # Edit opens the file in its own full-page editor tab.
            select_only('file.php')
            with page.expect_popup() as editor_popup:
                act('Edit')
            editor = editor_popup.value
            editor.on('pageerror', lambda e: errors.append(str(e)))
            source = editor.get_by_role('textbox', name='File contents')
            editor.locator('.source-editor .code-keyword').filter(has_text='echo').wait_for()
            assert editor.evaluate('() => window.__flashes') == [], editor.evaluate('() => window.__flashes')
            assert editor.locator('#ed-path').input_value() == 'public_html/assets/icons/file.php'
            assert editor.locator('#ed-encoding').input_value() == 'utf-8'
            assert editor.locator('#ed-language').input_value() == 'php'
            assert editor.locator('.ed-lines div').count() == 3
            assert not editor.locator('#sidebar').is_visible()
            source.fill('<?php\necho "after";\n')
            editor.wait_for_function("() => document.title.startsWith('● file.php')")
            editor.get_by_role('button', name='Save Changes').click()
            editor.locator('#ed-status').get_by_text('File saved.', exact=True).wait_for()
            assert (folder / 'file.php').read_bytes() == php.replace(b'before', b'after')
            # The File Manager tab refreshes after the editor saves.
            row('file.php').locator('.fm-col-size').get_by_text('25 B', exact=True).wait_for()

            # Find and replace, Ctrl+S, undo, line wrapping and go to line.
            source.click()
            editor.keyboard.press('Control+f')
            find = editor.get_by_role('search')
            find.get_by_role('textbox', name='Find').fill('after')
            find.get_by_role('textbox', name='Replace with').fill('again')
            find.get_by_role('button', name='Replace all').click()
            find.get_by_text('Replaced 1 match', exact=True).wait_for()
            editor.keyboard.press('Control+s')
            editor.locator('#ed-status').get_by_text('File saved.', exact=True).wait_for()
            assert b'echo "again";' in (folder / 'file.php').read_bytes()
            editor.get_by_role('button', name='Undo (Ctrl+Z)').click()
            assert 'after' in source.input_value()
            wrap = editor.get_by_role('button', name='Wrap long lines (Alt+Z)')
            pressed = wrap.get_attribute('aria-pressed')
            wrap.click()
            assert wrap.get_attribute('aria-pressed') != pressed
            editor.get_by_role('button', name='Go to line (Ctrl+G)').click()
            editor.get_by_role('spinbutton', name='Line number (1–3)').fill('2')
            editor.get_by_role('dialog', name='Go to line').get_by_role('button', name='Go').click()
            editor.locator('#ed-cursor').get_by_text('Line 2, column 1', exact=False).wait_for()
            editor.get_by_role('button', name='Keyboard shortcuts').click()
            editor.get_by_role('dialog', name='Keyboard shortcuts').get_by_role('button', name='Close').click()
            # Closing with unsaved changes asks first, then closes the tab.
            editor.get_by_role('button', name='Close', exact=True).click()
            editor.get_by_text('Close without saving your changes?').wait_for()
            with editor.expect_event('close'):
                editor.get_by_role('button', name='Confirm', exact=True).click()
            assert b'echo "again";' in (folder / 'file.php').read_bytes()

            # New file opens an editor tab; the file is created on the first save.
            act('New file')
            dialog = page.get_by_role('dialog', name='New file', exact=True)
            dialog.get_by_role('textbox', name='Name', exact=True).fill('created.txt')
            with page.expect_popup() as editor_popup:
                dialog.get_by_role('button', name='Open editor', exact=True).click()
            editor = editor_popup.value
            editor.on('pageerror', lambda e: errors.append(str(e)))
            editor.locator('#ed-status').get_by_text('New file. Save Changes creates it.').wait_for()
            assert not (folder / 'created.txt').exists()
            wrap = editor.get_by_role('button', name='Wrap long lines (Alt+Z)')
            if wrap.get_attribute('aria-pressed') != 'true':
                wrap.click()
            created = 'created by File Manager ' * 20 + '\nsecond line'
            editor.get_by_role('textbox', name='File contents').fill(created)
            # A wrapped line's number keeps its full height, so later numbers stay aligned.
            editor.wait_for_function('''() => {
                const rows = document.querySelectorAll('.ed-lines div');
                return rows.length === 2 && rows[0].getBoundingClientRect().height > 2 * rows[1].getBoundingClientRect().height;
            }''')
            editor.get_by_role('button', name='Save Changes').click()
            editor.locator('#ed-status').get_by_text('File saved.', exact=True).wait_for()
            assert (folder / 'created.txt').read_text() == created
            assert 'new=1' not in editor.url
            qa_shot_page = page
            page = editor
            qa_shot('editor')
            page = qa_shot_page
            with editor.expect_event('close'):
                editor.get_by_role('button', name='Close', exact=True).click()
            row('created.txt').wait_for()

            # Sorting by column header; folders stay first.
            page.locator('#file-list th').get_by_role('button', name='Name').click()
            page.locator('#file-list th[aria-sort=descending]').wait_for()
            names = page.locator('#file-list .fm-open').all_inner_texts()
            assert names == sorted(names, key=str.lower, reverse=True), names
            page.locator('#file-list th').get_by_role('button', name='Name').click()
            page.locator('#file-list th[aria-sort=ascending]').wait_for()

            page.get_by_role('navigation', name='Current folder').get_by_role('button', name='public_html').click()
            crumbs_now.get_by_text('public_html', exact=True).wait_for()
            page.get_by_role('searchbox', name='Search files').fill('created')
            page.locator('#file-search').get_by_role('button', name='Go', exact=True).click()
            page.get_by_role('cell', name='assets/icons/created.txt', exact=True).wait_for()
            page.get_by_role('button', name='Close results').click()
            page.get_by_role('textbox', name='Folder path').fill('assets/icons')
            page.locator('#file-location').get_by_role('button', name='Go', exact=True).click()
            crumbs_now.get_by_text('icons', exact=True).wait_for()
            folder_nav.get_by_role('button', name='Back').click()
            crumbs_now.get_by_text('public_html', exact=True).wait_for()
            folder_nav.get_by_role('button', name='Forward').click()
            crumbs_now.get_by_text('icons', exact=True).wait_for()
            folder_nav.get_by_role('button', name='Up One Level').click()
            crumbs_now.get_by_text('assets', exact=True).wait_for()
            row('icons').dblclick(position={'x': 5, 'y': 5})
            crumbs_now.get_by_text('icons', exact=True).wait_for()

            select_only('file.php')
            act('Permissions')
            page.get_by_role('group', name='Owner').get_by_role('checkbox', name='Execute').check()
            page.get_by_role('button', name='Save permissions', exact=True).click()
            page.get_by_role('dialog', name='Change permissions').wait_for(state='hidden')
            assert (folder / 'file.php').stat().st_mode & 0o100

            select_only('file.php')
            act('Copy')
            dialog = page.get_by_role('dialog', name='Copy file.php')
            dialog.get_by_role('textbox', name='Name', exact=True).fill('copied.php')
            dialog.get_by_role('button', name='Copy', exact=True).click()
            dialog.wait_for(state='hidden')
            select_only('copied.php')
            act('Move')
            dialog = page.get_by_role('dialog', name='Move copied.php')
            dialog.get_by_text('Browse folders', exact=True).click()
            dialog.get_by_role('button', name='public_html', exact=True).click()
            dialog.get_by_role('textbox', name='Name', exact=True).fill('moved.php')
            dialog.get_by_role('button', name='Move', exact=True).click()
            dialog.wait_for(state='hidden')
            assert (website / 'moved.php').is_file() and not (folder / 'copied.php').exists()
            # A second click on the selected item's name renames it in place.
            row('drop.txt').get_by_text('drop.txt', exact=True).click()
            page.wait_for_timeout(700)
            assert page.locator('.fm-rename').count() == 0
            row('drop.txt').get_by_text('drop.txt', exact=True).click()
            rename = page.get_by_role('textbox', name='New name for drop.txt')
            rename.wait_for()
            qa_shot('inline-rename')
            assert page.evaluate("[document.activeElement.selectionStart, document.activeElement.selectionEnd]") == [0, 4]
            rename.press('Escape')
            rename.wait_for(state='hidden')
            assert (folder / 'drop.txt').exists()
            page.keyboard.press('F2')
            rename = page.get_by_role('textbox', name='New name for drop.txt')
            rename.fill('dropped.txt')
            rename.press('Enter')
            row('dropped.txt').wait_for()
            assert (folder / 'dropped.txt').read_text() == 'dropped' and not (folder / 'drop.txt').exists()
            assert 'chosen' in row('dropped.txt').get_attribute('class')
            # Rename from the right-click menu.
            row('dropped.txt').click(button='right')
            menu_item('Rename').click()
            rename = page.get_by_role('textbox', name='New name for dropped.txt')
            rename.fill('drop2.txt')
            rename.press('Enter')
            row('drop2.txt').wait_for()
            row('drop2.txt').click(button='right')
            menu_item('Rename').click()
            rename = page.get_by_role('textbox', name='New name for drop2.txt')
            rename.fill('dropped.txt')
            page.locator('.fm-status').click()  # Leaving the field saves.
            row('dropped.txt').wait_for()
            assert (folder / 'dropped.txt').read_text() == 'dropped'

            select_only('file.php')
            act('Compress')
            page.get_by_role('dialog', name='Compress file.php').get_by_role('button', name='Create ZIP', exact=True).click()
            select_only('file.php.zip')
            act('View')
            page.get_by_text('1 file in this ZIP', exact=True).wait_for()
            act('Extract')
            dialog = page.get_by_role('dialog', name='Extract file.php.zip')
            dialog.get_by_role('textbox', name='Name', exact=True).fill('unpacked')
            dialog.get_by_role('button', name='Extract', exact=True).click()
            dialog.wait_for(state='hidden')
            assert (folder / 'unpacked' / 'file.php').read_bytes() == (folder / 'file.php').read_bytes()
            # Folders offer Open in the right-click menu.
            row('unpacked').click(button='right')
            folder_menu = page.get_by_role('menu', name='Actions for unpacked')
            assert folder_menu.get_by_role('menuitem').evaluate_all('items => items.filter(i => !i.hidden).map(i => i.textContent)')[0] == 'Open'
            assert not menu_item('Download').is_enabled() and menu_item('Compress').is_enabled()
            menu_item('Open').click()
            crumbs_now.get_by_text('unpacked', exact=True).wait_for()
            folder_nav.get_by_role('button', name='Up One Level').click()
            crumbs_now.get_by_text('icons', exact=True).wait_for()

            # Several items: Ctrl-click, then compress them into one ZIP.
            select_only('created.txt')
            select_only('unpacked', modifiers=['Control'])
            page.locator('#file-page-status').get_by_text('2 selected', exact=False).wait_for()
            assert not enabled('Rename') and not enabled('Download') and enabled('Compress') and enabled('Copy')
            qa_shot('file-manager-selection')
            act('Compress')
            dialog = page.get_by_role('dialog', name='Compress 2 items')
            dialog.get_by_role('textbox', name='Name', exact=True).fill('pair.zip')
            dialog.get_by_role('button', name='Create ZIP', exact=True).click()
            dialog.wait_for(state='hidden')
            with zipfile.ZipFile(folder / 'pair.zip') as archive:
                assert sorted(archive.namelist()) == ['created.txt', 'unpacked/', 'unpacked/file.php']
            folder_nav.get_by_role('button', name='Select All', exact=True).click()
            assert page.locator('#file-list tbody tr.chosen').count() == page.locator('#file-list tbody tr').count()
            folder_nav.get_by_role('button', name='Unselect All').click()
            assert page.locator('#file-list tbody tr.chosen').count() == 0

            def png_chunk(kind, data):
                return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))

            picture = b'\x89PNG\r\n\x1a\n' + png_chunk(b'IHDR', struct.pack('!IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            picture += png_chunk(b'IDAT', zlib.compress(b'\0\1\2\3')) + png_chunk(b'IEND', b'')
            (folder / 'photo.png').write_bytes(picture)
            audio = io.BytesIO()
            with wave.open(audio, 'wb') as wav:
                wav.setparams((1, 1, 8000, 0, 'NONE', 'not compressed'))
                wav.writeframes(bytes([128]) * 800)
            (folder / 'tone.wav').write_bytes(audio.getvalue())
            folder_nav.get_by_role('button', name='Reload', exact=True).click()
            select_only('photo.png')
            assert enabled('View') and not enabled('Edit')
            act('View')
            page.get_by_role('spinbutton', name='Width (pixels)').fill('3')
            page.get_by_role('combobox', name='Output format').select_option('webp')
            page.get_by_role('button', name='Save image copy', exact=True).click()
            page.get_by_text('Image saved.', exact=True).wait_for()
            assert (folder / 'photo-resized.webp').read_bytes()[8:12] == b'WEBP'
            assert (folder / 'photo.png').read_bytes() == picture
            row('tone.wav').click(button='right')
            menu_item('View').click()
            page.wait_for_function("() => document.querySelector('audio')?.readyState >= 1")

            # Delete several items to Trash, restore one, then empty Trash.
            folder_nav.get_by_role('button', name='Unselect All').click()
            page.get_by_role('checkbox', name='Select dropped.txt').check()
            page.get_by_role('checkbox', name='Select pair.zip').check()
            act('Delete')
            page.get_by_role('button', name='Confirm', exact=True).click()
            row('dropped.txt').wait_for(state='hidden')
            row('pair.zip').wait_for(state='hidden')
            folder_nav.get_by_role('button', name='View Trash').click()
            page.get_by_role('button', name='Trash', exact=True).wait_for()
            page.get_by_role('row').filter(has_text='dropped.txt').get_by_role('button', name='Restore', exact=True).click()
            page.get_by_role('button', name='Restore entry', exact=True).click()
            page.get_by_text('Entry restored.', exact=True).wait_for()
            assert (folder / 'dropped.txt').read_text() == 'dropped'
            page.get_by_role('row').filter(has_text='pair.zip').wait_for()
            folder_nav.get_by_role('button', name='Empty Trash').click()
            page.get_by_text('Permanently delete all 1 item in Trash?', exact=False).wait_for()
            page.get_by_role('button', name='Confirm', exact=True).click()
            page.get_by_text('Permanently deleted 1 of 1 Trash items.', exact=True).wait_for()
            assert not any((private / 'trash').iterdir())
            page.get_by_text('Trash is empty.', exact=True).wait_for()
            page.get_by_role('button', name='Back to icons').click()
            row('dropped.txt').wait_for()
            # Reloading the tab keeps the current folder.
            page.reload()
            crumbs_now.get_by_text('icons', exact=True).wait_for()
            page.set_viewport_size({'width': 412, 'height': 860})
            page.locator('#file-list tbody tr').first.wait_for()
            qa_shot('file-manager-mobile')
            assert page.evaluate('() => document.documentElement.scrollWidth === document.documentElement.clientWidth')
            page.set_viewport_size({'width': 1440, 'height': 1000})
            page.close()
            page = panel
            # The panel's own File Manager page offers a link to the tab.
            page.evaluate("() => { location.hash = 'files'; }")
            page.get_by_role('link', name='Open File Manager').wait_for()
            page.evaluate('() => stats()')
            file_fixture.stop()
            offsite_status = {'state': 'succeeded', 'message': 'Encrypted website snapshot saved.'}

            def browser_offsite(route):
                if route.request.method == 'POST':
                    offsite_status.update(state='running', message='Uploading encrypted website archives.',
                                          completed=1, total=1, updated_at=100)
                    route.fulfill(json={'message': 'Off-site backup requested.'})
                else:
                    route.fulfill(json=offsite_status)

            page.route('**/api/offsite-backups', browser_offsite)
            open_tool('offsite-backups')
            page.get_by_role('heading',name='Off-site backups',exact=True).wait_for()
            page.get_by_role('button',name='Run backup').click()
            page.get_by_text('Off-site backup requested.',exact=True).wait_for()
            page.get_by_role('progressbar',name='Backup items prepared').wait_for()
            host = 'site.example.com'
            page.route('**/api/accounts/*/domains', lambda route: route.fulfill(
                json=[{'name': host, 'state': 'active'}]))
            page.route('**/api/accounts/*/dns?domain=*', lambda route: route.fulfill(
                json={'available': True, 'active': True, 'nameservers': ['ns1.example.com'], 'records': []}))
            open_tool('dns')
            importer = page.locator('#zone-import')
            sample = {'format': 1, 'domain': 'another.example.com', 'serial': 1234,
                      'records': [{'name': '@', 'type': 'A', 'value': '192.0.2.10', 'ttl': 3600}]}
            importer.set_input_files({'name': 'records.json', 'mimeType': 'application/json',
                                      'buffer': json.dumps(sample).encode()})
            page.get_by_text('Select the domain named in this DNS backup.',exact=True).wait_for()
            sample['domain'] = host
            importer.set_input_files({'name': 'records.json', 'mimeType': 'application/json',
                                      'buffer': json.dumps(sample).encode()})
            page.get_by_role('cell',name='192.0.2.10',exact=True).wait_for()
            page.get_by_text('Records loaded into the draft.',exact=False).wait_for()
            # Website option tools send validated sections to the per-website endpoint.
            option_posts = []
            option_state = {'domain': host, 'indexes': [], 'error_pages': {}, 'mime': {}, 'optimize': {'compress': False},
                            'hotlink': {'enabled': False, 'allow_direct': True, 'allowed': [], 'extensions': ['jpg', 'png'], 'redirect': ''}}

            def browser_options(route):
                if route.request.method == 'POST':
                    body = route.request.post_data_json
                    option_posts.append(body)
                    option_state[body['section']] = body['values']
                    route.fulfill(json={'message': 'Applied.'})
                else:
                    assert f'domain={host}' in route.request.url
                    route.fulfill(json=option_state)

            page.route('**/api/accounts/*/tls', lambda route: route.fulfill(json={'sites': [{'name': host, 'kind': 'site'}]}))
            page.route('**/api/accounts/*/site-options**', browser_options)
            open_tool('indexes')
            page.get_by_role('heading', name='Indexes', exact=True).wait_for()
            page.get_by_role('textbox', name='Folder (/ for the whole website)').fill('/downloads')
            page.get_by_role('button', name='Turn on listing').click()
            page.get_by_role('cell', name='/downloads', exact=True).wait_for()
            assert option_posts[-1] == {'action': 'set', 'domain': host, 'section': 'indexes', 'values': ['/downloads']}
            open_tool('hotlink')
            page.get_by_role('checkbox', name='Turn on hotlink protection').check()
            page.get_by_role('textbox', name='Other websites allowed to embed files', exact=False).fill('cdn.example.com\n\n*.partner.example')
            page.get_by_role('button', name='Save hotlink protection').click()
            page.get_by_text('Protection is on.', exact=False).wait_for()
            assert option_posts[-1]['values'] == {'enabled': True, 'allow_direct': True, 'allowed': ['cdn.example.com', '*.partner.example'],
                                                  'extensions': ['jpg', 'png'], 'redirect': ''}
            open_tool('error-pages')
            page.get_by_role('textbox', name='404 Not found').fill('/errors/404.html')
            page.get_by_role('button', name='Save error pages').click()
            page.get_by_text('Applied.', exact=True).wait_for()
            assert option_posts[-1]['values']['404'] == '/errors/404.html' and option_posts[-1]['values']['500'] == ''
            open_tool('mime-types')
            page.get_by_role('textbox', name='Extension').fill('.webmanifest')
            page.get_by_role('textbox', name='MIME type').fill('application/manifest+json')
            page.get_by_role('button', name='Add MIME type').click()
            page.get_by_role('cell', name='.webmanifest', exact=True).wait_for()
            assert option_posts[-1]['values'] == {'webmanifest': 'application/manifest+json'}
            open_tool('optimize')
            page.get_by_role('radio', name='Compress text content', exact=False).check()
            page.get_by_role('button', name='Save optimization').click()
            page.get_by_text('Applied.', exact=True).wait_for()
            assert option_posts[-1]['values'] == {'compress': True}
            # Email tools read ?tool= views and post default, autoresponder and filter changes.
            mail_posts = []
            mail_state = {'available': True, 'filters_available': True, 'spam_available': True,
                          'spam_filter': False, 'hostname': 'mail.example.com',
                          'website_domains': ['empty.example.com', 'example.com', 'remote.example.com'],
                          'domains': ['empty.example.com', 'example.com'], 'defaults': {}, 'mailboxes': ['me@example.com'],
                          'forwarders': [], 'global_filters': [], 'filters': {}, 'autoresponders': {}}

            def browser_mail_tools(route):
                url = route.request.url
                if route.request.method == 'POST':
                    body = route.request.post_data_json
                    mail_posts.append(body)
                    if body['action'] == 'autoresponder':
                        if body['settings']:
                            mail_state['autoresponders'][body['address']] = {**body['settings'], 'address': body['address']}
                        else:
                            mail_state['autoresponders'].pop(body['address'], None)
                    elif body['action'] == 'filters':
                        if body['scope'] == 'account':
                            mail_state['global_filters'] = body['rules']
                        else:
                            mail_state['filters'][body['scope']] = body['rules']
                    elif body['action'] == 'default':
                        mail_state['defaults']['example.com'] = body['target']
                    elif body['action'] == 'domain':
                        if body['enabled']:
                            mail_state['domains'].append(body['domain'])
                        else:
                            mail_state['domains'].remove(body['domain'])
                    elif body['action'] == 'spam':
                        mail_state['spam_filter'] = body['enabled']
                    route.fulfill(json={'message': 'Mail saved.'})
                elif 'tool=usage' in url:
                    route.fulfill(json={'mailboxes': [{'address': 'me@example.com', 'quota_mib': 10, 'enabled': True, 'bytes': 2621440}]})
                elif 'tool=track' in url:
                    route.fulfill(json={'hours': 72, 'messages': [{'id': 'A1', 'time': '2026-11-23T11:00:03+0300', 'from': 'me@example.com',
                        'to': 'bob@far.example', 'relay': 'mx.far.example', 'status': 'bounced', 'detail': '550 User unknown'}]})
                elif 'tool=deliverability' in url:
                    assert 'domain=example.com' in url
                    route.fulfill(json={'domain': 'example.com', 'checks': [
                        {'name': 'MX', 'state': 'pass', 'found': ['mail.example.com'], 'suggested': '', 'detail': 'MX'},
                        {'name': 'DMARC', 'state': 'fail', 'found': [], 'suggested': '_dmarc.example.com. TXT "v=DMARC1; p=none"', 'detail': 'DMARC'},
                        {'name': 'DKIM', 'state': 'pass', 'found': ['v=DKIM1; k=rsa; p=public'],
                         'suggested': 'alma._domainkey.example.com. TXT "v=DKIM1; k=rsa; p=public"', 'detail': 'DNS matches'}]})
                else:
                    assert 'tool=rules' in url
                    route.fulfill(json=mail_state)

            page.route('**/api/accounts/*/mail*', browser_mail_tools)
            open_tool('email-routing')
            with page.expect_response('**/api/accounts/*/mail*'):
                page.get_by_role('row').filter(has_text='remote.example.com').get_by_role('button', name='Switch to local').click()
            page.get_by_text('Mail saved.', exact=True).wait_for()
            assert mail_posts[-1] == {'action': 'domain', 'domain': 'remote.example.com', 'enabled': True}
            open_tool('email-routing')
            page.get_by_role('row').filter(has_text='empty.example.com').get_by_role('button', name='Switch to remote').click()
            with page.expect_response('**/api/accounts/*/mail*'):
                page.get_by_role('button', name='Confirm', exact=True).click()
            page.get_by_text('Mail saved.', exact=True).wait_for()
            assert mail_posts[-1] == {'action': 'domain', 'domain': 'empty.example.com', 'enabled': False}
            open_tool('email-routing')
            assert page.get_by_role('cell', name='example.com', exact=True).locator('..').get_by_role('button', name='Switch to remote').is_disabled()
            open_tool('default-address')
            page.get_by_role('radio', name='Deliver it to this address').first.check()
            page.get_by_role('textbox', name='Default address for example.com').fill('me@example.com')
            page.get_by_role('button', name='Save default address').first.click()
            page.get_by_text('Mail saved.', exact=True).wait_for()
            assert mail_posts[-1] == {'action': 'default', 'domain': 'example.com', 'target': 'me@example.com'}
            open_tool('autoresponders')
            page.get_by_role('textbox', name='Message').fill('Back on Monday.')
            page.get_by_role('spinbutton', name='Reply to each sender once every (days)').fill('2')
            page.get_by_role('button', name='Save autoresponder').click()
            page.get_by_role('cell', name='Out of office', exact=True).wait_for()
            assert mail_posts[-1] == {'action': 'autoresponder', 'address': 'me@example.com', 'settings': {
                'subject': 'Out of office', 'body': 'Back on Monday.', 'interval_days': 2, 'start': '', 'end': ''}}
            page.get_by_role('button', name='Remove', exact=True).click()
            page.get_by_role('cell', name='Out of office', exact=True).wait_for(state='hidden')
            assert mail_posts[-1] == {'action': 'autoresponder', 'address': 'me@example.com', 'settings': None}
            open_tool('email-filters')
            page.get_by_role('textbox', name='Filter name').fill('Receipts')
            page.get_by_role('combobox', name='When').select_option('subject')
            page.get_by_role('textbox', name='Text').fill('invoice')
            page.get_by_role('textbox', name='Folder or address').fill('Receipts')
            page.get_by_role('button', name='Add filter').click()
            page.get_by_role('cell', name='Subject contains “invoice”', exact=True).wait_for()
            assert mail_posts[-1] == {'action': 'filters', 'scope': 'me@example.com', 'rules': [{'name': 'Receipts', 'field': 'subject',
                'match': 'contains', 'value': 'invoice', 'action': 'move', 'target': 'Receipts'}]}
            open_tool('global-email-filters')
            page.get_by_role('textbox', name='Filter name').fill('Drop spam')
            page.get_by_role('combobox', name='When').select_option('from')
            page.get_by_role('combobox', name='Comparison').select_option('ends')
            page.get_by_role('textbox', name='Text').fill('@spam.example')
            page.get_by_role('combobox', name='Action').select_option('discard')
            page.get_by_role('button', name='Add filter').click()
            page.get_by_role('cell', name='Discard the message', exact=True).wait_for()
            assert mail_posts[-1]['scope'] == 'account' and mail_posts[-1]['rules'][0]['target'] is None
            open_tool('spam-filters')
            page.get_by_role('radio', name='Move marked messages', exact=False).check()
            page.get_by_role('button', name='Save spam handling').click()
            page.get_by_text('Mail saved.', exact=True).wait_for()
            assert mail_posts[-1] == {'action': 'spam', 'enabled': True}
            open_tool('email-disk-usage')
            page.get_by_role('progressbar', name='me@example.com storage used').wait_for()
            page.get_by_role('cell', name='2.5 MiB', exact=True).wait_for()
            open_tool('track-delivery')
            page.get_by_role('cell', name='bounced', exact=True).wait_for()
            page.get_by_role('cell', name='550 User unknown', exact=True).wait_for()
            open_tool('email-deliverability')
            page.get_by_text('Missing', exact=True).wait_for()
            page.get_by_text('_dmarc.example.com. TXT "v=DMARC1; p=none"', exact=True).wait_for()
            page.get_by_role('row').filter(has_text='DKIM').get_by_text('Valid', exact=True).wait_for()
            page.get_by_role('link', name='Open Zone Editor').click()
            page.get_by_role('heading', name='Zone Editor', exact=True).wait_for()
            mail_state['filters_available'] = False
            open_tool('autoresponders')
            page.get_by_text('Ask the server administrator to re-run', exact=False).wait_for()
            page.unroute('**/api/accounts/*/mail*', browser_mail_tools)

            # Every Software tool is live: runtime selection, supervised apps,
            # reviewed installers and account-local language packages.
            runtime_posts = []
            app_state = {'applications': [], 'domains': [host],
                         'runtimes': {'node': ['22'], 'python': ['3.12']}}

            def browser_php_versions(route):
                if route.request.method == 'POST':
                    runtime_posts.append(route.request.post_data_json)
                    route.fulfill(json={'message': 'Website PHP version applied.'})
                else:
                    route.fulfill(json={'versions': ['8.3'],
                                        'sites': [{'domain': host, 'version': '8.3'}]})

            def browser_applications(route):
                if route.request.method == 'GET':
                    route.fulfill(json=app_state)
                    return
                body = route.request.post_data_json
                runtime_posts.append(body)
                if body['action'] == 'create':
                    app_state['applications'].append({**body, 'name': body['app'], 'enabled': True})
                    app_state['domains'] = []
                elif body['action'] == 'remove':
                    app_state['applications'] = [item for item in app_state['applications'] if item['name'] != body['app']]
                    app_state['domains'] = [host]
                if body['action'] == 'status':
                    route.fulfill(json={'name': body['app'], 'state': 'active'})
                elif body['action'] == 'logs':
                    route.fulfill(json={'lines': ['Application ready']})
                else:
                    route.fulfill(json={'message': 'Application operation completed.'})

            def browser_packages(route):
                if route.request.method == 'POST':
                    runtime_posts.append(route.request.post_data_json)
                    route.fulfill(json={'message': 'Package operation completed.'})
                else:
                    route.fulfill(json={'output': ''})

            page.route('**/api/accounts/*/php-versions', browser_php_versions)
            page.route('**/api/accounts/*/applications', browser_applications)
            page.route('**/api/accounts/*/pear', browser_packages)
            page.route('**/api/accounts/*/perl', browser_packages)
            page.unroute('**/api/accounts/*/tls')
            page.route('**/api/accounts/*/tls', lambda route: route.fulfill(json={'sites': [
                {'name': host, 'kind': 'site', 'certificate': {'state': 'active'}}]}))
            page.route('**/api/accounts/*/databases', lambda route: route.fulfill(json={
                'engines': ['mariadb'], 'users': [], 'databases': []}))

            open_tool('php-versions')
            page.get_by_role('button', name='Apply PHP version').click()
            page.get_by_text('Website PHP version applied.', exact=True).wait_for()
            assert runtime_posts[-1] == {'domain': host, 'version': '8.3'}
            open_tool('nodejs')
            page.get_by_role('textbox', name='Application name').fill('web-api')
            page.get_by_role('button', name='Create Node.js application').click()
            page.get_by_text('Application operation completed.', exact=True).wait_for()
            open_tool('application-manager')
            page.get_by_role('cell', name='web-api', exact=True).wait_for()
            page.get_by_role('button', name='Logs', exact=True).click()
            page.get_by_text('Application ready', exact=True).wait_for()
            page.get_by_role('button', name='Remove', exact=True).click()
            page.get_by_role('button', name='Confirm', exact=True).click()
            page.get_by_text('Application operation completed.', exact=True).wait_for()
            open_tool('python')
            page.get_by_role('heading', name='Setup Python App', exact=True).wait_for()
            open_tool('pear')
            page.get_by_role('textbox', name='PEAR package name').fill('Console_Table')
            page.get_by_role('button', name='Apply').click()
            page.get_by_text('Package operation completed.', exact=True).wait_for()
            open_tool('perl')
            page.get_by_role('textbox', name='Perl module name').fill('Try::Tiny')
            page.get_by_role('button', name='Install').click()
            page.get_by_text('Package operation completed.', exact=True).wait_for()
            open_tool('app-installer')
            page.get_by_role('heading', name='App Installer', exact=True).wait_for()
            page.get_by_role('heading', name='WordPress 7.1.4', exact=True).wait_for()
            page.get_by_role('heading', name='Easy Web 1.0.0', exact=True).wait_for()
            page.get_by_role('heading', name='ClassicPress 2.8.0', exact=True).wait_for()

            # Familiar names open existing tools, and planned tools open a status page.
            open_tool('ip-blocker')
            page.get_by_role('heading', name='Website Security', exact=True).wait_for()
            assert page.get_by_role('navigation', name='Breadcrumb').locator('li').all_inner_texts() == ['Home', 'Security', 'IP Blocker']
            open_tool('soon-ftp-accounts')
            page.get_by_role('heading', name='FTP Accounts', exact=True).wait_for()
            page.get_by_text('This tool is not available in this release yet.', exact=False).wait_for()

            # Compact navigation: dashboard groups, search, breadcrumbs, active state and layout.
            page.get_by_role('link',name='Dashboard',exact=True).click()
            page.locator('#dashboard-title').filter(has_text='browseradmin').wait_for()
            assert page.locator('.dashboard-stat .stat-label').all_inner_texts() == [
                'Domains', 'Databases', 'Email accounts', 'Disk usage']
            dashboard_values = page.locator('.dashboard-stat strong').all_inner_texts()[:3]
            assert dashboard_values == ['2', '1', '3'], (dashboard_values, page.evaluate('() => ({account, accountStats})'))
            groups = page.locator('.tool-groups .section h2').evaluate_all(
                'items => items.map(h => h.querySelector(".group-name").textContent.trim())')
            assert groups == ['Hosting Management', 'Email', 'Files', 'Databases', 'Domains', 'Metrics', 'Security',
                              'Software', 'Advanced', 'Preferences', 'Billing & Support', 'Server Administration'], groups
            total = page.locator('.tool').count()
            planned = page.locator('.tool.soon').count()
            assert page.locator('#tool-count').inner_text() == f'{total} tools in 12 groups · {total - planned} available, {planned} planned'
            assert planned > 0 and all('Planned' in text for text in page.locator('.tool.soon').all_inner_texts())
            for tool in ('php-versions', 'app-installer', 'nodejs', 'python',
                         'application-manager', 'pear', 'perl'):
                assert page.locator(f'.tool[href="#{tool}"]:not(.soon)').count() == 1
            # Groups fold; the choice survives a reload, and a search shows matching groups unfolded.
            email_toggle = page.get_by_role('button', name='Email 16', exact=False).first
            assert email_toggle.get_attribute('aria-expanded') == 'true'
            email_toggle.click()
            assert email_toggle.get_attribute('aria-expanded') == 'false'
            assert not page.locator('.tool[href="#mail"]').is_visible()
            page.reload()
            page.locator('#dashboard-title').wait_for()
            assert page.locator('.section.folded .group-name').evaluate_all('n => n.map(x => x.textContent)') == ['Email']
            page.locator('#search').fill('autoresponders')
            page.locator('.tool[href="#autoresponders"]').wait_for()
            page.locator('#search').fill('')
            page.locator('.section.folded').wait_for()
            page.get_by_role('button', name='Collapse all').click()
            assert page.locator('.section.folded').count() == 12 and page.locator('.tool').first.is_hidden()
            page.reload()
            page.locator('#dashboard-title').wait_for()
            assert page.locator('.section.folded').count() == 12
            page.get_by_role('button', name='Expand all').click()
            assert page.locator('.section.folded').count() == 0
            page.locator('#search').fill('file manager')
            page.locator('.tool[data-file-manager]').wait_for()
            assert page.locator('.tool').count()==1
            assert page.locator('#tool-count').inner_text() == f'1 of {total} tools match “file manager”'
            page.locator('#search').fill('advanced')  # category name only
            assert sorted(page.locator('.tool').evaluate_all('a => a.map(x => x.hash)')) == [
                '#cron', '#dns-lookup', '#error-pages', '#indexes', '#mime-types']
            page.locator('#search').fill('mariadb')  # description only
            assert page.locator('.tool').evaluate_all('a => a.map(x => x.hash)') == ['#databases']
            page.locator('#search').fill('no such hosting tool')
            page.get_by_role('heading', name='No tools match “no such hosting tool”').wait_for()
            page.get_by_role('button', name='Clear search', exact=True).click()
            assert page.locator('.tool').count() == total
            assert page.evaluate("document.activeElement.id") == 'search'
            page.locator('#search').fill('trash')
            page.keyboard.press('Escape')
            assert page.locator('.tool').count() == total
            page.locator('.tool[href="#availability"]').click()
            page.get_by_role('heading', name='Feature availability', exact=True).wait_for()
            crumbs = page.get_by_role('navigation', name='Breadcrumb')
            assert crumbs.locator('li').all_inner_texts() == ['Home', 'Billing & Support', 'Feature Availability'], crumbs.inner_text()
            assert page.title() == 'Feature Availability · almaPanel'
            assert 'active' in page.locator('#nav a[href="#dashboard"]').get_attribute('class')
            assert page.locator('#nav a[aria-current=page]').count() == 0
            page.locator('#nav a[href="#preferences"]').click()
            page.get_by_role('heading', name='Two-factor authentication').wait_for()
            assert page.locator('#nav a[aria-current=page]').get_attribute('href') == '#preferences'
            assert 'active' not in (page.locator('#nav a[href="#dashboard"]').get_attribute('class') or '')
            page.locator('#nav a[href="#dashboard"]').click()

            def layout_ok():
                return page.evaluate('''() => {
                    const grid = document.querySelector('.tool-groups').getBoundingClientRect();
                    const rows = {};
                    for (const s of document.querySelectorAll('.tool-groups .section')) {
                        const r = s.getBoundingClientRect(), top = Math.round(r.top);
                        (rows[top] ||= []).push({left: r.left, right: r.right, wide: s.classList.contains('wide')});
                    }
                    const list = Object.values(rows);
                    return {overflow: document.documentElement.scrollWidth > innerWidth, rows: list.length,
                            sections: list.flat().length, maxPerRow: Math.max(...list.map(r => r.length)),
                            // Each row starts at the left edge and ends at the right edge: no empty columns.
                            filled: list.every(r => Math.abs(Math.min(...r.map(x => x.left)) - grid.left) < 2
                                                 && Math.abs(Math.max(...r.map(x => x.right)) - grid.right) < 2),
                            wideAlone: list.every(r => !r.some(x => x.wide) || r.length === 1)};
                }''')

            for width in (1024, 1280, 1440, 1920):
                page.set_viewport_size({'width': width, 'height': 1000})
                result = layout_ok()
                # Smaller categories sit side by side; large ones span the row; no row leaves a gap.
                assert not result['overflow'] and result['filled'] and result['wideAlone'], (width, result)
                assert result['maxPerRow'] >= 2, (width, result)
                assert result['rows'] < result['sections'], (width, result)
            qa_shot('dashboard-1920')
            page.set_viewport_size({'width': 800, 'height': 1000})
            result = layout_ok()
            assert not result['overflow'] and result['rows'] == result['sections'] and result['filled'], result
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.locator('.dashboard-stat').evaluate_all(
                'cards => new Set(cards.map(card => Math.round(card.getBoundingClientRect().top))).size') == 4
            assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
            page.set_viewport_size({'width': 1440, 'height': 1000})

            # Desktop collapse to an icon rail, persisted across reloads.
            assert page.locator('#menu').get_attribute('aria-expanded') == 'true'
            page.locator('#menu').click()
            assert 'collapsed' in page.locator('body').get_attribute('class')
            assert page.locator('#menu').get_attribute('aria-expanded') == 'false'
            page.wait_for_function("() => document.getElementById('sidebar').getBoundingClientRect().width <= 70")
            qa_shot('collapsed-1440')
            page.reload()
            page.locator('#dashboard-title').wait_for()
            assert 'collapsed' in page.locator('body').get_attribute('class')
            page.get_by_role('link', name='Preferences', exact=True).click()
            page.get_by_role('heading', name='Two-factor authentication').wait_for()
            page.get_by_role('button', name='Expand navigation').click()
            assert 'collapsed' not in page.locator('body').get_attribute('class')
            page.wait_for_function("() => document.getElementById('sidebar').getBoundingClientRect().width > 150")
            page.locator('#nav a[href="#preferences"]').click()
            page.get_by_role('heading',name='Two-factor authentication').wait_for()
            page.locator('#profile-form [name=display_name]').fill('Panel admin')
            page.get_by_role('button',name='Save contact information').click()
            page.get_by_text('Contact information saved.',exact=True).wait_for()
            page.locator('#nav a[href="#dashboard"]').click()
            page.locator('#dashboard-title').filter(has_text='Panel admin').wait_for()
            open_tool('tokens')
            page.get_by_role('heading',name='API Tokens').wait_for()
            page.locator('#token-form [name=label]').fill('Browser check')
            page.locator('#token-form [name=password]').fill(password)
            page.get_by_role('button',name='Create token',exact=True).click()
            page.get_by_text('Save this token now').wait_for()
            assert page.locator('#token-confirmation input').input_value().startswith('alma_ro_')
            page.get_by_role('button',name='Done',exact=True).click()
            page.get_by_role('cell',name='Browser check',exact=True).wait_for()
            page.locator('#nav a[href="#dashboard"]').click()
            page.locator('#theme').click()
            assert 'dark' in page.locator('body').get_attribute('class')
            page.locator('#theme').click()
            if os.environ.get('ALMA_QA_SCREENSHOT'):page.screenshot(path=os.environ['ALMA_QA_SCREENSHOT'],full_page=True)
            # Mobile drawer: open, focus, Escape, scrim, link navigation and secondary tools from dashboard.
            page.set_viewport_size({'width':390,'height':844})
            assert not page.locator('#sidebar').is_visible()
            page.locator('#menu[aria-label="Open navigation"][aria-expanded=false]').wait_for()
            page.locator('#menu').click()
            page.locator('#sidebar').wait_for(state='visible')
            assert page.locator('#menu').get_attribute('aria-expanded') == 'true'
            assert page.evaluate("document.activeElement.getAttribute('href')") == '#dashboard'
            qa_shot('mobile-drawer')
            page.keyboard.press('Shift+Tab')  # focus stays inside the open drawer
            assert page.evaluate("document.getElementById('sidebar').contains(document.activeElement)")
            page.keyboard.press('Escape')
            page.locator('#sidebar').wait_for(state='hidden')
            assert page.evaluate("document.activeElement.id") == 'menu'
            page.locator('#menu').click()
            page.mouse.click(380, 400)  # scrim outside the drawer
            page.locator('#sidebar').wait_for(state='hidden')
            page.locator('#menu').click()
            page.locator('#sidebar').get_by_role('button', name='Close navigation').click()
            page.locator('#sidebar').wait_for(state='hidden')
            page.locator('#menu').click()
            page.locator('#nav a[href="#preferences"]').click()
            page.get_by_role('heading',name='Two-factor authentication').wait_for()
            page.locator('#sidebar').wait_for(state='hidden')
            page.locator('#menu').click()
            page.locator('#nav a[href="#dashboard"]').click()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.locator('.tool[href="#about"]').click()
            page.get_by_role('heading',name='About almaPanel').wait_for()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.set_viewport_size({'width':1440,'height':1000})
            page.locator('#logout').click()
            page.get_by_role('heading',name='Sign in to your account').wait_for()

            # Role-based sidebar and dashboard groups for resellers and hosting users.
            with c.connect() as db:
                for name, role in (('browserseller', 'reseller'), ('browseruser', 'user')):
                    db.execute("INSERT INTO users(username,password,role,owner_id,enabled,created) VALUES(?,?,?,?,1,0)",
                               (name, c.password_hash(password), role, actor))
            expected = {
                'browserseller': (['Dashboard', 'Hosting Accounts', 'File Manager', 'Domains', 'Preferences'], True),
                'browseruser': (['Dashboard', 'File Manager', 'Domains', 'Preferences'], False),
            }
            for name, (links, manages) in expected.items():
                page.locator('#login-form input[name=username]').fill(name)
                page.locator('#login-form input[name=password]').fill(password)
                page.get_by_role('button',name='Sign in',exact=True).click()
                page.locator('#dashboard-title').wait_for()
                assert sidebar_links() == links, (name, sidebar_links())
                result = layout_ok()
                assert not result['overflow'] and result['filled'] and result['wideAlone'], (name, result)
                qa_shot(f'dashboard-{name}')
                # Group headings are sentence case in the redesign; compare case-insensitively.
                headings = [h.upper() for h in page.locator('.tool-groups .section h2').all_inner_texts()]
                assert any(h.startswith('HOSTING MANAGEMENT') for h in headings) == manages, (name, headings)
                assert not any(h.startswith('SERVER ADMINISTRATION') for h in headings), (name, headings)
                for admin_only in ('system', 'audit', 'resellers', 'dns', 'offsite-backups'):
                    assert page.locator(f'.tool[href="#{admin_only}"]').count() == 0
                page.locator('#search').fill('resellers')
                page.get_by_role('heading', name='No tools match “resellers”').wait_for()
                page.locator('#search').fill('')
                page.locator('#logout').click()
                page.get_by_role('heading',name='Sign in to your account').wait_for()
            assert not errors, errors
            browser.close()
            print('Browser acceptance passed for compact role-based navigation, dashboard search and layout, desktop collapse, '
                  'mobile drawer focus handling, account setup and retry, file uploads/downloads, editing, ZIP, images, '
                  'Trash, mail, backups, DNS, Software tools and preferences.')
    finally:
        server.shutdown();thread.join();os.environ.pop('ALMA_ORIGIN',None)
