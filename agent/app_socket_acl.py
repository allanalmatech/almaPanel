# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Grant only the configured web user access to one validated app socket."""
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import time


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    # Web Disk sockets live in /run/almapanel-webdisk-ACCOUNT/dav.sock.
    webdisk = argv[:1] == ['--webdisk']
    if webdisk:
        argv = [argv[1], 'webdisk', *argv[2:]] if len(argv) == 3 else []
    if len(argv) != 3:
        raise SystemExit('usage: app_socket_acl account app web-user | --webdisk account web-user')
    account, app, web_user = argv
    if (not re.fullmatch(r'[a-z][a-z0-9]{2,15}', account)
            or not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', app)
            or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', web_user)):
        raise SystemExit('invalid app socket identity')
    directory = Path(f'/run/almapanel-webdisk-{account}' if webdisk else f'/run/almapanel-app-{account}-{app}')
    socket_name = 'dav.sock' if webdisk else 'app.sock'
    tenant = pwd.getpwnam('ap_' + account)
    pwd.getpwnam(web_user)
    directory_fd = os.open(directory, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    details = os.fstat(directory_fd)
    if details.st_uid != tenant.pw_uid:
        os.close(directory_fd)
        raise SystemExit('invalid app runtime directory owner')
    socket_fd = None
    for _ in range(50):
        try:
            socket_fd = os.open(socket_name, os.O_PATH | os.O_NOFOLLOW, dir_fd=directory_fd)
            break
        except FileNotFoundError:
            pass
        time.sleep(.1)
    if socket_fd is None:
        os.close(directory_fd)
        raise SystemExit('application did not create its socket')
    try:
        details = os.fstat(socket_fd)
        if not stat.S_ISSOCK(details.st_mode) or details.st_uid != tenant.pw_uid:
            raise SystemExit('invalid application socket')
        # The proc descriptors pin the checked inodes so the tenant cannot swap
        # either path between validation and the privileged ACL operation.
        subprocess.run(['/usr/bin/setfacl', '-m', f'u:{web_user}:x',
                        f'/proc/self/fd/{directory_fd}'], check=True,
                       pass_fds=(directory_fd, socket_fd))
        subprocess.run(['/usr/bin/setfacl', '-m', f'u:{web_user}:rw',
                        f'/proc/self/fd/{socket_fd}'], check=True,
                       pass_fds=(directory_fd, socket_fd))
    finally:
        os.close(socket_fd)
        os.close(directory_fd)


if __name__ == '__main__':
    if os.geteuid() != 0:
        raise SystemExit('app socket ACL helper must run as root')
    main()
