#!/usr/bin/env python3
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Disposable-host acceptance for optional application runtimes."""
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
import time

from agent import runtimes, server


ACCOUNT = 'demo'
APP_ROOT = server.BASE / ACCOUNT / 'public_html'
RUNTIME_ROOT = server.BASE / ACCOUNT / 'runtime'
WORK = Path('/opt/almapanel-runtime-acceptance')
NGINX = Path('/etc/nginx/conf.d/almapanel-runtime-acceptance.conf')
PORT = '18081'
APPS = ('nodeqa', 'pythonqa')


def run(argv, *, user=None, timeout=140):
    kwargs = {'check': True, 'capture_output': True, 'text': True, 'timeout': timeout}
    if user is not None:
        identity = pwd.getpwnam(user)
        kwargs.update(user=identity.pw_uid, group=identity.pw_gid, extra_groups=[])
    return subprocess.run(argv, **kwargs).stdout


def install_fixture(source, destination, tenant):
    shutil.copyfile(source, destination)
    os.chown(destination, tenant.pw_uid, tenant.pw_gid)
    destination.chmod(0o640)


def proxy(socket, expected):
    server.atomic(NGINX, f"""server {{
 listen 127.0.0.1:{PORT};
 server_name runtime-acceptance.invalid;
 location / {{
  proxy_pass http://unix:{socket}:;
 }}
}}
""", 0o644)
    run(['/usr/sbin/nginx', '-t'])
    run(['/usr/bin/systemctl', 'reload', 'nginx'])
    for _ in range(30):
        try:
            output = run(['/usr/bin/curl', '--fail', '--silent', '--show-error',
                          f'http://127.0.0.1:{PORT}/'])
            break
        except subprocess.CalledProcessError:
            time.sleep(.1)
    else:
        raise RuntimeError('Nginx did not open the runtime acceptance listener.')
    if output != expected:
        raise RuntimeError(f'Unexpected Nginx application response: {output!r}')


def main():
    if os.geteuid() or os.environ.get('ALMA_RUNTIME_ACCEPTANCE') != 'YES':
        raise SystemExit('Run as root with ALMA_RUNTIME_ACCEPTANCE=YES on a disposable almaPanel host.')
    source = Path(__file__).resolve().parents[2]
    tenant = pwd.getpwnam('ap_' + ACCOUNT)
    capabilities = server.runtime_capabilities()
    web_user = capabilities['web_user']
    fixtures = source / 'tests/fixtures'
    entries = (APP_ROOT / 'runtime_node.js', APP_ROOT / 'runtime_wsgi.py')
    units = tuple(runtimes.SYSTEMD / runtimes.app_unit_name(ACCOUNT, app) for app in APPS)
    package_roots = (RUNTIME_ROOT / 'pear', RUNTIME_ROOT / 'perl')
    conflicts = (WORK, NGINX, *entries, *units, *package_roots)
    if any(path.exists() or path.is_symlink() for path in conflicts):
        raise SystemExit('Acceptance test path already exists; clean the previous test run first.')
    try:
        WORK.mkdir(mode=0o755)
        shutil.copyfile(source / 'agent/wsgi_runner.py', WORK / 'wsgi_runner.py')
        shutil.copyfile(source / 'agent/app_socket_acl.py', WORK / 'app_socket_acl.py')
        install_fixture(fixtures / 'runtime_node.js', entries[0], tenant)
        install_fixture(fixtures / 'runtime_wsgi.py', entries[1], tenant)
        runner = WORK / 'wsgi_runner.py'
        if not capabilities['node'] or not capabilities['python']:
            raise RuntimeError('Node.js and Python capabilities must both be enrolled.')
        definitions = {
            'nodeqa': {'runtime': 'node', 'version': next(iter(capabilities['node'])),
                       'entry': entries[0].name, 'enabled': True},
            'pythonqa': {'runtime': 'python', 'version': next(iter(capabilities['python'])),
                         'entry': 'runtime_wsgi:application', 'enabled': True},
        }
        for app, definition in definitions.items():
            content = runtimes.render_unit(ACCOUNT, app, definition, capabilities, APP_ROOT, runner)
            server.atomic(runtimes.SYSTEMD / runtimes.app_unit_name(ACCOUNT, app), content, 0o644)
        run(['/usr/bin/systemctl', 'daemon-reload'])

        run(['/usr/bin/systemctl', 'start', runtimes.app_unit_name(ACCOUNT, 'nodeqa')])
        node_socket = runtimes.app_socket(ACCOUNT, 'nodeqa')
        direct = run(['/usr/sbin/runuser', '-u', web_user, '--', '/usr/bin/curl',
                      '--fail', '--silent', '--show-error', '--unix-socket', node_socket,
                      'http://localhost/'])
        if direct != 'node-runtime-ok\n':
            raise RuntimeError(f'Unexpected Node.js socket response: {direct!r}')
        proxy(node_socket, 'node-runtime-ok\n')
        run(['/usr/bin/systemctl', 'stop', runtimes.app_unit_name(ACCOUNT, 'nodeqa')])

        run(['/usr/bin/systemctl', 'start', runtimes.app_unit_name(ACCOUNT, 'pythonqa')])
        python_socket = runtimes.app_socket(ACCOUNT, 'pythonqa')
        proxy(python_socket, 'python-runtime-ok\n')
        run(['/usr/bin/systemctl', 'restart', runtimes.app_unit_name(ACCOUNT, 'pythonqa')])
        run(['/usr/bin/systemctl', 'is-active', runtimes.app_unit_name(ACCOUNT, 'pythonqa')])

        for profile in capabilities['php'].values():
            run([profile['binary'], '-t'])
        pear = server.package_run(ACCOUNT, 'pear', 'install', {'package': 'Console_Table'})
        if 'Console_Table' not in pear['output']:
            raise RuntimeError('PEAR did not report the requested package.')
        if 'Console_Table' not in server.package_run(ACCOUNT, 'pear', 'list', {})['output']:
            raise RuntimeError('PEAR package is absent from the account-local inventory.')
        server.package_run(ACCOUNT, 'pear', 'remove', {'package': 'Console_Table'})
        try:
            server.package_run(ACCOUNT, 'perl', 'install', {'package': 'String::ShellQuote'})
        except subprocess.CalledProcessError as error:
            raise RuntimeError(f'Perl install failed: {(error.stderr or error.stdout or "").strip()}') from error
        if 'String::ShellQuote' not in server.package_run(ACCOUNT, 'perl', 'list', {})['output']:
            files = [str(path.relative_to(package_roots[1])) for path in package_roots[1].rglob('*')
                     if path.is_file()]
            raise RuntimeError(f'Perl module is absent from the account-local inventory: {files!r}')
        print('Application runtime acceptance passed for PHP, Node.js, Python, PEAR and Perl.')
    finally:
        for app in APPS:
            subprocess.run(['/usr/bin/systemctl', 'stop', runtimes.app_unit_name(ACCOUNT, app)],
                           check=False, capture_output=True)
        for path in units:
            path.unlink(missing_ok=True)
        subprocess.run(['/usr/bin/systemctl', 'daemon-reload'], check=False, capture_output=True)
        NGINX.unlink(missing_ok=True)
        subprocess.run(['/usr/sbin/nginx', '-t'], check=False, capture_output=True)
        subprocess.run(['/usr/bin/systemctl', 'reload', 'nginx'], check=False, capture_output=True)
        for path in entries:
            path.unlink(missing_ok=True)
        for path in package_roots:
            shutil.rmtree(path, ignore_errors=True)
        shutil.rmtree(WORK, ignore_errors=True)


if __name__ == '__main__':
    main()
