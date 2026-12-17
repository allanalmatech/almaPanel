# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Git Version Control under the hosting UID: private repositories, deploy keys,
branches, history, deployment with atomic folder swaps and rollback.

Runs only inside the tenant file helper after the UID drop. Repository mirrors,
the deploy key and release copies live in the account's private panel-files
folder. Git never runs hooks, never reads tenant Git config, uses only HTTPS or
SSH to three providers with pinned host keys, and is time and size bounded.
"""
import ctypes
import json
import os
from pathlib import Path
import re
import resource
import secrets
import shutil
import subprocess
import time
from urllib.parse import urlsplit

if __package__:
    from . import file_tools as files
    from .deployments import BRANCH, HOSTS, SEGMENT, branch_name, source_repository
else:
    import file_tools as files
    from deployments import BRANCH, HOSTS, SEGMENT, branch_name, source_repository

KNOWN_HOSTS = (
    'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n'
    'gitlab.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAfuCHKVTjquxvt6CM6tdG4SLp1Btn/nOeHHE5UOzRdf\n'
    'bitbucket.org ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIazEu89wgQZ4bqs3d63QSMzYVa0MuJ2e2gKTKqu+UUO\n')
SSH_URL = re.compile(r'git@(github\.com|gitlab\.com|bitbucket\.org):([A-Za-z0-9][A-Za-z0-9._-]{0,99}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,99}){1,7})\Z')
REPO_NAME = re.compile(r'[a-z][a-z0-9-]{0,31}\Z')
COMMIT = re.compile(r'[a-f0-9]{40,64}\Z')
MAX_REPOS = 10
MAX_MIRROR_BYTES = 256 * 1024 * 1024
KEEP_RELEASES = 3
RENAME_EXCHANGE = 2


def repository_url(value):
    """HTTPS for public repositories, git@host:path for private ones over SSH."""
    if isinstance(value, str) and value.startswith('git@'):
        match = SSH_URL.fullmatch(value[:-4] if value.endswith('.git') else value) if len(value) <= 350 else None
        if not match:
            raise ValueError('Use git@github.com:owner/repository.git, or the GitLab or Bitbucket equivalent.')
        host, path = match.groups()
        if host in ('github.com', 'bitbucket.org') and path.count('/') != 1:
            raise ValueError('Use the provider’s owner/repository path.')
        return f'git@{host}:{path}.git'
    return source_repository(value)


def repo_name(value):
    if not isinstance(value, str) or not REPO_NAME.fullmatch(value):
        raise ValueError('Repository names use 1–32 lowercase letters, numbers and hyphens, starting with a letter.')
    return value


def deploy_path(value):
    parts = files.components(value)
    if not parts or any(part.startswith('.') for part in parts):
        raise ValueError('Choose a visible folder inside public_html for deployments.')
    return parts


class Store:
    """The account's private Git area: panel-files/git."""

    def __init__(self, private):
        try:
            os.mkdir('git', 0o700, dir_fd=private)
        except FileExistsError:
            pass
        self.fd = os.open('git', files.NOFOLLOW_DIR, dir_fd=private)
        # Child processes cannot see this descriptor, so resolve it once while it is open.
        self.path = Path(os.readlink(f'/proc/self/fd/{self.fd}'))
        for section in ('mirrors', 'releases'):
            try:
                os.mkdir(section, 0o700, dir_fd=self.fd)
            except FileExistsError:
                pass

    def close(self):
        os.close(self.fd)

    def read_index(self):
        try:
            fd = os.open('repos.json', files.NOFOLLOW_FILE, dir_fd=self.fd)
        except FileNotFoundError:
            return {}
        with os.fdopen(fd) as stream:
            files.regular(stream.fileno())
            data = json.loads(stream.read(200_000))
        return data if isinstance(data, dict) else {}

    def write_index(self, data):
        temporary = '.alma-' + secrets.token_hex(8)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream)
        os.replace(temporary, 'repos.json', src_dir_fd=self.fd, dst_dir_fd=self.fd)

    def key_paths(self):
        return self.path / 'deploy_key', self.path / 'deploy_key.pub'


def environment(store, url):
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': str(store.path), 'XDG_CONFIG_HOME': '/nonexistent',
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0',
           'GIT_PROTOCOL_FROM_USER': '0', 'GIT_ALLOW_PROTOCOL': 'https:ssh'}
    if url.startswith('git@'):
        known = store.path / 'known_hosts'
        if not known.exists() or known.read_text() != KNOWN_HOSTS:
            temporary = store.path / ('.alma-' + secrets.token_hex(8))
            temporary.write_text(KNOWN_HOSTS)
            temporary.replace(known)
        key = store.key_paths()[0]
        if not key.exists():
            raise ValueError('Create the deploy key first and add it to the repository as a read-only deploy key.')
        env['GIT_SSH_COMMAND'] = (f'/usr/bin/ssh -F /dev/null -i {key} -o IdentitiesOnly=yes -o BatchMode=yes '
                                  f'-o StrictHostKeyChecking=yes -o UserKnownHostsFile={known} '
                                  '-o ConnectTimeout=15 -o ServerAliveInterval=15')
    return env


def git(store, args, *, cwd, url='', stdout=subprocess.PIPE, timeout=110):
    command = ['/usr/bin/git', '-c', 'http.followRedirects=false', '-c', 'http.sslVerify=true',
               '-c', 'core.hooksPath=/dev/null', '-c', 'fetch.fsckObjects=true', '-c', 'protocol.file.allow=never',
               '-c', 'core.symlinks=false', *args]
    try:
        result = subprocess.run(command, cwd=cwd, stdout=stdout, stderr=subprocess.PIPE, timeout=timeout,
                                check=True, env=environment(store, url))
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b'').decode('utf-8', 'replace')
        if 'Permission denied (publickey)' in detail or 'Repository not found' in detail or 'Authentication failed' in detail:
            raise ValueError('The provider refused access. For a private repository, add the deploy key as a read-only deploy key.') from None
        if 'Host key verification failed' in detail:
            raise ValueError('The provider’s SSH host key did not match the pinned key.') from None
        if "couldn't find remote ref" in detail or 'not our ref' in detail:
            raise ValueError('That branch was not found in the repository.') from None
        raise ValueError('Git could not complete the operation. Check the URL, branch and deploy key.') from None
    except (OSError, subprocess.SubprocessError):
        raise ValueError('Git did not finish within its time limit.') from None
    return (result.stdout or b'').decode('utf-8', 'replace').strip()


def tree_bytes(path):
    total = 0
    for parent, directories, names in os.walk(path):
        for item in names:
            try:
                total += os.lstat(os.path.join(parent, item)).st_size
            except OSError:
                pass
    return total


def deploy_key(store, create):
    private, public = store.key_paths()
    if not public.exists():
        if not create:
            return None
        try:
            subprocess.run(['/usr/bin/ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'almapanel-deploy',
                            '-f', str(private)], check=True, timeout=20, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env={'PATH': '/usr/bin:/bin', 'HOME': str(store.path)})
        except (OSError, subprocess.SubprocessError):
            raise ValueError('The deploy key could not be generated.') from None
    text = public.read_text().strip()
    if not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/]{68} almapanel-deploy', text):
        raise ValueError('The stored deploy key is invalid. Remove it and create a new one.')
    fingerprint = subprocess.run(['/usr/bin/ssh-keygen', '-l', '-E', 'sha256', '-f', str(public)], capture_output=True,
                                 text=True, timeout=10, check=True).stdout.split()[1]
    return {'public_key': text, 'fingerprint': fingerprint}


def summary(store, name, item):
    mirror = store.path / 'mirrors' / f'{name}.git'
    result = {**item, 'name': name, 'branches': [], 'commits': []}
    if not mirror.is_dir():
        return result
    try:
        output = git(store, ['for-each-ref', '--format=%(refname:short)', 'refs/heads/'], cwd=mirror)
        result['branches'] = [line for line in output.splitlines() if BRANCH.fullmatch(line)][:100]
        log = git(store, ['log', '-20', '--format=%H%x1f%an%x1f%at%x1f%s', 'refs/heads/' + item['branch'], '--'], cwd=mirror)
        for line in log.splitlines():
            commit, author, when, subject = (line.split('\x1f') + ['', '', '', ''])[:4]
            if COMMIT.fullmatch(commit):
                result['commits'].append({'commit': commit, 'author': author[:120], 'time': int(when or 0),
                                          'subject': subject[:200]})
    except ValueError:
        pass
    releases = store.path / 'releases' / name
    result['releases'] = sorted(entry.name for entry in releases.iterdir() if COMMIT.fullmatch(entry.name.split('-')[-1])) \
        if releases.is_dir() else []
    return result


def fetch(store, name, item):
    mirror = store.path / 'mirrors' / f'{name}.git'
    if not mirror.is_dir():
        mirror.mkdir(mode=0o700)
        git(store, ['init', '--bare', '--template='], cwd=mirror)
    git(store, ['fetch', '--prune', '--no-tags', '--no-recurse-submodules', '--depth=100',
                item['url'], '+refs/heads/*:refs/heads/*'], cwd=mirror, url=item['url'])
    if tree_bytes(mirror) > MAX_MIRROR_BYTES:
        shutil.rmtree(mirror)
        raise ValueError('The repository exceeds the 256 MiB mirror limit.')


def exchange(parent, first, second):
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    if rename(parent, os.fsencode(first), parent, os.fsencode(second), RENAME_EXCHANGE) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def publish(root, store, name, item, staged_name):
    """Swap the staged folder into place and keep the previous one as a release."""
    parts = item['path_parts']
    releases = store.path / 'releases' / name
    releases.mkdir(mode=0o700, exist_ok=True)
    with files.folder(root, parts[:-1]) as parent:
        current = files.stat_entry(parent, parts[-1])
        if current is None:
            files.move_entry(parent, staged_name, parent, parts[-1])
            return
        import stat as stat_module
        if not stat_module.S_ISDIR(current.st_mode) or not item.get('deployed'):
            raise ValueError('The deployment folder already exists and was not created by this repository. Choose a new folder.')
        exchange(parent, staged_name, parts[-1])
        old = f"{time.time_ns()}-{item['deployed']}"
        with files.folder(store.fd, ['releases', name]) as target:
            if files.stat_entry(target, old) is not None:
                shutil.rmtree(old, dir_fd=target)
            files.move_entry(parent, staged_name, target, old)
            kept = sorted(entry for entry in os.listdir(target) if COMMIT.fullmatch(entry.split('-')[-1]))
            for entry in kept[:-KEEP_RELEASES]:
                shutil.rmtree(entry, dir_fd=target)


def deploy(root, store, name, item, commit):
    mirror = store.path / 'mirrors' / f'{name}.git'
    if not mirror.is_dir():
        raise ValueError('Update the repository before deploying.')
    resolved = git(store, ['rev-parse', '--verify', (commit or 'refs/heads/' + item['branch']) + '^{commit}'], cwd=mirror)
    if not COMMIT.fullmatch(resolved):
        raise ValueError('Invalid commit.')
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    limit = files.MAX_BYTES + 2 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_FSIZE, (min(soft, limit) if soft >= 0 else limit, hard))
    archive = f'.alma-{secrets.token_hex(8)}.zip'
    with open(store.path / archive, 'xb') as stream:
        git(store, ['archive', '--format=zip', resolved], cwd=mirror, stdout=stream)
    staged = '.alma-git-' + secrets.token_hex(8)
    try:
        files.extract_zip(store.fd, [archive], root, item['path_parts'][:-1] + [staged])
        try:
            publish(root, store, name, item, staged)
        except BaseException:
            with files.folder(root, item['path_parts'][:-1]) as parent:
                if files.stat_entry(parent, staged) is not None:
                    shutil.rmtree(staged, dir_fd=parent)
            raise
    finally:
        os.unlink(archive, dir_fd=store.fd)
    return resolved


def rollback(root, store, name, item, release):
    if not isinstance(release, str) or not re.fullmatch(r'[0-9]{1,20}-[a-f0-9]{40,64}', release):
        raise ValueError('Choose a kept release.')
    parts = item['path_parts']
    staged = '.alma-git-' + secrets.token_hex(8)
    with files.folder(store.fd, ['releases', name]) as source, files.folder(root, parts[:-1]) as parent:
        if files.stat_entry(source, release) is None:
            raise ValueError('That release is no longer kept.')
        files.move_entry(source, release, parent, staged)
    publish(root, store, name, item, staged)
    return release.split('-', 1)[1]


def operate(root, private, request):
    action = request.get('action')
    store = Store(private)
    try:
        index = store.read_index()
        if action == 'git_vc_list':
            return {'key': deploy_key(store, False), 'repositories': [summary(store, name, item) for name, item in sorted(index.items())]}
        if action == 'git_vc_key':
            return {'key': deploy_key(store, True), 'message': 'Deploy key ready. Add it to the repository as a read-only deploy key.'}
        name = repo_name(request.get('name'))
        if action == 'git_vc_add':
            if name in index or len(index) >= MAX_REPOS:
                raise ValueError('That name is in use or the account has 10 repositories.')
            url = repository_url(request.get('url'))
            path = deploy_path(request.get('path'))
            if any(other['path_parts'] == path for other in index.values()):
                raise ValueError('Another repository already deploys to that folder.')
            item = {'url': url, 'branch': branch_name(request.get('branch') or 'main'), 'path': '/'.join(path),
                    'path_parts': path, 'deployed': None, 'private': url.startswith('git@')}
            fetch(store, name, item)
            index[name] = item
            store.write_index(index)
            return {'message': 'Repository added. Deploy it when you are ready.', 'repository': summary(store, name, item)}
        if name not in index:
            raise ValueError('Repository not found.')
        item = index[name]
        item['path_parts'] = deploy_path(item['path'])
        if action == 'git_vc_fetch':
            fetch(store, name, item)
            return {'message': 'Repository updated from the remote.', 'repository': summary(store, name, item)}
        if action == 'git_vc_branch':
            branch = branch_name(request.get('branch'))
            mirror = store.path / 'mirrors' / f'{name}.git'
            git(store, ['rev-parse', '--verify', 'refs/heads/' + branch], cwd=mirror)
            item['branch'] = branch
            store.write_index(index)
            return {'message': f'Deployments now use {branch}.', 'repository': summary(store, name, item)}
        if action == 'git_vc_deploy':
            commit = request.get('commit') or None
            if commit is not None and not COMMIT.fullmatch(str(commit)):
                raise ValueError('Invalid commit.')
            item['deployed'] = deploy(root, store, name, item, commit)
            store.write_index(index)
            return {'message': f"Deployed {item['deployed'][:12]} to {item['path']}.", 'commit': item['deployed']}
        if action == 'git_vc_rollback':
            item['deployed'] = rollback(root, store, name, item, request.get('release'))
            store.write_index(index)
            return {'message': f"Rolled back to {item['deployed'][:12]}.", 'commit': item['deployed']}
        if action == 'git_vc_remove':
            if request.get('confirm') != name:
                raise ValueError('Type the repository name to confirm.')
            for folder in (store.path / 'mirrors' / f'{name}.git', store.path / 'releases' / name):
                if folder.is_dir() and not folder.is_symlink():
                    shutil.rmtree(folder)
            del index[name]
            store.write_index(index)
            return {'message': 'Repository removed. Deployed files were left in place.'}
        raise ValueError('Git operation not allowed.')
    finally:
        store.close()


ACTIONS = {'git_vc_list', 'git_vc_key', 'git_vc_add', 'git_vc_fetch', 'git_vc_branch', 'git_vc_deploy',
           'git_vc_rollback', 'git_vc_remove'}
