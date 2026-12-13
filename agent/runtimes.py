# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Validation and rendering for tenant application runtimes."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

CAPABILITIES = Path('/etc/almapanel/runtimes.json')
SYSTEMD = Path('/etc/systemd/system')
APP_SLUG = re.compile(r'[a-z][a-z0-9-]{0,31}\Z')
VERSION = re.compile(r'[0-9][0-9A-Za-z._-]{0,31}\Z')
MODULE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*){0,15}\Z')
CALLABLE = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,63}\Z')
PEAR_PACKAGE = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,63}\Z')
PERL_MODULE = re.compile(r'[A-Z][A-Za-z0-9_]*(?:::[A-Z][A-Za-z0-9_]*){0,15}\Z')


def _absolute(value, label, *, directory=False):
    if (not isinstance(value, str) or not value.startswith('/') or
            not re.fullmatch(r'/[A-Za-z0-9_./+@-]+', value)):
        raise ValueError(f'{label} must be an absolute path.')
    path = Path(value)
    if '..' in path.parts or (directory and path.name in ('', '.', '..')):
        raise ValueError(f'Invalid {label.lower()}.')
    return str(path)


def fallback(unit, binary, pool_dir, run_dir, web_user):
    """Return the legacy environment profile in capability-file shape."""
    if not isinstance(web_user, str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', web_user):
        raise ValueError('Invalid web server user.')
    profile = {
        'binary': _absolute(binary, 'PHP binary'),
        'unit': service_name(unit),
        'pool_dir': _absolute(str(pool_dir), 'PHP pool directory', directory=True),
        'run_dir': _absolute(run_dir, 'PHP run directory', directory=True),
    }
    match = re.search(r'([0-9]+\.[0-9]+)', unit + ' ' + binary)
    version = match.group(1) if match else 'default'
    return {'default_php': version, 'legacy_default': True, 'php': {version: profile}, 'node': {}, 'python': {},
            'pear': None, 'perl': None, 'web_user': web_user}


def service_name(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9@_.-]{1,128}(?:\.service)?', value):
        raise ValueError('Invalid system service name.')
    return value


def _runtime_map(raw, kind, required):
    values = raw.get(kind, {})
    if not isinstance(values, dict) or len(values) > 32:
        raise ValueError(f'Invalid {kind} runtime map.')
    result = {}
    for version, item in values.items():
        if not isinstance(version, str) or not VERSION.fullmatch(version) or not isinstance(item, dict):
            raise ValueError(f'Invalid {kind} runtime.')
        if set(item) != set(required):
            raise ValueError(f'{kind} {version} has unsupported fields.')
        result[version] = {key: (_absolute(value, f'{kind} {key}', directory=key.endswith('_dir'))
                                  if key != 'unit' else service_name(value))
                           for key, value in item.items()}
    return result


def _tool(raw, key):
    value = raw.get(key)
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {'binary'}:
        raise ValueError(f'Invalid {key} capability.')
    return {'binary': _absolute(value['binary'], f'{key} binary')}


def validate(raw, web_user):
    if not isinstance(web_user, str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', web_user):
        raise ValueError('Invalid web server user.')
    if not isinstance(raw, dict) or set(raw) - {'default_php', 'legacy_default', 'php', 'node', 'python', 'pear', 'perl'}:
        raise ValueError('Runtime capabilities contain unsupported fields.')
    php = _runtime_map(raw, 'php', ('binary', 'unit', 'pool_dir', 'run_dir'))
    node = _runtime_map(raw, 'node', ('binary',))
    python = _runtime_map(raw, 'python', ('binary',))
    default = raw.get('default_php')
    if not php or default not in php:
        raise ValueError('default_php must select a configured PHP runtime.')
    legacy = raw.get('legacy_default', False)
    if type(legacy) is not bool:
        raise ValueError('legacy_default must be on or off.')
    return {'default_php': default, 'legacy_default': legacy, 'php': php, 'node': node, 'python': python,
            'pear': _tool(raw, 'pear'), 'perl': _tool(raw, 'perl'), 'web_user': web_user}


def load(path, fallback_profile, web_user):
    """Load a small, root-controlled JSON file without following links."""
    path = Path(path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | getattr(os, 'O_NOFOLLOW', 0))
    except FileNotFoundError:
        return fallback_profile
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022 or info.st_size > 65536:
            raise ValueError('Runtime capabilities must be a small root-owned, non-writable regular file.')
        with os.fdopen(fd, encoding='utf-8') as source:
            fd = -1
            return validate(json.load(source), web_user)
    except json.JSONDecodeError as error:
        raise ValueError('Runtime capabilities contain invalid JSON.') from error
    finally:
        if fd >= 0:
            os.close(fd)


def php_version(value, capabilities):
    if value is None:
        return capabilities['default_php']
    if not isinstance(value, str) or value not in capabilities['php']:
        raise ValueError('Choose an installed PHP version.')
    return value


def php_socket(account, version, capabilities):
    version = php_version(version, capabilities)
    profile = capabilities['php'][version]
    suffix = '' if capabilities.get('legacy_default') and version == capabilities['default_php'] else '-' + version
    return str(Path(profile['run_dir']) / f'alma-{account}{suffix}.sock')


def php_pool_path(account, version, capabilities):
    version = php_version(version, capabilities)
    profile = capabilities['php'][version]
    suffix = '' if capabilities.get('legacy_default') and version == capabilities['default_php'] else '-' + version
    return Path(profile['pool_dir']) / f'alma-{account}{suffix}.conf'


def slug(value):
    if not isinstance(value, str) or not APP_SLUG.fullmatch(value):
        raise ValueError('App name must start with a letter and contain only lowercase letters, numbers or hyphens.')
    return value


def relative_file(value, suffix=None):
    if not isinstance(value, str) or len(value) > 256 or '\\' in value:
        raise ValueError('Invalid application entry file.')
    path = PurePosixPath(value)
    if (path.is_absolute() or not path.parts
            or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', part)
                   for part in path.parts)):
        raise ValueError('Application entry must be a safe file below public_html.')
    if suffix and path.suffix != suffix:
        raise ValueError(f'Application entry must be a {suffix} file.')
    return str(path)


def python_entry(value):
    if not isinstance(value, str) or value.count(':') != 1:
        raise ValueError('Python entry must use module:callable syntax.')
    module, callable_name = value.split(':')
    if not MODULE.fullmatch(module) or not CALLABLE.fullmatch(callable_name):
        raise ValueError('Python entry must use safe module:callable names.')
    return module, callable_name


def app_unit_name(account, app):
    slug(app)
    return f'almapanel-app-{account}-{app}.service'


def app_socket(account, app):
    slug(app)
    return f'/run/almapanel-app-{account}-{app}/app.sock'


def render_unit(account, app, definition, capabilities, root, runner):
    """Render a fixed-command unit. All interpolated fields are validated tokens/paths."""
    if not isinstance(account, str) or not re.fullmatch(r'[a-z][a-z0-9]{2,15}', account):
        raise ValueError('Invalid account name.')
    app = slug(app)
    kind = definition.get('runtime')
    version = definition.get('version')
    if kind not in ('node', 'python') or version not in capabilities[kind]:
        raise ValueError('Choose an installed Node or Python runtime.')
    binary = capabilities[kind][version]['binary']
    socket = app_socket(account, app)
    if kind == 'node':
        entry = relative_file(definition.get('entry'), '.js')
        command = f'{binary} {root}/{entry}'
    else:
        module, callable_name = python_entry(definition.get('entry'))
        command = f'{binary} -I {runner} {module} {callable_name} {socket}'
    user = 'ap_' + account
    return f"""[Unit]
Description=AlmaPanel tenant app {account}/{app}
After=network.target

[Service]
Type=simple
User={user}
Group={user}
WorkingDirectory={root}
ExecStart={command}
Environment=ALMA_APP_SOCKET={socket}
ExecStartPost=+/opt/almapanel/venv/bin/python -I {runner.with_name('app_socket_acl.py')} {account} {app} {capabilities['web_user']}
RuntimeDirectory=almapanel-app-{account}-{app}
RuntimeDirectoryMode=0700
UMask=0077
Restart=on-failure
RestartSec=3s
TimeoutStopSec=15s
NoNewPrivileges=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths={root.parent}
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX
RestrictSUIDSGID=yes
LockPersonality=yes

[Install]
WantedBy=multi-user.target
"""


def package(value, kind):
    pattern = PEAR_PACKAGE if kind == 'pear' else PERL_MODULE
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f'Invalid {kind} package name.')
    return value


def proxy_metadata(account, app):
    return {'kind': 'unix', 'socket': app_socket(account, app),
            'unit': app_unit_name(account, app)}
