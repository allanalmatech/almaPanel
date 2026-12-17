# TODO
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

Legend: [ ] not started; [~] in progress; [x] completed **local subtask**. No full Linux feature is complete before live acceptance. See FEATURE_MATRIX for scope.

## Milestone 1 — Foundation
- [x] Create versioned source layout and ownership notices.
- [x] Implement/test authentication, SQLite schema, API and authorization locally.
- [x] Implement/test file-descriptor boundaries with real temporary files.
- [~] Root broker, worker, shell and installer: code present; VM/UI acceptance incomplete.
- [ ] Verify first boot and reboot on Ubuntu amd64 and arm64.

## Milestone 2 — Hosting core
- [~] Linux accounts, PHP pools, HTTP vhosts, basic file manager.
- [ ] Customer databases, DNS and domain verification.
- [x] Extend File Manager with the advanced operations tested in alpha.10.

## Milestone 3 — Hosting services
- [~] Mail, ACME renewal, SFTP/SSH, cron, Git, application hosting.

## Milestone 4 — Advanced hosting
- [~] Reseller account allocation and domain-count packages.
- [ ] Real disk/cgroup/inode/bandwidth quotas and full customer backups.
- [ ] WordPress/application installer and runtime managers.

## Milestone 5 — Administration
- [~] Service restarts, audit, jobs and real host statistics.
- [ ] System networking, updates, migration, notifications and security modules.

## Milestone 6 — Hardening
- [x] Local core/security tests and Python/JavaScript/shell syntax checks.
- [x] Static security review at medium/high threshold, documented socket exception.
- [ ] Complete browser acceptance (Chromium blocked by workspace).
- [ ] Live tenant isolation, quotas, install/reboot, upgrade/rollback, full restore, failure recovery.
- [ ] Independent security review and dependency/supply-chain hardening.

## Milestone 7 — Release
- [~] Deterministic evaluation source archive and GitHub workflows.
- [ ] Owner license approval and signed-release trust.
- [ ] Publish approved GitHub repository and public installer infrastructure.
- [ ] Satisfy all mandatory acceptance gates; only then publish production artifacts.

## Detailed scope backlog

### Foundation
- [~] Repository structure
- [~] Branding and ownership
- [~] Architecture and documentation
- [~] Database schema
- [~] Authentication
- [~] Authorization
- [~] API
- [~] Privileged agent
- [~] Frontend shell
- [~] Installation framework

### Files
- [~] File Manager — Linux and browser checks pass; live VM acceptance remains open
- [x] Images — locally verified in alpha.10
- [ ] Directory Privacy
- [~] Disk Usage
- [ ] Web Disk
- [ ] FTP Accounts
- [ ] FTP Connections
- [ ] Backup
- [ ] Backup Wizard
- [ ] Git Version Control
- [x] Archive creation — locally verified in alpha.10
- [x] ZIP extraction — locally verified in alpha.10
- [x] Trash and restore — locally verified in alpha.10
- [x] Permissions editor — locally verified in alpha.10
- [x] Syntax highlighting — locally verified in alpha.10
- [x] Hidden files toggle — locally verified in alpha.10
- [x] Drag and drop upload — locally verified in alpha.10

### Databases
- [ ] phpMyAdmin
- [ ] MySQL Databases
- [ ] MySQL Database Wizard
- [ ] Remote MySQL
- [ ] PostgreSQL Databases
- [ ] PostgreSQL Database Wizard
- [ ] PostgreSQL administration UI
- [ ] Database backup and restore
- [ ] Database import/export

### Domains
- [~] Domains
- [~] Addon Domains
- [~] Subdomains
- [~] Aliases
- [ ] Redirects
- [ ] Zone Editor
- [ ] Dynamic DNS
- [ ] DNS templates
- [ ] Nameserver configuration
- [ ] DNSSEC
- [ ] DNS import/export
- [ ] Domain verification
- [~] Document roots

### Email
- [~] Email Accounts with mailbox quotas, archives and password resets. Live acceptance pending.
- [~] Forwarders with alias loop validation. Live acceptance pending.
- [~] Local mail routing for assigned domains. Remote routing remains open.
- [ ] Autoresponders
- [ ] Default Address
- [ ] Mailing Lists
- [ ] Track Delivery
- [ ] Global Email Filters
- [ ] Email Filters
- [ ] Email Deliverability
- [ ] Address Importer
- [x] Spam Filters: inbound SpamAssassin marker and per-account Spam-folder filing (alpha.30).
- [ ] Encryption
- [ ] Calendars and Contacts
- [ ] Webmail
- [ ] Mailbox migration
- [~] Postfix and Dovecot setup. Validate local SMTP/IMAP and public delivery on the target host.
- [~] SpamAssassin filtering and managed DKIM signing are available; public delivery acceptance remains gated by network and DNS setup.

### Metrics
- [ ] Visitors
- [ ] Errors
- [ ] Bandwidth
- [ ] Raw Access Logs
- [ ] Web analytics
- [ ] Resource Usage
- [~] CPU Usage
- [~] Memory Usage
- [ ] Processes
- [ ] Inode Usage
- [ ] I/O Usage

### Security
- [ ] SSH Access
- [ ] SSL/TLS
- [ ] SSL/TLS Status
- [ ] Hotlink Protection
- [ ] IP Blocker
- [ ] ModSecurity
- [ ] Two-Factor Authentication
- [ ] Leech Protection
- [ ] Firewall
- [ ] Malware Scanner
- [ ] Security Advisor
- [ ] Fail2ban integration
- [ ] File integrity monitoring
- [ ] Security notifications

### Software
- [ ] PHP Selector
- [ ] MultiPHP Manager
- [ ] PHP INI Editor
- [ ] PHP Extensions
- [ ] Node.js App Manager
- [ ] Python App Manager
- [ ] Ruby App Manager
- [ ] Application Installer
- [ ] WordPress Manager
- [ ] Composer
- [ ] Git Deployment
- [ ] Terminal

### Git
- [ ] Create/clone/import repositories
- [ ] GitHub/GitLab/Bitbucket private auth
- [ ] SSH key management
- [ ] Branch and history view
- [ ] Fetch/pull/push
- [ ] Release deployment and rollback
- [ ] Webhook deployments
- [ ] Pipeline stages
- [ ] Environment secrets

### Advanced
- [ ] Cron Jobs
- [ ] DNS Track
- [ ] Indexes
- [ ] Error Pages
- [ ] Apache Handlers
- [ ] MIME Types
- [ ] API Tokens
- [ ] Process Manager

### Preferences
- [~] Password & Security
- [ ] Change Language
- [ ] Contact Information
- [ ] User Manager
- [~] Theme Settings
- [ ] Account Settings

### Administration
- [~] Create hosting accounts
- [~] Suspend/unsuspend accounts
- [ ] Terminate accounts
- [~] Hosting packages
- [~] Reseller accounts
- [ ] Reseller branding
- [~] Service management
- [ ] Server networking
- [ ] Server-wide settings
- [ ] Account quotas
- [~] Audit logs
- [~] Job history
- [ ] Updates
- [~] Server health
- [ ] Notifications

### Backup and recovery
- [~] Control-plane backup
- [~] Control-plane restore
- [ ] Full-account backup
- [ ] Website/database/mail/DNS backup
- [ ] Scheduled backups
- [~] Restic deduplication across website snapshots. Expand to all account resources.
- [~] SFTP/S3 remote website repository support. Verify each remote backend.
- [~] Encrypted website backup and recovery. Add DB, mail and DNS coverage.
- [ ] Retention and integrity policies
- [~] Browse and restore an individual ZIP member. Live EC2 verification pending.
- [~] Complete-account restore — implemented in alpha.31; replacement-host and remote-provider acceptance pending.
- [ ] Migration between servers

### Installer and release
- [x] Standard HTTPS reverse-proxy origin with a private port 8443 health check
- [~] Ubuntu clean installer
- [ ] Public one-command endpoint
- [~] Preflight checks
- [~] Safe uninstall/disable
- [~] Repair command
- [~] Reproducible source artifact
- [ ] Versioned upgrade and rollback
- [ ] Signed releases
- [~] GitHub Actions
- [~] Dependency/secret scanning
- [ ] Production acceptance

## Consolidated requested backlog — 2026-11-14

This section reconciles the user’s alpha.2 checklist. Items remain open until implementation and required acceptance pass.

### Dashboard and navigation

- [x] Full grouped catalog and sidebar: short role-based sidebar, searchable dashboard groups (alpha.11)
- [~] notifications: account-scoped job inbox exists; delivery channels open
- [ ] language selector
- [ ] profile controls
- [ ] contextual help
- [~] keyboard/mobile acceptance: Chromium drawer, focus and collapse checks pass; screen-reader and other-browser acceptance open
- [ ] primary domain and shared IP
- [ ] quota bars
- [ ] bandwidth and resource counts
- [ ] entry processes, I/O, inodes, tenant CPU/RAM

### File Manager

- [x] Expandable folder tree and paged listing
- [x] Multiple and drag-and-drop uploads, progress, cancel and chunk retries
- [x] Recursive search and hidden-file visibility controls
- [x] Image, audio, video and ZIP previews, plus source viewing
- [x] Syntax-highlighted text editing and revision checks
- [x] File downloads, metadata, ownership and real account usage
- [x] File permissions, ZIP creation and safe extraction
- [x] Trash, restore and permanent removal
- [x] Recursive copy and a browseable destination picker for move and rename
- [ ] Verify the complete flow with service permissions and tenant isolation on
      installed Amazon Linux and Ubuntu VMs
- [ ] Test mobile controls on physical devices and additional browser engines

### Other Files tools

- [x] Image resize and format conversion in File Manager
- [ ] Directory Privacy
- [ ] WebDAV
- [ ] FTP accounts and connections
- [ ] tenant SSH/SFTP
- [ ] Backup Wizard
- [ ] Git Version Control
- [ ] storage and inode enforcement

### Databases

- [ ] MySQL/MariaDB and PostgreSQL
- [ ] database/user CRUD
- [ ] privileges
- [ ] password resets
- [ ] remote controls
- [ ] connection details
- [ ] usage
- [ ] SQL import/export
- [ ] backup/restore
- [ ] wizards
- [ ] phpMyAdmin
- [ ] PostgreSQL admin UI

### Domains and DNS

- [ ] Primary/addon/subdomain/parked domains and aliases
- [ ] per-domain roots
- [ ] redirects
- [ ] verification
- [ ] authoritative DNS
- [ ] Zone Editor
- [ ] dynamic DNS
- [ ] templates
- [ ] custom nameservers
- [ ] DNSSEC
- [ ] import/export
- [ ] validation/reloads
- [ ] A/AAAA/CNAME/MX/TXT/SRV/CAA/PTR records

### Email

- [~] Mailbox provisioning, quotas, password resets, archive and restore. Live quota acceptance pending.
- [~] TLS-protected SMTP submission and IMAP. Live service acceptance pending.
- [ ] webmail
- [~] Forwarding and aliases. Autoresponders and catch-all remain open.
- [~] Local mail routing. Remote routing, mailing lists and imports remain open.
- [ ] global and mailbox filters
- [ ] spam
- [ ] encryption
- [ ] calendars/contacts
- [ ] tracking/logs/queues
- [ ] DKIM/SPF/DMARC
- [~] Mail TLS certificates and manual refresh. Automated renewal verification remains open.
- [ ] backups/migration
- [~] Postfix and Dovecot configuration. Rspamd and Roundcube remain open.

### Site SSL/TLS

- [ ] ACME issuance/renewal
- [ ] wildcard DNS challenges
- [ ] custom certificates
- [ ] validation/status/expiry alerts
- [ ] HTTPS redirects
- [ ] per-site TLS

### Metrics

- [ ] Visitors/errors/bandwidth/access logs
- [ ] analytics
- [ ] resource graphs
- [ ] processes
- [ ] CPU/RAM/I/O/entry processes/inodes

### Security

- [ ] MFA
- [ ] API tokens
- [ ] tenant SSH keys
- [ ] firewall/Fail2ban/IP blocking/ModSecurity
- [ ] hotlink/leech protection
- [ ] malware/integrity scans
- [ ] advisor/notifications
- [ ] secret management
- [ ] externally retained audit
- [ ] hostile tenant tests

### PHP and app hosting

- [ ] PHP versions and per-domain selection
- [ ] INI/extensions/resource settings/error logs
- [ ] Composer
- [ ] Node/Python/Ruby
- [ ] dependencies/isolation/supervision/proxies/environment/logs/restarts/health

### Application installer and WordPress

- [x] Easy Web checksum-pinned install from `allanalmatech/easyWeb`
- [x] WordPress and ClassicPress automatic installs
- [ ] Joomla/Drupal/phpBB/PrestaShop installs
- [ ] database/TLS setup
- [ ] versions/core/plugins/themes
- [ ] backup/restore
- [ ] staging/promotion
- [ ] maintenance/security

### Customer Git deployment

- [ ] Create/clone/import
- [ ] provider connections/private auth
- [ ] SSH keys
- [ ] branches/history/status/fetch/pull/push
- [ ] webhooks/manual/automatic deployment
- [ ] secrets/logs/notifications
- [ ] build/test/release/rollback

### Advanced tools and preferences

- [ ] Cron/DNS Track/Indexes/Error Pages/Handlers/MIME/Process Manager
- [ ] language/contact/user/account settings
- [ ] browser terminal identity/WebSocket/resize/timeouts/audit/admin authorization

### Hosting packages and resellers

- [ ] Disk/bandwidth/mail/database/FTP/CPU/RAM/process/I/O/inode limits
- [ ] retention
- [ ] SSH/Git/app permissions
- [ ] reseller branding/allocation/reports

### Server administration

- [ ] Termination
- [ ] stop suspended workloads
- [ ] hostname/network/IP
- [ ] server settings
- [ ] DNS/mail/database/PHP management
- [ ] service controls/logs/packages/maintenance/reboot/scheduling
- [ ] administrators/notifications

### Backups and migration

- [ ] Website/database/mail/DNS/full-account
- [ ] scheduling/incremental
- [ ] SFTP/S3
- [ ] encryption/retention/integrity
- [ ] download/progress/alerts
- [ ] file/database/account restore
- [ ] migration/disaster recovery

### Installer, updates and releases

- [ ] Public installer endpoint
- [ ] signing/publication automation
- [ ] dependency scanning/provenance
- [ ] dependency/schema/platform upgrades
- [ ] live updater/rollback tests
- [ ] key enrollment
- [ ] signed release assets

### Production acceptance and documentation

- [ ] Browser/accessibility
- [ ] service integration
- [ ] isolation/quotas/reboot/recovery
- [ ] full restore/upgrades/mail/DNS/TLS/performance/security review
- [ ] reconcile feature matrix/OpenAPI/guides/release checklist

## Alpha.3 implementation and acceptance

This block overrides older status labels for the same work. The consolidated
18-area checklist above remains the scope. Every partial item still needs its
remaining behavior and live acceptance before completion.

- [x] Implement ZIP creation and safe extraction, large-file download, folder
  navigation and search, recursive copy, move, Trash, image preview, source
  highlighting, and drag-and-drop upload.
- [x] Implement dedicated per-domain roots, aliases, redirects, primary domain,
  removal, and DNS TXT verification for tenant claims.
- [x] Implement local MariaDB/PostgreSQL database provisioning, connection
  information, password reset, size, deletion and tenant import/export.
- [x] Implement optional authoritative forward DNS with typed records and JSON
  import/export, plus Nginx website certificate issuance, upload and renewal.
- [x] Implement private website backups, schedule, retention and restore to a
  new folder. Database exports remain separately downloadable.
- [x] Add WordPress install, public Git staging, per-UID process and recent
  Nginx/PHP metrics, PHP pool settings, and scheduled PHP scripts.
- [x] Implement TOTP, recovery codes, read-only API tokens, contact details,
  directory passwords and website IP denial rules.
- [ ] Validate the complete alpha.3 upgrade, reboot, tenant ACL protections,
  optional-service installation, ACME renewal and real DNS on Amazon Linux.
- [ ] Validate browser layout and keyboard workflows on software that permits
  Chromium to run. Exercise both administrator and tenant actions.
- [ ] Finish email, FTP/WebDAV, tenant SSH/SFTP, terminal, application runtimes,
  resource enforcement, fuller database and WordPress administration,
  private Git deployment, and full-account backups and migration.
- [ ] Finish signed GitHub release publication, public installer endpoint,
  rollback for schema/OS changes, external audit retention and release review.

## Alpha.4 implementation and acceptance
- [x] Add account SFTP key registration and revocation on an independent
  chrooted listener. Suspension prevents new logins.
- [x] Add DNS Track for common record queries and a dashboard job inbox.
- [ ] Run the chroot, upload, authentication and revocation acceptance on EC2.
- [ ] Add secure interactive shell and browser terminal after isolation review.

## Alpha.6 backup implementation and acceptance

- [x] Browse and search website ZIPs, verify file integrity and selectively
  restore to unused paths. Local and Chromium checks passed.
- [x] Implement encrypted website backups through restic, daily scheduling,
  scoped retention, recovery and import into an active account's private
  backup list. A local encrypted repository passed a recovery drill.
- [x] Add administrator controls to request an off-site backup and see
  the latest run's progress or failure.
- [ ] Run the installed EC2 backup, daily timer and restore with real tenants
  and the selected S3 or SFTP provider.
- [ ] Add Maildir and account configuration to full backups.
- [ ] Add complete account restore, scheduled failure alerts and migration.

## Alpha.7 off-site database implementation and acceptance

- [x] Enroll managed MariaDB and PostgreSQL databases in encrypted off-site
  snapshots. Verify restored data, checksum failures and occupied destinations.
- [x] Keep existing website-only backup manifests and recoveries compatible.
- [ ] Verify database enrollment, scheduled backup and SQL restoration on
  a disposable Amazon Linux VM with the real storage provider.
- [ ] Add backup coverage for MariaDB objects beyond InnoDB tables, and
  coordinate consistency across databases and website files.

## Alpha.8 managed DNS implementation and acceptance

- [x] Archive managed DNS records, recover a verified export and validate it
  in BIND. Zone Editor verifies the export's domain before loading a draft.
- [ ] Run the live Amazon Linux backup and republish checks.
- [ ] Cover external DNS integrations and full-account recovery.

## Alpha.11 compact navigation implementation and acceptance

- [x] Shorten the sidebar to Dashboard, Hosting Accounts (administrators and
  resellers), File Manager, Domains and Preferences.
- [x] Move every other tool into searchable, role-filtered dashboard groups
  from one shared catalog. Add breadcrumbs, desktop collapse and a mobile drawer.
- [x] Pass Chromium checks for all three roles, search, layout widths,
  collapse persistence and mobile focus handling.
- [~] Validate the navigation on the installed Amazon Linux panel after the
  alpha.11 upgrade.
- [ ] Run screen-reader, Firefox and Safari acceptance.

## Alpha.12 File Manager toolbar implementation and acceptance

- [x] Toolbar layout with scoped search, action and navigation bars, a path
  box, Collapse All and a sortable listing with types and permissions.
- [x] Multi-selection with checkboxes, Ctrl/Shift-click and Select All, plus
  bulk copy, move, delete, permissions and compress.
- [x] Agent support for multi-entry ZIP archives, with tests for traversal,
  links, duplicates, nested destinations, limits and cleanup.
- [x] Empty Trash and Back/Forward history.
- [ ] Run the multi-entry ZIP and bulk operations on the installed Amazon Linux
  panel under the account's Linux identity.
- [x] Right-click actions menu (alpha.14).
- [ ] Add drag-and-drop moves between folders and sorting across every page,
  which requires server-side sorting.

## Alpha.13 File Manager and editor tabs

- [x] Open File Manager in a full-page tab per hosting account, keeping the
  folder in the tab address.
- [x] Open each text file in a separate full-page editor tab with find and
  replace, go to line, undo/redo, wrap, font size, highlighting mode and
  shortcuts.
- [x] Refresh File Manager after saves in editor tabs, and show Trash in the tab.
- [ ] Support legacy encodings such as ISO-8859-1 and Windows-1252 in the editor.
- [ ] Validate the tabs on the installed Amazon Linux panel and in Firefox and Safari.

## Alpha.14 File Manager mouse and keyboard actions

- [x] Right-click actions menu with keyboard support and selection-aware items.
- [x] Double-click downloads files and opens folders.
- [x] Second-click inline rename, plus F2, toolbar and menu rename.
- [ ] Touch long-press for the actions menu on phones and tablets.

## Alpha.16 requested tool set

The full list, phases and requirements are in docs/ROADMAP.md.

- [x] Regroup the dashboard to list every requested tool, with Planned badges.
- [x] Indexes, Error Pages, MIME Types, Hotlink Protection and Optimize Website.
- [~] Phase A – email tools. Done in alpha.17: default address, autoresponders,
  filters, disk usage, delivery tracking and deliverability checks. Open: DKIM
  signing, spam filtering and greylisting, routing and the address importer.
- [ ] Phase B – FTP, Web Disk, wizards, private Git, remote database access, database manager.
- [~] Phase C – PHP versions, Node.js and Python apps, reviewed app installer and account packages shipped in alpha.32; SSH and mailing lists remain.
- [ ] Phase D – tenant zone editor, dynamic DNS, publisher, builder, visitor and resource metrics.
- [ ] Phase E – ModSecurity, malware scanning, leech protection, mail encryption, languages, billing.
- [ ] Validate the alpha.16 website options on the installed Amazon Linux panel.

## Alpha.17 foldable dashboard and email tools

- [x] Foldable dashboard groups with remembered state.
- [x] Default Address, Autoresponders, Email Filters, Global Email Filters, Email
  Disk Usage, Track Delivery and Email Deliverability.
- [ ] Re-run enable-mail.sh on Amazon Linux to confirm the dovecot-pigeonhole
  package, then test an autoreply and a filter end to end.
- [x] Server-admin DKIM signing, TXT publication instructions, staged rotation and disable.
- [ ] DKIM panel integration and public acceptance; spam filtering, greylisting, and Address Importer.
- [x] Email Routing tool for local or public-MX delivery per website domain.

## Alpha.18 interface redesign

- [x] Theme layer: palette, fonts, sidebar, top bar, cards, tool tiles, sign-in.
- [x] Self-host fonts and keep the same-origin CSP.
- [x] Chromium suite and screenshot review.
- [x] Merge into main and publish 0.1.0-alpha.18.
- [ ] Review every tool screen in the dark theme.
- [ ] Firefox, Safari and installed Amazon Linux acceptance.
- [x] Greeting header and stat cards on the dashboard, as in the design canvas.

## Alpha.20 databases like a familiar hosting panel

- [x] Separate databases and users with the account prefix; create, rename and delete both.
- [x] Add users to databases with ALL PRIVILEGES or chosen MariaDB privileges; edit and remove.
- [x] Change user passwords; check and repair MariaDB tables; Database Wizard.
- [x] PostgreSQL owner roles and samerole rules; migration of pre-alpha.20 databases.
- [x] Import, export, off-site backups and app installers take a database user.
- [x] Real MariaDB and PostgreSQL integration test (`tests/integration/database_users.py`).
- [ ] Run the integration test and re-run `enable-databases.sh postgresql` on the installed Amazon Linux server.
- [ ] Remote Database Access (host-restricted grants and firewall rules).
- [x] phpMyAdmin with per-account single sign-on (`installer/enable-phpmyadmin.sh`).
- [ ] Run `enable-phpmyadmin.sh` on the Amazon Linux server and check sign-in, import and export.
- [ ] Move to a phpMyAdmin release that fixes the open 5.2.3 issues when one ships.
- [ ] Drop the `ap_pma_<account>` login when an account is suspended or removed.
- [ ] Phase A email (DKIM, spam filters, greylisting, routing, importer): work in progress, not in alpha.20.

## Alpha.33 remaining dashboard tools

- [x] Implement every tool that showed a Planned badge (see docs/ROADMAP.md).
- [x] Local tests: real Nginx (including ModSecurity with the CRS), MariaDB, vsftpd,
  sshd with the bubblewrap jail, WebDAV through Nginx, GnuPG, Git and Sieve compile.
- [x] Chromium smoke test across all new pages, builder drag-and-drop and French.
- [ ] Run each `installer/enable-*.sh` added in alpha.33 on the Amazon Linux server
  and repeat the tool's acceptance there (ModSecurity is Ubuntu-only).
- [ ] Confirm vsftpd per-user `guest_username` mapping and passive ports through the
  EC2 security group; confirm bubblewrap user namespaces on AL2023.
- [ ] Verify Postfix accepts the policy service on the installed mail host and that
  greylisted mail arrives after retry.
- [ ] Run a real ClamAV scan with downloaded signatures and check memory on the VM.
- [ ] Review Kiswahili and French wording with native speakers; extend coverage.
- [ ] FTP Connections, in-browser terminal, Git push and webhooks remain open.

## alpha.34 — administrator essentials
- [x] Terminate accounts with archive, and archive deletion.
- [x] Package disk and inode quotas; editable packages.
- [x] Process Manager with pidfd signalling.
- [x] Cron Jobs with five-field schedules and shell commands.
- [x] Server and reseller branding.
- [ ] Run `installer/enable-quotas.sh` on the Amazon Linux server and prove a write past the hard limit fails (this build kernel lacked quota support).
- [ ] Terminate a test account on the server and check the archive, freed DNS zone and mail folder.
- [ ] Run a cron command job on the server and check output, timeout and overlap skip.
