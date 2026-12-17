# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Account termination, quotas, cron schedules, branding and the Process Manager."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pwd
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from agent import cron_exec, process_manager, quotas, server
from backend import branding, core as c, cron
from backend.core import Problem
import tests.test_core as core_tests

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 40


class CronSchedules(unittest.TestCase):
    base = int(datetime(2026, 12, 17, 9, 37, tzinfo=timezone.utc).timestamp())  # Thursday

    def at(self, expression, zone='UTC'):
        return datetime.fromtimestamp(cron.next_run(expression, zone, self.base), timezone.utc).strftime('%Y-%m-%d %H:%M')

    def test_next_runs(self):
        self.assertEqual(self.at('*/15 * * * *'), '2026-12-17 09:45')
        self.assertEqual(self.at('30 8 * * mon-fri'), '2026-12-18 08:30')
        self.assertEqual(self.at('0 0 29 2 *'), '2028-02-29 00:00')
        self.assertEqual(self.at('0 9 13 * fri'), '2026-12-18 09:00')  # either day field matches
        self.assertEqual(self.at('@weekly'), '2026-12-20 00:00')
        self.assertEqual(self.at('0 12 * * 7'), '2026-12-20 12:00')
        self.assertEqual(self.at('0 2 * * *', 'Africa/Kampala'), '2026-12-17 23:00')

    def test_rejections_and_spacing(self):
        for bad in ('60 * * * *', '* * *', 'x * * * *', '0 0 31 2 *', '5-1 * * * *', 'a' * 101, None):
            with self.subTest(bad=bad), self.assertRaises(Problem):
                cron.next_run(bad, 'UTC', self.base)
        with self.assertRaises(Problem):
            cron.next_run('0 * * * *', 'Mars/Olympus', self.base)
        self.assertFalse(cron.spacing_ok('* * * * *', 'UTC'))
        self.assertFalse(cron.spacing_ok('0,2 * * * *', 'UTC'))
        self.assertTrue(cron.spacing_ok('*/5 * * * *', 'UTC'))


class CronExec(unittest.TestCase):
    def test_command_unit_runs_as_account_with_limits(self):
        calls = []

        def run(argv, timeout=30, **kw):
            calls.append(argv)
            if argv[1] == 'is-active':
                raise subprocess.CalledProcessError(3, argv)
            return ''
        with tempfile.TemporaryDirectory() as folder, patch.object(cron_exec, 'LOGS', Path(folder)):
            result = cron_exec.start('dax', {'job': 7, 'kind': 'command', 'target': 'php artisan schedule:run', 'timeout': 120}, run, '/usr/bin/php')
        self.assertEqual(result['message'], 'Cron job started.')
        command = calls[-1]
        self.assertIn('--uid=ap_dax', command)
        self.assertIn('RuntimeMaxSec=120', command)
        self.assertIn('MemoryMax=512M', command)
        self.assertEqual(command[-3:], ['/usr/bin/bash', '-c', 'php artisan schedule:run'])

    def test_running_job_is_skipped_and_bad_input_refused(self):
        run = lambda argv, timeout=30, **kw: 'active\n'
        self.assertTrue(cron_exec.start('dax', {'job': 1, 'kind': 'command', 'target': 'true', 'timeout': 60}, run, '/usr/bin/php')['skipped'])
        for bad in ({'job': 0, 'kind': 'command', 'target': 'x', 'timeout': 60}, {'job': 1, 'kind': 'perl', 'target': 'x', 'timeout': 60},
                    {'job': 1, 'kind': 'command', 'target': 'a\nb', 'timeout': 60}, {'job': 1, 'kind': 'command', 'target': 'x', 'timeout': 5}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cron_exec.start('dax', bad, run, '/usr/bin/php')


class Quotas(unittest.TestCase):
    def test_apply_sets_soft_and_hard_limits(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / 'q.json'
            meta = {}
            with patch.object(quotas, 'PROFILE', profile):
                self.assertFalse(quotas.apply('dax', meta, 1024, 10000, calls.append)['enforced'])
                self.assertEqual(calls, [])
                profile.write_text('{"filesystem":"/srv","type":"xfs"}')
                run = lambda argv, timeout=30: calls.append(argv)
                self.assertTrue(quotas.apply('dax', meta, 1024, 10000, run)['enforced'])
        self.assertEqual(calls[-1], ['/usr/sbin/setquota', '-u', 'ap_dax', '996147', '1048576', '9500', '10000', '/srv'])
        for bad in ((-1, 0), (0, '5'), (quotas.MAX_DISK_MIB + 1, 0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                quotas.limits(*bad)


class ProcessManager(unittest.TestCase):
    def test_signals_only_own_processes(self):
        uid = os.getuid()
        mine = subprocess.Popen(['sleep', '30'])
        try:
            listed = {item['pid'] for item in process_manager.listing(uid)['processes']}
            self.assertIn(mine.pid, listed)
            self.assertEqual(process_manager.send(uid + 12345, [mine.pid], 'term')['sent'], 0)
            self.assertIsNone(mine.poll())
            self.assertEqual(process_manager.send(uid, [mine.pid], 'term')['sent'], 1)
            mine.wait(timeout=5)
        finally:
            mine.kill()
        for pids, kind in (([1], 'term'), ([], 'term'), (['5'], 'term'), ([mine.pid], 'hup')):
            with self.subTest(pids=pids, kind=kind), self.assertRaises(ValueError):
                process_manager.send(uid, pids, kind)


class Termination(unittest.TestCase):
    def test_agent_removes_services_and_archives_data(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / 'accounts' / 'dax' / 'public_html').mkdir(parents=True)
            (base / 'accounts' / 'dax' / 'public_html' / 'index.html').write_text('hi')
            data = {'dax': {'state': 'suspended', 'domains': ['shop.example.com'], 'sites': {}, 'apps': {'api': {}},
                            'ssh_keys': [{'key': 'x'}], 'sftp_keys': [], 'databases': {'shop': {'engine': 'mariadb', 'name': 'dax_shop'}},
                            'database_users': {'dax_app': {'engine': 'mariadb'}}}}
            steps = []
            saved = []

            def run(argv, timeout=60, **kw):
                steps.append(argv[0].rsplit('/', 1)[1] + ':' + (argv[1] if len(argv) > 1 else ''))
                return ''

            class Done:
                returncode = 0
            def dump(command, stdout, **kw):
                stdout.write(b'-- dump')
                steps.append('dump')
                return Done()
            patches = [patch.object(server, 'BASE', base / 'accounts'), patch.object(server, 'TERMINATED', base / 'terminated'),
                       patch.object(server, 'run', run), patch.object(server, 'save', lambda value: saved.append(json.dumps(value))),
                       patch.object(server, 'sync_apps', lambda *a: steps.append('apps-stopped')),
                       patch.object(server, 'unit_config', lambda path, content: steps.append('unit-removed:' + path.name)),
                       patch.object(server, 'configs', lambda changes, *a: steps.append('nginx-removed:' + str(len(changes)))),
                       patch.object(server, 'php_configs', lambda changes, *a: steps.append('pools-removed:' + str(len(changes)))),
                       patch.object(server, 'site_configs', lambda account, meta: {Path('/etc/nginx/conf.d/alma-dax-shop.conf'): ''}),
                       patch.object(server, 'runtime_capabilities', lambda: {'default_php': '8.3', 'php': {}}),
                       patch.object(server, 'account_php_versions', lambda meta, caps: {'8.3'}),
                       patch.object(server.runtimes, 'php_pool_path', lambda a, v, caps: Path(f'/etc/php/{v}/pool.d/dax.conf')),
                       patch.object(server.ssh_access, 'sync', lambda *a: steps.append('ssh-closed')),
                       patch.object(server.sftp_access, 'sync', lambda *a: steps.append('sftp-closed')),
                       patch.object(server.databases, 'drop', lambda engine, bare, run, owner_role=True: steps.append('drop:' + bare)),
                       patch.object(server.databases, 'drop_user', lambda engine, user, run: steps.append('drop-user:' + user)),
                       patch.object(server.dns, 'profile', lambda: None), patch.object(server.ftp, 'profile', lambda: None),
                       patch('agent.server.subprocess.run', dump), patch('agent.server.pwd.getpwnam', side_effect=KeyError),
                       patch('agent.server.grp.getgrnam', side_effect=KeyError)]
            for item in patches:
                item.start()
            try:
                with self.assertRaises(ValueError):
                    server.account_terminate('dax', {'dax': {**data['dax'], 'state': 'active'}}, {'confirm': 'dax'})
                with self.assertRaises(ValueError):
                    server.account_terminate('dax', data, {'confirm': 'wrong'})
                result = server.account_terminate('dax', data, {'confirm': 'dax'})
            finally:
                for item in patches:
                    item.stop()
            archive = base / 'terminated' / result['archive']
            self.assertEqual((archive / 'home' / 'public_html' / 'index.html').read_text(), 'hi')
            self.assertTrue((archive / 'dax_shop.sql').read_bytes().startswith(b'-- dump'))
            manifest = json.loads((archive / 'manifest.json').read_text())
            self.assertEqual(manifest['databases'][0]['name'], 'dax_shop')
            self.assertNotIn('dax', data)
            self.assertFalse((base / 'accounts' / 'dax').exists())
            # Access closes before data moves; dumps happen before drops.
            self.assertLess(steps.index('ssh-closed'), steps.index('dump'))
            self.assertLess(steps.index('dump'), steps.index('drop:dax_shop'))
            self.assertIn('unit-removed:' + server.runtimes.app_unit_name('dax', 'api'), steps)
            self.assertIn('pools-removed:1', steps)
            self.assertLess(steps.index('pools-removed:1'), steps.index('pkill:-KILL'))

    def test_purge_validates_archive_names(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(server, 'TERMINATED', Path(folder)):
            (Path(folder) / 'dax-20261217093700').mkdir()
            for bad in ('../etc', 'dax', '', None, 'dax-2026/../x'):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    server.archive_purge({'archive': bad})
            server.archive_purge({'archive': 'dax-20261217093700'})
            self.assertFalse((Path(folder) / 'dax-20261217093700').exists())


class Api(unittest.TestCase):
    setUp, tearDown, request = core_tests.API.setUp, core_tests.API.tearDown, core_tests.API.request
    setup_admin, login = core_tests.API.setup_admin, core_tests.API.login
    package, seed_account = core_tests.API.package, core_tests.API.seed_account

    def test_terminate_worker_completion_and_purge(self):
        self.setup_admin()
        account = self.seed_account('dax', 1, self.package())
        self.assertEqual(self.request(f'/api/accounts/{account}/terminate', {'confirm': 'dax'})['status'], 409)  # still active
        with c.connect() as db:
            db.execute("UPDATE accounts SET state='suspended' WHERE id=?", (account,))
            db.execute("INSERT INTO domains(account_id,name,state,created) VALUES(?,?,'active',?)", (account, 'shop.example.com', 1))
        self.assertEqual(self.request(f'/api/accounts/{account}/terminate', {'confirm': 'nope'})['status'], 400)
        queued = self.request(f'/api/accounts/{account}/terminate', {'confirm': 'dax'})
        self.assertEqual(queued['status'], 200, queued)
        from backend.hosting import finish_termination
        with c.connect() as db:
            finish_termination(db, account, {'archive': 'dax-20261217093700'})
            self.assertEqual(db.execute('SELECT state FROM accounts WHERE id=?', (account,)).fetchone()[0], 'terminated')
            self.assertIsNone(db.execute("SELECT 1 FROM domains WHERE name='shop.example.com'").fetchone())
        calls = []
        with patch.object(c, 'rpc', lambda op, **args: calls.append((op, args)) or {'message': 'ok'}):
            self.assertEqual(self.request(f'/api/accounts/{account}/purge', {'confirm': 'dax'})['status'], 200)
        self.assertEqual(calls, [('account.purge', {'archive': 'dax-20261217093700'})])
        names = [item['name'] for item in self.request('/api/accounts')['body']]
        self.assertNotIn('dax', names)
        with c.connect() as db:
            self.assertEqual(db.execute('SELECT name FROM accounts WHERE id=?', (account,)).fetchone()[0], f'dax~{account}')

    def test_package_limits_apply_to_accounts(self):
        self.setup_admin()
        package = self.package()
        self.seed_account('dax', 1, package)
        calls = []
        with patch.object(c, 'rpc', lambda op, **args: calls.append((op, args)) or {'enforced': False}):
            result = self.request('/api/packages', {'id': package, 'name': 'Small', 'max_domains': 3, 'disk_mib': 2048, 'inode_limit': 50000})
        self.assertEqual(result['status'], 200, result)
        self.assertIn('not enforced', result['body']['message'])
        self.assertEqual(calls, [('quota.apply', {'name': 'dax', 'disk_mib': 2048, 'inodes': 50000})])
        self.assertEqual(self.request('/api/packages', {'name': 'X', 'max_domains': 3, 'disk_mib': -5})['status'], 400)

    def test_cron_api_and_queue(self):
        self.setup_admin()
        account = self.seed_account('dax', 1, self.package())
        calls = []
        with patch.object(c, 'rpc', lambda op, **args: calls.append((op, args)) or {'message': 'Cron job started.', 'path': args.get('path')}):
            ok = self.request(f'/api/accounts/{account}/cron-jobs', {'action': 'save', 'kind': 'command', 'target': 'echo hi',
                                                                     'expression': '*/5 * * * *', 'timezone': 'Africa/Kampala', 'timeout': 60})
            self.assertEqual(ok['status'], 200, ok)
            self.assertEqual(self.request(f'/api/accounts/{account}/cron-jobs', {'action': 'save', 'kind': 'command', 'target': 'x',
                                                                                 'expression': '* * * * *', 'timezone': 'UTC'})['status'], 400)
            job = self.request(f'/api/accounts/{account}/cron-jobs')['body'][0]
            with c.connect() as db:
                db.execute('UPDATE cron_jobs SET next_run=0 WHERE id=?', (job['id'],))
                cron.queue(db, int(time.time()))
                self.assertGreater(db.execute('SELECT next_run FROM cron_jobs WHERE id=?', (job['id'],)).fetchone()[0], time.time())
        self.assertEqual(calls[-1][0], 'cron.exec')
        self.assertEqual(calls[-1][1]['target'], 'echo hi')

    def test_branding_scope_and_logo(self):
        self.setup_admin()
        package = self.package()
        self.assertEqual(self.request('/api/branding', {'panel_name': 'Host<b>', 'color': 'red'})['status'], 400)
        self.assertEqual(self.request('/api/branding', {'panel_name': 'Big Host', 'color': '#123456', 'logo': base64.b64encode(b'<svg/>').decode()})['status'], 400)
        saved = self.request('/api/branding', {'panel_name': 'Big Host', 'color': '#123456', 'support_email': 'help@example.com',
                                               'logo': base64.b64encode(PNG).decode()})
        self.assertEqual(saved['status'], 200, saved)
        self.assertEqual(self.request('/api/resellers', {'username': 'seller', 'password': 'correct horse battery', 'max_accounts': 2})['status'], 200)
        self.cookie = ''
        self.login('seller')
        self.assertEqual(self.request('/api/branding')['body']['active']['panel_name'], 'Big Host')  # server-wide default
        self.request('/api/branding', {'panel_name': 'Seller Web', 'color': '#00aa00'})
        account = self.request('/api/accounts', {'username': 'cust', 'password': 'correct horse battery', 'package_id': package})
        self.cookie = ''
        with c.connect() as db:
            db.execute("UPDATE users SET enabled=1 WHERE username='cust'")
        self.login('cust')
        active = self.request('/api/branding')['body']['active']
        self.assertEqual((active['panel_name'], active['color'], active['logo_url']), ('Seller Web', '#00aa00', None))
        self.assertEqual(self.request('/api/branding', {'panel_name': 'Mine', 'color': '#000000'})['status'], 403)
        self.assertEqual(self.request('/api/branding/logo/1')['status'], 404)  # not this customer's branding


if __name__ == '__main__':
    unittest.main()
