# Feature matrix
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

**Alpha.33 evaluation.** Every requested dashboard tool now has an implementation; installed-server acceptance is still required for each. The full requested tool list and its phases are in [docs/ROADMAP.md](docs/ROADMAP.md). Core installation and first-admin setup were verified by
the operator on Amazon Linux 2023 during alpha.1. The table distinguishes local
tests from acceptance on an installed Ubuntu or Amazon Linux VM.

| Feature | Module | Implementation | Linux integration | Test status | Target OS | Limitations |
|---|---|---|---|---|---|---|
| Repository structure | Foundation | Published | GitHub | Source on main | Ubuntu 24.04 / AL2023 | Release signing assets pending |
| Branding and ownership | Foundation | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Original branding and owner notices; licensing pending |
| Architecture and documentation | Foundation | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Status, limitations and API documented |
| Database schema | Foundation | Implemented locally | SQLite with additive settings tables | Local WSGI tests | Ubuntu 24.04 / AL2023 | SQLite is panel storage only |
| Authentication | Foundation | Implemented locally | Password, secure cookie, TOTP and recovery codes | Local replay and revocation tests | Ubuntu 24.04 / AL2023 | EC2 and browser acceptance pending |
| Authorization | Foundation | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Server-side ownership and role tests |
| API | Foundation | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Documented core endpoints; OpenAPI generated |
| Privileged agent | Foundation | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | UID-checked Unix socket and closed operation list |
| Frontend shell | Foundation | Implemented locally / partial | Not applicable or control-plane only | Chromium role, greeting, live stat cards, search, layout, collapse and mobile-drawer checks | Ubuntu 24.04 / AL2023 | Short role-aware sidebar with searchable dashboard groups; screen-reader and other-browser acceptance pending |
| Installation framework | Foundation | Partial | Ubuntu and Amazon Linux adapters | Amazon Linux alpha.1 installed by operator | Ubuntu 24.04 / AL2023 | Fresh alpha.3 runs and reboot pending |
| Default Address | Email | Implemented locally | Postfix catch-all alias with identity entries for real mailboxes; targets validated | Unit and postmap lookup tests | Ubuntu 24.04 / AL2023 | Reject is the default |
| Autoresponders | Email | Implemented locally | Generated Sieve vacation per mailbox with interval and dates | Real Dovecot delivery: one reply per sender | Ubuntu 24.04 / AL2023 | Needs the Sieve plugin; AL2023 package unverified on EC2 |
| Email Filters / Global Email Filters | Email | Implemented locally | Generated Sieve: move, forward a copy or discard on From, To, Subject or any | Real Dovecot delivery and hostile-text compile tests | Ubuntu 24.04 / AL2023 | 25 rules, 5 forwards per mailbox |
| Email Disk Usage | Email | Implemented locally | Mailbox Maildir sizes without following links | Unit tests | Ubuntu 24.04 / AL2023 | No cleanup actions yet |
| Track Delivery | Email | Implemented locally | Postfix journal, 72 hours, account domains only | Parser tests with sample logs | Ubuntu 24.04 / AL2023 | Journal retention limits history |
| Email Deliverability | Email | Implemented locally | MX, SPF and DMARC checks; optional per-domain DKIM signing via admin CLI | Unit tests; AL2023 loopback DKIM | Ubuntu 24.04 / AL2023 | Public delivery and automatic DNS publication pending |
| Indexes | Advanced | Implemented locally | Per-folder Nginx autoindex; hidden files and scripts keep their deny and PHP rules | Unit tests and a real Nginx server over HTTP | Ubuntu 24.04 / AL2023 | Folder names use letters, digits, - and _ |
| Error Pages | Advanced | Implemented locally | Nginx error_page for 400–504 to pages inside the website | Real Nginx serves a custom 404 as HTML | Ubuntu 24.04 / AL2023 | Pages must exist in the website |
| MIME Types | Advanced | Implemented locally | Site types merged with the default list; script extensions refused | Real Nginx content types checked | Ubuntu 24.04 / AL2023 | Up to 50 types per website |
| Hotlink Protection | Security | Implemented locally | Nginx valid_referers with allowed hosts, optional direct requests, 403 or redirect | Real Nginx referer checks | Ubuntu 24.04 / AL2023 | Referer headers can be absent or forged; this deters casual embedding |
| Optimize Website | Software | Implemented locally | Nginx gzip for text types per website | Real Nginx compression checked | Ubuntu 24.04 / AL2023 | On/off only |
| File Manager | Files | Implemented and locally verified | Account UID, descriptor paths, private staging, scoped search, multi-select bulk copy/move/delete/permissions, multi-entry ZIP, Empty Trash and restore; opens in its own tab, with a full-page editor tab per file; right-click menu, inline rename and double-click download | Linux helper, WSGI and Chromium tests | Ubuntu 24.04 / AL2023 | Sorting applies per 100-entry page; no drag-to-move; installed VM acceptance pending |
| Images | Files | Implemented in File Manager | Image previews and resize/convert to PNG, JPEG or WebP with unused-path writes | Chromium decoded a PNG and saved a resized WebP | Ubuntu 24.04 / AL2023 | File-by-file conversion; 16 megapixel output limit |
| Directory Privacy | Files | Implemented locally | Nginx HTTPS Basic authentication | Local real static and PHP route checks | Ubuntu 24.04 / AL2023 | Dedicated document root; one login per rule |
| Disk Usage | Files | Implemented with real account measurements | Tenant-scoped Linux du shown in Files and account statistics | WSGI and browser rendering; VM acceptance pending | Ubuntu 24.04 / AL2023 | Storage and inode enforcement pending |
| Web Disk | Files | Implemented (alpha.33) | Per-account WebDAV service under the account UID behind an Nginx TLS server with Basic auth | Real Unix-socket WebDAV tests; end-to-end through Nginx TLS and auth locally | Ubuntu 24.04 / AL2023 | `enable-webdisk.sh`; advisory locks only; 1 GiB per upload |
| FTP Accounts | Files | Implemented (alpha.33) | vsftpd virtual users through pam_exec scrypt check, mapped to the account UID and chrooted to a folder | Real vsftpd FTPS login, chroot, ownership and refusal of plaintext/wrong passwords locally | Ubuntu 24.04 / AL2023 | `enable-ftp.sh`; TLS required; open passive ports |
| FTP Connections | Files | Not implemented | None | Not run | Ubuntu 24.04 target | Session listing and disconnect remain open |
| Backup | Files | Partial | Private website ZIP and SQL dump | Local ZIP restore | Ubuntu 24.04 / AL2023 | Website archive and SQL are separate; no mail data |
| Backup Wizard | Files | Implemented (alpha.33) | Guided back up/restore over website ZIPs and SQL export/import; points to off-site snapshots for mail | Chromium smoke test | Ubuntu 24.04 / AL2023 | Complete-account restore stays administrator-only |
| Git Version Control | Files | Implemented (alpha.33) | Account deploy key, pinned provider host keys, mirrors, history, atomic folder-swap deploys and three-release rollback under the tenant UID | Real Git deploy/prune/rollback tests | Ubuntu 24.04 / AL2023 | GitHub, GitLab, Bitbucket; no build steps, submodules or LFS |
| Archive creation | Files | Implemented locally | ZIP single files and folders under tenant UID | Linux and Chromium round trips | Ubuntu 24.04 / AL2023 | 64 MiB and 5,000 entries |
| ZIP extraction | Files | Implemented locally | ZIP32 preflight, descriptor-based extraction and no-overwrite publication | Linux link, corrupt archive and traversal rejection; Chromium extraction | Ubuntu 24.04 / AL2023 | Single-disk archives; 64 MiB unpacked content |
| Trash and restore | Files | Implemented locally | Private account storage and unused-path restore | Linux conflict tests and Chromium restore | Ubuntu 24.04 / AL2023 | User-managed retention |
| Permissions editor | Files | Implemented locally | Owner/group/other bits on account-owned entries | Linux chmod and link rejection; Chromium permissions dialog | Ubuntu 24.04 / AL2023 | Systemd and Nginx ACL acceptance on installed VM pending |
| Syntax highlighting | Files | Implemented in editor | Live highlighting for common hosting languages; revision-aware saves | Chromium edit/save and Linux revision test | Ubuntu 24.04 / AL2023 | 1 MiB UTF-8 editor; plain text fallback for larger source |
| Hidden files toggle | Files | Implemented locally | Server-side listing and search visibility options | Linux and Chromium | Ubuntu 24.04 / AL2023 | Reserved staging files are always hidden |
| Drag and drop upload | Files | Implemented locally | Private chunking, retries, progress, cancel and atomic publish | Chromium input/drop and 256 MiB Linux CLI checksum test | Ubuntu 24.04 / AL2023 | 256 MiB per file and 50 files in a picker batch |
| phpMyAdmin | Databases | Implemented locally | phpMyAdmin 5.2.3, own port, PHP pool and identity; one-time sign-on per account | Real MariaDB login isolation and PHP sign-on tests | Ubuntu 24.04 / AL2023 | Live install pending; see docs/HOSTING.md for known 5.2.3 issues |
| MySQL Databases | Databases | Implemented locally | Prefixed databases and users, ALL or chosen privileges, rename, check and repair | Real MariaDB local create/read/drop and isolation | Ubuntu 24.04 / AL2023 | One login per DB; MySQL server adapter and remote access remain open |
| MySQL Database Wizard | Databases | Implemented locally | Three steps: database, user, privileges | Real MariaDB and browser tests | Ubuntu 24.04 / AL2023 | Live VM acceptance pending |
| Remote MySQL | Databases | Implemented (alpha.33) | Account address allowlist mirrored to `user`@`host` entries, optional nftables allowlist and TLS requirement | Real MariaDB 10.11 sync, rename and removal; nft syntax check | Ubuntu 24.04 / AL2023 | `enable-remote-databases.sh`; MariaDB only; IPv4 networks /16–/32 |
| PostgreSQL Databases | Databases | Implemented locally | Databases with owner roles, several users per database (samerole) | Real PostgreSQL local create/read/drop and isolation | Ubuntu 24.04 / AL2023 | One login per DB; VM service setup pending |
| PostgreSQL Database Wizard | Databases | Implemented locally | Three steps: database, user, ALL PRIVILEGES | Real PostgreSQL and browser tests | Ubuntu 24.04 / AL2023 | Live VM acceptance pending |
| PostgreSQL administration UI | Databases | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Database backup and restore | Databases | Partial | Manual imports and encrypted off-site backups of enrolled MariaDB and PostgreSQL databases | Real local database and restic recovery | Ubuntu 24.04 / AL2023 | 128 MiB per off-site dump, MariaDB InnoDB tables only; live timer and remote restore pending |
| Database import/export | Databases | Partial | MariaDB SQL and PostgreSQL custom archives | Local adapter validation | Ubuntu 24.04 / AL2023 | Live VM acceptance pending |
| Domains | Domains | Implemented locally | Nginx sites, aliases and redirects | Real Nginx config validation | Ubuntu 24.04 / AL2023 | VM public DNS and TLS acceptance pending |
| Addon Domains | Domains | Implemented locally | Individual document roots under public_html | Real Nginx config validation | Ubuntu 24.04 / AL2023 | Public VM tests pending |
| Subdomains | Domains | Implemented locally | FQDN with own document root | Real Nginx config validation | Ubuntu 24.04 / AL2023 | Registrar and public DNS setup required |
| Aliases | Domains | Implemented locally | Alias to same-account website | Real Nginx config validation | Ubuntu 24.04 / AL2023 | Protected targets cannot have aliases |
| Redirects | Domains | Implemented locally | HTTP and HTTPS URL redirect | Real Nginx config validation | Ubuntu 24.04 / AL2023 | VM tests pending |
| Zone Editor | Domains | Available (alpha.29) | Verified tenants edit existing BIND forward zones; administrators create and remove them | Authorization and real BIND zone validation | Ubuntu 24.04 / AL2023 | No DNSSEC, PTR delegation or secondary automation |
| Dynamic DNS | Domains | Implemented (alpha.33) | Hashed per-hostname tokens, throttled public update URL, A/AAAA through the tenant zone save path | Agent and API tests | Ubuntu 24.04 / AL2023 | Needs a tenant-editable managed zone and a public panel URL |
| DNS templates | Domains | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Nameserver configuration | Domains | Partial | Configure forward-zone NS records at setup | Real BIND zone validation | Ubuntu 24.04 / AL2023 | External nameserver and registrar setup required |
| DNSSEC | Domains | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| DNS import/export | Domains | Partial | Typed JSON, domain-bound recovery imports and managed zones in encrypted snapshots | Chromium draft import and BIND zone validation | Ubuntu 24.04 / AL2023 | BIND master-file imports and live EC2 republish remain open |
| Domain verification | Domains | Implemented locally | DNS TXT proof before tenant claim | Local WSGI authorization tests | Ubuntu 24.04 / AL2023 | Requires dig and public DNS |
| Document roots | Domains | Implemented locally | Validated paths inside tenant public_html | Real Nginx config validation | Ubuntu 24.04 / AL2023 | Public VM tests pending |
| Email Accounts | Email | Partial | Dovecot virtual mailboxes with password resets, quotas, archive and restore | Local API, map and config tests | Ubuntu 24.04 / AL2023 target | Live login, quota, delivery and certificate renewal pending |
| Forwarders | Email | Partial | Postfix aliases with loop and address validation | Local API, map and config tests | Ubuntu 24.04 / AL2023 target | Live alias delivery and public forwarding acceptance pending |
| Email Routing | Email | Implemented locally | Per-domain local Postfix virtual delivery or remote delivery through public MX | Unit, tenant-scope and Chromium route-change tests | Ubuntu 24.04 / AL2023 target | External MX delivery acceptance pending |
| Autoresponders | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Default Address | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Mailing Lists | Email | Implemented (alpha.33) | Virtual-alias expansion; members-only and announcement rules in the policy service | Rendering and policy tests | Ubuntu 24.04 / AL2023 | No self-subscribe, archive or moderation queue |
| Track Delivery | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Global Email Filters | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Email Filters | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Email Deliverability | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Address Importer | Email | Implemented (alpha.33) | CSV of up to 50 mailboxes/forwarders validated as one change | Parser and rendering tests | Ubuntu 24.04 / AL2023 | Generated passwords are shown once |
| Spam Filters | Email | Available (alpha.30) | Inbound-only SpamAssassin marker plus per-account generated Sieve filing | Unit, Sieve delivery, Milter and installed-service acceptance | Ubuntu 24.04 / AL2023 | No rejection, training, tenant thresholds or external-forwarder filing |
| Encryption | Email | Implemented (alpha.33) | Per-mailbox GnuPG keyring: generate, import public keys, export, delete | Real GnuPG round trip locally | Ubuntu 24.04 / AL2023 | Key management only; no webmail or server-side encryption |
| Calendars and Contacts | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Webmail | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Mailbox migration | Email | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Postfix, Dovecot and spam integration | Email | Partial | Postfix SMTP, Dovecot SASL/LMTP/IMAP and optional SpamAssassin | Config, generated Sieve and AL2023 service acceptance | Ubuntu 24.04 / AL2023 | Public delivery remains gated by network and DNS setup |
| Visitors | Metrics | Implemented (alpha.33) | Searchable recent requests with referrer, browser and signed-in user | Real log file tests | Ubuntu 24.04 / AL2023 | Two newest log files |
| Errors | Metrics | Partial | Nginx response statuses and PHP-FPM log tail | Local renderer tests | Ubuntu 24.04 / AL2023 | No centralized log aggregation |
| Bandwidth | Metrics | Implemented (alpha.33) | Daily response bytes per site from current and rotated logs | Real log file tests | Ubuntu 24.04 / AL2023 | Measured, not limited; 14 days with `enable-hosting-tools.sh` |
| Raw Access Logs | Metrics | Implemented (alpha.33) | Download current and rotated access and error logs, pinned to inode and size | Real chunked-download tests | Ubuntu 24.04 / AL2023 | 512 MiB per file |
| Web analytics | Metrics | Implemented (alpha.33) | Visitor Statistics: daily visitors, page views, top pages, referrers, statuses and browsers | Real log file tests | Ubuntu 24.04 / AL2023 | Log-based; no client-side tracking |
| Resource Usage | Metrics | Implemented (alpha.33) | Five-minute samples of CPU, memory, processes, disk and inodes for 7 days; enforced limits listed | Sampler unit tests | Ubuntu 24.04 / AL2023 | Monitoring only; account quotas not enforced |
| CPU Usage | Metrics | Partial | Account process lifetime CPU | Local Linux process parsing | Ubuntu 24.04 / AL2023 | No interval usage graph or resource limits |
| Memory Usage | Metrics | Partial | Host memory and account process RSS | Local Linux process parsing | Ubuntu 24.04 / AL2023 | RSS can double-count shared pages |
| Processes | Metrics | Implemented (alpha.34) | Per-UID process list with stop/kill in Process Manager | Real-process unit test | Ubuntu 24.04 / AL2023 | Installed acceptance pending |
| Inode Usage | Metrics | Implemented (alpha.34) | Real account inode count; package inode quota | GNU du adapter, quota unit tests | Ubuntu 24.04 / AL2023 | Enforcement needs enable-quotas.sh |
| I/O Usage | Metrics | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| SSH Access | Security | Implemented (alpha.33) | Separate key-only sshd; login shell is a bubblewrap jail only while keys exist; SFTP runs through the jail | Real sshd login, jail view and SFTP locally | Ubuntu 24.04 / AL2023 | `enable-ssh.sh`; needs unprivileged user namespaces |
| SSL/TLS | Security | Partial | Certbot HTTP-01, custom PEM, redirects and renewal timer | Local Nginx/OpenSSL checks | Ubuntu 24.04 / AL2023 | Public ACME, wildcard and reboot validation pending |
| SSL/TLS Status | Security | Partial | Live expiry check and dashboard warning status | Local OpenSSL checks | Ubuntu 24.04 / AL2023 | No email alert delivery |
| Hotlink Protection | Security | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| IP Blocker | Security | Implemented locally | Per-site Nginx denial rules | Local rules tests | Ubuntu 24.04 / AL2023 | EC2 firewall unchanged; proxy awareness remains open |
| ModSecurity | Security | Implemented (alpha.33) (Ubuntu) | Nginx connector with OWASP CRS; per-site off/detect/on and rule exclusions; audit events | Real Nginx with 921 CRS rules blocked XSS/SQLi locally | Ubuntu 24.04 | No Amazon Linux 2023 package |
| Two-Factor Authentication | Security | Implemented locally | TOTP and single-use recovery codes | Local replay and revocation tests | Ubuntu 24.04 / AL2023 | Browser enrollment acceptance pending |
| Leech Protection | Security | Implemented (alpha.33) | Distinct successful sign-in addresses per protected folder in two hours; lock and unlock | Unit tests on real log files | Ubuntu 24.04 / AL2023 | Five-minute timer from `enable-hosting-tools.sh` |
| Firewall | Security | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Malware Scanner | Security | Implemented (alpha.33) | ClamAV as a transient unit under the account UID, read-only and offline; Trash quarantine; weekly opt-in | clamscan flags and output parsing locally | Ubuntu 24.04 / AL2023 | `enable-malware-scanner.sh`; about 1.5 GiB RAM per scan |
| Security Advisor | Security | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Fail2ban integration | Security | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| File integrity monitoring | Security | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Security notifications | Security | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| PHP Selector | Software | Available (alpha.32) | Root-enrolled PHP profiles selected per website | Multi-profile rendering and rollback tests | Ubuntu 24.04 / AL2023 | Only administrator-enrolled FPM versions are offered |
| MultiPHP Manager | Software | Available (alpha.32) | One account/version pool with per-site socket selection | Legacy compatibility and multi-daemon transaction tests | Ubuntu 24.04 / AL2023 | Additional PHP branches require compatible host packages |
| PHP INI Editor | Software | Partial | Allowlisted per-account PHP-FPM values across selected versions | Local validation and rollback | Ubuntu 24.04 / AL2023 | No arbitrary INI directives |
| PHP Extensions | Software | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Node.js App Manager | Software | Available (alpha.32) | Account-UID service, Unix socket, Nginx proxy and lifecycle controls | Unit tests plus installed AL2023 socket/Nginx acceptance | Ubuntu 24.04 / AL2023 | Requires optional runtime setup; app code must listen on `ALMA_APP_SOCKET` |
| Python App Manager | Software | Available (alpha.32) | Fixed WSGI runner, account-UID service, Unix socket and lifecycle controls | Unit tests plus installed AL2023 WSGI/Nginx acceptance | Ubuntu 24.04 / AL2023 | Requires optional runtime setup; dependencies remain account-managed |
| Ruby App Manager | Software | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Application Installer | Software | Available for reviewed catalog (alpha.32) | Checksum-verified WordPress, Easy Web and ClassicPress | Package/layout and real PHP/MariaDB initialization | Ubuntu 24.04 / AL2023 | Catalog is intentionally limited to three reviewed sources |
| PHP PEAR Packages | Software | Available (alpha.32) | Pure PHP packages in an account-local runtime tree | Command-safety tests plus installed AL2023 package round trip | Ubuntu 24.04 / AL2023 | PECL/native system extensions are administrator-managed |
| Perl Modules | Software | Available (alpha.32) | CPAN modules in an account-local runtime tree | Command-safety tests plus installed AL2023 module install/list | Ubuntu 24.04 / AL2023 | Install/list only; safe dependency-aware removal is not offered |
| WordPress Manager | Software | Partial | New site installation | Real PHP and MariaDB initialization | Ubuntu 24.04 / AL2023 | Updates, plugin/theme management and staging remain open |
| Composer | Software | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Git Deployment | Software | Partial | Public branch staging under tenant UID | URL and ref validation | Ubuntu 24.04 / AL2023 | Domain promotion is manual; no automatic workflows |
| Terminal | Software | Partial (alpha.33) | SSH Access provides a jailed shell; no in-browser terminal | sshd and jail tests | Ubuntu 24.04 / AL2023 | Browser terminal remains open |
| Create/clone/import repositories | Git | Implemented (alpha.33) | Git Version Control mirrors | Real Git tests | Ubuntu 24.04 / AL2023 | Three providers |
| GitHub/GitLab/Bitbucket private auth | Git | Implemented (alpha.33) | Account ed25519 deploy key with pinned host keys | Key generation test | Ubuntu 24.04 / AL2023 | Read-only deploy keys |
| SSH key management | Git | Implemented (alpha.33) | One deploy key per account | Key generation test | Ubuntu 24.04 / AL2023 | Rotation by removal and re-creation |
| Branch and history view | Git | Implemented (alpha.33) | Branches and last 20 commits per repository | Real Git tests | Ubuntu 24.04 / AL2023 | Shallow history of 100 commits |
| Fetch/pull/push | Git | Partial (alpha.33) | Fetch and update from remote | Real Git tests | Ubuntu 24.04 / AL2023 | Push is not offered |
| Release deployment and rollback | Git | Implemented (alpha.33) | Atomic folder swap with three kept releases | Real Git tests | Ubuntu 24.04 / AL2023 | No build steps |
| Webhook deployments | Git | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Pipeline stages | Git | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Environment secrets | Git | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Cron Jobs | Advanced | Implemented (alpha.34) | Five-field schedules in the account time zone; commands or PHP scripts in a limited transient unit as the account | Parser, API, queue and unit-argument tests | Ubuntu 24.04 / AL2023 | Installed systemd acceptance pending |
| DNS Track | Advanced | Implemented | Fixed DNS lookups via dig | Local input and API verification | Ubuntu 24.04 / AL2023 | Resolver visibility only |
| Indexes | Advanced | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Error Pages | Advanced | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Apache Handlers | Advanced | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| MIME Types | Advanced | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| API Tokens | Advanced | Implemented locally | Read-only 90-day bearer tokens with revocation | Local auth/scope tests | Ubuntu 24.04 / AL2023 | No configurable scopes or write tokens |
| Process Manager | Advanced | Implemented (alpha.34) | Stop or kill account processes via pidfd with owner re-check | Real-process unit test, browser smoke | Ubuntu 24.04 / AL2023 | Installed acceptance pending |
| Password & Security | Preferences | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Password change and session invalidation |
| Change Language | Preferences | Implemented (alpha.33) | French and Kiswahili for navigation, dashboard and common controls; saved per login | Chromium smoke test | All | Untranslated text appears in English |
| Greylisting | Email | Implemented (alpha.33) | Postfix policy service with /24 and /64 triplets, 5-minute delay and client trust after five passes | Policy decision tests | Ubuntu 24.04 / AL2023 | `enable-mail-policy.sh`; fail-open |
| Challenge-Response Filter | Email | Implemented (alpha.33) | Sieve hold of unknown senders in Held; release and allow from the panel | Sieve compile and Maildir tests | Ubuntu 24.04 / AL2023 | No challenge email is sent (backscatter) |
| Site Publisher | Domains | Implemented (alpha.33) | Four starter templates published as index.html | Chromium smoke test | All | Existing index moves to Trash after confirmation |
| Website Builder | Domains | Implemented (alpha.33) | Drag-and-drop blocks, theme, multiple pages, static HTML publishing | Chromium drag-and-drop test | All | Images uploaded through File Manager |
| Billing | Preferences | Implemented (alpha.33) | Package prices, invoices, recorded payments, tax, automatic monthly invoices | API tests | All | No online payment or automatic suspension |
| Contact Information | Preferences | Implemented locally | Stored display name and email | Local WSGI schema | Ubuntu 24.04 / AL2023 | Notification integration pending |
| User Manager | Preferences | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Theme Settings | Preferences | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Light/dark implementation; browser run blocked |
| Account Settings | Preferences | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Create hosting accounts | Administration | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | Linux identity + PHP pool; pending VM acceptance |
| Suspend/unsuspend accounts | Administration | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | HTTP + panel state; does not kill existing processes |
| Terminate accounts | Administration | Implemented (alpha.34) | Suspended accounts only; services closed, data archived, user removed; archive deletion frees the name | Agent order and archive tests, API tests | Ubuntu 24.04 / AL2023 | Installed acceptance pending |
| Hosting packages | Administration | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Domain count only |
| Reseller accounts | Administration | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Owned accounts and account count only |
| Reseller branding | Administration | Implemented (alpha.34) | Server and reseller panel name, colour, PNG/JPEG/WebP logo, support contact | API scope and logo tests, browser smoke | Ubuntu 24.04 / AL2023 | No custom panel hostname per reseller |
| Service management | Administration | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | Nginx/PHP restart allowlist only |
| Server networking | Administration | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Server-wide settings | Administration | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Account quotas | Administration | Implemented (alpha.34) | Package disk and inode limits via setquota | Quota and package API tests | Ubuntu 24.04 / AL2023 | Kernel enforcement proven only after enable-quotas.sh on the server; XFS root needs a reboot |
| Audit logs | Administration | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Local SQLite recent events; no immutable external sink |
| Job history | Administration | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | State machine; root adapter tests pending |
| Updates | Administration | Partial | Signed code updater with rollback | Local version and archive checks | Ubuntu 24.04 / AL2023 | No signed release assets or live EC2 rollback verification |
| Server health | Administration | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | Actual /proc and systemd data |
| Notifications | Administration | Partial | Account-scoped job outcome inbox with per-user dismissal | Local API tests | Ubuntu 24.04 / AL2023 | Delivery and maintenance notifications remain open |
| Control-plane backup | Backup and recovery | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | Snapshot code; not customer recovery |
| Control-plane restore | Backup and recovery | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | Same-server exact registry guard; not live tested |
| Full-account backup | Backup and recovery | Available (alpha.31) | Explicit format-4 snapshots of account registry, websites, enrolled SQL, managed DNS, Maildir and schedules | Unit safety and real-restic complete staging | Ubuntu 24.04 / AL2023 | Bounded account scope; control plane, TLS keys and external services remain separate |
| Website/database/mail/DNS backup | Backup and recovery | Available for complete snapshots (alpha.31) | Encrypted format-4 website, enrolled database, managed DNS and Maildir members | Checksums, archive safety, real-restic staging and recovery state tests | Ubuntu 24.04 / AL2023 | Requires strict database enrollment; remote-provider drill pending |
| Scheduled backups | Backup and recovery | Partial | Daily or weekly website snapshots and daily off-site websites, enrolled SQL and managed DNS | Local scheduler, retention and backup tests | Ubuntu 24.04 / AL2023 | Mail scheduling and installed timer acceptance remain open |
| Incremental backups | Backup and recovery | Partial | Restic deduplicates website snapshot data across runs | Real restic local snapshot test | Ubuntu 24.04 / AL2023 | Website scope and staging limits |
| SFTP/S3 remote storage | Backup and recovery | Partial | Administrator-configured restic SFTP and HTTPS S3 repositories | Local protocol fixtures with real restic | Ubuntu 24.04 / AL2023 | External repository and EC2 verification pending |
| Encrypted backup | Backup and recovery | Partial | Restic encryption for selective and complete-account snapshots | Real restic complete staging, recovery and wrong-password tests | Ubuntu 24.04 / AL2023 | External repository and operational key-custody acceptance pending |
| Retention and integrity policies | Backup and recovery | Partial | Website ZIP integrity check and host-scoped restic retention | Local CRC, retention and full repository data tests | Ubuntu 24.04 / AL2023 | Production retention, snapshot scheduling and remote acceptance pending |
| Individual-file restore | Backup and recovery | Implemented locally | Browse/search ZIP and recover to an unused path | Local conflict, corruption and Chromium filesystem tests | Ubuntu 24.04 / AL2023 | Full EC2 acceptance pending |
| Complete-account restore | Backup and recovery | Available (alpha.31) | Empty same-name destination, verified staging, suspended service apply, schedule remap and durable failure state | Unit orchestration and real-restic staging; installed replacement-host drill required | Ubuntu 24.04 / AL2023 | No merge/overwrite; TLS reissue and manual reconciliation after failure |
| Migration between servers | Backup and recovery | Partial (alpha.31) | Complete account recovery to a separately provisioned same-name destination | Replacement-host recovery workflow | Ubuntu 24.04 / AL2023 | Host/control-plane settings and external services remain operator-managed |
| Ubuntu clean installer | Installer and release | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | 24.04 amd64/arm64 targets, not certified |
| Public one-command endpoint | Installer and release | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
| Preflight checks | Installer and release | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Ubuntu-only; source checks tested, live not run |
| Safe uninstall/disable | Installer and release | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | Preserves customer resources |
| Repair command | Installer and release | Adapter implemented / partial | Real adapter; not live validated | VM acceptance pending | Ubuntu 24.04 target | Validation and restart only |
| Reproducible source artifact | Installer and release | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Deterministic source packaging; OS dependencies not frozen |
| Versioned upgrade and rollback | Installer and release | Partial | Application code updater | Local archive and rollback tests | Ubuntu 24.04 / AL2023 | Schema, OS and dependency upgrades remain manual |
| Signed releases | Installer and release | Partial | Ed25519 verification and build script | Local version/archive validation | Ubuntu 24.04 / AL2023 | Publisher key and release assets still required |
| GitHub Actions | Installer and release | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Workflow code present; remote execution not run |
| Dependency/secret scanning | Installer and release | Implemented locally / partial | Not applicable or control-plane only | Core tests where applicable; see TESTING | Ubuntu 24.04 target | Dependabot action configuration + basic local scanner; full dependency audit pending |
| Production acceptance | Installer and release | Not implemented | None | Not run | Ubuntu 24.04 target | Outstanding requested scope |
