#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Install phpMyAdmin with almaPanel single sign-on, on its own HTTPS port.
#
#   sudo bash installer/enable-phpmyadmin.sh [--sha256 HASH] [--port 8444]
#
# The release is verified with its PGP signature (phpMyAdmin release keyring)
# and its published SHA-256 sum. The verified hash is recorded, and later runs
# must match it. Pass --sha256 to pin a hash you copied from phpmyadmin.net.
set -Eeuo pipefail
umask 022
PMA_VERSION=5.2.3
PORT=8444
EXPECTED=''
while [[ $# -gt 0 ]]; do
 case $1 in
  --sha256) EXPECTED=${2:-}; shift 2 ;;
  --port) PORT=${2:-}; shift 2 ;;
  *) echo 'Usage: sudo bash installer/enable-phpmyadmin.sh [--sha256 HASH] [--port 8444]' >&2; exit 2 ;;
 esac
done
[[ $EUID -eq 0 ]] || { echo 'Run as root.' >&2; exit 1; }
[[ -f /opt/almapanel/VERSION ]] || { echo 'Install almaPanel first.' >&2; exit 1; }
[[ -z $EXPECTED || $EXPECTED =~ ^[a-f0-9]{64}$ ]] || { echo 'Give --sha256 as 64 lowercase hex characters.' >&2; exit 2; }
[[ $PORT =~ ^[0-9]+$ ]] && (( PORT >= 1024 && PORT <= 65535 && PORT != 8443 )) || { echo 'Choose a port from 1024 to 65535 other than 8443.' >&2; exit 2; }
grep -qx mariadb /etc/almapanel/database-engines 2>/dev/null ||
 { echo 'Enable MariaDB first: sudo bash installer/enable-databases.sh mariadb' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"

STATE=/etc/almapanel/phpmyadmin.json
APP=/opt/almapanel-phpmyadmin
DATA=/var/lib/almapanel-phpmyadmin
CONF=/etc/almapanel-phpmyadmin
NAME="phpMyAdmin-$PMA_VERSION-all-languages"
URL="https://files.phpmyadmin.net/phpMyAdmin/$PMA_VERSION/$NAME.tar.xz"

if [[ -f $STATE && -z $EXPECTED ]]; then
 EXPECTED=$("$PANEL_PY" -I -c 'import json,sys; s=json.load(open(sys.argv[1])); print(s["sha256"] if s.get("version")==sys.argv[2] else "")' "$STATE" "$PMA_VERSION")
fi

if [[ $ID == amzn ]]; then
 # Amazon Linux ships curl-minimal and gnupg2-minimal; installing the full
 # curl or gnupg2 packages conflicts with them, so only add what is missing.
 dnf install -y php8.3-mbstring php8.3-xml
 dnf install -y php8.3-sodium || echo 'PHP sodium is unavailable; phpMyAdmin uses its bundled fallback.' >&2
 command -v curl >/dev/null || dnf install -y curl-minimal
 command -v gpg >/dev/null || dnf install -y gnupg2-minimal
 command -v xz >/dev/null || dnf install -y xz
else
 DEBIAN_FRONTEND=noninteractive apt-get install -y php8.3-mbstring php8.3-xml gnupg gpgv xz-utils curl
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
echo "Downloading phpMyAdmin $PMA_VERSION…"
curl -fsSL --proto '=https' --tlsv1.2 -o "$work/release.tar.xz" "$URL"
curl -fsSL --proto '=https' --tlsv1.2 -o "$work/release.tar.xz.sha256" "$URL.sha256"
curl -fsSL --proto '=https' --tlsv1.2 -o "$work/release.tar.xz.asc" "$URL.asc"
curl -fsSL --proto '=https' --tlsv1.2 -o "$work/phpmyadmin.keyring" https://files.phpmyadmin.net/phpmyadmin.keyring
actual=$(sha256sum "$work/release.tar.xz" | awk '{print $1}')
published=$(awk '{print $1; exit}' "$work/release.tar.xz.sha256")
[[ $actual == "$published" ]] || { echo 'The download does not match the published SHA-256 sum.' >&2; exit 1; }
if [[ -n $EXPECTED && $actual != "$EXPECTED" ]]; then
 echo "The download hash $actual does not match the pinned hash $EXPECTED." >&2
 exit 1
fi
# gpgv checks the signature against the keyring file directly: no key import
# and no gpg-agent, which the minimal gnupg on Amazon Linux does not ship.
export GNUPGHOME="$work/gnupg"
install -d -m 700 "$GNUPGHOME"
keyring="$work/phpmyadmin.keyring"
if grep -q -- '-----BEGIN PGP' "$keyring"; then
 gpg --batch --quiet --yes --dearmor --output "$work/phpmyadmin.gpg" "$keyring" 2>/dev/null
 keyring="$work/phpmyadmin.gpg"
fi
if command -v gpgv >/dev/null; then
 status=$(gpgv --keyring "$keyring" --status-fd 1 "$work/release.tar.xz.asc" "$work/release.tar.xz" 2>"$work/gpg.log" || true)
else
 # gnupg2-minimal ships gpg without gpgv or gpg-agent; verifying needs neither.
 status=$(gpg --batch --no-autostart --no-default-keyring --keyring "$keyring" --trust-model always \
  --status-fd 1 --verify "$work/release.tar.xz.asc" "$work/release.tar.xz" 2>"$work/gpg.log" || true)
fi
if ! grep -q '^\[GNUPG:\] VALIDSIG' <<<"$status"; then
 echo 'The phpMyAdmin release signature did not verify. gpg reported:' >&2
 printf '%s\n' "$status" >&2
 grep -v 'preference for\|preferences for\|update your preferences\|re-distribute this key\|gpg-agent' "$work/gpg.log" >&2 || true
 file -b "$work/phpmyadmin.keyring" "$work/release.tar.xz.asc" >&2 2>/dev/null || true
 exit 1
fi
echo "Verified $NAME.tar.xz (SHA-256 $actual)."

getent passwd almapanel-pma >/dev/null ||
 useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin almapanel-pma

release="$APP/releases/$PMA_VERSION"
if [[ ! -d $release ]]; then
 install -d -m 755 "$APP/releases"
 tar -xJf "$work/release.tar.xz" -C "$work"
 # Remove the web setup wizard and developer material; the panel writes the configuration.
 rm -rf -- "$work/$NAME/setup" "$work/$NAME/examples" "$work/$NAME/test" "$work/$NAME/doc/source"
 install -m 644 "$ROOT/services/phpmyadmin/almapanel-signon.php" "$work/$NAME/almapanel-signon.php"
 printf "<?php\nrequire '/etc/almapanel-phpmyadmin/config.inc.php';\n" > "$work/$NAME/config.inc.php"
 chown -R root:root "$work/$NAME"
 chmod -R u=rwX,go=rX "$work/$NAME"
 mv -- "$work/$NAME" "$release"
else
 install -m 644 "$ROOT/services/phpmyadmin/almapanel-signon.php" "$release/almapanel-signon.php"
fi
ln -sfn "$release" "$APP/current.new"
mv -T -- "$APP/current.new" "$APP/current"

install -d -m 750 -o root -g almapanel-pma "$CONF"
install -d -m 770 -o root -g almapanel-pma "$CONF/sso"
install -d -m 750 -o almapanel-pma -g almapanel-pma "$DATA"
install -d -m 700 -o almapanel-pma -g almapanel-pma "$DATA/sessions" "$DATA/tmp"
socket=$(mariadb --no-defaults --user=root --protocol=socket --batch --skip-column-names -e 'SELECT @@socket')
[[ $socket =~ ^/[A-Za-z0-9/._-]+$ ]] || { echo 'Could not read the MariaDB socket path.' >&2; exit 1; }
if [[ -f $CONF/config.inc.php ]] && grep -q "blowfish_secret'\] = '[A-Za-z0-9]\{32\}'" "$CONF/config.inc.php"; then
 secret=$(sed -n "s/.*blowfish_secret'\] = '\([A-Za-z0-9]\{32\}\)'.*/\1/p" "$CONF/config.inc.php")
else
 secret=$(head -c 512 /dev/urandom | tr -dc 'A-Za-z0-9' | head -c 32)
fi
sed -e "s|@SECRET@|$secret|" -e "s|@SOCKET@|$socket|" "$ROOT/services/phpmyadmin/config.inc.php" > "$work/config.inc.php"
install -m 640 -o root -g almapanel-pma "$work/config.inc.php" "$CONF/config.inc.php"

pool="$PHP_POOL/almapanel-phpmyadmin.conf"
sed -e "s|@PHP_RUN@|$PHP_RUN|g" -e "s|@WEB_USER@|$WEB_USER|g" "$ROOT/services/phpmyadmin/php-fpm.conf" > "$work/pool.conf"
install -m 644 "$work/pool.conf" "$pool"
"$PHP_BIN" -t
systemctl reload-or-restart "$PHP_UNIT"

# Listen where the panel listens (loopback, or every address for a public panel).
panel=/etc/nginx/conf.d/almapanel.conf
bind=$(awk '$1=="listen" && $2 ~ /:8443$/ {sub(/:8443$/, "", $2); print $2; exit}' "$panel")
host=$(awk '$1=="server_name" {print $2; exit}' "$panel" | tr -d ';')
[[ $bind =~ ^[0-9.]+$ && $host =~ ^[A-Za-z0-9.-]+$ ]] || { echo 'Could not read the panel listener from nginx.' >&2; exit 1; }
site=/etc/nginx/conf.d/almapanel-phpmyadmin.conf
[[ -f $site ]] && cp -p -- "$site" "$work/site.before"
sed -e "s|@BIND@|$bind|g" -e "s|@PORT@|$PORT|g" -e "s|@HOST@|$host|g" -e "s|@PHP_RUN@|$PHP_RUN|g" \
 "$ROOT/services/nginx/phpmyadmin.conf" > "$work/site.conf"
install -m 644 "$work/site.conf" "$site"
if ! nginx -t 2>/dev/null; then
 if [[ -f $work/site.before ]]; then cp -p -- "$work/site.before" "$site"; else rm -f -- "$site"; fi
 nginx -t
 echo 'The phpMyAdmin site did not pass nginx -t and was not enabled.' >&2
 exit 1
fi
systemctl reload nginx

printf '{"version": "%s", "port": %s, "sha256": "%s"}\n' "$PMA_VERSION" "$PORT" "$actual" > "$work/state.json"
install -m 644 "$work/state.json" "$STATE"
echo "phpMyAdmin $PMA_VERSION is ready on port $PORT. Open it from Databases → phpMyAdmin in almaPanel."
if [[ $bind == 127.0.0.1 ]]; then
 echo "Add the port to your SSH tunnel: ssh -L 8443:127.0.0.1:8443 -L $PORT:127.0.0.1:$PORT …"
else
 echo "Allow TCP $PORT from your IP address in the firewall or EC2 security group."
fi
