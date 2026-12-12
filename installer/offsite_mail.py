# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Bounded account Maildir capture and empty-destination recovery."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import zipfile

LIMIT = 512 * 1024 * 1024
ENTRIES = 100_000
DEPTH = 24
SKIP = {'dovecot.index', 'dovecot.index.cache', 'dovecot.index.log', 'dovecot.list.index',
        'dovecot.list.index.log', 'dovecot-uidlist.lock'}


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def members(root, uid):
    """Yield validated message-bearing files without following mail-store links."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError('The account mail store is not a directory.')
    stack = [(root, Path())]
    count = total = 0
    while stack:
        folder, relative = stack.pop()
        if len(relative.parts) > DEPTH:
            raise ValueError('The account mail store exceeds the directory depth limit.')
        with os.scandir(folder) as scan:
            entries = list(scan)
        for entry in entries:
            path = Path(entry.path)
            item = relative / entry.name
            info = entry.stat(follow_symlinks=False)
            if info.st_uid != uid:
                raise ValueError('The account mail store contains an unexpected owner.')
            if stat.S_ISLNK(info.st_mode) or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                raise ValueError('The account mail store contains a link or special file.')
            if stat.S_ISDIR(info.st_mode):
                if entry.name == 'tmp':
                    continue
                stack.append((path, item))
                continue
            if entry.name in SKIP or entry.name.startswith('dovecot.index.'):
                continue
            count += 1
            total += info.st_size
            if count > ENTRIES or total > LIMIT:
                raise ValueError('The account mail store exceeds its backup limit.')
            yield path, item, info.st_size


def capture(source, archive, uid):
    archive.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    count = total = 0
    try:
        with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_STORED, allowZip64=True) as output:
            entries = members(source, uid) if source.exists() or source.is_symlink() else ()
            for path, relative, size in entries:
                output.write(path, relative.as_posix())
                count += 1
                total += size
    except BaseException:
        archive.unlink(missing_ok=True)
        raise
    return {'path': archive.name, 'size': archive.stat().st_size, 'sha256': digest(archive),
            'files': count, 'bytes': total}


def validate(archive, expected):
    if archive.stat().st_size != expected.get('size') or digest(archive) != expected.get('sha256'):
        raise ValueError('The Maildir archive failed its manifest check.')
    total = 0
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        if len(entries) != expected.get('files') or len(entries) > ENTRIES:
            raise ValueError('The Maildir archive has an unexpected file count.')
        names = set()
        for item in entries:
            relative = PurePosixPath(item.filename)
            parts = relative.parts
            if (item.is_dir() or relative.is_absolute() or '\\' in item.filename
                    or any(ord(char) < 32 or ord(char) == 127 for char in item.filename)
                    or not parts or len(parts) > DEPTH or item.filename in names
                    or any(part in ('', '.', '..') for part in parts)
                    or item.external_attr >> 16 & 0o170000 not in (0, stat.S_IFREG)):
                raise ValueError('The Maildir archive contains an unsafe entry.')
            names.add(item.filename)
            total += item.file_size
            if total > LIMIT:
                raise ValueError('The Maildir archive exceeds its recovery limit.')
    if total != expected.get('bytes'):
        raise ValueError('The Maildir archive has an unexpected content size.')


def restore(archive, destination, expected, uid, gid):
    """Publish only after complete extraction; never merge with an existing account tree."""
    validate(archive, expected)
    if destination.exists() or destination.is_symlink():
        raise ValueError('The destination account mail store is not empty.')
    destination.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.restore-', dir=destination.parent))
    try:
        with zipfile.ZipFile(archive) as source:
            for item in source.infolist():
                target = stage.joinpath(*PurePosixPath(item.filename).parts)
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with source.open(item) as incoming, target.open('xb') as output:
                    shutil.copyfileobj(incoming, output, 1024 * 1024)
                os.chown(target, uid, gid)
        for folder, directories, _ in os.walk(stage, topdown=False):
            os.chown(folder, uid, gid)
            os.chmod(folder, 0o700)
        stage.replace(destination)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
