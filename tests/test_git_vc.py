# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Git Version Control: URL rules, deploy key, deployments, release retention and rollback."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from agent import git_vc

GIT = shutil.which('git')


def sh(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True,
                   env={'PATH': '/usr/bin:/bin', 'HOME': cwd, 'GIT_CONFIG_GLOBAL': '/dev/null',
                        'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.com',
                        'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.com'})


class Urls(unittest.TestCase):
    def test_accepted(self):
        self.assertEqual(git_vc.repository_url('git@github.com:owner/site.git'), 'git@github.com:owner/site.git')
        self.assertEqual(git_vc.repository_url('git@gitlab.com:group/sub/site'), 'git@gitlab.com:group/sub/site.git')
        self.assertEqual(git_vc.repository_url('https://github.com/owner/site'), 'https://github.com/owner/site.git')

    def test_rejected(self):
        for bad in ('git@evil.example:owner/site.git', 'git@github.com:owner/sub/site.git', 'git@github.com:/etc/passwd',
                    'ssh://git@github.com/owner/site.git', 'git@github.com:owner/site.git;id', 'file:///tmp/x',
                    'https://github.com/owner/site?x=1', 'ext::sh -c id', 'git@github.com:-oProxyCommand=x/y'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                git_vc.repository_url(bad)
        for bad in ('Site', '1site', 'a' * 33, '../x'):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                git_vc.repo_name(bad)
        for bad in ('', '.hidden', 'a/../b', '/abs'):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                git_vc.deploy_path(bad)


@unittest.skipUnless(GIT and shutil.which('ssh-keygen'), 'git and ssh-keygen are required')
class Deployments(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        base = Path(self.folder.name)
        self.public, self.private, self.work = base / 'public_html', base / 'panel-files', base / 'work'
        for path in (self.public, self.private, self.work):
            path.mkdir()
        sh(GIT, 'init', '-q', '-b', 'main', cwd=str(self.work))
        self.commit('index.html', 'one')
        store = git_vc.Store(os.open(self.private, os.O_RDONLY))
        self.mirror = store.path / 'mirrors' / 'site.git'
        store.close()
        self.mirror = self.private / 'git' / 'mirrors' / 'site.git'
        sh(GIT, 'clone', '-q', '--bare', str(self.work), str(self.mirror), cwd=str(base))
        (self.private / 'git' / 'repos.json').write_text(json.dumps({'site': {
            'url': 'https://github.com/owner/site.git', 'branch': 'main', 'path': 'app', 'path_parts': ['app'],
            'deployed': None, 'private': False}}))
        self.root = os.open(self.public, os.O_RDONLY | os.O_DIRECTORY)
        self.priv = os.open(self.private, os.O_RDONLY | os.O_DIRECTORY)

    def tearDown(self):
        os.close(self.root)
        os.close(self.priv)
        self.folder.cleanup()

    def commit(self, name, text):
        (self.work / name).write_text(text)
        sh(GIT, 'add', '.', cwd=str(self.work))
        sh(GIT, 'commit', '-q', '-m', 'update ' + text, cwd=str(self.work))

    def push(self):
        sh(GIT, 'push', '-q', str(self.mirror), 'main', cwd=str(self.work))

    def op(self, **request):
        return git_vc.operate(self.root, self.priv, request)

    def test_list_reports_history(self):
        listing = self.op(action='git_vc_list')
        repo = listing['repositories'][0]
        self.assertEqual(repo['branches'], ['main'])
        self.assertEqual(repo['commits'][0]['subject'], 'update one')
        self.assertIsNone(listing['key'])

    def test_deploy_swap_retention_and_rollback(self):
        first = self.op(action='git_vc_deploy', name='site')['commit']
        self.assertEqual((self.public / 'app' / 'index.html').read_text(), 'one')
        for text in ('two', 'three', 'four', 'five'):
            self.commit('index.html', text)
            self.push()
            self.op(action='git_vc_deploy', name='site')
        self.assertEqual((self.public / 'app' / 'index.html').read_text(), 'five')
        releases = self.op(action='git_vc_list')['repositories'][0]['releases']
        self.assertEqual(len(releases), git_vc.KEEP_RELEASES)
        self.assertNotIn(first, ' '.join(releases))  # oldest release pruned
        self.op(action='git_vc_rollback', name='site', release=releases[-1])
        self.assertEqual((self.public / 'app' / 'index.html').read_text(), 'four')
        self.assertFalse([entry for entry in os.listdir(self.public) if entry.startswith('.alma-')])

    def test_deploy_specific_commit_and_refuses_foreign_folder(self):
        old = self.op(action='git_vc_list')['repositories'][0]['commits'][0]['commit']
        self.commit('index.html', 'two')
        self.push()
        self.op(action='git_vc_deploy', name='site', commit=old)
        self.assertEqual((self.public / 'app' / 'index.html').read_text(), 'one')
        index = json.loads((self.private / 'git' / 'repos.json').read_text())
        index['site']['deployed'] = None
        (self.private / 'git' / 'repos.json').write_text(json.dumps(index))
        with self.assertRaises(ValueError):
            self.op(action='git_vc_deploy', name='site')
        self.assertEqual((self.public / 'app' / 'index.html').read_text(), 'one')
        self.assertFalse([entry for entry in os.listdir(self.public) if entry.startswith('.alma-')])

    def test_deploy_key_is_generated_once(self):
        first = self.op(action='git_vc_key')['key']
        self.assertTrue(first['public_key'].startswith('ssh-ed25519 '))
        self.assertTrue(first['fingerprint'].startswith('SHA256:'))
        self.assertEqual(self.op(action='git_vc_key')['key'], first)
        self.assertEqual(oct((self.private / 'git' / 'deploy_key').stat().st_mode & 0o777), '0o600')

    def test_remove_keeps_deployed_files(self):
        self.op(action='git_vc_deploy', name='site')
        with self.assertRaises(ValueError):
            self.op(action='git_vc_remove', name='site', confirm='nope')
        self.op(action='git_vc_remove', name='site', confirm='site')
        self.assertTrue((self.public / 'app' / 'index.html').exists())
        self.assertFalse(self.mirror.exists())


if __name__ == '__main__':
    unittest.main()
