# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
import json
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import sqlite3
from types import SimpleNamespace
from contextlib import nullcontext

from installer import offsite_account, offsite_backup


class CompleteSnapshotTests(unittest.TestCase):
    def capture(self, account, destination):
        with zipfile.ZipFile(destination, 'x') as archive:
            archive.writestr('index.html', account)

    def test_full_manifest_has_recovery_metadata_and_website_integrity(self):
        inventory = {'hosting': {'state': 'active', 'domains': [], 'sites': {}, 'php': {}}}
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            seen = {}
            def upload(settings, *args, **kwargs):
                stage = state / 'upload'
                seen.update(json.loads((stage / offsite_backup.MANIFEST).read_text()))
                self.assertTrue((stage / 'hosting.zip').is_file())
            with patch.object(offsite_backup, 'run_restic', side_effect=upload):
                result = offsite_backup.hosting_snapshot(([], {}, 'host-1'), state, inventory,
                                                         self.capture, full=True)
        self.assertTrue(result['full'])
        self.assertEqual(seen['format'], 4)
        account = seen['accounts']['hosting']
        self.assertEqual(account['state'], 'active')
        self.assertEqual(account['registry']['domains'], [])
        self.assertEqual(len(account['website']['sha256']), 64)

    def test_full_snapshot_refuses_an_unenrolled_managed_database(self):
        inventory = {'hosting': {'state': 'active', 'domains': [],
                                 'databases': {'shop': {'engine': 'mariadb', 'name': 'hosting_shop'}}}}
        with tempfile.TemporaryDirectory() as folder, patch.object(offsite_backup, 'run_restic'):
            with self.assertRaisesRegex(ValueError, 'hosting/shop'):
                offsite_backup.hosting_snapshot(([], {}, 'host-1'), Path(folder), inventory,
                                                self.capture, full=True)

    def test_full_snapshot_requires_one_enrolled_all_privilege_user(self):
        inventory = {'hosting': {'state': 'active', 'domains': [],
            'databases': {'shop': {'engine': 'mariadb', 'name': 'hosting_shop'}},
            'database_users': {'hosting_app': {'engine': 'mariadb', 'grants': {'shop': ['SELECT']}}}}}
        db = {'account': 'hosting', 'label': 'shop', 'engine': 'mariadb',
              'database': 'hosting_shop', 'username': 'hosting_app'}
        with tempfile.TemporaryDirectory() as folder, patch.object(offsite_backup, 'run_restic'):
            with self.assertRaisesRegex(ValueError, 'ALL PRIVILEGES'):
                offsite_backup.hosting_snapshot(([], {}, 'host-1'), Path(folder), inventory,
                                                self.capture, full=True, database_plan=[(db, 'secret')])

    def test_selective_snapshot_keeps_format_three_and_does_not_require_enrollment(self):
        inventory = {'hosting': {'state': 'active', 'domains': [],
                                 'databases': {'shop': {'engine': 'mariadb'}}}}
        seen = {}
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            def upload(settings, *args, **kwargs):
                seen.update(json.loads((state / 'upload' / offsite_backup.MANIFEST).read_text()))
            with patch.object(offsite_backup, 'run_restic', side_effect=upload):
                result = offsite_backup.hosting_snapshot(([], {}, 'host-1'), state, inventory, self.capture)
        self.assertFalse(result['full'])
        self.assertEqual(seen['format'], 3)
        self.assertEqual(seen['accounts'], ['hosting'])


class RecoveryPreflightTests(unittest.TestCase):
    def manifest(self, domains=None):
        domains = domains or []
        return {'format': 4, 'scope': 'complete-accounts', 'accounts': {'hosting': {
            'state': 'active', 'website': {'path': 'hosting.zip', 'size': 22, 'sha256': 'a' * 64},
            'registry': {'state': 'active', 'domains': domains, 'sites': {}, 'databases': {},
                         'database_users': {}, 'zones': {}, 'sftp_keys': []},
            'database_credentials': [], 'mail': None}}}

    def setup_destination(self, root, max_domains=10):
        db = root / 'panel.sqlite3'
        with sqlite3.connect(db) as connection:
            connection.executescript('''
                CREATE TABLE users(id INTEGER PRIMARY KEY,enabled INTEGER);
                CREATE TABLE packages(id INTEGER PRIMARY KEY,max_domains INTEGER);
                CREATE TABLE accounts(id INTEGER PRIMARY KEY,user_id INTEGER,name TEXT,state TEXT,package_id INTEGER);
                CREATE TABLE domains(account_id INTEGER,name TEXT,state TEXT,created INTEGER);
                CREATE TABLE jobs(account_id INTEGER,state TEXT);
                CREATE TABLE backup_schedules(account_id INTEGER,interval_hours INTEGER,retain INTEGER,next_run INTEGER);
                CREATE TABLE php_schedules(id INTEGER PRIMARY KEY,account_id INTEGER,actor_id INTEGER,path TEXT,
                                           interval_minutes INTEGER,next_run INTEGER);
                INSERT INTO users VALUES(1,1); INSERT INTO packages VALUES(1,%d);
                INSERT INTO accounts VALUES(1,1,'hosting','active',1);
            ''' % max_domains)
        registry = root / 'registry.json'
        registry.write_text(json.dumps({'hosting': {'state': 'active', 'domains': []}}))
        accounts = root / 'accounts'
        (accounts / 'hosting' / 'public_html').mkdir(parents=True)
        (accounts / 'hosting' / 'runtime').mkdir()
        vmail = root / 'vmail'
        vmail.mkdir()
        return db, registry, accounts, vmail

    def test_descriptor_and_empty_destination_pass_without_mutation(self):
        value = offsite_account.descriptor(self.manifest(), 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            paths = self.setup_destination(Path(folder))
            result = offsite_account.preflight(value, 'hosting', panel_db=paths[0], registry=paths[1],
                                               accounts=paths[2], vmail=paths[3])
            self.assertEqual(result, {'account_id': 1, 'user_id': 1, 'user_enabled': True})

    def test_preflight_rejects_existing_state_jobs_capacity_and_files(self):
        manifest = self.manifest(['one.example', 'two.example'])
        value = offsite_account.descriptor(manifest, 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db, registry, accounts, vmail = self.setup_destination(root, max_domains=1)
            with self.assertRaisesRegex(ValueError, 'package'):
                offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                          accounts=accounts, vmail=vmail)
            with sqlite3.connect(db) as connection:
                connection.execute('UPDATE packages SET max_domains=10')
                connection.execute("INSERT INTO jobs VALUES(1,'running')")
            with self.assertRaisesRegex(ValueError, 'jobs'):
                offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                          accounts=accounts, vmail=vmail)
            with sqlite3.connect(db) as connection:
                connection.execute('DELETE FROM jobs')
            (accounts / 'hosting' / 'public_html' / 'index.html').write_text('occupied')
            with self.assertRaisesRegex(ValueError, 'public_html'):
                offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                          accounts=accounts, vmail=vmail)

    def test_descriptor_rejects_incomplete_or_unsafe_recovery_state(self):
        for manifest in ({'format': 3, 'scope': 'managed-hosting'}, self.manifest()):
            if manifest.get('format') == 4:
                manifest['accounts']['hosting']['registry']['sites'] = {'outside.example': {}}
            with self.assertRaises(ValueError):
                offsite_account.descriptor(manifest, 'hosting')

    def test_descriptor_validates_application_and_php_runtime_inventory(self):
        manifest = self.manifest(['app.example'])
        registry = manifest['accounts']['hosting']['registry']
        registry['sites'] = {'app.example': {'kind': 'site', 'root': '', 'proxy_app': 'api',
                                             'php_version': '8.3'}}
        registry['apps'] = {'api': {'runtime': 'node', 'version': '22', 'entry': 'server.js',
                                    'domain': 'app.example', 'enabled': True}}
        value = offsite_account.descriptor(manifest, 'hosting')
        self.assertEqual(value['registry']['apps']['api']['entry'], 'server.js')
        registry['sites']['app.example']['proxy_app'] = 'missing'
        with self.assertRaisesRegex(ValueError, 'assignment'):
            offsite_account.descriptor(manifest, 'hosting')

    def test_recovery_state_keeps_login_disabled_until_success(self):
        value = offsite_account.descriptor(self.manifest(['example.test']), 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            db, registry, accounts, vmail = self.setup_destination(Path(folder))
            destination = offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                                    accounts=accounts, vmail=vmail)
            offsite_account.begin(value, destination, 'hosting', panel_db=db)
            with sqlite3.connect(db) as connection:
                self.assertEqual(connection.execute('SELECT state FROM accounts').fetchone()[0], 'recovering')
                self.assertEqual(connection.execute('SELECT enabled FROM users').fetchone()[0], 0)
                self.assertEqual(connection.execute('SELECT name,state FROM domains').fetchone(),
                                 ('example.test', 'provisioning'))
            offsite_account.finish(value, destination, panel_db=db)
            with sqlite3.connect(db) as connection:
                self.assertEqual(connection.execute('SELECT state FROM accounts').fetchone()[0], 'active')
                self.assertEqual(connection.execute('SELECT enabled FROM users').fetchone()[0], 1)
                self.assertEqual(connection.execute('SELECT state FROM domains').fetchone()[0], 'active')

    def test_begin_rechecks_jobs_after_staging(self):
        value = offsite_account.descriptor(self.manifest(), 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            db, registry, accounts, vmail = self.setup_destination(Path(folder))
            destination = offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                                    accounts=accounts, vmail=vmail)
            with sqlite3.connect(db) as connection:
                connection.execute("INSERT INTO jobs VALUES(1,'queued')")
            with self.assertRaisesRegex(ValueError, 'pending job'):
                offsite_account.begin(value, destination, 'hosting', panel_db=db)
            with sqlite3.connect(db) as connection:
                self.assertEqual(connection.execute('SELECT state FROM accounts').fetchone()[0], 'active')
                self.assertEqual(connection.execute('SELECT enabled FROM users').fetchone()[0], 1)

    def test_failure_state_never_enables_login(self):
        value = offsite_account.descriptor(self.manifest(), 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            db, registry, accounts, vmail = self.setup_destination(Path(folder))
            destination = offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                                    accounts=accounts, vmail=vmail)
            offsite_account.begin(value, destination, 'hosting', panel_db=db)
            offsite_account.fail(destination, RuntimeError('import stopped'), panel_db=db)
            with sqlite3.connect(db) as connection:
                self.assertEqual(connection.execute('SELECT state FROM accounts').fetchone()[0], 'recovery_failed')
                self.assertEqual(connection.execute('SELECT enabled FROM users').fetchone()[0], 0)

    def test_website_restore_atomically_replaces_only_empty_root(self):
        with tempfile.TemporaryDirectory() as folder:
            accounts = Path(folder) / 'accounts'
            root = accounts / 'hosting' / 'public_html'
            root.mkdir(parents=True)
            archive = Path(folder) / 'website.zip'
            with zipfile.ZipFile(archive, 'w') as output:
                output.writestr('index.html', 'restored')
                output.writestr('assets/', b'')
                output.writestr('assets/app.js', 'app')
            identity = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
            with patch.object(offsite_account.pwd, 'getpwnam', return_value=identity):
                offsite_account.restore_website(archive, 'hosting', accounts=accounts)
                self.assertEqual((root / 'index.html').read_text(), 'restored')
                with self.assertRaisesRegex(ValueError, 'no longer empty'):
                    offsite_account.restore_website(archive, 'hosting', accounts=accounts)

    def test_database_restore_compensates_new_resources_after_import_failure(self):
        value = {'database_credentials': [{'label': 'shop', 'engine': 'mariadb',
                                            'username': 'hosting_app', 'password': 'Secret-123456'}],
                 'registry': {'databases': {'shop': {'engine': 'mariadb', 'label': 'shop',
                                                     'name': 'hosting_shop'}},
                              'database_users': {'hosting_app': {'engine': 'mariadb',
                                                                 'grants': {'shop': ['ALL PRIVILEGES']}}}}}
        calls = []
        api = SimpleNamespace(ALL='ALL PRIVILEGES',
            create=lambda engine, name, run: calls.append(('create', engine, name)),
            create_user=lambda engine, user, password, run: calls.append(('user', engine, user)),
            grant=lambda *args: calls.append(('grant', args[0], args[1])),
            owner_of=lambda account, label, item: item['name'],
            drop=lambda engine, name, run: calls.append(('drop', engine, name)),
            drop_user=lambda engine, user, run: calls.append(('drop_user', engine, user)))
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, 'newly created SQL resources were removed'):
                offsite_account.restore_databases(Path(folder), value, 'hosting', lambda *args: '', db_api=api,
                                                  import_dump=lambda *args: (_ for _ in ()).throw(ValueError('bad dump')))
        self.assertEqual(calls[-2:], [('drop', 'mariadb', 'hosting_shop'),
                                     ('drop_user', 'mariadb', 'hosting_app')])

    def test_schedule_capture_and_restore_remaps_destination_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / 'panel.sqlite3'
            with sqlite3.connect(db) as connection:
                connection.executescript('''
                    CREATE TABLE users(id INTEGER PRIMARY KEY,enabled INTEGER);
                    CREATE TABLE accounts(id INTEGER PRIMARY KEY,user_id INTEGER,name TEXT,state TEXT);
                    CREATE TABLE backup_schedules(account_id INTEGER,interval_hours INTEGER,retain INTEGER,next_run INTEGER);
                    CREATE TABLE php_schedules(id INTEGER PRIMARY KEY,account_id INTEGER,actor_id INTEGER,path TEXT,
                                               interval_minutes INTEGER,next_run INTEGER);
                    INSERT INTO users VALUES(9,1); INSERT INTO accounts VALUES(7,9,'hosting','active');
                    INSERT INTO backup_schedules VALUES(7,24,4,1);
                    INSERT INTO php_schedules VALUES(1,7,9,'jobs/run.php',60,1);
                ''')
            captured = offsite_account.snapshot_schedules(['hosting'], panel_db=db)['hosting']
            self.assertEqual(captured, {'backup': {'interval_hours': 24, 'retain': 4},
                                        'php': [{'path': 'jobs/run.php', 'interval_minutes': 60}]})
            with sqlite3.connect(db) as connection:
                connection.execute('DELETE FROM backup_schedules')
                connection.execute('DELETE FROM php_schedules')
            offsite_account.restore_schedules({'schedules': captured}, {'account_id': 7, 'user_id': 9}, 'hosting',
                                              panel_db=db, validate=lambda path: path)
            with sqlite3.connect(db) as connection:
                self.assertEqual(connection.execute(
                    'SELECT account_id,interval_hours,retain FROM backup_schedules').fetchone(), (7, 24, 4))
                self.assertEqual(connection.execute(
                    'SELECT account_id,actor_id,path,interval_minutes FROM php_schedules').fetchone(),
                    (7, 9, 'jobs/run.php', 60))

    def test_restore_account_cli_requires_explicit_confirmation(self):
        args = offsite_backup.parse_args(['restore-account', '1' * 64, 'hosting', '--confirm', 'hosting'])
        self.assertEqual((args.command, args.account, args.confirm), ('restore-account', 'hosting', 'hosting'))

    def test_orchestrator_finishes_only_after_all_mutation_phases(self):
        value = offsite_account.descriptor(self.manifest(), 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db, registry, accounts, vmail = self.setup_destination(root)
            destination = offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                                    accounts=accounts, vmail=vmail)
            stage = root / 'stage'
            stage.mkdir()
            (stage / 'recovery.json').write_text(json.dumps({'phase': 'verified'}))
            phases = []
            def applied(data, account, meta):
                phases.append('services-' + meta['state'])
                return {**data, account: meta}
            with patch.object(offsite_account, 'agent_maintenance', return_value=nullcontext()), \
                 patch.object(offsite_account, 'apply_services', side_effect=applied), \
                 patch.object(offsite_account, 'restore_website', side_effect=lambda *args: phases.append('website')), \
                 patch.object(offsite_account, 'restore_databases', side_effect=lambda *args: phases.append('databases')), \
                 patch.object(offsite_account, 'restore_schedules', side_effect=lambda *args, **kw: phases.append('schedules')), \
                 patch('agent.server.registry', return_value={'hosting': {'state': 'active', 'domains': []}}), \
                 patch('agent.mail.profile', return_value=None):
                offsite_account.recover(stage, value, destination, 'hosting', panel_db=db, run=lambda *args: '')
            self.assertEqual(phases, ['services-suspended', 'website', 'databases', 'schedules', 'services-active'])
            self.assertEqual(json.loads((stage / 'recovery.json').read_text())['phase'], 'completed')
            with sqlite3.connect(db) as connection:
                self.assertEqual(connection.execute('SELECT state FROM accounts').fetchone()[0], 'active')

    def test_orchestrator_retains_failed_disabled_state(self):
        value = offsite_account.descriptor(self.manifest(), 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db, registry, accounts, vmail = self.setup_destination(root)
            destination = offsite_account.preflight(value, 'hosting', panel_db=db, registry=registry,
                                                    accounts=accounts, vmail=vmail)
            stage = root / 'stage'
            stage.mkdir()
            (stage / 'recovery.json').write_text(json.dumps({'phase': 'verified'}))
            with patch.object(offsite_account, 'agent_maintenance', return_value=nullcontext()), \
                 patch.object(offsite_account, 'apply_services', side_effect=lambda data, account, meta: {**data, account: meta}), \
                 patch.object(offsite_account, 'restore_website'), \
                 patch.object(offsite_account, 'restore_databases', side_effect=ValueError('import failed')), \
                 patch('agent.server.registry', return_value={'hosting': {'state': 'active', 'domains': []}}), \
                 patch('agent.mail.profile', return_value=None):
                with self.assertRaisesRegex(ValueError, 'import failed'):
                    offsite_account.recover(stage, value, destination, 'hosting', panel_db=db,
                                            run=lambda *args: '')
            marker = json.loads((stage / 'recovery.json').read_text())
            self.assertEqual((marker['phase'], marker['error']), ('failed', 'import failed'))
            with sqlite3.connect(db) as connection:
                self.assertEqual(connection.execute('SELECT state FROM accounts').fetchone()[0], 'recovery_failed')
                self.assertEqual(connection.execute('SELECT enabled FROM users').fetchone()[0], 0)

    def test_all_members_are_verified_into_one_private_stage(self):
        content = b'PK\x05\x06' + b'\0' * 18
        manifest = self.manifest()
        website = manifest['accounts']['hosting']['website']
        website.update(size=len(content), sha256=hashlib.sha256(content).hexdigest())
        value = offsite_account.descriptor(manifest, 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            def download(settings, state_arg, identifier, member, output, limit):
                self.assertEqual(member, Path('hosting.zip'))
                output.write(content)
            with patch.multiple(offsite_backup, download_member=download,
                                snapshot_databases=lambda *args: [], snapshot_zones=lambda *args: []):
                staged = offsite_backup.stage_account(([], {}, 'host'), state, '1' * 64, 'hosting', value)
            marker = json.loads((staged / 'recovery.json').read_text())
            self.assertEqual(marker['phase'], 'verified')
            self.assertEqual((staged / 'website.zip').read_bytes(), content)

    def test_failed_member_verification_removes_the_whole_stage(self):
        value = offsite_account.descriptor(self.manifest(), 'hosting')
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            with patch.multiple(offsite_backup, download_member=lambda *args: args[4].write(b'wrong'),
                                snapshot_databases=lambda *args: [], snapshot_zones=lambda *args: []):
                with self.assertRaisesRegex(ValueError, 'website'):
                    offsite_backup.stage_account(([], {}, 'host'), state, '1' * 64, 'hosting', value)
            self.assertEqual(list(state.iterdir()), [])
