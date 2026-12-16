# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Web Disk: the WebDAV server over a real Unix socket, and generated unit/Nginx text."""
import http.client
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest

from agent import webdav_server, webdisk


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__('localhost', timeout=10)
        self.socket_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(self.socket_path)


class Server(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        base = Path(self.folder.name)
        self.root = base / 'public_html'
        self.root.mkdir()
        (self.root / 'index.html').write_text('hello')
        (base / 'secret').write_text('outside')
        os.symlink(base / 'secret', self.root / 'link')
        self.path = str(base / 'dav.sock')
        self.server = webdav_server.Server(str(self.root), self.path)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        os.close(self.server.root_fd)
        self.folder.cleanup()

    def call(self, method, path, body=None, headers=None):
        connection = UnixConnection(self.path)
        connection.request(method, path, body=body, headers={'X-Forwarded-Prefix': '/dax', **(headers or {})})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data, response

    def test_propfind_lists_root_with_prefix_and_skips_symlinks(self):
        status, body, _ = self.call('PROPFIND', '/', headers={'Depth': '1'})
        self.assertEqual(status, 207)
        self.assertIn(b'<D:href>/dax/</D:href>', body)
        self.assertIn(b'<D:href>/dax/index.html</D:href>', body)
        self.assertNotIn(b'link', body)
        self.assertEqual(self.call('PROPFIND', '/', headers={'Depth': 'infinity'})[0], 403)

    def test_put_get_mkcol_move_copy_delete(self):
        self.assertEqual(self.call('MKCOL', '/docs')[0], 201)
        self.assertEqual(self.call('MKCOL', '/docs')[0], 405)
        self.assertEqual(self.call('PUT', '/docs/a.txt', b'one')[0], 201)
        self.assertEqual(self.call('PUT', '/docs/a.txt', b'two')[0], 204)
        status, body, response = self.call('GET', '/docs/a.txt')
        self.assertEqual((status, body), (200, b'two'))
        self.assertTrue(response.getheader('ETag'))
        self.assertEqual(self.call('COPY', '/docs/a.txt', headers={'Destination': 'https://h:2078/dax/docs/b.txt'})[0], 201)
        self.assertEqual(self.call('MOVE', '/docs/b.txt', headers={'Destination': '/dax/c.txt'})[0], 201)
        self.assertEqual((self.root / 'c.txt').read_text(), 'two')
        self.assertEqual(self.call('MOVE', '/c.txt', headers={'Destination': '/dax/docs/a.txt', 'Overwrite': 'F'})[0], 412)
        self.assertEqual(self.call('COPY', '/docs', headers={'Destination': '/dax/docs/inner'})[0], 403)
        self.assertEqual(self.call('DELETE', '/docs')[0], 204)
        self.assertFalse((self.root / 'docs').exists())
        self.assertEqual(self.call('DELETE', '/')[0], 403)

    def test_escapes_are_refused(self):
        for path in ('/../secret', '/link', '/link/x', '/.alma-tmp'):
            with self.subTest(path=path):
                status, body, _ = self.call('GET', path)
                self.assertIn(status, (404, 409))
                self.assertNotIn(b'outside', body)
        self.assertIn(self.call('PUT', '/link', b'x')[0], (405, 409))
        self.assertEqual((Path(self.folder.name) / 'secret').read_text(), 'outside')
        self.assertIn(self.call('MOVE', '/index.html', headers={'Destination': '/dax/../moved'})[0], (403, 409))
        self.assertTrue((self.root / 'index.html').exists())

    def test_lock_and_options(self):
        status, body, response = self.call('LOCK', '/index.html', b'<lockinfo/>')
        self.assertEqual(status, 200)
        self.assertTrue(response.getheader('Lock-Token').startswith('<opaquelocktoken:'))
        self.assertEqual(self.call('UNLOCK', '/index.html')[0], 204)
        self.assertEqual(self.call('OPTIONS', '/')[2].getheader('DAV'), '1, 2')

    def test_put_requires_length(self):
        connection = UnixConnection(self.path)
        connection.putrequest('PUT', '/x.txt')
        connection.endheaders()
        self.assertEqual(connection.getresponse().status, 411)


class Rendering(unittest.TestCase):
    def test_unit_runs_as_account_with_folder(self):
        unit = webdisk.render_unit('dax', {'username': 'me', 'folder': 'site'}, 'www-data', python='/usr/bin/python3')
        self.assertIn('User=ap_dax\n', unit)
        self.assertIn('webdav_server.py /srv/almapanel/accounts/dax/public_html/site /run/almapanel-webdisk-dax/dav.sock', unit)
        self.assertIn('app_socket_acl.py --webdisk dax www-data', unit)
        self.assertIn('ReadWritePaths=/srv/almapanel/accounts/dax/public_html\n', unit)

    def test_location_and_folder_rules(self):
        location = webdisk.render_location('dax')
        self.assertIn('auth_basic_user_file /etc/almapanel/webdisk/auth/dax;', location)
        self.assertIn('proxy_pass http://unix:/run/almapanel-webdisk-dax/dav.sock:/;', location)
        for bad in ('../x', '.hidden', '/abs', 'a b'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                webdisk.folder(bad)


if __name__ == '__main__':
    unittest.main()
