#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel host.' >&2; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$SOURCE/installer/platform.sh"
if [[ $ID == ubuntu ]]; then
 export DEBIAN_FRONTEND=noninteractive
 apt-get -o Acquire::Retries=3 update
 apt-get -o Acquire::Retries=3 install -y --no-install-recommends nodejs npm php-pear cpanminus python3
 NODE_BIN=/usr/bin/node
 NODE_VERSION=$($NODE_BIN --version | sed -E 's/^v([0-9]+).*/\1/')
 PYTHON_BIN=/usr/bin/python3
 PERL_BIN=/usr/bin/cpanm
else
 dnf install -y --setopt=install_weak_deps=False nodejs22 nodejs22-npm php-pear perl-CPAN perl-local-lib
 NODE_BIN=$(command -v node-22 || command -v node)
 NODE_VERSION=$($NODE_BIN --version | sed -E 's/^v([0-9]+).*/\1/')
 PYTHON_BIN=/usr/bin/python3.12
 PERL_BIN=/usr/bin/cpan
fi
for binary in "$PHP_BIN" "$NODE_BIN" "$PYTHON_BIN" /usr/bin/pear "$PERL_BIN"; do
 [[ -x $binary && $binary == /* ]] || { echo "Required runtime is unavailable: $binary" >&2; exit 1; }
done
PHP_VERSION=$($PHP_BIN -v 2>&1 | sed -nE 's/^PHP ([0-9]+\.[0-9]+).*/\1/p' | head -n1)
PYTHON_VERSION=$($PYTHON_BIN -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
[[ $PHP_VERSION =~ ^[0-9]+\.[0-9]+$ && $NODE_VERSION =~ ^[0-9]+$ && $PYTHON_VERSION =~ ^[0-9]+\.[0-9]+$ ]] || exit 1
export PHP_VERSION PHP_BIN PHP_UNIT PHP_POOL PHP_RUN NODE_VERSION NODE_BIN PYTHON_VERSION PYTHON_BIN PERL_BIN
python3 - <<'PY'
import json, os, tempfile
from pathlib import Path
target = Path('/etc/almapanel/runtimes.json')
data = {
    'default_php': os.environ['PHP_VERSION'],
    'legacy_default': True,
    'php': {os.environ['PHP_VERSION']: {'binary': os.environ['PHP_BIN'], 'unit': os.environ['PHP_UNIT'],
             'pool_dir': os.environ['PHP_POOL'], 'run_dir': os.environ['PHP_RUN']}},
    'node': {os.environ['NODE_VERSION']: {'binary': os.environ['NODE_BIN']}},
    'python': {os.environ['PYTHON_VERSION']: {'binary': os.environ['PYTHON_BIN']}},
    'pear': {'binary': '/usr/bin/pear'},
    'perl': {'binary': os.environ['PERL_BIN']},
}
target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile('w', dir=target.parent, prefix='.runtimes-', delete=False) as output:
    temporary = Path(output.name)
    json.dump(data, output, indent=2)
    output.write('\n')
    output.flush(); os.fsync(output.fileno()); os.fchmod(output.fileno(), 0o600)
temporary.replace(target)
PY
systemctl restart almapanel-agent
echo "Enabled PHP $PHP_VERSION, Node.js $NODE_VERSION, Python $PYTHON_VERSION, PEAR and Perl account runtimes."
