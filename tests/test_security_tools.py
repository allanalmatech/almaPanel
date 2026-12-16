# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Leech Protection, ModSecurity, Malware Scanner and SSH Access."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agent import leech, malware, metrics, modsecurity, site_logs, site_security, sites, ssh_access

ROOT = Path(__file__).resolve().parents[1]
KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl'


class Leech(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        base = Path(self.folder.name)
        self.patches = [patch.object(metrics, 'LOG_DIR', base / 'logs'), patch.object(site_security, 'AUTH_ROOT', base / 'auth'),
                        patch.object(site_logs, 'trusted_owner', lambda uid: True), patch('grp.getgrnam')]
        for item in self.patches:
            item.start()
        (base / 'logs').mkdir()
        (base / 'auth' / 'shop.example.com').mkdir(parents=True)
        self.passwd = base / 'auth' / 'shop.example.com' / 'abc.passwd'
        self.passwd.write_text('member:$6$salt$hash\n')
        self.now = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
        self.data = {'shop': {'state': 'active', 'domains': ['shop.example.com'], 'sites': {'shop.example.com': {
            'privacy': {'/members': {'id': 'abc', 'username': 'member', 'leech': 2}}}}}}

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.folder.cleanup()

    def log(self, entries):
        lines = [json.dumps({'time': (self.now - timedelta(minutes=minutes)).isoformat(), 'method': 'GET', 'path': path,
                             'status': str(status), 'bytes': '1', 'client': client, 'referer': '-', 'agent': 'x', 'user': user})
                 for minutes, client, path, status, user in entries]
        (metrics.LOG_DIR / 'shop--shop.example.com.log').write_text('\n'.join(lines) + '\n')

    def enforce(self):
        writes = []
        atomic = lambda path, content, mode, group=None: (path.write_text(content), writes.append(path))
        return leech.enforce(self.data, atomic, lambda: None, 'www-data', now=self.now)

    def test_locks_after_too_many_addresses(self):
        self.log([(130, '198.51.100.1', '/members/a', 200, 'member'), (60, '198.51.100.2', '/members', 200, 'member'),
                  (30, '198.51.100.3', '/members/b', 200, 'member'), (20, '198.51.100.4', '/members/c', 401, 'member'),
                  (10, '198.51.100.5', '/public', 200, 'member'), (5, '198.51.100.2', '/members/d', 200, 'member')])
        self.assertEqual(self.enforce(), {'locked': []})  # 2 addresses in window: .2 and .3
        self.log([(60, '198.51.100.2', '/members', 200, 'member'), (30, '198.51.100.3', '/members/b', 200, 'member'),
                  (10, '198.51.100.6', '/members/z', 200, 'member')])
        self.assertEqual(self.enforce(), {'locked': ['shop.example.com/members']})
        self.assertEqual(self.passwd.read_text(), 'member:!$6$salt$hash\n')
        atomic = lambda path, content, mode, group=None: path.write_text(content)
        leech.manage('leech.unlock', 'shop', self.data, {'domain': 'shop.example.com', 'path': '/members'}, atomic, lambda: None, 'www-data')
        self.assertEqual(self.passwd.read_text(), 'member:$6$salt$hash\n')
        self.assertNotIn('locked', self.data['shop']['sites']['shop.example.com']['privacy']['/members'])

    def test_limit_validation(self):
        for bad in (1, 51, '3', True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                leech.limit(bad)
        self.assertIsNone(leech.limit(0))


class ModSecurity(unittest.TestCase):
    def test_settings_and_render(self):
        value = modsecurity.settings({'mode': 'detect', 'disabled_rules': ['942100', 920350, '942100']})
        self.assertEqual(value, {'mode': 'detect', 'disabled_rules': [920350, 942100]})
        for bad in ({'mode': 'block'}, {'mode': 'on', 'disabled_rules': ['12']}, {'mode': 'on', 'disabled_rules': ["1'; x"]},
                    {'mode': 'on', 'disabled_rules': list(range(1000, 1051))}):
            with self.subTest(bad=str(bad)[:40]), self.assertRaises(ValueError):
                modsecurity.settings(bad)
        with patch.object(modsecurity, 'available', lambda: True):
            text = modsecurity.render({'modsecurity': value})
            self.assertIn(" modsecurity_rules 'SecRuleEngine DetectionOnly\nSecRuleRemoveById 920350 942100';", text)
            self.assertEqual(modsecurity.render({'modsecurity': {'mode': 'off', 'disabled_rules': []}}), '')
        with patch.object(modsecurity, 'available', lambda: False):
            self.assertEqual(modsecurity.render({'modsecurity': value}), '')

    def test_site_render_places_directives_in_both_servers(self):
        meta = {'domains': ['shop.example.com'], 'sites': {'shop.example.com': {'kind': 'site', 'tls': 'custom',
                'modsecurity': {'mode': 'on', 'disabled_rules': []}}}}
        with patch.object(modsecurity, 'available', lambda: True):
            config = sites.render(Path('/srv/almapanel/accounts'), '/run/php', 'shop', 'shop.example.com', meta)
        self.assertEqual(config.count('modsecurity on;'), 2)

    def test_events_filter_by_host(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / 'audit.log'
            entry = lambda host, rule: json.dumps({'transaction': {'time_stamp': 'now', 'client_ip': '198.51.100.1',
                'request': {'method': 'GET', 'uri': '/?q=x', 'headers': {'Host': host}}, 'response': {'http_code': 403},
                'messages': [{'message': 'SQL Injection', 'details': {'ruleId': rule}}]}})
            log.write_text('\n'.join([entry('shop.example.com', '942100'), 'garbage', entry('other.example.com', '1')]) + '\n')
            with patch.object(modsecurity, 'AUDIT', log):
                events = modsecurity.events('shop.example.com')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['messages'], [{'rule': '942100', 'message': 'SQL Injection'}])


class Malware(unittest.TestCase):
    def test_results_parse_only_account_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            logs = Path(folder)
            (logs / 'shop.log').write_text('/srv/almapanel/accounts/shop/public_html/x/eicar.php: Eicar-Signature FOUND\n'
                                           '/srv/almapanel/accounts/other/public_html/y.php: Eicar-Signature FOUND\n'
                                           'LibClamAV Warning: something\n')
            run = lambda argv, timeout=10, **kw: 'ActiveState=inactive\nResult=success\nExecMainStatus=1\n'
            with patch.object(malware, 'LOGS', logs), patch.object(malware, 'CLAMSCAN', Path('/bin/true')):
                result = malware.results('shop', {}, run)
                self.assertEqual(result['findings'], [{'path': 'x/eicar.php', 'signature': 'Eicar-Signature'}])
                self.assertEqual(result['status'], 'finished')
                trashed = []
                with self.assertRaises(ValueError):
                    malware.manage('malware.quarantine', 'shop', {}, {'paths': ['index.php']}, run, None, trashed.append)
                malware.manage('malware.quarantine', 'shop', {}, {'paths': ['x/eicar.php']}, run, None, trashed.append)
                self.assertEqual(trashed, ['x/eicar.php'])

    def test_scan_command_runs_as_account_read_only(self):
        calls = []

        def run(argv, timeout=10, **kw):
            calls.append(argv)
            return 'ActiveState=inactive\n'
        with tempfile.TemporaryDirectory() as folder, patch.object(malware, 'LOGS', Path(folder)), \
                patch.object(malware, 'CLAMSCAN', Path('/bin/true')):
            malware.start('shop', {}, run)
        command = calls[-1]
        self.assertIn('--uid=ap_shop', command)
        self.assertIn('ReadOnlyPaths=/srv/almapanel/accounts/shop/public_html', command)
        self.assertIn('PrivateNetwork=yes', command)
        self.assertEqual(command[-1], '/srv/almapanel/accounts/shop/public_html')


class SshAccess(unittest.TestCase):
    def test_sync_sets_jail_shell_only_with_keys(self):
        calls, written = [], {}
        with tempfile.TemporaryDirectory() as folder, patch.object(ssh_access, 'KEYS', Path(folder)), \
                patch.object(ssh_access, 'profile', lambda: {'port': 2223, 'listen': '127.0.0.1'}), \
                patch('pwd.getpwnam') as getpwnam:
            getpwnam.return_value.pw_shell = '/usr/sbin/nologin'
            atomic = lambda path, content, mode: (path.write_text(content), written.update({path.name: content}))
            run = lambda argv, timeout=20: calls.append(argv)
            meta = {'state': 'active', 'ssh_keys': [{'key': KEY, 'label': 'laptop', 'fingerprint': 'f'}]}
            ssh_access.sync('dax', meta, atomic, run)
            self.assertEqual(written['ap_dax'], 'restrict,pty ' + KEY + '\n')
            self.assertEqual(calls[-1], ['/usr/sbin/usermod', '--shell', ssh_access.JAIL, 'ap_dax'])
            getpwnam.return_value.pw_shell = ssh_access.JAIL
            ssh_access.sync('dax', {**meta, 'state': 'suspended'}, atomic, run)
            self.assertFalse((Path(folder) / 'ap_dax').exists())
            self.assertEqual(calls[-1], ['/usr/sbin/usermod', '--shell', ssh_access.NOLOGIN, 'ap_dax'])

    @unittest.skipUnless(shutil.which('sshd'), 'sshd is required')
    def test_generated_sshd_config_is_valid(self):
        with tempfile.TemporaryDirectory() as folder:
            key = Path(folder) / 'host'
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(key)], check=True)
            text = (ROOT / 'services/ssh/sshd_config').read_text().replace('@PORT@', '2223').replace('@LISTEN@', '127.0.0.1') \
                .replace('@SFTP_SERVER@', '/usr/lib/openssh/sftp-server').replace('/etc/almapanel/ssh/host_ed25519', str(key))
            (Path(folder) / 'sshd_config').write_text(text)
            os.makedirs('/run/sshd', exist_ok=True)
            subprocess.run(['/usr/sbin/sshd', '-t', '-f', str(Path(folder) / 'sshd_config')], check=True)


if __name__ == '__main__':
    unittest.main()
