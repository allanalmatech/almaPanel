# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Fixed tenant WSGI runner used by generated application units."""
import importlib
import os
from pathlib import Path
import socket
import sys
import re
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer


class UnixServer(WSGIServer):
    address_family = socket.AF_UNIX

    def server_bind(self):
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name = 'localhost'
        self.server_port = 0
        self.setup_environ()


class QuietHandler(WSGIRequestHandler):
    def setup(self):
        if not isinstance(self.client_address, tuple):
            self.client_address = ('local', 0)
        super().setup()

    def address_string(self):
        return 'local'


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 3:
        raise SystemExit('usage: wsgi_runner module callable socket')
    module_name, callable_name, socket_path = argv
    # Validation is repeated here so the unit cannot be repurposed by hand.
    module_pattern = r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*){0,15}'
    if (not re.fullmatch(module_pattern, module_name) or
            not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', callable_name)):
        raise SystemExit('invalid WSGI target')
    path = Path(socket_path)
    if (path.name != 'app.sock' or path.parent.parent != Path('/run') or
            not re.fullmatch(r'almapanel-app-[a-z][a-z0-9]{2,15}-[a-z][a-z0-9-]{0,31}', path.parent.name)):
        raise SystemExit('invalid socket path')
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    sys.path.insert(0, os.getcwd())
    app = getattr(importlib.import_module(module_name), callable_name)
    if not callable(app):
        raise SystemExit('WSGI target is not callable')
    server = UnixServer(str(path), QuietHandler)
    os.chmod(path, 0o600)
    server.set_app(app)
    server.serve_forever()


if __name__ == '__main__':
    main()
