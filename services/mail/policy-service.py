#!/usr/bin/python3 -I
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""almaPanel Postfix policy service: mailing-list posting rules and greylisting.

Postfix asks at RCPT time over the policy delegation protocol. The service
reads /etc/postfix/almapanel/policy.json, which the root agent renders, and
keeps greylisting triplets in SQLite. Any internal error answers DUNNO, so
mail flow never depends on this service working.
"""
import ipaddress
import json
import os
from pathlib import Path
import socketserver
import sqlite3
import sys
import threading
import time

POLICY = Path(os.environ.get('ALMA_POLICY', '/etc/postfix/almapanel/policy.json'))
DATABASE = Path(os.environ.get('ALMA_GREYLIST_DB', '/var/lib/almapanel-policy/greylist.sqlite3'))
SOCKET = os.environ.get('ALMA_POLICY_SOCKET', '/var/spool/postfix/private/almapanel-policy')
DELAY = 300
PASS_LIFETIME = 36 * 86400
PENDING_LIFETIME = 2 * 86400
TRUSTED_AFTER = 5
DEFER = 'DEFER_IF_PERMIT 4.7.1 Greylisted. Please try again in a few minutes'
REJECT_LIST = 'REJECT 5.7.1 Only approved senders can post to this mailing list'


class Rules:
    def __init__(self):
        self.lock = threading.Lock()
        self.mtime = None
        self.data = {'greylist_domains': [], 'lists': {}}

    def current(self):
        try:
            mtime = POLICY.stat().st_mtime_ns
        except OSError:
            return self.data
        with self.lock:
            if mtime != self.mtime:
                try:
                    loaded = json.loads(POLICY.read_text())
                    self.data = {'greylist_domains': set(loaded.get('greylist_domains', [])),
                                 'lists': loaded.get('lists', {})}
                    self.mtime = mtime
                except (OSError, ValueError):
                    pass
        return self.data


class Greylist:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS triplets (key TEXT PRIMARY KEY, first INTEGER, last INTEGER, passed INTEGER)')
        self.db.execute('CREATE TABLE IF NOT EXISTS clients (network TEXT PRIMARY KEY, passes INTEGER, last INTEGER)')
        self.cleaned = 0

    def clean(self, now):
        if now - self.cleaned < 3600:
            return
        self.cleaned = now
        self.db.execute('DELETE FROM triplets WHERE (passed > 0 AND last < ?) OR (passed = 0 AND first < ?)',
                        (now - PASS_LIFETIME, now - PENDING_LIFETIME))
        self.db.execute('DELETE FROM clients WHERE last < ?', (now - PASS_LIFETIME,))

    def check(self, network, sender, recipient, now=None):
        now = int(now or time.time())
        key = f'{network}|{sender}|{recipient}'
        with self.lock:
            self.clean(now)
            trusted = self.db.execute('SELECT passes FROM clients WHERE network=?', (network,)).fetchone()
            if trusted and trusted[0] >= TRUSTED_AFTER:
                self.db.execute('UPDATE clients SET last=? WHERE network=?', (now, network))
                return True
            row = self.db.execute('SELECT first, passed FROM triplets WHERE key=?', (key,)).fetchone()
            if row is None:
                self.db.execute('INSERT INTO triplets VALUES (?, ?, ?, 0)', (key, now, now))
                return False
            if not row[1] and now - row[0] < DELAY:
                return False
            if not row[1]:
                self.db.execute('''INSERT INTO clients VALUES (?, 1, ?) ON CONFLICT(network)
                                   DO UPDATE SET passes = passes + 1, last = excluded.last''', (network, now))
            self.db.execute('UPDATE triplets SET last=?, passed=passed+1 WHERE key=?', (now, key))
            return True


def network_of(address):
    ip = ipaddress.ip_address(address)
    return str(ipaddress.ip_network(f'{ip}/{24 if ip.version == 4 else 64}', strict=False))


def decide(request, rules, greylist, now=None):
    if request.get('request') != 'smtpd_access_policy' or request.get('protocol_state', 'RCPT') != 'RCPT':
        return 'DUNNO'
    recipient = request.get('recipient', '').lower()
    sender = request.get('sender', '').lower()
    current = rules.current()
    listing = current['lists'].get(recipient)
    if listing:
        allowed = set(listing.get('posters', []))
        if listing.get('mode') == 'members':
            allowed.update(listing.get('members', []))
        if sender not in allowed:
            return REJECT_LIST
    if request.get('sasl_username'):
        return 'DUNNO'
    host = recipient.rpartition('@')[2]
    if host not in current['greylist_domains']:
        return 'DUNNO'
    try:
        network = network_of(request.get('client_address', ''))
    except ValueError:
        return 'DUNNO'
    if ipaddress.ip_network(network).is_loopback:
        return 'DUNNO'
    return 'DUNNO' if greylist.check(network, sender, recipient, now) else DEFER


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(30)
        while True:
            request = {}
            while True:
                line = self.rfile.readline(4096)
                if not line:
                    return
                line = line.decode('utf-8', 'replace').rstrip('\r\n')
                if not line:
                    break
                key, _, value = line.partition('=')
                request[key] = value
            try:
                action = decide(request, self.server.rules, self.server.greylist)
            except Exception:
                action = 'DUNNO'
            self.wfile.write(f'action={action}\n\n'.encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    if os.geteuid() == 0:
        sys.exit('Run the policy service as its own user.')
    os.umask(0o007)
    if os.path.exists(SOCKET):
        os.unlink(SOCKET)
    with Server(SOCKET, Handler) as server:
        server.rules = Rules()
        server.greylist = Greylist(DATABASE)
        server.serve_forever()


if __name__ == '__main__':
    main()
