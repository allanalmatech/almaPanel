# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Inbound Milter that replaces untrusted spam markers with SpamAssassin results."""
import os
import socketserver
import struct
import subprocess
import tempfile
import threading

LISTEN = '/run/almapanel-spam/milter.sock'
HEADER = b'X-AlmaPanel-Spam'
PACKET_LIMIT = 65537
MESSAGE_LIMIT = 21 * 1024 * 1024
ADD_HEADERS = 0x01
CHANGE_HEADERS = 0x10


def classify(stream, run=subprocess.run):
    """Return True for spam, False for ham, and None when the scanner is unavailable."""
    stream.seek(0)
    result = run(['/usr/bin/spamc', '-c', '-n', '3', '-t', '15', '-s', str(MESSAGE_LIMIT),
                  '-d', '127.0.0.1', '-p', '1783'],
                 stdin=stream, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, timeout=20, check=False)
    return {0: False, 1: True}.get(result.returncode)


def changes(markers, spam):
    """Milter modification frames: remove every client marker, then add one trusted result."""
    result = [b'm' + struct.pack('!I', 1) + HEADER + b'\0\0' for _ in range(markers)]
    if spam:
        result.append(b'h' + HEADER + b'\0Yes\0')
    return result


class Filter(socketserver.StreamRequestHandler):
    def send(self, data):
        self.wfile.write(struct.pack('!I', len(data)) + data)

    def reset(self):
        if getattr(self, 'message', None):
            self.message.close()
        self.message = tempfile.SpooledTemporaryFile(max_size=1024 * 1024)
        self.markers = 0
        self.size = 0

    def append(self, value):
        self.size += len(value)
        if self.size <= MESSAGE_LIMIT:
            self.message.write(value)

    def handle(self):
        self.request.settimeout(360)
        self.message = None
        try:
            while True:
                size = self.rfile.read(4)
                if len(size) != 4:
                    return
                length, = struct.unpack('!I', size)
                if not 1 <= length <= PACKET_LIMIT:
                    return
                packet = self.rfile.read(length)
                if len(packet) != length:
                    return
                command, data = packet[:1], packet[1:]
                if command == b'O':
                    if len(data) != 12:
                        return
                    version, actions, _ = struct.unpack('!III', data)
                    self.send(b'O' + struct.pack('!III', min(version, 6), actions & (ADD_HEADERS | CHANGE_HEADERS), 0))
                    continue
                if command in (b'D', b'A'):
                    if command == b'A':
                        self.reset()
                    continue
                if command in (b'Q', b'K'):
                    return
                if command == b'M':
                    self.reset()
                elif command == b'L':
                    parts = data.split(b'\0')
                    if len(parts) != 3 or parts[-1]:
                        return
                    name, value = parts[:2]
                    if name.lower() == HEADER.lower():
                        self.markers += 1
                    self.append(name + b': ' + value + b'\r\n')
                elif command == b'N':
                    self.append(b'\r\n')
                elif command == b'B':
                    self.append(data)
                elif command == b'E':
                    try:
                        spam = classify(self.message) if self.size <= MESSAGE_LIMIT else None
                    except (OSError, subprocess.SubprocessError):
                        spam = None
                    for change in changes(self.markers, spam):
                        self.send(change)
                    self.reset()
                elif command not in (b'C', b'H', b'R', b'T'):
                    return
                self.send(b'c')
        finally:
            if self.message:
                self.message.close()


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 64
    slots = threading.BoundedSemaphore(32)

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
