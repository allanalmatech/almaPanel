// Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
'use strict';
// Website Builder and Site Publisher. Original drag-and-drop page builder that
// publishes static HTML into a website's document root through the File Manager API.
// The panel CSP forbids inline styles, so previews use one constructable stylesheet
// and CSS custom properties set through the CSSOM; published pages embed the same CSS.

const BUILDER_CSS = `
.bp-page{--bp-accent:#1167b1;--bp-ink:#1f2933;--bp-bg:#ffffff;--bp-soft:#f2f5f8;--bp-font:system-ui,-apple-system,'Segoe UI',sans-serif;
 font-family:var(--bp-font);color:var(--bp-ink);background:var(--bp-bg);line-height:1.6;margin:0}
.bp-page *{box-sizing:border-box}
.bp-page h1,.bp-page h2,.bp-page h3{font-family:var(--bp-font);letter-spacing:normal;color:inherit}
.bp-section{max-width:960px;margin:0 auto;padding:28px 24px}
.bp-hero{text-align:center;padding:72px 24px;background:var(--bp-soft)}
.bp-hero h1{font-size:clamp(30px,5vw,52px);margin:0 0 12px;line-height:1.15}
.bp-hero p{font-size:19px;margin:0 auto 22px;max-width:640px;opacity:.85}
.bp-heading h2{font-size:30px;margin:0;line-height:1.2}
.bp-text p{margin:0 0 14px;font-size:17px}
.bp-image img{display:block;max-width:100%;height:auto;margin:0 auto;border-radius:8px}
.bp-image figcaption{text-align:center;font-size:14px;opacity:.7;margin-top:8px}
.bp-button{text-align:center}
.bp-btn{display:inline-block;background:var(--bp-accent);color:#fff;text-decoration:none;padding:12px 26px;border-radius:6px;font-weight:600}
.bp-btn:hover{filter:brightness(.92)}
.bp-columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:24px}
.bp-columns h3{margin:0 0 8px;font-size:20px}
.bp-columns p{margin:0}
.bp-divider hr{border:0;border-top:1px solid currentColor;opacity:.15;margin:0}
.bp-spacer{height:48px;padding:0}
.bp-contact{text-align:center;background:var(--bp-soft);border-radius:10px}
.bp-contact a{color:var(--bp-accent)}
.bp-footer{text-align:center;font-size:14px;opacity:.7;padding:32px 24px}
`;

const BLOCKS = {
    hero: {label: 'Hero', fields: {title: 'Welcome', text: 'A short sentence about what you do.', button: 'Get in touch', link: '#contact'}},
    heading: {label: 'Heading', fields: {text: 'Section title'}},
    text: {label: 'Text', fields: {text: 'Write a paragraph here.\n\nLeave an empty line to start a new paragraph.'}},
    image: {label: 'Image', fields: {src: 'images/photo.jpg', alt: 'Describe the picture', caption: ''}},
    button: {label: 'Button', fields: {button: 'Learn more', link: 'https://'}},
    columns: {label: 'Three columns', fields: {one: 'First point', one_text: 'A short description.', two: 'Second point', two_text: 'A short description.', three: 'Third point', three_text: 'A short description.'}},
    divider: {label: 'Divider', fields: {}},
    spacer: {label: 'Spacer', fields: {}},
    contact: {label: 'Contact', fields: {title: 'Contact us', email: 'hello@example.com', phone: '', address: ''}},
    footer: {label: 'Footer', fields: {text: '© ' + new Date().getFullYear() + ' Your name'}}
};

const FIELD_LABELS = {title: 'Title', text: 'Text', button: 'Button text', link: 'Link', src: 'Image address', alt: 'Description for screen readers',
    caption: 'Caption', one: 'Column 1 title', one_text: 'Column 1 text', two: 'Column 2 title', two_text: 'Column 2 text',
    three: 'Column 3 title', three_text: 'Column 3 text', email: 'Email', phone: 'Phone', address: 'Address'};
const MULTILINE = new Set(['text', 'one_text', 'two_text', 'three_text', 'address']);
const FONTS = {'System sans-serif': "system-ui,-apple-system,'Segoe UI',sans-serif", 'Serif': "Georgia,'Times New Roman',serif",
    'Rounded': "'Trebuchet MS','Segoe UI',sans-serif", 'Monospace': 'ui-monospace,Menlo,Consolas,monospace'};

function safeLink(value) {
    const text = String(value || '').trim();
    if (/^(https?:\/\/|mailto:|tel:)/i.test(text) || /^#[A-Za-z0-9_-]*$/.test(text)) return text;
    if (/^[A-Za-z0-9_][A-Za-z0-9_./-]*$/.test(text) && !text.includes('..')) return text;
    return '#';
}

function paragraphs(text) {
    return String(text || '').split(/\n\s*\n/).filter(Boolean).map(part => `<p>${esc(part).replace(/\n/g, '<br>')}</p>`).join('');
}

function blockHtml(block) {
    const f = block.fields;
    switch (block.type) {
    case 'hero': return `<section class="bp-hero"><h1>${esc(f.title)}</h1><p>${esc(f.text)}</p>${f.button ? `<a class="bp-btn" href="${esc(safeLink(f.link))}">${esc(f.button)}</a>` : ''}</section>`;
    case 'heading': return `<section class="bp-section bp-heading"><h2>${esc(f.text)}</h2></section>`;
    case 'text': return `<section class="bp-section bp-text">${paragraphs(f.text)}</section>`;
    case 'image': return `<figure class="bp-section bp-image"><img src="${esc(safeLink(f.src))}" alt="${esc(f.alt)}" loading="lazy">${f.caption ? `<figcaption>${esc(f.caption)}</figcaption>` : ''}</figure>`;
    case 'button': return `<section class="bp-section bp-button"><a class="bp-btn" href="${esc(safeLink(f.link))}">${esc(f.button)}</a></section>`;
    case 'columns': return `<section class="bp-section bp-columns">${['one', 'two', 'three'].map(k => `<div><h3>${esc(f[k])}</h3><p>${esc(f[k + '_text'])}</p></div>`).join('')}</section>`;
    case 'divider': return '<section class="bp-section bp-divider"><hr></section>';
    case 'spacer': return '<div class="bp-spacer" aria-hidden="true"></div>';
    case 'contact': return `<section class="bp-section bp-contact" id="contact"><h2>${esc(f.title)}</h2>${f.email ? `<p><a href="mailto:${esc(f.email)}">${esc(f.email)}</a></p>` : ''}${f.phone ? `<p><a href="tel:${esc(f.phone.replace(/[^0-9+]/g, ''))}">${esc(f.phone)}</a></p>` : ''}${f.address ? paragraphs(f.address) : ''}</section>`;
    case 'footer': return `<footer class="bp-footer">${esc(f.text)}</footer>`;
    default: return '';
    }
}

function themeVars(theme) {
    return {'--bp-accent': theme.accent, '--bp-ink': theme.ink, '--bp-bg': theme.background, '--bp-soft': theme.soft, '--bp-font': FONTS[theme.font] || FONTS['System sans-serif']};
}

function pageDocument(project, page) {
    const vars = Object.entries(themeVars(project.theme)).map(([k, v]) => `${k}:${v}`).join(';');
    const color = value => /^#[0-9a-fA-F]{6}$/.test(value);
    if (!Object.values(project.theme).slice(0, 4).every(color)) throw Error('Choose valid theme colors.');
    return `<!DOCTYPE html>\n<html lang="${esc(project.language || 'en')}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(page.title || project.name)}</title><meta name="description" content="${esc(page.description || '')}">
<style>${BUILDER_CSS}.bp-page{${vars}}body{margin:0}</style></head>
<body class="bp-page">${page.blocks.map(blockHtml).join('\n')}</body></html>\n`;
}

const DEFAULT_THEME = {accent: '#1167b1', ink: '#1f2933', background: '#ffffff', soft: '#f2f5f8', font: 'System sans-serif'};
const newBlock = type => ({id: crypto.getRandomValues(new Uint32Array(1))[0].toString(36), type, fields: {...BLOCKS[type].fields}});

const TEMPLATES = {
    'coming-soon': {label: 'Coming soon', fields: ['title', 'tagline', 'email'], build: v => [
        {type: 'hero', fields: {title: v.title, text: v.tagline, button: v.email ? 'Email us' : '', link: v.email ? 'mailto:' + v.email : '#'}},
        {type: 'footer', fields: {text: `© ${new Date().getFullYear()} ${v.title}`}}]},
    'business': {label: 'Small business', fields: ['title', 'tagline', 'about', 'email', 'phone', 'address'], build: v => [
        {type: 'hero', fields: {title: v.title, text: v.tagline, button: 'Contact us', link: '#contact'}},
        {type: 'heading', fields: {text: 'About us'}}, {type: 'text', fields: {text: v.about}},
        {type: 'columns', fields: {one: 'Quality', one_text: 'Careful work on every job.', two: 'Local', two_text: 'Serving our community.', three: 'Friendly', three_text: 'Ask us anything.'}},
        {type: 'contact', fields: {title: 'Contact us', email: v.email, phone: v.phone, address: v.address}},
        {type: 'footer', fields: {text: `© ${new Date().getFullYear()} ${v.title}`}}]},
    'personal': {label: 'Personal page', fields: ['title', 'tagline', 'about', 'email'], build: v => [
        {type: 'hero', fields: {title: v.title, text: v.tagline, button: '', link: '#'}},
        {type: 'text', fields: {text: v.about}},
        {type: 'contact', fields: {title: 'Say hello', email: v.email, phone: '', address: ''}},
        {type: 'footer', fields: {text: `© ${new Date().getFullYear()} ${v.title}`}}]},
    'maintenance': {label: 'Under maintenance', fields: ['title', 'tagline'], build: v => [
        {type: 'spacer', fields: {}}, {type: 'hero', fields: {title: v.title, text: v.tagline, button: '', link: '#'}}]}
};
const TEMPLATE_FIELDS = {title: ['Site name', 'My website'], tagline: ['Tagline', 'We are getting something special ready.'],
    about: ['About text', 'Tell visitors who you are and what you offer.'], email: ['Contact email', ''], phone: ['Phone', ''], address: ['Address', '']};

function templateProject(key, values) {
    const blocks = TEMPLATES[key].build(values).map(item => ({...newBlock(item.type), fields: {...BLOCKS[item.type].fields, ...item.fields}}));
    return {version: 1, name: values.title || 'Website', theme: {...DEFAULT_THEME}, pages: {index: {title: values.title, description: values.tagline || '', blocks}}};
}

let builderSheet = null;
function useBuilderStyles() {
    if (builderSheet) return;
    builderSheet = new CSSStyleSheet();
    builderSheet.replaceSync(BUILDER_CSS);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, builderSheet];
}

function applyTheme(element, theme) {
    Object.entries(themeVars(theme)).forEach(([key, value]) => element.style.setProperty(key, value));
}

// Locate a website's document root from the TLS/site listing.
async function websiteRoots(base) {
    const listing = await api(base + 'tls');
    return listing.sites.filter(site => (site.kind || 'site') === 'site' && !site.proxy_app).map(site => ({name: site.name, root: site.root || ''}));
}

async function publishFile(base, path, html, {overwrite, known = false}) {
    const files = base + 'files';
    const content = bytesToBase64(new TextEncoder().encode(html));
    if (known) return api(files, {action: 'write', path, content});
    try {
        return await api(files, {action: 'write', path, content, create_only: true});
    } catch (error) {
        if (!overwrite || !/exists/i.test(error.message)) throw error;
        if (!await confirmed(`${path} already exists. Move it to Trash and publish the new page?`)) throw Error('Publishing cancelled.');
        await api(files, {action: 'trash', path});
        return api(files, {action: 'write', path, content, create_only: true});
    }
}

async function sitePublisherView(epoch) {
    const base = boundAccount();
    const sites = await websiteRoots(base);
    if (!activeView(epoch, base)) return;
    useBuilderStyles();
    view('Site Publisher', 'Publish a simple starter page in minutes. Customize it later in Website Builder.',
        `<section class="panel"><form id="publisher"><label>Website<select name="site">${sites.map((site, i) => `<option value="${i}">${esc(site.name)}${site.root ? ' (' + esc(site.root) + ')' : ''}</option>`).join('')}</select></label>
        <fieldset class="template-picker"><legend>Template</legend>${Object.entries(TEMPLATES).map(([key, t], i) => `<label><input type="radio" name="template" value="${key}"${i ? '' : ' checked'}> ${esc(t.label)}</label>`).join('')}</fieldset>
        <div id="publisher-fields" class="compact"></div>
        <div class="compact"><label>Accent color<input type="color" name="accent" value="${DEFAULT_THEME.accent}"></label><label>Font<select name="font">${Object.keys(FONTS).map(f => `<option>${esc(f)}</option>`).join('')}</select></label></div>
        <div class="actions"><button type="submit">Publish index.html</button><button type="button" id="publisher-customize" class="subtle">Customize in Website Builder</button></div></form></section>
        <section class="panel"><h2>Preview</h2><div id="publisher-preview" class="builder-preview bp-page"></div></section>`);
    if (!sites.length) { $('#publisher').innerHTML = '<p>Add a website in Domains first.</p>'; return; }
    const element = $('#publisher');
    const values = () => Object.fromEntries(TEMPLATES[element.elements.template.value].fields.map(key => [key, element.elements[key]?.value || '']));
    const project = () => { const p = templateProject(element.elements.template.value, values()); p.theme.accent = element.elements.accent.value; p.theme.font = element.elements.font.value; return p; };
    const preview = () => { const p = project(); const box = $('#publisher-preview'); applyTheme(box, p.theme); box.innerHTML = p.pages.index.blocks.map(blockHtml).join(''); };
    const fields = () => {
        const keep = Object.fromEntries([...element.querySelectorAll('#publisher-fields [name]')].map(input => [input.name, input.value]));
        $('#publisher-fields').innerHTML = TEMPLATES[element.elements.template.value].fields.map(key => {
            const [label, placeholder] = TEMPLATE_FIELDS[key];
            const value = esc(keep[key] ?? placeholder);
            return MULTILINE.has(key) || key === 'about' ? `<label>${esc(label)}<textarea name="${key}" rows="3" maxlength="2000">${value}</textarea></label>`
                : `<label>${esc(label)}<input name="${key}" maxlength="200" value="${value}"${key === 'email' ? ' type="email"' : ''}></label>`;
        }).join('');
        preview();
    };
    element.querySelectorAll('[name=template]').forEach(input => input.onchange = fields);
    element.oninput = preview;
    $('#publisher-preview').onclick = event => { if (event.target.closest('a')) event.preventDefault(); };
    fields();
    $('#publisher-customize').onclick = () => { builderDraft = project(); builderDraftSite = sites[Number(element.elements.site.value)].name; location.hash = 'website-builder'; };
    form('#publisher', async () => {
        const site = sites[Number(element.elements.site.value)];
        const p = project();
        const path = (site.root ? site.root + '/' : '') + 'index.html';
        await publishFile(base, path, pageDocument(p, p.pages.index), {overwrite: true});
        notice(`Published https://${site.name}/`);
    });
}

let builderDraft = null, builderDraftSite = null;
const PROJECT_FILE = '.almapanel-builder.json';

async function websiteBuilderView(epoch) {
    const base = boundAccount();
    const sites = await websiteRoots(base);
    if (!activeView(epoch, base)) return;
    useBuilderStyles();
    if (!sites.length) { view('Website Builder', 'Design pages with a drag-and-drop editor.', '<section class="panel"><p>Add a website in Domains first.</p></section>'); return; }
    let site = sites.find(s => s.name === builderDraftSite) || sites[0];
    let project = builderDraft || null, pageName = 'index', selected = null, dirty = !!builderDraft;
    builderDraft = null; builderDraftSite = null;
    const projectPath = () => (site.root ? site.root + '/' : '') + PROJECT_FILE;
    const load = async () => {
        try {
            const listing = await api(base + 'files', {action: 'list', path: site.root || '', include_hidden: true});
            if (!listing.some(entry => entry.name === PROJECT_FILE && entry.regular)) throw Error('No saved project yet.');
            const result = await api(base + 'files', {action: 'read', path: projectPath()});
            const data = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(result.content), c => c.charCodeAt(0))));
            if (data.version !== 1 || typeof data.pages !== 'object') throw Error('Unsupported project file.');
            return data;
        } catch (error) {
            return {version: 1, name: site.name, theme: {...DEFAULT_THEME}, pages: {index: {title: site.name, description: '', blocks: [newBlock('hero'), newBlock('text'), newBlock('footer')]}}};
        }
    };
    if (!project) project = await load();
    if (!activeView(epoch, base)) return;
    view('Website Builder', 'Drag blocks onto the page, edit them, then publish static HTML to your website.',
        `<div class="builder"><aside class="builder-side panel"><label>Website<select id="b-site">${sites.map(s => `<option${s === site ? ' selected' : ''}>${esc(s.name)}</option>`).join('')}</select></label>
          <label>Page<select id="b-page"></select></label><div class="actions"><button type="button" class="subtle" id="b-page-add">Add page</button><button type="button" class="subtle" id="b-page-del">Delete page</button></div>
          <h2>Blocks</h2><p class="muted">Drag a block onto the page, or select it and press Enter.</p>
          <div class="builder-palette">${Object.entries(BLOCKS).map(([type, b]) => `<button type="button" draggable="true" class="subtle" data-add="${type}">${esc(b.label)}</button>`).join('')}</div>
          <h2>Theme</h2><div class="compact">${['accent', 'ink', 'background', 'soft'].map(k => `<label>${{accent: 'Accent', ink: 'Text', background: 'Background', soft: 'Panels'}[k]}<input type="color" data-theme="${k}"></label>`).join('')}</div>
          <label>Font<select data-theme="font">${Object.keys(FONTS).map(f => `<option>${esc(f)}</option>`).join('')}</select></label>
          <div id="b-props"></div></aside>
        <section class="builder-main"><div class="toolbar"><label>Page title<input id="b-title" maxlength="120"></label><button id="b-save" class="subtle">Save draft</button><button id="b-publish">Publish page</button><span id="b-status" class="muted" role="status"></span></div>
          <div id="b-canvas" class="builder-canvas bp-page" aria-label="Page canvas"></div></section></div>`);
    const canvas = $('#b-canvas');
    const page = () => project.pages[pageName];
    const status = text => { $('#b-status').textContent = text; };
    const markDirty = () => { dirty = true; status('Unsaved changes'); };
    const pages = () => { $('#b-page').innerHTML = Object.keys(project.pages).map(p => `<option${p === pageName ? ' selected' : ''}>${esc(p)}</option>`).join(''); $('#b-title').value = page().title || ''; };
    const insert = (type, index) => { const block = newBlock(type); page().blocks.splice(index ?? page().blocks.length, 0, block); selected = block.id; markDirty(); render(); };
    const render = () => {
        applyTheme(canvas, project.theme);
        document.querySelectorAll('[data-theme]').forEach(input => { input.value = project.theme[input.dataset.theme]; });
        canvas.innerHTML = page().blocks.map((block, i) => `<div class="builder-block${block.id === selected ? ' selected' : ''}" draggable="true" tabindex="0" data-index="${i}" aria-label="${esc(BLOCKS[block.type].label)} block">
            <div class="builder-tools"><span>${esc(BLOCKS[block.type].label)}</span><button type="button" data-move="-1" aria-label="Move up">↑</button><button type="button" data-move="1" aria-label="Move down">↓</button><button type="button" data-copy aria-label="Duplicate">⧉</button><button type="button" data-delete aria-label="Delete">✕</button></div>
            ${blockHtml(block)}</div>`).join('') || '<p class="builder-empty">Drag blocks here.</p>';
        const block = page().blocks.find(b => b.id === selected);
        $('#b-props').innerHTML = block ? `<h2>${esc(BLOCKS[block.type].label)}</h2>` + Object.keys(block.fields).map(key => MULTILINE.has(key)
            ? `<label>${esc(FIELD_LABELS[key])}<textarea data-field="${key}" rows="4" maxlength="5000">${esc(block.fields[key])}</textarea></label>`
            : `<label>${esc(FIELD_LABELS[key])}<input data-field="${key}" maxlength="500" value="${esc(block.fields[key])}"></label>`).join('') +
            (block.type === 'image' ? '<p class="muted">Upload pictures with File Manager, then enter their path, such as images/photo.jpg.</p>' : '') : '<p class="muted">Select a block to edit it.</p>';
        $('#b-props').querySelectorAll('[data-field]').forEach(input => input.oninput = () => {
            block.fields[input.dataset.field] = input.value; markDirty();
            const holder = canvas.querySelector(`[data-index="${page().blocks.indexOf(block)}"]`);
            holder.innerHTML = holder.firstElementChild.outerHTML + blockHtml(block); bindTools();
        });
        bindTools();
    };
    let dragging = null;
    const bindTools = () => {
        canvas.querySelectorAll('.builder-block').forEach(holder => {
            const index = Number(holder.dataset.index);
            holder.onclick = event => { if (event.target.closest('a')) event.preventDefault(); if (event.target.closest('button')) return; selected = page().blocks[index].id; render(); };
            holder.onkeydown = event => { if (event.key === 'Delete' && event.target === holder) holder.querySelector('[data-delete]').click(); };
            holder.ondragstart = event => { dragging = {from: index}; event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', 'block'); };
            holder.querySelector('[data-move="-1"]').onclick = () => move(index, index - 1);
            holder.querySelector('[data-move="1"]').onclick = () => move(index, index + 1);
            holder.querySelector('[data-copy]').onclick = () => { const copy = {...structuredClone(page().blocks[index]), id: newBlock('divider').id}; page().blocks.splice(index + 1, 0, copy); selected = copy.id; markDirty(); render(); };
            holder.querySelector('[data-delete]').onclick = () => { page().blocks.splice(index, 1); selected = null; markDirty(); render(); };
        });
    };
    const move = (from, to) => { const blocks = page().blocks; if (to < 0 || to >= blocks.length) return; blocks.splice(to, 0, blocks.splice(from, 1)[0]); markDirty(); render(); };
    const dropIndex = event => { const target = event.target.closest('.builder-block'); if (!target) return page().blocks.length; const box = target.getBoundingClientRect(); return Number(target.dataset.index) + (event.clientY > box.top + box.height / 2 ? 1 : 0); };
    canvas.ondragover = event => { event.preventDefault(); canvas.classList.add('dropping'); };
    canvas.ondragleave = () => canvas.classList.remove('dropping');
    canvas.ondrop = event => {
        event.preventDefault(); canvas.classList.remove('dropping');
        const index = dropIndex(event);
        if (dragging?.type) insert(dragging.type, index);
        else if (dragging?.from !== undefined) move(dragging.from, index > dragging.from ? index - 1 : index);
        dragging = null;
    };
    document.querySelectorAll('[data-add]').forEach(button => {
        button.ondragstart = event => { dragging = {type: button.dataset.add}; event.dataTransfer.setData('text/plain', button.dataset.add); };
        button.onclick = () => insert(button.dataset.add);
    });
    document.querySelectorAll('[data-theme]').forEach(input => input.oninput = () => { project.theme[input.dataset.theme] = input.value; markDirty(); applyTheme(canvas, project.theme); });
    $('#b-title').oninput = () => { page().title = $('#b-title').value; markDirty(); };
    $('#b-page').onchange = () => { pageName = $('#b-page').value; selected = null; pages(); render(); };
    $('#b-page-add').onclick = () => {
        const name = (prompt('New page name (letters, numbers and hyphens), for example about') || '').trim().toLowerCase();
        if (!name) return;
        if (!/^[a-z0-9][a-z0-9-]{0,40}$/.test(name) || project.pages[name]) { notice('Use a new page name with letters, numbers and hyphens.'); return; }
        if (Object.keys(project.pages).length >= 20) { notice('A project can have up to 20 pages.'); return; }
        project.pages[name] = {title: name, description: '', blocks: [newBlock('heading'), newBlock('text')]};
        pageName = name; markDirty(); pages(); render();
    };
    $('#b-page-del').onclick = async () => {
        if (pageName === 'index') { notice('The home page cannot be deleted.'); return; }
        if (!await confirmed(`Delete the ${pageName} page from this project? Published files are not removed.`)) return;
        delete project.pages[pageName]; pageName = 'index'; markDirty(); pages(); render();
    };
    $('#b-site').onchange = async () => {
        if (dirty && !await confirmed('Discard unsaved changes and open another website?')) { $('#b-site').value = site.name; return; }
        site = sites.find(s => s.name === $('#b-site').value); project = await load(); pageName = 'index'; selected = null; dirty = false; status(''); pages(); render();
    };
    const saveDraft = async () => {
        const json = JSON.stringify(project);
        if (json.length > 900000) throw Error('The project is too large to save.');
        await api(base + 'files', {action: 'write', path: projectPath(), content: bytesToBase64(new TextEncoder().encode(json))});
        dirty = false; status('Draft saved');
    };
    actionHandler($('#main'), '#b-save', saveDraft);
    actionHandler($('#main'), '#b-publish', async () => {
        const html = pageDocument(project, page());
        await saveDraft();
        const file = (site.root ? site.root + '/' : '') + pageName + '.html';
        project.published = project.published || {};
        await publishFile(base, file, html, {overwrite: true, known: project.published[pageName] === file});
        project.published[pageName] = file;
        await saveDraft();
        status('Published');
        notice(`Published https://${site.name}/${pageName === 'index' ? '' : pageName + '.html'}`);
    });
    pages(); render(); if (dirty) status('Unsaved changes');
}
