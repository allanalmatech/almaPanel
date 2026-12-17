# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
import json
import os
from pathlib import Path
import socket
import stat
import tempfile
import threading
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from agent import runtimes, server, sites, wsgi_runner


def capabilities():
    return runtimes.validate({
        'default_php': '8.3',
        'php': {
            '8.2': {'binary': '/usr/sbin/php-fpm8.2', 'unit': 'php8.2-fpm',
                    'pool_dir': '/etc/php/8.2/fpm/pool.d', 'run_dir': '/run/php'},
            '8.3': {'binary': '/usr/sbin/php-fpm8.3', 'unit': 'php8.3-fpm',
                    'pool_dir': '/etc/php/8.3/fpm/pool.d', 'run_dir': '/run/php'},
        },
        'node': {'20': {'binary': '/usr/bin/node'}},
        'python': {'3.12': {'binary': '/usr/bin/python3.12'}},
        'pear': {'binary': '/usr/bin/pear'},
        'perl': {'binary': '/usr/bin/cpanm'},
    }, 'www-data')


class CapabilityValidation(unittest.TestCase):
    def test_fallback_matches_legacy_environment_profile(self):
        result = runtimes.fallback('php8.3-fpm', '/usr/sbin/php-fpm8.3',
                                   '/etc/php/8.3/fpm/pool.d', '/run/php', 'www-data')
        self.assertEqual(result['default_php'], '8.3')
        self.assertEqual(result['php']['8.3']['unit'], 'php8.3-fpm')
        self.assertEqual(runtimes.php_socket('hosting', '8.3', result), '/run/php/alma-hosting.sock')

    def test_rejects_unknown_fields_and_paths_that_could_change_argv(self):
        raw = {'default_php': '8.3', 'php': {'8.3': {
            'binary': '/usr/sbin/php-fpm8.3\n--bad', 'unit': 'php8.3-fpm',
            'pool_dir': '/etc/php/8.3/fpm/pool.d', 'run_dir': '/run/php'}},
            'node': {}, 'python': {}}
        with self.assertRaises(ValueError):
            runtimes.validate(raw, 'www-data')
        raw['php']['8.3']['binary'] = '/usr/sbin/php-fpm8.3'
        raw['extra'] = True
        with self.assertRaises(ValueError):
            runtimes.validate(raw, 'www-data')

    def test_loader_rejects_non_root_or_writable_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'runtimes.json'
            path.write_text(json.dumps({'default_php': '8.3', 'php': {}}))
            fallback = capabilities()
            real = os.fstat(os.open(path, os.O_RDONLY))
            unsafe = SimpleNamespace(st_mode=stat.S_IFREG | 0o666, st_uid=1000,
                                     st_size=real.st_size)
            with patch('agent.runtimes.os.fstat', return_value=unsafe), self.assertRaises(ValueError):
                runtimes.load(path, fallback, 'www-data')


class Rendering(unittest.TestCase):
    def test_wsgi_runner_binds_a_real_unix_socket(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'app.sock'
            instance = wsgi_runner.UnixServer(str(path), wsgi_runner.QuietHandler)
            try:
                self.assertTrue(path.is_socket())
                instance.set_app(lambda environ, start: (start('200 OK', [('Content-Type', 'text/plain')]),
                                                          [b'wsgi-ok'])[1])
                worker = threading.Thread(target=instance.handle_request, daemon=True)
                worker.start()
                with socket.socket(socket.AF_UNIX) as client:
                    client.connect(str(path))
                    client.sendall(b'GET / HTTP/1.0\r\nHost: localhost\r\n\r\n')
                    response = b''
                    while chunk := client.recv(4096):
                        response += chunk
                worker.join(2)
                self.assertIn(b'wsgi-ok', response)
            finally:
                instance.server_close()
                path.unlink()

    def test_versioned_pool_paths_and_site_socket(self):
        caps = capabilities()
        self.assertEqual(str(runtimes.php_pool_path('hosting', '8.2', caps)),
                         '/etc/php/8.2/fpm/pool.d/alma-hosting-8.2.conf')
        meta = {'domains': ['example.com'], 'sites': {'example.com': {
            'kind': 'site', 'root': '', 'php_version': '8.2'}}}
        rendered = sites.render(Path('/srv/almapanel/accounts'), {
            None: '/run/php/alma-hosting-8.3.sock',
            '8.2': '/run/php/alma-hosting-8.2.sock',
        }, 'hosting', 'example.com', meta)
        self.assertIn('fastcgi_pass unix:/run/php/alma-hosting-8.2.sock;', rendered)

    def test_hardened_units_use_only_fixed_commands(self):
        caps = capabilities()
        root = Path('/srv/almapanel/accounts/hosting/public_html')
        node = runtimes.render_unit('hosting', 'web-api', {
            'runtime': 'node', 'version': '20', 'entry': 'apps/server.js', 'enabled': True,
        }, caps, root, Path('/opt/almapanel/agent/wsgi_runner.py'))
        self.assertIn('ExecStart=/usr/bin/node /srv/almapanel/accounts/hosting/public_html/apps/server.js', node)
        self.assertIn('NoNewPrivileges=yes', node)
        self.assertIn('RestrictAddressFamilies=AF_UNIX', node)
        # The agent's own interpreter: the venv on Amazon Linux, system Python on Ubuntu.
        self.assertIn(f'ExecStartPost=+{sys.executable} -I /opt/almapanel/agent/app_socket_acl.py', node)
        self.assertNotIn('/bin/sh', node)
        python = runtimes.render_unit('hosting', 'wsgi', {
            'runtime': 'python', 'version': '3.12', 'entry': 'project.wsgi:application', 'enabled': True,
        }, caps, root, Path('/opt/almapanel/agent/wsgi_runner.py'))
        self.assertIn(' -I /opt/almapanel/agent/wsgi_runner.py project.wsgi application ', python)

    def test_application_site_proxies_only_to_derived_socket(self):
        meta = {'domains': ['app.example'], 'sites': {'app.example': {
                    'kind': 'site', 'root': '', 'proxy_app': 'api'}},
                'apps': {'api': {'runtime': 'node', 'version': '20', 'entry': 'app.js',
                                 'domain': 'app.example', 'enabled': True}}}
        rendered = sites.render(Path('/srv/almapanel/accounts'), {None: '/run/php/unused.sock'},
                                'hosting', 'app.example', meta)
        self.assertIn('proxy_pass http://unix:/run/almapanel-app-hosting-api/app.sock:;', rendered)
        self.assertIn('location ~* \\.(?:bak|old|orig|sql|pgdump|log|ini|php', rendered)
        meta['apps']['api']['enabled'] = False
        self.assertIn('return 503', sites.render(Path('/srv/almapanel/accounts'),
                                                {None: '/run/php/unused.sock'}, 'hosting',
                                                'app.example', meta))

    def test_entry_package_and_slug_injection_is_rejected(self):
        for value in ('../server.js', '/tmp/server.js', 'server.py', 'x\n.js', 'server.js --inspect',
                      'server%I.js'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runtimes.relative_file(value, '.js')
        for value in ('--help', '../Thing', 'Thing;id', 'Thing\nOther'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runtimes.package(value, 'pear')
        for value in ('Thing/Other', 'https://example.test/X', 'lower::Name'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runtimes.package(value, 'perl')
        with self.assertRaises(ValueError):
            runtimes.slug('api.service/../../root')


class CommandSafety(unittest.TestCase):
    def test_php_transaction_validates_all_before_reload_and_rolls_back(self):
        caps = capabilities()
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / 'first.conf'
            second = Path(folder) / 'second.conf'
            first.write_text('old')
            calls = []

            def execute(argv, **kwargs):
                calls.append(argv)
                if argv == ['/usr/sbin/php-fpm8.3', '-t'] and calls.count(argv) == 1:
                    raise RuntimeError('invalid')
                return ''

            with patch('agent.server.run', side_effect=execute), self.assertRaises(RuntimeError):
                server.php_configs({first: 'new', second: 'added'}, ['8.2', '8.3'], caps)
            self.assertEqual(first.read_text(), 'old')
            self.assertFalse(second.exists())
            self.assertNotIn(['/usr/bin/systemctl', 'reload', 'php8.2-fpm'], calls[:2])

    def test_app_sync_builds_fixed_systemctl_argv(self):
        execute = Mock(return_value='')
        meta = {'apps': {'api': {'enabled': True}, 'worker': {'enabled': False}}}
        with patch('agent.server.run', execute):
            server.sync_apps('hosting', meta, True)
        self.assertEqual(execute.call_args_list[0].args[0],
                         ['/usr/bin/systemctl', 'start', 'almapanel-app-hosting-api.service'])
        self.assertEqual(execute.call_args_list[1].args[0],
                         ['/usr/bin/systemctl', 'stop', 'almapanel-app-hosting-worker.service'])

    def test_perl_cpan_uses_noninteractive_account_local_mode(self):
        execute = Mock(return_value='installed')
        tenant = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(server, 'BASE', Path(folder)), \
             patch('agent.server.runtime_capabilities', return_value=capabilities()), \
             patch('agent.server.pwd.getpwnam', return_value=tenant), \
             patch('agent.server.run', execute):
            (Path(folder) / 'hosting/runtime').mkdir(parents=True)
            result = server.package_run('hosting', 'perl', 'install',
                                        {'package': 'String::ShellQuote'})
        argv = execute.call_args.args[0]
        self.assertEqual(argv[-5:], ['/usr/bin/cpanm', '--notest', '--local-lib-contained',
                                    str(Path(folder) / 'hosting/runtime/perl'), 'String::ShellQuote'])
        self.assertEqual(execute.call_args.kwargs['env']['SHELL'], '/bin/sh')
        self.assertEqual(result['output'], 'installed')

    def test_perl_cpan_client_uses_home_local_lib(self):
        caps = capabilities()
        caps['perl']['binary'] = '/usr/bin/cpan'
        execute = Mock(return_value='installed')
        tenant = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(server, 'BASE', Path(folder)), \
             patch('agent.server.runtime_capabilities', return_value=caps), \
             patch('agent.server.pwd.getpwnam', return_value=tenant), \
             patch('agent.server.run', execute):
            (Path(folder) / 'hosting/runtime').mkdir(parents=True)
            server.package_run('hosting', 'perl', 'install', {'package': 'String::ShellQuote'})
        self.assertEqual(execute.call_args.args[0][-4:],
                         ['/usr/bin/cpan', '-T', '-I', 'String::ShellQuote'])

    def test_failed_app_create_stops_process_and_removes_generated_unit(self):
        data = {'hosting': {'state': 'active', 'domains': ['app.example'],
                            'sites': {'app.example': {'kind': 'site'}}}}
        definition = {'runtime': 'node', 'version': '20', 'entry': 'server.js',
                      'domain': 'app.example', 'enabled': True}
        execute = Mock(return_value='')
        units = Mock()
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(runtimes, 'SYSTEMD', Path(folder)), \
             patch('agent.server.pwd.getpwnam', return_value=SimpleNamespace(pw_uid=1000)), \
             patch('agent.server.runtime_capabilities', return_value=capabilities()), \
             patch('agent.server.app_definition', return_value=definition), \
             patch('agent.server.runtimes.render_unit', return_value='unit'), \
             patch('agent.server.unit_config', units), \
             patch('agent.server.run', execute), \
             patch('agent.server.apply_sites', side_effect=[RuntimeError('nginx failed'), None]):
            with self.assertRaisesRegex(RuntimeError, 'nginx failed'):
                server.manage_app('app.create', 'hosting', data,
                                  {'app': 'api', **definition})
        calls = [item.args[0] for item in execute.call_args_list]
        self.assertIn(['/usr/bin/systemctl', 'start', 'almapanel-app-hosting-api.service'], calls)
        self.assertIn(['/usr/bin/systemctl', 'stop', 'almapanel-app-hosting-api.service'], calls)
        self.assertEqual(units.call_args_list[-1].args[1], None)
        self.assertEqual(data['hosting']['apps'], {})

    def test_failed_app_remove_restores_unit_and_running_service(self):
        definition = {'runtime': 'node', 'version': '20', 'entry': 'server.js',
                      'domain': 'app.example', 'enabled': True}
        data = {'hosting': {'state': 'active', 'domains': ['app.example'],
                            'sites': {'app.example': {'kind': 'site', 'proxy_app': 'api'}},
                            'apps': {'api': definition}}}
        execute = Mock(return_value='')
        units = Mock()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'almapanel-app-hosting-api.service'
            path.write_text('old unit')
            with patch.object(runtimes, 'SYSTEMD', Path(folder)), \
                 patch('agent.server.unit_config', units), \
                 patch('agent.server.run', execute), \
                 patch('agent.server.apply_sites', side_effect=[RuntimeError('nginx failed'), None]):
                with self.assertRaisesRegex(RuntimeError, 'nginx failed'):
                    server.manage_app('app.remove', 'hosting', data, {'app': 'api'})
        calls = [item.args[0] for item in execute.call_args_list]
        self.assertEqual(calls[0], ['/usr/bin/systemctl', 'stop', 'almapanel-app-hosting-api.service'])
        self.assertIn(['/usr/bin/systemctl', 'start', 'almapanel-app-hosting-api.service'], calls)
        self.assertEqual(units.call_args_list[-1].args[1], 'old unit')
        self.assertIn('api', data['hosting']['apps'])


if __name__ == '__main__':
    unittest.main()
