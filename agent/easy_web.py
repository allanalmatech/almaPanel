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
SOURCE_COMMIT = '0bbc90f4ccb00402b8b6c7c0c2251ec2ee9c40b6'
ARCHIVE_SHA256 = 'cd2fc8db5a1861d3475111485f03ed4d2b8c4b7329fd3b4405b17d8766ae4d51'
ARCHIVE_PATH = f'/allanalmatech/easyWeb/zip/{SOURCE_COMMIT}'
WRAPPER = f'easyWeb-{SOURCE_COMMIT}'
# The reviewed archive expands to 137,461,751 bytes.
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
