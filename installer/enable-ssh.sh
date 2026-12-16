#!/usr/bin/env bash
# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
# Jailed SSH shell access for hosting accounts on a separate listener.
#   enable [--port 2223] [--public] | disable | status
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 && -f /opt/almapanel/VERSION ]] || { echo 'Run as root on an almaPanel server.' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$ROOT/installer/platform.sh"
state=/etc/almapanel/ssh
jail=/usr/libexec/almapanel/jailsh
action=${1:-}; shift || true
case $action in
 enable)
  port=2223 listen=127.0.0.1
  while (($#)); do
   case $1 in --port) port=$2; shift 2 ;; --public) listen=0.0.0.0; shift ;; *) echo "Unknown option $1" >&2; exit 2 ;; esac
  done
  [[ $port =~ ^[1-9][0-9]{3,4}$ ]] && ((port >= 1024 && port <= 65535 && port != 8443)) || { echo 'Choose a port from 1024 to 65535.' >&2; exit 2; }
  if [[ ! -f $state/profile.json ]] && ss -H -ltn "sport = :$port" | grep -q .; then echo "Port $port is in use." >&2; exit 1; fi
  if [[ $ID == amzn ]]; then dnf install -y bubblewrap openssh-server; sftp_server=/usr/libexec/openssh/sftp-server
  else DEBIAN_FRONTEND=noninteractive apt-get install -y bubblewrap openssh-server; sftp_server=/usr/lib/openssh/sftp-server; fi
  [[ -x $sftp_server ]] || { echo "SFTP server binary $sftp_server not found." >&2; exit 1; }
  # The jail needs unprivileged user namespaces; prove they work before offering shells.
  if ! runuser -u nobody -- /usr/bin/bwrap --unshare-pid --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
       --symlink usr/lib64 /lib64 --proc /proc --dev /dev /usr/bin/true; then
   echo 'bubblewrap cannot create a sandbox here. Check that unprivileged user namespaces are allowed.' >&2; exit 1
  fi
  install -d -m 755 /usr/libexec/almapanel /etc/almapanel-ssh-keys
  install -d -m 700 "$state"
  install -m 755 "$ROOT/services/ssh/jailsh" "$jail"
  grep -qx "$jail" /etc/shells || echo "$jail" >> /etc/shells
  [[ -f $state/host_ed25519 ]] || ssh-keygen -q -t ed25519 -N '' -f "$state/host_ed25519"
  sed -e "s/@PORT@/$port/" -e "s/@LISTEN@/$listen/" -e "s|@SFTP_SERVER@|$sftp_server|" "$ROOT/services/ssh/sshd_config" > "$state/sshd_config"
  /usr/sbin/sshd -t -f "$state/sshd_config"
  install -m 644 "$ROOT/services/systemd/almapanel-ssh.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable --now almapanel-ssh.service
  systemctl restart almapanel-ssh.service
  printf '{"port":%d,"listen":"%s"}\n' "$port" "$listen" > "$state/profile.json"
  chmod 644 "$state/profile.json"
  echo "SSH Access listens on $listen:$port. Accounts add keys in Security → SSH Access."
  ssh-keygen -lf "$state/host_ed25519.pub"
  ;;
 disable)
  systemctl disable --now almapanel-ssh.service 2>/dev/null || true
  rm -f "$state/profile.json" /etc/almapanel-ssh-keys/ap_*
  getent passwd | awk -F: -v jail="$jail" '$7 == jail && $1 ~ /^ap_/ {print $1}' | while read -r user; do usermod --shell /usr/sbin/nologin "$user"; done
  echo 'SSH Access is disabled. Account keys are kept in the registry.'
  ;;
 status)
  [[ -f $state/profile.json ]] && { cat "$state/profile.json"; systemctl is-active almapanel-ssh.service || true; } || echo '{"enabled":false}'
  ;;
 *) echo 'Usage: enable-ssh.sh enable [--port N] [--public] | disable | status' >&2; exit 2 ;;
esac
