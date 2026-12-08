# Deploying an update
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

This guide publishes a new almaPanel version so that servers install it from
**Server information → Software updates → Check and apply updates**. It is the
manual, signed process first used for 0.1.0-alpha.18. Background and the
update format are in [UPDATES.md](UPDATES.md).

## How dashboard updates work

1. Every 15 minutes, or when an administrator clicks **Check and apply
   updates**, the server downloads `manifest.json` and `manifest.sig` from the
   repository's **latest** GitHub Release.
2. It verifies `manifest.sig` with the public key in
   `/etc/almapanel/update-public.pem`. Unsigned or wrongly signed releases are
   refused.
3. If the manifest version is newer than `/opt/almapanel/VERSION`, it downloads
   `almapanel-update.tar.gz`, checks its SHA-256 against the manifest, and
   replaces `agent`, `backend`, `frontend`, `worker` and `VERSION`.
4. It restarts the panel services and runs the health check. On failure it
   restores the previous code automatically.

Releases replace application code only. Changes to installer scripts, systemd
units, optional services (mail, DNS, SFTP and so on) or the database schema need
`installer/enable-updates.sh` from an updated checkout. See
[Changes a release cannot deliver](#changes-a-release-cannot-deliver).

## One-time setup

### Create the release key

The release key is an Ed25519 key pair. The **private** half signs releases
and must be kept off hosting servers, out of Git and out of chats. The
**public** half is enrolled on every server.

On Windows (PowerShell), OpenSSL ships with Git for Windows:

```powershell
$openssl = "C:\Program Files\Git\usr\bin\openssl.exe"
& $openssl genpkey -algorithm ED25519 -out almapanel-release-private.pem
& $openssl pkey -in almapanel-release-private.pem -pubout -out almapanel-release-public.pem
```

On Linux or macOS:

```bash
openssl genpkey -algorithm ED25519 -out almapanel-release-private.pem
openssl pkey -in almapanel-release-private.pem -pubout -out almapanel-release-public.pem
```

Back up the private key, for example in a password manager. If it is lost,
create a new pair and enroll the new public key on every server.

### Enroll the public key on each server

Copy the public key to the server and run the enrollment script from the
almaPanel checkout:

```bash
cd ~/almaPanel
sudo bash installer/enable-dashboard-updates.sh --public-key ~/almapanel-release-public.pem
```

The script installs the updater controls if needed (add `--checkout ~/almaPanel`
when `installer/enable-updates.sh` has never run), enrolls the key, turns on the
15-minute timer and runs a first check. It prints the key fingerprint. Until a
release exists, the first check reports `HTTP Error 404: Not Found`; that is
expected.

Run without `--public-key` to create the key pair on the server instead. The
script then saves the private key in your home folder and prints the commands
to download it and delete it from the server. Use `--replace` to change an
enrolled key.

## Releasing a version

Do these steps for every release. Replace `0.1.0-alpha.19` with the new
version.

### 1. Prepare the code (developer)

1. Merge the changes into `main`.
2. Set `VERSION` to the new version. It must be higher than every installed
   version: the updater ignores equal or older versions.
3. Add a `## 0.1.0-alpha.19` section to `CHANGELOG.md` and update
   `PROGRESS.md` and `docs/openapi.json` (`info.version`).
4. Run `make check` and, where Chromium is available, `python3 tests/e2e/browser.py`.
5. Commit and push `main`.

### 2. Build the release files

Build from a clean checkout of the exact commit being released. The server's
own checkout works:

```bash
cd ~/almaPanel
git checkout main
git pull --ff-only origin main
git status --short            # must print nothing
cat VERSION                   # must print the new version
python3 scripts/build_update.py
ls -la dist                   # almapanel-update.tar.gz and manifest.json
```

`manifest.json` holds the archive's checksum, so always publish the archive
and manifest from the **same** build. Rebuilding produces a different archive.

### 3. Sign the manifest

Wherever the private key is:

```bash
openssl pkeyutl -sign -rawin -inkey ~/almapanel-release-private.pem \
  -in dist/manifest.json -out dist/manifest.sig
```

On Windows, use `& "C:\Program Files\Git\usr\bin\openssl.exe"` with the same
arguments. If you build on the server but keep the key on your PC, download
`dist/manifest.json`, sign it on your PC and upload the archive, the manifest
and the signature together.

On a server with the key enrolled, check the signature exactly as the updater
will:

```bash
openssl pkeyutl -verify -pubin -inkey /etc/almapanel/update-public.pem -rawin \
  -in dist/manifest.json -sigfile dist/manifest.sig
```

It must print `Signature Verified Successfully`.

### 4. Download the files

From PowerShell on your PC, in the folder that holds the SSH key:

```powershell
scp -i .\your-server-key.pem "ec2-user@SERVER_IP:~/almaPanel/dist/*" .
dir almapanel-update.tar.gz, manifest.json, manifest.sig
```

### 5. Publish the GitHub Release

Open <https://github.com/allanalmatech/almaPanel/releases/new>:

- **Tag:** `v0.1.0-alpha.19`. Choose *Create new tag on publish*, target `main`.
- **Title:** `almaPanel 0.1.0-alpha.19`.
- **Description:** the CHANGELOG section for the version.
- **Assets:** `almapanel-update.tar.gz`, `manifest.json` and `manifest.sig`.
  Keep these exact names.
- Leave **Set as a pre-release** unticked and **Set as the latest release**
  ticked. The updater reads only the latest release, and GitHub never treats a
  pre-release as latest.
- Click **Publish release**.

### 6. Install and confirm

On each server, click **Check and apply updates**, wait about 30 seconds and
click **Refresh status**. Expect `updated · Installed 0.1.0-alpha.19 and passed
service health checks.` Servers that are not updated by hand install the
release at their next 15-minute check.

Confirm on the server:

```bash
cat /opt/almapanel/VERSION
sudo bash /opt/almapanel/installer/healthcheck.sh
sudo journalctl -u almapanel-update.service -n 20 --no-pager
```

Reload the browser with Ctrl+F5 after interface changes.

### 7. Clean up

- Delete build output on the server: `rm -rf ~/almaPanel/dist`.
- If the private key was on the server for signing, remove it:
  `shred -u ~/almapanel-release-private.pem`.

## Changes a release cannot deliver

The update archive contains only `agent`, `backend`, `frontend`, `worker` and
`VERSION`. After a release that also changed any of the following, run the
listed command on each server from an updated checkout:

| Changed | Run on the server |
| --- | --- |
| Installer helpers, systemd units, agent drop-ins | `sudo bash installer/enable-updates.sh` |
| Mail configuration or Sieve (for example alpha.17) | `sudo bash installer/enable-mail.sh` |
| Other optional services | The matching `installer/enable-*.sh` script |
| Database schema version (`database_schema` above 1) | A reviewed manual upgrade; the updater refuses it |

Say which commands are needed in the release description.

## Rolling back

- **Failed health check:** the updater restores the previous code by itself and
  reports `error`. Read the journal, fix the problem and release a newer
  version.
- **A release that installs but misbehaves:** the updater never installs an
  older version, and `enable-updates.sh` refuses a checkout older than the
  installed code. Revert the change on `main`, raise `VERSION` again and
  release that version.
- **Server-level failure:** restore the EC2 snapshot taken before the update.

## Troubleshooting

| Status or journal message | Cause and fix |
| --- | --- |
| `Enroll a release verification key on the server first.` | No public key at `/etc/almapanel/update-public.pem`. Run `installer/enable-dashboard-updates.sh`. |
| `HTTP Error 404: Not Found` | No latest release, the release is a draft or pre-release, or an asset is misnamed. |
| OpenSSL verification error | `manifest.sig` was made with a different key than the enrolled one, or `manifest.json` was edited after signing. Sign again with the right key. |
| `Release archive checksum did not match` | The archive and manifest come from different builds. Rebuild and upload both, then sign the new manifest. |
| `Installed version … is current.` | The release is not newer than the server. Raise `VERSION`. |
| `Release needs a manual platform or database upgrade` | The manifest's format or schema changed. Upgrade manually from a checkout. |
| `Checkout is older than installed code.` | `enable-updates.sh` ran from an older checkout. `git pull` first. |
| `fatal: detected dubious ownership` | The checkout belongs to another user. Run `sudo chown -R ec2-user:ec2-user ~/almaPanel`. |
| `Another almaPanel update is running.` | Wait for the running check, then try again. |
