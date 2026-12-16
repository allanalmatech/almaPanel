#!/usr/bin/python3 -I
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""pam_exec checker for almaPanel FTP logins. Exit 0 only for a matching password.

PAM passes the user in PAM_USER and, with expose_authtok, the password on stdin
followed by a NUL byte. Hashes are scrypt, as for panel passwords.
"""
import hashlib
import hmac
import os
import re
import sys

PASSWD = '/etc/almapanel/ftp/passwd'
LOGIN = re.compile(r'[a-z][a-z0-9]{2,15}_[a-z0-9][a-z0-9_]{0,15}\Z')
DUMMY = '00' * 16 + ':' + '00' * 64


def main():
    user = os.environ.get('PAM_USER', '')
    password = sys.stdin.buffer.read(257).split(b'\0', 1)[0]
    if not LOGIN.fullmatch(user) or not 14 <= len(password) <= 128 * 4:
        return 1
    record = DUMMY
    with open(PASSWD, encoding='ascii') as stream:
        for line in stream:
            login, _, digest = line.strip().partition(':')
            if login == user:
                record = digest
                break
    salt, expected = record.split(':')
    actual = hashlib.scrypt(password, salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return 0 if hmac.compare_digest(actual.hex(), expected) and record != DUMMY else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        sys.exit(1)
