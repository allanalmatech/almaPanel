# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Web Disk: a small WebDAV server that runs as one hosting account's UID.

Started by almapanel-webdisk-ACCOUNT.service on a Unix socket that only the web
server can reach. Nginx terminates TLS and checks Basic credentials, then
proxies here with X-Forwarded-Prefix. Every path is opened component by
component with O_NOFOLLOW, names beginning with .alma- are reserved, and
writes are staged and renamed into place.

Usage: python3 -I webdav_server.py ROOT SOCKET
"""
from datetime import datetime, timezone
from email.utils import formatdate
import errno
import http.server
import mimetypes
import os
import secrets
import shutil
import socketserver
import stat
import sys
from urllib.parse import quote, unquote, urlsplit
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import file_tools  # noqa: E402

MAX_PUT = 1024 * 1024 * 1024
CHUNK = 256 * 1024


def parts_of(path):
    text = unquote(urlsplit(path).path)
    return file_tools.components(text.strip('/')) if text.strip('/') else []


def etag(info):
    return f'"{info.st_ino:x}-{info.st_size:x}-{int(info.st_mtime_ns):x}"'


def entry_xml(href, info, name):
    collection = stat.S_ISDIR(info.st_mode)
    modified = formatdate(info.st_mtime, usegmt=True)
    created = datetime.fromtimestamp(info.st_ctime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    props = [f'<D:displayname>{escape(name)}</D:displayname>', f'<D:getlastmodified>{modified}</D:getlastmodified>',
             f'<D:creationdate>{created}</D:creationdate>',
             '<D:supportedlock><D:lockentry><D:lockscope><D:exclusive/></D:lockscope><D:locktype><D:write/></D:locktype></D:lockentry></D:supportedlock>']
    if collection:
        props.append('<D:resourcetype><D:collection/></D:resourcetype>')
    else:
        kind = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        props += ['<D:resourcetype/>', f'<D:getcontentlength>{info.st_size}</D:getcontentlength>',
                  f'<D:getcontenttype>{escape(kind)}</D:getcontenttype>', f'<D:getetag>{etag(info)}</D:getetag>']
    return (f'<D:response><D:href>{escape(href)}</D:href><D:propstat><D:prop>{"".join(props)}</D:prop>'
            '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>')


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'almaPanel-WebDisk'
    sys_version = ''

    def address_string(self):
        return 'nginx'

    def log_message(self, format, *args):
        pass

    @property
    def prefix(self):
        value = self.headers.get('X-Forwarded-Prefix', '')
        return value if value.startswith('/') and '..' not in value and len(value) < 64 else ''

    def href(self, parts, collection):
        path = self.prefix + '/' + '/'.join(quote(part) for part in parts)
        return path + ('/' if collection and not path.endswith('/') else '')

    def reply(self, status, body=b'', headers=None, kind='text/plain; charset=utf-8'):
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        if body is not None:
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if body and self.command != 'HEAD':
            self.wfile.write(body)

    def discard_body(self):
        length = int(self.headers.get('Content-Length') or 0)
        while length > 0:
            length -= len(self.rfile.read(min(length, CHUNK)) or b'x' * length)

    def locate(self, path=None):
        parts = parts_of(path or self.path)
        root = self.server.root_fd
        if not parts:
            return parts, os.dup(root), None, os.fstat(root)
        parent = file_tools.directory(root, parts[:-1])
        return parts, parent, parts[-1], file_tools.stat_entry(parent, parts[-1])

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except (ValueError, OSError) as error:
            # Symbolic links (ELOOP), missing parents and invalid names never reach data.
            self.close_connection = True
            status, text = ((403, b'Permission denied.\n') if isinstance(error, PermissionError) else
                            (404, b'Not found.\n') if getattr(error, 'errno', None) in (errno.ELOOP, errno.ENOENT) else
                            (409, b'Invalid path or conflicting entry.\n'))
            try:
                self.reply(status, text)
            except OSError:
                pass

    def do_OPTIONS(self):
        self.reply(200, b'', {'DAV': '1, 2', 'MS-Author-Via': 'DAV',
                               'Allow': 'OPTIONS, GET, HEAD, PUT, DELETE, MKCOL, COPY, MOVE, PROPFIND, PROPPATCH, LOCK, UNLOCK'})

    def do_PROPFIND(self):
        self.discard_body()
        depth = self.headers.get('Depth', '1')
        if depth not in ('0', '1'):
            return self.reply(403, b'Depth infinity is not supported.\n')
        parts, parent, leaf, info = self.locate()
        try:
            if info is None:
                return self.reply(404, b'Not found.\n')
            collection = stat.S_ISDIR(info.st_mode)
            responses = [entry_xml(self.href(parts, collection), info, parts[-1] if parts else '/')]
            if collection and depth == '1':
                fd = os.open(leaf, file_tools.NOFOLLOW_DIR, dir_fd=parent) if leaf else os.dup(parent)
                try:
                    for name in sorted(os.listdir(fd))[:file_tools.MAX_ENTRIES]:
                        if name.startswith('.alma-'):
                            continue
                        child = file_tools.stat_entry(fd, name)
                        if child and (stat.S_ISDIR(child.st_mode) or stat.S_ISREG(child.st_mode)):
                            responses.append(entry_xml(self.href(parts + [name], stat.S_ISDIR(child.st_mode)), child, name))
                finally:
                    os.close(fd)
            body = ('<?xml version="1.0" encoding="utf-8"?>\n<D:multistatus xmlns:D="DAV:">' + ''.join(responses) +
                    '</D:multistatus>').encode()
            self.reply(207, body, kind='application/xml; charset=utf-8')
        finally:
            os.close(parent)

    def do_PROPPATCH(self):
        # Clients set times and attributes this server does not store. Report success
        # for the resource so Windows and macOS continue the copy.
        self.discard_body()
        parts, parent, leaf, info = self.locate()
        os.close(parent)
        if info is None:
            return self.reply(404, b'Not found.\n')
        body = (f'<?xml version="1.0" encoding="utf-8"?>\n<D:multistatus xmlns:D="DAV:"><D:response><D:href>'
                f'{escape(self.href(parts, stat.S_ISDIR(info.st_mode)))}</D:href><D:propstat><D:prop/>'
                '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>').encode()
        self.reply(207, body, kind='application/xml; charset=utf-8')

    def do_GET(self):
        parts, parent, leaf, info = self.locate()
        try:
            if info is None:
                return self.reply(404, b'Not found.\n')
            if stat.S_ISDIR(info.st_mode):
                return self.reply(200, b'This is a Web Disk folder. Open it with a WebDAV client.\n')
            fd = os.open(leaf, file_tools.NOFOLLOW_FILE, dir_fd=parent)
            with os.fdopen(fd, 'rb') as source:
                details = file_tools.regular(source.fileno())
                self.send_response(200)
                self.send_header('Content-Type', mimetypes.guess_type(leaf)[0] or 'application/octet-stream')
                self.send_header('Content-Length', str(details.st_size))
                self.send_header('ETag', etag(details))
                self.send_header('Last-Modified', formatdate(details.st_mtime, usegmt=True))
                self.end_headers()
                if self.command != 'HEAD':
                    shutil.copyfileobj(source, self.wfile, CHUNK)
        finally:
            os.close(parent)

    do_HEAD = do_GET

    def do_PUT(self):
        length = self.headers.get('Content-Length')
        if length is None or not length.isdigit() or int(length) > MAX_PUT:
            self.close_connection = True
            return self.reply(411 if length is None else 413, b'A Content-Length of at most 1 GiB is required.\n')
        parts, parent, leaf, info = self.locate()
        try:
            if not leaf:
                self.discard_body()
                return self.reply(405, b'Choose a file name.\n')
            if info is not None and not stat.S_ISREG(info.st_mode):
                self.discard_body()
                return self.reply(405, b'A folder already uses this name.\n')
            temporary = '.alma-' + secrets.token_hex(12)
            remaining = int(length)
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640, dir_fd=parent)
            try:
                with os.fdopen(fd, 'wb') as target:
                    while remaining:
                        data = self.rfile.read(min(remaining, CHUNK))
                        if not data:
                            raise ConnectionError('Upload ended early.')
                        target.write(data)
                        remaining -= len(data)
                os.replace(temporary, leaf, src_dir_fd=parent, dst_dir_fd=parent)
            except BaseException:
                file_tools.unlink_if_present(parent, temporary)
                raise
            self.reply(204 if info else 201, b'' if info else b'Created.\n')
        finally:
            os.close(parent)

    def do_MKCOL(self):
        if int(self.headers.get('Content-Length') or 0):
            self.discard_body()
            return self.reply(415, b'MKCOL bodies are not supported.\n')
        parts, parent, leaf, info = self.locate()
        try:
            if not leaf:
                return self.reply(405, b'The root exists.\n')
            if info is not None:
                return self.reply(405, b'Already exists.\n')
            os.mkdir(leaf, 0o750, dir_fd=parent)
            self.reply(201, b'Created.\n')
        finally:
            os.close(parent)

    def remove(self, parent, leaf, info):
        if stat.S_ISDIR(info.st_mode):
            shutil.rmtree(leaf, dir_fd=parent)
        else:
            os.unlink(leaf, dir_fd=parent)

    def do_DELETE(self):
        parts, parent, leaf, info = self.locate()
        try:
            if not leaf:
                return self.reply(403, b'The Web Disk root cannot be deleted.\n')
            if info is None:
                return self.reply(404, b'Not found.\n')
            self.remove(parent, leaf, info)
            self.reply(204, b'')
        finally:
            os.close(parent)

    def destination(self):
        value = self.headers.get('Destination', '')
        path = urlsplit(value).path
        prefix = self.prefix
        if prefix and path.startswith(prefix):
            path = path[len(prefix):]
        return path

    def transfer(self, move):
        source_parts, source_parent, source_leaf, info = self.locate()
        try:
            if not source_leaf or info is None:
                return self.reply(404 if info is None else 403, b'Source not found.\n')
            target_parts, target_parent, target_leaf, existing = self.locate(self.destination())
            try:
                if not target_leaf:
                    return self.reply(403, b'Choose a destination inside the Web Disk.\n')
                if target_parts[:len(source_parts)] == source_parts:
                    return self.reply(403, b'A folder cannot be copied or moved into itself.\n')
                if existing is not None:
                    if self.headers.get('Overwrite', 'T').upper() == 'F':
                        return self.reply(412, b'Destination exists.\n')
                    self.remove(target_parent, target_leaf, existing)
                if move:
                    os.rename(source_leaf, target_leaf, src_dir_fd=source_parent, dst_dir_fd=target_parent)
                elif stat.S_ISDIR(info.st_mode):
                    file_tools.copy_tree(self.server.root_fd, source_parts, target_parts)
                else:
                    file_tools.copy_file(self.server.root_fd, source_parts, target_parts)
                self.reply(204 if existing else 201, b'' if existing else b'Created.\n')
            finally:
                os.close(target_parent)
        finally:
            os.close(source_parent)

    def do_MOVE(self):
        self.transfer(True)

    def do_COPY(self):
        self.transfer(False)

    def do_LOCK(self):
        # Advisory only: clients such as Windows Explorer and macOS Finder require a
        # lock token before writing. Locks are not enforced between clients.
        self.discard_body()
        token = 'opaquelocktoken:' + secrets.token_hex(16)
        body = ('<?xml version="1.0" encoding="utf-8"?>\n<D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock>'
                '<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope><D:depth>0</D:depth>'
                f'<D:timeout>Second-3600</D:timeout><D:locktoken><D:href>{token}</D:href></D:locktoken>'
                '</D:activelock></D:lockdiscovery></D:prop>').encode()
        self.reply(200, body, {'Lock-Token': f'<{token}>'}, kind='application/xml; charset=utf-8')

    def do_UNLOCK(self):
        self.reply(204, b'')


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, root, path):
        self.root_fd = os.open(root, file_tools.NOFOLLOW_DIR)
        super().__init__(path, Handler)


def main(argv):
    if len(argv) != 3:
        raise SystemExit('usage: webdav_server.py ROOT SOCKET')
    if os.geteuid() == 0:
        raise SystemExit('Web Disk must run as the hosting account.')
    os.umask(0o027)
    socket_path = argv[2]
    if os.path.exists(socket_path):
        os.unlink(socket_path)
    with Server(argv[1], socket_path) as server:
        server.serve_forever()


if __name__ == '__main__':
    main(sys.argv)
