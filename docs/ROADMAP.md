# Tool roadmap
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

The owner asked for the full tool set of a familiar hosting control panel. This
page lists every requested tool, where almaPanel stands, and what each tool
needs on the server. Since alpha.33 every dashboard tool is implemented; a tool
whose server service is not set up explains which script to run.

almaPanel uses original names, artwork and code. Commercial add-ons from other
vendors are not bundled; the original almaPanel tool that covers the same need
is listed instead.

Status keys: **Available** (implemented in this release; installed-server
acceptance may still be pending), **Alias** (an existing tool under a familiar
name), **Not bundled**, **Not applicable**.

## Email

| Tool | Status | What it needs |
|---|---|---|
| Email Accounts | Available | Optional Postfix and Dovecot setup |
| Forwarders | Alias → Email Accounts | — |
| Default Address | Available (alpha.17) | — |
| Autoresponders | Available (alpha.17) | Mail filter plugin from `enable-mail.sh` |
| Email Filters, Global Email Filters | Available (alpha.17) | Mail filter plugin from `enable-mail.sh` |
| Email Disk Usage | Available (alpha.17) | Cleanup actions planned |
| Track Delivery | Available (alpha.17) | — |
| Email Deliverability | Available (alpha.29) | MX, SPF, DMARC and active DKIM TXT checks; key management remains in the admin CLI; automated DNS publication pending |
| Spam Filters | Available (alpha.30) | Optional inbound SpamAssassin classification and per-account Spam-folder filing |
| Configure Greylisting | Available (alpha.33) | `enable-mail-policy.sh`; per-account switch; fail-open Postfix policy service |
| Email Routing | Available (alpha.27) | Local managed mail or remote delivery through public MX per domain |
| Address Importer | Available (alpha.33) | CSV of up to 50 mailboxes and forwarders, validated as one change |
| Mailing Lists | Available (alpha.33) | Alias expansion; members-only and announcement lists need `enable-mail-policy.sh`. No self-subscribe or archive |
| Encryption | Available (alpha.33) | GnuPG key pairs and public keys per mailbox; key management only |
| Challenge-Response Filter | Available (alpha.33) | Holds mail from unknown senders in Held for release; sends no challenge email |

## Files

| Tool | Status | What it needs |
|---|---|---|
| File Manager, Images, Trash | Available | — |
| Directory Privacy | Alias → Website Security | — |
| Disk Usage, Website Backups, SFTP Access | Available | — |
| Git Deployment | Available | Public repositories only |
| FTP Accounts | Available (alpha.33) | `enable-ftp.sh`; vsftpd virtual users chrooted to a folder, TLS required |
| Web Disk | Available (alpha.33) | `enable-webdisk.sh`; per-account WebDAV service under the account UID |
| Backup Wizard | Available (alpha.33) | — |
| Git Version Control | Available (alpha.33) | Deploy key, history, branch or commit deploys with rollback; no build steps |
| JetBackup 5 (third-party) | Not bundled | Covered by Website Backups and encrypted Off-site Backups |

## Databases

| Tool | Status | What it needs |
|---|---|---|
| Databases (MariaDB and PostgreSQL) | Available (alpha.20) | Separate users, privileges, rename, check and repair |
| Database Wizard | Available (alpha.20) | — |
| Remote Database Access | Available (alpha.33) | `enable-remote-databases.sh`; MariaDB only, optional nftables allowlist |
| phpMyAdmin | Available (alpha.20) | `installer/enable-phpmyadmin.sh`; single sign-on per account |

## Domains

| Tool | Status | What it needs |
|---|---|---|
| Domains | Available | — |
| Redirects | Alias → Domains | — |
| WordPress Management | Available | Install only; updates and plugins planned with App Installer |
| Zone Editor | Available (alpha.29) | Authorized users edit existing zones for verified domains; admins own zone creation and removal |
| Dynamic DNS | Available (alpha.33) | Tenant-editable managed zone and public panel URL |
| Site Publisher | Available (alpha.33) | Four starter templates |
| Website Builder (SitePad and Sitejet are third-party) | Available (alpha.33) | Original drag-and-drop builder publishing static HTML |

## Metrics

| Tool | Status | What it needs |
|---|---|---|
| Metrics | Available | Recent requests and processes |
| Visitors, Errors, Raw Access Logs | Available (alpha.33) | `enable-hosting-tools.sh` refreshes sites and adds log rotation |
| Bandwidth, Visitor Statistics | Available (alpha.33) | Up to 14 days of rotated logs |
| Resource Usage | Available (alpha.33) | Five-minute sampler; disk and inode quotas from `enable-quotas.sh` (alpha.34) |

## Security

| Tool | Status | What it needs |
|---|---|---|
| SSL/TLS, API Tokens | Available | — |
| SSL/TLS Status | Alias → SSL/TLS | — |
| IP Blocker | Alias → Website Security | — |
| Two-Factor Authentication | Alias → Preferences | — |
| Hotlink Protection | Available (alpha.16) | — |
| SSH Access | Available (alpha.33) | `enable-ssh.sh`; key-only bubblewrap jail on a separate listener |
| Leech Protection | Available (alpha.33) | Five-minute timer from `enable-hosting-tools.sh` |
| ModSecurity | Available on Ubuntu 24.04 (alpha.33) | `enable-modsecurity.sh`; no Amazon Linux 2023 package |
| Malware Scanner (cPGuard and Imunify360 are third-party) | Available (alpha.33) | `enable-malware-scanner.sh`; ClamAV under the account UID, weekly opt-in |

## Software

| Tool | Status | What it needs |
|---|---|---|
| PHP Settings (INI editor) | Available | — |
| Optimize Website | Available (alpha.16) | — |
| PHP Version Manager (MultiPHP, Select PHP Version) | Available (alpha.32) | Administrator enrolls compatible FPM profiles; websites select among them |
| Setup Node.js App, Setup Python App, Application Manager | Available (alpha.32) | Hardened services under the account UID behind Nginx Unix sockets |
| App Installer (Softaculous and Site Software) | Available for reviewed catalog (alpha.32) | Automatic WordPress, Easy Web and ClassicPress installs |
| PHP PEAR Packages, Perl Modules | Available (alpha.32) | Per-account package directories; no global/native extension mutation |
| SitePad Website Builder (third-party) | Not bundled | See Website Builder |

## Advanced

| Tool | Status | What it needs |
|---|---|---|
| Cron Jobs | Available (alpha.34) | Any five-field schedule; commands or PHP scripts |
| Track DNS | Available | — |
| Indexes, Error Pages, MIME Types | Available (alpha.16) | — |
| Apache Handlers | Not applicable | almaPanel serves websites with Nginx; PHP runs through PHP-FPM. MIME Types covers content types. |

## Preferences and support

| Tool | Status | What it needs |
|---|---|---|
| Preferences, Operation History, Notifications | Available | — |
| Change Language | Available (alpha.33) | French and Kiswahili for navigation, dashboard and common controls |
| Support & About, Feature Availability | Available | — |
| Billing | Available (alpha.33) | Built-in ledger: prices, invoices and recorded payments; no online payments |

## Server setup for alpha.33 tools

Each optional service is enabled by an administrator script; the dashboard tool
explains when it is not set up yet.

| Script | Enables |
|---|---|
| `installer/enable-hosting-tools.sh` | Site log rotation, extended access logs, Resource Usage sampler, Leech Protection timer |
| `installer/enable-ftp.sh` | FTP Accounts (vsftpd, FTPS) |
| `installer/enable-webdisk.sh` | Web Disk |
| `installer/enable-remote-databases.sh` | Remote Database Access |
| `installer/enable-mail-policy.sh` | Greylisting and restricted mailing lists |
| `installer/enable-ssh.sh` | SSH Access |
| `installer/enable-modsecurity.sh` | ModSecurity (Ubuntu 24.04) |
| `installer/enable-malware-scanner.sh` | Malware Scanner |
| `installer/enable-quotas.sh` | Disk and inode quotas (alpha.34; XFS root asks for one reboot) |

## Status

All requested dashboard tools have an implementation as of alpha.33; none show a
Planned badge. Each tool is finished only after validation in the agent, rollback
on failed service checks, unit or real-service tests, browser tests and installed
Amazon Linux acceptance. Installed acceptance is still required for every
alpha.33 tool.
