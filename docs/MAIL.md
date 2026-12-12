# Email hosting
Copyright © 2026 Alma Tech Labs Inc. · LicenseRef-AlmaTech-Pending

almaPanel provisions virtual mailboxes and forwarders with Postfix and
Dovecot. Enable it on a clean Amazon Linux 2023 or Ubuntu 24.04 evaluation
host that already runs almaPanel. Start with a separate test domain.

## Set up the service

Choose a dedicated hostname such as `mail.example.com`. Obtain a TLS
certificate that covers it and keep the private key on the server. The
following paths assume Certbot issued the certificate. Change them if
you obtained it another way.

```bash
sudo bash installer/enable-mail.sh mail.example.com \
  /etc/letsencrypt/live/mail.example.com/fullchain.pem \
  /etc/letsencrypt/live/mail.example.com/privkey.pem
```

The script verifies the certificate name, expiration and key pair, configures
Postfix and Dovecot, and checks both processes and their listeners. It refuses
existing mail configurations when setting up the service for the first time.
If a setup attempt fails, inspect the service journal and rerun the command
with the same hostname. On the first run, all three listeners bind to
127.0.0.1. Append `--public` to listen on external IPv4 interfaces or
`--loopback` to switch back to local testing.

The service handles IPv4. At your DNS provider, point the mail hostname's
A record to the instance’s stable public IPv4 address and point each enabled
domain’s MX record to that hostname. Configure reverse DNS with the address
provider if you send mail to public recipients. Allow TCP 25 for receiving
server-to-server mail. Allow TCP 587 and 993 from your users' networks and
keep the panel’s SSH access rules. Manage the AWS security groups and host
firewall separately.

On EC2, public outbound TCP 25 requires AWS approval for direct delivery.
This adapter sends directly through Postfix. An authenticated relay needs
separate configuration and verification. Configure SPF, DKIM signing and
DMARC before evaluating public delivery. Automatic DNS publication and DMARC management,
greylisting, webmail and public delivery acceptance are open items.

## Spam filtering

Alpha.30 can install the operating system's signed SpamAssassin package and an
almaPanel inbound Milter:

```bash
sudo bash installer/enable-spam.sh enable
sudo bash installer/enable-spam.sh status
```

The scanner listens only on `127.0.0.1:1783`; its Milter socket is private to
Postfix. It scans inbound port 25 only, removes sender-supplied
`X-AlmaPanel-Spam` headers, and adds `X-AlmaPanel-Spam: Yes` for messages that
SpamAssassin classifies as spam. SMTP is fail-open: a scanner outage delivers
unclassified mail rather than rejecting it. The feature never rejects or
deletes a message and does not change authenticated submission or DKIM signing.

Each account can choose Spam Filters in the dashboard to move trusted marked
messages to its local mailboxes' `Spam` folders. This generated rule runs before
custom filters and autoresponders. External forwarders do not pass through a
local mailbox and therefore cannot be filed into a folder. Threshold controls,
training, allow/block lists and greylisting remain outside this release. Disable
the integration with `sudo bash installer/enable-spam.sh disable`; installed
packages and existing Spam folders are retained.

## Autoresponders and filters

Autoresponders, Email Filters and Global Email Filters use the Dovecot Sieve
plugin (`dovecot-pigeonhole` on Amazon Linux, `dovecot-sieve` on Ubuntu).
Since alpha.17, `enable-mail.sh` installs it and records `"sieve": true` in
the mail profile when it loaded. If mail was set up with an earlier release,
re-run the same command with the same hostname, certificate and listener
option to add it:

```bash
sudo bash installer/enable-mail.sh mail.example.com FULLCHAIN PRIVKEY [--public|--loopback]
```

Mail keeps working without the plugin. Those three tools then explain that
the administrator must re-run the setup.

almaPanel writes one generated `.dovecot.sieve` script per mailbox from
validated rules; tenants never upload raw Sieve. Each script is compiled with
`sievec` before the settings are saved. Autoreplies go to each sender at most
once per chosen interval (1–30 days), and forwarding filters are limited to five
per mailbox and four redirects per message.

Track Delivery reads the last 72 hours of Postfix messages from the system
journal and shows only messages to or from the account's mail domains.
Email Deliverability checks MX, SPF and DMARC. For an active AlmaPanel DKIM
selector, it displays the public TXT value and compares it with what the server
resolver sees. A DNS match does not prove that an external receiver verified a
message; test that separately. The administrator still manages DKIM keys and
rotation. If DNS is hosted here, follow the report’s link to Zone Editor.

## Sign authenticated mail with DKIM

Install OpenDKIM and `dig`: `sudo dnf install opendkim bind-utils` on Amazon
Linux 2023, or `sudo apt install opendkim dnsutils` on Ubuntu 24.04. almaPanel
runs its own signer; it does not use the distribution's `opendkim.service` or
replace an existing Postfix Milter configuration. Loopback acceptance has
been run on Amazon Linux 2023.

For a domain already configured for Local mail, stage a key with a new
selector, such as `alma2026a`:

```bash
sudo bash installer/mail-dkim.sh generate example.com alma2026a
```

Publish the printed TXT name and value at your DNS provider. A 2048-bit
RSA key needs more than 255 characters; if necessary, split the value into
multiple strings **in one TXT record**. Inspect the public record before
activating. Activation proceeds only when the server resolver sees the
matching DKIM record, so allow time for DNS and negative caches to expire.

```bash
dig +short TXT alma2026a._domainkey.example.com
sudo bash installer/mail-dkim.sh activate example.com alma2026a
sudo bash installer/mail-dkim.sh status
```

`show DOMAIN SELECTOR` reprints the public TXT record. `status` shows the
configured active selector per domain. Send a message via port 587 to an
independent mailbox and check for `dkim=pass` for your domain and selector.
While any selector is active, messages submitted on port 587 must have a
single visible `From` address matching the authenticated mailbox; ordinary
display names are supported. A signer or policy service outage temporarily
defers submission. This does not sign port 25, forwards, or Sieve replies.

For rotation, generate and publish a fresh selector, then activate it. Keep
the old TXT record through your mail queue lifetime and relevant DNS TTLs
(for example, at least a week when using the default Postfix queue lifetime).
Reactivate the old selector during that overlap if you need to roll back.
Use `disable DOMAIN` to stop signing for a domain, including before moving
it to another mail provider. The last disable detaches both submission
filters. Keep `/etc/almapanel-dkim` in a separate encrypted administrative
backup; its `.pem` files are private signing keys and are not included in
the standard panel backup. Use `journalctl -u almapanel-dkim -u almapanel-dkim-guard`
to diagnose activation or submission problems.

## Use Email Accounts

1. Choose an active hosting account and add its domain under **Domains**.
   Account users and resellers need the DNS TXT ownership proof used for site TLS.
2. Open **Email Accounts** and enable local mail for the domain. Check the
   domain’s MX record before switching production DNS.
3. Create a mailbox with a unique password and a quota from 1 to 512 MiB.
   Use an address in an enabled domain to create a forwarder. The destination
   must be a lowercase email address. The panel validates managed alias chains.
4. In your mail app, sign in with the full email address and mailbox password.
   Set the incoming server to IMAP over TLS on port 993. Set the outgoing
   server to authenticated SMTP submission with STARTTLS on port 587.
5. Send to and receive from an independent test mailbox.

Use **Email Routing** to choose delivery per website domain. **Local** keeps the
domain in almaPanel's Postfix virtual-mail map and delivers to managed mailboxes.
**Remote** removes it from that map, so Postfix follows the domain's public MX
records. Archive every mailbox and remove every forwarder before switching a
domain to Remote; stored mailbox files are retained for restoration.

Port 25 rejects unauthenticated relaying. Authenticated submission checks
the envelope sender against the mailbox address. With DKIM enabled it also
checks the visible From address. Forwarders follow normal SMTP delivery and relay
connectivity requirements. External forwarding may fail DMARC at the
destination without a forwarding-aware mail policy.
Website applications should use authenticated SMTP submission. The system
`sendmail` entry point is restricted to root.

Disabling a mailbox prevents new authentication and delivery. Archiving
also discards the password hash. Restore sets a new password and uses the
same data directory. Existing IMAP sessions may remain open. Archived
addresses count towards the 20-mailbox hosting account limit and stay reserved
for restoration. If a domain is reassigned to a different hosting account,
its previous mail stays in the former account's storage directory. Re-enable
the domain before restoring a mailbox.

## Certificate renewal, storage and testing

Rerun the setup command with the current certificate chain and key and the
same hostname after renewal. Omitting the listener flag reuses the saved
mode. This updates the copies used by both services and restarts them.
Test renewal manually before adding a deploy hook.

Mailbox data live under `/var/vmail/<account>/<domain>/<local-part>/Maildir`.
The mail services use a dedicated OS identity shared between virtual
mailboxes. Authentication and delivery use the account-specific directory
registered by the root agent. Tenant web accounts have no direct access to
that directory. Website and panel snapshots do not contain Maildir data.
The root registry and the Dovecot passwd file contain password hashes.
Store backups of this state as credentials and verify mail recovery separately.

```bash
sudo journalctl -u postfix -u dovecot --since today
sudo postfix check
sudo postqueue -p
```

On a disposable Amazon Linux 2023 systemd VM, run
`sudo env ALMA_DISPOSABLE_VM=YES ALMA_TEST_MAIL=YES bash tests/installation/amazon_vm.sh`.
It uses a local certificate and loopback SMTP and IMAP to exercise delivery
and access checks. Public delivery, reboot and distro acceptance remain open.

See [AWS port 25 restrictions](https://repost.aws/knowledge-center/ec2-port-25-throttle).
