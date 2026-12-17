# Hosting setup

almaPanel alpha.3 adds site management tools on top of the Amazon Linux 2023 and
Ubuntu 24.04 evaluation installs. On an existing server, back up panel state and
customer data before changing the running installation. Keep your SSH session
open while you run these commands from the almaPanel checkout.

```bash
git pull --ff-only origin main
sudo bash installer/enable-updates.sh
sudo bash installer/healthcheck.sh
```

The upgrade replaces application files and briefly restarts the panel services.
It keeps the existing hosting accounts, website files, panel SQLite database
and TLS certificate. New settings tables are additive. The installed updater
restores the previous code if startup or the panel check fails. Sign and publish
an update asset only after checking it on a VM. See [UPDATES.md](UPDATES.md).

## Start a website

1. Sign in as a panel administrator and create a hosting package and account.
2. Create a site folder in File Manager under `public_html`.
3. Select the account and add the hostname in Domains with that folder as its
   document root. Set the hostname’s A or AAAA record at your DNS provider.
4. Review Operation History and wait for the domain job to succeed. Test the
   site over HTTP before issuing HTTPS.
5. Administrators can add domains directly. Account users and resellers must
   verify a DNS TXT record before adding a new domain. Install the resolver
   command with `sudo bash installer/enable-domain-verification.sh` if needed.
   Existing unverified domains can be verified in the domain form before a
   tenant configures HTTPS or WordPress for them.

Alias targets must be websites in the same account. Redirects can point to HTTP
or HTTPS URLs. Removing a domain removes its managed web configuration and
releases the hostname. Website files stay in File Manager. Keep document roots
separate for unrelated sites.

## Enable optional Linux services

Run only the setup commands that the site needs. Each database or DNS setup
expects a clean instance of that service. Existing service adoption and
migration require review outside these scripts.

```bash
sudo bash installer/enable-databases.sh mariadb
sudo bash installer/enable-databases.sh postgresql
sudo bash installer/enable-site-tls.sh
```

Use **Databases** as in a familiar hosting panel. Databases and database users
are separate and both start with the account name, for example `dax_shop` and
`dax_admin`. Create a database, create a user, then use **Add user to database**
to give the user ALL PRIVILEGES or chosen MariaDB privileges. A user can belong
to several databases. Change passwords, rename or delete users and databases
from the same page; deleting a database keeps its users. **Database Wizard**
does the three steps in order. Store a generated password when it is shown.

MariaDB uses the local socket (host `localhost`). PostgreSQL accepts assigned
users on loopback (`127.0.0.1`, port 5432); objects that any assigned user
creates belong to the database's owner role, so every assigned user can use
them. On a server that enabled PostgreSQL before alpha.20, run
`sudo bash installer/enable-databases.sh postgresql` again once to allow
several users per database. Databases created before alpha.20 keep their
original name and login, which is listed as a user with ALL PRIVILEGES. Database import uses authenticated
customer credentials and accepts an SQL file for MariaDB or a custom
`.pgdump` file for PostgreSQL up to 1 MiB. Imports can modify existing data.
Export and download a copy first. PostgreSQL imports use a transaction.
MariaDB DDL can commit before an import error, so use a separate database when
testing a restore. Temporary export files are stored outside public web roots.

### phpMyAdmin

```bash
sudo bash installer/enable-phpmyadmin.sh            # after enable-databases.sh mariadb
sudo bash installer/enable-phpmyadmin.sh --sha256 HASH   # optional: pin a hash from phpmyadmin.net
```

The script downloads phpMyAdmin 5.2.3, verifies its PGP signature against the
phpMyAdmin release keyring and its published SHA-256 sum, records the verified
hash, and installs it in `/opt/almapanel-phpmyadmin` with its own PHP-FPM pool
and `almapanel-pma` user. It listens on port 8444 wherever the panel listens.
With a loopback panel, add the port to the SSH tunnel:
`ssh -L 8443:127.0.0.1:8443 -L 8444:127.0.0.1:8444 …`. With a public panel,
allow TCP 8444 from your address in the firewall or EC2 security group.

Customers open it from **Databases → phpMyAdmin**. The agent gives the account's
reserved MariaDB login `ap_pma_<account>` a new password and exactly the
account's MariaDB databases, then writes a one-time token that expires after
60 seconds. phpMyAdmin never shows a login form and cannot reach other
accounts' databases or the server's system databases.

phpMyAdmin runs on a separate port so its pages never share an origin with the
panel; the panel's session cookie is HttpOnly and SameSite=Strict, its CSRF
token is never in a cookie, and POST requests from another origin are refused.

Known issues: phpMyAdmin 5.2.3 is the current release, and in December 2026
several reported issues affect versions "through 5.2.3" with no fixed release.
The installation removes `setup/` (SSRF), uses SameSite=Strict cookies (CSRF),
and has no configuration storage database, which keeps Designer settings,
central columns, Designer history and two-factor setup turned off. Install a
fixed release when one is published by updating `VERSION` in the script and
running it again.

The SSL/TLS page can use a locally installed Certbot with HTTP validation.
The domain must resolve publicly to this EC2 instance, and inbound TCP 80
must reach Nginx. Allow 443 for site HTTPS. If Certbot is unavailable in your
configured Amazon Linux repositories, install a supported build at
`/usr/bin/certbot` before running the TLS setup script. Alternatively, upload
a matching PEM certificate chain and private key. The renewal timer handles
the managed Certbot certificates when it is installed. The panel on port
8443 uses its own certificate. Verify the renewed site from outside the VM.

### Managed DNS

Skip this setup when using an existing DNS provider. To let almaPanel
administer public forward zones using BIND, configure the authoritative
nameservers first. For example, replace the names below with yours.

```bash
sudo bash installer/enable-dns.sh ns1.example.com ns2.example.com
```

Administrators create and remove zones in **Zone Editor (server)**. Hosting
users and resellers can edit existing zones for verified active domains in
their authorized accounts. A zone containing another account's domain is read
only for tenants, and an existing active DKIM record is server-managed. The
editor rejects a stale draft if someone else publishes first.

Zone Editor validates A, AAAA, CNAME, TXT, MX, SRV and CAA records (up to 100
per zone), and reloads BIND after validation. Long TXT values such as RSA DKIM
keys are saved as one record with multiple strings. It imports and exports the
panel’s JSON format. Set
registrar delegation and any glue records, and configure the listed servers
to serve the same zone. Allow inbound UDP and TCP 53 on authoritative servers.
Recursion and external transfers are disabled. PTR delegation, automated
secondary synchronization and DNSSEC remain separate work.

## Use the account tools

- **WordPress** requires an HTTPS website and a dedicated empty MariaDB
  database. The installer verifies a pinned upstream archive, runs PHP as the
  hosting account, creates the administrator, and sets the domain’s document
  root after successful initialization. If the final Nginx change fails, the
  new files and database may still exist. Review the returned error and the
  agent/Nginx logs before trying again.
- **Easy Web** is available under App Installer with the same HTTPS and empty
  MariaDB requirements. almaPanel downloads only the pinned Easy Web 1.0 source
  from `allanalmatech/easyWeb`, verifies its SHA-256 checksum, initializes it as
  the hosting account and promotes the new document root after setup succeeds.
- **ClassicPress** is an automatic GPL CMS install with the same HTTPS and
  empty MariaDB requirements. The source commit and archive checksum are pinned.
- **PHP Version Manager** selects only root-enrolled FPM profiles. Each account
  receives one pool per selected version; changing a website validates every
  affected FPM daemon and Nginx before saving the registry.
- **Setup Node.js App** runs an account-owned `.js` entry file as that account.
  The program must listen on the Unix socket in `ALMA_APP_SOCKET`; no port or
  arbitrary command is accepted from the panel.
- **Setup Python App** loads an account-owned `module:callable` through the
  fixed almaPanel WSGI runner. **Application Manager** starts, stops, restarts,
  removes and shows bounded status/journal output for these generated services.
  Apps are stopped with account suspension and proxied only through their
  assigned website.
- **PHP PEAR Packages** installs pure PHP packages below the account runtime
  directory. PECL/native extensions remain administrator-managed. **Perl
  Modules** installs and lists account-local CPAN modules; removal is omitted
  because the available tool cannot safely resolve reverse dependencies.
- **Git Deployment** stages a public provider branch into a new folder. Review
  the result, then change the domain’s document root. Keep the previous
  folder if you need to switch back. Private credentials, build scripts and
  automatic deploy hooks are outside this workflow.
- **Website Backups** stores local ZIPs outside the served root. RESTORE
  copies into a new folder. Browse an archive to search it, verify its files or
  restore one file. Daily and weekly schedules retain 1–10 website snapshots.
  See [Website backup and recovery](BACKUPS.md) for limits and setting up an
  encrypted off-site destination. Enrolled MariaDB and PostgreSQL databases
  can be included in the same off-site snapshots.
- **Cron Jobs** schedules existing PHP scripts inside the account at fixed
  intervals. The worker skips suspended accounts. Jobs have a runtime limit
  and run as the account’s Linux user.
- **Website Security** provides HTTPS directory passwords and site IP rules.
  Protect a dedicated document root to avoid alternate website paths to the
  same content. Test both an unauthenticated and authenticated request after
  making changes. IP rules affect the site and do not change the EC2 firewall.
- **Preferences** enables TOTP and shows single-use recovery codes once. Save
  them before signing in again. API Tokens provide read-only access to
  permitted hosting resources and expire after 90 days.
- **Metrics** shows recent managed Nginx log entries and process statistics.
  Saving a previously existing domain refreshes its configuration to enable
  website request logging. Configure log rotation when deploying.

Install optional runtime tools once per host with
`sudo bash /opt/almapanel/installer/enable-app-runtimes.sh`. The command installs
distribution packages and writes the root-only `/etc/almapanel/runtimes.json`
capability file. The panel never accepts executable paths, unit names, ports or
package-manager flags from hosting users. Package installers execute third-party
build code as the hosting account and do not provide stronger isolation than
the account UID; use reviewed packages and host-level quotas.

## Working with website files

Select your hosting account and open **File Manager**. It opens in its own browser
tab, without the panel menus, and keeps one tab per hosting account. The tab's
address records the current folder, so reloading it stays in that folder. The
File Manager screen has:

- a search bar: choose **All your files** or **Current folder**, enter part
  of a name after **for**, and press **Go**;
- an action toolbar: **File**, **Folder**, **Copy**, **Move**, **Upload**,
  **Download**, **Delete**, **Rename**, **Edit**, **Permissions**, **View**,
  **Extract** and **Compress**. Each action is enabled only when the selection
  supports it;
- a folder panel with a path box, a home button, **Collapse All** and the
  folder tree;
- a navigation bar: **Home**, **Up One Level**, **Back**, **Forward**,
  **Reload**, **Select All**, **Unselect All**, **View Trash** and
  **Empty Trash**;
- the file list with Name, Size, Last Modified, Type and Permissions. Click a
  column heading to sort; folders stay first, and sorting applies to the
  100-entry page shown.

Click a row to select it, Ctrl-click (Cmd-click on macOS) to add or remove
rows, and Shift-click to select a range. You can also tick the row
checkboxes.

- Double-click a file to download it, or a folder to open it.
- Click the name of an entry that is already the only one selected to rename
  it in place. Enter or clicking elsewhere saves the new name, and Esc cancels.
  F2 or **Rename** also starts renaming.
- Right-click an entry for its actions menu: Download, View, Edit, Move, Copy,
  Rename, Change Permissions, Delete and Compress, plus Open for folders and
  Extract for ZIPs. Right-clicking inside a multiple selection applies the
  menu to every selected entry. With the keyboard, press Shift+F10 or the
  Menu key, then use the arrow keys, Enter and Esc.
- In the list, Ctrl+A selects all, Enter downloads a file or opens a folder,
  and Delete moves the selection to Trash.
**Settings** controls **Show hidden files** and an owner and group column;
the browser remembers these choices.

- Choose **Folder** to create a directory. Choose **File**, then a name, to open
  a new file in the editor tab; the file is created when you first save it.
- Select a text file and choose **Edit**, or click its name, to open it in its
  own editor tab. Each file has one editor tab.
  - The top bar shows the file path and the encoding, UTF-8, the only encoding
    the editor supports. **Re-open** reloads the saved copy, **Save Changes**
    (Ctrl+S, Cmd+S on macOS) saves, and **Close** closes the tab.
  - The tool bar has find and replace (Ctrl+F, Ctrl+H), go to line (Ctrl+G),
    undo, redo, line wrapping (Alt+Z), font size and highlighting mode.
    **Keyboard shortcuts** lists every shortcut.
  - Tab inserts a tab character. To move keyboard focus out of the text,
    press Esc, then Tab.
  - The tab title starts with ● while changes are unsaved. Closing or leaving
    the tab with unsaved changes asks first.
  - If someone else saved the file after you opened it, saving reports a
    revision conflict. Copy your text, then choose **Re-open**.
- Drop files on the upload area or choose up to 50 at once. Watch progress
  per file. A file appears at its destination after the full upload succeeds.
  **Download** reconstructs the requested file from chunks of the same revision.
- Select one or more entries for **Copy**, **Move**, **Delete**,
  **Permissions** or **Compress**. With one entry, the destination dialog
  can browse folders and set a new name. With several, choose the
  destination folder and each entry keeps its name. The panel reports how
  many succeeded and names any that failed. **Rename** and **Download** work
  on one entry. Copy, move, upload and restore require an unused path.
  Permission edits apply the ordinary owner/group/other bits. Check that
  Nginx can still enter the parent folders and read files you want to serve.
- Click a ZIP to list its files, or select it and choose **Extract** to unpack
  it to a new folder. **Compress** puts every selected file and folder into one
  ZIP. To compress a whole folder, select it in its parent folder, or open it and
  choose **Select All**.
- **Delete** moves entries to Trash. **View Trash** shows Trash in the File Manager
  tab. From there, restore an entry to its original or another unused path, or
  delete one permanently. **Back to** returns to the folder. **Empty Trash**
  permanently deletes everything in Trash after a confirmation. Trash remains
  private to the hosting account.
- Click PNG, JPEG, GIF or WebP to preview it. Use the width, height and output
  format controls to save a resized copy as PNG, JPEG or WebP. Animated GIF
  conversion saves a still image. Supported audio and video files open with
  browser playback controls. HTML and SVG open as source text.

| Operation | Limit |
|---|---|
| Individual browser upload, download or file copy | 256 MiB |
| Text editor | 1 MiB of UTF-8; live syntax highlighting up to 180,000 characters |
| Media preview | 24 MiB and a codec supported by your browser |
| Resized image output | 16 megapixels, with each dimension up to 8192 pixels |
| ZIP and recursive copy | 64 MiB of content and 5,000 entries; ZIP32, single disk |
| Folder listing and search | 5,000 entries scanned, 100 entries per listing page and 250 search results |
| Upload staging | Four pending uploads and 512 MiB declared per account; stages expire after one hour of inactivity |

Account storage usage comes from Linux and includes the account's private files.
Upload completion requires space for both the private stage and the destination.
Symlinks and hardlinked regular files cannot be opened, copied or extracted
through the panel. The file controls work under the account's Linux UID.

## Acceptance on Amazon Linux 2023

For a disposable VM, run the repository acceptance script after enabling the
services being tested. It creates test tenants and uses the real agent and
Linux services. A live domain and working delegation are still needed for
public BIND and ACME checks. Keep the panel accessible through your SSH tunnel.
See [TESTING.md](../TESTING.md) and [FEATURE_MATRIX.md](../FEATURE_MATRIX.md).

## SFTP access

Enable a separate chrooted listener with `sudo bash installer/enable-sftp.sh`.
It listens on loopback port 2222 by default. The script prints the server
host key fingerprint. Compare that fingerprint in your SFTP client before
accepting it. Add an OpenSSH Ed25519 public key in **SFTP Access**. Keep the
corresponding private key on the client.

For a loopback install, forward port 2222 through your existing system SSH
connection. For example, run the tunnel on your own computer:

```bash
ssh -N -L 2222:127.0.0.1:2222 ec2-user@YOUR_EC2_IP
```

Then connect your SFTP client to `127.0.0.1:2222` as the username shown in
the panel, such as `ap_customer`. Your virtual home exposes only that
hosting account’s files. The service uses an independent config and host key.
The web server reads uploads through the account’s existing ACLs.

Use `--public` with the setup script on a first installation if you want
clients to connect directly. Configure your EC2 rules for that port. Password
and shell access are unavailable for this service. Removing a key or
suspending an account blocks new logins. Existing transfers can finish.

To validate end to end on a clean Amazon Linux VM, set
`ALMA_TEST_SFTP=YES` when running `tests/installation/amazon_vm.sh`. The
script checks upload, chroot isolation and revocation.

**DNS Track** shows public records via the server’s resolver.
**Notifications** shows completed and failed operations within your role’s scope.

## Email hosting

Administrators can set up Postfix and Dovecot where no mail server is already
configured. Users manage their own mailboxes and forwarders in **Email Accounts**.
The [mail setup guide](MAIL.md) covers TLS, DNS, loopback testing and external access.

## Website options

Choose a website at the top of each tool. Changes are tested with Nginx before
they apply; if the test fails, the previous settings stay in place.

- **Indexes** (Advanced): list folders such as `/downloads` that show a file
  listing when they have no index page. `/` lists the whole website. Hidden files
  are never listed and scripts still run through PHP.
- **Error Pages** (Advanced): set a page inside the website, such as
  `/errors/404.html`, for codes 400, 401, 403, 404, 500, 502, 503 and 504.
  Create the page in File Manager first.
- **MIME Types** (Advanced): add a type for an extension, such as
  `webmanifest` → `application/manifest+json`. A custom type replaces the
  server's type for that extension. Script extensions cannot be changed.
- **Hotlink Protection** (Security): refuse image and media requests from other
  websites. Your own domains are always allowed; add partner sites, choose the
  extensions, and optionally redirect blocked requests. Browsers can omit the
  referring page, so keep **Allow direct requests** on unless you need stricter
  blocking.
- **Optimize Website** (Software): compress HTML, CSS, JavaScript, JSON, XML, SVG
  and fonts. Images, video and archives are sent unchanged.

## Administrator essentials (alpha.34)

- **Terminate accounts:** suspend the account first, then choose Terminate and
  type its name. The archive (home folder, database dumps, DNS zones, mail and a
  manifest) is kept in `/srv/almapanel/terminated/` with mode 0700. Delete
  archive removes it and frees the account name.
- **Quotas:** set disk (MiB) and inode limits on a package; 0 means unlimited.
  Run `sudo /opt/almapanel/installer/enable-quotas.sh` once. On ext4 it turns
  quotas on without a reboot. On an XFS root filesystem (Amazon Linux default)
  it adds `rootflags=uquota`, asks for one reboot, and must be run again after
  it. `enable-quotas.sh status` reports the state.
- **Cron Jobs:** five-field schedules or macros in the account time zone; each
  run is a transient systemd unit as the account with a time limit, 512 MB
  memory and 64 tasks, and a run is skipped while the previous one is active.
- **Branding:** Hosting Management → Branding. Logos must be PNG, JPEG or WebP
  up to 100 KB.
