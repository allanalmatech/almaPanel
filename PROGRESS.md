# Development progress
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

## 2026-11-14 · 0.1.0-alpha.1
Phase: **Milestone 1 implemented in part; selected Milestone 2/4/5 core paths coded; production gates blocked.** No milestone requiring actual Linux acceptance is marked complete.

### Implemented functionality and changed files
- `backend/`: SQLite/session/auth/RBAC primitives and WSGI API; schema under `database/migrations/`.
- `agent/`: restricted root broker, generated Nginx/PHP configs, tenant-UID file helper; local tests cover safe file access and configuration rollback logic.
- `worker/`: queued operation processing, result/audit persistence, suspended-login synchronization and interrupted-job handling.
- `frontend/`: original grouped tools, administrator/reseller/user navigation, account/package forms, file manager, jobs, preferences and real-state statistics.
- `installer/`, `services/`: Ubuntu install/preflight, TLS bootstrap, systemd units, health/diagnostics, control-plane snapshots/restore and non-destructive disablement. Updates explicitly unavailable.
- `tests/`, `.github/`, `scripts/`: local tests, separate VM/browser acceptance runners, CI, release gate and deterministic packaging.
- Root and `docs/`: architecture, scope matrix, backlog, API/OpenAPI, EC2 instructions and readiness evidence.

### Commands and results
- `python3 -m unittest discover -s tests -v`: 34 passed.
- `make check`: unit tests, Python compile, JavaScript syntax and installer shell syntax passed.
- `python3 -m coverage run --source=backend,agent,worker -m unittest discover -s tests`: passed; approximately 69% statement coverage at initial measurement. Agent coverage is low because actual root service execution was not performed.
- `python3 -m bandit -r backend agent worker -ll -ii`: no medium/high findings after documenting the intentionally group-accessible broker socket. Low subprocess findings remain for reviewed fixed command arrays.
- `python3 tests/e2e/browser.py`: **blocked/failed at Chromium launch**, socket creation not permitted in this workspace; no UI success claimed.
- Live installer and `tests/installation/ubuntu_vm.sh`: **not run**; workspace is not a clean Ubuntu root/systemd VM.
- Packaging and repository verification: see `docs/VALIDATION.md` for final commands/results.

### Known limitations and blockers
The implementation is a real but incomplete evaluation core. No mail/hosted-database/DNS/ACME/Git/app/WordPress/SSH/cron modules, full backups, cgroup/disk quotas, MFA or tested upgrades. Browser validation and live VM acceptance are outstanding. No access to an EC2 instance, test domain, public installer host or GitHub remote is configured. Owner license/signing approvals remain unresolved. Unsupported modules are not simulated and do not appear as functional tools.

### Next actions
1. Run local browser acceptance on a host that permits Chromium sockets.
2. Execute the disposable-VM runner on Ubuntu 24.04 amd64; fix actual install issues and retain complete logs; repeat arm64.
3. Verify two hostile tenants, socket isolation, service config failures and reboot behavior.
4. Complete database/DNS/ACME/Git and customer-backup modules with real-service tests, then the remaining milestones.
5. Complete all release acceptance criteria and independent security review before signing/publishing.

## 2026-11-14 — Backlog reconciliation and File Manager work
The complete 18-area checklist is recorded in TODO.md. Amazon Linux installation
and initial setup passed according to the supplied EC2 logs and user testing.
Alpha.2 source is published with file copying and signed application-update code.
Signing-key enrollment, release assets and live rollback acceptance remain pending.

Current implementation focus: hidden-file visibility and tenant-scoped permission
editing. Broader modules remain open. Next work is safe archive handling, followed
by customer database provisioning and per-domain site configuration.

Implemented in this increment: hidden-files toggle and account-owned permission
editing using no-follow descriptors. Only 600/640/644/700/750/755 modes are allowed.
Symlinks, hardlinked regular files and non-owned entries are rejected.
Validation: 37 local tests passed plus Python, JavaScript and shell syntax checks.
Browser and live EC2 permission/ACL behavior still require acceptance.

## 2026-11-14 · 0.1.0-alpha.3

Implemented account-scoped MariaDB and PostgreSQL, per-domain Nginx roots,
aliases and redirects, tenant DNS proof, BIND forward zones, site certificate
upload, Certbot issuance and renewal, and WordPress initialization. Added
bounded ZIP create/extract, recursive copy and search, private Trash, uploads,
previews, website snapshot and restore, daily/weekly backup schedules and
tenant SQL transfers. Added public Git source staging, account PHP settings
and scripts on a schedule, TOTP/recovery codes, read-only tokens, profile
details, directory passwords, IP denial rules and recent website/process
metrics. Existing alpha.2 installations can upgrade from the Git checkout.

Verification completed in this workspace:

- 53 Python tests, Python compile, JavaScript and shell syntax checks.
- Real Chromium over local HTTPS for setup, sign-in, packages, search, profile,
  API token creation, mobile navigation, theme and logout. The standard
  Chromium launcher was blocked, so this run used Chromium headless shell.
- Real MariaDB 11.8 and PostgreSQL 17 over loopback. Create, read/write,
  ownership denial, size and delete worked for two database owners.
- Real BIND zone validation and Nginx generated-config validation.
- Real Nginx HTTPS requests verified directory passwords on static and PHP
  routes. The test used a temporary self-signed certificate and high ports.
- Real PHP 8.4 and the pinned WordPress bundle initialized MariaDB tables and
  the WordPress admin account. The test used loopback SQL transport.
- Real Git archive staging of a local test commit. Public provider fetch
  still needs acceptance from the deployment host.

These service checks use local Debian packages and temporary data, so the
Amazon Linux/Ubuntu installers, systemd, public ACME, DNS delegation, PHP-FPM
ACL behavior, reboot and signed update failure recovery still need a live VM.
Run the disposable Amazon Linux acceptance script in tests/installation with
SQL tests enabled to check the production adapters.

Open modules include mail, FTP/WebDAV, SSH/SFTP, terminal, Node/Python/Ruby
runtimes, OS quotas, private Git deployment, additional app management, DNSSEC
and secondary DNS, full-account snapshots, remote backup and migration.
The detailed status is in FEATURE_MATRIX.md and TODO.md.

## 2026-11-14 · 0.1.0-alpha.4

Added optional tenant SFTP on a separate OpenSSH listener with per-account
chroots and Ed25519 public key registration. Suspension removes authorization
for new SFTP sessions. Also added DNS Track and an in-panel operation inbox.
Local unit tests and sshd configuration validation passed. The disposable VM
runner now includes SFTP upload, chroot and revocation acceptance. The live
Amazon Linux SFTP run is still pending.

### EC2 upgrade recovery

The EC2 checkout reached alpha.4. Recovery on the installed instance stopped
after Nginx and PHP configuration validation with curl exit code 7. Updated
the upgrade to use the health check from the checkout, wait for the API socket,
HTTPS and agent separately, and identify failing endpoints. The operator
confirmed the retry worked on their EC2 instance. `make check` passed 57
tests. A local harness verified delayed startup and persistent connection
failure handling. The basic secret scan passed.

## 2026-11-14 · 0.1.0-alpha.5

Added Email Accounts and local routing for assigned domains. The optional
installer configures Postfix SMTP, authenticated TLS submission and Dovecot
IMAP/LMTP for virtual mailboxes with per-mailbox quotas. Mail starts in
loopback mode. Mailbox password changes, archive and restore, forwarding and
new-session denial on account suspension are implemented.

- `make check` passed 62 tests and Python, JavaScript and shell syntax.
- Chromium passed the panel browser checks, including creating a mailbox
  through a test API fixture. That check verified the form and request.
- Dovecot 2.3 and Postfix 3.7 parsed local generated configuration. Postfix
  read generated recipient and sender maps using a loopback adapter for
  interface enumeration in the workspace.
- The basic secret scan, OpenAPI validation and Bandit at the CI threshold passed.

The disposable Amazon Linux runner now includes SMTP relay denial, authenticated
submission, local forwarding, IMAP quota enforcement and archive access checks.
It still needs a live VM run. Public mail DNS, TLS certificate renewal, EC2
outbound delivery, DKIM/SPF/DMARC, spam filtering, webmail, logs and mail recovery
remain open. The production release gate remains closed.

## 2026-11-14 · 0.1.0-alpha.6

Website Backups can browse and search existing ZIPs, verify each file, and
recover an individual file to an unused path. The same account Linux identity
and file descriptor checks are used for backup creation and restore.

Added root-configured restic repositories for encrypted local, S3 and SFTP
website snapshots, an optional daily timer, a dashboard run/status screen,
host-scoped retention, and recovery into a private account backup list.
S3 uses scoped credentials in a mode-0600 file. SFTP checks a pinned host key.

- `make check` passed 66 local tests plus Python, JavaScript and shell syntax.
- Chromium exercised backup creation, browsing, verification and single-file
  recovery against the actual filesystem helper through a local HTTP fixture.
  It also exercised the off-site dispatch and progress display with a fixture.
- Restic 0.18 passed a local encrypted recovery drill, full repository check,
  wrong-password rejection and scoped retention. Upload and retrieval also
  passed against local HTTPS S3 and SSH/SFTP protocol fixtures.
- OpenAPI validation, Bandit at the CI threshold, the basic secret scan and
  systemd unit verification passed.

The optional disposable Amazon Linux runner exercises the installed CLI and
tenant-owned backup import. Live startup, scheduled jobs and remote-provider
recovery on EC2 remain pending. Off-site snapshots cover website files. SQL,
mail, DNS and full-account disaster recovery remain open.

## 2026-11-15 · 0.1.0-alpha.7

Off-site snapshots include selected managed MariaDB and PostgreSQL databases.
The administrator enrolls each database using its verified owner login.
Database clients run under the hosting UID. Recovery validates the checksum
and can import into a separate empty database in the same account. Database
enrollment, staging and restore commands are in [docs/BACKUPS.md](docs/BACKUPS.md).

- `make check` passed 70 tests plus Python, JavaScript and installer syntax checks.
- Chromium passed the panel workflows, including off-site backup status.
- The local test ran real MariaDB 11.8 and PostgreSQL 17 on loopback and used
  restic 0.18 to archive and recover both databases. Both engines recovered
  rows and binary values. PostgreSQL also recovered a view. Incorrect
  credentials and occupied destinations were rejected, and the repository
  passed a full data check.
- The restic integration tests passed website recovery, retention, a legacy
  alpha.6 website snapshot and invalid-archive handling.
- OpenAPI validation, the basic secret scan, Bandit at the CI threshold,
  and systemd unit verification passed.

MariaDB capture covers InnoDB tables. Each database capture has its own
consistency point. The daily timer and remote recovery on EC2 require live
acceptance. Mailbox, DNS, panel state and full-account recovery remain open.

## 2026-11-15 · 0.1.0-alpha.8

Managed DNS zones now join the encrypted off-site snapshot. Each record
export is bound to its source domain, checked against the snapshot hash,
and loaded as a draft by Zone Editor. An administrator reviews and
publishes the draft through the existing BIND configuration workflow.

- `make check` passed 71 tests plus Python, JavaScript and shell syntax checks.
- Restic recovered and verified an exported DNS zone. BIND 9 accepted the
  file rendered from its recovered records. Website recovery and previous
  snapshot formats also passed.
- Chromium loaded the restored DNS draft for the matching domain and rejected
  a different domain. The MariaDB and PostgreSQL round trips passed again.
- OpenAPI validation, Bandit at the CI threshold, the basic secret scan and
  systemd unit verification passed.

The disposable Amazon Linux test can publish the recovered zone and query
the running BIND service. Live EC2 and remote storage acceptance remain
open. Mailbox, panel state and full-account recovery remain open.

## 2026-11-15 · 0.1.0-alpha.9

The EC2 agent journal recorded a failed `useradd` and a follow-on exception
that hid the error. A live mount check confirmed that the agent saw `/etc` as
read-only and that the attempt left no Linux user, group or home. The agent saw
the mount as writable after the provisioning drop-in was applied.

Updated the agent, systemd unit and checkout upgrade path for local account
creation. The hosting-account list now exposes a scoped retry action for the
existing row, and the agent refuses to adopt partial Linux resources. Also set
the owner/group access on new account homes independently of the service umask.

`make check` passed 75 tests. Chromium exercised the retry UI against the real
WSGI API and showed the queued job for the same account. Live confirmation of
the user's retried account and Linux PHP-FPM pool is pending.

## 2026-11-15 · 0.1.0-alpha.10

File Manager now has a folder tree and paged listing, recursive name search,
individual transfer progress, a syntax-highlighted editor, image conversion
and media and ZIP previews. The destination picker covers copying, moving,
archiving, extracting and Trash restore. The partitioned file API builds
on Linux account identities and descriptor-relative file access.

The agent and frontend changes are in `agent/files.py`,
`agent/file_tools.py`, `agent/uploads.py`, the scoped Files API and the
new `frontend/files.js` and `frontend/file_editor.js` views.
`TODO.md`, the feature matrix, user guides and OpenAPI record the new behavior.

- `make check` passed 80 tests. The Chromium suite passed on the local
  HTTPS WSGI application and a real filesystem fixture.
- An unprivileged Linux CLI run uploaded 256 MiB and verified its checksum.
  The encrypted restic website and DNS recovery tests also passed.
- The installed-VM checklist now exercises multi-chunk upload, actual
  tenant ownership, Nginx read access, ZIP extraction and Trash recovery.

Browser and Linux acceptance results cover the evaluation build locally.
Installed Amazon Linux and Ubuntu acceptance, maximum-size browser download
and additional browser engines are open. The production release gate remains
closed.

## 2026-11-23 · 0.1.0-alpha.11

The owner asked for a short sidebar, with most tools on the dashboard. The
previous workspace and its uncommitted navigation changes were not available,
and GitHub had nothing newer than alpha.10. The navigation was rebuilt from the
recorded requirements on top of commit `4110ffa`.

The sidebar now has Dashboard, File Manager, Domains and Preferences, plus
Hosting Accounts for administrators and resellers. One catalog in
`frontend/app.js` drives the dashboard groups, search, breadcrumbs and role
filtering. Server Administration is shown only to administrators, and Hosting
Management to administrators and resellers. The server-side role and ownership
checks are unchanged.

Search matches tool names, descriptions and group names. It shows a result
count, an empty state and a clear action. Small groups share rows on wide
screens, and the last unpaired group stretches to fill its row. The desktop
sidebar collapses to an icon rail and remembers the choice. On phones, the
drawer moves focus inside, keeps Tab within it, and closes with Escape, the
backdrop, the close button or a link. Signing out returns to the dashboard.

- `make check` passed 80 tests, and the secret scan passed.
- The Chromium suite passed with the new navigation checks for administrator,
  reseller and hosting-user roles, five layout widths and a 390-pixel phone.
- No API, agent or database changes. Installed Amazon Linux acceptance of
  the new navigation is pending the owner's upgrade.

## 2026-11-23 · 0.1.0-alpha.12

File Manager was reorganized around a toolbar layout at the owner's request.
It uses original almaPanel icons and branding. The screen has scoped search,
an action toolbar enabled by the current selection, a folder panel with a
path box, Collapse All and the tree, and a navigation bar with Back/Forward
history, Select All/Unselect All, View Trash and Empty Trash. Users select
entries with checkboxes, Ctrl-click or Shift-click, and can copy, move,
delete, change permissions on or compress several at once. The listing sorts
by any column and shows readable file types.

The agent's `archive` action accepts `names`, a list of entries in one
folder, so Compress can make one ZIP from a mixed selection. It reuses the
existing per-entry checks, shared size and entry budgets, staged output and
no-overwrite publication. It rejects traversal, nested names, duplicates,
reserved names, links and destinations inside a selected folder. Other bulk
actions call the existing single-entry operations in turn and report each
failure.

- `make check` passed 81 tests, including the new multi-entry archive test.
- The Chromium suite passed the new File Manager workflow against a real
  filesystem fixture, plus all earlier navigation, mail, backup, DNS and
  preference checks.
- Installed Amazon Linux acceptance of the bulk operations is pending.

## 2026-11-23 · 0.1.0-alpha.13

The owner asked for File Manager and the editor to open fully in separate tabs.
The panel's File Manager link now opens `#filemanager?account=ID` in a tab
named for the account. That page hides the panel shell and fills the window.
Edit, View for text, New file and text file names open `#editor?account=ID&file=…`
in a tab named for the file. The editor follows the reference layout, with
original controls and styling. It keeps the existing revision-checked UTF-8
save path and the 1 MiB limit. Line numbers measure wrapped lines so they stay
aligned. Saves are announced through a BroadcastChannel, and File Manager
refreshes the matching folder. Trash now opens inside the File Manager tab.
Media and ZIP previews stay inline. No API or agent changes.

- `make check` passed 81 tests.
- The Chromium suite passed with real pop-up tabs for File Manager and the
  editor, including the cross-tab refresh, unsaved-change prompts and
  wrapped-line numbering.

## 2026-11-23 · 0.1.0-alpha.14

The owner asked for familiar mouse behavior in File Manager. Right-clicking an
entry opens an actions menu in the requested order, which uses the toolbar's
commands and enable rules. Right-clicking outside the current selection
selects that entry first. Double-clicking downloads a file or opens a folder.
A second click on a selected entry's name renames it in place after a short
delay. A double-click cancels that pending rename, so it does not start
renaming. The old rename dialog was replaced by inline renaming. Text files
now open from Edit, View or the menu rather than a single click on the name.
No API or agent changes.

- `make check` passed 81 tests.
- The Chromium suite passed the new menu, double-click and rename
  checks, along with all earlier workflows.

## 2026-11-23 · 0.1.0-alpha.15

The owner saw new tabs briefly show the sign-in form before opening.
The page markup showed the sign-in section by default until `/api/me` confirmed
the shared session. Over a remote connection, the form was visible long enough
to look like a second login. The panel shell also appeared before the tab
switched to its full-page layout. The page now starts on a neutral loading
screen, reveals the sign-in form only when the session check fails, and picks
the full-page layout from the address before boot. No sign-in or session
behavior changed.

- `make check` passed 81 tests.
- A new browser check delays the session check and polls for any visible
  sign-in form or sidebar. It reproduced both flashes on alpha.14 and passes now.

## 2026-11-23 · 0.1.0-alpha.16

The owner asked for the complete tool set shown in two reference screenshots:
Email, Files, Databases, Domains, Metrics, Security, Software, Advanced,
Preferences and Billing & Support. docs/ROADMAP.md maps all of them. Each tool
is available, an alias of an existing tool, planned in phases A–E, not bundled
(a third-party product), or not applicable (Apache Handlers under Nginx).

The dashboard now lists all 84 tools for administrators, 40 of them available.
Planned tiles carry a badge and open a status page. This increment adds five
working tools as per-website Nginx options in `agent/site_options.py`: Indexes,
Error Pages, MIME Types, Hotlink Protection and Optimize Website. Values are
validated against strict patterns, script extensions are refused, and
deny rules stay ahead of hotlink rules. Configurations are applied through
the existing `nginx -t` and rollback path. Sites without options render
exactly as before.

- `make check` passed 92 tests, including 11 website option tests. Two of
  them serve a rendered site with Nginx 1.24 and check its behavior over HTTP.
- The Chromium suite passed the regrouped dashboard, alias tiles, planned
  status page and the five new tool screens.
- Installed Amazon Linux acceptance is pending.

## 2026-11-23 · 0.1.0-alpha.17

The owner asked for foldable dashboard groups and to start the remaining tools.
Group headings are now fold buttons with remembered state, Expand all and
Collapse all. A search shows matching groups unfolded without changing the
saved state.

Phase A email work added seven tools on the existing Postfix and Dovecot
setup, mostly in `agent/mail_rules.py`:
- Default Address: a Postfix catch-all with identity entries, so real
  mailboxes still receive their mail.
- Autoresponders, Email Filters and Global Email Filters: one generated
  Sieve script per mailbox. It is built from validated rules, compiled with
  `sievec` before the settings are saved, and written without following
  links in the mail store.
- Email Disk Usage.
- Track Delivery: journal-based and scoped to the account's domains.
- Email Deliverability: MX, SPF and DMARC checks with suggested records.

`enable-mail.sh` now installs the Sieve plugin and records it in the mail
profile. Existing servers re-run it.

- `make check` passed. New tests deliver real mail with Dovecot 2.3.21 and
  check filing, discarding, forwarded copies and one autoreply per sender.
  Hostile filter text compiles into no extra Sieve commands.
- The Chromium suite passed the fold controls and every new email screen.
- Open: confirm the AL2023 Sieve package on EC2, DKIM signing, spam filtering,
  greylisting, routing and the importer.

## 2026-12-08 · 0.1.0-alpha.18 interface redesign

The owner asked for a more aesthetic interface. The design was explored on a Doop
canvas (dashboard, File Manager in dark mode and sign-in), then ported to
`frontend/style.css` as a theme layer over the existing CSS variables, so markup,
element IDs and behavior are unchanged. The sign-in brand panel gained new markup
and the `/contour.svg` artwork. Four self-hosted WOFF2 fonts and the artwork were
added to the static allowlist in `backend/app.py`.

- `make check` passed 107 tests (8 skipped).
- The Chromium suite passed. One assertion compared group headings in upper case,
  which matched the old CSS text-transform; it now compares case-insensitively. The
  Planned label uses small caps rather than text-transform so its text stays "Planned".
- Screenshots reviewed: dashboard at 1920 px, collapsed rail, mobile drawer, File
  Manager selection, editor, and sign-in on desktop and phone.
- Open: owner review, dark-theme screenshot pass of every tool screen, Firefox and
  Safari checks, and acceptance on the installed Amazon Linux panel.
- Released as 0.1.0-alpha.18, the first GitHub Release for the signed dashboard
  updater. Servers upgrading from alpha.16 should re-run `installer/enable-mail.sh`
  for the alpha.17 mail filters, because releases replace application code only.
- Published v0.1.0-alpha.18 as the first signed GitHub Release; the EC2 dashboard
  updater verified it and reports the installed version as current. Release steps are
  in docs/RELEASING.md, and `installer/enable-dashboard-updates.sh` enrolls the key.

## 2026-12-11 · 0.1.0-alpha.19 application installer

- Added automatic, checksum-pinned installers for WordPress, Easy Web and
  ClassicPress, all using HTTPS sites and dedicated empty MariaDB databases.
- CMS source URLs, checksums and archive layouts are fixed in the agent; browser
  requests cannot provide download URLs or commands.
- Source is ready for the signed alpha.19 update build. Existing servers remain
  on alpha.18 until the release manifest is signed by the enrolled release key.

## 2026-12-11 · 0.1.0-alpha.20 databases and phpMyAdmin

Databases were rebuilt to match a familiar hosting panel at the owner's request:
separate databases and users with the account prefix, Add User To Database with
ALL PRIVILEGES or chosen MariaDB privileges, editing and removing privileges,
password changes, rename and delete for both, MariaDB check and repair, and a
Database Wizard. It ships as alpha.20 because Dax's installers already used alpha.19, and a
checkout with the installed version number is not copied by enable-updates.sh.

- MariaDB GRANT targets escape `_` and `%`; a real test confirms a grant on
  `account_shop` does not reach `accountxshop`.
- PostgreSQL: each database has a NOLOGIN owner role; assigned users are members
  and use `ALTER ROLE … IN DATABASE … SET role` so shared objects belong to the
  owner. pg_hba moves from `sameuser` to `samerole`; `enable-databases.sh`
  upgrades existing servers in place.
- Pre-alpha.20 databases keep their hashed name; their login is recorded once as
  a user with ALL PRIVILEGES.
- `make check` 118 tests passed (8 skipped); `tests/integration/database_users.py`
  passed against MariaDB 10.11 and PostgreSQL 16; the Chromium suite passed with a
  new Databases and Database Wizard flow.
- phpMyAdmin access added the same day: `installer/enable-phpmyadmin.sh` installs
  signature-verified phpMyAdmin 5.2.3 on port 8444 with its own PHP pool. The
  Databases page signs in with a per-account login (`ap_pma_<account>`) that is
  re-keyed at every sign-in and granted only the account's MariaDB databases.
  Real MariaDB tests confirm it cannot reach another account, a look-alike name
  or `mysql`; PHP tests cover the one-time token and session cookie flags. The
  phpMyAdmin application itself is not exercised here (its download host is not
  reachable from the build workspace); the first full run is on the server.

## 2026-12-12 · 0.1.0-alpha.25 standard HTTPS proxy support

The panel can now use a standard HTTPS public origin without exposing its private
port 8443 listener. The health check accepts an origin with no explicit port but
continues to verify the loopback listener through its `localhost` certificate.

- The Amazon Linux evaluation server was backed up and upgraded successfully.
- A Cloudflare Tunnel publishes `https://almapanel.asutdev.site` while public
  access to EC2 port 8443 remains closed.
- Local and installed health checks pass at alpha.25; the public health endpoint
  returns alpha.25, and origin enforcement rejects a foreign Origin with 403.

## 2026-12-12 · 0.1.0-alpha.26 dashboard greeting and account overview

The remaining dashboard composition from the alpha.18 design is implemented.
The header greets the signed-in user by saved display name, or username when no
display name exists. Four linked cards show live values for the selected hosting
account: domains, databases, mailboxes and disk usage.

- Profile changes update the greeting immediately without another sign-in.
- The cards use the existing account stats operation and show unavailable values
  honestly instead of introducing sample data.
- Chromium covers values, profile refresh and a single-column 390 px phone layout.

## 2026-12-12 · 0.1.0-alpha.27 per-domain email routing

Email Routing is now a dedicated available tool. Every website domain is shown
as Local or Remote. Local domains use the managed Postfix virtual mailbox map;
remote domains are absent from that map, so delivery follows public MX records.

- Tenant and reseller changes still require the existing DNS ownership proof.
- A domain cannot switch to remote delivery until its local mailboxes are
  archived and its forwarders removed.
- Unit tests cover the combined local/remote inventory. Chromium covers both
  route changes and the in-use-domain safeguard.

## 2026-12-12 · 0.1.0-alpha.28 managed DKIM signing

- Administrators can stage a per-domain RSA-2048 selector, publish its TXT
  record, and activate, rotate or disable signing from the CLI.
- The authenticated submission service validates the single visible From
  address before OpenDKIM signs. The signing and policy sockets are private.
- Amazon Linux 2023 loopback acceptance verified delivered signatures against
  the fixture public key, rejected mismatched and multiple From addresses, and
  confirmed selector rotation and disable. Public DNS and external mail
  acceptance remain separate.

## 2026-12-12 · 0.1.0-alpha.29 tenant DNS and DKIM visibility

- Verified hosting accounts can edit existing authoritative zones. Zone lifecycle
  remains administrator-controlled; stale drafts, cross-account parent edits,
  and changes to existing active DKIM records are rejected.
- Email Deliverability compares the active selector’s public key with DNS.
  Public delivery and automatic record publication remain open.

## 2026-12-12 · 0.1.0-alpha.30 managed spam filing

- Added optional distro-native SpamAssassin scanning on a private loopback
  service and an inbound-only Postfix Milter. The Milter removes forged managed
  headers, leaves authenticated DKIM submission unchanged and fails open.
- Added account-controlled generated Sieve filing into Spam before custom
  filters, forwarding and autoresponders. Messages are not rejected or deleted.
- Added reversible installation, service isolation, unit/Sieve/browser coverage
  and Amazon Linux installed-service acceptance.

## 2026-12-12 · 0.1.0-alpha.31 complete account recovery

- Added explicit format-4 snapshots for websites, enrolled databases, managed
  DNS, Maildir data, root registry settings and account schedules.
- Added strict same-name empty-destination preflight, complete member staging,
  checksums, database/DNS consistency checks and recovery-state markers.
- Added root-only orchestration that disables login, coordinates with the agent
  lock, applies services while suspended and retains failures for reconciliation.
- Added unit coverage for archive safety, race checks, schedule remapping,
  ordered completion and failure state, plus real-restic complete staging.

## 2026-12-12 · 0.1.0-alpha.32 application runtimes

- Added root-controlled PHP, Node.js, Python, PEAR and Perl capability profiles.
- Added per-website PHP pool selection with legacy socket compatibility and
  all-validator-before-reload rollback behavior.
- Added account-UID Node and Python services over Unix sockets, hardened units,
  Nginx proxying, lifecycle/status/log controls and suspension coupling.
- Added account-local PEAR and Perl package trees and completed the Software
  dashboard routes for all requested runtime tools.
- Passed 177 Linux tests and installed Amazon Linux acceptance for generated
  Node.js/Python units, Unix-socket Nginx proxying, PEAR and Perl packages.

## 2026-12-17 · 0.1.0-alpha.33 remaining dashboard tools
All 25 tools that showed Planned are implemented (see CHANGELOG).

## 2026-12-17 · 0.1.0-alpha.34 administrator essentials
Account termination with archive, package disk and inode quotas, Process Manager,
cron schedules with commands, and server/reseller branding.
