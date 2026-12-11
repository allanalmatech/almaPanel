# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Install the checksum-pinned Easy Web release."""
from http.client import HTTPSConnection
import hashlib

if __package__:
    from . import file_tools as files
    from .wordpress import install_release
else:
    import file_tools as files
    from wordpress import install_release

VERSION = '1.0.0'
SOURCE_COMMIT = '6912cd8d338dc74369ca8b6bcab0654f2e59ae98'
ARCHIVE_SHA256 = 'a3990186061ce14ec6588538f83de24bb590c1bc63327492b79ecd9b3a1706b7'
ARCHIVE_PATH = f'/allanalmatech/easyWeb/zip/{SOURCE_COMMIT}'
WRAPPER = f'easyWeb-{SOURCE_COMMIT}'
# The reviewed archive expands to 137,461,957 bytes.
EXPANDED_LIMIT = 160 * 1024 * 1024


def fetch_release(path):
    digest = hashlib.sha256()
    total = 0
    connection = HTTPSConnection('codeload.github.com', timeout=15)
    try:
        connection.request('GET', ARCHIVE_PATH, headers={'User-Agent': 'almaPanel'})
        with connection.getresponse() as response, path.open('wb') as output:
            if response.status != 200:
                raise ValueError('Easy Web release is unavailable.')
            while data := response.read(files.CHUNK):
                total += len(data)
                if total > 48 * 1024 * 1024:
                    raise ValueError('Easy Web download exceeded the size limit.')
                digest.update(data)
                output.write(data)
    except OSError:
        raise ValueError('Could not download Easy Web from GitHub.') from None
    finally:
        connection.close()
    if digest.hexdigest() != ARCHIVE_SHA256:
        raise ValueError('Easy Web archive failed checksum verification.')


def install(root, request):
    return install_release(root, request, name='Easy Web', version=VERSION,
                           wrapper=WRAPPER, fetch=fetch_release, max_bytes=EXPANDED_LIMIT)
