// Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
'use strict';
// Tool views added in 0.1.0-alpha.33. Shared helpers (api, view, table, field, form,
// notice, confirmed, esc, icon, route, routeEpoch) come from app.js; boundAccount,
// activeView, actionHandler, downloadBlob and readLargeFile come from hosting.js.

const sizeText = bytes => {
    if (bytes === null || bytes === undefined) return '—';
    const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
    let value = Number(bytes), unit = 0;
    while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
    return (unit ? value.toFixed(1) : value) + ' ' + units[unit];
};

// Bar chart drawn with SVG attributes only; the panel CSP forbids inline styles.
function barChart(points, {format = String, label = 'Chart'} = {}) {
    if (!points.length) return '<p class="muted">No data in the available logs yet.</p>';
    const width = 640, height = 180, pad = 28, max = Math.max(1, ...points.map(p => p.value));
    const step = (width - pad * 2) / points.length, bar = Math.max(2, step * 0.7);
    const bars = points.map((p, i) => {
        const h = Math.round((height - pad * 2) * p.value / max), x = pad + i * step + (step - bar) / 2;
        return `<rect x="${x.toFixed(1)}" y="${height - pad - h}" width="${bar.toFixed(1)}" height="${h}" rx="2" fill="currentColor"><title>${esc(p.label)}: ${esc(format(p.value))}</title></rect>`;
    }).join('');
    const ends = `<text x="${pad}" y="${height - 8}" font-size="11" fill="currentColor">${esc(points[0].label)}</text>` +
        `<text x="${width - pad}" y="${height - 8}" font-size="11" text-anchor="end" fill="currentColor">${esc(points.at(-1).label)}</text>` +
        `<text x="${pad}" y="14" font-size="11" fill="currentColor">${esc(format(max))}</text>`;
    return `<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(label)}"><line x1="${pad}" y1="${height - pad}" x2="${width - pad}" y2="${height - pad}" stroke="currentColor" stroke-opacity=".3"/>${bars}${ends}</svg>`;
}

async function websitePicker(base, id, {includeAll = false} = {}) {
    const domains = (await api(base + 'domains')).filter(item => item.state === 'active');
    return {domains, html: `<label>Website<select id="${id}">${includeAll ? '' : '<option value="">Choose a domain</option>'}${domains.map(item => `<option>${esc(item.name)}</option>`).join('')}</select></label>`};
}

async function siteLogView(epoch, tool) {
    const base = boundAccount();
    const picker = await websitePicker(base, 'log-domain');
    if (!activeView(epoch, base)) return;
    const titles = {
        visitors: ['Visitors', 'Browse the most recent requests to a website, newest first.'],
        errors: ['Errors', 'Read recent web server errors for a website. PHP errors are in PHP Settings.'],
        'visitor-statistics': ['Visitor Statistics', 'Daily visits, pages and referrers from up to 14 days of logs.'],
        'raw-access': ['Raw Access Logs', 'Download the current and rotated access and error logs for a website.']
    };
    const search = tool === 'visitors' ? '<label>Filter<input id="log-query" maxlength="120" placeholder="IP address, path, browser or status"></label>' : '';
    view(titles[tool][0], titles[tool][1], `<section class="panel"><div class="compact">${picker.html}${search}</div><div id="log-body" aria-live="polite"></div></section>`);
    const select = $('#log-domain'), body = $('#log-body');
    const load = async () => {
        const domain = select.value;
        if (!domain) { body.replaceChildren(); return; }
        const view = {visitors: 'visitors', errors: 'errors', 'visitor-statistics': 'statistics', 'raw-access': 'files'}[tool];
        const query = new URLSearchParams({view, domain, query: $('#log-query')?.value || ''});
        body.innerHTML = '<p role="status">Loading…</p>';
        try {
            const data = await api(base + 'logs?' + query);
            if (!activeView(epoch, base) || select.value !== domain) return;
            body.innerHTML = renderLogTool(tool, data);
            if (tool === 'raw-access') bindLogDownloads(base, domain, data, epoch);
        } catch (error) { body.replaceChildren(); notice(error.message); }
    };
    select.onchange = load;
    if ($('#log-query')) { let timer; $('#log-query').oninput = () => { clearTimeout(timer); timer = setTimeout(load, 350); }; }
    if (picker.domains.length === 1) { select.value = picker.domains[0].name; await load(); }
}

function renderLogTool(tool, data) {
    if (tool === 'visitors') {
        return `<p>${esc(data.visitors.length)} matching requests from ${esc(data.scanned)} scanned.</p>` +
            table(['Time', 'Visitor', 'Request', 'Status', 'Size', 'Referrer', 'Browser'], data.visitors.map(item => [
                esc(new Date(item.time).toLocaleString()), esc(item.client) + (item.user && item.user !== '-' ? `<br><small>${esc(item.user)}</small>` : ''),
                `<code>${esc(item.method)} ${esc(item.path)}</code>`, esc(item.status), esc(sizeText(item.bytes)),
                esc(item.referrer === '-' ? '' : item.referrer), `<small>${esc(item.agent)}</small>`]));
    }
    if (tool === 'errors') {
        return table(['Time', 'Level', 'Message', 'Client', 'Request'], data.errors.map(item =>
            [esc(item.time), `<span class="badge">${esc(item.level)}</span>`, `<code>${esc(item.message)}</code>`, esc(item.client), esc(item.request)])) +
            '<p><a href="#php">Open the PHP error log</a></p>';
    }
    if (tool === 'visitor-statistics') {
        const days = data.days;
        const total = key => days.reduce((sum, day) => sum + day[key], 0);
        return `<div class="stat-row"><div><strong>${esc(total('visitors'))}</strong><small>Unique visitors</small></div><div><strong>${esc(total('pages'))}</strong><small>Page views</small></div><div><strong>${esc(total('hits'))}</strong><small>Requests</small></div><div><strong>${esc(sizeText(total('bytes')))}</strong><small>Transferred</small></div></div>` +
            '<h2>Unique visitors per day</h2>' + barChart(days.map(day => ({label: day.day, value: day.visitors})), {label: 'Unique visitors per day'}) +
            '<h2>Page views per day</h2>' + barChart(days.map(day => ({label: day.day, value: day.pages})), {label: 'Page views per day'}) +
            '<div class="compact"><div><h2>Top pages</h2>' + table(['Page', 'Views'], data.top_pages.map(([path, count]) => [`<code>${esc(path)}</code>`, esc(count)])) +
            '</div><div><h2>Top referrers</h2>' + table(['Website', 'Visits'], data.top_referrers.map(([host, count]) => [esc(host), esc(count)])) + '</div></div>' +
            '<div class="compact"><div><h2>Responses</h2>' + table(['Status', 'Requests'], Object.entries(data.statuses).map(r => r.map(esc))) +
            '</div><div><h2>Browsers</h2>' + table(['Browser', 'Requests'], data.browsers.map(r => r.map(esc))) + '</div></div>' +
            '<p class="note">Visitors are counted by address and browser per day. Known crawlers and asset requests are excluded from visitors and page views.</p>';
    }
    return table(['File', 'Type', 'Size', 'Last written', ''], data.files.map((item, index) => [
        `<code>${esc(item.file)}</code>`, esc(item.kind === 'access' ? 'Access log' : 'Error log') + (item.compressed ? ' (gzip)' : ''),
        esc(sizeText(item.bytes)), esc(new Date(item.modified * 1000).toLocaleString()),
        `<button class="subtle" data-log-download="${index}">Download</button>`])) +
        '<p class="note">Access logs are JSON lines. Logs rotate daily and are kept for 14 days once the server administrator enables log rotation.</p>';
}

function bindLogDownloads(base, domain, data, epoch) {
    actionHandler($('#log-body'), '[data-log-download]', async button => {
        const item = data.files[Number(button.dataset.logDownload)];
        let offset = 0, revision = '';
        const chunks = [];
        while (true) {
            if (!activeView(epoch, base)) throw Error('Download stopped.');
            const result = await api(base + 'logs', {action: 'download', domain, file: item.file, offset, revision});
            const chunk = Uint8Array.from(atob(result.content), char => char.charCodeAt(0));
            chunks.push(chunk);
            offset += chunk.length;
            revision = result.revision;
            button.textContent = `${Math.round(offset / Math.max(1, result.size) * 100)}%`;
            if (result.done) break;
            if (!chunk.length) throw Error('Incomplete download.');
        }
        button.textContent = 'Download';
        downloadBlob(new Blob(chunks, {type: item.compressed ? 'application/gzip' : 'text/plain'}), item.file);
    });
}

async function bandwidthView(epoch) {
    const base = boundAccount();
    const data = await api(base + 'logs?view=bandwidth');
    if (!activeView(epoch, base)) return;
    const days = {};
    data.sites.forEach(site => site.days.forEach(day => { days[day.day] = (days[day.day] || 0) + day.bytes; }));
    view('Bandwidth', 'Data sent to visitors by each website, from up to 14 days of access logs.',
        `<section class="panel"><div class="stat-row"><div><strong>${esc(sizeText(data.month_total))}</strong><small>Sent in ${esc(data.month)} (available days)</small></div>` +
        `<div><strong>${esc(sizeText(data.sites.reduce((s, x) => s + x.total, 0)))}</strong><small>Sent in the last ${esc(data.retention_days)} days</small></div></div>` +
        '<h2>All websites per day</h2>' + barChart(Object.entries(days).sort().map(([label, value]) => ({label, value})), {format: sizeText, label: 'Bandwidth per day'}) +
        table(['Website', 'Total', 'Busiest day'], data.sites.map(site => {
            const busiest = site.days.reduce((best, day) => day.bytes > (best?.bytes || -1) ? day : best, null);
            return [esc(site.domain), esc(sizeText(site.total)), busiest ? `${esc(busiest.day)} · ${esc(sizeText(busiest.bytes))}` : '—'];
        })) + '<p class="note">Counts response body bytes recorded by Nginx. Bandwidth is measured, not limited, in this release.</p></section>');
}

async function resourceUsageView(epoch, hours = 24) {
    const base = boundAccount();
    const data = await api(base + 'logs?view=resources&hours=' + hours);
    if (!activeView(epoch, base)) return;
    const label = t => new Date(t * 1000).toLocaleString([], {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'});
    const samples = data.samples;
    const latest = samples.at(-1) || {};
    const disk = [...samples].reverse().find(s => s.disk !== undefined && s.disk !== null);
    view('Resource Usage', 'CPU, memory and processes for this account, sampled every five minutes.',
        `<section class="panel"><div class="toolbar"><label>Period<select id="resource-hours">${[6, 24, 72, 168].map(h => `<option value="${h}"${h === hours ? ' selected' : ''}>Last ${h < 48 ? h + ' hours' : h / 24 + ' days'}</option>`).join('')}</select></label></div>` +
        (data.sampler ? '' : '<p class="note">No samples yet. The server administrator needs to run installer/enable-hosting-tools.sh to start the resource sampler.</p>') +
        `<div class="stat-row"><div><strong>${latest.cpu ?? '—'}${latest.cpu !== undefined && latest.cpu !== null ? '%' : ''}</strong><small>CPU (one core = 100%)</small></div><div><strong>${esc(sizeText(latest.rss))}</strong><small>Memory in use</small></div><div><strong>${esc(latest.procs ?? '—')}</strong><small>Processes</small></div><div><strong>${esc(disk ? sizeText(disk.disk) : '—')}</strong><small>Disk${disk ? ' · ' + esc(disk.inodes) + ' inodes' : ''}</small></div></div>` +
        '<h2>CPU</h2>' + barChart(samples.map(s => ({label: label(s.t), value: s.cpu || 0})), {format: v => v.toFixed ? v.toFixed(1) + '%' : v + '%', label: 'CPU over time'}) +
        '<h2>Memory</h2>' + barChart(samples.map(s => ({label: label(s.t), value: s.rss})), {format: sizeText, label: 'Memory over time'}) +
        '<h2>Processes</h2>' + barChart(samples.map(s => ({label: label(s.t), value: s.procs})), {label: 'Processes over time'}) +
        '<h2>Limits</h2>' + table(['Limit', 'Value', 'Enforced'], data.limits.map(item => [esc(item.name), esc(item.value), item.enforced ? 'Yes' : '<span class="badge">No</span>'])) +
        '<p class="note">CPU is the change in CPU time of processes that were running at both samples, so very short tasks can be missed.</p></section>');
    $('#resource-hours').onchange = event => resourceUsageView(epoch, Number(event.target.value)).catch(error => notice(error.message));
}

async function remoteDatabaseView(epoch) {
    const base = boundAccount();
    const data = await api(base + 'remote-databases');
    if (!activeView(epoch, base)) return;
    view('Remote Database Access', 'Allow chosen IP addresses to connect to this account’s MariaDB databases.',
        '<section class="panel">' + (data.available ?
            `<p>Allowed addresses can sign in with any of this account’s MariaDB users: ${data.users.map(u => `<code>${esc(u)}</code>`).join(', ') || 'none yet'}.
             Each user keeps the same password and database privileges as on the server.</p>
             <form id="remote-db"><label>Allowed addresses, one per line<textarea name="hosts" rows="6" placeholder="203.0.113.7&#10;198.51.100.0/24">${esc(data.hosts.join('\n'))}</textarea></label>
             <small>IPv4 addresses, IPv4 networks from /16 to /32, or single IPv6 addresses. Up to 10.</small>
             <button type="submit">Save allowed addresses</button></form>
             <p class="note">${data.firewall ? 'The server firewall admits only these addresses to port 3306.' : 'Ask the server administrator to restrict port 3306 in the firewall or security group.'}
             ${data.require_tls ? ' Remote connections must use TLS.' : ' Remote connections are not required to use TLS; prefer an SSH tunnel for sensitive data.'}
             PostgreSQL databases are reachable only from the server.</p>`
            : '<p>The server administrator needs to run <code>installer/enable-remote-databases.sh enable</code> first.</p>') + '</section>');
    if (!data.available) return;
    form('#remote-db', async fields => {
        const hosts = fields.hosts.split(/\s+/).map(item => item.trim()).filter(Boolean);
        notice((await api(base + 'remote-databases', {action: 'save', hosts})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function downloadDatabaseExport(path, item, username, password) {
    const result = await api(path, {action: 'export', label: item.label, username, password});
    const chunks = [];
    let offset = 0, revision = '';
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
        downloadBlob(new Blob(chunks), item.database + (item.engine === 'mariadb' ? '.sql' : '.pgdump'));
    } finally {
        await api(path, {action: 'export_delete', file: result.file});
    }
}

// Backup Wizard: a guided path over Website Backups, database exports and imports.
async function backupWizardView(epoch, step = 'start', choice = {}) {
    const base = boundAccount();
    const files = base + 'files', dbPath = base + 'databases';
    const steps = ['Choose', 'Select', 'Finish'];
    const position = step === 'start' ? 0 : step === 'done' ? 2 : 1;
    const progress = `<ol class="wizard-steps">${steps.map((label, i) => `<li${i === position ? ' aria-current="step"' : ''}${i < position ? ' class="done"' : ''}>${esc(label)}</li>`).join('')}</ol>`;
    const go = (next, extra = {}) => backupWizardView(epoch, next, {...choice, ...extra}).catch(error => notice(error.message));
    if (step === 'start') {
        view('Backup Wizard', 'Back up or restore this account step by step.', `<section class="panel">${progress}
            <div class="wizard-choices"><button id="wiz-backup">Back up</button><button id="wiz-restore" class="subtle">Restore</button></div>
            <p class="muted">Back up downloads copies to your computer. Restore puts website files into a new folder or imports a database, so nothing live is overwritten.</p></section>`);
        $('#wiz-backup').onclick = () => go('backup-what', {mode: 'backup'});
        $('#wiz-restore').onclick = () => go('restore-what', {mode: 'restore'});
        return;
    }
    if (step === 'backup-what' || step === 'restore-what') {
        const restore = step === 'restore-what';
        view('Backup Wizard', restore ? 'What do you want to restore?' : 'What do you want to back up?', `<section class="panel">${progress}
            <div class="wizard-choices"><button data-kind="files">Website files</button><button data-kind="database" class="subtle">A database</button>
            ${restore ? '' : '<button data-kind="mail" class="subtle">Email and full account</button>'}</div>
            <button id="wiz-back" class="subtle">Back</button></section>`);
        $('#main').querySelectorAll('[data-kind]').forEach(button => button.onclick = () => go(`${choice.mode}-${button.dataset.kind}`));
        $('#wiz-back').onclick = () => go('start');
        return;
    }
    if (step === 'backup-files') {
        view('Backup Wizard', 'Create a ZIP of public_html and download it.', `<section class="panel">${progress}
            <p>The ZIP is also kept in Website Backups, where you can browse it and restore single files.</p>
            <div class="actions"><button id="wiz-run">Create and download backup</button><button id="wiz-back" class="subtle">Back</button></div><p id="wiz-status" role="status"></p></section>`);
        $('#wiz-back').onclick = () => go('backup-what');
        actionHandler($('#main'), '#wiz-run', async () => {
            $('#wiz-status').textContent = 'Creating the ZIP…';
            await filePath(files, 'backup_create');
            const latest = (await filePath(files, 'backups')).sort((a, b) => b.created - a.created)[0];
            if (!latest) throw Error('The backup was not created.');
            $('#wiz-status').textContent = 'Downloading…';
            downloadBlob(new Blob(await readLargeFile(files, 'backup_read', latest.name, {active: () => activeView(epoch, base),
                progress: (done, total) => { $('#wiz-status').textContent = `Downloading ${Math.round(done / total * 100)}%`; }}), {type: 'application/zip'}), latest.name);
            go('done', {summary: `Website backup ${latest.name} downloaded.`});
        });
        return;
    }
    if (step === 'backup-database' || step === 'restore-database') {
        const data = await api(dbPath);
        if (!activeView(epoch, base)) return;
        const usable = data.databases.filter(item => item.users.length);
        const restore = step === 'restore-database';
        view('Backup Wizard', restore ? 'Import an SQL file into an existing database.' : 'Download an export of one database.', `<section class="panel">${progress}
            ${usable.length ? `<form id="wiz-db"><label>Database<select name="label">${usable.map(item => `<option value="${esc(item.label)}">${esc(item.database)} (${esc(item.engine)})</option>`).join('')}</select></label>
            <label>Database user<select name="username"></select></label>${field('password', 'That user’s password', 'password', 'autocomplete="off"')}
            ${restore ? '<label>SQL file (up to 1 MiB)<input type="file" name="dump" required></label><label><input type="checkbox" name="agree" required> I understand the statements run in this database and can change or remove data.</label>' : ''}
            <div class="actions"><button type="submit">${restore ? 'Import file' : 'Download export'}</button><button type="button" id="wiz-back" class="subtle">Back</button></div></form>`
            : '<p>Create a database and add a user to it in Databases first.</p><button id="wiz-back" class="subtle">Back</button>'}</section>`);
        $('#wiz-back').onclick = () => go(restore ? 'restore-what' : 'backup-what');
        if (!usable.length) return;
        const element = $('#wiz-db');
        const fill = () => { const item = usable.find(x => x.label === element.elements.label.value); element.elements.username.innerHTML = item.users.map(u => `<option>${esc(u.user)}</option>`).join(''); };
        element.elements.label.onchange = fill; fill();
        form('#wiz-db', async fields => {
            const item = usable.find(x => x.label === fields.label);
            element.elements.password.value = '';
            if (!restore) {
                await downloadDatabaseExport(dbPath, item, fields.username, fields.password);
                return go('done', {summary: `Export of ${item.database} downloaded.`});
            }
            const file = element.elements.dump.files[0];
            if (!file || file.size > 1048576) throw Error('Choose an SQL file of up to 1 MiB.');
            const content = bytesToBase64(new Uint8Array(await file.arrayBuffer()));
            const result = await api(dbPath, {action: 'import', label: item.label, username: fields.username, password: fields.password, confirm: item.label, content});
            go('done', {summary: result.message});
        });
        return;
    }
    if (step === 'restore-files') {
        const backups = await filePath(files, 'backups');
        if (!activeView(epoch, base)) return;
        view('Backup Wizard', 'Restore a website ZIP into a new folder.', `<section class="panel">${progress}
            ${backups.length ? `<form id="wiz-restore-files"><label>Backup<select name="path">${backups.sort((a, b) => b.created - a.created).map(item => `<option>${esc(item.name)}</option>`).join('')}</select></label>
            ${field('destination', 'New folder inside public_html', 'text', 'value="restored-site" maxlength="200"')}
            <div class="actions"><button type="submit">Restore into folder</button><button type="button" id="wiz-back" class="subtle">Back</button></div></form>
            <p class="muted">To restore a ZIP from your computer, upload it with File Manager and extract it into a new folder.</p>`
            : '<p>No website backups yet. Create one first.</p><button id="wiz-back" class="subtle">Back</button>'}</section>`);
        $('#wiz-back').onclick = () => go('restore-what');
        if (backups.length) form('#wiz-restore-files', async fields => go('done', {summary: (await filePath(files, 'backup_restore', fields)).message +
            ' Point the domain’s document root at the new folder in Domains when you have checked it.'}));
        return;
    }
    if (step === 'backup-mail') {
        view('Backup Wizard', 'Email and complete account backups.', `<section class="panel">${progress}
            <p>Mailboxes, DNS zones, databases and websites are saved together in the server’s encrypted off-site snapshots. A complete account can be restored only by a server administrator, into a new empty account.</p>
            ${me.role === 'admin' ? '<p><a href="#offsite-backups">Open Off-site Backups</a></p>' : '<p>Ask your hosting provider to confirm off-site snapshots are scheduled for your account.</p>'}
            <button id="wiz-back" class="subtle">Back</button></section>`);
        $('#wiz-back').onclick = () => go('backup-what');
        return;
    }
    view('Backup Wizard', 'Finished.', `<section class="panel">${progress}<p>${esc(choice.summary || 'Done.')}</p><button id="wiz-again">Start again</button></section>`);
    $('#wiz-again').onclick = () => go('start', {});
}

async function gitVersionControlView(epoch) {
    const base = boundAccount();
    const endpoint = base + 'git-repositories';
    const data = await api(endpoint);
    if (!activeView(epoch, base)) return;
    const send = async (body, reload = true) => {
        const result = await api(endpoint, body);
        notice(result.message);
        if (reload && activeView(epoch, base)) await route();
        return result;
    };
    const repos = data.repositories.map((repo, index) => `<section class="panel"><h2>${esc(repo.name)} <span class="badge">${repo.private ? 'Private' : 'Public'}</span></h2>
        <p><code>${esc(repo.url)}</code> → <code>public_html/${esc(repo.path)}</code><br>
        ${repo.deployed ? `Deployed <code>${esc(repo.deployed.slice(0, 12))}</code>` : 'Not deployed yet'}</p>
        <div class="actions"><label>Branch<select data-git-branch="${index}">${repo.branches.map(b => `<option${b === repo.branch ? ' selected' : ''}>${esc(b)}</option>`).join('')}</select></label>
        <button data-git-fetch="${index}" class="subtle">Update from remote</button><button data-git-deploy="${index}">Deploy latest ${esc(repo.branch)}</button>
        <button data-git-remove="${index}" class="subtle">Remove</button></div>
        ${table(['Commit', 'Message', 'Author', 'Time', ''], repo.commits.map(commit => [`<code>${esc(commit.commit.slice(0, 12))}</code>`, esc(commit.subject), esc(commit.author),
            esc(new Date(commit.time * 1000).toLocaleString()), `<button class="subtle" data-git-commit="${index}:${esc(commit.commit)}">Deploy this</button>`]))}
        ${repo.releases.length ? `<p>Previous deployments: ${repo.releases.slice().reverse().map(r => `<button class="subtle" data-git-rollback="${index}:${esc(r)}">Roll back to ${esc(r.split('-')[1].slice(0, 12))}</button>`).join(' ')}</p>` : ''}
        </section>`).join('');
    view('Git Version Control', 'Connect public or private repositories, review history and deploy a branch or commit to a website folder.',
        `<section class="panel"><h2>Deploy key</h2>${data.key ? `<p>Add this key to each private repository as a <strong>read-only deploy key</strong>.</p>
          <pre class="hosting-log">${esc(data.key.public_key)}</pre><p><small>${esc(data.key.fingerprint)}</small></p>`
          : '<p>Private repositories over SSH need a deploy key. Public HTTPS repositories do not.</p><button id="git-key">Create deploy key</button>'}</section>
        <section class="panel"><h2>Add repository</h2><form id="git-add">
          ${field('name', 'Name', 'text', 'pattern="[a-z][a-z0-9-]{0,31}" maxlength="32" placeholder="website"')}
          ${field('url', 'Repository', 'text', 'maxlength="350" placeholder="git@github.com:owner/site.git or https://github.com/owner/site"')}
          ${field('branch', 'Branch', 'text', 'value="main" maxlength="128"')}
          ${field('path', 'Deploy into folder inside public_html', 'text', 'maxlength="200" placeholder="app"')}
          <button type="submit">Add and fetch</button></form>
          <p class="note">Deploys copy the committed files into the folder in one step and keep the previous three deployments for rollback. Build steps, submodules and Git LFS files are not run or fetched. Point a website at the folder in Domains.</p></section>` + repos);
    const scope = $('#main');
    if ($('#git-key')) actionHandler(scope, '#git-key', () => send({action: 'key'}));
    form('#git-add', async fields => { await send({action: 'add', ...fields}); });
    actionHandler(scope, '[data-git-fetch]', button => send({action: 'fetch', name: data.repositories[Number(button.dataset.gitFetch)].name}));
    actionHandler(scope, '[data-git-deploy]', button => send({action: 'deploy', name: data.repositories[Number(button.dataset.gitDeploy)].name}));
    actionHandler(scope, '[data-git-commit]', button => { const [i, commit] = button.dataset.gitCommit.split(':'); return send({action: 'deploy', name: data.repositories[Number(i)].name, commit}); });
    actionHandler(scope, '[data-git-rollback]', async button => {
        const [i, release] = button.dataset.gitRollback.split(':');
        if (await confirmed('Replace the deployed files with this earlier deployment?')) await send({action: 'rollback', name: data.repositories[Number(i)].name, release});
    });
    actionHandler(scope, '[data-git-remove]', async button => {
        const repo = data.repositories[Number(button.dataset.gitRemove)];
        const confirm = prompt(`Remove ${repo.name}? Deployed files stay in place. Type the name to confirm.`);
        if (confirm) await send({action: 'remove', name: repo.name, confirm});
    });
    scope.querySelectorAll('[data-git-branch]').forEach(select => select.onchange = () =>
        send({action: 'branch', name: data.repositories[Number(select.dataset.gitBranch)].name, branch: select.value}).catch(error => notice(error.message)));
}

async function ftpAccountsView(epoch) {
    const base = boundAccount();
    const endpoint = base + 'ftp';
    const data = await api(endpoint);
    if (!activeView(epoch, base)) return;
    view('FTP Accounts', 'Create FTP logins limited to one folder. Connections must use TLS (explicit FTPS).',
        '<section class="panel">' + (data.available ? `<p>Server: this server’s hostname · Port ${esc(data.port)} · Encryption: <strong>Require explicit FTP over TLS</strong></p>` +
        table(['Login', 'Folder', 'Access', ''], data.accounts.map((item, index) => [`<code>${esc(item.login)}</code>`, `<code>public_html/${esc(item.folder)}</code>`,
            item.write ? 'Read and write' : 'Read only',
            `<button class="subtle" data-ftp-password="${index}">Change password</button> <button class="subtle" data-ftp-delete="${index}">Delete</button>`])) +
        `<h2>Create FTP login</h2><form id="ftp-create">
         <label>Login<div class="prefixed"><span>${esc(data.prefix)}</span><input name="label" required pattern="[a-z0-9][a-z0-9_]{0,15}" maxlength="16"></div></label>
         ${field('folder', 'Folder inside public_html (empty for all of it)', 'text', 'maxlength="200" placeholder="site/uploads"').replace(' required', '')}
         ${passwordFields('ftp')}
         <label><input type="checkbox" name="readonly"> Read only</label>
         <button type="submit">Create login</button></form>`
        : '<p>The server administrator needs to run <code>installer/enable-ftp.sh enable</code> first. Until then, use SFTP Access.</p>') + '</section>');
    if (!data.available) return;
    bindPassword('ftp');
    form('#ftp-create', async fields => {
        const password = checkedPassword(fields);
        if (!password || password.length < 14) throw Error('Enter or generate a password of 14 or more characters.');
        notice((await api(endpoint, {action: 'create', label: fields.label, folder: fields.folder, password, write: !fields.readonly})).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler($('#main'), '[data-ftp-password]', async button => {
        const item = data.accounts[Number(button.dataset.ftpPassword)];
        const password = prompt(`New password for ${item.login} (14 or more characters)`, generatePassword());
        if (password) notice((await api(endpoint, {action: 'password', login: item.login, password})).message);
    });
    actionHandler($('#main'), '[data-ftp-delete]', async button => {
        const item = data.accounts[Number(button.dataset.ftpDelete)];
        if (!await confirmed(`Delete FTP login ${item.login}? Files are kept.`)) return;
        notice((await api(endpoint, {action: 'delete', login: item.login})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function webDiskView(epoch) {
    const base = boundAccount();
    const endpoint = base + 'web-disk';
    const data = await api(endpoint);
    if (!activeView(epoch, base)) return;
    const how = data.url ? `<h2>Connect</h2><table><tbody>
        <tr><th>Windows</th><td>File Explorer → This PC → Map network drive → <code>${esc(data.url)}</code></td></tr>
        <tr><th>macOS</th><td>Finder → Go → Connect to Server → <code>${esc(data.url)}</code></td></tr>
        <tr><th>Linux</th><td>Files → Other Locations → <code>${esc(data.url.replace('https://', 'davs://'))}</code></td></tr></tbody></table>` : '';
    view('Web Disk', 'Open your website files as a network drive over HTTPS (WebDAV).',
        '<section class="panel">' + (!data.available ? '<p>The server administrator needs to run <code>installer/enable-webdisk.sh enable</code> first.</p>' :
        data.enabled ? `<p><span class="badge">On</span> Username <code>${esc(data.username)}</code> · Folder <code>public_html/${esc(data.folder)}</code></p>${how}
            <div class="actions"><button id="webdisk-off" class="subtle">Turn off Web Disk</button></div><h2>Change login</h2>` : '<p>Web Disk is off.</p>') +
        (data.available ? `<form id="webdisk-form">${field('username', 'Username', 'text', `pattern="[a-z][a-z0-9_]{2,31}" maxlength="32" value="${esc(data.username || account.name)}"`)}
            ${field('folder', 'Folder inside public_html (empty for all of it)', 'text', `maxlength="200" value="${esc(data.folder)}"`).replace(' required', '')}
            ${passwordFields('webdisk')}<button type="submit">${data.enabled ? 'Save' : 'Turn on Web Disk'}</button></form>
            <p class="note">Files you add are owned by your hosting account. Locks are advisory, so avoid editing the same file from two computers at once.</p>` : '') + '</section>');
    if (!data.available) return;
    bindPassword('webdisk');
    form('#webdisk-form', async fields => {
        const password = checkedPassword(fields);
        if (!password || password.length < 16) throw Error('Enter or generate a password of 16 or more characters.');
        notice((await api(endpoint, {action: 'enable', username: fields.username, folder: fields.folder, password})).message);
        if (activeView(epoch, base)) await route();
    });
    if ($('#webdisk-off')) actionHandler($('#main'), '#webdisk-off', async () => {
        if (!await confirmed('Turn off Web Disk? Mapped drives stop working; files are kept.')) return;
        notice((await api(endpoint, {action: 'disable'})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function dynamicDnsView(epoch) {
    const base = boundAccount();
    const endpoint = base + 'dynamic-dns';
    const [hosts, picker] = await Promise.all([api(endpoint), websitePicker(base, 'ddns-domain')]);
    if (!activeView(epoch, base)) return;
    const showUrl = (token, label) => {
        const url = `${location.origin}/api/ddns/update?token=${encodeURIComponent(token)}`;
        $('#ddns-secret').innerHTML = `<h2>Update URL for ${esc(label)}</h2><p>Copy it now. It is shown only once.</p><pre class="hosting-log">${esc(url)}</pre>
            <p>Call it from your router’s custom dynamic DNS setting or from a scheduled task, for example:</p>
            <pre class="hosting-log">curl -fsS '${esc(url)}'</pre><p>Add <code>&amp;ip=ADDRESS</code> to set a specific address; otherwise the caller’s public address is used.</p>`;
        $('#ddns-secret').hidden = false;
    };
    view('Dynamic DNS', 'Keep a host name pointed at a changing IP address, such as a home or office connection.',
        `<section class="panel">${table(['Host name', 'Address', 'Last update', ''], hosts.map((item, index) => [
            `<code>${esc(item.label)}.${esc(item.domain)}</code>`, esc(item.last_ip || '—'),
            esc(item.updated ? new Date(item.updated * 1000).toLocaleString() : 'Never'),
            `<button class="subtle" data-ddns-rotate="${index}">New update URL</button> <button class="subtle" data-ddns-remove="${index}">Remove</button>`]))}
        <h2>Add host name</h2><form id="ddns-create"><div class="compact">${field('label', 'Host name', 'text', 'maxlength="63" placeholder="home"')}${picker.html}</div>
        <button type="submit">Create</button></form>
        <p class="note">The domain needs a managed DNS zone that you can edit in Zone Editor. The record is an A or AAAA record with a 60-second TTL.</p></section>
        <section class="panel" id="ddns-secret" hidden></section>`);
    form('#ddns-create', async fields => {
        const result = await api(endpoint, {action: 'create', label: fields.label, domain: $('#ddns-domain').value});
        notice(result.message);
        const created = `${fields.label}.${$('#ddns-domain').value}`;
        await dynamicDnsView(epoch);
        showUrl(result.token, created);
    });
    actionHandler($('#main'), '[data-ddns-rotate]', async button => {
        const item = hosts[Number(button.dataset.ddnsRotate)];
        if (!await confirmed(`Create a new update URL for ${item.label}.${item.domain}? The old URL stops working.`)) return;
        const result = await api(endpoint, {action: 'rotate', id: item.id});
        notice(result.message);
        showUrl(result.token, `${item.label}.${item.domain}`);
    });
    actionHandler($('#main'), '[data-ddns-remove]', async button => {
        const item = hosts[Number(button.dataset.ddnsRemove)];
        if (!await confirmed(`Remove dynamic DNS for ${item.label}.${item.domain}?`)) return;
        notice((await api(endpoint, {action: 'remove', id: item.id})).message);
        if (activeView(epoch, base)) await route();
    });
}

// ---- Email tools added in alpha.33 -------------------------------------------------

async function mailState(base) {
    return api(base + 'mail?tool=rules');
}

function mailUnavailable(state) {
    if (!state.available) return '<p>The server administrator needs to enable managed mail first.</p>';
    if (!state.domains.length) return '<p>Turn on mail for a domain in Email Routing first.</p>';
    return '';
}

async function addressImporterView(epoch) {
    const base = boundAccount();
    const state = await mailState(base);
    if (!activeView(epoch, base)) return;
    const blocked = mailUnavailable(state);
    view('Address Importer', 'Create many mailboxes or forwarders at once from a CSV file.', `<section class="panel">${blocked ||
        `<p>One row per address. Up to 50 rows per file. Mail domains: ${state.domains.map(d => `<code>${esc(d)}</code>`).join(', ')}.</p>
        <pre class="hosting-log">type,address,password_or_target,quota_mib
mailbox,sales@${esc(state.domains[0])},,256
mailbox,support@${esc(state.domains[0])},A-strong-password-here,512
forwarder,info@${esc(state.domains[0])},sales@${esc(state.domains[0])}</pre>
        <p class="muted">Leave a mailbox password empty to generate one. Generated passwords are shown once after the import.</p>
        <form id="importer"><label>CSV file<input type="file" name="file" accept=".csv,text/csv" required></label><button type="submit">Check and import</button></form>
        <div id="import-result"></div>`}</section>`);
    if (blocked) return;
    form('#importer', async (fields, element) => {
        const file = element.elements.file.files[0];
        if (!file || file.size > 200000) throw Error('Choose a CSV file of up to 200 KB.');
        const result = await api(base + 'mail', {action: 'import', content: await file.text()});
        notice(result.message);
        $('#import-result').innerHTML = result.passwords.length ? '<h2>Generated passwords</h2><p>Copy these now. They are not shown again.</p>' +
            table(['Mailbox', 'Password'], result.passwords.map(item => [esc(item.address), `<code>${esc(item.password)}</code>`])) : '';
    });
}

async function mailingListsView(epoch) {
    const base = boundAccount();
    const state = await mailState(base);
    if (!activeView(epoch, base)) return;
    const blocked = mailUnavailable(state);
    const modes = {discussion: 'Discussion: anyone can post', members: 'Members only: members and approved senders can post', announcement: 'Announcement: only approved senders can post'};
    view('Mailing Lists', 'Send one message to everyone on a list.', `<section class="panel">${blocked || table(['List', 'Type', 'Members', ''],
        state.lists.map((item, index) => [`<code>${esc(item.address)}</code>${item.description ? `<br><small>${esc(item.description)}</small>` : ''}`,
            esc(item.mode), esc(item.members.length), `<button class="subtle" data-list-edit="${index}">Edit</button> <button class="subtle" data-list-remove="${index}">Remove</button>`])) +
        `<h2 id="list-heading">Create list</h2><form id="list-form">${field('address', 'List address', 'email', `placeholder="team@${esc(state.domains[0] || 'example.com')}"`)}
         ${field('description', 'Description', 'text', 'maxlength="200"').replace(' required', '')}
         <label>Type<select name="mode">${Object.entries(modes).map(([k, v]) => `<option value="${k}"${k !== 'discussion' && !state.policy_available ? ' disabled' : ''}>${esc(v)}</option>`).join('')}</select></label>
         <label>Members, one address per line<textarea name="members" rows="6" required></textarea></label>
         <label>Approved senders, one per line<textarea name="posters" rows="3"></textarea></label>
         <button type="submit">Save list</button></form>
         <p class="note">${state.policy_available ? 'Posting rules are checked against the sender address when mail arrives.' : 'Members-only and announcement lists need the server’s mail policy service (installer/enable-mail-policy.sh).'}
         Members are not emailed when they are added, and there is no self-service subscribe or archive.</p>`}</section>`);
    if (blocked) return;
    const element = $('#list-form');
    const lines = text => text.split(/[\s,;]+/).map(item => item.trim()).filter(Boolean);
    form('#list-form', async fields => {
        notice((await api(base + 'mail', {action: 'list_save', address: fields.address.trim().toLowerCase(),
            settings: {mode: fields.mode, members: lines(fields.members), posters: lines(fields.posters), description: fields.description}})).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler($('#main'), '[data-list-edit]', async button => {
        const item = state.lists[Number(button.dataset.listEdit)];
        element.elements.address.value = item.address; element.elements.address.readOnly = true;
        element.elements.description.value = item.description || ''; element.elements.mode.value = item.mode;
        element.elements.members.value = item.members.join('\n'); element.elements.posters.value = item.posters.join('\n');
        $('#list-heading').textContent = 'Edit ' + item.address; element.scrollIntoView();
    });
    actionHandler($('#main'), '[data-list-remove]', async button => {
        const item = state.lists[Number(button.dataset.listRemove)];
        if (!await confirmed(`Remove the list ${item.address}? Mail to it will bounce.`)) return;
        notice((await api(base + 'mail', {action: 'list_remove', address: item.address})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function greylistingView(epoch) {
    const base = boundAccount();
    const state = await mailState(base);
    if (!activeView(epoch, base)) return;
    const blocked = mailUnavailable(state) || (!state.policy_available ? '<p>The server administrator needs to run <code>installer/enable-mail-policy.sh enable</code> first.</p>' : '');
    view('Configure Greylisting', 'Ask unknown mail servers to try again later. Real servers retry; much spam does not.', `<section class="panel">${blocked ||
        `<p>Greylisting is <strong>${state.greylisting ? 'on' : 'off'}</strong> for ${state.domains.map(d => `<code>${esc(d)}</code>`).join(', ')}.</p>
         <button id="grey-toggle">${state.greylisting ? 'Turn off greylisting' : 'Turn on greylisting'}</button>
         <p class="note">The first message from a new sender and server is delayed by at least five minutes. After five successful retries a server is trusted and no longer delayed. Mail sent by your own users after signing in is never delayed.</p>`}</section>`);
    if (blocked) return;
    actionHandler($('#main'), '#grey-toggle', async () => {
        notice((await api(base + 'mail', {action: 'greylisting', enabled: !state.greylisting})).message);
        if (activeView(epoch, base)) await route();
    });
}

function mailboxPicker(state, id) {
    return `<label>Mailbox<select id="${id}"><option value="">Choose a mailbox</option>${state.mailboxes.map(m => `<option>${esc(m)}</option>`).join('')}</select></label>`;
}

async function challengeResponseView(epoch) {
    const base = boundAccount();
    const state = await mailState(base);
    if (!activeView(epoch, base)) return;
    const blocked = mailUnavailable(state) || (!state.filters_available ? '<p>The mail filter plugin is not installed. Ask the server administrator to re-run installer/enable-mail.sh.</p>' : '');
    view('Challenge-Response Filter', 'Hold mail from senders you have not approved, and release it with one click.',
        `<section class="panel">${blocked || mailboxPicker(state, 'cr-mailbox') + '<div id="cr-body"></div>'}
         <p class="note">Mail from unknown senders goes to a Held folder instead of the inbox. almaPanel does not email a challenge to the sender: spam usually forges its sender, so challenges would go to innocent people.</p></section>`);
    if (blocked) return;
    const select = $('#cr-mailbox');
    const load = async () => {
        const address = select.value;
        if (!address) { $('#cr-body').replaceChildren(); return; }
        const held = await api(base + 'mail', {action: 'held', address});
        if (!activeView(epoch, base) || select.value !== address) return;
        const hold = held.hold || {enabled: false, allow: []};
        $('#cr-body').innerHTML = `<form id="cr-form"><label><input type="checkbox" name="enabled"${hold.enabled ? ' checked' : ''}> Hold mail from senders not on the allow list</label>
            <label>Allowed senders: addresses or @domain, one per line<textarea name="allow" rows="5">${esc(hold.allow.join('\n'))}</textarea></label><button type="submit">Save</button></form>
            <h2>Held messages</h2>` + (held.messages.length ? `<div class="toolbar"><button id="cr-release" class="subtle">Release selected</button><button id="cr-allow">Release and allow senders</button><button id="cr-delete" class="subtle">Delete selected</button></div>` : '') +
            table(['', 'From', 'Subject', 'Received'], held.messages.map(item => [`<input type="checkbox" data-held="${esc(item.id)}" aria-label="Select message">`,
                esc(item.from), esc(item.subject), esc(new Date(item.received * 1000).toLocaleString())]));
        form('#cr-form', async fields => {
            const allow = (fields.allow || '').split(/\s+/).filter(Boolean);
            notice((await api(base + 'mail', {action: 'hold', address, settings: {enabled: !!fields.enabled, allow}})).message);
            await load();
        });
        const chosen = () => [...document.querySelectorAll('[data-held]:checked')].map(box => box.dataset.held);
        const act = (selector, body) => { if ($(selector)) actionHandler($('#cr-body'), selector, async () => {
            const ids = chosen(); if (!ids.length) throw Error('Select at least one message.');
            if (body.action === 'held_delete' && !await confirmed(`Delete ${ids.length} held messages?`)) return;
            notice((await api(base + 'mail', {...body, address, ids})).message); await load(); }); };
        act('#cr-release', {action: 'held_release'}); act('#cr-allow', {action: 'held_release', allow: true}); act('#cr-delete', {action: 'held_delete'});
    };
    select.onchange = () => load().catch(error => notice(error.message));
}

async function encryptionView(epoch) {
    const base = boundAccount();
    const state = await mailState(base);
    if (!activeView(epoch, base)) return;
    const blocked = mailUnavailable(state);
    view('Encryption', 'Manage OpenPGP keys for your mailboxes.', `<section class="panel">${blocked || mailboxPicker(state, 'enc-mailbox') + '<div id="enc-body"></div>'}
        <p class="note">Keys are stored on the server, protected by your passphrase. Download a key pair to use it in your mail app, such as Thunderbird. Share the public key so others can send you encrypted mail.</p></section>`);
    if (blocked) return;
    const select = $('#enc-mailbox');
    const download = (text, filename) => downloadBlob(new Blob([text], {type: 'application/pgp-keys'}), filename);
    const load = async () => {
        const address = select.value;
        if (!address) { $('#enc-body').replaceChildren(); return; }
        const data = await api(base + 'mail', {action: 'keys', address});
        if (!activeView(epoch, base) || select.value !== address) return;
        $('#enc-body').innerHTML = (data.available ? '' : '<p>GnuPG is not installed on the server.</p>') +
            table(['Key', 'Type', 'Created', 'Expires', ''], data.keys.map((key, index) => [`<code>${esc(key.fingerprint.match(/.{4}/g).join(' '))}</code><br><small>${esc(key.uids.join(', '))}</small>`,
                key.secret ? 'Key pair' : 'Public key', esc(new Date(key.created * 1000).toLocaleDateString()), esc(key.expires ? new Date(key.expires * 1000).toLocaleDateString() : 'Never'),
                `<button class="subtle" data-key-public="${index}">Public key</button>${key.secret ? ` <button class="subtle" data-key-secret="${index}">Key pair</button>` : ''} <button class="subtle" data-key-delete="${index}">Delete</button>`])) +
            `<div class="compact"><form id="enc-generate"><h2>Create key pair</h2>${field('passphrase', 'Passphrase (12 or more characters)', 'password', 'minlength="12" maxlength="128" autocomplete="new-password"')}
              ${field('again', 'Passphrase again', 'password', 'minlength="12" maxlength="128" autocomplete="new-password"')}<button type="submit">Create key pair</button></form>
             <form id="enc-import"><h2>Import a public key</h2><label>Public key block<textarea name="key" rows="6" required placeholder="-----BEGIN PGP PUBLIC KEY BLOCK-----"></textarea></label><button type="submit">Import</button></form></div>`;
        form('#enc-generate', async (fields, element) => {
            if (fields.passphrase !== fields.again) throw Error('The passphrases do not match.');
            element.reset();
            notice((await api(base + 'mail', {action: 'key_generate', address, passphrase: fields.passphrase})).message); await load();
        });
        form('#enc-import', async fields => { notice((await api(base + 'mail', {action: 'key_import', address, key: fields.key})).message); await load(); });
        actionHandler($('#enc-body'), '[data-key-public]', async button => {
            const key = data.keys[Number(button.dataset.keyPublic)];
            download((await api(base + 'mail', {action: 'key_export', address, fingerprint: key.fingerprint})).key, `${address}-${key.fingerprint.slice(-8)}.asc`);
        });
        actionHandler($('#enc-body'), '[data-key-secret]', async button => {
            const key = data.keys[Number(button.dataset.keySecret)];
            const phrase = prompt('Enter the key passphrase to download the key pair. Keep the file private.');
            if (!phrase) return;
            download((await api(base + 'mail', {action: 'key_export', address, fingerprint: key.fingerprint, secret: true, passphrase: phrase})).key, `${address}-${key.fingerprint.slice(-8)}-secret.asc`);
        });
        actionHandler($('#enc-body'), '[data-key-delete]', async button => {
            const key = data.keys[Number(button.dataset.keyDelete)];
            if (!await confirmed(key.secret ? 'Delete this key pair? Mail encrypted to it can no longer be read unless you kept a copy.' : 'Delete this public key?')) return;
            notice((await api(base + 'mail', {action: 'key_delete', address, fingerprint: key.fingerprint})).message); await load();
        });
    };
    select.onchange = () => load().catch(error => notice(error.message));
}

// ---- Security tools added in alpha.33 ----------------------------------------------

async function sshAccessView(epoch) {
    const base = boundAccount();
    const endpoint = base + 'ssh';
    const info = await api(endpoint);
    if (!activeView(epoch, base)) return;
    view('SSH Access', 'Sign in to a jailed shell with an SSH key to run Git, Composer, Node.js and other command-line tools.',
        '<section class="panel">' + (info.available ?
            `<p>Username <code>${esc(info.username)}</code> · Port ${esc(info.port)} · ${info.listen === '127.0.0.1' ? 'Local to the server; reach it through an SSH tunnel.' : 'Connect with this server’s hostname.'}</p>
             <pre class="hosting-log">ssh -p ${esc(info.port)} ${esc(info.username)}@SERVER</pre>` +
            table(['Key', 'Fingerprint', ''], info.keys.map((key, index) => [esc(key.label), `<code>${esc(key.fingerprint)}</code>`, `<button class="subtle" data-ssh-remove="${index}">Remove</button>`])) +
            `<form id="ssh-key">${field('label', 'Key label', 'text', 'maxlength="64"')}<label>OpenSSH Ed25519 public key<textarea name="public_key" rows="3" maxlength="1024" required placeholder="ssh-ed25519 …"></textarea></label><button type="submit">Add key</button></form>
             <p class="note">The shell sees only this account’s public_html and runtime folders. Agent and port forwarding are off. The shell runs with the same permissions as your website’s PHP.</p>`
            : '<p>The server administrator needs to run <code>installer/enable-ssh.sh enable</code> first. SFTP Access offers key-only file transfer.</p>') + '</section>');
    if (!info.available) return;
    form('#ssh-key', async fields => {
        notice((await api(endpoint, {action: 'add', label: fields.label, public_key: fields.public_key.trim()})).message);
        if (activeView(epoch, base)) await route();
    });
    actionHandler($('#main'), '[data-ssh-remove]', async button => {
        const key = info.keys[Number(button.dataset.sshRemove)];
        if (!await confirmed(`Remove SSH key ${key.label}?`)) return;
        notice((await api(endpoint, {action: 'remove', fingerprint: key.fingerprint})).message);
        if (activeView(epoch, base)) await route();
    });
}

async function leechProtectionView(epoch) {
    const base = boundAccount();
    const picker = await websitePicker(base, 'leech-domain');
    if (!activeView(epoch, base)) return;
    view('Leech Protection', 'Lock a protected folder’s login when it is used from too many places.',
        `<section class="panel">${picker.html}<div id="leech-body"></div>
         <p class="note">almaPanel counts the different IP addresses that signed in successfully during the last two hours, checked every five minutes. Add protected folders in Directory Privacy.</p></section>`);
    const select = $('#leech-domain');
    const load = async () => {
        const domain = select.value;
        if (!domain) { $('#leech-body').replaceChildren(); return; }
        const data = await api(base + 'leech?domain=' + encodeURIComponent(domain));
        if (!activeView(epoch, base) || select.value !== domain) return;
        $('#leech-body').innerHTML = data.rules.length ? table(['Folder', 'Login', 'Maximum addresses in 2 hours', 'Status', ''], data.rules.map((rule, index) => [
            `<code>${esc(rule.path)}</code>`, esc(rule.username),
            `<input type="number" min="0" max="50" value="${esc(rule.limit || 0)}" data-leech-limit="${index}" aria-label="Maximum addresses for ${esc(rule.path)}">`,
            rule.locked ? `<span class="badge">Locked ${esc(new Date(rule.locked * 1000).toLocaleString())}</span>` : (rule.limit ? 'Watching' : 'Off'),
            `<button class="subtle" data-leech-save="${index}">Save</button>${rule.locked ? ` <button data-leech-unlock="${index}">Unlock</button>` : ''}`]))
            : '<p>This website has no password-protected folders. <a href="#directory-privacy">Open Directory Privacy</a></p>';
        actionHandler($('#leech-body'), '[data-leech-save]', async button => {
            const index = Number(button.dataset.leechSave);
            const limit = Number($(`[data-leech-limit="${index}"]`).value);
            notice((await api(base + 'leech', {action: 'set', domain, path: data.rules[index].path, limit})).message); await load();
        });
        actionHandler($('#leech-body'), '[data-leech-unlock]', async button => {
            notice((await api(base + 'leech', {action: 'unlock', domain, path: data.rules[Number(button.dataset.leechUnlock)].path})).message); await load();
        });
    };
    select.onchange = () => load().catch(error => notice(error.message));
    if (picker.domains.length === 1) { select.value = picker.domains[0].name; await load(); }
}

async function modSecurityView(epoch) {
    const base = boundAccount();
    const picker = await websitePicker(base, 'modsec-domain');
    if (!activeView(epoch, base)) return;
    view('ModSecurity', 'A web application firewall with the OWASP Core Rule Set blocks common attacks such as SQL injection and cross-site scripting.',
        `<section class="panel">${picker.html}<div id="modsec-body"></div></section>`);
    const select = $('#modsec-domain');
    const load = async () => {
        const domain = select.value;
        if (!domain) { $('#modsec-body').replaceChildren(); return; }
        const data = await api(base + 'modsecurity?domain=' + encodeURIComponent(domain));
        if (!activeView(epoch, base) || select.value !== domain) return;
        if (!data.available) { $('#modsec-body').innerHTML = '<p>The server administrator needs to run <code>installer/enable-modsecurity.sh enable</code> first.</p>'; return; }
        const s = data.settings;
        $('#modsec-body').innerHTML = `<form id="modsec-form"><fieldset class="template-picker"><legend>Protection</legend>
            ${[['off', 'Off'], ['detect', 'Detection only: log attacks, do not block'], ['on', 'On: block attacks']].map(([v, l]) => `<label><input type="radio" name="mode" value="${v}"${s.mode === v ? ' checked' : ''}> ${esc(l)}</label>`).join('')}</fieldset>
            <label>Disabled rule IDs, separated by spaces<input name="rules" value="${esc(s.disabled_rules.join(' '))}" placeholder="942100 920350"></label>
            <button type="submit">Apply</button></form>
            <p class="note">Start with Detection only, check the events below for a few days, and disable any rule that flags normal use of your site before turning blocking on.</p>
            <h2>Recent events</h2>` + table(['Time', 'Client', 'Request', 'Status', 'Rules'], data.events.map(event => [esc(event.time), esc(event.client), `<code>${esc(event.request)}</code>`, esc(event.status),
                event.messages.map(m => `<code>${esc(m.rule)}</code> ${esc(m.message)}`).join('<br>')]));
        form('#modsec-form', async fields => {
            const disabled_rules = (fields.rules || '').split(/[\s,]+/).filter(Boolean);
            notice((await api(base + 'modsecurity', {action: 'set', domain, settings: {mode: fields.mode, disabled_rules}})).message); await load();
        });
    };
    select.onchange = () => load().catch(error => notice(error.message));
    if (picker.domains.length === 1) { select.value = picker.domains[0].name; await load(); }
}

async function malwareScannerView(epoch) {
    const base = boundAccount();
    const endpoint = base + 'malware';
    const data = await api(endpoint);
    if (!activeView(epoch, base)) return;
    const labels = {never: 'No scan yet', running: 'Scanning…', finished: 'Finished', failed: 'The last scan did not finish'};
    view('Malware Scanner', 'Scan website files with ClamAV and move infected files to Trash.',
        '<section class="panel">' + (!data.available ? '<p>The server administrator needs to run <code>installer/enable-malware-scanner.sh</code> first.</p>' :
        `<p><strong>${esc(labels[data.status])}</strong>${data.started ? ' · started ' + esc(new Date(data.started * 1000).toLocaleString()) : ''}</p>
         <div class="toolbar"><button id="mw-scan"${data.status === 'running' ? ' disabled' : ''}>Scan public_html now</button><button id="mw-refresh" class="subtle">Refresh</button>
         <label><input type="checkbox" id="mw-weekly"${data.weekly ? ' checked' : ''}> Scan every week</label></div>` +
        (data.status === 'finished' && !data.findings.length ? '<p>No threats were found.</p>' : '') +
        (data.findings.length ? `<h2>Found ${esc(data.findings.length)} infected files</h2><div class="toolbar"><button id="mw-quarantine">Move selected to Trash</button></div>` +
            table(['', 'File', 'Detection'], data.findings.map((item, index) => [`<input type="checkbox" data-mw="${index}" checked aria-label="Select ${esc(item.path)}">`,
                `<code>public_html/${esc(item.path)}</code>`, esc(item.signature)])) : '') +
        '<p class="note">Scans read files with your account’s permissions at low priority. A detection can be a false positive; files moved to Trash can be restored.</p>') + '</section>');
    if (!data.available) return;
    actionHandler($('#main'), '#mw-scan', async () => { notice((await api(endpoint, {action: 'scan'})).message); if (activeView(epoch, base)) await route(); });
    actionHandler($('#main'), '#mw-refresh', route);
    $('#mw-weekly').onchange = async event => { try { notice((await api(endpoint, {action: 'schedule', weekly: event.target.checked})).message); } catch (error) { notice(error.message); event.target.checked = !event.target.checked; } };
    if ($('#mw-quarantine')) actionHandler($('#main'), '#mw-quarantine', async () => {
        const paths = [...document.querySelectorAll('[data-mw]:checked')].map(box => data.findings[Number(box.dataset.mw)].path);
        if (!paths.length) throw Error('Select at least one file.');
        if (!await confirmed(`Move ${paths.length} files to Trash?`)) return;
        notice((await api(endpoint, {action: 'quarantine', paths})).message); if (activeView(epoch, base)) await route();
    });
    if (data.status === 'running') setTimeout(() => { if (activeView(epoch, base)) route(); }, 15000);
}

// ---- Billing ------------------------------------------------------------------------

function money(amount, currency, places) {
    const value = (Number(amount) / 10 ** places).toLocaleString(undefined, {minimumFractionDigits: places, maximumFractionDigits: places});
    return `${currency} ${value}`;
}

function invoiceDocument(invoice, seller) {
    const m = amount => money(amount, invoice.currency, invoice.exponent);
    return `<article class="invoice"><header><div><h2>${esc(seller.business || 'Invoice')}</h2><p>${esc(seller.address).replace(/\n/g, '<br>')}</p></div>
        <div><h2>${esc(invoice.number)}</h2><p>Issued ${esc(new Date(invoice.created * 1000).toLocaleDateString())}<br>Due ${esc(new Date(invoice.due * 1000).toLocaleDateString())}<br>Account <strong>${esc(invoice.account)}</strong></p></div></header>
        ${table(['Description', 'Amount'], invoice.lines.map(line => [esc(line.description), esc(m(line.amount))]))}
        <dl class="invoice-totals"><dt>Subtotal</dt><dd>${esc(m(invoice.subtotal))}</dd>${invoice.tax ? `<dt>${esc(seller.tax_label || 'Tax')} (${esc(seller.tax_percent)}%)</dt><dd>${esc(m(invoice.tax))}</dd>` : ''}
        <dt>Total</dt><dd><strong>${esc(m(invoice.total))}</strong></dd><dt>Paid</dt><dd>${esc(m(invoice.paid))}</dd><dt>Balance</dt><dd><strong>${esc(m(Math.max(0, invoice.total - invoice.paid)))}</strong></dd></dl>
        <p><span class="badge">${esc(invoice.status === 'unpaid' && invoice.overdue ? 'Overdue' : invoice.status === 'paid' ? 'Paid' : invoice.status === 'cancelled' ? 'Cancelled' : 'Unpaid')}</span></p>
        ${seller.instructions ? `<h3>How to pay</h3><p>${esc(seller.instructions).replace(/\n/g, '<br>')}</p>` : ''}</article>`;
}

function invoiceRows(data, manager) {
    return table(['Invoice', 'Account', 'Total', 'Status', 'Due', ''], data.invoices.map((invoice, index) => [
        esc(invoice.number), esc(invoice.account), esc(money(invoice.total, invoice.currency, invoice.exponent)),
        `<span class="badge">${esc(invoice.status === 'unpaid' && invoice.overdue ? 'Overdue' : invoice.status === 'unpaid' ? 'Unpaid' : invoice.status === 'paid' ? 'Paid' : 'Cancelled')}</span>`,
        esc(new Date(invoice.due * 1000).toLocaleDateString()),
        `<button class="subtle" data-invoice-view="${index}">View</button>` + (manager && invoice.status === 'unpaid' ?
            ` <button class="subtle" data-invoice-pay="${index}">Record payment</button>${invoice.paid ? '' : ` <button class="subtle" data-invoice-cancel="${index}">Cancel</button>`}` : '')]));
}

async function billingView(epoch) {
    const data = await api('/billing');
    if (routeEpoch !== epoch) return;
    const manager = data.role === 'manager';
    const s = data.settings;
    const managerHtml = !manager ? '' : `
        <section class="panel"><h2>Create invoices</h2><div class="compact"><form id="bill-generate"><label>Month<input type="month" name="period" value="${new Date().toISOString().slice(0, 7)}" required></label>
            <button type="submit">Create invoices for priced accounts</button></form>
            <form id="bill-charge"><label>Account<select name="account_id">${data.accounts.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('')}</select></label>
            ${field('description', 'One-off charge', 'text', 'maxlength="200" placeholder="Domain renewal"')}${field('amount', `Amount (${esc(s.currency)})`, 'text', 'inputmode="decimal"')}<button type="submit">Create invoice</button></form></div></section>
        <section class="panel"><h2>Package prices</h2>${table(['Package', `Price (${esc(s.currency)})`, 'Billed', ''], data.packages.map((p, index) => [esc(p.name),
            `<input data-price-amount="${index}" inputmode="decimal" value="${p.price ? esc(Number(p.price.amount) / 10 ** data.exponent) : ''}" aria-label="Price for ${esc(p.name)}" placeholder="Not billed">`,
            `<select data-price-period="${index}"><option value="monthly"${p.price?.period === 'yearly' ? '' : ' selected'}>Monthly</option><option value="yearly"${p.price?.period === 'yearly' ? ' selected' : ''}>Yearly</option></select>`,
            `<button class="subtle" data-price-save="${index}">Save</button>`]))}</section>
        <section class="panel"><h2>Billing details</h2><form id="bill-settings">${field('business', 'Business name', 'text', `maxlength="120" value="${esc(s.business)}"`).replace(' required', '')}
            <label>Address<textarea name="address" rows="3" maxlength="400">${esc(s.address)}</textarea></label>
            <label>How customers pay<textarea name="instructions" rows="3" maxlength="800" placeholder="Bank account, mobile money number or other instructions">${esc(s.instructions)}</textarea></label>
            <div class="compact">${field('currency', 'Currency', 'text', `pattern="[A-Z]{3}" maxlength="3" value="${esc(s.currency)}"`)}${field('due_days', 'Days to pay', 'number', `min="0" max="90" value="${esc(s.due_days)}"`)}
            ${field('tax_label', 'Tax name', 'text', `maxlength="30" value="${esc(s.tax_label)}" placeholder="VAT"`).replace(' required', '')}${field('tax_percent', 'Tax rate (%)', 'text', `value="${esc(s.tax_percent)}"`)}</div>
            <label><input type="checkbox" name="auto_invoice"${s.auto_invoice ? ' checked' : ''}> Create invoices automatically on the first day of each month</label>
            <button type="submit">Save billing details</button></form>
            <p class="note">Payments are recorded by hand when you receive them. Changing the currency does not convert existing prices or invoices. Accounts are never suspended automatically; use Hosting Accounts for overdue accounts.</p></section>`;
    view('Billing', manager ? 'Set package prices, create invoices and record payments for the accounts you manage.' : 'Your hosting invoices and payments.',
        `<section class="panel"><h2>Invoices</h2>${invoiceRows(data, manager)}</section><section class="panel" id="invoice-print" hidden></section>` + managerHtml);
    const scope = $('#main');
    const reload = async message => { notice(message); if (routeEpoch === epoch) await route(); };
    actionHandler(scope, '[data-invoice-view]', async button => {
        const invoice = data.invoices[Number(button.dataset.invoiceView)];
        const panel = $('#invoice-print');
        panel.innerHTML = invoiceDocument(invoice, data.sellers[String(invoice.owner_id)] || {}) +
            (invoice.payments.length ? '<h3>Payments</h3>' + table(['Date', 'Method', 'Reference', 'Amount'], invoice.payments.map(p => [esc(new Date(p.paid_on * 1000).toLocaleDateString()),
                esc(p.method), esc(p.reference), esc(money(p.amount, invoice.currency, invoice.exponent))])) : '') +
            '<div class="actions no-print"><button id="invoice-print-button">Print or save as PDF</button><button id="invoice-close" class="subtle">Close</button></div>';
        panel.hidden = false; panel.scrollIntoView();
        $('#invoice-print-button').onclick = () => { document.body.classList.add('printing-invoice'); window.print(); document.body.classList.remove('printing-invoice'); };
        $('#invoice-close').onclick = () => { panel.hidden = true; };
    });
    if (!manager) return;
    actionHandler(scope, '[data-invoice-pay]', async button => {
        const invoice = data.invoices[Number(button.dataset.invoicePay)];
        const balance = (invoice.total - invoice.paid) / 10 ** invoice.exponent;
        const amount = prompt(`Amount received for ${invoice.number} (${invoice.currency})`, String(balance));
        if (!amount) return;
        const method = prompt('How was it paid? bank transfer, mobile money, card, cash or other', 'mobile money');
        if (!method) return;
        const reference = prompt('Payment reference (optional)', '') || '';
        await reload((await api('/billing', {action: 'pay', invoice_id: invoice.id, amount, method: method.trim().toLowerCase(), reference})).message);
    });
    actionHandler(scope, '[data-invoice-cancel]', async button => {
        const invoice = data.invoices[Number(button.dataset.invoiceCancel)];
        if (await confirmed(`Cancel invoice ${invoice.number}?`)) await reload((await api('/billing', {action: 'cancel', invoice_id: invoice.id})).message);
    });
    actionHandler(scope, '[data-price-save]', async button => {
        const index = Number(button.dataset.priceSave);
        await reload((await api('/billing', {action: 'price', package_id: data.packages[index].id, amount: $(`[data-price-amount="${index}"]`).value.trim(),
            period: $(`[data-price-period="${index}"]`).value})).message);
    });
    form('#bill-generate', async fields => reload((await api('/billing', {action: 'generate', period: fields.period})).message));
    form('#bill-charge', async fields => reload((await api('/billing', {action: 'charge', account_id: Number(fields.account_id), description: fields.description, amount: fields.amount})).message));
    form('#bill-settings', async fields => reload((await api('/billing', {action: 'settings', settings: {business: fields.business, address: fields.address,
        instructions: fields.instructions, currency: fields.currency.toUpperCase(), due_days: Number(fields.due_days), tax_label: fields.tax_label,
        tax_percent: fields.tax_percent, auto_invoice: !!fields.auto_invoice}})).message));
}

// ---- Administration: packages with disk and inode limits ---------------------------

async function packagesView(epoch) {
    const data = await api('/packages');
    if (epoch !== routeEpoch) return;
    const limit = value => value ? Number(value).toLocaleString() : 'Unlimited';
    view('Hosting packages', 'Domain, disk and inode limits for hosting accounts.',
        `<section class="panel">${table(['Name', 'Domains', 'Disk (MiB)', 'Inodes', ''], data.map((item, index) => [esc(item.name), esc(item.max_domains),
            esc(limit(item.disk_mib)), esc(limit(item.inode_limit)), `<button class="subtle" data-package-edit="${index}">Edit</button>`]))}
         <h2 id="package-heading">Create package</h2><form id="package-form"><input type="hidden" name="id">
         <div class="compact">${field('name', 'Package name', 'text', 'maxlength="64"')}${field('max_domains', 'Maximum domains', 'number', 'min="1" max="100" value="3"')}
         ${field('disk_mib', 'Disk limit in MiB (0 = unlimited)', 'number', 'min="0" value="0"')}${field('inode_limit', 'File and folder limit (0 = unlimited)', 'number', 'min="0" value="0"')}</div>
         <button type="submit">Save package</button></form>
         <p class="note">Changing a package applies its limits to every account on it. Disk and inode limits are enforced once the server administrator runs installer/enable-quotas.sh.</p></section>`);
    const element = $('#package-form');
    form('#package-form', async fields => {
        const body = {name: fields.name, max_domains: Number(fields.max_domains), disk_mib: Number(fields.disk_mib), inode_limit: Number(fields.inode_limit)};
        if (fields.id) body.id = Number(fields.id);
        notice((await api('/packages', body)).message);
        await route();
    });
    actionHandler($('#main'), '[data-package-edit]', async button => {
        const item = data[Number(button.dataset.packageEdit)];
        for (const key of ['id', 'name', 'max_domains', 'disk_mib', 'inode_limit']) element.elements[key].value = item[key] ?? 0;
        $('#package-heading').textContent = 'Edit ' + item.name;
        element.scrollIntoView();
    });
}

// ---- Branding ------------------------------------------------------------------------

async function applyBranding() {
    const data = await api('/branding');
    const brand = data.active;
    if (!brand) return;
    document.title = brand.panel_name;
    document.querySelectorAll('.brand-text').forEach(element => { element.textContent = brand.panel_name; });
    document.querySelector('.brand')?.setAttribute('aria-label', brand.panel_name + ' dashboard');
    if (brand.logo_url) document.querySelectorAll('.brand img, .auth-mark img').forEach(image => { image.src = brand.logo_url; });
    // CSSOM custom properties are allowed by the panel CSP; inline style attributes are not.
    document.documentElement.style.setProperty('--blue', brand.color);
    const bottom = document.querySelector('.sidebar-bottom');
    if (bottom && (brand.support_email || brand.support_url)) {
        bottom.innerHTML = `${esc(brand.panel_name)}<br><small>${brand.support_email ? `<a href="mailto:${esc(brand.support_email)}">${esc(brand.support_email)}</a>` : ''}` +
            `${brand.support_email && brand.support_url ? '<br>' : ''}${brand.support_url ? `<a href="${esc(brand.support_url)}" rel="noopener" target="_blank">Support</a>` : ''}</small>`;
    }
}

async function brandingView(epoch) {
    const data = await api('/branding');
    if (epoch !== routeEpoch) return;
    const mine = data.mine || {panel_name: '', color: '#2442d6', support_email: '', support_url: '', logo_url: null};
    const audience = me.role === 'admin' ? 'everyone on this server except customers of resellers with their own branding' : 'you and the customers of the accounts you own';
    view('Branding', `Set the panel name, logo, colour and support contact shown to ${audience}.`,
        `<section class="panel"><form id="brand-form"><div class="compact">${field('panel_name', 'Panel name', 'text', `maxlength="40" value="${esc(mine.panel_name)}"`)}
         <label>Accent colour<input type="color" name="color" value="${esc(mine.color)}"></label>
         ${field('support_email', 'Support email', 'email', `value="${esc(mine.support_email)}"`).replace(' required', '')}
         ${field('support_url', 'Support link', 'url', `value="${esc(mine.support_url)}" placeholder="https://"`).replace(' required', '')}</div>
         <label>Logo (PNG, JPEG or WebP, up to 100 KB, square works best)<input type="file" name="logo" accept="image/png,image/jpeg,image/webp"></label>
         ${mine.logo_url ? `<p><img class="brand-preview" src="${esc(mine.logo_url)}" alt="Current logo"> <label><input type="checkbox" name="remove_logo"> Remove logo</label></p>` : ''}
         <div class="actions"><button type="submit">Save branding</button>${data.mine ? '<button type="button" id="brand-reset" class="subtle">Use the built-in look</button>' : ''}</div></form>
         <p class="note">Copyright notices for almaPanel stay in Support &amp; About.</p></section>`);
    form('#brand-form', async (fields, element) => {
        const body = {panel_name: fields.panel_name, color: fields.color, support_email: fields.support_email, support_url: fields.support_url,
            remove_logo: !!fields.remove_logo};
        const file = element.elements.logo.files[0];
        if (file) {
            if (file.size > 102400) throw Error('Use a logo of up to 100 KB.');
            body.logo = bytesToBase64(new Uint8Array(await file.arrayBuffer()));
        }
        notice((await api('/branding', body)).message);
        await applyBranding();
        await route();
    });
    if ($('#brand-reset')) actionHandler($('#main'), '#brand-reset', async () => {
        if (!await confirmed('Remove your branding?')) return;
        notice((await api('/branding', {action: 'reset'})).message);
        location.reload();
    });
}

// ---- Process Manager -----------------------------------------------------------------

async function processManagerView(epoch) {
    const base = boundAccount();
    const data = await api(base + 'processes');
    if (!activeView(epoch, base)) return;
    view('Process Manager', 'Processes running as this hosting account: websites, apps, cron jobs and shell sessions.',
        `<section class="panel"><div class="toolbar"><button id="proc-refresh" class="subtle">Refresh</button>
         <button id="proc-term">Stop selected</button><button id="proc-kill" class="danger">Force stop selected</button>
         <span class="muted">${esc(data.process_count)} processes · ${esc(sizeText(data.process_rss))} memory</span></div>` +
        table(['', 'PID', 'Command', 'CPU (lifetime)', 'Memory'], data.processes.map(item => [
            `<input type="checkbox" data-pid="${esc(item.pid)}" aria-label="Select process ${esc(item.pid)}">`, esc(item.pid),
            `<code>${esc(item.command || item.name)}</code>`, esc(item.cpu_lifetime_percent + '%'), esc(sizeText(item.rss))])) +
        '<p class="note">Stop asks a process to exit; Force stop ends it immediately. PHP workers and apps are restarted by the server when needed.</p></section>');
    const selected = () => [...document.querySelectorAll('[data-pid]:checked')].map(box => Number(box.dataset.pid));
    const send = async signal => {
        const pids = selected();
        if (!pids.length) throw Error('Select at least one process.');
        if (signal === 'kill' && !await confirmed(`Force stop ${pids.length} processes? Unsaved work in them is lost.`)) return;
        notice((await api(base + 'processes', {action: 'signal', signal, pids})).message);
        setTimeout(() => { if (activeView(epoch, base)) route(); }, 600);
    };
    actionHandler($('#main'), '#proc-refresh', route);
    actionHandler($('#main'), '#proc-term', () => send('term'));
    actionHandler($('#main'), '#proc-kill', () => send('kill'));
}

// ---- Cron Jobs with cron schedules ---------------------------------------------------

async function cronJobsView(epoch) {
    const base = boundAccount();
    const [jobs, legacy] = await Promise.all([api(base + 'cron-jobs'), api(base + 'cron')]);
    if (!activeView(epoch, base)) return;
    const zoneGuess = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    const presets = [['*/15 * * * *', 'Every 15 minutes'], ['0 * * * *', 'Hourly'], ['0 2 * * *', 'Daily at 02:00'], ['0 3 * * 1', 'Mondays at 03:00'], ['0 4 1 * *', 'Monthly on the 1st']];
    view('Cron Jobs', 'Run PHP scripts or shell commands on a cron schedule, as your hosting account.',
        `<section class="panel">${table(['Job', 'Schedule', 'Next run', 'Last run', ''], jobs.map((job, index) => [
            `${job.kind === 'php' ? 'PHP' : 'Command'}: <code>${esc(job.target)}</code>`, `<code>${esc(job.expression)}</code><br><small>${esc(job.timezone)} · ${esc(job.timeout)} s limit</small>`,
            job.enabled ? esc(new Date(job.next_run * 1000).toLocaleString()) : '<span class="badge">Paused</span>', esc(job.last_run ? new Date(job.last_run * 1000).toLocaleString() : 'Never'),
            `<button class="subtle" data-cron-run="${index}">Run now</button> <button class="subtle" data-cron-output="${index}">Output</button> <button class="subtle" data-cron-toggle="${index}">${job.enabled ? 'Pause' : 'Resume'}</button> <button class="subtle" data-cron-delete="${index}">Delete</button>`]))}
         <div id="cron-output"></div>
         <h2>Add cron job</h2><form id="cron-new"><label>Type<select name="kind"><option value="command">Shell command</option><option value="php">PHP script in public_html</option></select></label>
         ${field('target', 'Command or script path', 'text', 'maxlength="1000" placeholder="php artisan schedule:run   or   tasks/report.php"')}
         <div class="compact"><label>Common schedules<select id="cron-preset"><option value="">Custom</option>${presets.map(([value, label]) => `<option value="${esc(value)}">${esc(label)}</option>`).join('')}</select></label>
         ${field('expression', 'Schedule (minute hour day month weekday)', 'text', 'maxlength="100" value="0 2 * * *"')}
         ${field('timezone', 'Time zone', 'text', `maxlength="64" value="${esc(zoneGuess)}"`)}${field('timeout', 'Time limit (seconds)', 'number', 'min="30" max="3600" value="300"')}</div>
         <button type="submit">Add job</button></form>
         <p class="note">Commands start in public_html with up to 512 MiB of memory, and stop when they reach the time limit. A run is skipped while the previous one is still going. Jobs may run at most every five minutes.</p></section>` +
        (legacy.length ? `<section class="panel"><h2>Older interval schedules</h2>${table(['Script', 'Interval', 'Next due', ''], legacy.map((job, index) => [esc(job.path), esc(job.interval_minutes + ' min'),
            esc(new Date(job.next_run * 1000).toLocaleString()), `<button class="subtle" data-legacy-remove="${index}">Remove</button>`]))}</section>` : ''));
    const element = $('#cron-new');
    $('#cron-preset').onchange = event => { if (event.target.value) element.elements.expression.value = event.target.value; };
    form('#cron-new', async fields => {
        notice((await api(base + 'cron-jobs', {action: 'save', kind: fields.kind, target: fields.target.trim(), expression: fields.expression,
            timezone: fields.timezone.trim(), timeout: Number(fields.timeout)})).message);
        if (activeView(epoch, base)) await route();
    });
    const act = (selector, action, confirmText) => actionHandler($('#main'), selector, async button => {
        const job = jobs[Number(button.dataset[Object.keys(button.dataset)[0]])];
        if (confirmText && !await confirmed(confirmText(job))) return;
        const result = await api(base + 'cron-jobs', {action, id: job.id});
        if (action === 'output') {
            $('#cron-output').innerHTML = `<h2>Last output</h2><p class="muted">${result.running ? 'Running now. ' : ''}${result.modified ? 'Written ' + esc(new Date(result.modified * 1000).toLocaleString()) : 'No output yet.'}${result.truncated ? ' Showing the last 64 KiB.' : ''}</p><pre class="hosting-log">${esc(result.output)}</pre>`;
            return;
        }
        notice(result.message);
        if (activeView(epoch, base)) await route();
    });
    act('[data-cron-run]', 'run');
    act('[data-cron-output]', 'output');
    act('[data-cron-toggle]', 'toggle');
    act('[data-cron-delete]', 'delete', job => `Delete the cron job ${job.target}?`);
    actionHandler($('#main'), '[data-legacy-remove]', async button => {
        const item = legacy[Number(button.dataset.legacyRemove)];
        if (!await confirmed(`Remove the schedule for ${item.path}?`)) return;
        notice((await api(base + 'cron', {action: 'delete', id: item.id})).message);
        if (activeView(epoch, base)) await route();
    });
}
