// Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
'use strict';

const filePath = (path, action, fields = {}) => api(path, {action, ...fields});

function boundAccount() {
    return accountPath('');
}

function activeView(epoch, base) {
    return routeEpoch === epoch && account?.id && accountPath('') === base;
}

function actionHandler(scope, selector, handler) {
    scope.querySelectorAll(selector).forEach(button => {
        button.onclick = async () => {
            button.disabled = true;
            try { await handler(button); }
            catch (error) { notice(error.message); }
            finally { button.disabled = false; }
        };
    });
}

function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function readLargeFile(path, action, name, options = {}) {
    let offset = 0;
    let revision = '';
    const chunks = [];
    const maxSize = options.maxBytes ?? (action === 'backup_read' ? 130 : 66) * 1024 * 1024;
    while (true) {
        if (options.active && !options.active()) throw Error('Transfer stopped.');
        const result = await filePath(path, action, {path: name, offset, revision});
        if (result.size > maxSize) throw Error('File exceeds the transfer or preview limit.');
        const chunk = Uint8Array.from(atob(result.content), char => char.charCodeAt(0));
        chunks.push(chunk);
        offset += chunk.length;
        revision = result.revision;
        options.progress?.(offset, result.size);
        if (result.done) {
            if (offset !== result.size) throw Error('Incomplete download.');
            break;
        }
        if (!chunk.length || offset > maxSize) throw Error('Download exceeds the size limit.');
    }
    return chunks;
}

async function backupsView(epoch) {
    const base = boundAccount();
    const path = base + 'files';
    const [backups, schedule] = await Promise.all([filePath(path, 'backups'), api(base + 'backup-schedule')]);
    if (!activeView(epoch, base)) return;
    view('Website backups', 'Create a private ZIP of public_html. Restore into a new folder to review before changing the live site.',
        '<section class="panel"><div class="toolbar"><button id="make-backup">Create website backup</button></div>' +
        table(['Archive', 'Size', 'Created', 'Actions'], backups.map((item, index) => [
            esc(item.name), esc((item.size / 1024).toFixed(1) + ' KiB'), esc(new Date(item.created * 1000).toLocaleString()),
            `<button class="subtle" data-backup-browse="${index}">Browse files</button>
             <button class="subtle" data-backup-download="${index}">Download</button>
             <button class="subtle" data-backup-restore="${index}">Restore into folder</button>
             <button class="subtle" data-backup-delete="${index}">Delete</button>`
        ])) + `</section><section id="backup-browser" class="panel" hidden></section>
        <section class="panel"><h2>Scheduled backups</h2><form id="backup-schedule">
        <label>Frequency<select name="interval_hours">
        <option value="0">Off</option><option value="24">Daily</option><option value="168">Weekly</option></select></label>
        ${field('retain', 'Keep this many scheduled backups', 'number', 'min="1" max="10" value="' + esc(schedule.retain) + '"')}
        <button type="submit">Save schedule</button></form>
        ${schedule.next_run ? `<p>Next check after ${esc(new Date(schedule.next_run * 1000).toLocaleString())}</p>` : ''}</section>`);
    const scope = $('#main');
    $('#backup-schedule').elements.interval_hours.value = schedule.interval_hours;
    form('#backup-schedule', async fields => {
        notice((await api(base + 'backup-schedule', {
            interval_hours: Number(fields.interval_hours), retain: Number(fields.retain)
        })).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler(scope, '#make-backup', async () => {
        const result = await filePath(path, 'backup_create');
        notice(result.message);
        if (activeView(epoch, base)) await route();
    });
    let sequence = 0;
    actionHandler(scope, '[data-backup-browse]', async button => {
        const name = backups[Number(button.dataset.backupBrowse)].name;
        const browser = $('#backup-browser');
        const selected = ++sequence;
        const stillOpen = () => activeView(epoch, base) && selected === sequence;
        browser.hidden = false;
        await browseBackup(path, name, browser, stillOpen);
    });
    actionHandler(scope, '[data-backup-download]', async button => {
        const name = backups[Number(button.dataset.backupDownload)].name;
        downloadBlob(new Blob(await readLargeFile(path, 'backup_read', name), {type: 'application/zip'}), name);
    });
    actionHandler(scope, '[data-backup-restore]', async button => {
        const name = backups[Number(button.dataset.backupRestore)].name;
        const destination = prompt('New restore folder relative to public_html', 'restored-site');
        if (destination) notice((await filePath(path, 'backup_restore', {path: name, destination})).message);
    });
    actionHandler(scope, '[data-backup-delete]', async button => {
        const name = backups[Number(button.dataset.backupDelete)].name;
        if (!await confirmed(`Permanently delete ${name}?`)) return;
        notice((await filePath(path, 'backup_delete', {path: name})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function browseBackup(path, name, panel, stillOpen) {
    panel.innerHTML = `<h2>Backup contents</h2><p><code>${esc(name)}</code></p>
        <form id="backup-search"><label>Find a file<input type="search" name="query" maxlength="120"></label>
        <button type="submit">Search</button></form>
        <button id="backup-verify" class="subtle" disabled>Verify archive</button>
        <p id="backup-status" role="status"></p><div id="backup-files"></div><div id="backup-destination"></div>`;
    const status = $('#backup-status');
    let revision = '';
    let query = '';
    let offset = 0;
    let generation = 0;
    async function load() {
        const request = ++generation;
        const verify = $('#backup-verify');
        const listing = $('#backup-files');
        const restore = $('#backup-destination');
        listing.innerHTML = '';
        restore.innerHTML = '';
        verify.disabled = true;
        status.textContent = 'Loading files…';
        let data;
        try {
            data = await filePath(path, 'backup_contents', {path: name, query, offset, revision});
        } catch (error) {
            if (stillOpen() && request === generation) status.textContent = error.message;
            return;
        }
        if (!stillOpen() || request !== generation) return;
        revision = data.revision;
        verify.disabled = false;
        const end = offset + data.entries.length;
        status.textContent = data.entries.length ? `Files ${offset + 1}–${end} of ${data.total}` : 'No matching files.';
        listing.innerHTML = table(['File', 'Size', 'Action'], data.entries.map((item, index) => [
            esc(item.path), esc((item.size / 1024).toFixed(1) + ' KiB'),
            `<button class="subtle" data-restore-member="${index}">Restore file</button>`
        ])) + `<div class="toolbar">
            ${offset ? '<button id="backup-first" class="subtle">First page</button>' : ''}
            ${data.next_offset === null ? '' : '<button id="backup-next" class="subtle">Next page</button>'}</div>`;
        actionHandler(listing, '#backup-first', async () => { offset = 0; await load(); });
        actionHandler(listing, '#backup-next', async () => { offset = data.next_offset; await load(); });
        actionHandler(listing, '[data-restore-member]', async button => {
            const item = data.entries[Number(button.dataset.restoreMember)];
            const label = item.path.split('/').at(-1);
            restore.innerHTML = `<form id="backup-file-restore"><h3>Restore ${esc(item.path)}</h3>
                ${field('destination', 'New path under public_html', 'text', 'maxlength="2048"')}
                <p>Choose an existing destination folder and an unused file name.</p>
                <button type="submit">Restore to path</button></form>`;
            const input = $('#backup-file-restore').elements.destination;
            input.value = 'restored-' + label;
            form('#backup-file-restore', async fields => {
                const result = await filePath(path, 'backup_restore_file', {
                    path: name, member: item.path, destination: fields.destination, revision
                });
                if (stillOpen() && request === generation) {
                    status.textContent = `Restored to ${result.path}.`;
                    restore.innerHTML = '';
                }
            });
            input.focus();
        });
    }
    form('#backup-search', async fields => { query = fields.query.trim(); offset = 0; await load(); });
    actionHandler(panel, '#backup-verify', async () => {
        const request = generation;
        status.textContent = 'Checking ZIP integrity…';
        try {
            const result = await filePath(path, 'backup_verify', {path: name, revision});
            if (stillOpen() && request === generation) {
                const noun = result.files === 1 ? 'file' : 'files';
                status.textContent = `${result.message} ${result.files} ${noun} checked.`;
            }
        } catch (error) {
            if (stillOpen() && request === generation) status.textContent = error.message;
        }
    });
    await load();
    if (stillOpen()) $('#backup-search').elements.query.focus();
}

async function offsiteBackupsView(epoch) {
    const backup = await api('/offsite-backups');
    if (routeEpoch !== epoch) return;
    view('Off-site backups', 'Back up website files, managed DNS zones and enrolled databases to the encrypted repository.',
        `<section class="panel"><h2>Latest snapshot</h2><p>${esc(backup.message)}</p>
        ${backup.updated_at ? `<p>Updated ${esc(new Date(backup.updated_at * 1000).toLocaleString())}</p>` : ''}
        ${backup.state === 'running' && backup.total > 0 ? `<progress aria-label="Backup items prepared"
            value="${esc(backup.completed)}" max="${esc(backup.total)}"></progress>` : ''}
        <button id="offsite-run" ${backup.state === 'running' ? 'disabled' : ''}>Run backup</button>
        <button id="offsite-refresh" class="subtle">Refresh status</button></section>`);
    actionHandler($('#main'), '#offsite-run', async () => {
        notice((await api('/offsite-backups', {})).message);
        if (routeEpoch === epoch) await route();
    });
    $('#offsite-refresh').onclick = route;
}

async function trashView(epoch) {
    const base = boundAccount();
    const path = base + 'files';
    const items = await filePath(path, 'trash_list');
    if (!activeView(epoch, base)) return;
    view('Trash', 'Restore files and folders to a free path, or permanently delete them.',
        '<section class="panel">' + table(['Original path', 'Actions'], items.map((item, index) => [
            esc(item.path), `<button class="subtle" data-trash-restore="${index}">Restore</button>
             <button class="subtle" data-trash-delete="${index}">Delete permanently</button>`
        ])) + '</section>');
    const scope = $('#main');
    actionHandler(scope, '[data-trash-restore]', async button => {
        const item = items[Number(button.dataset.trashRestore)];
        chooseFileTarget(path, 'Restore from Trash', parentFilePath(item.path), leafFileName(item.path),
            'Restore entry', async destination => {
                notice((await filePath(path, 'trash_restore', {id: item.id, destination})).message);
                if (activeView(epoch, base)) await route();
            });
    });
    actionHandler(scope, '[data-trash-delete]', async button => {
        const item = items[Number(button.dataset.trashDelete)];
        if (!await confirmed(`Permanently delete ${item.path}?`)) return;
        notice((await filePath(path, 'trash_purge', {id: item.id})).message);
        if (activeView(epoch, base)) await route();
    });
}

// Databases follow the familiar hosting-panel model: databases and users are separate,
// both carry the account prefix, and users are added to databases with privileges.
const DB_ALLOWED = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_~-';

function generatePassword(length = 24) {
    const values = crypto.getRandomValues(new Uint32Array(length));
    return Array.from(values, value => DB_ALLOWED[value % DB_ALLOWED.length]).join('');
}

function passwordStrength(value) {
    if (!value) return {score: 0, label: 'Leave empty to generate a password'};
    if (value.length < 16 || /[^A-Za-z0-9_~-]/.test(value)) return {score: 0, label: 'Use 16–96 letters, numbers, _ ~ or -'};
    const classes = [/[a-z]/, /[A-Z]/, /[0-9]/, /[_~-]/].filter(pattern => pattern.test(value)).length;
    const score = Math.min(100, value.length * 3 + classes * 10);
    return {score, label: score >= 90 ? 'Very strong' : score >= 70 ? 'Strong' : 'Fair'};
}

function passwordFields(prefix) {
    return `<div class="compact"><label>Password<input name="password" type="text" autocomplete="off" maxlength="96" id="${prefix}-password"></label>
        <label>Password (again)<input name="password_again" type="text" autocomplete="off" maxlength="96"></label></div>
        <div class="toolbar"><button type="button" class="subtle" id="${prefix}-generate">Password generator</button>
        <progress max="100" value="0" id="${prefix}-strength" aria-label="Password strength"></progress><small id="${prefix}-strength-label">Leave empty to generate a password</small></div>`;
}

function bindPassword(prefix) {
    const input = $(`#${prefix}-password`);
    const again = input.form.elements.password_again;
    const update = () => {
        const result = passwordStrength(input.value);
        $(`#${prefix}-strength`).value = result.score;
        $(`#${prefix}-strength-label`).textContent = result.label;
    };
    input.oninput = update;
    $(`#${prefix}-generate`).onclick = () => { input.value = again.value = generatePassword(); update(); };
}

function checkedPassword(fields) {
    if (fields.password !== fields.password_again) throw Error('The passwords do not match.');
    return fields.password;
}

function showSecret(container, title, rows, secret) {
    container.hidden = false;
    container.innerHTML = `<h2>${esc(title)}</h2>` + rows.map(([key, value]) => `<p><strong>${esc(key)}</strong> <code>${esc(value)}</code></p>`).join('') +
        '<label>Password<input readonly id="database-secret" autocomplete="off"></label><p class="muted"><small>The password is shown once. Store it now.</small></p>' +
        '<button id="database-done" class="subtle">Done</button>';
    $('#database-secret').value = secret;
    $('#database-done').onclick = route;
}

function privilegeEditor(data, user, item) {
    const current = (item.users.find(entry => entry.user === user) || {}).privileges || [];
    const all = current.includes('ALL PRIVILEGES');
    const boxes = item.engine === 'mariadb' ? data.privileges.map(name =>
        `<label class="file-check"><input type="checkbox" name="privilege" value="${esc(name)}"${all || current.includes(name) ? ' checked' : ''}> ${esc(name)}</label>`).join('') : '';
    return `<section class="panel" id="privilege-panel"><h2>Manage user privileges</h2>
        <p>User <code>${esc(user)}</code> · Database <code>${esc(item.database)}</code></p>
        <form id="privilege-form"><label class="file-check"><input type="checkbox" name="all"${all || !current.length ? ' checked' : ''}${item.engine === 'postgresql' ? ' disabled' : ''}> <strong>ALL PRIVILEGES</strong></label>
        ${item.engine === 'mariadb' ? `<div class="privilege-grid">${boxes}</div>` : '<p class="note">PostgreSQL users are added with ALL PRIVILEGES.</p>'}
        <div class="toolbar"><button type="submit">Make changes</button><button type="button" class="subtle" id="privilege-cancel">Cancel</button></div></form></section>`;
}

// Open phpMyAdmin signed in as this account. The tab opens synchronously so that
// popup blockers allow it, then moves to the one-time sign-in link.
async function openPhpMyAdmin(base) {
    const tab = window.open('about:blank', '_blank');
    try {
        const result = await api(base + 'databases', {action: 'phpmyadmin'});
        const url = `https://${location.hostname}:${result.port}${result.path}`;
        if (tab) { tab.opener = null; tab.location.replace(url); } else location.assign(url);
    } catch (error) {
        if (tab) tab.close();
        throw error;
    }
}

async function phpMyAdminView(epoch) {
    const base = boundAccount();
    const data = await api(base + 'databases');
    if (!activeView(epoch, base)) return;
    view('phpMyAdmin', 'Browse tables, run SQL queries, and import or export your MariaDB databases in phpMyAdmin.',
        '<section class="panel">' + (data.phpmyadmin
            ? `<p>phpMyAdmin opens in a new tab, already signed in. It shows only this account’s MariaDB databases
                (${data.databases.filter(item => item.engine === 'mariadb').length} now). Create databases and users under <a href="#databases">Databases</a>.</p>
               <button id="open-phpmyadmin">Open phpMyAdmin</button>
               <p class="note">Each time you open phpMyAdmin from here, it gets a new sign-in. Sessions end after 30 minutes without activity.</p>`
            : '<p>phpMyAdmin is not installed on this server yet. Ask the server administrator to run <code>installer/enable-phpmyadmin.sh</code>.</p>') + '</section>');
    if (data.phpmyadmin) actionHandler($('#main'), '#open-phpmyadmin', async () => openPhpMyAdmin(base));
}

async function databaseView(epoch) {
    const base = boundAccount();
    const path = base + 'databases';
    const data = await api(path);
    if (!activeView(epoch, base)) return;
    const multiple = data.engines.length > 1;
    const engineSelect = multiple ? `<label>Engine<select name="engine">${data.engines.map(engine =>
        `<option value="${esc(engine)}">${engine === 'mariadb' ? 'MariaDB' : 'PostgreSQL'}</option>`).join('')}</select></label>`
        : `<input type="hidden" name="engine" value="${esc(data.engines[0] || '')}">`;
    const prefix = `<span class="input-prefix"><code>${esc(data.prefix)}</code>`;
    const dbOptions = data.databases.map(item => `<option value="${esc(item.label)}">${esc(item.database)}</option>`).join('');
    const userOptions = data.users.map(item => `<option value="${esc(item.user)}">${esc(item.user)}${multiple ? ` (${item.engine})` : ''}</option>`).join('');
    const engineName = engine => engine === 'mariadb' ? 'MariaDB' : 'PostgreSQL';
    if (!data.engines.length) {
        view('Databases', 'Create databases and database users, and choose which users can use each database.',
            '<section class="panel"><p>No databases yet.</p><p>A server administrator needs to enable a database engine with <code>installer/enable-databases.sh</code>.</p></section>');
        return;
    }
    view('Databases', 'Create databases and database users, and choose which users can use each database.',
        `<div class="toolbar database-tools">${data.phpmyadmin ? '<button class="subtle" id="db-phpmyadmin">phpMyAdmin</button>'
            : '<a class="button-link subtle" href="#phpmyadmin">phpMyAdmin</a>'}
            <a class="button-link subtle" href="#database-wizard">Database Wizard</a></div>` +
        `<section class="panel"><form id="database-form"><h2>Create new database</h2>
            <label>New database${prefix}<input name="label" required maxlength="40" pattern="[a-z0-9][a-z0-9_]{0,39}" autocomplete="off"></span></label>
            ${engineSelect}<p class="muted">${data.databases.length} of ${data.limit} databases.</p>
            <button type="submit">Create database</button></form>
            <div id="database-credential" role="status" hidden></div></section>` +
        (data.databases.some(item => item.engine === 'mariadb') ? `<section class="panel"><h2>Modify databases</h2>
            <div class="compact"><form id="check-form"><label>Check database<select name="label">${data.databases.filter(item => item.engine === 'mariadb').map(item =>
                `<option value="${esc(item.label)}">${esc(item.database)}</option>`).join('')}</select></label><button type="submit" class="subtle">Check database</button></form>
            <form id="repair-form"><label>Repair database<select name="label">${data.databases.filter(item => item.engine === 'mariadb').map(item =>
                `<option value="${esc(item.label)}">${esc(item.database)}</option>`).join('')}</select></label><button type="submit" class="subtle">Repair database</button></form></div>
            <div id="maintenance-result"></div></section>` : '') +
        `<section class="panel"><h2>Current databases</h2>` +
        table(['Database', 'Engine', 'Size', 'Privileged users', 'Actions'], data.databases.map((item, index) => [
            `<code>${esc(item.database)}</code>${item.legacy ? ' <span class="badge">Older database</span>' : ''}`, esc(engineName(item.engine)),
            item.bytes == null ? '—' : esc(fileSize(item.bytes)),
            item.users.length ? item.users.map(entry => `<div class="privileged"><code>${esc(entry.user)}</code>
                <small>${esc(entry.privileges.join(', '))}</small>
                <button class="subtle" data-edit-grant="${index}" data-user="${esc(entry.user)}">Privileges</button>
                <button class="subtle" data-revoke="${index}" data-user="${esc(entry.user)}" aria-label="Remove ${esc(entry.user)} from ${esc(item.database)}">Remove</button></div>`).join('')
                : '<small>No users yet</small>',
            `<button class="subtle" data-db-rename="${index}">Rename</button>
             <button class="subtle" data-db-transfer="${index}">Import / Export</button>
             <button class="subtle" data-db-drop="${index}">Delete</button>`])) +
        '<div id="database-transfer"></div></section>' +
        `<section class="panel"><form id="user-form"><h2>Add new user</h2>
            <label>Username${prefix}<input name="username" required maxlength="15" pattern="[a-z0-9][a-z0-9_]{0,14}" autocomplete="off"></span></label>
            ${engineSelect}${passwordFields('new-user')}
            <p class="muted">${data.users.length} of ${data.user_limit} users.</p><button type="submit">Create user</button></form>
            <div id="user-credential" role="status" hidden></div></section>` +
        (data.users.length && data.databases.length ? `<section class="panel"><form id="grant-form"><h2>Add user to database</h2>
            <div class="compact"><label>User<select name="user">${userOptions}</select></label>
            <label>Database<select name="label">${dbOptions}</select></label></div><button type="submit">Add</button></form></section>` : '') +
        '<div id="privilege-slot"></div>' +
        `<section class="panel"><h2>Current users</h2>` + table(['User', 'Engine', 'Databases', 'Actions'], data.users.map((item, index) => [
            `<code>${esc(item.user)}</code>${item.legacy ? ' <span class="badge">Older login</span>' : ''}`, esc(engineName(item.engine)),
            item.databases.length ? item.databases.map(slug => `<code>${esc((data.databases.find(db => db.label === slug) || {}).database || slug)}</code>`).join('<br>') : '—',
            `<button class="subtle" data-user-password="${index}">Change password</button>
             <button class="subtle" data-user-rename="${index}">Rename</button>
             <button class="subtle" data-user-drop="${index}">Delete</button>`])) +
        `<div id="user-action"></div><p class="note">Connect from apps on this server with host <code>localhost</code> for MariaDB or
            <code>127.0.0.1</code> port 5432 for PostgreSQL, the database name and a user that has privileges on it.</p></section>`);
    const scope = $('#main');
    const send = async body => {
        const result = await api(path, body);
        notice(result.message);
        if (activeView(epoch, base)) await route();
        return result;
    };
    bindPassword('new-user');
    if (data.phpmyadmin) actionHandler(scope, '#db-phpmyadmin', async () => openPhpMyAdmin(base));
    form('#database-form', async fields => send({action: 'create', label: fields.label, engine: fields.engine}));
    form('#user-form', async (fields, element) => {
        const password = checkedPassword(fields);
        const result = await api(path, {action: 'user_create', username: fields.username, engine: fields.engine, password});
        element.reset();
        notice(result.message);
        showSecret($('#user-credential'), 'Save this user’s password', [['User', result.user]], result.password);
    });
    for (const kind of ['check', 'repair']) {
        if (!$(`#${kind}-form`)) continue;
        form(`#${kind}-form`, async fields => {
            const result = await api(path, {action: kind, label: fields.label});
            notice(result.message);
            $('#maintenance-result').innerHTML = table(['Table', 'Result', 'Message'], result.results.map(row =>
                [esc(row.table), esc(row.type), esc(row.message)]));
        });
    }
    const openPrivileges = (user, label) => {
        const item = data.databases.find(entry => entry.label === label);
        const userItem = data.users.find(entry => entry.user === user);
        if (!item || !userItem) return;
        if (userItem.engine !== item.engine) throw Error('Choose a user and a database of the same engine.');
        if (item.engine === 'postgresql' && !data.postgresql_shared && user !== item.database)
            throw Error('Ask the server administrator to re-run installer/enable-databases.sh postgresql to allow several users per database.');
        $('#privilege-slot').innerHTML = privilegeEditor(data, user, item);
        const editor = $('#privilege-form');
        const all = editor.elements.all;
        const boxes = [...editor.querySelectorAll('[name=privilege]')];
        all.onchange = () => boxes.forEach(box => { box.checked = all.checked; });
        boxes.forEach(box => box.onchange = () => { all.checked = boxes.every(entry => entry.checked); });
        $('#privilege-cancel').onclick = () => { $('#privilege-slot').innerHTML = ''; };
        form('#privilege-form', async () => {
            const chosen = boxes.filter(box => box.checked).map(box => box.value);
            if (item.engine === 'mariadb' && !all.checked && !chosen.length) throw Error('Choose at least one privilege.');
            await send({action: 'grant', label, user, privileges: all.checked || item.engine === 'postgresql' ? ['ALL PRIVILEGES'] : chosen});
        });
        $('#privilege-panel').scrollIntoView({block: 'nearest'});
    };
    if ($('#grant-form')) form('#grant-form', async fields => openPrivileges(fields.user, fields.label));
    actionHandler(scope, '[data-edit-grant]', async button =>
        openPrivileges(button.dataset.user, data.databases[Number(button.dataset.editGrant)].label));
    actionHandler(scope, '[data-revoke]', async button => {
        const item = data.databases[Number(button.dataset.revoke)];
        if (!await confirmed(`Remove ${button.dataset.user} from ${item.database}? Apps using this user lose access.`)) return;
        await send({action: 'revoke', label: item.label, user: button.dataset.user});
    });
    actionHandler(scope, '[data-db-rename]', async button => {
        const item = data.databases[Number(button.dataset.dbRename)];
        const next = prompt(`New name for ${item.database} (after ${data.prefix}). Apps must be updated to the new name.`, item.legacy ? '' : item.label);
        if (!next || next === item.label) return;
        await send({action: 'rename', label: item.label, new_label: next.trim()});
    });
    actionHandler(scope, '[data-db-drop]', async button => {
        const item = data.databases[Number(button.dataset.dbDrop)];
        const confirmation = prompt(`Type ${item.database} to delete the database and all its data permanently. Its users are kept.`);
        if (confirmation !== item.database) return;
        await send({action: 'delete', label: item.label, confirm: confirmation});
    });
    actionHandler(scope, '[data-user-password]', async button => {
        const item = data.users[Number(button.dataset.userPassword)];
        $('#user-action').innerHTML = `<form id="user-password-form"><h2>Change password for ${esc(item.user)}</h2>${passwordFields('change')}
            <div class="toolbar"><button type="submit">Change password</button><button type="button" class="subtle" id="change-cancel">Cancel</button></div></form>
            <div id="change-credential" hidden></div>`;
        bindPassword('change');
        $('#change-cancel').onclick = () => { $('#user-action').innerHTML = ''; };
        form('#user-password-form', async fields => {
            const result = await api(path, {action: 'user_password', user: item.user, password: checkedPassword(fields)});
            notice(result.message);
            $('#user-password-form').remove();
            showSecret($('#change-credential'), 'Save the new password', [['User', item.user]], result.password);
        });
        $('#change-password').focus();
    });
    actionHandler(scope, '[data-user-rename]', async button => {
        const item = data.users[Number(button.dataset.userRename)];
        const current = item.user.startsWith(data.prefix) ? item.user.slice(data.prefix.length) : '';
        const next = prompt(`New name for ${item.user} (after ${data.prefix}). Apps must use the new name.`, current);
        if (!next || next === current) return;
        await send({action: 'user_rename', user: item.user, new_username: next.trim()});
    });
    actionHandler(scope, '[data-user-drop]', async button => {
        const item = data.users[Number(button.dataset.userDrop)];
        const confirmation = prompt(`Type ${item.user} to delete this database user. Apps using it lose access.`);
        if (confirmation !== item.user) return;
        await send({action: 'user_delete', user: item.user, confirm: confirmation});
    });
    actionHandler(scope, '[data-db-transfer]', async button => {
        const item = data.databases[Number(button.dataset.dbTransfer)];
        const container = $('#database-transfer');
        const extension = item.engine === 'mariadb' ? '.sql' : '.pgdump';
        if (!item.users.length) throw Error('Add a user to this database first.');
        container.innerHTML = `<h2>Transfer ${esc(item.database)}</h2><form id="sql-transfer">
            <label>Database user<select name="username">${item.users.map(entry => `<option>${esc(entry.user)}</option>`).join('')}</select></label>
            ${field('password', 'That user’s password', 'password', 'autocomplete="off"')}
            <label>Import file (up to 1 MiB)<input type="file" name="dump" accept="${extension}"></label>
            <button type="submit">Download export</button><button type="button" id="sql-import" class="subtle">Import into database</button></form>`;
        const editor = $('#sql-transfer');
        form('#sql-transfer', async fields => {
            const result = await api(path, {action: 'export', label: item.label, username: fields.username, password: fields.password});
            editor.elements.password.value = '';
            const chunks = [];
            let offset = 0;
            let revision = '';
            try {
                while (true) {
                    const chunk = await api(path, {action: 'download', file: result.file, offset, revision});
                    const bytes = Uint8Array.from(atob(chunk.content), char => char.charCodeAt(0));
                    chunks.push(bytes);
                    offset += bytes.length;
                    revision = chunk.revision;
                    if (chunk.done) break;
                    if (!bytes.length || offset > 64 * 1024 * 1024) throw Error('Export exceeded the download limit.');
                }
                downloadBlob(new Blob(chunks), item.database + extension);
            } finally {
                await api(path, {action: 'export_delete', file: result.file});
            }
        });
        actionHandler(container, '#sql-import', async () => {
            const file = editor.elements.dump.files[0];
            if (!file || file.size > 1048576) throw Error('Choose a dump of up to 1 MiB.');
            const confirm = prompt(`Import statements into ${item.database}. Type the database name to confirm.`);
            if (confirm !== item.database) return;
            const password = editor.elements.password.value;
            if (!password) throw Error('Supply the user’s password.');
            editor.elements.password.value = '';
            const content = bytesToBase64(new Uint8Array(await file.arrayBuffer()));
            notice((await api(path, {action: 'import', label: item.label, username: editor.elements.username.value,
                password, confirm: item.label, content})).message);
        });
        editor.elements.password.focus();
    });
}

// Database Wizard: create a database, create a user, choose privileges, done.
async function databaseWizardView(epoch) {
    const base = boundAccount();
    const path = base + 'databases';
    const data = await api(path);
    if (!activeView(epoch, base)) return;
    const title = 'Database Wizard', description = 'Create a database, a user for it, and the user’s privileges in three steps.';
    if (!data.engines.length) {
        view(title, description, '<section class="panel"><p>A server administrator needs to enable a database engine with <code>installer/enable-databases.sh</code>.</p></section>');
        return;
    }
    const state = {};
    const prefix = `<span class="input-prefix"><code>${esc(data.prefix)}</code>`;
    const steps = ['Create a database', 'Create a database user', 'Add user to the database', 'Done'];
    const frame = (step, body) => view(title, description, `<ol class="wizard-steps">${steps.map((name, index) =>
        `<li${index === step ? ' aria-current="step"' : ''}${index < step ? ' class="done"' : ''}>${esc(name)}</li>`).join('')}</ol>
        <section class="panel">${body}</section>`);
    const stepOne = () => {
        frame(0, `<form id="wizard-db"><h2>Step 1: Create a database</h2>
            <label>New database${prefix}<input name="label" required maxlength="40" pattern="[a-z0-9][a-z0-9_]{0,39}" autocomplete="off"></span></label>
            ${data.engines.length > 1 ? `<label>Engine<select name="engine">${data.engines.map(engine =>
                `<option value="${esc(engine)}">${engine === 'mariadb' ? 'MariaDB' : 'PostgreSQL'}</option>`).join('')}</select></label>`
                : `<input type="hidden" name="engine" value="${esc(data.engines[0])}">`}
            <button type="submit">Next step</button></form>`);
        form('#wizard-db', async fields => {
            const result = await api(path, {action: 'create', label: fields.label, engine: fields.engine});
            Object.assign(state, {label: fields.label, engine: fields.engine, database: result.database});
            stepTwo();
        });
    };
    const stepTwo = () => {
        frame(1, `<form id="wizard-user"><h2>Step 2: Create a database user</h2><p>Database <code>${esc(state.database)}</code> was created.</p>
            <label>Username${prefix}<input name="username" required maxlength="15" pattern="[a-z0-9][a-z0-9_]{0,14}" autocomplete="off"></span></label>
            ${passwordFields('wizard')}<button type="submit">Create user</button></form>`);
        bindPassword('wizard');
        form('#wizard-user', async fields => {
            const result = await api(path, {action: 'user_create', username: fields.username, engine: state.engine, password: checkedPassword(fields)});
            Object.assign(state, {user: result.user, password: result.password});
            stepThree();
        });
    };
    const stepThree = () => {
        const fresh = {...data, users: [{user: state.user, engine: state.engine, databases: []}]};
        frame(2, `<h2>Step 3: Add user to the database</h2>` + privilegeEditor(fresh, state.user,
            {database: state.database, engine: state.engine, users: []}).replace('Manage user privileges', 'Privileges'));
        const editor = $('#privilege-form');
        const all = editor.elements.all;
        const boxes = [...editor.querySelectorAll('[name=privilege]')];
        all.onchange = () => boxes.forEach(box => { box.checked = all.checked; });
        boxes.forEach(box => box.onchange = () => { all.checked = boxes.every(entry => entry.checked); });
        $('#privilege-cancel').textContent = 'Skip for now';
        $('#privilege-cancel').onclick = finish;
        form('#privilege-form', async () => {
            const chosen = boxes.filter(box => box.checked).map(box => box.value);
            if (state.engine === 'mariadb' && !all.checked && !chosen.length) throw Error('Choose at least one privilege.');
            await api(path, {action: 'grant', label: state.label, user: state.user,
                privileges: all.checked || state.engine === 'postgresql' ? ['ALL PRIVILEGES'] : chosen});
            finish();
        });
    };
    const finish = () => {
        frame(3, `<h2>Step 4: Complete</h2><p>Use these details in your application.</p>
            <p><strong>Database</strong> <code>${esc(state.database)}</code></p><p><strong>User</strong> <code>${esc(state.user)}</code></p>
            <p><strong>Host</strong> <code>${state.engine === 'mariadb' ? 'localhost' : '127.0.0.1:5432'}</code></p>
            <label>Password<input readonly id="wizard-secret" autocomplete="off"></label><p class="muted"><small>The password is shown once. Store it now.</small></p>
            <div class="toolbar"><a class="button-link" href="#databases">Go to Databases</a><button class="subtle" id="wizard-again">Create another database</button></div>`);
        $('#wizard-secret').value = state.password;
        $('#wizard-again').onclick = () => { for (const key of Object.keys(state)) delete state[key]; stepOne(); };
    };
    stepOne();
}

async function domainsView(epoch) {
    const base = boundAccount();
    const [inventory, managed] = await Promise.all([api(base + 'domains'), api(base + 'tls')]);
    if (!activeView(epoch, base)) return;
    const sites = new Map(managed.sites.map(item => [item.name, item]));
    const rows = inventory.map((item, index) => {
        const site = sites.get(item.name);
        const kind = site?.kind || 'site';
        const canEdit = item.state === 'active' && site;
        const target = kind === 'site' ? 'public_html' + (site?.root ? '/' + site.root : '') : site?.target;
        return [esc(item.name) + (item.name === managed.primary ? ' · Primary' : ''), esc(item.state) + (item.dns_verified ? ' · DNS verified' : ''),
            esc(target || '—'), (canEdit ? `<button class="subtle" data-site-edit="${index}">Edit</button>
                ${kind === 'site' && managed.primary !== item.name ? `<button class="subtle" data-site-primary="${index}">Set primary</button>` : ''}` : '') +
                (['active', 'failed'].includes(item.state) ? `<button class="subtle" data-site-remove="${index}">Remove</button>` : '')];
    });
    view('Domains', 'Create a website, alias, or redirect. Create a document root folder in File Manager first.',
        '<section class="panel">' + table(['Domain', 'State', 'Document root or target', 'Actions'], rows) +
        `<form id="site-form"><h2 id="site-form-title">Add domain</h2>
        ${field('domain', 'Domain name')}
        <label>Type<select name="kind"><option value="site">Website</option><option value="alias">Alias to this account’s website</option><option value="redirect">Redirect</option></select></label>
        <label id="site-root">Document root inside public_html<input name="root" placeholder="Leave blank for public_html"></label>
        <label id="site-target" hidden>Target hostname or redirect URL<input name="target"></label>
        <button type="submit">Save domain</button><button type="button" id="new-site" class="subtle">Add another domain</button>
        <div class="toolbar"><button id="domain-challenge" type="button" class="subtle">Get DNS verification record</button>
        <button id="domain-verify" type="button" class="subtle">Verify DNS</button></div><div id="domain-proof" role="status"></div>
        </form></section>`);
    const scope = $('#main');
    const editor = $('#site-form');
    const fields = editor.elements;
    const showFields = () => {
        $('#site-root').hidden = fields.kind.value !== 'site';
        $('#site-target').hidden = fields.kind.value === 'site';
        fields.target.required = fields.kind.value !== 'site';
    };
    fields.kind.onchange = showFields;
    $('#new-site').onclick = () => {
        editor.reset();
        fields.domain.readOnly = false;
        $('#site-form-title').textContent = 'Add domain';
        showFields();
        fields.domain.focus();
    };
    actionHandler(scope, '#domain-challenge', async () => {
        const proof = await api(base + 'domains', {action: 'challenge', domain: fields.domain.value});
        if (!activeView(epoch, base)) return;
        const box = $('#domain-proof');
        box.textContent = `Add TXT record ${proof.name} with value ${proof.value}. Then click Verify DNS.`;
    });
    actionHandler(scope, '#domain-verify', async () => {
        const result = await api(base + 'domains', {action: 'verify', domain: fields.domain.value});
        if (activeView(epoch, base)) $('#domain-proof').textContent = result.message;
    });
    actionHandler(scope, '[data-site-edit]', async button => {
        const item = inventory[Number(button.dataset.siteEdit)];
        const site = sites.get(item.name);
        fields.domain.value = item.name;
        fields.domain.readOnly = true;
        fields.kind.value = site.kind || 'site';
        fields.root.value = site.root || '';
        fields.target.value = site.target || '';
        $('#site-form-title').textContent = 'Edit ' + item.name;
        showFields();
        fields.kind.focus();
    });
    form('#site-form', async body => {
        await api(base + 'domains', {action: fields.domain.readOnly ? 'edit' : 'create', ...body});
        if (activeView(epoch, base)) location.hash = 'jobs';
    });
    actionHandler(scope, '[data-site-primary]', async button => {
        await api(base + 'domains', {action: 'primary', domain: inventory[Number(button.dataset.sitePrimary)].name});
        if (activeView(epoch, base)) location.hash = 'jobs';
    });
    actionHandler(scope, '[data-site-remove]', async button => {
        const domain = inventory[Number(button.dataset.siteRemove)].name;
        const confirm = prompt(`Type ${domain} to remove its website configuration. Files remain in File Manager.`);
        if (confirm !== domain) return;
        await api(base + 'domains', {action: 'remove', domain, confirm});
        if (activeView(epoch, base)) location.hash = 'jobs';
    });
}

async function tlsView(epoch) {
    const base = boundAccount();
    const path = base + 'tls';
    const data = await api(path);
    if (!activeView(epoch, base)) return;
    const options = data.sites.map(item => `<option>${esc(item.name)}</option>`).join('');
    const status = data.sites.map((item, index) => [
        esc(item.name), esc(item.certificate.state),
        esc(item.certificate.days_remaining === undefined ? '—' : item.certificate.days_remaining),
        item.tls ? `<button class="subtle" data-https="${index}">${item.force_https ? 'Disable' : 'Enable'} HTTPS redirect</button>` : '—'
    ]);
    view('SSL/TLS', 'Manage public website certificates. HTTP validation needs a reachable domain pointing at this server.',
        '<section class="panel">' + table(['Domain', 'Certificate', 'Days left', 'Redirect'], status) +
        (!options ? '<p>Create a domain first.</p>' :
            (data.acme_available ? `<form id="acme-form"><h2>Issue a Let’s Encrypt certificate</h2>
              <label>Domain<select name="domain">${options}</select></label>${field('email', 'Contact email', 'email')}
              <label><input name="agree" type="checkbox" required>I agree to the Let’s Encrypt Subscriber Agreement.</label>
              <p><a href="https://letsencrypt.org/repository/" target="_blank" rel="noopener">Subscriber Agreement</a></p>
              <button type="submit">Queue issuance</button></form>`
                : '<p>Install Certbot on the server to enable Let’s Encrypt issuance.</p>') +
            `<form id="custom-tls"><h2>Install a certificate</h2><label>Domain<select name="domain">${options}</select></label>
            <label>PEM certificate chain<textarea name="certificate" maxlength="60000" required></textarea></label>
            <label>Unencrypted PEM private key<textarea name="key" maxlength="12000" required autocomplete="off" spellcheck="false"></textarea></label>
            <button type="submit">Install certificate</button></form>`) + '</section>');
    if ($('#acme-form')) form('#acme-form', async fields => {
        await api(path, {action: 'issue', domain: fields.domain, email: fields.email, agree: fields.agree === 'on'});
        if (activeView(epoch, base)) location.hash = 'jobs';
    });
    if ($('#custom-tls')) form('#custom-tls', async fields => {
        notice((await api(path, {action: 'upload', ...fields})).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler($('#main'), '[data-https]', async button => {
        const item = data.sites[Number(button.dataset.https)];
        notice((await api(path, {action: 'redirect', domain: item.name, enabled: !item.force_https})).message);
        if (activeView(epoch, base)) await route();
    });
}

const recordTypes = ['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'SRV', 'CAA'];

async function dnsView(epoch, wantedDomain) {
    const base = boundAccount();
    const admin = me.role === 'admin';
    const domains = (await api(base + 'domains')).filter(item => item.state === 'active' && (admin || item.dns_verified));
    if (!activeView(epoch, base)) return;
    view('Zone Editor', 'Manage authoritative forward DNS for hosted domains.',
        '<section class="panel">' + (domains.length ?
            `<label>Domain<select id="zone-domain">${domains.map(item => `<option>${esc(item.name)}</option>`).join('')}</select></label><div id="zone-content"></div>`
            : `<p>${admin ? 'Create a domain first.' : 'Add and verify a domain before editing its DNS records.'}</p>`) + '</section>');
    if (!domains.length) return;
    const select = $('#zone-domain');
    if (domains.some(item => item.name === wantedDomain)) select.value = wantedDomain;
    let request = 0;
    async function load() {
        const sequence = ++request;
        const host = select.value;
        const path = base + 'dns';
        const content = $('#zone-content');
        content.textContent = 'Loading DNS records…';
        const value = await api(path + '?domain=' + encodeURIComponent(host));
        if (!activeView(epoch, base) || sequence !== request) return;
        if (!value.available) {
            content.textContent = 'Managed DNS must first be enabled on the server.';
            return;
        }
        let records = value.records;
        const editable = value.editable !== false;
        const protectedNames = new Set((value.protected_names || []).filter(name => records.some(row => row.name === name)));
        function render() {
            content.innerHTML = `<p>Nameservers ${esc(value.nameservers.join(', '))}</p>
                <p class="muted">Record names are relative to this zone. Use @ for the domain itself. Changes take effect publicly only when this zone is delegated to these nameservers.</p>` +
                (value.reason ? `<p class="note">${esc(value.reason)}</p>` : '') +
                table(['Name', 'Type', 'TTL', 'Data', ''], records.map((record, index) => [
                    esc(record.name), esc(record.type), esc(record.ttl), esc([
                        record.priority, record.weight, record.port, record.flag, record.tag, record.value
                    ].filter(x => x !== undefined).join(' ')),
                    protectedNames.has(record.name) ? 'Server-managed' : editable ? `<button class="subtle" data-zone-remove="${index}">Remove</button>` : '—'
                ])) + (editable ? `<form id="zone-record"><label>Type<select name="type">${recordTypes.map(type => `<option>${type}</option>`).join('')}</select></label>
                ${field('name', 'Name', 'text', 'value="@"')}${field('ttl', 'TTL', 'number', 'value="3600" min="60" max="604800"')}
                ${field('value', 'Record value', 'text', 'maxlength="512"')}
                <div id="zone-extras"></div><button type="submit">Add record to draft</button></form>
                <div class="toolbar"><button id="zone-save">Validate and publish</button><button id="zone-reload" class="subtle">Reload records</button>` : '<div class="toolbar">') + `
                <button id="zone-export" class="subtle">Export JSON</button>
                ${editable ? '<label>Import JSON<input type="file" id="zone-import" accept=".json,application/json"></label>' : ''}
                ${admin && value.active ? '<button id="zone-drop" class="subtle">Delete zone</button>' : ''}</div>`;
            actionHandler(content, '#zone-export', async () => {
                downloadBlob(new Blob([JSON.stringify(records, null, 2)], {type: 'application/json'}), host + '.json');
            });
            if (!editable) return;
            function extras() {
                const kind = $('#zone-record').elements.type.value;
                $('#zone-extras').innerHTML = (['MX', 'SRV'].includes(kind) ? field('priority', 'Priority', 'number', 'value="10" min="0" max="65535"') : '') +
                    (kind === 'SRV' ? field('weight', 'Weight', 'number', 'value="0" min="0" max="65535"') +
                        field('port', 'Port', 'number', 'value="443" min="0" max="65535"') : '') +
                    (kind === 'CAA' ? field('flag', 'Flags', 'number', 'value="0" min="0" max="255"') +
                        '<label>Tag<select name="tag"><option>issue</option><option>issuewild</option><option>iodef</option></select></label>' : '');
            }
            $('#zone-record').elements.type.onchange = extras;
            extras();
            form('#zone-record', async fields => {
                for (const key of ['ttl', 'weight', 'priority', 'port', 'flag']) {
                    if (key in fields) fields[key] = Number(fields[key]);
                }
                if (records.length >= 100) throw Error('A zone can contain up to 100 managed records.');
                if (protectedNames.has(fields.name.toLowerCase())) throw Error('The active DKIM record is server-managed.');
                records.push(fields);
                render();
            });
            actionHandler(content, '[data-zone-remove]', async button => {
                records.splice(Number(button.dataset.zoneRemove), 1);
                render();
            });
            actionHandler(content, '#zone-save', async () => {
                notice((await api(path, {action: 'save', domain: host, records, revision: value.revision})).message);
                if (activeView(epoch, base) && sequence === request) await load();
            });
            actionHandler(content, '#zone-reload', async () => { await load(); });
            $('#zone-import').onchange = async event => {
                try {
                    const file = event.target.files[0];
                    if (!file || file.size > 100000) throw Error('Choose a JSON file below 100 KB.');
                    const input = JSON.parse(await file.text());
                    let draft = input;
                    if (!Array.isArray(input)) {
                        if (!input || input.format !== 1 || input.domain !== host) {
                            throw Error('Select the domain named in this DNS backup.');
                        }
                        draft = input.records;
                    }
                    if (!Array.isArray(draft) || draft.length > 100 || draft.some(item => !item || typeof item !== 'object')) {
                        throw Error('Choose a JSON export with up to 100 records.');
                    }
                    records = draft;
                    render();
                    notice('Records loaded into the draft. Review them before publishing.');
                } catch (error) { notice(error.message); }
            };
            actionHandler(content, '#zone-drop', async () => {
                const confirm = prompt(`Type ${host} to remove its DNS zone.`);
                if (confirm !== host) return;
                notice((await api(path, {action: 'remove', domain: host, confirm})).message);
                if (activeView(epoch, base) && sequence === request) await load();
            });
        }
        render();
    }
    select.onchange = () => load().catch(error => notice(error.message));
    await load();
}

function bytesToBase64(bytes) {
    let binary = '';
    for (let offset = 0; offset < bytes.length; offset += 4096) {
        binary += String.fromCharCode(...bytes.subarray(offset, offset + 4096));
    }
    return btoa(binary);
}

function gitView(epoch) {
    const base = boundAccount();
    view('Git Deployment', 'Fetch a public GitHub, GitLab or Bitbucket branch into a new folder. Point a domain to that folder when you are ready.',
        `<section class="panel"><form id="git-release-form">
        ${field('repository', 'Public HTTPS repository URL', 'url', 'maxlength="350"')}
        ${field('branch', 'Branch', 'text', 'value="main" maxlength="128"')}
        ${field('destination', 'New folder under public_html', 'text', 'placeholder="releases/site-v1"')}
        <button type="submit">Stage source</button></form></section>`);
    form('#git-release-form', async fields => {
        await api(base + 'git', fields);
        if (activeView(epoch, base)) location.hash = 'jobs';
    });
}

async function metricsView(epoch) {
    const base = boundAccount();
    const path = base + 'metrics';
    const [processes, domains] = await Promise.all([api(path), api(base + 'domains')]);
    if (!activeView(epoch, base)) return;
    view('Metrics', 'View account processes and activity from managed Nginx site logs.',
        `<section class="panel"><h2>Account processes</h2><p>${esc(processes.process_count)} running processes ·
          ${esc((processes.process_rss / 1048576).toFixed(1))} MiB total RSS</p>` +
        table(['PID', 'Process', 'Lifetime CPU', 'Resident memory'], processes.processes.map(process => [
            esc(process.pid), esc(process.name), esc(process.cpu_lifetime_percent + '%'), esc((process.rss / 1048576).toFixed(1) + ' MiB')
        ])) + '</section>' +
        `<section class="panel"><h2>Website activity</h2><label>Website<select id="metrics-domain">
        <option value="">Choose a domain</option>${domains.filter(item => item.state === 'active').map(item => `<option>${esc(item.name)}</option>`).join('')}
        </select></label><div id="site-activity"></div></section>`);
    const select = $('#metrics-domain');
    select.onchange = async () => {
        const domain = select.value;
        if (!domain) { $('#site-activity').replaceChildren(); return; }
        try {
            const sample = await api(path + '?domain=' + encodeURIComponent(domain));
            if (!activeView(epoch, base) || select.value !== domain) return;
            $('#site-activity').innerHTML = `<p>${esc(sample.requests)} requests · ${esc(sample.errors)} error responses ·
                ${esc((sample.bytes / 1024).toFixed(1))} KiB transferred in the available log sample</p>` +
                table(['Time', 'Method', 'Path', 'Status', 'Bytes', 'Client'], sample.latest.map(item =>
                    [item.time, item.method, item.path, item.status, item.bytes, item.client].map(esc))) +
                (sample.truncated ? '<p>Only the newest 512 KiB of the current log were scanned.</p>' : '');
        } catch (error) { notice(error.message); }
    };
}

function databaseLoginFields(sql) {
    return `<label>Database<select name="label">${sql.map(item => `<option value="${esc(item.label)}">${esc(item.database)}</option>`).join('')}</select></label>
            <label>Database user<select name="db_user"></select></label>
            ${field('db_password', 'Database user password', 'password', 'autocomplete="off"')}`;
}

function bindDatabaseLogin(selector, sql) {
    const element = $(selector);
    const fill = () => {
        const item = sql.find(entry => entry.label === element.elements.label.value) || sql[0];
        element.elements.db_user.innerHTML = item.users.filter(entry => entry.privileges.includes('ALL PRIVILEGES'))
            .map(entry => `<option>${esc(entry.user)}</option>`).join('');
    };
    element.elements.label.onchange = fill;
    fill();
}

async function wordpressView(epoch) {
    const base = boundAccount();
    const [domains, databases] = await Promise.all([api(base + 'tls'), api(base + 'databases')]);
    if (!activeView(epoch, base)) return;
    const sites = domains.sites.filter(site => (!site.kind || site.kind === 'site') &&
        ['active', 'expiring'].includes(site.certificate.state));
    // An installer needs an empty MariaDB database and a user with ALL PRIVILEGES on it.
    const sql = databases.databases.filter(item => item.engine === 'mariadb' &&
        item.users.some(entry => entry.privileges.includes('ALL PRIVILEGES')));
    view('WordPress', 'Install WordPress into a new folder using an empty MariaDB database and an HTTPS domain.',
        '<section class="panel">' + (sites.length && sql.length ? `<form id="wordpress-form">
            <label>Website<select name="domain">${sites.map(site => `<option>${esc(site.name)}</option>`).join('')}</select></label>
            ${databaseLoginFields(sql)}
            ${field('destination', 'New folder under public_html', 'text', 'placeholder="wordpress"')}
            ${field('title', 'Site title', 'text', 'maxlength="120"')}
            ${field('username', 'WordPress administrator username', 'text', 'maxlength="40"')}
            ${field('email', 'WordPress administrator email', 'email')}
            ${field('password', 'WordPress administrator password', 'password', 'autocomplete="new-password" minlength="16" maxlength="128"')}
            <label><input type="checkbox" required>Switch the domain to the new WordPress folder after installation.</label>
            <button type="submit">Install WordPress</button></form><p id="wordpress-result" role="status"></p>`
            : '<p>Add a certificate under <a href="#tls">SSL/TLS</a> and create an empty MariaDB database with a user that has ALL PRIVILEGES under <a href="#databases">Databases</a> to install WordPress.</p>') + '</section>');
    if ($('#wordpress-form')) bindDatabaseLogin('#wordpress-form', sql);
    if ($('#wordpress-form')) form('#wordpress-form', async fields => {
        const result = await api(base + 'wordpress', fields);
        if (!activeView(epoch, base)) return;
        $('#wordpress-form').reset();
        const resultBox = $('#wordpress-result');
        const link = document.createElement('a');
        link.href = result.url;
        link.textContent = 'Open WordPress administration';
        link.target = '_blank';
        link.rel = 'noopener';
        resultBox.append(result.message + ' ', link);
    });
}

async function appInstallerView(epoch) {
    const base = boundAccount();
    const [domains, databases] = await Promise.all([api(base + 'tls'), api(base + 'databases')]);
    if (!activeView(epoch, base)) return;
    const sites = domains.sites.filter(site => (!site.kind || site.kind === 'site') &&
        ['active', 'expiring'].includes(site.certificate.state));
    // An installer needs an empty MariaDB database and a user with ALL PRIVILEGES on it.
    const sql = databases.databases.filter(item => item.engine === 'mariadb' &&
        item.users.some(entry => entry.privileges.includes('ALL PRIVILEGES')));
    // Say exactly which prerequisite is missing instead of one combined sentence per app.
    const websites = domains.sites.filter(site => !site.kind || site.kind === 'site');
    const mariadb = databases.databases.filter(item => item.engine === 'mariadb');
    const step = (done, title, detail) => `<li class="${done ? 'done' : 'todo'}"><strong>${done ? '✓' : '○'} ${title}</strong><br><small class="muted">${detail}</small></li>`;
    const checklist = `<section class="panel"><h2>Before you install</h2><ul class="checklist">
        ${step(sites.length > 0, 'A website with a certificate',
            sites.length ? `Eligible: ${sites.map(site => esc(site.name)).join(', ')}.`
            : websites.length ? `${websites.map(site => esc(site.name)).join(', ')} ${websites.length > 1 ? 'have' : 'has'} no active certificate yet. Add one under <a href="#tls">SSL/TLS</a>.`
            : 'Add a domain first, then a certificate under <a href="#tls">SSL/TLS</a>.')}
        ${step(sql.length > 0, 'A MariaDB database with a full-access user',
            sql.length ? `Available: ${sql.map(item => esc(item.database)).join(', ')}. The installer verifies that the selected database is empty.`
            : !databases.engines.includes('mariadb') ? 'MariaDB is not enabled on this server. Ask the server administrator to enable it.'
            : mariadb.length ? `${mariadb.map(item => esc(item.database)).join(', ')} ${mariadb.length > 1 ? 'have' : 'has'} no user with ALL PRIVILEGES. Add one under <a href="#databases">Databases</a> or use the <a href="#database-wizard">Database Wizard</a>.`
            : 'Create an empty database and a user with ALL PRIVILEGES in one go with the <a href="#database-wizard">Database Wizard</a>.')}
        </ul></section>`;
    const automaticForm = (id, name, folder) => sites.length && sql.length ? `<form id="${id}-form">
        <label>Website<select name="domain">${sites.map(site => `<option>${esc(site.name)}</option>`).join('')}</select></label>
        ${databaseLoginFields(sql)}
        ${field('destination', 'New folder under public_html', 'text', `placeholder="${folder}"`)}
        ${field('title', 'Site title', 'text', 'maxlength="120"')}
        ${field('username', `${name} administrator username`, 'text', 'maxlength="40"')}
        ${field('email', `${name} administrator email`, 'email')}
        ${field('password', `${name} administrator password`, 'password', 'autocomplete="new-password" minlength="16" maxlength="128"')}
        <label><input type="checkbox" required>Switch the domain to the new ${name} folder after installation.</label>
        <button type="submit">Install ${name}</button></form><p id="${id}-result" role="status"></p>` :
        '<p class="muted">Available once the steps under “Before you install” are complete.</p>';
    view('App Installer', 'Install checksum-verified applications from reviewed sources.',
        `${sites.length && sql.length ? '' : checklist}<section class="panel"><h2>WordPress 7.1.4</h2><p>Automatic installation from the checksum-pinned GPL release at wordpress.org.</p>${automaticForm('wordpress-app', 'WordPress', 'wordpress')}</section>
        <section class="panel"><h2>Easy Web 1.0.0</h2><p>Publishing platform developed by Alma Tech Labs Inc.</p>${automaticForm('easy-web', 'Easy Web', 'easy-web')}</section>
        <section class="panel"><h2>ClassicPress 2.8.0</h2><p>Automatic installation of the free GPL business CMS from its immutable official release.</p>${automaticForm('classicpress', 'ClassicPress', 'classicpress')}</section>`);
    const bindInstaller = (id, endpoint, label) => {
        if (!$(`#${id}-form`)) return;
        bindDatabaseLogin(`#${id}-form`, sql);
        form(`#${id}-form`, async fields => {
            const result = await api(base + endpoint, fields);
            if (!activeView(epoch, base)) return;
            $(`#${id}-form`).reset();
            const link = document.createElement('a');
            link.href = result.url;
            link.textContent = `Open ${label}`;
            link.target = '_blank';
            link.rel = 'noopener';
            $(`#${id}-result`).append(result.message + ' ', link);
        });
    };
    bindInstaller('wordpress-app', 'wordpress', 'WordPress administration');
    bindInstaller('easy-web', 'easy-web', 'Easy Web administration');
    bindInstaller('classicpress', 'classicpress', 'ClassicPress administration');
}

async function phpVersionsView(epoch) {
    const base = boundAccount();
    const data = await api(base + 'php-versions');
    if (!activeView(epoch, base)) return;
    const versions = Array.isArray(data.versions) ? data.versions : [];
    const sites = Array.isArray(data.sites) ? data.sites : [];
    view('PHP Version Manager', 'Choose the PHP runtime used by each website.',
        `<section class="panel">${sites.length && versions.length ? `<form id="php-version-form">
        <label>Website<select name="domain">${sites.map(site => `<option value="${esc(site.domain || site.name)}">${esc(site.domain || site.name)}${site.version ? ` · PHP ${esc(site.version)}` : ''}</option>`).join('')}</select></label>
        <label>PHP version<select name="version">${versions.map(version => `<option value="${esc(version.version || version)}">PHP ${esc(version.version || version)}</option>`).join('')}</select></label>
        <button type="submit">Apply PHP version</button></form>` : '<p>No websites or PHP runtimes are available for this account.</p>'}</section>`);
    if (!$('#php-version-form')) return;
    form('#php-version-form', async fields => {
        const result = await api(base + 'php-versions', fields);
        if (!activeView(epoch, base)) return;
        notice(result.message);
        await route();
    });
}

async function applicationSetupView(epoch, runtime) {
    const base = boundAccount();
    const applications = await api(base + 'applications');
    if (!activeView(epoch, base)) return;
    const available = applications.runtimes?.[runtime] || (runtime === 'node' ? applications.node_versions : applications.python_versions);
    const versions = Array.isArray(available) ? available : [];
    const domains = Array.isArray(applications.domains) ? applications.domains : [];
    const title = runtime === 'node' ? 'Setup Node.js App' : 'Setup Python App';
    const runtimeName = runtime === 'node' ? 'Node.js' : 'Python';
    const startup = runtime === 'node' ? 'app.js' : 'app:application';
    view(title, `Create a supervised ${runtimeName} application for this hosting account.`,
        `<section class="panel">${versions.length && domains.length ? `<form id="application-setup-form">
        ${field('app', 'Application name', 'text', 'pattern="[a-z][a-z0-9-]{0,31}" maxlength="32" placeholder="my-app"')}
        <label>Website<select name="domain">${domains.map(domain => `<option>${esc(domain)}</option>`).join('')}</select></label>
        ${field('entry', runtime === 'node' ? 'JavaScript entry file under public_html' : 'WSGI module and callable under public_html', 'text', `maxlength="256" value="${startup}"`)}
        <label>${runtimeName} version<select name="version">${versions.map(version => `<option value="${esc(version.version || version)}">${esc(version.version || version)}</option>`).join('')}</select></label>
        <button type="submit">Create ${runtimeName} application</button></form>` : `<p>${versions.length ? 'Create an unused website before attaching an application.' : `No ${runtimeName} runtime is configured on this server.`}</p>`}</section>`);
    if (!$('#application-setup-form')) return;
    form('#application-setup-form', async fields => {
        const result = await api(base + 'applications', {action: 'create', runtime, ...fields});
        if (!activeView(epoch, base)) return;
        notice(result.message);
        location.hash = 'application-manager';
    });
}

async function applicationManagerView(epoch) {
    const base = boundAccount();
    const data = await api(base + 'applications');
    if (!activeView(epoch, base)) return;
    const applications = Array.isArray(data) ? data : (Array.isArray(data.applications) ? data.applications : []);
    view('Application Manager', 'Start, stop, inspect and remove Node.js and Python applications.',
        `<section class="panel">${table(['Application', 'Runtime', 'Entry', 'State', 'Actions'], applications.map((item, index) => [
            esc(item.app || item.name), esc(`${item.runtime} ${item.version || ''}`.trim()), esc(item.entry), esc(item.state || (item.enabled ? 'enabled' : 'stopped')),
            `<button class="subtle" data-app-action="start" data-app-index="${index}">Start</button>
             <button class="subtle" data-app-action="stop" data-app-index="${index}">Stop</button>
             <button class="subtle" data-app-action="restart" data-app-index="${index}">Restart</button>
             <button class="subtle" data-app-action="status" data-app-index="${index}">Status</button>
             <button class="subtle" data-app-action="logs" data-app-index="${index}">Logs</button>
             <button class="danger" data-app-action="remove" data-app-index="${index}">Remove</button>`
        ]))}<pre id="application-output" tabindex="0">Select Status or Logs to inspect an application.</pre></section>`);
    actionHandler($('#main'), '[data-app-action]', async button => {
        const action = button.dataset.appAction;
        const item = applications[Number(button.dataset.appIndex)];
        const appName = item.app || item.name;
        if (action === 'remove' && !await confirmed(`Remove application ${appName}?`)) return;
        const result = await api(base + 'applications', {action, app: appName});
        if (!activeView(epoch, base)) return;
        if (action === 'status' || action === 'logs') {
            $('#application-output').textContent = typeof result === 'string' ? result :
                (Array.isArray(result.lines) ? result.lines.join('\n') : JSON.stringify(result, null, 2));
        } else {
            notice(result.message);
            await route();
        }
    });
}

async function languagePackagesView(epoch, kind) {
    const base = boundAccount();
    const data = await api(base + kind);
    if (!activeView(epoch, base)) return;
    const pear = kind === 'pear';
    const title = pear ? 'PHP PEAR Packages' : 'Perl Modules';
    view(title, `Manage account-local ${pear ? 'PEAR packages' : 'Perl modules'} without changing system packages.`,
        `<section class="panel"><h2>Installed ${pear ? 'packages' : 'modules'}</h2><pre>${esc(data.output || `No ${pear ? 'packages' : 'modules'} installed yet.`)}</pre>
        <h2>${pear ? 'Change package' : 'Install module'}</h2><form id="language-package-form">
        ${field('package', pear ? 'PEAR package name' : 'Perl module name', 'text', 'maxlength="180"')}
        ${pear ? '<label>Action<select name="action"><option value="install">Install</option><option value="remove">Remove</option></select></label>' : ''}
        <button type="submit">${pear ? 'Apply' : 'Install'}</button></form></section>`);
    form('#language-package-form', async fields => {
        const action = pear ? fields.action : 'install';
        const result = await api(base + kind, {action, package: fields.package});
        if (!activeView(epoch, base)) return;
        notice(result.message || `${pear ? 'PEAR package' : 'Perl module'} operation completed.`);
        await route();
    });
}

async function preferencesView(epoch) {
    const [mfa, profile] = await Promise.all([api('/mfa'), api('/profile')]);
    if (routeEpoch !== epoch) return;
    view('Preferences', 'Manage your profile and account security.',
        `<section class="panel"><h2>Contact information</h2><form id="profile-form">
        <label>Display name<input name="display_name" maxlength="80" value="${esc(profile.display_name)}"></label>
        <label>Email<input name="email" type="email" maxlength="254" value="${esc(profile.email)}"></label>
        <button type="submit">Save contact information</button></form></section>
        <section class="panel"><h2>Change password</h2><form id="password-form">
        ${field('current', 'Current password', 'password', 'autocomplete="current-password"')}
        ${field('password', 'New password', 'password', 'minlength="14" maxlength="128" autocomplete="new-password"')}
        <button type="submit">Change password</button></form></section>
        <section class="panel"><h2>Two-factor authentication</h2>
        <p>${mfa.enabled ? 'Enabled · ' + esc(mfa.recovery_codes_left) + ' unused recovery codes' : 'Disabled'}</p>
        <form id="mfa-form">${field('password', 'Current password', 'password', 'autocomplete="current-password"')}
        ${mfa.enabled ? field('code', 'Authenticator or recovery code', 'text', 'maxlength="16" autocomplete="one-time-code"') : ''}
        <button type="submit">${mfa.enabled ? 'Disable two-factor authentication' : 'Set up authenticator'}</button></form>
        <div id="mfa-enroll"></div></section>`);
    form('#profile-form', async fields => {
        notice((await api('/profile', fields)).message);
        userProfile = fields;
    });
    form('#password-form', async fields => {
        notice((await api('/password', fields)).message);
        await boot();
    });
    form('#mfa-form', async fields => {
        if (mfa.enabled) {
            if (!await confirmed('Disable two-factor authentication and revoke all sessions and API tokens?')) return;
            notice((await api('/mfa', {action: 'disable', ...fields})).message);
            await boot();
            return;
        }
        const setup = await api('/mfa', {action: 'begin', password: fields.password});
        if (routeEpoch !== epoch) return;
        $('#mfa-form').reset();
        $('#mfa-enroll').innerHTML = `<p>In your authenticator, add a time-based account with this setup key.</p>
            <p><code>${esc(setup.secret)}</code></p><form id="mfa-confirm">
            ${field('password', 'Current password', 'password', 'autocomplete="current-password"')}
            ${field('code', 'Six-digit code', 'text', 'pattern="[0-9]{6}" inputmode="numeric" autocomplete="one-time-code"')}
            <button type="submit">Enable and show recovery codes</button></form>`;
        form('#mfa-confirm', async confirmation => {
            const enabled = await api('/mfa', {action: 'confirm', ...confirmation});
            if (routeEpoch !== epoch) return;
            $('#mfa-form').remove();
            $('#mfa-enroll').innerHTML = '<p>Save these single-use codes before signing in again.</p><pre></pre><button id="mfa-done">Sign in again</button>';
            $('#mfa-enroll pre').textContent = enabled.recovery_codes.join('\n');
            $('#mfa-done').onclick = boot;
        });
    });
}

async function tokensView(epoch) {
    const [tokens, mfa] = await Promise.all([api('/tokens'), api('/mfa')]);
    if (routeEpoch !== epoch) return;
    view('API Tokens', 'Tokens can read your authorized account inventory, domains and metrics. Tokens expire after 90 days.',
        '<section class="panel">' + table(['Label', 'Expires', ''], tokens.map((token, index) => [
            esc(token.label), esc(new Date(token.expires * 1000).toLocaleDateString()),
            `<button class="subtle" data-token-revoke="${index}">Revoke</button>`
        ])) + `<form id="token-form"><h2>Create read-only token</h2>
        ${field('label', 'Label', 'text', 'maxlength="60"')}${field('password', 'Current password', 'password', 'autocomplete="current-password"')}
        ${mfa.enabled ? field('code', 'Authenticator code', 'text', 'maxlength="16" autocomplete="one-time-code"') : ''}
        <button type="submit">Create token</button></form><div id="token-confirmation" hidden></div></section>`);
    form('#token-form', async fields => {
        const result = await api('/tokens', {action: 'create', ...fields});
        if (routeEpoch !== epoch) return;
        $('#token-form').reset();
        $('#token-confirmation').hidden = false;
        $('#token-confirmation').innerHTML = '<label>Save this token now<input readonly autocomplete="off"></label><button id="token-done" class="subtle">Done</button>';
        $('#token-confirmation input').value = result.token;
        $('#token-done').onclick = route;
    });
    actionHandler($('#main'), '[data-token-revoke]', async button => {
        const token = tokens[Number(button.dataset.tokenRevoke)];
        if (!await confirmed(`Revoke ${token.label}?`)) return;
        notice((await api('/tokens', {action: 'revoke', id: token.id})).message);
        if (routeEpoch === epoch) await route();
    });
}

async function phpView(epoch) {
    const base = boundAccount();
    const path = base + 'php';
    const data = await api(path);
    if (!activeView(epoch, base)) return;
    const settings = data.settings;
    view('PHP Settings', 'These settings apply to all sites using this account’s PHP-FPM pool.',
        `<section class="panel"><p>PHP ${esc(data.version)}</p><form id="php-settings">
        ${field('memory_mib', 'Memory limit (MiB)', 'number', 'min="32" max="192" value="' + esc(settings.memory_mib) + '"')}
        ${field('upload_mib', 'Upload limit (MiB)', 'number', 'min="1" max="32" value="' + esc(settings.upload_mib) + '"')}
        ${field('execution_seconds', 'Execution time (seconds)', 'number', 'min="5" max="60" value="' + esc(settings.execution_seconds) + '"')}
        <label><input type="checkbox" name="show_errors" ${settings.show_errors ? 'checked' : ''}> Show PHP errors to site visitors</label>
        <button type="submit">Save PHP settings</button></form></section>
        <section class="panel"><h2>PHP error log</h2><button class="subtle" id="php-log">Load recent errors</button><pre id="php-log-output" class="hosting-log"></pre></section>`);
    form('#php-settings', async fields => {
        const body = {
            memory_mib: Number(fields.memory_mib), upload_mib: Number(fields.upload_mib),
            execution_seconds: Number(fields.execution_seconds), show_errors: fields.show_errors === 'on'
        };
        notice((await api(path, body)).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler($('#main'), '#php-log', async () => {
        const log = await api(path + '?view=log');
        if (activeView(epoch, base)) $('#php-log-output').textContent = log.lines.join('\n') || 'No recent PHP errors.';
    });
}

async function cronView(epoch) {
    const base = boundAccount();
    const path = base + 'cron';
    const jobs = await api(path);
    if (!activeView(epoch, base)) return;
    view('Cron Jobs', 'Run a PHP script from public_html at a scheduled interval. Review outcomes in Operation History.',
        '<section class="panel">' + table(['Script', 'Interval', 'Next due', ''], jobs.map((job, index) => [
            esc(job.path), esc(job.interval_minutes + ' min'), esc(new Date(job.next_run * 1000).toLocaleString()),
            `<button class="subtle" data-cron-remove="${index}">Remove schedule</button>`
        ])) + `<form id="cron-form"><h2>Schedule a PHP script</h2>
        ${field('path', 'Script path inside public_html', 'text', 'placeholder="tasks/report.php"')}
        <label>Interval<select name="interval_minutes"><option value="15">15 minutes</option>
        <option value="30">30 minutes</option><option value="60">Hourly</option><option value="360">6 hours</option>
        <option value="1440">Daily</option></select></label><button type="submit">Schedule script</button></form></section>`);
    form('#cron-form', async fields => {
        notice((await api(path, {action: 'save', path: fields.path, interval_minutes: Number(fields.interval_minutes)})).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler($('#main'), '[data-cron-remove]', async button => {
        const item = jobs[Number(button.dataset.cronRemove)];
        if (!await confirmed(`Remove the schedule for ${item.path}?`)) return;
        notice((await api(path, {action: 'delete', id: item.id})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function siteSecurityView(epoch) {
    const base = boundAccount();
    const domains = (await api(base + 'tls')).sites.filter(site => !site.kind || site.kind === 'site');
    if (!activeView(epoch, base)) return;
    view('Website Security', 'Manage HTTPS directory passwords and site-level visitor IP rules.',
        '<section class="panel">' + (domains.length ?
            `<label>Website<select id="protected-site">${domains.map(item => `<option>${esc(item.name)}</option>`).join('')}</select></label>
            <div id="site-controls"></div>` : '<p>Create a website first.</p>') + '</section>');
    if (!domains.length) return;
    const select = $('#protected-site');
    const endpoint = base + 'site-security';
    async function load() {
        const domain = select.value;
        const data = await api(endpoint + '?domain=' + encodeURIComponent(domain));
        if (!activeView(epoch, base) || select.value !== domain) return;
        const controls = $('#site-controls');
        controls.innerHTML = `<h2>Directory Privacy</h2>` +
            table(['Directory', 'Username', ''], data.privacy.map((item, index) => [
                esc(item.path), esc(item.username), `<button class="subtle" data-remove-privacy="${index}">Remove protection</button>`
            ])) + (data.tls ? `<form id="privacy-form">${field('path', 'URL directory (/ for entire site)', 'text', 'placeholder="/private"')}
            ${field('username', 'Directory username', 'text', 'maxlength="32"')}
            ${field('password', 'Directory password', 'password', 'minlength="16" maxlength="128" autocomplete="new-password"')}
            <button type="submit">Save protection</button></form>` : '<p>Install a website certificate to enable directory passwords.</p>') +
            `<form id="site-ips"><h2>IP Blocker</h2><label>One IP or CIDR network per line<textarea name="addresses" rows="5">${esc(data.blocked.join('\n'))}</textarea></label>
            <button type="submit">Save IP blocklist</button></form>`;
        if (data.tls) form('#privacy-form', async fields => {
            notice((await api(endpoint, {action: 'set', domain, ...fields})).message);
            await load();
        });
        form('#site-ips', async fields => {
            const addresses = fields.addresses.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
            notice((await api(endpoint, {action: 'blocklist', domain, addresses})).message);
            await load();
        });
        actionHandler(controls, '[data-remove-privacy]', async button => {
            const item = data.privacy[Number(button.dataset.removePrivacy)];
            if (!await confirmed(`Remove password protection from ${item.path}?`)) return;
            notice((await api(endpoint, {action: 'remove', domain, path: item.path})).message);
            await load();
        });
    }
    select.onchange = () => load().catch(error => notice(error.message));
    await load();
}

async function sftpView(epoch) {
    const base = boundAccount();
    const endpoint = base + 'sftp';
    const info = await api(endpoint);
    if (!activeView(epoch, base)) return;
    const rows = info.keys.map((key, index) => [
        esc(key.label), `<code>${esc(key.fingerprint)}</code>`,
        `<button class="subtle" data-sftp-revoke="${index}">Remove key</button>`
    ]);
    view('SFTP Access', 'Use a separate key-only SFTP connection to transfer files.',
        '<section class="panel">' + (info.available ?
            `<p>Username <code>${esc(info.username)}</code> · Port ${esc(info.port)}</p>
             <p>${info.listen === '127.0.0.1' ? 'The listener is local to the server. Reach it through an SSH tunnel.' : 'Connect using this server’s hostname or IP address.'}</p>` +
            table(['Key', 'Fingerprint', ''], rows) +
            `<form id="sftp-key">
             ${field('label', 'Key label', 'text', 'maxlength="64"')}
             <label>OpenSSH Ed25519 public key<textarea name="public_key" rows="3" maxlength="1024" required placeholder="ssh-ed25519 …"></textarea></label>
             <button type="submit">Add public key</button></form>`
            : '<p>A server administrator needs to enable the separate SFTP listener.</p>') + '</section>');
    if (!info.available) return;
    form('#sftp-key', async fields => {
        notice((await api(endpoint, {action: 'add', label: fields.label, public_key: fields.public_key.trim()})).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler($('#main'), '[data-sftp-revoke]', async button => {
        const key = info.keys[Number(button.dataset.sftpRevoke)];
        if (!await confirmed(`Remove SFTP key ${key.label}?`)) return;
        notice((await api(endpoint, {action: 'remove', fingerprint: key.fingerprint})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function notificationsView(epoch) {
    const notifications = await api('/notifications');
    if (routeEpoch !== epoch) return;
    view('Notifications', 'Review up to 40 recent job outcomes and dismiss those you have handled.',
        '<section class="panel">' + table(['Operation', 'Account', 'Outcome', 'Time', ''], notifications.map((item, index) => [
            esc(item.operation), esc(item.account || 'Server'), esc(item.state),
            esc(new Date((item.finished || item.created) * 1000).toLocaleString()),
            `<button class="subtle" data-dismiss-notification="${index}">Dismiss</button>`
        ])) + '<p><a href="#jobs">Open operation history</a></p></section>');
    actionHandler($('#main'), '[data-dismiss-notification]', async button => {
        const item = notifications[Number(button.dataset.dismissNotification)];
        await api('/notifications', {id: item.id});
        if (routeEpoch === epoch) await route();
    });
}

function dnsLookupView(epoch) {
    view('DNS Track', 'Check records visible to the server’s DNS resolver.',
        `<section class="panel"><form id="dns-lookup">
            ${field('domain', 'Hostname', 'text', 'placeholder="example.com" maxlength="253"')}
            <label>Record type<select name="type">${['A','AAAA','MX','NS','TXT','CAA','CNAME','SOA'].map(item => `<option>${item}</option>`).join('')}</select></label>
            <button type="submit">Look up records</button>
        </form><pre id="dns-answer" class="hosting-log" aria-live="polite"></pre></section>`);
    form('#dns-lookup', async fields => {
        const result = await api('/dns-lookup?' + new URLSearchParams(fields));
        if (routeEpoch === epoch) {
            $('#dns-answer').textContent = result.answer.join('\n') || 'No records in the answer section.';
        }
    });
}

async function mailView(epoch) {
    const base = boundAccount();
    const path = base + 'mail';
    const info = await api(path);
    if (!activeView(epoch, base)) return;
    const help = 'Manage email addresses for the selected hosting account.';
    if (!info.available) {
        view('Email Accounts', help, '<section class="panel"><p>Ask your server administrator to enable Postfix and Dovecot.</p></section>');
        return;
    }
    const domains = await api(base + 'domains');
    if (!activeView(epoch, base)) return;
    const inactive = domains.filter(item => item.state === 'active' && item.name !== info.hostname &&
        !info.domains.includes(item.name) && (me.role === 'admin' || item.dns_verified)).map(item => item.name);
    const options = hosts => hosts.map(host => `<option value="${esc(host)}">${esc(host)}</option>`).join('');
    const addressFields = `${field('local', 'Address name', 'text', 'maxlength="64" placeholder="hello"')}
        <label>Domain<select name="domain">${options(info.domains)}</select></label>`;
    const passwordField = field('password', 'Mailbox password', 'password', 'minlength="16" maxlength="128" autocomplete="new-password"');
    const quotaField = value => field('quota_mib', 'Mailbox quota (MiB)', 'number', `min="1" max="512" value="${esc(value)}"`);
    const mailboxRows = info.mailboxes.map((item, index) => {
        const actions = item.retired
            ? `<button class="subtle" data-mail-edit="restore" data-mailbox="${index}">Restore</button>`
            : `<button class="subtle" data-mail-edit="password" data-mailbox="${index}">Change password</button>
               <button class="subtle" data-mail-edit="quota" data-mailbox="${index}">Change quota</button>
               <button class="subtle" data-mail-toggle="${index}">${item.enabled ? 'Disable' : 'Enable'}</button>
               <button class="subtle" data-mail-archive="${index}">Archive</button>`;
        const state = item.retired ? 'Archived' : item.enabled ? 'Enabled' : 'Disabled';
        return [esc(item.address), esc(item.quota_mib + ' MiB'), state, actions];
    });
    view('Email Accounts', help, `<section class="panel"><h2>Mail client settings</h2>
        <dl><dt>Server</dt><dd><code>${esc(info.hostname)}</code></dd>
        <dt>Incoming</dt><dd>IMAP over TLS, port 993</dd>
        <dt>Outgoing</dt><dd>SMTP with STARTTLS, port 587</dd>
        <dt>Username</dt><dd>Full mailbox address</dd></dl>
        ${info.listen === 'loopback' ? '<p>Mail listeners accept only local connections. An administrator can enable external access.</p>' : ''}
        </section>
        <section class="panel"><h2>Local mail routing</h2>
        ${table(['Domain', 'Action'], info.domains.map((host, index) => [
            esc(host), `<button class="subtle" data-mail-domain="${index}">Disable local mail</button>`
        ]))}
        ${inactive.length ? `<form id="mail-domain"><label>Website domain<select name="domain">
            ${options(inactive)}</select></label><button type="submit">Enable local mail</button></form>`
            : '<p>Provision and verify a website domain in Domains to enable mail for it.</p>'}</section>
        <section class="panel"><h2>Mailboxes</h2>${table(['Address', 'Quota', 'State', 'Actions'], mailboxRows)}
        <div id="mail-edit"></div>
        ${info.domains.length ? `<form id="mail-create"><h3>New mailbox</h3>${addressFields}${passwordField}
            ${quotaField(128)}<button type="submit">Create mailbox</button></form>` : ''}</section>
        <section class="panel"><h2>Forwarders</h2>
        ${table(['Address', 'Destination', 'Action'], info.forwarders.map((item, index) => [
            esc(item.source), esc(item.target), `<button class="subtle" data-mail-forward="${index}">Remove</button>`
        ]))}
        ${info.domains.length ? `<form id="mail-forward"><h3>New or existing forwarder</h3>${addressFields}
            ${field('target', 'Destination address', 'email', 'maxlength="254"')}
            <button type="submit">Save forwarder</button></form>` : ''}</section>`);

    async function update(fields) {
        const result = await api(path, fields);
        if (!activeView(epoch, base)) return;
        notice(result.message);
        await stats();
        if (activeView(epoch, base)) await route();
    }
    if (inactive.length) form('#mail-domain', fields => update({action: 'domain', domain: fields.domain, enabled: true}));
    if (info.domains.length) {
        form('#mail-create', fields => update({action: 'create', address: fields.local + '@' + fields.domain,
            password: fields.password, quota_mib: Number(fields.quota_mib)}));
        form('#mail-forward', fields => update({action: 'forward', address: fields.local + '@' + fields.domain,
            target: fields.target}));
    }
    const scope = $('#main');
    actionHandler(scope, '[data-mail-domain]', async button => {
        const domain = info.domains[Number(button.dataset.mailDomain)];
        if (await confirmed(`Disable local mail for ${domain}?`)) await update({action: 'domain', domain, enabled: false});
    });
    actionHandler(scope, '[data-mail-edit]', button => {
        const item = info.mailboxes[Number(button.dataset.mailbox)];
        const action = button.dataset.mailEdit;
        const editingQuota = action === 'quota';
        const label = {password: 'Change password for', quota: 'Change quota for', restore: 'Restore'};
        $('#mail-edit').innerHTML = `<form id="mail-edit-form"><h3>${label[action]} ${esc(item.address)}</h3>
            ${editingQuota ? quotaField(item.quota_mib) : passwordField}<button type="submit">Save</button></form>`;
        form('#mail-edit-form', fields => update({action, address: item.address,
            ...(editingQuota ? {quota_mib: Number(fields.quota_mib)} : {password: fields.password})}));
        $('#mail-edit-form input').focus();
    });
    actionHandler(scope, '[data-mail-toggle]', async button => {
        const item = info.mailboxes[Number(button.dataset.mailToggle)];
        if (await confirmed(`${item.enabled ? 'Disable' : 'Enable'} login and delivery for ${item.address}?`)) {
            await update({action: 'state', address: item.address, enabled: !item.enabled});
        }
    });
    actionHandler(scope, '[data-mail-archive]', async button => {
        const item = info.mailboxes[Number(button.dataset.mailArchive)];
        if (await confirmed(`Archive ${item.address}? Existing messages stay on disk. New mail and logins will be denied.`)) {
            await update({action: 'retire', address: item.address, confirm: item.address});
        }
    });
    actionHandler(scope, '[data-mail-forward]', async button => {
        const item = info.forwarders[Number(button.dataset.mailForward)];
        if (await confirmed(`Remove the forwarder for ${item.source}?`)) {
            await update({action: 'unforward', address: item.source});
        }
    });
}

async function hostingAccountsView(epoch) {
    await refreshAccounts();
    const packages = await api('/packages');
    if (epoch !== routeEpoch) return;
    const canManage = me.role === 'admin' || me.role === 'reseller';
    view('Hosting accounts', 'Provision isolated Linux users and PHP-FPM pools.',
        `<section class="panel">${table(['Account', 'Package', 'State', 'Action'], accounts.filter(item => item.state !== 'purged').map(item => {
            const stateAction = item.state === 'active' ? 'Suspend' : 'Unsuspend';
            let action = '<a href="#jobs">Review jobs</a>';
            if (canManage && item.can_retry) action = `<button data-retry-account="${item.id}">Retry setup</button>`;
            else if (canManage && ['active', 'suspended'].includes(item.state)) {
                action = `<button data-state="${item.id}">${stateAction}</button>` +
                    (item.state === 'suspended' ? ` <button class="subtle" data-terminate="${item.id}">Terminate</button>` : '');
            } else if (canManage && item.state === 'terminated') {
                action = `<button class="subtle" data-purge="${item.id}">Delete archive</button>`;
            }
            return [esc(item.name), esc(item.package), esc(item.state), action];
        }))}</section><section class="panel"><h2>Create hosting account</h2>
        ${packages.length ? `<form id="account-form">
        ${field('username', 'Username', 'text', 'pattern="[a-z][a-z0-9]{2,15}"')}
        ${field('password', 'Panel password', 'password', 'minlength="14" autocomplete="new-password"')}
        <label>Package<select name="package_id">${packages.map(item =>
            `<option value="${item.id}">${esc(item.name)}</option>`).join('')}</select></label>
        <button type="submit">Create account</button></form>` : 'Create a hosting package first.'}</section>`);
    if (packages.length) form('#account-form', async fields => {
        await api('/accounts', {...fields, package_id: Number(fields.package_id)});
        location.hash = 'jobs';
    });
    const scope = $('#main');
    actionHandler(scope, '[data-retry-account]', async button => {
        const item = accounts.find(entry => entry.id === Number(button.dataset.retryAccount));
        if (!await confirmed(`Retry setup for ${item.name}?`)) return;
        await api(`/accounts/${item.id}/retry-create`, {});
        location.hash = 'jobs';
    });
    actionHandler(scope, '[data-terminate]', async button => {
        const item = accounts.find(entry => entry.id === Number(button.dataset.terminate));
        const confirm = prompt(`Terminate ${item.name}? Websites, mail, databases, DNS zones, apps and the Linux user are removed from the server. ` +
            'Files, mail and database dumps are kept in an archive until you delete it. Type the account name to continue.');
        if (confirm === null) return;
        if (confirm !== item.name) throw Error('The account name did not match. Nothing was changed.');
        await api(`/accounts/${item.id}/terminate`, {confirm});
        location.hash = 'jobs';
    });
    actionHandler(scope, '[data-purge]', async button => {
        const item = accounts.find(entry => entry.id === Number(button.dataset.purge));
        const confirm = prompt(`Delete the archive of ${item.name} permanently? This cannot be undone. Type the account name to continue.`);
        if (confirm === null) return;
        if (confirm !== item.name) throw Error('The account name did not match. Nothing was changed.');
        notice((await api(`/accounts/${item.id}/purge`, {confirm})).message);
        if (epoch === routeEpoch) await route();
    });
    actionHandler(scope, '[data-state]', async button => {
        const item = accounts.find(entry => entry.id === Number(button.dataset.state));
        const suspending = item.state === 'active';
        const message = suspending
            ? `Suspend ${item.name}? Existing requests and sessions may finish.`
            : `Unsuspend ${item.name}?`;
        if (!await confirmed(message)) return;
        await api(`/accounts/${item.id}/state`, {state: suspending ? 'suspended' : 'active'});
        location.hash = 'jobs';
    });
}

// Website options: Indexes, Error Pages, Hotlink Protection and MIME Types share one per-website endpoint.
const siteOptionPages = {
    indexes: ['Indexes', 'Choose which folders show a file listing when they have no index page. Hidden files and scripts are never listed.'],
    error_pages: ['Error Pages', 'Show your own pages for common HTTP errors. Pages are paths inside the website, such as /errors/404.html.'],
    hotlink: ['Hotlink Protection', 'Stop other websites from embedding your images and media. Requests from your own domains are always allowed.'],
    mime: ['MIME Types', 'Tell browsers how to handle file extensions the server does not already know.'],
    optimize: ['Optimize Website', 'Compress text content such as HTML, CSS, JavaScript and JSON so pages load faster.']
};

async function siteOptionsView(epoch, section) {
    const base = boundAccount();
    const [title, description] = siteOptionPages[section];
    const domains = (await api(base + 'tls')).sites.filter(site => !site.kind || site.kind === 'site');
    if (!activeView(epoch, base)) return;
    view(title, description, '<section class="panel">' + (domains.length
        ? `<label>Website<select id="option-site">${domains.map(item => `<option>${esc(item.name)}</option>`).join('')}</select></label>
           <div id="option-controls" aria-live="polite"></div>`
        : '<p>Add a website under Domains first.</p>') + '</section>');
    if (!domains.length) return;
    const select = $('#option-site');
    const endpoint = base + 'site-options';
    const save = async values => {
        const result = await api(endpoint, {action: 'set', domain: select.value, section, values});
        notice(result.message);
        await load();
    };

    async function load() {
        const domain = select.value;
        const data = await api(endpoint + '?domain=' + encodeURIComponent(domain));
        if (!activeView(epoch, base) || select.value !== domain) return;
        const controls = $('#option-controls');
        if (section === 'indexes') {
            controls.innerHTML = '<h2>Folders with file listings</h2>' +
                table(['Folder', ''], data.indexes.map((path, index) => [esc(path),
                    `<button class="subtle" data-remove-index="${index}">Turn off listing</button>`])) +
                `<form id="option-form">${field('path', 'Folder (/ for the whole website)', 'text', 'placeholder="/downloads" maxlength="257"')}
                 <button type="submit">Turn on listing</button></form>
                 <p class="note">Folders without listing return 403 when they have no index page. Use letters, digits, - and _ in folder names.</p>`;
            form('#option-form', async fields => save([...data.indexes, fields.path.trim()]));
            actionHandler(controls, '[data-remove-index]', async button =>
                save(data.indexes.filter((_, index) => index !== Number(button.dataset.removeIndex))));
        } else if (section === 'error_pages') {
            const codes = {400: 'Bad request', 401: 'Authorization required', 403: 'Forbidden', 404: 'Not found',
                500: 'Internal server error', 502: 'Bad gateway', 503: 'Service unavailable', 504: 'Gateway timeout'};
            controls.innerHTML = `<form id="option-form"><h2>Error pages</h2>${Object.entries(codes).map(([code, label]) =>
                `<label>${code} ${label}<input name="${code}" maxlength="257" placeholder="Server default" value="${esc(data.error_pages[code] || '')}"></label>`).join('')}
                <button type="submit">Save error pages</button></form>
                <p class="note">Create the pages in File Manager first. Leave a field empty to use the server default.</p>`;
            form('#option-form', async fields => save(Object.fromEntries(Object.entries(fields).map(([code, page]) => [code, page.trim()]))));
        } else if (section === 'hotlink') {
            const rule = data.hotlink;
            controls.innerHTML = `<form id="option-form">
                <label class="file-check"><input type="checkbox" name="enabled"${rule.enabled ? ' checked' : ''}> Turn on hotlink protection</label>
                <label>Other websites allowed to embed files (one per line, such as cdn.example.com or *.example.com)
                  <textarea name="allowed" rows="4" maxlength="2000">${esc(rule.allowed.join('\n'))}</textarea></label>
                <label>Protected extensions (comma-separated)<input name="extensions" maxlength="400" value="${esc(rule.extensions.join(', '))}"></label>
                <label class="file-check"><input type="checkbox" name="allow_direct"${rule.allow_direct ? ' checked' : ''}> Allow direct requests (no referring page), such as typing the address or some privacy tools</label>
                <label>Send blocked requests to this URL (optional; otherwise 403 Forbidden)<input name="redirect" type="url" maxlength="1500" value="${esc(rule.redirect)}"></label>
                <button type="submit">Save hotlink protection</button></form>
                <p class="note">${rule.enabled ? 'Protection is on.' : 'Protection is off.'} Your own domain names and aliases are always allowed.</p>`;
            form('#option-form', async (fields, element) => save({
                enabled: element.elements.enabled.checked, allow_direct: element.elements.allow_direct.checked,
                allowed: fields.allowed.split('\n').map(item => item.trim()).filter(Boolean),
                extensions: fields.extensions.split(',').map(item => item.trim()).filter(Boolean),
                redirect: fields.redirect.trim()
            }));
        } else if (section === 'optimize') {
            controls.innerHTML = `<form id="option-form"><h2>Compression</h2>
                <label class="file-check"><input type="radio" name="compress" value="off"${data.optimize.compress ? '' : ' checked'}> Do not compress content</label>
                <label class="file-check"><input type="radio" name="compress" value="on"${data.optimize.compress ? ' checked' : ''}> Compress text content (HTML, CSS, JavaScript, JSON, XML, SVG and fonts)</label>
                <button type="submit">Save optimization</button></form>
                <p class="note">Images, video and archives are already compressed and are sent unchanged. Pages that show secrets on HTTPS can be exposed to the BREACH attack when compressed; most websites are not affected.</p>`;
            form('#option-form', async fields => save({compress: fields.compress === 'on'}));
        } else {
            const entries = Object.entries(data.mime);
            controls.innerHTML = '<h2>Custom MIME types</h2>' +
                table(['Extension', 'MIME type', ''], entries.map(([extension, media]) => [esc('.' + extension), esc(media),
                    `<button class="subtle" data-remove-mime="${esc(extension)}">Remove</button>`])) +
                `<form id="option-form">${field('extension', 'Extension', 'text', 'placeholder="webmanifest" maxlength="17"')}
                 ${field('media', 'MIME type', 'text', 'placeholder="application/manifest+json" maxlength="190"')}
                 <button type="submit">Add MIME type</button></form>
                 <p class="note">Custom types also replace the server's type for that extension. Script extensions such as .php cannot be changed.</p>`;
            form('#option-form', async fields => save({...data.mime, [fields.extension.trim().replace(/^\./, '')]: fields.media.trim()}));
            actionHandler(controls, '[data-remove-mime]', async button => {
                const next = {...data.mime};
                delete next[button.dataset.removeMime];
                await save(next);
            });
        }
    }
    select.onchange = () => load().catch(error => notice(error.message));
    await load();
}

// Email tools built on managed mail: routing, spam handling, filters, usage, tracking and deliverability.
const mailToolPages = {
    'email-routing': ['Email Routing', 'Choose whether each website domain receives mail on this server or at its public MX destination.'],
    'default-address': ['Default Address', 'Choose what happens to mail sent to addresses that do not exist in a domain.'],
    autoresponders: ['Autoresponders', 'Send an automatic reply, for example while you are away. Each sender gets at most one reply per interval.'],
    'email-filters': ['Email Filters', 'Sort, forward or discard incoming mail for one mailbox.'],
    'global-email-filters': ['Global Email Filters', 'Rules that run first for every mailbox in this account.'],
    'spam-filters': ['Spam Filters', 'Choose what happens to messages classified as spam by the server.'],
    'email-disk-usage': ['Email Disk Usage', 'Storage used by each mailbox compared with its quota.'],
    'track-delivery': ['Track Delivery', 'Messages sent to or from your mail domains in the last 72 hours.'],
    'email-deliverability': ['Email Deliverability', 'Check the DNS records that help your mail reach inboxes.']
};

function filterEditor(rules) {
    const fields = {from: 'From', to: 'To', subject: 'Subject', any: 'From, To, Cc or Subject'};
    const matches = {contains: 'contains', is: 'is exactly', begins: 'begins with', ends: 'ends with'};
    const actions = {move: 'Move to folder', forward: 'Also forward a copy to', discard: 'Discard the message'};
    return table(['Name', 'Rule', 'Action', ''], rules.map((item, index) => [esc(item.name),
        esc(`${fields[item.field]} ${matches[item.match]} “${item.value}”`),
        esc(actions[item.action] + (item.target ? ' ' + item.target : '')),
        `<button class="subtle" data-remove-rule="${index}">Remove</button>`])) +
        `<form id="rule-form"><h2>Add a filter</h2>${field('name', 'Filter name', 'text', 'maxlength="60"')}
        <div class="compact"><label>When<select name="field">${Object.entries(fields).map(([key, label]) => `<option value="${key}">${label}</option>`).join('')}</select></label>
        <label>Comparison<select name="match">${Object.entries(matches).map(([key, label]) => `<option value="${key}">${label}</option>`).join('')}</select></label></div>
        ${field('value', 'Text', 'text', 'maxlength="200"')}
        <div class="compact"><label>Action<select name="action">${Object.entries(actions).map(([key, label]) => `<option value="${key}">${label}</option>`).join('')}</select></label>
        <label>Folder or address<input name="target" maxlength="254" placeholder="Receipts or someone@example.com"></label></div>
        <button type="submit">Add filter</button></form>
        <p class="note">Filters run in order. Move and Discard stop later filters; Forward keeps the message too.</p>`;
}

async function mailToolsView(epoch, tool) {
    const base = boundAccount();
    const path = base + 'mail';
    const [title, description] = mailToolPages[tool];
    const data = await api(path + '?tool=rules');
    if (!activeView(epoch, base)) return;
    const hasDomains = tool === 'email-routing' ? data.website_domains.length : data.domains.length;
    if (!data.available || !hasDomains) {
        view(title, description, `<section class="panel"><p>${data.available ? (tool === 'email-routing' ? 'Add a website domain under Domains first.' : 'Turn on mail for a domain under Email Accounts first.')
            : 'The server administrator needs to enable managed mail before this tool can be used.'}</p><a href="#mail">Open Email Accounts</a></section>`);
        return;
    }
    const needsFilters = ['autoresponders', 'email-filters', 'global-email-filters', 'spam-filters'].includes(tool);
    if (needsFilters && !data.filters_available) {
        view(title, description, '<section class="panel"><p>This tool needs the mail filter plugin. Ask the server administrator to re-run <code>installer/enable-mail.sh</code>.</p></section>');
        return;
    }
    if (tool === 'spam-filters' && !data.spam_available) {
        view(title, description, '<section class="panel"><p>The server administrator needs to run <code>installer/enable-spam.sh enable</code> before spam classification can be used.</p></section>');
        return;
    }
    const send = async body => {
        const result = await api(path, body);
        notice(result.message);
        if (activeView(epoch, base)) await route();
    };
    const mailboxOptions = data.mailboxes.map(email => `<option>${esc(email)}</option>`).join('');
    if (tool === 'spam-filters') {
        view(title, description, `<section class="panel"><form id="spam-form"><h2>Incoming spam</h2>
            <label class="file-check"><input type="radio" name="enabled" value="true"${data.spam_filter ? ' checked' : ''}> Move marked messages to the Spam folder (recommended)</label>
            <label class="file-check"><input type="radio" name="enabled" value="false"${data.spam_filter ? '' : ' checked'}> Leave marked messages in the inbox</label>
            <button type="submit">Save spam handling</button></form>
            <p class="note">The server controls classification. Messages are not rejected or deleted. This setting applies to local mailboxes; external forwarders cannot be filed into a folder.</p></section>`);
        form('#spam-form', async fields => send({action: 'spam', enabled: fields.enabled === 'true'}));
    } else if (tool === 'email-routing') {
        const rows = data.website_domains.map((host, index) => {
            const local = data.domains.includes(host);
            const used = data.mailboxes.some(email => email.endsWith('@' + host)) || data.forwarders.some(email => email.endsWith('@' + host));
            const action = local
                ? `<button class="subtle" data-routing="${index}" data-enabled="false"${used ? ' disabled title="Remove this domain’s mailboxes and forwarders first"' : ''}>Switch to remote</button>`
                : `<button class="subtle" data-routing="${index}" data-enabled="true">Switch to local</button>`;
            return [esc(host), `<span class="badge status-${local ? 'pass' : 'info'}">${local ? 'Local' : 'Remote'}</span>`, action];
        });
        view(title, description, `<section class="panel">${table(['Domain', 'Delivery', 'Action'], rows)}
            <p class="note">Local delivery uses mailboxes on this server. Remote delivery follows the domain’s public MX records. Remove local mailboxes and forwarders before switching a domain to remote.</p></section>`);
        actionHandler($('#main'), '[data-routing]', async button => {
            const host = data.website_domains[Number(button.dataset.routing)];
            const enabled = button.dataset.enabled === 'true';
            if (!enabled && !await confirmed(`Send new mail for ${host} to its public MX destination instead of this server?`)) return;
            await send({action: 'domain', domain: host, enabled});
        });
    } else if (tool === 'default-address') {
        view(title, description, data.domains.map(host => {
            const target = data.defaults[host] || '';
            return `<section class="panel"><form class="default-form" data-domain="${esc(host)}"><h2>${esc(host)}</h2>
                <label class="file-check"><input type="radio" name="mode" value="reject"${target ? '' : ' checked'}> Reject mail for unknown addresses (recommended)</label>
                <label class="file-check"><input type="radio" name="mode" value="forward"${target ? ' checked' : ''}> Deliver it to this address</label>
                <input name="target" type="email" maxlength="254" aria-label="Default address for ${esc(host)}" value="${esc(target)}" placeholder="you@${esc(host)}">
                <button type="submit">Save default address</button></form></section>`;
        }).join('') + '<p class="note">Delivering unknown addresses attracts spam. Existing mailboxes and forwarders keep working either way.</p>');
        document.querySelectorAll('.default-form').forEach(element => element.onsubmit = async event => {
            event.preventDefault();
            const fields = Object.fromEntries(new FormData(element));
            try {
                await send({action: 'default', domain: element.dataset.domain, target: fields.mode === 'forward' ? fields.target.trim() : null});
            } catch (error) { notice(error.message); }
        });
    } else if (tool === 'autoresponders') {
        const active = Object.values(data.autoresponders);
        view(title, description, '<section class="panel"><h2>Active autoresponders</h2>' +
            table(['Mailbox', 'Subject', 'Dates', ''], active.map(item => [esc(item.address), esc(item.subject),
                esc([item.start || 'Now', item.end || 'until removed'].join(' – ')),
                `<button class="subtle" data-remove-responder="${esc(item.address)}">Remove</button>`])) + '</section>' +
            (data.mailboxes.length ? `<section class="panel"><form id="responder-form"><h2>Add or replace an autoresponder</h2>
                <label>Mailbox<select name="address">${mailboxOptions}</select></label>
                ${field('subject', 'Subject', 'text', 'maxlength="120" value="Out of office"')}
                <label>Message<textarea name="body" rows="6" maxlength="4000" required></textarea></label>
                <div class="compact">${field('interval', 'Reply to each sender once every (days)', 'number', 'min="1" max="30" value="1"')}<span></span>
                <label>Start date (optional)<input name="start" type="date"></label><label>End date (optional)<input name="end" type="date"></label></div>
                <button type="submit">Save autoresponder</button></form></section>` : '<section class="panel"><p>Create a mailbox first.</p></section>'));
        if (data.mailboxes.length) form('#responder-form', async fields => send({action: 'autoresponder', address: fields.address, settings: {
            subject: fields.subject, body: fields.body, interval_days: Number(fields.interval), start: fields.start, end: fields.end}}));
        actionHandler($('#main'), '[data-remove-responder]', async button =>
            send({action: 'autoresponder', address: button.dataset.removeResponder, settings: null}));
    } else if (tool === 'email-filters' || tool === 'global-email-filters') {
        const global = tool === 'global-email-filters';
        if (!global && !data.mailboxes.length) {
            view(title, description, '<section class="panel"><p>Create a mailbox first.</p></section>');
            return;
        }
        const chosen = global ? 'account' : (sessionStorage.getItem('alma-filter-mailbox') || data.mailboxes[0]);
        const scope = global || data.mailboxes.includes(chosen) ? chosen : data.mailboxes[0];
        const rules = global ? data.global_filters : (data.filters[scope] || []);
        view(title, description, '<section class="panel">' + (global ? '' :
            `<label>Mailbox<select id="filter-mailbox">${mailboxOptions}</select></label>`) +
            `<h2>${global ? 'Account-wide filters' : 'Filters for this mailbox'}</h2>` + filterEditor(rules) + '</section>');
        if (!global) {
            $('#filter-mailbox').value = scope;
            $('#filter-mailbox').onchange = event => { sessionStorage.setItem('alma-filter-mailbox', event.target.value); route(); };
        }
        const save = next => send({action: 'filters', scope, rules: next});
        form('#rule-form', async fields => save([...rules, {name: fields.name, field: fields.field, match: fields.match,
            value: fields.value, action: fields.action, target: fields.action === 'discard' ? null : fields.target.trim()}]));
        actionHandler($('#main'), '[data-remove-rule]', async button =>
            save(rules.filter((_, index) => index !== Number(button.dataset.removeRule))));
    } else if (tool === 'email-disk-usage') {
        const usage = await api(path + '?tool=usage');
        if (!activeView(epoch, base)) return;
        view(title, description, '<section class="panel">' + table(['Mailbox', 'Used', 'Quota', ''], usage.mailboxes.map(item => {
            const quota = item.quota_mib * 1048576;
            return [esc(item.address), esc(fileSize(item.bytes)), esc(item.quota_mib + ' MiB'),
                `<progress max="${quota}" value="${Math.min(item.bytes, quota)}" aria-label="${esc(item.address)} storage used"></progress>`];
        })) + '<p class="note">Sizes are measured from the mail store now. Change quotas under Email Accounts.</p></section>');
    } else if (tool === 'track-delivery') {
        const query = sessionStorage.getItem('alma-track-query') || '';
        const result = await api(path + '?tool=track&query=' + encodeURIComponent(query));
        if (!activeView(epoch, base)) return;
        view(title, description, `<section class="panel"><form id="track-form" class="toolbar"><input name="query" type="search" maxlength="254"
            aria-label="Address contains" placeholder="Address contains…" value="${esc(query)}"><button type="submit">Search</button></form>` +
            table(['Time', 'From', 'To', 'Status', 'Details'], result.messages.map(item => [esc(item.time.replace('T', ' ').slice(0, 19)),
                esc(item.from || '—'), esc(item.to), `<span class="badge status-${esc(item.status)}">${esc(item.status)}</span>`,
                esc(item.detail || item.relay)])) + `<p class="note">Showing up to 200 deliveries from the last ${result.hours} hours.</p></section>`);
        form('#track-form', async fields => { sessionStorage.setItem('alma-track-query', fields.query.trim()); await route(); });
    } else {
        const chosen = sessionStorage.getItem('alma-deliverability-domain');
        const host = data.domains.includes(chosen) ? chosen : data.domains[0];
        const report = await api(path + '?tool=deliverability&domain=' + encodeURIComponent(host));
        if (!activeView(epoch, base)) return;
        const states = {pass: 'Valid', warn: 'Needs attention', fail: 'Missing', info: 'Not configured'};
        view(title, description, `<section class="panel"><label>Domain<select id="deliverability-domain">${data.domains.map(item =>
            `<option>${esc(item)}</option>`).join('')}</select></label>` +
            table(['Record', 'Status', 'Found', 'Suggested record'], report.checks.map(item => [esc(item.name),
                `<span class="badge status-${esc(item.state)}">${esc(states[item.state])}</span>`,
                item.found.length ? item.found.map(value => `<code>${esc(value)}</code>`).join('<br>') : '—',
                 (item.suggested ? `<code>${esc(item.suggested)}</code><br>` : '') + `<small>${esc(item.detail)}</small>`])) +
             `<p class="note">Add or change these records where your domain’s DNS is hosted. Changes can take time to appear. <a href="#zone-editor?domain=${encodeURIComponent(host)}">Open Zone Editor</a> if your DNS is hosted here.</p></section>`);
        $('#deliverability-domain').value = host;
        $('#deliverability-domain').onchange = event => { sessionStorage.setItem('alma-deliverability-domain', event.target.value); route(); };
    }
}
