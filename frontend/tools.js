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
