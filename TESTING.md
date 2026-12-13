# Test strategy and evidence
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

## Local automated checks
```bash
make check
python3 -m pip install bandit==1.8.6 coverage==7.10.7
python3 -m bandit -r backend agent worker -ll -ii
python3 -m coverage run --source=backend,agent,worker -m unittest discover -s tests
python3 -m coverage report
python3 scripts/secret_scan.py
```
34 unittest cases exercise actual WSGI handlers, SQLite and temporary filesystem operations. Tested paths include setup token replay, cookie flags, login throttling, sessions/CSRF/Origin, password invalidation, user/reseller scope, allocation exhaustion, domain input injection, job state transitions, file lifecycle, traversal, symlinks, hardlinks, FIFO rejection, size limits, non-overwriting rename and config rollback. Mocked RPC/config command calls verify control flow **only**; they do not establish Linux provisioning success.

Initial measured statement coverage was approximately 69% overall (agent ~33%, file helper ~89%, API ~81%). No inflated service acceptance coverage claim. Coverage artifacts are generated locally, not shipped as source.

Static review: one explicit Bandit B103 suppression for socket 0660 with a dedicated group and SO_PEERCRED UID check. Low subprocess-related findings are reviewed fixed-array operations without a shell. Medium/high scan passes; this is not penetration testing.

## Browser acceptance
Install Playwright and Chromium in a local development environment and run:
```bash
python3 tests/e2e/browser.py
```
Set CHROMIUM_PATH if Chromium is elsewhere (default `/usr/bin/chromium`), for example `CHROMIUM_PATH=/opt/pw-browsers/chromium-1243/chrome-linux64/chrome`. Set `ALMA_QA_DIR` to a folder to keep navigation screenshots. The runner starts a temporary HTTPS WSGI/SQLite app and exercises setup, login, package persistence, account retry, File Manager, backups, mail, DNS drafts, preferences, themes and logout.

Since alpha.11 it also checks compact navigation:

- Sidebar links: five for administrators and resellers, four for hosting users.
- Dashboard groups for each role. Server Administration is hidden from resellers and users, and Hosting Management from users.
- Opening secondary tools from dashboard groups.
- Search by name, description and category, result counts, the empty state, Clear search and Escape.
- Breadcrumbs, page titles, active and `aria-current` indicators.
- PHP version selection, Node.js/Python setup, application lifecycle output,
  PEAR/Perl forms and the reviewed three-application installer catalog.
- Dashboard layout at 800, 1024, 1280, 1440 and 1920 pixels: small groups share rows, large groups span them, rows have no gaps and pages have no horizontal overflow.
- Desktop collapse to an icon rail, persisted across a reload.
- The mobile drawer at 390 pixels: focus moves into it, Tab stays inside, Escape returns focus to the menu button, and the backdrop, close button and link navigation close it.

Since alpha.12 the File Manager section also covers:

- Toolbar enablement for no selection, one file, a ZIP, an image and several entries.
- Selection by checkbox, click, Ctrl-click, Select All and Unselect All.
- Column sorting, and Back, Forward, Up One Level and double-click navigation.
- The settings dialog for hidden files and searches scoped to all files.
- Single-entry copy, move, rename, permissions, extract and view.
- A multi-entry ZIP checked member by member, multi-entry deletion to Trash,
  restoring from View Trash, and Empty Trash.

Since alpha.13 the suite also checks:

- The File Manager link's per-account target, and the File Manager opening
  as a real pop-up tab without the panel shell.
- That reloading the tab keeps the folder, and Trash inside the tab.
- The editor tab:
  - the path, encoding and highlighting mode, and the line count
  - the unsaved marker in the title
  - Save Changes and Ctrl+S
  - the File Manager refreshing after a save
  - find and replace, undo, wrap, go to line and the shortcuts dialog
  - Close asking before discarding changes
  - creating a new file on the first save
  - wrapped-line numbering.

Since alpha.14 the suite also checks:

- Double-click download without starting a rename.
- The file and folder right-click menus: item order, enabled states,
  keyboard focus, Esc, outside clicks and running Download, Rename, View
  and Open from them.
- Second-click rename, including the delay, the selected base name and Esc.
- F2 rename, and rename saved by Enter or by leaving the field.

Since alpha.15 the suite delays the session check in new File Manager and
editor tabs by 0.6 seconds to simulate a remote server. It polls those tabs
every 10 ms and fails if the sign-in form or panel sidebar ever becomes
visible. This check failed on alpha.14 and passes on alpha.15.

Since alpha.16 the suite checks:

- The regrouped dashboard and its Planned tiles, and the status page they open.
- The alias tiles and their breadcrumbs.
- The requests sent by the Indexes, Hotlink Protection, Error Pages, MIME Types
  and Optimize Website screens.

`tests/test_site_options.py` validates every option. When Nginx is installed and
the test runs as root, it serves a rendered site with a real Nginx and checks:

- listings only where they are enabled, hidden files denied and PHP source never served
- the custom 404 page served as HTML, and custom MIME types
- hotlink 403s and redirects, and gzip compression.

Since alpha.17 the browser suite checks group folding, its persistence after a
reload, and search unfolding matching groups. It also checks every email tool
screen and the requests it sends.

`tests/test_mail_rules.py` covers rule validation and Sieve quoting, including
hostile text compiled with `sievec` and inspected with `sieve-dump`. Its
delivery tests run when Dovecot with Sieve is installed and the test runs as
root. They deliver real messages with `dovecot-lda` and check filing,
discarding, forwarded copies and one autoreply per sender. Further tests cover
the catch-all map with `postmap`, the Postfix log parser and the
deliverability checks.

No root adapters are simulated. The suite passed on 2026-11-23 with Playwright Chromium 1243. Earlier workspaces could not start Chromium because local socket creation was forbidden. `--no-sandbox` is used only for this isolated test process; no such browser dependency is installed on hosting servers.

## Actual Linux installation acceptance
On a **disposable clean Ubuntu 24.04 VM only**, after reviewing scripts:
```bash
sudo env ALMA_DISPOSABLE_VM=YES bash tests/installation/ubuntu_vm.sh
```
This installs real services and executes HTTPS setup/login, package/account provisioning, domain, file upload, real PHP HTTP execution, a private-state read-denial check, suspension and unsuspension. It leaves random-password test accounts for inspection and is not a production cleanup script. A failed/missing service fails the test rather than skips. This runner has **not been executed** in this delivery.

Additional required manual/live suites: second-tenant cross-access, concurrent races, useradd/reload crash recovery, socket peer denial, memory/disk quotas once implemented, disk exhaustion, certificate renewals, DNS/mail delivery, replacement-host complete-account restoration, kernel/service reboot persistence, schema upgrades and rollback. Public-DNS/mail tests need suitable infrastructure. See RELEASE_CHECKLIST.md.

## Packaging and CI
Run package twice and compare SHA256SUMS. CI checks syntax, tests, basic secret scanning and Bandit. GitHub workflow execution and dependency scanning are not claimed run. Release workflow is intentionally gated; no publishing step exists. Validate CloudFormation through AWS before any deployment. See docs/VALIDATION.md for final local evidence.


## Alpha.3 acceptance

Run the Amazon Linux installer and hosting checks on a disposable systemd EC2 VM:

```bash
sudo env ALMA_DISPOSABLE_VM=YES ALMA_TEST_SQL=YES bash tests/installation/amazon_vm.sh
```

Omit ALMA_TEST_SQL to run the core and website snapshot checks alone. The script
creates accounts and starts supported services. Use a clean VM. The local
test evidence and provider-specific checks that still require a VM are recorded
in PROGRESS.md.

## Alpha.5 mail acceptance

On a clean disposable Amazon Linux 2023 VM:

```bash
sudo env ALMA_DISPOSABLE_VM=YES ALMA_TEST_MAIL=YES bash tests/installation/amazon_vm.sh
```

The runner configures loopback Postfix and Dovecot with a short-lived test
certificate and checks SMTP authentication and relay denial, forwarding through
LMTP, IMAP quota enforcement, and archived mailbox access. Locally, generated
configurations and Postfix maps passed parser checks. The Chromium test covers
form submission using a fixture. Real mail delivery, public DNS and renewal
need service acceptance on the VM.

## Alpha.6 backup acceptance

```bash
python3 tests/integration/offsite_backup.py -v
sudo env ALMA_DISPOSABLE_VM=YES ALMA_TEST_OFFSITE=YES bash tests/installation/amazon_vm.sh
```

The integration test uses real restic and a temporary local encrypted
repository. It covers snapshot creation, selective retrieval, imported ZIP
validation, format-4 complete-member staging, site recovery, scoped retention
and an invalid password. If
restic is installed outside PATH, set `ALMA_TEST_RESTIC` to its executable.
Run the second command on a clean Amazon Linux VM with restic available
from your configured repository or installed at `/usr/local/bin/restic`.
It adds a round trip with the broker's Linux account identities and the
installed admin CLI. Test your remote destination and timer separately.

## Alpha.7 database backup acceptance

```bash
sudo env ALMA_DISPOSABLE_VM=YES ALMA_TEST_SQL=YES ALMA_TEST_OFFSITE=YES bash tests/installation/amazon_vm.sh
```

The VM runner enrolls both database engines through the installed CLI,
checks the encrypted snapshot, and verifies restored data in a separate
managed database. It checks the original data and rejects a repeated import
into the populated destination. The live Amazon Linux run is pending.

## Alpha.32 application runtime acceptance

On each disposable supported host, run the optional runtime setup, then the
full unit and browser suites. Installed acceptance must serve one Node Unix
socket app and one Python WSGI app through separate managed domains, switch a
website between every enrolled PHP profile, exercise lifecycle/status/logs and
account suspension, and install one pure PEAR package and one pure Perl module.

```bash
sudo bash installer/enable-app-runtimes.sh
sudo env PYTHONPATH=. python3 -m unittest tests.test_runtimes -v
sudo env PYTHONPATH=. ALMA_RUNTIME_ACCEPTANCE=YES \
  /opt/almapanel/venv/bin/python tests/installation/runtime_acceptance.py
```

The test must fail rather than skip when a capability advertised in
`/etc/almapanel/runtimes.json` is missing. Native PECL extensions, arbitrary
commands and package-manager flags are intentionally outside tenant scope.
The December 13 Amazon Linux 2023 run passed PHP validation, Node.js and Python
WSGI requests through generated systemd units, ACL-protected Unix sockets and
Nginx, lifecycle restart/stop, and account-local PEAR and Perl installation.

The local round trip used MariaDB 11.8, PostgreSQL 17 and real restic 0.18
on private test ports. It checked wrong-password rejection, table rows
and binary data, PostgreSQL view recovery, refusal of unsupported MariaDB
objects, and full repository data verification. The disposable VM is
required to exercise systemd and the target OS identity and socket paths.

## Alpha.8 managed DNS recovery acceptance

```bash
sudo env ALMA_DISPOSABLE_VM=YES ALMA_TEST_DNS=YES ALMA_TEST_OFFSITE=YES bash tests/installation/amazon_vm.sh
```

The VM runner changes a test zone, restores its prior export through the
administrator API and queries the active BIND service. The VM run is pending.
Locally, the restic test checks the recovered record set and can pass it to
`named-checkzone` when `ALMA_TEST_NAMED_CHECKZONE` is set. The browser test
checks draft import and rejects a backup for a different domain.

## Alpha.10 File Manager acceptance

`make check` exercises tenant boundaries, upload replay and collision
handling, partial uploads, revision checks, file permissions, paged metadata
and ZIP/Trash operations with actual files. The Chromium suite uses the live
WSGI application and an isolated filesystem fixture for the agent operation
boundary. It exercises the folder tree, keyboard-accessible controls, file
transfers, source editing, permissions, ZIP, image conversion, audio preview,
Trash restore and a mobile viewport.

An unprivileged Linux CLI run uploaded 256 MiB in 512 chunks and verified
the published file's SHA-256 checksum. The installed Amazon Linux and Ubuntu
VM tests still need to verify the service UID, ACLs and exposure through Nginx.
`tests/e2e/live_vm.py` contains those File Manager checks for a disposable VM.
