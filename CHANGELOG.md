# Changelog
## 0.1.0-alpha.34 — administrator essentials

- Terminate accounts: a suspended account can be terminated after typing its
  name. Access closes first (SSH, SFTP, FTP, remote database hosts, apps, Web
  Disk), then databases are dumped, DNS zones and mail are moved and the home
  folder is archived under /srv/almapanel/terminated before the Linux user is
  removed. Deleting the archive later frees the account name.
- Disk and inode quotas per package, enforced with Linux user quotas once
  `installer/enable-quotas.sh` has run. Packages can now be edited, and new
  limits apply to existing accounts.
- Process Manager: account processes can be stopped or killed. The agent opens
  a pidfd and checks the owner again before signalling.
- Cron Jobs take any five-field schedule or @hourly/@daily/@weekly/@monthly in
  the account's time zone, run shell commands or PHP scripts as the account in a
  limited transient unit, keep the last output and refuse schedules that run
  more often than every five minutes.
- Branding: the administrator sets a server-wide panel name, colour, logo and
  support contact; each reseller can set their own, which their customers see.

## 0.1.0-alpha.33 — remaining dashboard tools

Every tool that showed a Planned badge now has an implementation. Optional host
services are enabled with the scripts listed in docs/ROADMAP.md.

- Metrics: Visitors, Errors, Bandwidth, Raw Access Logs, Visitor Statistics and
  Resource Usage. Site logs gain referrer, browser and signed-in user fields, a
  per-site error log and 14-day rotation; a five-minute sampler records account
  CPU, memory, processes, disk and inodes.
- Files and databases: Backup Wizard; Remote Database Access for MariaDB with
  mirrored grants and an optional nftables allowlist; Git Version Control with a
  deploy key, pinned provider host keys, history, atomic deploys and rollback;
  FTP Accounts on vsftpd with TLS-only virtual users; Web Disk as a per-account
  WebDAV service behind Nginx.
- Domains: Dynamic DNS with hashed per-host tokens and a throttled update URL;
  Site Publisher templates; an original drag-and-drop Website Builder.
- Email: Address Importer, Mailing Lists, Greylisting through a fail-open
  Postfix policy service, a Challenge-Response Filter that holds unknown senders
  without sending challenges, and per-mailbox GnuPG key management.
- Security: SSH Access in a bubblewrap jail on a separate listener, Leech
  Protection for protected folders, ModSecurity with the OWASP Core Rule Set on
  Ubuntu 24.04, and a ClamAV Malware Scanner running under the account UID.
- Account: Change Language (French and Kiswahili) and Billing with package
  prices, invoices, recorded payments and optional monthly invoicing.
- A Chromium smoke test opens every new tool (`tests/e2e/tools_smoke.py`).

## 0.1.0-alpha.32 — application runtimes

- Add a root-owned runtime capability registry and per-website PHP-FPM version
  selection without changing global PHP alternatives.
- Add account-UID Node.js and Python WSGI applications behind derived Unix
  sockets, hardened generated systemd units and Nginx reverse proxies.
- Add application start, stop, restart, status, bounded journal and removal
  controls, including account suspension coupling.
- Add bounded account-local PEAR package and Perl module management with fixed
  package-manager arguments and no system package mutation.
- Preserve runtime definitions in complete-account recovery and validate every
  required PHP, Node.js and Python capability before applying recovered state.
- Complete the Software dashboard routes for PHP versions, Node.js, Python,
  Application Manager, PEAR, Perl and the three reviewed CMS installers.

## 0.1.0-alpha.31 — complete account recovery

- Add explicit format-4 complete snapshots covering websites, enrolled databases,
  managed DNS, Maildir data, root registry settings and account schedules.
- Restore only into a newly provisioned, empty, same-name account after complete
  remote-member verification and a repeated destination preflight.
- Keep destination identity, owner and package settings; remove recovered TLS
  activation until certificates are reissued and reject directory-private sites.
- Coordinate root-managed service changes with the stopped agent, keep access
  suspended during recovery and retain failed accounts disabled for reconciliation.
- Require one manual checkout update to install the expanded format-2 updater;
  subsequent signed archives can update installer recovery modules atomically.

## 0.1.0-alpha.30 — managed spam filing

- Add optional SpamAssassin classification for inbound SMTP on Amazon Linux 2023 and Ubuntu 24.04.
- Remove sender-supplied almaPanel spam markers and add one trusted marker only after scanning.
- Keep SMTP fail-open if the scanner is unavailable; messages are never rejected or deleted by this feature.
- Let each hosting account move marked messages to a Spam folder before filters, forwarding and autoresponders run.
- Add reversible `installer/enable-spam.sh enable|disable|status` administration.

## 0.1.0-alpha.1 — 2026-11-14
Private evaluation source delivery; not an approved production release.

- Original role-aware grouped-tool interface, light/dark themes and responsive navigation.
- Authentication, one-time setup, sessions, CSRF/origin checks, throttling and audit.
- Package/reseller allocation and account ownership enforcement.
- Worker queue plus restricted Linux broker and tenant file helper.
- Ubuntu installer, Nginx/PHP configurations, control-plane backup/recovery utilities.
- Automated core/security tests, VM/browser test runners, CI, deterministic packaging.
- Complete status documentation; production gate remains closed.

Unimplemented requested modules are tracked in FEATURE_MATRIX.md; no claim of production installation, GitHub publication or public installer availability.

## 0.1.0-alpha.2

- Add GitHub Release update status and immediate checks for administrators.
- Add signed application updates with a systemd timer and code rollback.
- Add regular-file copying in File Manager.

## 0.1.0-alpha.3

- Add account-scoped MariaDB and PostgreSQL with reset, import and export.
- Add domain roots, aliases, redirects, TXT proof, forward DNS and site TLS.
- Add safe ZIP operations, uploads, copying, Trash and scheduled website backups.
- Add WordPress installation, public Git staging, PHP settings and scheduled
  PHP scripts.
- Add TOTP and recovery codes, read-only API tokens, profile details, directory
  passwords and site IP denial rules.
- Add website request and PHP log views, process metrics and the Amazon Linux
  disposable-VM acceptance script.
- Normalize installed source permissions during code updates.

## 0.1.0-alpha.4

- Add an optional, separate chrooted SFTP listener and dashboard key controls.
- Remove SFTP authorization when a hosting account is suspended.
- Add DNS Track and an account-scoped operation notification inbox.

## 0.1.0-alpha.4 upgrade recovery

- Use the checkout's health check when resuming an interrupted upgrade.
- Retry the API socket, Nginx HTTPS and agent probes independently. Report
  the failing endpoint and preserve the rollback snapshot.

## 0.1.0-alpha.5

- Add optional SMTP and IMAP on Postfix and Dovecot. Mail listens locally
  by default, with explicit opt-in for public IPv4 listeners.
- Add account-scoped aliases, mail routing, mailbox provisioning, password
  resets, quotas, archiving and restoration.
- Add tests for tenant scope, relay denial, TLS authentication, LMTP delivery,
  quota checks and archived mailbox login denial.

## 0.1.0-alpha.6

- Browse and search private website ZIPs, verify their integrity and restore
  individual files to unused paths.
- Configure encrypted off-site website snapshots with restic, run backups
  on demand or daily, track progress and failure in the administrator
  dashboard, preview retention, and recover and import one site ZIP.

## 0.1.0-alpha.7

- Enroll managed MariaDB and PostgreSQL databases for encrypted off-site
  backups using their account-owned database logins.
- Record dump checksums and sizes, list and recover individual database
  dumps, and optionally import into a different empty database.

## 0.1.0-alpha.8

- Include almaPanel-managed DNS zones in encrypted off-site snapshots.
- List and recover zone records by account and domain, and load the
  verified export into Zone Editor for review and publishing.

## 0.1.0-alpha.9

- Allow the root agent to provision Linux accounts on Amazon Linux 2023.
- Set account-directory permissions explicitly under the agent's restrictive umask.
- Return structured agent errors and log Linux account-creation failures.
- Add an authorized retry for a failed or interrupted hosting-account setup.

## 0.1.0-alpha.29 — tenant DNS and DKIM visibility

- Let verified hosting accounts manage records in existing BIND zones. Keep cross-account parent zones and active DKIM records protected and reject stale drafts.
- Check active DKIM selectors in Email Deliverability and link to Zone Editor. Support long RSA DKIM TXT values as a single DNS record.

## 0.1.0-alpha.28 — managed DKIM signing

- Add a server-admin tool for generating, publishing, activating, rotating and disabling DKIM selectors per local mail domain.
- Sign authenticated SMTP submission and require the visible `From` address to match the authenticated mailbox while signing is enabled.
- Preserve the DKIM hooks when refreshing mail certificates. Enable signing explicitly with `installer/mail-dkim.sh`; see `docs/MAIL.md`.

## 0.1.0-alpha.27 — per-domain email routing

- Add a dedicated Email Routing tool for local or public-MX delivery per domain.
- Prevent remote routing while a domain still has local mailboxes or forwarders.

## 0.1.0-alpha.26 — dashboard greeting and account overview

- Add a time-aware dashboard greeting that uses the saved display name.
- Add responsive cards for live domain, database, mailbox and disk usage totals.

## 0.1.0-alpha.25 — standard HTTPS proxy support

- Allow the configured panel origin to use standard HTTPS without an explicit
  port while the health check continues to probe the private port 8443 listener.

## 0.1.0-alpha.24 — contact details

- Added +256 702 448 951 to the contact details on the sign-in page, the
  About page, the README and the security policy.

## 0.1.0-alpha.23 — product wording

- Easy Web is described as Alma Technology's publishing platform for
  websites and blogs, without naming other products.
- The About page no longer names other control panels.

## 0.1.0-alpha.22 — App Installer says what is missing

- The App Installer shows one "Before you install" checklist instead of
  repeating a combined message under every app. It names the website that
  lacks a certificate, the MariaDB databases that lack a full-access user,
  or that MariaDB is not enabled, and links to the page that fixes each one.

## 0.1.0-alpha.21 — phpMyAdmin sign-in fixes from the first server install

- phpMyAdmin sign-in tokens are now group-readable. The agent runs with
  `UMask=0077`, which left tokens at `0600`, so every sign-in said the link
  had been used or had expired.
- Reloading a used sign-in link continues an existing phpMyAdmin session
  instead of showing an error; each token still works only once.
- `enable-phpmyadmin.sh` works on Amazon Linux 2023: it keeps the
  `curl-minimal` and `gnupg2-minimal` packages, no longer lets
  `/etc/os-release` overwrite the phpMyAdmin version, verifies the release
  signature without `gpg-agent` or `gpgv`, and prints gpg's output when
  verification fails.

## 0.1.0-alpha.20 — databases like a familiar hosting panel, phpMyAdmin

- Databases now work like a familiar hosting panel: databases and database
  users are separate, both named with the account prefix (`dax_shop`,
  `dax_admin`). Create, rename and delete databases; create users, change
  their passwords, rename and delete them; add a user to a database with ALL
  PRIVILEGES or chosen MariaDB privileges; edit or remove those privileges.
- Check and repair every table of a MariaDB database.
- New Database Wizard: create a database, a user and its privileges in three steps.
- MariaDB grants escape `_`, so a grant on `dax_shop` never matches another name.
- PostgreSQL databases get a NOLOGIN owner role; assigned users become members
  and default to that role inside the database, so their tables stay shared.
  `installer/enable-databases.sh postgresql` switches the managed pg_hba rules
  from `sameuser` to `samerole`; re-run it on servers that already have PostgreSQL.
- Databases created before alpha.20 keep their hashed name and login. The login
  now appears as a user with ALL PRIVILEGES on its database.
- Import, export, off-site backups (`--user`) and the WordPress and Easy Web
  installers now take a database user and that user's password.
- phpMyAdmin with single sign-on: `installer/enable-phpmyadmin.sh` installs a
  signature-verified phpMyAdmin 5.2.3 on its own HTTPS port (8444). The
  phpMyAdmin button signs in with a per-account MariaDB login that can reach
  only that account's databases and gets a new password at every sign-in.

## 0.1.0-alpha.19

- Add a checksum-pinned Easy Web 1.0.0 application installer backed by
  `allanalmatech/easyWeb`.
- Install Easy Web under the hosting account with the existing TLS, empty
  MariaDB, staged extraction and document-root promotion safeguards.
- Make WordPress available in App Installer and add an automatic,
  checksum-pinned ClassicPress 2.8.0 installer.

## 0.1.0-alpha.18 — interface redesign

- Restyle the panel with a drafting-table theme: vellum ground, graphite text and
  one cobalt accent, with matching light and dark palettes.
- Use Fraunces for titles and figures, Geist for interface text and Geist Mono for
  paths and sizes. The fonts are self-hosted under `frontend/fonts` (SIL Open Font
  License) so the same-origin Content-Security-Policy still holds.
- Light sidebar with an accent marker on the current page; pill buttons and search;
  rounded cards; tool tiles with icon wells and a quiet Planned label.
- New sign-in screen: a dark brand panel with original contour artwork beside the form.
- New logo mark. File Manager and editor bars move to the light surface.
- No API, agent or database changes. The design source is the Doop canvas
  "almaPanel — UI redesign".
- First release published for the signed dashboard updater.

## 0.1.0-alpha.17

- Make dashboard groups foldable. Folded groups are remembered per browser,
  Expand all and Collapse all are available, and a search unfolds matching groups.
- Email (phase A): Default Address, Autoresponders, Email Filters, Global Email
  Filters, Email Disk Usage, Track Delivery and Email Deliverability.
- Autoresponders and filters write one generated, compiled Sieve script per
  mailbox. `enable-mail.sh` now installs the Dovecot Sieve plugin; re-run it on
  existing mail servers to enable these tools.
- Add `?tool=rules|usage|track|deliverability` views and `default`,
  `autoresponder` and `filters` actions to `/accounts/{id}/mail`.

## 0.1.0-alpha.16

- Reorganize the dashboard into Email, Files, Databases, Domains, Metrics,
  Security, Software, Advanced, Preferences and Billing & Support, listing every
  requested tool. Tools not built yet carry a Planned badge and open a status
  page instead of a form. See docs/ROADMAP.md for phases.
- Add Indexes, Error Pages, MIME Types, Hotlink Protection and Optimize Website
  (compression) as per-website Nginx options. The agent validates every value,
  tests the Nginx configuration and rolls back on failure.
- Add Forwarders, Directory Privacy, IP Blocker, Redirects, SSL/TLS Status,
  Two-Factor Authentication and Images tiles that open the existing tools.
- Add `GET/POST /accounts/{id}/site-options`.

## 0.1.0-alpha.15

- Stop new File Manager and editor tabs from briefly showing the sign-in form
  and the panel sidebar. Pages now start on a neutral "Opening almaPanel…"
  screen while the existing session is checked. The sign-in form appears only
  without a valid session, and full-page tabs choose their layout before
  anything is drawn.

## 0.1.0-alpha.14

- Right-click an entry in File Manager for an actions menu: Download, View, Edit,
  Move, Copy, Rename, Change Permissions, Delete and Compress, plus Open for
  folders and Extract for ZIPs. The menu works on the current selection and
  supports arrow keys, Home, End and Esc. Shift+F10 or the Menu key opens it.
- Double-click a file to download it, or a folder to open it.
- A single click selects an entry. A second, separate click on the selected entry's
  name renames it in place. Enter or leaving the field saves, and Esc cancels.
  F2, the toolbar and the menu also start renaming.
- Enter downloads the focused file or opens the focused folder.

## 0.1.0-alpha.13

- Open File Manager in its own full-page browser tab for the selected hosting
  account. The panel sidebar and dashboard link reuse one tab per account,
  and reloading the tab keeps the current folder.
- Open text files in a separate full-page editor tab, one per file. The tab has:
  - Editing path, Encoding (UTF-8), Re-open, Save Changes and Close
  - line numbers that follow wrapped lines
  - find and replace, go to line, undo and redo
  - a line-wrap toggle, font size and highlighting mode
  - a keyboard shortcuts list
- Create new files in the editor tab; the file is created on the first save.
- File Manager refreshes the open folder when an editor tab saves into it.
- Show Trash inside the File Manager tab with restore and permanent deletion.
- Images, audio, video and ZIP files still preview inside File Manager.

## 0.1.0-alpha.12

- Redesign File Manager with a search bar scoped to all files or the current
  folder, an action toolbar, a folder panel with path box and Collapse All, and
  a navigation bar with Home, Up One Level, Back, Forward, Reload, Select All,
  Unselect All, View Trash and Empty Trash.
- Select several entries with checkboxes, Ctrl-click, Shift-click, Select All
  or Ctrl+A. Toolbar actions enable only when the selection supports them.
- Copy, move, delete, change permissions and compress several entries at once;
  rename, download, edit, view and extract a single entry.
- Sort by name, size, modification time, type or permissions, with folders first,
  and show a readable file type for each entry.
- Add a File Manager settings dialog for hidden files and an owner/group column.
- Add the `names` field to the `archive` file action to ZIP several entries
  from one folder, with the existing archive limits and path checks.
- File Manager uses the full workspace width.

## 0.1.0-alpha.11

- Shorten the sidebar to Dashboard, Hosting Accounts (administrators and resellers),
  File Manager, Domains and Preferences. Every other tool opens from a dashboard group.
- Add a shared, role-filtered tool catalog for the dashboard, search and breadcrumbs.
- Search matches tool names, descriptions and category names, shows a result count,
  and has an empty state and a clear action.
- Place smaller dashboard groups side by side on wider screens without leaving gaps.
- Add original sidebar icons, active and current-page indicators, readable breadcrumbs
  and page titles.
- Collapse the desktop sidebar to an icon rail and remember the choice per browser.
- Add a mobile navigation drawer with a close button, backdrop, Escape key and focus handling.
- Return to the dashboard after sign-out so the next user does not open the previous user's tool.
- Extend Chromium acceptance to administrator, reseller and hosting-user navigation.

## 0.1.0-alpha.10

- Add a nested, paged folder browser, ownership and real account storage usage.
- Upload multiple files up to 256 MiB each with progress, cancellation, retryable chunks and atomic publication.
- Add an editable syntax-highlighted source view with revision checks.
- Preview media and ZIPs, resize and convert raster images, and browse destinations for file operations.
- Test file workflows in Chromium and validate transfer and archive limits on Linux.
