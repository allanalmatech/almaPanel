# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Loopback SMTP/IMAP DKIM acceptance on an empty managed mail host."""
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
import fcntl
import grp
import imaplib
import json
import os
from pathlib import Path
import secrets
import shutil
import smtplib
import ssl
import subprocess
import sys
import time
from unittest.mock import patch

import dkim

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from installer import mail_dkim as tool


def accept():
    assert os.geteuid() == 0 and os.environ.get('ALMA_EMPTY_MAIL_TEST') == 'YES'
    host = 'dkim-fixture.test'
    mailbox = 'test@' + host
    password = secrets.token_urlsafe(28)
    home = Path('/var/vmail/dkim-acceptance')
    maps = Path('/etc/postfix/almapanel')
    passwd = Path('/etc/dovecot/almapanel/passwd')
    paths = [maps / name for name in ('domains', 'aliases', 'recipients', 'senders')] + [passwd]
    assert not home.exists() and not tool.STATE.exists()
    profile = json.loads((tool.MAIL / 'profile.json').read_text())
    cert = tool.MAIL / 'fullchain.pem'
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=str(cert))
    context.check_hostname = False

    def refresh():
        tool.run('/usr/bin/systemctl', 'reload', 'dovecot.service', 'postfix.service')

    def verify_submission_defers():
        unit = 'almapanel-dkim-guard.service'
        tool.run('/usr/bin/systemctl', 'stop', unit)
        try:
            with smtplib.SMTP('127.0.0.1', 587, timeout=10) as smtp:
                try:
                    smtp.starttls(context=context)
                    smtp.login(mailbox, password)
                    smtp.sendmail(mailbox, [mailbox], f'From: {mailbox}\r\n\r\nTest\r\n')
                except smtplib.SMTPResponseException as exc:
                    assert 400 <= exc.smtp_code < 500, exc
                except smtplib.SMTPRecipientsRefused as exc:
                    assert 400 <= exc.recipients[mailbox][0] < 500, exc
                else:
                    raise AssertionError('Submission accepted mail while the From policy was down.')
        finally:
            tool.run('/usr/bin/systemctl', 'start', unit)
            tool.signer_ready(tool.GUARD)

    def send(selector, spoof_checks=False):
        msg = EmailMessage(policy=policy.SMTP)
        msg['From'] = f'"Test, DKIM" <{mailbox}>'
        msg['To'] = mailbox
        token = secrets.token_hex(8)
        msg['Subject'] = token
        msg.set_content('almaPanel DKIM test')
        with smtplib.SMTP('127.0.0.1', 587, timeout=10) as smtp:
            smtp.starttls(context=context)
            smtp.login(mailbox, password)
            if spoof_checks:
                for from_header in ('other@another.test', 'other@' + host,
                                    mailbox + ', other@another.test',
                                    mailbox + '\r\nFrom: other@another.test'):
                    bad = f'From: {from_header}\r\nTo: {mailbox}\r\n\r\nTest\r\n'
                    try:
                        smtp.sendmail(mailbox, [mailbox], bad)
                    except smtplib.SMTPDataError as exc:
                        assert exc.smtp_code >= 500, exc
                    else:
                        raise AssertionError('Submission accepted an invalid From header.')
            smtp.send_message(msg, from_addr=mailbox)
        with imaplib.IMAP4_SSL('127.0.0.1', ssl_context=context, timeout=10) as imap:
            imap.login(mailbox, password)
            for _ in range(30):
                imap.select('INBOX', readonly=True)
                _, found = imap.search(None, 'SUBJECT', token)
                if found[0]:
                    break
                time.sleep(0.25)
            else:
                raise AssertionError('Test message was not delivered.')
            _, data = imap.fetch(found[0], '(RFC822)')
            raw = data[0][1]
        signature = BytesParser(policy=policy.default).parsebytes(raw)['DKIM-Signature']
        if selector:
            assert f's={selector};' in str(signature), signature
            name = tool.identifiers(host, selector).encode() + b'.'
            record = tool.txt_record(tool.key_path(host, selector)).encode()
            assert dkim.verify(raw, dnsfunc=lambda query, **_: record if query == name else None)
        else:
            assert signature is None

    def restore():
        try:
            if tool.read_active():
                tool.main(['disable', host])
        finally:
            with (tool.MAIL / 'lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                for path, contents in original.items():
                    path.write_bytes(contents)
                refresh()
            if home.exists():
                shutil.rmtree(home)
            if tool.STATE.exists() and not tool.read_active():
                shutil.rmtree(tool.STATE)
                for unit in tool.UNITS:
                    (tool.UNIT_DIR / unit).unlink(missing_ok=True)
                tool.run('/usr/bin/systemctl', 'daemon-reload')

    assert not any((tool.UNIT_DIR / unit).exists() for unit in tool.UNITS)
    with (tool.MAIL / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = {path: path.read_bytes() for path in paths}
        assert not any(original.values()), 'Test requires entirely empty mail maps.'
        digest = subprocess.run(['/usr/bin/openssl', 'passwd', '-6', '-stdin'], input=password + '\n',
                                text=True, capture_output=True, check=True).stdout.strip()
        fixture = [f'{host} 1\n', '', f'{mailbox} 1\n', f'{mailbox} {mailbox}\n',
                   f"{mailbox}:{{SHA512-CRYPT}}{digest}:{profile['uid']}:{profile['gid']}::{home}/test::\n"]
        try:
            for path, content in zip(paths, fixture):
                path.write_text(content)
            refresh()
        except Exception:
            for path, contents in original.items():
                path.write_bytes(contents)
            refresh()
            raise
    try:
        real_run = tool.run
        for selector in ('first', 'second'):
            tool.main(['generate', host, selector])
            key = tool.key_path(host, selector)
            assert key.stat().st_mode & 0o777 == 0o640
            assert key.stat().st_gid == grp.getgrnam('opendkim').gr_gid
            record = tool.txt_record(key)

            def test_dns(*args, **kwargs):
                if args[0] == '/usr/bin/dig':
                    return f'"{record[:200]}" "{record[200:]}"'
                return real_run(*args, **kwargs)

            # Stub only public DNS at the staging gate: the remaining path is live.
            with patch.object(tool, 'run', side_effect=test_dns):
                tool.main(['activate', host, selector])
            if selector == 'first':
                verify_submission_defers()
                if os.environ.get('ALMA_TEST_MAIL_REFRESH') == 'YES':
                    subprocess.run(['bash', str(tool.ROOT / 'installer/enable-mail.sh'), profile['hostname'],
                                    str(cert), str(tool.MAIL / 'private.pem')], check=True)
                    tool.verify_postfix(True)
            send(selector, spoof_checks=selector == 'first')
        tool.main(['disable', host])
        send(None)
    finally:
        restore()
    print('DKIM acceptance passed: verified SMTP/IMAP signatures, From validation, outage deferral, rotation and disable.')


if __name__ == '__main__':
    accept()
