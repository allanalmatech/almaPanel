# Administrator guide
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

Complete DEPLOYMENT.md first, using a disposable EC2 VM. Claim the initial administrator with the generated setup token. No default credentials exist.

The sidebar holds Dashboard, Hosting Accounts, File Manager, Domains and Preferences. Open **Hosting Packages** from the dashboard's **Hosting Management** group. Server Information, Off-site Backups, Zone Editor, Resellers and Audit Log are in **Server Administration**, which only administrators see. Search the dashboard by tool or group name. The menu only hides tools; the server still checks the role and account ownership on every request.

1. **Packages**: create a named package with a 1–100 domain limit. Only domain-count allocation is enforced; do not advertise disk, RAM, CPU or traffic quotas.
2. **Hosting Accounts**: choose username, initial panel password and package. Account remains `provisioning` and login disabled until the Linux job succeeds. Review Operation History. Successful creation installs ap_USERNAME, a root-owned account boundary, writable public_html/runtime, read-only Nginx ACL and private PHP-FPM pool. Share credentials through your own secure channel.
3. Select an account in the top account selector to manage its domains/files. No customer is selected by fabricated data. Accounts created by resellers are visible to administrators.
4. **Resellers**: create a login and maximum hosting-account count. No arbitrary admin privilege delegation is offered. Resellers cannot create other resellers or invoke system management APIs.
5. **Suspend** blocks generated HTTP vhosts and disables/revokes user panel sessions after successful completion. It does not kill running workloads or guarantee resource containment. Unsuspend restores the generated HTTP config and panel login. Confirmation is required.
6. **Server Information** shows real /proc memory, load averages, filesystem capacity and systemd service status. Fixed-allowlist restart requires typing RESTART and confirmation. Only Nginx and php8.3-fpm can be restarted through this interface.
7. Review audit and job logs. Browser audit is bounded to 200 recent rows, jobs to 100. Failed/interrupted jobs require system journal and root-registry reconciliation; never flip a failed row to active without checking Linux resources.
8. Back up and restore the control database using the explicit scripts in DEPLOYMENT.md. Use format-4 off-site snapshots for strict empty-destination account recovery. Full VM snapshots remain necessary for whole-host recovery.

9. For optional mail hosting, follow the [Postfix and Dovecot setup guide](docs/MAIL.md).
   Check relay denial, mailbox authentication and local delivery before opening
   external access. For the software update channel, see [Signed updates](docs/UPDATES.md).
10. Configure the site backup repository and verify recovery using
    [Website backup and recovery](docs/BACKUPS.md).

When an account setup fails, check **Operation History** and the
`almapanel-agent` journal. After correcting the cause, choose **Hosting Accounts
→ Retry setup** to use the same username and password. The job checks for
leftover Linux users, groups, homes and PHP pools. Reconcile those resources
on the server if they are present.

The [feature matrix](FEATURE_MATRIX.md) and [release checklist](RELEASE_CHECKLIST.md)
track account termination, network management, administrator permissions,
resource enforcement and the remaining deployment tests.

## Optional services for alpha.33 tools

Run only the scripts for the tools you offer. Each is safe to run again.

- `installer/enable-hosting-tools.sh` — rotate site logs, rewrite websites with the
  extended log format, start the Resource Usage sampler and Leech Protection timer.
- `installer/enable-ftp.sh enable fullchain.pem privkey.pem [--port 21] [--passive 40000-40100]`
- `installer/enable-webdisk.sh enable HOSTNAME fullchain.pem privkey.pem [--port 2078]`
- `installer/enable-remote-databases.sh enable [--firewall] [--require-tls]`
- `installer/enable-mail-policy.sh enable` — greylisting and restricted mailing lists.
- `installer/enable-ssh.sh enable [--port 2223] [--public]`
- `installer/enable-modsecurity.sh enable` — Ubuntu 24.04 only.
- `installer/enable-malware-scanner.sh` — needs about 1.5 GiB free memory per scan.

Open only the ports you use (FTP control and passive range, Web Disk, SSH Access,
MariaDB 3306) in the host firewall or cloud security group. Dynamic DNS needs the
panel to be reachable at a public URL.
