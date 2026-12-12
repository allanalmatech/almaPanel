# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Submission-only Milter: authorize the visible From using Postfix's SASL macro."""
import os
import re
import socketserver
import struct
import threading

LISTEN = '/run/almapanel-dkim-guard/milter.sock'
LIMIT = 65536
NO_BODY = 0x10
AUTH = re.compile(rb'[a-z0-9._-]+@[a-z0-9.-]+')
MAILBOX = rb'([a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+)'
ANGLE = re.compile(rb'(?:[^"<>@,;:()\[\]\\\x00-\x08\x0a-\x1f\x7f]*|'
                   rb'"[^"<>@\\\x00-\x08\x0a-\x1f\x7f]*"[ \t]*)<' + MAILBOX + rb'>')


def authorized(auth, fields):
    if not AUTH.fullmatch(auth) or len(fields) != 1:
        return False
    value = re.sub(rb'\r?\n[ \t]+', b' ', fields[0]).strip(b' \t')
    match = re.fullmatch(MAILBOX, value) or ANGLE.fullmatch(value)
    return bool(match and match[1].lower() == auth)


class Filter(socketserver.StreamRequestHandler):
    def send(self, data):
        self.wfile.write(struct.pack('!I', len(data)) + data)

    def handle(self):
        self.request.settimeout(360)
        pending = auth = b''
        fields = []
        accepted = False
        while True:
            size = self.rfile.read(4)
            if len(size) != 4:
                return
            length, = struct.unpack('!I', size)
            if not 1 <= length <= LIMIT + 1:
                return
            packet = self.rfile.read(length)
            if len(packet) != length:
                return
            command, data = packet[:1], packet[1:]
            if command == b'O':  # negotiate Milter v2, no message modification
                if len(data) != 12 or struct.unpack('!I', data[:4])[0] < 2:
                    return
                _, _, offered = struct.unpack('!III', data)
                self.send(b'O' + struct.pack('!III', 2, 0, offered & NO_BODY))
                continue
            if command == b'D':  # macros provided by Postfix, never by the SMTP client
                if data[:1] == b'M':
                    values = data[1:].split(b'\0')
                    pairs = dict(zip(values[::2], values[1::2]))
                    pending = pairs.get(b'{auth_authen}', b'')
                continue  # no reply to macro, abort or quit frames
            if command == b'A':
                pending = auth = b''
                fields.clear()
                accepted = False
                continue
            if command in (b'Q', b'K'):
                return
            reply = b'c'
            if command == b'M':
                auth, pending = pending, b''
                fields.clear()
                accepted = False
            elif command == b'L':
                parts = data.split(b'\0')
                if len(parts) != 3 or parts[-1]:
                    return
                if parts[0].lower() == b'from' and len(fields) < 2:
                    fields.append(parts[1])
            elif command in (b'N', b'E'):
                # Some SMTP clients omit message headers; never implicitly authorize.
                if command == b'N':
                    accepted = authorized(auth, fields)
                if not accepted:
                    reply = b'y550 5.7.1 From must match the authenticated mailbox\0'
                if command == b'E':
                    pending = auth = b''
                    fields.clear()
                    accepted = False
            elif command not in (b'C', b'H', b'R', b'B'):
                return  # unknown protocol fails closed under Postfix's tempfail setting
            self.send(reply)


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 64
    slots = threading.BoundedSemaphore(128)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


if __name__ == '__main__':
    os.umask(0o007)
    with Server(LISTEN, Filter) as server:
        server.serve_forever()
