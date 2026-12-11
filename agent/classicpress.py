# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Install the checksum-pinned ClassicPress release."""
from http.client import HTTPSConnection
import hashlib

if __package__:
    from . import file_tools as files
    from .wordpress import install_release
else:
    import file_tools as files
    from wordpress import install_release

VERSION = '2.8.0'
SOURCE_COMMIT = 'ddd5539d87ca9fa375a5678f36a9004230f17a05'
ARCHIVE_SHA256 = '0f9f04d9be78d472c05989b2315ac9fad7af202cff1e5f66592c0876425617d6'
ARCHIVE_PATH = f'/ClassicPress/ClassicPress-release/zip/{SOURCE_COMMIT}'
WRAPPER = f'ClassicPress-release-{SOURCE_COMMIT}'


def fetch_release(path):
    digest = hashlib.sha256()
    total = 0
    connection = HTTPSConnection('codeload.github.com', timeout=15)
    try:
        connection.request('GET', ARCHIVE_PATH, headers={'User-Agent': 'almaPanel'})
        with connection.getresponse() as response, path.open('wb') as output:
            if response.status != 200:
                raise ValueError('ClassicPress release is unavailable.')
            while data := response.read(files.CHUNK):
                total += len(data)
                if total > 48 * 1024 * 1024:
                    raise ValueError('ClassicPress download exceeded the size limit.')
                digest.update(data)
                output.write(data)
    except OSError:
        raise ValueError('Could not download ClassicPress from GitHub.') from None
    finally:
        connection.close()
    if digest.hexdigest() != ARCHIVE_SHA256:
        raise ValueError('ClassicPress archive failed checksum verification.')


def install(root, request):
    return install_release(root, request, name='ClassicPress', version=VERSION,
                           wrapper=WRAPPER, fetch=fetch_release)
