<?php
// Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
// almaPanel single sign-on for phpMyAdmin (auth_type = signon).
//
// The panel agent writes a one-time token file holding a per-account MariaDB
// login that can reach only that account's databases. This script reads the
// file once, deletes it, and hands the login to phpMyAdmin through the
// AlmaPanelSSO session. Tokens expire after 60 seconds.
declare(strict_types=1);

const TOKEN_DIR = '/etc/almapanel-phpmyadmin/sso';

header('Cache-Control: no-store');
header('Referrer-Policy: no-referrer');
header('X-Content-Type-Options: nosniff');

function stop(string $message, int $status = 403): never
{
    http_response_code($status);
    header('Content-Type: text/html; charset=utf-8');
    echo '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
        '<title>phpMyAdmin · almaPanel</title>',
        '<body style="font:16px/1.5 system-ui,sans-serif;max-width:36rem;margin:4rem auto;padding:0 1rem;color:#1a1b1c">',
        '<h1 style="font-weight:500">phpMyAdmin</h1><p>', htmlspecialchars($message, ENT_QUOTES), '</p>',
        '<p>Open phpMyAdmin again from the Databases page in almaPanel.</p></body></html>';
    exit;
}

function start_session(): void
{
    session_name('AlmaPanelSSO');
    session_set_cookie_params(['lifetime' => 0, 'path' => '/', 'secure' => true, 'httponly' => true, 'samesite' => 'Strict']);
    session_start();
}

if (isset($_GET['signed_out'])) {
    start_session();
    $_SESSION = [];
    session_destroy();
    stop('You have signed out of phpMyAdmin.', 200);
}

$token = $_GET['token'] ?? '';
if (!is_string($token) || preg_match('/^[a-f0-9]{64}$/', $token) !== 1) {
    stop('This sign-in link is not valid.');
}
$path = TOKEN_DIR . '/' . $token . '.json';
$raw = @file_get_contents($path);
@unlink($path);
if ($raw === false) {
    // A repeated load of a used link (a reload, or a retry after the browser's
    // certificate warning) goes on to phpMyAdmin when this browser already
    // holds a sign-in from it; the token itself still works only once.
    if (isset($_COOKIE['AlmaPanelSSO'])) {
        start_session();
        $signed = preg_match('/^ap_pma_[a-z][a-z0-9]{2,15}$/', (string)($_SESSION['PMA_single_signon_user'] ?? '')) === 1;
        session_write_close();
        if ($signed) {
            header('Location: index.php', true, 303);
            exit;
        }
    }
    stop('This sign-in link has already been used or has expired.');
}
$data = json_decode($raw, true);
if (!is_array($data) || !is_int($data['expires'] ?? null) || $data['expires'] < time()
    || preg_match('/^ap_pma_[a-z][a-z0-9]{2,15}$/', (string)($data['user'] ?? '')) !== 1
    || preg_match('/^[A-Za-z0-9_~-]{16,96}$/', (string)($data['password'] ?? '')) !== 1) {
    stop('This sign-in link has expired.');
}

start_session();
session_regenerate_id(true);
$_SESSION['PMA_single_signon_user'] = $data['user'];
$_SESSION['PMA_single_signon_password'] = $data['password'];
$_SESSION['PMA_single_signon_host'] = 'localhost';
session_write_close();
header('Location: index.php', true, 303);
