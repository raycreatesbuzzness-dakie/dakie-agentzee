// Dakie Agent-zee UI
import { Office, FLOORS } from './office.js';
import { Brain3D } from './brain3d.js';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const PH = 'Asia/Manila';
const fmtTime = (t) => new Intl.DateTimeFormat('en-US', { timeZone: PH, hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(t * 1000));
const fmtDate = (t) => new Intl.DateTimeFormat('en-US', { timeZone: PH, month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(t * 1000));
const ago = (t) => { const s = Date.now() / 1000 - t; return s < 45 ? 'just now' : s < 3600 ? `${Math.round(s / 60)}m ago` : s < 86400 ? `${Math.round(s / 3600)}h ago` : fmtDate(t); };
const gb = (b) => (b / 1e9).toFixed(1) + ' GB';
const M = (v) => v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : v >= 1e3 ? (v / 1e3).toFixed(0) + 'K' : String(v || 0);

async function api(path, method = 'GET', body) {
  const r = await fetch(path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function toast(msg, ms = 3200) { const t = $('#toast'); t.textContent = msg; t.classList.remove('hidden'); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.add('hidden'), ms); }
async function act(fn, ok) { try { const r = await fn(); if (ok) toast(ok); return r; } catch (e) { toast('⚠️ ' + e.message, 6000); throw e; } }

const S = { st: null, view: 'office', sel: 'dakie', feed: 'all', office: null, featured: null, brainSel: null, brainDocs: [],
  kodahSel: null, kodahLive: {}, sess: {}, logs: {}, search: '', reports: [], research: null, cleanup: null, projects: null };
window.__S = S;
const agentById = (id) => (S.st?.agents || []).find((a) => a.id === id);
const avatarOf = (id) => { const a = agentById(id); return a?.avatar || '/assets/agents/dakie.png'; };
const nameOf = (id) => id === 'owner' ? 'YOU' : (agentById(id)?.nickname || agentById(id)?.name || String(id).toUpperCase());

// ------------------------------------------------------------------ markdown (small, safe)
function md(src) {
  const lines = String(src || '').replace(/\r/g, '').split('\n'); const out = []; let i = 0;
  const inline = (s) => esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|\W)\*([^*\n]+)\*/g, '$1<i>$2</i>')
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>').replace(/(^|\s)(https?:\/\/[^\s<]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
  while (i < lines.length) {
    const l = lines[i];
    if (l.startsWith('```')) { const buf = []; i++; while (i < lines.length && !lines[i].startsWith('```')) buf.push(lines[i++]); i++; out.push(`<pre><code>${esc(buf.join('\n'))}</code></pre>`); continue; }
    const h = l.match(/^(#{1,4})\s+(.*)/); if (h) { out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue; }
    if (/^\|.*\|\s*$/.test(l)) { const rows = []; while (i < lines.length && /^\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
      const cells = (r) => r.trim().slice(1, -1).split('|').map((c) => c.trim());
      const body = rows.filter((r) => !/^\|[\s:|-]+\|$/.test(r.trim()));
      out.push('<table>' + body.map((r, k) => '<tr>' + cells(r).map((c) => k === 0 ? `<th>${inline(c)}</th>` : `<td>${inline(c)}</td>`).join('') + '</tr>').join('') + '</table>'); continue; }
    if (/^\s*([-*]|\d+\.)\s+/.test(l)) { const ord = /^\s*\d+\./.test(l); const items = [];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*]|\d+\.)\s+/, ''));
      out.push(`<${ord ? 'ol' : 'ul'}>` + items.map((x) => `<li>${inline(x)}</li>`).join('') + `</${ord ? 'ol' : 'ul'}>`); continue; }
    if (l.startsWith('>')) { out.push(`<blockquote>${inline(l.replace(/^>\s?/, ''))}</blockquote>`); i++; continue; }
    if (!l.trim()) { i++; continue; }
    const para = [l]; i++; while (i < lines.length && lines[i].trim() && !/^(#|```|\||\s*[-*]\s|\s*\d+\.\s|>)/.test(lines[i])) para.push(lines[i++]);
    out.push(`<p>${inline(para.join(' '))}</p>`);
  }
  return out.join('\n');
}

// ------------------------------------------------------------------ boot + live events
async function boot() {
  S.st = await api('/api/state');
  window.addEventListener('hashchange', route);
  $$('[data-go]').forEach((b) => b.addEventListener('click', () => { location.hash = '#/' + b.dataset.go; }));
  $('#mode3d').addEventListener('click', (e) => { const m = e.target.dataset.m; if (!m) return; $$('#mode3d button').forEach((b) => b.classList.toggle('on', b.dataset.m === m)); S.office?.setMode3D(m === '3d'); });
  $('#shift').addEventListener('click', () => { const o = S.office; if (!o) return; const order = ['auto', 'day', 'night']; o.setDayMode(order[(order.indexOf(o.dayMode) + 1) % 3]); });
  $('#modal').addEventListener('click', (e) => { if (e.target.id === 'modal') closeModal(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeModal(); });
  setInterval(tickClock, 1000); tickClock();
  applyTheme(phShift()); setInterval(() => { if (!S.office || S.office.dayMode === 'auto') applyTheme(phShift()); }, 60_000);
  connect(); route(); badges();
}
// UI theme follows the shift: day = golden yellow + white, night = golden yellow + black (PH time, 6:00–18:00 is day)
function phShift() { const h = Number(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Manila', hour: 'numeric', hour12: false }).format(new Date())) % 24; return h < 6 || h >= 18 ? 'night' : 'day'; }
function applyTheme(s) { document.body.classList.toggle('day', s === 'day'); }
function tickClock() {
  $('#clock').textContent = new Intl.DateTimeFormat('en-US', { timeZone: PH, hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true }).format(new Date()) + ' PH';
}
function connect() {
  const es = new EventSource('/api/events');
  es.onmessage = (e) => { try { onEvent(JSON.parse(e.data)); } catch (err) { console.error(err); } };
  es.onerror = () => { $('#clock').style.borderColor = '#ff5a4e'; };
  es.onopen = () => { $('#clock').style.borderColor = ''; };
}
let _rt = null;
function soon(fn, ms = 250) { clearTimeout(soon[fn.name]); soon[fn.name] = setTimeout(fn, ms); }
function onEvent({ type, data }) {
  const st = S.st;
  if (type === 'activity') { st.activity.unshift(data); st.activity = st.activity.slice(0, 200); if (data.agent !== 'owner') S.featured = data.agent; soon(renderSides); if (S.view === 'reports') soon(render); }
  else if (type === 'status') { const a = agentById(data.id); if (a) a.live = data; S.office?.setStatus(data.id, data); soon(renderSides); }
  else if (type === 'say') { S.office?.say(data.id, data.text); if (/Approved/.test(data.text)) S.office?.wave(data.id); }
  else if (type === 'approvals' || type === 'approval') { refreshApprovals(); }
  else if (type === 'job') { const i = st.jobs.findIndex((j) => j.id === data.id); if (i >= 0) st.jobs[i] = data; else st.jobs.push(data); if (S.view === 'workflow' || S.view === 'edith' || S.view === 'poseo') soon(render, 1500); }
  else if (type === 'agents') { st.agents = data.map((a) => ({ ...a, live: agentById(a.id)?.live || a.live })); S.office?.sync(st.agents); soon(renderSides); if (S.view === 'agents') soon(render); }
  else if (type === 'stats') { st.stats = data; refreshSummary(); }
  else if (type === 'settings') { st.settings = data; }
  else if (type === 'workflow') { st.workflow = data; if (S.view === 'workflow') soon(render, 200); }
  else if (type === 'brain') { if (S.view === 'brain') loadBrain(); }
  else if (type === 'kodah') onKodah(data);
  else if (type === 'kodah_sessions') { st.kodah = data; badges(); if (S.view === 'kodah') renderKodahList(); }
  else if (type === 'report') { refreshSummary(); if (S.view === 'reports') render(); }
}
async function refreshApprovals() { S.st.approvals = await api('/api/approvals?status=pending'); badges(); soon(renderSides); if (S.view === 'approvals') soon(render); }
async function refreshSummary() { S.st.today = await api('/api/summary'); soon(renderSides); }
function badges() {
  const n = S.st.approvals.length; $('#b-appr').textContent = n || '';
  const busy = (S.st.kodah || []).filter((s) => s.busy).length; $('#b-chats').textContent = busy || '';
}

// ------------------------------------------------------------------ router
function route() {
  const v = (location.hash.replace(/^#\/?/, '') || 'office').split('/');
  S.view = v[0]; S.arg = v[1];
  $$('.rail a').forEach((a) => a.classList.toggle('on', a.dataset.go === (S.view === 'research' ? 'workflow' : S.view)));
  render();
}
function render() {
  const main = $('#main');
  let office = $('#v-office');
  if (!office) { office = document.createElement('div'); office.id = 'v-office'; office.className = 'office'; main.appendChild(office); buildOffice(office); }
  let page = $('#v-page'); if (!page) { page = document.createElement('div'); page.id = 'v-page'; page.className = 'page'; main.appendChild(page); }
  office.classList.toggle('hidden', S.view !== 'office'); page.classList.toggle('hidden', S.view === 'office');
  page.className = S.view === 'brain' ? 'brain' : S.view === 'kodah' ? 'kodah' : 'page';
  const V = { office: () => { renderSides(); S.office?.resize(); }, workflow: viewWorkflow, research: viewResearch, approvals: viewApprovals, agents: viewAgents, brain: viewBrain, kodah: viewKodah, edith: viewEdith, poseo: viewPoseo, reports: viewReports, settings: viewSettings };
  (V[S.view] || V.office)(page);
}

// ------------------------------------------------------------------ OFFICE
function buildOffice(root) {
  root.innerHTML = `
  <aside class="pane" id="left"></aside>
  <div class="rz" data-side="left" role="separator" aria-orientation="vertical" aria-label="Resize left panel" tabindex="0" title="Drag to resize · double-click to reset"></div>
  <section class="scene" id="scene"><div class="ov" id="ov"></div>
    <div class="chips"><span class="chip"><i class="dot" style="background:var(--ok)"></i>Live · Agent HQ tower</span><span class="chip">5 floors · 1 elevator</span></div>
    <div class="today" id="todaybox"></div>
    <div class="tools" id="tools">
      <button data-t="home" title="Reset view"><svg viewBox="0 0 24 24"><path d="M3 11l9-7 9 7v9H3z"/></svg></button>
      <button data-t="tags" class="on" title="Name tags"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8"/></svg></button>
      <button data-t="bubbles" class="on" title="Speech bubbles"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3"/><path d="M3 20c0-3.5 2.7-6 6-6s6 2.5 6 6M16 4a3 3 0 0 1 0 6M18 14c2 .7 3 2.6 3 6"/></svg></button>
      <span class="sep"></span>
      ${['G', '2F', '3F', '4F', '5F', 'ALL'].map((f, i) => `<button data-f="${i < 5 ? i : 'all'}" class="${i === 5 ? 'on' : ''}">${f}</button>`).join('')}
      <span class="sep"></span>
      <button data-t="out">−</button><span class="zoom" id="zoomv">100%</span><button data-t="in">+</button>
      <span class="sep"></span>
      <button data-t="full" title="Fullscreen"><svg viewBox="0 0 24 24"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button>
      <button data-t="snap" title="Snapshot"><svg viewBox="0 0 24 24"><path d="M4 8h4l2-3h4l2 3h4v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg></button>
      <button data-t="walk" class="walk"><svg viewBox="0 0 24 24"><circle cx="13" cy="4" r="2"/><path d="M10 21l2-6 3 3v3M9 10l3-3 3 3 3 1M12 7l-1 5"/></svg><span id="walkl">Walk in</span></button>
    </div>
  </section>
  <div class="rz" data-side="right" role="separator" aria-orientation="vertical" aria-label="Resize right panel" tabindex="0" title="Drag to resize · double-click to reset"></div>
  <aside class="pane" id="right"></aside>`;
  setupResizers(root);
  const sc = $('#scene');
  S.office = new Office(sc, $('#ov'), {
    onPick: (id) => { S.sel = id; S.featured = id; renderSides(); },
    onZoom: (z) => { $('#zoomv').textContent = Math.round(z * 100) + '%'; },
    onFrame: () => renderCounters(),
    onShift: (s) => { const o = S.office; $('#shift').textContent = (s === 'night' ? '🌙 Night shift' : '☀️ Day shift') + (o && o.dayMode !== 'auto' ? ' (preview)' : ''); sc.classList.toggle('night', s === 'night'); applyTheme(s); },
  });
  S.office.sync(S.st.agents);
  $('#tools').addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return; const o = S.office;
    if (b.dataset.f !== undefined) { $$('#tools [data-f]').forEach((x) => x.classList.toggle('on', x === b)); o.showFloor(b.dataset.f === 'all' ? null : Number(b.dataset.f)); return; }
    const t = b.dataset.t;
    if (t === 'home') { o.home(); $$('#tools [data-f]').forEach((x) => x.classList.toggle('on', x.dataset.f === 'all')); $('#walkl').textContent = 'Walk in'; }
    if (t === 'tags') { o.showTags = !o.showTags; b.classList.toggle('on', o.showTags); }
    if (t === 'bubbles') { o.showBubbles = !o.showBubbles; b.classList.toggle('on', o.showBubbles); }
    if (t === 'in') o.setZoom(o.zoom * 1.2); if (t === 'out') o.setZoom(o.zoom / 1.2);
    if (t === 'full') { document.fullscreenElement ? document.exitFullscreen() : sc.requestFullscreen(); }
    if (t === 'snap') { const a = document.createElement('a'); a.href = o.snapshot(); a.download = `agent-zee-${Date.now()}.png`; a.click(); }
    if (t === 'walk') { const on = o.walkIn(S.sel || 'dakie'); $('#walkl').textContent = on ? 'Walk out' : 'Walk in'; }
  });
}

// Side-panel resizing. Widths are remembered in this browser; the 3D scene always keeps MIN_SCENE px.
function setupResizers(root) {
  const KEY = 'az.office.panels', MIN_PANE = 240, MIN_SCENE = 360, HANDLES = 16;
  const VAR = { left: '--lw', right: '--rw' };
  let saved = {}; try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { /* storage blocked or bad value */ }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* not remembered */ } };
  const width = (side) => $('#' + side, root).offsetWidth;
  const room = () => root.clientWidth - HANDLES - MIN_SCENE; // space the two panels may share
  const set = (side, w) => root.style.setProperty(VAR[side], w + 'px');
  const stacked = matchMedia('(max-width: 980px)'); // phone layout: one column, no handles

  // Re-apply saved widths, shrinking them if the window got too small (the saved choice is kept).
  function apply() {
    if (!root.clientWidth || stacked.matches) return;
    for (const side in VAR) saved[side] ? set(side, saved[side]) : root.style.removeProperty(VAR[side]);
    let l = width('left'), r = width('right');
    if (l + r <= room()) return;
    r = Math.max(MIN_PANE, room() - l); set('right', r);
    l = Math.max(MIN_PANE, Math.min(l, room() - r)); set('left', l);
  }
  function resizeTo(side, w) {
    const max = room() - width(side === 'left' ? 'right' : 'left');
    saved[side] = Math.round(Math.max(MIN_PANE, Math.min(w, max))); set(side, saved[side]);
  }

  for (const h of root.querySelectorAll('.rz')) {
    const side = h.dataset.side, dir = side === 'left' ? 1 : -1; // dragging right grows the left panel, shrinks the right one
    let start = null;
    h.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      e.preventDefault(); h.setPointerCapture(e.pointerId);
      start = { x: e.clientX, w: width(side), moved: false };
      h.classList.add('drag'); document.body.classList.add('resizing');
    });
    h.addEventListener('pointermove', (e) => {
      if (!start || (!start.moved && e.clientX === start.x)) return;
      start.moved = true; resizeTo(side, start.w + dir * (e.clientX - start.x));
    });
    h.addEventListener('lostpointercapture', () => {
      if (start?.moved) save();
      start = null; h.classList.remove('drag'); document.body.classList.remove('resizing');
    });
    h.addEventListener('dblclick', () => { delete saved[side]; save(); apply(); });
    h.addEventListener('keydown', (e) => {
      const step = { ArrowLeft: -16, ArrowRight: 16 }[e.key]; if (!step) return;
      e.preventDefault(); resizeTo(side, width(side) + dir * step); save();
    });
  }
  new ResizeObserver(apply).observe(root);
}

function agentStat(id) {
  const t = S.st.today || {}; const acts = S.st.activity || [];
  const since = Date.now() / 1000 - 86400;
  if (id === 'dakie') return `${acts.filter((a) => a.agent === 'dakie' && a.kind === 'approved' && a.t > since).length} ok`;
  if (id === 'lukie') return `${t.streams_found || 0} found`;
  if (id === 'edith') return `${t.clips_edited || 0} clips`;
  if (id === 'poseo') return `${t.posts || 0} posts`;
  if (id === 'kodah') return `${acts.filter((a) => a.agent === 'kodah' && /^Finished/.test(a.text) && a.t > since).length} fixes`;
  if (id === 'jannet') return `${(t.storage_freed_gb || 0)} GB`;
  return '';
}
const STATE_LABEL = { working: 'Working', moving: 'Moving', break: 'On break', error: 'Stuck' };
function renderCounters() {
  const o = S.office; if (!o || S.view !== 'office') return;
  const c = o.counts(); const el = $('#counters');
  if (el) el.innerHTML = `<div class="counter"><b><i class="dot" style="background:var(--ok)"></i>${c.working}</b><span>working</span></div><div class="counter"><b><i class="dot" style="background:var(--move)"></i>${c.moving}</b><span>moving</span></div><div class="counter"><b><i class="dot" style="background:var(--rest)"></i>${c.rest}</b><span>on break</span></div>`;
  for (const a of S.st.agents) {
    const card = $(`.acard[data-id="${a.id}"]`); if (!card) continue;
    const st = o.stateOf(a.id); const fl = o.floorOf(a.id);
    const stEl = card.querySelector('.st'); const want = `<span class="s-${st}">${STATE_LABEL[st]}</span> · ${esc(a.live?.task || '')}`;
    if (stEl._h !== want) { stEl.innerHTML = want; stEl._h = want; }
    card.querySelector('.fl i').textContent = fl;
    card.querySelector('.av i').style.background = { working: 'var(--ok)', moving: 'var(--move)', break: 'var(--rest)', error: 'var(--crit)' }[st];
  }
}
function renderSides() {
  if (S.view !== 'office') return;
  const left = $('#left'), right = $('#right'); if (!left) return;
  const st = S.st; const q = S.search.toLowerCase();
  const fid = S.featured && agentById(S.featured) ? S.featured : 'dakie'; const f = agentById(fid);
  const t = st.today || {};
  const kpi = {
    dakie: [[st.approvals.length, 'need you'], [agentStat('dakie').split(' ')[0], 'approved'], [st.agents.length, 'agents online']],
    lukie: [[t.streams_found || 0, 'streams found'], [(st.jobs || []).filter((j) => j.day === t.day).length, 'links today'], [st.settings.links_per_day, 'daily goal']],
    edith: [[t.clips_edited || 0, 'clips today'], [t.target || 20, 'daily target'], [(st.jobs || []).filter((j) => ['running', 'waiting'].includes(j.status)).length, 'streams active']],
    poseo: [[t.posts || 0, 'posts today'], [Object.keys(t.by_platform || {}).length, 'platforms'], [st.approvals.filter((a) => a.agent === 'poseo').length, 'awaiting OK']],
    kodah: [[(st.kodah || []).length, 'sessions'], [(st.kodah || []).filter((s) => s.busy).length, 'working now'], [st.approvals.filter((a) => a.kind === 'system_change').length, 'fix requests']],
    jannet: [[t.storage_freed_gb || 0, 'GB freed'], [st.approvals.filter((a) => a.kind === 'cleanup').length, 'awaiting OK'], ['24/7', 'on duty']],
  }[fid] || [[agentStat(fid) || '—', 'today'], ['', ''], ['', '']];
  const list = st.agents.filter((a) => !q || (a.name + a.role + (a.nickname || '')).toLowerCase().includes(q));
  left.innerHTML = `
    <div class="ph"><h2>Agents</h2><span class="live"><i class="dot"></i>on duty 24/7</span></div>
    <div class="counters" id="counters"></div>
    <div class="feature"><div class="fh"><img src="${esc(f.avatar)}" alt=""><div><h3>${esc(f.nickname || f.name)}</h3><p>${esc(f.role)} · ${esc(f.bio || f.personality)}</p></div></div>
      <div class="kpis">${kpi.map(([v, l]) => `<div><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join('')}</div></div>
    <input class="search" id="asearch" placeholder="Search agents by name or role…" value="${esc(S.search)}">
    <div class="sub"><span>Team · ${st.agents.length} agents</span><span>Floor</span></div>
    ${list.map((a) => `<div class="acard ${a.id === S.sel ? 'sel' : ''}" data-id="${a.id}">
      <div class="av"><img src="${esc(a.avatar)}" alt=""><i></i></div>
      <div class="who"><b>${esc(a.nickname || a.name)}</b><span class="role">${esc(a.tag)}</span><div class="st"></div></div>
      <div class="fl"><i style="font-style:normal"></i><b>${esc(agentStat(a.id))}</b></div></div>`).join('')}`;
  $('#asearch').addEventListener('input', (e) => { S.search = e.target.value; const pos = e.target.selectionStart; renderSides(); const i = $('#asearch'); i.focus(); i.setSelectionRange(pos, pos); });
  $$('.acard', left).forEach((c) => { c.addEventListener('click', () => { S.sel = c.dataset.id; S.featured = c.dataset.id; renderSides(); });
    c.addEventListener('dblclick', () => { location.hash = '#/agents/' + c.dataset.id; }); });
  renderCounters();
  // today box
  const tb = $('#todaybox'); if (tb) tb.innerHTML = `<h4>TODAY</h4><div><span>Streams found</span><span>${t.streams_found || 0}</span></div><div><span>Clips edited</span><span>${t.clips_edited || 0}</span></div><div><span>Posts live</span><span>${t.posts || 0}</span></div><div><span>Storage freed</span><span>${t.storage_freed_gb || 0} GB</span></div>`;
  // activity
  const pendingIds = new Set(st.approvals.map((a) => a.id));
  let items = st.activity;
  if (S.feed === 'need') items = items.filter((x) => x.kind === 'approval' && pendingIds.has(x.ref));
  right.innerHTML = `
    <div class="ph"><h2>Activity</h2><span class="live"><i class="dot"></i>live</span></div>
    <div class="twocards"><div class="tcard" data-go2="reports"><b>⏱ Timeline</b><span>What each agent did, hour by hour</span></div><div class="tcard" data-go2="reports"><b>🏆 Daily recap</b><span>Dakie's report card for today</span></div></div>
    <div class="filters"><button data-feed="all" class="${S.feed === 'all' ? 'on' : ''}">All</button><button data-feed="need" class="${S.feed === 'need' ? 'on' : ''}"><i class="dot" style="background:var(--crit)"></i> Needs approval ${st.approvals.length ? `(${st.approvals.length})` : ''}</button></div>
    <div class="feed">${items.slice(0, 80).map((x, k) => feedItem(x, k === 0, pendingIds)).join('') || '<div class="empty">Nothing yet. The team is warming up.</div>'}</div>`;
  $$('[data-feed]', right).forEach((b) => b.addEventListener('click', () => { S.feed = b.dataset.feed; renderSides(); }));
  $$('[data-go2]', right).forEach((b) => b.addEventListener('click', () => { location.hash = '#/reports'; }));
  bindApprovalButtons(right);
}
function feedItem(x, first, pending) {
  const need = x.kind === 'approval' && pending.has(x.ref);
  const pill = need ? '<span class="pill red">Needs approval</span>' : x.kind === 'approved' ? '<span class="pill green">Approved</span>' : x.kind === 'revise' ? '<span class="pill gold">Changes asked</span>' : x.kind === 'rejected' ? '<span class="pill grey">Rejected</span>' : x.kind === 'error' ? '<span class="pill red">Problem</span>' : '';
  const av = x.agent === 'owner' ? '<div class="ym">YOU</div>' : `<img src="${esc(avatarOf(x.agent))}" alt="">`;
  return `<div class="it ${first ? 'first' : ''} ${need ? 'need' : ''} ${x.kind === 'error' ? 'error' : ''}">${av}<div class="bd"><div class="hd"><b>${esc(nameOf(x.agent))}</b><span>${first ? 'just now' === ago(x.t) ? 'just now' : fmtTime(x.t) : fmtTime(x.t)}</span></div>
    <div class="tx">${esc(x.text)} ${pill}</div>${need ? `<div class="acts"><button class="btn gold sm" data-quick="${x.ref}">Approve</button><button class="btn sm" data-review="${x.ref}">Review</button></div>` : ''}</div></div>`;
}
function bindApprovalButtons(root) {
  $$('[data-review]', root).forEach((b) => b.addEventListener('click', () => openApproval(b.dataset.review)));
  $$('[data-quick]', root).forEach((b) => b.addEventListener('click', async () => {
    const a = await api('/api/approvals/' + b.dataset.quick);
    if (['top10', 'final_clips', 'publish_run', 'research_plan'].includes(a.kind)) return openApproval(a.id);   // these need a look first
    await act(() => api('/api/approvals/' + a.id, 'POST', { decision: 'approved' }), 'Approved'); refreshApprovals();
  }));
}

// ------------------------------------------------------------------ approval modal
function openModal(html) { $('#mbox').innerHTML = html; $('#modal').classList.remove('hidden'); }
function closeModal() { $('#modal').classList.add('hidden'); $('#mbox').innerHTML = ''; }

async function openApproval(id) {
  const a = await api('/api/approvals/' + id);
  const p = a.payload || {}; const pend = a.status === 'pending';
  let body = `<p class="muted" style="white-space:pre-wrap">${esc(a.summary)}</p>`;
  if (a.kind === 'research_plan') {
    body += `<div class="moments">${(p.picks || []).map((x) => `<label class="m on"><input type="checkbox" data-url="${esc(x.url)}" checked ${pend ? '' : 'disabled'}><div><b>${esc(x.channel)}</b> — ${esc(x.title)}<div class="small muted">${M(x.views)} views · ${Math.floor(x.duration / 3600)}h${String(Math.floor(x.duration % 3600 / 60)).padStart(2, '0')} · ${esc(x.band || '')} · <a href="${esc(x.url)}" target="_blank">open</a></div></div></label>`).join('')}</div>`;
  } else if (a.kind === 'top10') {
    const pick = p.pick || 10; const chosen = new Set((a.result?.selected || p.moments.slice(0, pick).map((m) => m.rank)).map(Number));
    const vid = (S.st.jobs.find((j) => j.id === a.job) || {}).url || '';
    body += `<p><b id="pickc">${chosen.size}</b> / ${pick} selected. ${pend ? 'Tick exactly ' + pick + '.' : ''}</p><div class="moments">${p.moments.map((m) => `<label class="m ${chosen.has(m.rank) ? 'on' : ''}"><input type="checkbox" data-rank="${m.rank}" ${chosen.has(m.rank) ? 'checked' : ''} ${pend ? '' : 'disabled'}><span class="rk">#${m.rank}</span><div><b>${esc(m.title)}</b> <span class="small muted mono">${esc(m.start_ts)}–${esc(m.end_ts)}</span> ${m.music_risk && m.music_risk !== 'low' ? `<span class="pill gold">music ${esc(m.music_risk)}</span>` : ''}
      <div class="small">${esc(m.what_happens || '')}</div><div class="small muted">Why: ${esc(m.why || '')} · Hook: ${esc(m.hook || '')} ${vid.includes('youtube') ? `· <a href="${esc(vid)}&t=${Math.floor(m.start)}s" target="_blank">watch</a>` : ''}</div></div></label>`).join('')}</div>`;
  } else if (a.kind === 'final_clips') {
    body += `<div class="vids">${p.clips.map((c) => `<div class="v"><video src="${esc(c.video)}" controls preload="metadata" playsinline></video><div class="small"><b>Clip ${c.n}</b> · ${c.duration}s</div><div class="small muted">${esc(c.title || '')}</div>${pend ? `<textarea data-note="${c.n}" placeholder="Change request (optional)"></textarea>` : ''}</div>`).join('')}</div>`;
  } else if (a.kind === 'publish_meta') {
    body += `<table class="t"><tr><th>#</th><th>YouTube title</th><th>Hashtags / TikTok caption</th>${pend ? '<th>Change</th>' : ''}</tr>${p.items.map((i) => { const m = i.meta || {}; return `<tr><td>${i.n}</td><td><b>${esc(m.youtube?.title || m.title || '')}</b>${i.red.length ? `<div class="err small">${esc(i.red.join(' '))}</div>` : ''}</td><td class="small">${esc((m.hashtags || []).join(' '))}<div class="muted">${esc((m.tiktok?.caption || '').slice(0, 220))}</div></td>${pend ? `<td><textarea data-note="${i.n}" style="min-height:40px"></textarea></td>` : ''}</tr>`; }).join('')}</table>`;
  } else if (a.kind === 'publish_run') {
    body += (p.platforms || []).includes('tiktok') ? '<div class="banner"><b>TikTok:</b><span class="grow">Switch your TikTok account to <b>Private</b> now, before you approve. Posts land as “Only me”; switch back to public afterwards and set each post to Everyone.</span></div>' : '';
    body += `<div class="md">${md(p.markdown || '')}</div>`;
  } else if (a.kind === 'cleanup') {
    body += `<table class="t"><tr><th>Project</th><th>Size</th><th>Moves to Trash</th></tr>${p.projects.map((c) => `<tr><td>${esc(c.project)}</td><td>${gb(c.bytes)}</td><td class="small">${esc(c.paths.join(', '))}</td></tr>`).join('')}</table>`;
  } else if (a.kind === 'rights') {
    body += `<div class="md">${md(p.rights_md || '')}</div>`;
  } else if (a.kind === 'system_change') {
    body += `<div class="card"><b>Brief for Kodah</b><div class="md small">${md(p.prompt || '')}</div></div>`;
  }
  const hist = (a.history || []).map((h) => `<div class="small muted">${fmtDate(h.t)} · ${h.by === 'owner' ? 'You' : 'Dakie'}: ${esc(h.decision)} ${h.note ? '— ' + esc(h.note) : ''}</div>`).join('');
  openModal(`<h2>${esc(a.title)}</h2><div class="small muted">${esc(a.label)} · from ${esc(nameOf(a.agent))} · ${fmtDate(a.created)} · decided by ${deciderText(a)} ${!pend ? `· <span class="pill ${a.status === 'approved' ? 'green' : 'grey'}">${esc(a.status)}</span>` : ''}</div>
    ${body}${hist}
    ${pend ? `<label class="f" style="margin-top:12px"><span>Note (optional)</span><input id="anote" placeholder="e.g. great picks / why you're rejecting"></label>` : ''}
    <div class="mfoot"><button class="btn" id="mclose">Close</button>${pend ? `<button class="btn red" id="mrej">Reject</button>${['final_clips', 'publish_meta'].includes(a.kind) ? '<button class="btn" id="mrev">Send back with changes</button>' : ''}<button class="btn gold" id="mok">Approve</button>` : ''}</div>`);
  $('#mclose').onclick = closeModal;
  const mb = $('#mbox');
  if (a.kind === 'top10') mb.addEventListener('change', () => { $$('.moments .m', mb).forEach((l) => l.classList.toggle('on', l.querySelector('input').checked)); $('#pickc').textContent = $$('[data-rank]:checked', mb).length; });
  if (!pend) return;
  const note = () => $('#anote').value;
  const decide = async (decision, data) => { await act(() => api('/api/approvals/' + a.id, 'POST', { decision, note: note(), data }), decision === 'approved' ? 'Approved ✅' : decision === 'revise' ? 'Sent back' : 'Rejected'); closeModal(); refreshApprovals(); };
  $('#mrej').onclick = () => decide('rejected');
  $('#mok').onclick = () => {
    if (a.kind === 'top10') { const r = $$('[data-rank]:checked', mb).map((x) => Number(x.dataset.rank)); if (r.length !== (p.pick || 10)) return toast(`Pick exactly ${p.pick || 10} moments (you have ${r.length}).`); return decide('approved', { selected: r }); }
    if (a.kind === 'research_plan') { const u = $$('[data-url]:checked', mb).map((x) => x.dataset.url); if (!u.length) return toast('Tick at least one stream'); return decide('approved', { selected: u }); }
    decide('approved');
  };
  const rev = $('#mrev'); if (rev) rev.onclick = () => { const notes = {}; $$('[data-note]', mb).forEach((t) => { if (t.value.trim()) notes[t.dataset.note] = t.value.trim(); }); if (!Object.keys(notes).length && !note()) return toast('Write what to change'); decide('revise', { revise: notes }); };
}

// ------------------------------------------------------------------ WORKFLOW
async function viewWorkflow(el) {
  const st = S.st; const t = st.today || {};
  if (!S.research) api('/api/research/latest').then((r) => { S.research = r; if (S.view === 'workflow') viewWorkflow(el); });
  if (!S.cleanup) api('/api/cleanup').then((r) => { S.cleanup = r; if (S.view === 'workflow') viewWorkflow(el); });
  const jobs = [...st.jobs].reverse(); const active = jobs.filter((j) => !['done', 'cancelled'].includes(j.status)); const past = jobs.filter((j) => ['done', 'cancelled'].includes(j.status)).slice(0, 15);
  const pct = Math.min(100, Math.round(100 * (t.clips_edited || 0) / (t.target || 20)));
  el.innerHTML = `<h1>Workflow</h1><p class="lead">Lukie finds streams → Dakie approves → Edith clips (one stream at a time) → Dakie reviews → Poseo writes & publishes → Jannet cleans up.</p>
  ${claudeBanner()}
  ${workflowBar()}
  <div class="grid3">
    <div class="tile"><b>${t.clips_edited || 0} / ${t.target || 20}</b><span>clips edited today</span><div class="bar" style="margin-top:8px"><i style="width:${pct}%"></i></div></div>
    <div class="tile"><b>${t.posts || 0}</b><span>posts live today ${Object.entries(t.by_platform || {}).map(([k, v]) => `· ${k} ${v}`).join(' ')}</span></div>
    <div class="tile"><b>${active.length}</b><span>streams in the queue · autopilot ${st.settings.autopilot ? 'ON' : 'OFF'} (research ${st.settings.research_time} PH)</span></div>
  </div><br>
  <div class="grid2">
    <div class="card"><h3>🔎 Lukie's stream plan<span class="grow"></span><a class="btn sm" href="#/research">📚 All research</a> <button class="btn sm gold" id="runr">Run research now</button></h3>
      ${S.research?.picks ? `<div class="small muted">${esc(S.research.day)} · range ${M(S.research.range[0])}–${M(S.research.range[1])} views</div><table class="t">${S.research.picks.map((p) => `<tr><td><b>${esc(p.channel)}</b><div class="small muted">${esc(p.title)}</div></td><td class="mono">${M(p.views)}</td><td><a href="${esc(p.url)}" target="_blank">open</a></td></tr>`).join('')}</table>` : '<div class="empty">No research yet today.</div>'}
      <div class="row" style="margin-top:12px"><input id="addurl" placeholder="Paste a stream link (YouTube, Twitch, Kick…)"><button class="btn gold" id="addb" style="flex:none">Add to queue</button></div>
      <div class="small muted" style="margin-top:6px">Links you add yourself skip Dakie's plan approval.</div></div>
    <div class="card"><h3>🧹 Jannet's storage check<span class="grow"></span><button class="btn sm" id="runc">Ask Jannet to clean up</button></h3>
      ${S.cleanup ? (S.cleanup.length ? `<table class="t">${S.cleanup.map((c) => `<tr><td>${esc(c.project)}<div class="small muted">${esc(c.why)}</div></td><td class="mono">${gb(c.bytes)}</td><td>${c.published ? '<span class="pill green">ready</span>' : '<span class="pill grey">wait</span>'}</td></tr>`).join('')}</table>` : '<div class="empty">Nothing to clean. Only finals are left.</div>') : '<div class="muted">Checking…</div>'}</div>
  </div>
  <div class="card"><h3>🎬 Stream queue (one at a time)</h3>${active.map(jobCard).join('') || '<div class="empty">The queue is empty. Run research or paste a link.</div>'}</div>
  ${past.length ? `<div class="card"><h3>Finished</h3>${past.map(jobCard).join('')}</div>` : ''}`;
  $('#runr').onclick = () => act(() => api('/api/research/run', 'POST', {}), 'Lukie is searching… (a few minutes)').then(() => { S.research = null; });
  $('#runc').onclick = () => act(() => api('/api/cleanup/run', 'POST', {}), 'Jannet is checking').then(() => { S.cleanup = null; });
  $('#addb').onclick = async () => { const u = $('#addurl').value.trim(); if (!u) return; await act(() => api('/api/jobs', 'POST', { url: u }), 'Added. Edith will start when it is its turn.'); $('#addurl').value = ''; };
  $$('[data-wf]', el).forEach((b) => b.addEventListener('click', async () => {
    const a = b.dataset.wf;
    if (a === 'stop' && !confirm('Stop the whole workflow now? The step that is running stops and starts again from that step when you press Continue.')) return;
    const w = await act(() => api(`/api/workflow/${a}`, 'POST', {}), { pause: 'Paused: the current step finishes, then the team waits.', stop: 'Stopped.', continue: 'Back to work.' }[a]);
    S.st.workflow = w; viewWorkflow(el);
  }));
  const la = $('#wf-auto', el);
  if (la) la.onchange = async () => { S.st.settings = await act(() => api('/api/settings', 'POST', { limit_auto_resume: la.checked }), la.checked ? 'Will continue by itself when the limit resets.' : 'Will wait for you to press Continue.'); };
  $$('[data-jact]', el).forEach((b) => b.addEventListener('click', async () => {
    const [id, a] = b.dataset.jact.split(':');
    if (a === 'cancel' && !confirm('Cancel this stream? Files already made stay on disk.')) return;
    if (a === 'stop' && !confirm('Stop this stream now? The current step stops and starts again from that step when you press Continue.')) return;
    if (a === 'log') { S.logs[id] = S.logs[id] ? null : (await api(`/api/jobs/${id}/log`)).log; return viewWorkflow(el); }
    if (a === 'approval') return openApproval(b.dataset.ap);
    await act(() => api(`/api/jobs/${id}/${a}`, 'POST', {}));
  }));
  bindApprovalButtons(el);
}
// ------------------------------------------------------------------ RESEARCH HISTORY (all of Lukie's finds)
const RF = { day: '', show: 'all', plat: '', cr: '', q: '' };
async function viewResearch(el) {
  el.innerHTML = '<h1>Lukie\'s research</h1><div class="muted">Loading…</div>';
  const rows = await api('/api/research/history');
  if (S.view !== 'research') return;
  const days = [...new Set(rows.map((r) => r.day).filter(Boolean))].sort().reverse();
  const plats = [...new Set(rows.map((r) => r.platform))].sort();
  const hrs = (s) => s ? (s / 3600).toFixed(1) + ' h' : '–';
  const statPill = { clipped: 'blue', 'in progress': 'green', 'waiting approval': 'gold', proposed: 'gold', stuck: 'red', skipped: 'grey', cancelled: 'grey', paused: 'grey', found: 'grey' };
  const crPill = { strong: ['red', '🔴 Strong risk'], normal: ['gold', '🟡 Normal'], clear: ['green', '🟢 Clear'], unchecked: ['grey', 'Not checked'] };
  const draw = () => {
    const q = RF.q.toLowerCase();
    const list = rows.filter((r) => (!RF.day || r.day === RF.day) && (!RF.plat || r.platform === RF.plat) && (!RF.cr || r.copyright.level === RF.cr)
      && (RF.show === 'all' || (RF.show === 'picks' ? r.picked : RF.show === 'used' ? r.job_id : r.status === 'skipped'))
      && (!q || `${r.title} ${r.channel}`.toLowerCase().includes(q)));
    $('#rh-n').textContent = `${list.length} of ${rows.length} streams`;
    $('#rh-body').innerHTML = list.map((r) => { const [cc, cl] = crPill[r.copyright.level] || crPill.unchecked;
      return `<tr><td class="mono small">${esc(r.day || '')}</td>
        <td><b>${esc(r.channel)}</b>${r.picked ? ' <span class="pill gold">pick</span>' : ''}${r.source === 'owner' ? ' <span class="pill blue">added by you</span>' : ''}<div class="small muted">${esc(r.title)}</div></td>
        <td>${esc(r.platform)}</td><td class="mono">${M(r.views)}</td><td class="mono">${hrs(r.duration)}</td>
        <td class="small">${esc(r.language)}</td>
        <td><span class="pill ${cc}" title="${esc((r.copyright.source ? r.copyright.source + ': ' : '') + r.copyright.why)}">${cl}</span></td>
        <td><span class="pill ${statPill[r.status] || 'grey'}">${esc(r.status)}</span>${r.excluded ? `<div class="small muted">${esc(r.excluded)}</div>` : r.stage && r.status !== 'clipped' ? `<div class="small muted">${esc(S.st.stage_labels[r.stage] || r.stage)}</div>` : ''}</td>
        <td><a href="${esc(r.url)}" target="_blank" rel="noopener">open</a></td></tr>`; }).join('') || '<tr><td colspan="9"><div class="empty">Nothing matches these filters.</div></td></tr>';
  };
  const opt = (v, l, cur) => `<option value="${esc(v)}" ${v === cur ? 'selected' : ''}>${esc(l)}</option>`;
  el.innerHTML = `<h1>Lukie's research</h1><p class="lead"><a href="#/workflow">← Workflow</a> · Every stream Lukie found, past and present, plus links you added yourself. Hover a copyright label to see why.</p>
  <div class="card"><div class="row" style="flex-wrap:wrap;gap:8px;align-items:center">
    <select id="rh-day">${opt('', 'All days', RF.day)}${days.map((d) => opt(d, d, RF.day)).join('')}</select>
    <select id="rh-show">${opt('all', 'Everything found', RF.show)}${opt('picks', 'Daily picks only', RF.show)}${opt('used', 'Sent to Edith', RF.show)}${opt('skipped', 'Skipped', RF.show)}</select>
    <select id="rh-plat">${opt('', 'All platforms', RF.plat)}${plats.map((p) => opt(p, p, RF.plat)).join('')}</select>
    <select id="rh-cr">${opt('', 'Any copyright', RF.cr)}${opt('strong', '🔴 Strong risk', RF.cr)}${opt('normal', '🟡 Normal', RF.cr)}${opt('clear', '🟢 Clear', RF.cr)}${opt('unchecked', 'Not checked', RF.cr)}</select>
    <input id="rh-q" placeholder="Search streamer or title" value="${esc(RF.q)}" style="flex:1;min-width:180px">
    <span class="small muted" id="rh-n"></span></div>
  <div style="overflow-x:auto;margin-top:10px"><table class="t"><thead><tr><th>Day</th><th>Stream</th><th>Platform</th><th>Views</th><th>Length</th><th>Language</th><th>Copyright</th><th>Status</th><th></th></tr></thead><tbody id="rh-body"></tbody></table></div></div>`;
  [['#rh-day', 'day'], ['#rh-show', 'show'], ['#rh-plat', 'plat'], ['#rh-cr', 'cr']].forEach(([s, k]) => { $(s).onchange = (e) => { RF[k] = e.target.value; draw(); }; });
  $('#rh-q').oninput = (e) => { RF.q = e.target.value; draw(); };
  draw();
}
function jobCard(j) {
  const stages = S.st.stages.filter((s) => s !== 'queued');
  const idx = stages.indexOf(j.stage);
  const stat = { running: '<span class="pill green">working</span>', waiting: '<span class="pill gold">waiting for approval</span>', paused: '<span class="pill grey">paused</span>', failed: '<span class="pill red">stuck</span>', done: '<span class="pill blue">done</span>', cancelled: '<span class="pill grey">cancelled</span>' }[j.status] || '';
  return `<div class="job"><div class="jh"><div class="t1"><b>${esc(j.title)}</b> ${stat}<div class="small muted">${esc(j.channel)} · ${M(j.views)} views · ${esc(S.st.stage_labels[j.stage] || j.stage)}${j.progress ? ' · ' + esc(j.progress) : ''}${j.published ? ` · ${j.published} uploads` : ''}</div>
    ${j.error ? `<div class="err small" style="margin-top:4px">${esc(j.error)}</div>` : ''}</div>
    <div class="row nf">${j.waiting && j.status === 'waiting' ? `<button class="btn sm gold" data-jact="${j.id}:approval" data-ap="${j.waiting}">Review</button>` : ''}
    ${['running', 'waiting'].includes(j.status) ? `<button class="btn sm" data-jact="${j.id}:pause" title="Finish the current step, then hold">⏸ Pause</button>` : ''}${j.status === 'running' ? `<button class="btn sm" data-jact="${j.id}:stop" title="Stop the current step now">⏹ Stop</button>` : ''}${j.status === 'paused' ? `<button class="btn sm gold" data-jact="${j.id}:resume" title="Carry on from ${esc(S.st.stage_labels[j.stage] || j.stage)}">▶ Continue</button>` : ''}${j.status === 'failed' ? `<button class="btn sm gold" data-jact="${j.id}:retry">Retry</button>` : ''}
    <button class="btn sm" data-jact="${j.id}:log">Log</button>${!['done', 'cancelled'].includes(j.status) ? `<button class="btn sm" data-jact="${j.id}:up" title="Move up">↑</button><button class="btn sm red" data-jact="${j.id}:cancel">✕</button>` : ''}</div></div>
    <div class="steps">${stages.map((s, k) => `<i title="${esc(S.st.stage_labels[s])}" class="${j.status === 'done' || k < idx ? 'd' : k === idx ? (j.status === 'failed' ? 'x' : 'c') : ''}"></i>`).join('')}</div>
    ${S.logs[j.id] ? `<div class="logbox">${esc(S.logs[j.id])}</div>` : ''}</div>`;
}
function workflowBar() {
  const w = S.st.workflow || { state: 'running' }; const on = S.st.settings.limit_auto_resume !== false;
  const t = (x) => x ? new Intl.DateTimeFormat('en-US', { timeZone: PH, hour: 'numeric', minute: '2-digit', weekday: 'short' }).format(new Date(x * 1000)) + ' PH' : '';
  const auto = `<label class="small wfauto"><input type="checkbox" id="wf-auto" ${on ? 'checked' : ''}> Continue by itself when a limit resets</label>`;
  if (w.state === 'running') {
    return `<div class="banner wf"><b>▶ Workflow running</b><span class="grow small muted">Pause lets the current step finish; Stop ends it now. If Claude's usage limit is reached, the workflow stops by itself.</span>${auto}
      <button class="btn sm" data-wf="pause">⏸ Pause all</button><button class="btn sm red" data-wf="stop">⏹ Stop all</button></div>`;
  }
  const lim = w.by === 'limit';
  const head = lim ? '⛔ Stopped: usage limit reached' : w.state === 'paused' ? '⏸ Workflow paused by you' : '⏹ Workflow stopped by you';
  const why = lim ? `${esc(w.reason || '')}${w.resume_at ? ` · <b>continues by itself at ${t(w.resume_at)}</b>` : ' · press Continue when the limit resets'}`
    : w.state === 'paused' ? 'The current step finishes, then the team waits for you.' : 'Nothing runs until you press Continue. The stopped step starts again from where it was.';
  return `<div class="banner ${lim ? 'red' : 'gold'}"><b>${head}</b><span class="grow small">${why}${w.since ? ` · since ${t(w.since)}` : ''}</span>${lim ? auto : ''}
    ${w.state === 'paused' ? '<button class="btn sm red" data-wf="stop">⏹ Stop now</button>' : ''}<button class="btn sm gold" data-wf="continue">▶ Continue</button></div>`;
}
function claudeBanner() {
  const c = S.st.claude || {};
  if (c.loggedIn) return '';
  return `<div class="banner red"><b>Claude engine is not signed in.</b><span class="grow">Agents need it for AI steps (top 20, edits, SEO, reviews, Kodah). Research, rendering and publishing still work.</span><button class="btn gold sm" onclick="window.__login()">Sign in</button></div>`;
}
window.__login = () => act(() => api('/api/claude/login', 'POST', {}), 'Terminal opened: sign in there, type /exit, then click “Check again” in Settings.');

// ------------------------------------------------------------------ APPROVALS page
const hhmm = (t) => new Intl.DateTimeFormat('en-US', { timeZone: PH, hour: '2-digit', minute: '2-digit' }).format(new Date(t * 1000));
function deciderText(a) {
  if (a.decider === 'timed') {
    const left = Math.max(0, Math.round((a.takeover_at - Date.now() / 1000) / 60));
    return `you first. <b>Dakie takes over at ${hhmm(a.takeover_at)}</b> (${left ? 'about ' + left + ' min left' : 'any second now'}) if you don't answer`;
  }
  if (a.decider === 'dakie') return a.taken_over ? 'Dakie (took over: no answer in time; you can still decide)' : 'Dakie (you can still decide)';
  return 'you';
}
async function viewApprovals(el) {
  const all = await api('/api/approvals');
  const pend = all.filter((a) => a.status === 'pending'); const done = all.filter((a) => a.status !== 'pending').slice(0, 40);
  el.innerHTML = `<h1>Approvals</h1><p class="lead">Dakie decides the gates you gave him; everything marked “you” waits for you. You can step in on any pending item.</p>
    <div class="card"><h3>Waiting (${pend.length})</h3>${pend.map((a) => apRow(a)).join('') || '<div class="empty">Nothing waiting. 🎉</div>'}</div>
    <div class="card"><h3>History</h3>${done.map((a) => apRow(a)).join('') || '<div class="empty">No decisions yet.</div>'}</div>`;
  $$('[data-review]', el).forEach((b) => b.addEventListener('click', () => openApproval(b.dataset.review)));
}
function apRow(a) {
  const pill = a.status === 'pending' ? `<span class="pill red">${a.decider === 'dakie' ? 'Dakie reviewing' : a.decider === 'timed' ? 'needs you · Dakie at ' + hhmm(a.takeover_at) : 'needs you'}</span>` : `<span class="pill ${a.status === 'approved' ? 'green' : a.status === 'revise' ? 'gold' : 'grey'}">${esc(a.status)} by ${a.decided_by === 'owner' ? 'you' : 'Dakie'}</span>`;
  return `<div class="feed"><div class="it ${a.status === 'pending' ? 'need' : ''}"><img src="${esc(avatarOf(a.agent))}"><div class="bd"><div class="hd"><b>${esc(a.label)}</b><span>${fmtDate(a.created)}</span></div><div class="tx">${esc(a.title)} ${pill}</div>${a.note ? `<div class="small muted">“${esc(a.note)}”</div>` : ''}<div class="acts"><button class="btn sm ${a.status === 'pending' ? 'gold' : ''}" data-review="${a.id}">${a.status === 'pending' ? 'Review' : 'Open'}</button><span class="small muted mono">ID ${a.id}</span></div></div></div></div>`;
}

// ------------------------------------------------------------------ AGENTS
function viewAgents(el) {
  if (S.arg) return viewProfile(el, S.arg);
  el.innerHTML = `<h1>Agents</h1><p class="lead">Your team. Every agent shares the same BRAIN and follows the Dakie Clips workflow. Double-click an agent in the office to open their profile.</p>
    <div class="agrid">${S.st.agents.map((a) => `<div class="abig" data-id="${a.id}">${a.avatar ? `<img src="${esc(a.avatar)}" data-still="${esc(a.avatar)}" data-wave="${esc(a.wave || '')}">` : `<div style="height:140px;display:grid;place-items:center;font-size:52px">🤖</div>`}<b>${esc(a.nickname || a.name)}</b><span class="badge2" style="background:${esc(a.badge)}">${esc(a.role)}</span><div class="small muted" style="margin-top:8px">${esc(a.personality)}</div><div class="small" style="margin-top:4px">${esc(a.live?.task || '')}</div></div>`).join('')}
    <div class="abig add" id="addag"><div><big>+</big>Add a new agent</div></div></div>`;
  $$('.abig[data-id]', el).forEach((c) => {
    c.addEventListener('click', () => { location.hash = '#/agents/' + c.dataset.id; });
    // Hover: play the agent's waving GIF; back to the still picture on leave.
    const img = c.querySelector('img[data-wave]');
    if (!img || !img.dataset.wave) return;
    new Image().src = img.dataset.wave; // preload so the wave starts instantly
    img.onerror = () => { img.onerror = null; img.dataset.wave = ''; img.src = img.dataset.still; };
    c.addEventListener('mouseenter', () => { if (img.dataset.wave) img.src = img.dataset.wave; });
    c.addEventListener('mouseleave', () => { img.src = img.dataset.still; });
  });
  $('#addag').onclick = addAgentModal;
}
const readFile = (f, asData) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; asData ? r.readAsDataURL(f) : r.readAsText(f); });
function addAgentModal() {
  openModal(`<h2>Add a new agent</h2><p class="muted">The new agent gets a voxel body in the office, a profile, access to the shared BRAIN and its own playbook. Give it skills with .md files.</p>
  <div class="grid2"><div>
    <label class="f"><span>Name</span><input id="na-name" placeholder="e.g. MIXIE"></label>
    <label class="f"><span>Role</span><input id="na-role" placeholder="e.g. Thumbnail Designer"></label>
    <div class="row"><label class="f"><span>Gender</span><select id="na-g"><option value="male">Male</option><option value="female">Female</option></select></label>
      <label class="f"><span>Office floor</span><select id="na-f"><option value="4">4F Workstations</option><option value="2">2F Lounge</option><option value="3">3F Meeting</option><option value="5">5F Manager</option></select></label></div>
    <label class="f"><span>Personality</span><input id="na-p" placeholder="e.g. Creative and fast"></label>
    <label class="f"><span>Responsibilities</span><textarea id="na-r" placeholder="- What this agent does&#10;- Who it reports to (Dakie)"></textarea></label>
  </div><div>
    <label class="f"><span>Character image (PNG with transparent background, optional)</span><input type="file" id="na-img" accept="image/png,image/gif,image/jpeg,image/webp"></label>
    <label class="f"><span>Waving GIF (optional)</span><input type="file" id="na-gif" accept="image/gif"></label>
    <span class="small muted">Voxel colors for the 3D office</span>
    <div class="swatches">${[['skin', '#e9b48d'], ['hair', '#2a2a2a'], ['shirt', '#f5b800'], ['pants', '#2d2f3a'], ['shoes', '#222222'], ['accent', '#ff5a4e']].map(([k, v]) => `<label>${k}<input type="color" data-c="${k}" value="${v}"></label>`).join('')}</div>
    <label class="f" style="margin-top:12px"><span>Hat / accessory</span><select id="na-hat"><option value="">None</option><option>glasses</option><option>headphones</option><option>beanie</option><option>bandana</option><option>ponytail</option></select></label>
    <label class="f"><span>Prop</span><select id="na-prop"><option value="">None</option><option>clipboard</option><option>magnifier</option><option>clapper</option><option>phone</option><option>laptop</option><option>broom</option></select></label>
    <label class="f"><span>Skills & knowledge (.md files)</span><input type="file" id="na-md" accept=".md,text/markdown" multiple></label>
  </div></div>
  <div class="mfoot"><button class="btn" id="mclose">Cancel</button><button class="btn gold" id="na-ok">Add agent</button></div>`);
  $('#mclose').onclick = closeModal;
  $('#na-ok').onclick = async () => {
    const colors = {}; $$('[data-c]').forEach((i) => { colors[i.dataset.c] = i.value; });
    const body = { name: $('#na-name').value, role: $('#na-role').value || 'Assistant', gender: $('#na-g').value, floor: Number($('#na-f').value), personality: $('#na-p').value, responsibilities: $('#na-r').value, colors, hat: $('#na-hat').value || null, prop: $('#na-prop').value || null, docs: [] };
    if (!body.name.trim()) return toast('Give the agent a name');
    const img = $('#na-img').files[0]; if (img) body.avatar_data = await readFile(img, true);
    const gif = $('#na-gif').files[0]; if (gif) body.wave_data = await readFile(gif, true);
    for (const f of $('#na-md').files) body.docs.push({ filename: f.name, content: await readFile(f) });
    const a = await act(() => api('/api/agents', 'POST', body), 'Welcome to the team!'); closeModal(); location.hash = '#/agents/' + a.id;
  };
}
async function viewProfile(el, id) {
  const a = agentById(id); if (!a) { el.innerHTML = '<div class="empty">Agent not found.</div>'; return; }
  const docs = await api('/api/brain'); const mine = docs.filter((d) => d.agents.includes(id) || d.agents.includes('all'));
  const acts = (await api('/api/activity?limit=600')).filter((x) => x.agent === id).slice(0, 25);
  const models = ['haiku', 'sonnet', 'opus'];
  el.innerHTML = `<a href="#/agents" class="small">← All agents</a><h1 style="margin-top:6px">${esc(a.nickname || a.name)} <span class="role" style="font-size:14px">${esc(a.role)}</span></h1><p class="lead">${esc(a.personality)} · ${esc(a.gender)} · home floor ${a.floor}F</p>
  <div class="profile"><div><div class="hero"><img src="${esc(a.wave || a.avatar)}" onerror="this.src='${esc(a.avatar)}'"></div>
    <div class="card" style="margin-top:16px"><h3>Today</h3><div class="small">${esc(a.live?.task || '')}</div><div style="margin-top:6px"><b>${esc(agentStat(id))}</b></div></div>
    ${!a.builtin ? `<div class="card"><h3>Look</h3><label class="f"><span>New character image</span><input type="file" id="pf-img" accept="image/*"></label><div class="swatches">${Object.entries(a.colors || {}).map(([k, v]) => `<label>${k}<input type="color" data-c="${k}" value="${esc(v)}"></label>`).join('')}</div><br><button class="btn red sm" id="pf-del">Remove agent</button></div>` : ''}
  </div><div>
    <div class="card"><h3>Profile</h3>
      <div class="row"><label class="f"><span>Nickname</span><input id="pf-nick" value="${esc(a.nickname || '')}" placeholder="${esc(a.name)}"></label>
      <label class="f"><span>AI model (credits: haiku &lt; sonnet &lt; opus)</span><select id="pf-model">${models.map((m) => `<option ${S.st.settings.models[id] === m ? 'selected' : ''}>${m}</option>`).join('')}</select></label></div>
      <label class="f"><span>Bio</span><textarea id="pf-bio">${esc(a.bio || '')}</textarea></label>
      <label class="f"><span>Extra responsibilities / instructions (added to the agent's brain)</span><textarea id="pf-resp" placeholder="- e.g. Prefer streams under 6 hours">${esc(a.responsibilities || '')}</textarea></label>
      <button class="btn gold" id="pf-save">Save profile</button></div>
    <div class="card"><h3>Skills & knowledge in the BRAIN<span class="grow"></span><label class="btn sm gold">Upload .md for ${esc(a.name)}<input type="file" id="pf-md" accept=".md" multiple hidden></label></h3>
      ${mine.map((d) => `<div class="bitem" data-doc="${esc(d.id)}"><span>${esc(d.title)}</span><small>${esc(d.group)}${d.agents.includes('all') ? ' · shared' : ''}</small></div>`).join('')}</div>
    <div class="card"><h3>Recent activity</h3><div class="feed">${acts.map((x) => feedItem(x, false, new Set())).join('') || '<div class="empty">Nothing yet.</div>'}</div></div>
  </div></div>`;
  $('#pf-save').onclick = async () => {
    const patch = { nickname: $('#pf-nick').value.trim(), bio: $('#pf-bio').value, responsibilities: $('#pf-resp').value };
    const colors = {}; $$('[data-c]', el).forEach((i) => { colors[i.dataset.c] = i.value; }); if (Object.keys(colors).length) patch.colors = colors;
    const img = $('#pf-img')?.files[0]; if (img) patch.avatar_data = await readFile(img, true);
    await act(() => api('/api/agents/' + id, 'PUT', patch), 'Saved');
    await act(() => api('/api/settings', 'POST', { models: { [id]: $('#pf-model').value } }));
  };
  $('#pf-md').onchange = async (e) => { for (const f of e.target.files) await act(() => readFile(f).then((c) => api('/api/brain/upload', 'POST', { filename: f.name, content: c, agents: [id], category: `${a.name} skills` }))); toast('Added to the BRAIN'); viewProfile(el, id); };
  $$('[data-doc]', el).forEach((d) => d.addEventListener('click', () => { S.brainSel = d.dataset.doc; location.hash = '#/brain'; }));
  const del = $('#pf-del'); if (del) del.onclick = async () => { if (!confirm(`Remove ${a.name}?`)) return; await act(() => api('/api/agents/' + id, 'DELETE')); location.hash = '#/agents'; };
}

// ------------------------------------------------------------------ BRAIN
function brain3d() {
  if (!S.brain3d) S.brain3d = new Brain3D({ onPick: (id) => { S.brainSel = id; if (S.view === 'brain') viewBrain($('#v-page')); } });
  return S.brain3d;
}
async function loadBrain() { S.brainDocs = await api('/api/brain'); if (S.view === 'brain') viewBrain($('#v-page')); }
async function viewBrain(el) {
  if (!S.brainDocs.length) { S.brainDocs = await api('/api/brain'); }
  const groups = {}; for (const d of S.brainDocs) (groups[d.group] ||= []).push(d);
  const sel = S.brainDocs.find((d) => d.id === S.brainSel) || S.brainDocs[0];
  el.innerHTML = `<div class="list"><div class="ph"><h2>🧠 BRAIN</h2></div>
    <button class="btn gold" id="br-add" style="width:100%;justify-content:center">+ Add skills & knowledge (.md)</button>
    <p class="small muted">Everything every agent knows. Core workflow and playbooks load into every agent run; uploads go to everyone or to chosen agents.</p>
    ${Object.entries(groups).map(([g, ds]) => `<div class="bgroup">${esc(g)}</div>${ds.map((d) => `<div class="bitem ${sel && d.id === sel.id ? 'on' : ''}" data-id="${esc(d.id)}"><span>${esc(d.title)}</span><small>${d.agents.includes('all') ? 'all' : d.agents.map((x) => x.toUpperCase()).join(', ')}</small></div>`).join('')}`).join('')}
  </div><div class="bright"><div class="bhero" id="br-hero">
      <div class="bhud"><b><i class="dot"></i>BRAIN ONLINE · 24/7</b><span>${S.brainDocs.length} skills & docs wired in</span></div>
      <div class="blegend">${Object.keys(groups).map((g) => `<span><i style="background:${brain3d().groupColor(g)}"></i>${esc(g)}</span>`).join('')}</div>
      <div class="bhint">Hover to wake it up · click a skill node to open it</div>
    </div><div class="doc" id="br-doc"></div></div>`;
  const b3 = brain3d(); b3.setDocs(S.brainDocs, sel?.id); b3.mount($('#br-hero'));
  $$('.bitem', el).forEach((b) => b.addEventListener('click', () => { S.brainSel = b.dataset.id; viewBrain(el); }));
  $$('.bitem', el).forEach((b) => { b.addEventListener('mouseenter', () => b3.highlight(b.dataset.id)); b.addEventListener('mouseleave', () => b3.highlight(null)); });
  $('#br-add').onclick = brainUploadModal;
  if (sel) {
    const { content } = await api('/api/brain/doc?id=' + encodeURIComponent(sel.id));
    const d = $('#br-doc');
    d.innerHTML = `<div class="row nf" style="margin-bottom:10px"><span class="pill gold">${esc(sel.group)}</span><span class="small muted">${(sel.size / 1024).toFixed(1)} KB · for ${sel.agents.includes('all') ? 'all agents' : sel.agents.join(', ')}</span><span style="flex:1"></span>
      ${sel.editable ? '<button class="btn sm" id="br-edit">Edit</button><button class="btn sm red" id="br-del">Remove</button>' : '<span class="small muted">Built in. Ask Kodah to change it.</span>'}</div><div class="md" id="br-md">${md(content)}</div>`;
    if (sel.editable) {
      $('#br-edit').onclick = () => { $('#br-md').outerHTML = `<textarea id="br-ta" style="min-height:60vh;font-family:var(--mono);font-size:13px">${esc(content)}</textarea><div class="row nf" style="margin-top:10px"><button class="btn gold" id="br-save">Save</button></div>`;
        $('#br-save').onclick = async () => { await act(() => api('/api/brain/doc', 'PUT', { id: sel.id, content: $('#br-ta').value }), 'Saved to the BRAIN'); loadBrain(); }; };
      $('#br-del').onclick = async () => { if (!confirm('Move this document to the Trash?')) return; await act(() => api('/api/brain/doc?id=' + encodeURIComponent(sel.id), 'DELETE'), 'Moved to the Trash'); S.brainSel = null; loadBrain(); };
    }
  }
}
function brainUploadModal() {
  openModal(`<h2>Add skills & knowledge</h2><p class="muted">Upload Markdown (.md) files. Dakie files them in the BRAIN and the chosen agents read them on every task.</p>
    <div class="drop" id="drop">Drop .md files here or click to choose<input type="file" id="bu-f" accept=".md,text/markdown" multiple hidden></div>
    <div id="bu-list" class="small" style="margin:10px 0"></div>
    <div class="grid2"><label class="f"><span>Category</span><select id="bu-cat"><option>Agent skills</option><option>Knowledge</option><option>Workflow</option><option>Tools</option><option>Automation instructions</option><option>System documentation</option></select></label>
    <div><span class="small muted">Who should know this?</span><div class="row nf" style="flex-wrap:wrap;gap:12px;margin-top:6px"><label class="toggle"><input type="checkbox" data-ag="all" checked>Everyone</label>${S.st.agents.map((a) => `<label class="toggle"><input type="checkbox" data-ag="${a.id}">${esc(a.name)}</label>`).join('')}</div></div></div>
    <div class="mfoot"><button class="btn" id="mclose">Cancel</button><button class="btn gold" id="bu-ok">Add to BRAIN</button></div>`);
  let files = [];
  const show = () => { $('#bu-list').innerHTML = files.map((f) => `📄 ${esc(f.name)} (${(f.size / 1024).toFixed(1)} KB)`).join('<br>'); };
  const drop = $('#drop'); drop.onclick = () => $('#bu-f').click();
  $('#bu-f').onchange = (e) => { files = [...e.target.files]; show(); };
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over'); }; drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove('over'); files = [...e.dataTransfer.files].filter((f) => f.name.endsWith('.md')); show(); };
  $('#mclose').onclick = closeModal;
  $('#bu-ok').onclick = async () => {
    if (!files.length) return toast('Choose at least one .md file');
    let ag = $$('[data-ag]:checked').map((x) => x.dataset.ag); if (ag.includes('all') || !ag.length) ag = ['all'];
    for (const f of files) await act(() => readFile(f).then((c) => api('/api/brain/upload', 'POST', { filename: f.name, content: c, agents: ag, category: $('#bu-cat').value })));
    toast(`Added ${files.length} file(s) to the BRAIN`); closeModal(); loadBrain();
  };
}

// ------------------------------------------------------------------ KODAH
async function viewKodah(el) {
  el.innerHTML = `<div class="sess"><button class="btn gold" id="k-new" style="width:100%;justify-content:center">+ New session</button><div class="sub" style="margin-top:14px"><span>Sessions</span></div><div id="k-list"></div></div>
    <div class="chat"><div class="msgs" id="k-msgs"></div><div class="composer"><div id="k-banner"></div><textarea id="k-in" placeholder="Ask Kodah: “Add this feature…”, “Fix this issue…”, “Add another skill…”  (⌘/Ctrl + Enter to send)"></textarea>
    <div class="row nf" style="margin-top:8px;justify-content:space-between"><span class="small muted">Kodah is Claude Code working on the Dakie Clips system. Your message is your approval for the change. Uses Claude credits.</span><div class="row nf"><label class="small kbig" title="Kodah normally uses ${esc(S.st.settings.models.kodah)} to save usage. Tick this for big or tricky changes: it uses ${esc(S.st.settings.kodah_big_model || 'opus')} for this message."><input type="checkbox" id="k-big"> Big change (${esc(S.st.settings.kodah_big_model || 'opus')})</label><button class="btn red sm hidden" id="k-stop">Stop</button><button class="btn gold" id="k-send">Send</button></div></div></div></div>`;
  $('#k-new').onclick = async () => { const s = await api('/api/kodah/sessions', 'POST', {}); S.kodahSel = s.id; renderKodahList(); renderKodahChat(); $('#k-in').focus(); };
  $('#k-send').onclick = sendKodah;
  $('#k-in').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) sendKodah(); });
  $('#k-stop').onclick = () => S.kodahSel && act(() => api(`/api/kodah/sessions/${S.kodahSel}/stop`, 'POST', {}), 'Stopping Kodah');
  S.st.claude = await api('/api/claude/status');
  $('#k-banner').innerHTML = claudeBanner();
  if (!S.kodahSel && S.st.kodah[0]) S.kodahSel = S.st.kodah[0].id;
  renderKodahList(); renderKodahChat();
}
function renderKodahList() {
  const l = $('#k-list'); if (!l) return;
  l.innerHTML = (S.st.kodah || []).map((s) => `<div class="sitem ${s.id === S.kodahSel ? 'on' : ''}" data-s="${s.id}"><b>${s.busy ? '⏳ ' : ''}${s.origin === 'dakie' ? '🛠 ' : ''}${esc(s.title)}</b><span>${ago(s.updated)} · ${s.count} msgs</span></div>`).join('') || '<div class="small muted">No sessions yet.</div>';
  $$('.sitem', l).forEach((x) => x.addEventListener('click', () => { S.kodahSel = x.dataset.s; renderKodahList(); renderKodahChat(); }));
}
async function renderKodahChat() {
  const box = $('#k-msgs'); if (!box) return;
  if (!S.kodahSel) { box.innerHTML = `<div class="empty" style="margin-top:60px"><img src="/assets/agents/kodah_wave.gif" style="width:180px;border-radius:14px"><h2>Hi, I'm Kodah.</h2>Start a new session and tell me what to build, fix or add.</div>`; return; }
  const s = await api('/api/kodah/sessions/' + S.kodahSel); S.sess[s.id] = s;
  const live = S.kodahLive[s.id];
  box.innerHTML = s.messages.map(msgHtml).join('') + (s.busy ? liveHtml(live) : '');
  $('#k-stop').classList.toggle('hidden', !s.busy); $('#k-send').disabled = s.busy;
  box.scrollTop = box.scrollHeight;
}
function msgHtml(m) {
  if (m.role === 'owner') return `<div class="msg owner"><div class="me" style="flex:none">YOU</div><div class="bub"><div class="md">${md(m.text)}</div></div></div>`;
  return `<div class="msg"><img src="/assets/agents/kodah.png"><div class="bub">${(m.steps || []).length ? `<details><summary class="small muted">${m.steps.length} step(s)</summary>${m.steps.map((x) => `<div class="step"><b>${esc(x.tool)}</b> ${esc(x.label)}</div>`).join('')}</details>` : ''}<div class="md">${md(m.text || '')}</div>${m.cost ? `<div class="small muted">≈ $${Number(m.cost).toFixed(2)} of usage</div>` : ''}</div></div>`;
}
function liveHtml(live) {
  live = live || { text: '', steps: [] };
  return `<div class="msg" id="k-live"><img src="/assets/agents/kodah.png"><div class="bub">${live.steps.slice(-8).map((x) => `<div class="step"><b>${esc(x.tool)}</b> ${esc(x.label)}</div>`).join('')}<div class="md">${md(live.text)}</div><div class="typing"><span></span><span></span><span></span></div></div></div>`;
}
async function sendKodah() {
  const t = $('#k-in').value.trim(); if (!t) return;
  if (!S.kodahSel) { const s = await api('/api/kodah/sessions', 'POST', {}); S.kodahSel = s.id; }
  const big = $('#k-big')?.checked || false;
  await act(() => api(`/api/kodah/sessions/${S.kodahSel}/send`, 'POST', { text: t, big }));
  if ($('#k-big')) $('#k-big').checked = false;          // Opus is per message: back to the usual model
  $('#k-in').value = ''; S.kodahLive[S.kodahSel] = { text: '', steps: [] }; renderKodahChat();
}
function onKodah(d) {
  const L = (S.kodahLive[d.session] ||= { text: '', steps: [] });
  if (d.event === 'text') L.text += (L.text ? '\n\n' : '') + d.text;
  if (d.event === 'tool') L.steps.push(d.step);
  if (d.event === 'done') { delete S.kodahLive[d.session]; }
  if (S.view === 'kodah' && d.session === S.kodahSel) {
    if (d.event === 'text' || d.event === 'tool') { const el = $('#k-live'); if (el) { el.outerHTML = liveHtml(L); const b = $('#k-msgs'); b.scrollTop = b.scrollHeight; } else renderKodahChat(); }
    else renderKodahChat();
  }
}

// ------------------------------------------------------------------ EDITH (clip progress)
const EDITH_STAGES = [['downloaded', 'Downloaded'], ['planned', 'Planned'], ['edited', 'Edited'], ['packaged', 'Packaged'], ['published', 'Published']];
async function viewEdith(el) {
  const r = await api('/api/edith');
  if (S.view !== 'edith') return;
  const t = r.totals, ed = agentById('edith') || {}, live = ed.live || {};
  const target = S.st.today?.target || 20;
  const pct = (a, b) => b ? Math.min(100, Math.round(a / b * 100)) : 0;
  const stageCell = (c, k) => `<td class="ec ${c[k] ? 'on' : ''}" title="${esc(k)}">${c[k] ? '✓' : '·'}</td>`;
  const proj = (p) => {
    const n = p.target || p.clips.length, cnt = (k) => p.clips.filter((c) => c[k]).length;
    const j = p.job, active = j && ['running', 'waiting', 'paused'].includes(j.status) && j.stage !== 'done';
    const state = active ? `<span class="pill ${j.status === 'running' ? 'gold' : ''}">${esc(j.status)} · ${esc(j.stage)}</span> <span class="small muted">${esc(j.progress || '')}</span>`
      : !p.clips.length ? `<span class="small muted">${p.top20 ? 'Top 20 picked, not downloaded yet' : p.scanned ? 'Scanned, picking moments' : 'Not started'}</span>`
      : cnt('published') >= n ? '<span class="pill green">all published</span>' : '';
    return `<details class="card eproj" ${active ? 'open' : ''}><summary><b>${esc(p.title)}</b> <span class="muted small">${esc(p.channel || '')}</span><span class="grow"></span>${state}</summary>
      <div class="estrip">${EDITH_STAGES.map(([k, l]) => `<div><span class="small muted">${l}</span><b>${cnt(k)} / ${n}</b><div class="bar"><i style="width:${pct(cnt(k), n)}%"></i></div></div>`).join('')}</div>
      ${p.clips.length ? `<table class="t etab"><tr><th></th><th>#</th><th>Clip</th>${EDITH_STAGES.map(([, l]) => `<th>${l}</th>`).join('')}</tr>
      ${p.clips.map((c) => `<tr><td>${c.thumb ? `<img class="ethumb" src="${esc(c.thumb)}" loading="lazy">` : ''}</td><td>${c.n}</td>
        <td>${c.video ? `<a href="${esc(c.video)}" target="_blank">${esc(c.title || 'clip ' + c.n)}</a>` : esc(c.title || '')}</td>${EDITH_STAGES.map(([k]) => stageCell(c, k)).join('')}</tr>`).join('')}</table>` : ''}
      <div class="small muted mono">${esc(p.name)}</div></details>`;
  };
  el.innerHTML = `<div class="row nf"><img src="${esc(ed.avatar || '/assets/agents/edith.png')}" style="width:46px;height:46px;border-radius:10px"><div><h1 style="margin:0">Edith's progress</h1>
    <p class="lead" style="margin:2px 0 0">${esc(live.text || live.status || 'Idle')}${live.status ? ` <span class="pill">${esc(live.status)}</span>` : ''}</p></div><span class="grow"></span><button class="btn sm" id="e-ref">↻ Refresh</button></div><br>
  <div class="grid3"><div class="tile"><b>${t.downloaded_today}</b><span>clips downloaded today</span></div>
    <div class="tile"><b>${t.edited_today} / ${target}</b><span>clips edited today (target)</span><div class="bar" style="margin-top:6px"><i style="width:${pct(t.edited_today, target)}%"></i></div></div>
    <div class="tile"><b>${r.projects.filter((p) => p.job && ['running', 'waiting', 'paused'].includes(p.job.status) && p.job.stage !== 'done').length}</b><span>streams in progress</span></div></div><br>
  <div class="card"><h3>📦 All time</h3><div class="estrip">${EDITH_STAGES.map(([k, l]) => `<div><span class="small muted">${l}</span><b>${t[k]}</b></div>`).join('')}</div>
    <p class="small muted">Downloaded = clip cut from the stream · Planned = edit plan written · Edited = rendered video · Packaged = in final/ with titles · Published = live on at least one platform.</p></div>
  ${r.projects.map(proj).join('') || '<div class="empty">No projects yet.</div>'}`;
  $('#e-ref').onclick = () => viewEdith(el);
}

// ------------------------------------------------------------------ POSEO (publish plan progress)
const PLAT_ICON = { youtube: '▶️ YouTube', facebook: '📘 Facebook', instagram: '📸 Instagram', tiktok: '🎵 TikTok' };
const PLAN_STATE = { waiting: ['gold', 'Waiting for approval'], uploading: ['gold', 'Uploading…'], done: ['green', 'All posted'],
  expired: ['', 'Expired (older than 24 h): needs a new plan'], ready: ['', 'Approved / ready'], none: ['', 'No plan yet'] };
const POSEO_STEPS = [['meta', 'Writing copy'], ['review_meta', 'Dakie reviews copy'], ['publish_plan', 'Building plan'], ['publish_approval', 'Approval'], ['publish', 'Uploading']];
async function viewPoseo(el) {
  const r = await api('/api/poseo');
  if (S.view !== 'poseo') return;
  const t = r.totals, po = agentById('poseo') || {}, live = po.live || {};
  const pct = (a, b) => b ? Math.min(100, Math.round(a / b * 100)) : 0;
  const cell = (c) => !c ? '<td class="ec">·</td>'
    : c.state === 'posted' ? `<td class="ec on" title="${esc(c.note || 'posted')}">${c.url ? `<a href="${esc(c.url)}" target="_blank">✓</a>` : '✓'}</td>`
    : c.state === 'failed' ? `<td class="ec bad" title="${esc(c.error)}">✗</td>`
    : c.state === 'uploading' ? '<td class="ec up" title="uploading now">⏳</td>'
    : '<td class="ec q" title="in the plan, waiting">○</td>';
  const steps = (j) => { const i = POSEO_STEPS.findIndex(([k]) => k === j.stage);
    return `<div class="psteps">${POSEO_STEPS.map(([k, l], n) => `<span class="${n < i ? 'done' : n === i ? 'now' : ''}">${l}</span>`).join('')}</div>`; };
  const post = (plat, c) => `<div class="pcopy"><div class="row nf"><b>${PLAT_ICON[plat] || esc(plat)}</b>${c.privacy ? ` <span class="pill">${esc(c.privacy)}</span>` : ''}</div>
      ${c.title ? `<div class="small muted">Title</div><div><b>${esc(c.title)}</b></div>` : ''}
      <div class="small muted">${plat === 'youtube' ? 'Description' : 'Caption'}</div><pre class="logbox" style="white-space:pre-wrap;max-height:none">${esc(c.text || '(empty)')}</pre>
      ${c.hashtags?.length ? `<div class="small muted">Hashtags</div><div class="small">${esc(c.hashtags.join(' '))}</div>` : ''}
      ${c.tags?.length ? `<div class="small muted">Tags</div><div class="small">${c.tags.map((x) => `<span class="pill">${esc(x)}</span>`).join(' ')}</div>` : ''}
      ${c.flags?.length ? `<details class="small"><summary>Checks (${c.flags.length})</summary><ul>${c.flags.map((f) => `<li>${esc(f.replace(/\*\*/g, ''))}</li>`).join('')}</ul></details>` : ''}</div>`;
  const contents = (p) => {
    const cs = Object.entries(p.contents || {});
    if (!cs.length) return '';
    return `<details class="small"><summary><b>📝 Contents: titles, descriptions, hashtags (${cs.length} clips)</b></summary>
      ${cs.map(([n, c]) => { const s = c.seo || {};
        return `<details class="card" style="margin:6px 0"><summary><b>Clip ${esc(n)}</b> <span class="muted">${esc(Object.values(c.posts)[0]?.title || Object.values(c.posts)[0]?.text.split('\n')[0] || '')}</span>${c.from_plan ? '' : ' <span class="pill">draft, not in plan yet</span>'}</summary>
          ${s.primary_keyword ? `<p class="small"><b>SEO:</b> ${esc(s.primary_keyword)}${s.secondary_keywords?.length ? ' · ' + esc(s.secondary_keywords.join(', ')) : ''}${s.posting_times ? `<br><span class="muted">Best time: ${esc(s.posting_times)}</span>` : ''}</p>` : ''}
          <div class="grid2">${Object.entries(c.posts).map(([pl, x]) => post(pl, x)).join('')}</div></details>`; }).join('')}</details>`;
  };
  const proj = (p) => {
    const pl = p.plan, items = pl?.items || [], cnt = (s) => items.filter((i) => i.state === s).length;
    const j = p.job, [pc, plab] = PLAN_STATE[pl?.state || 'none'];
    const state = j && !j.poseo ? `<span class="pill">with Edith · ${esc(j.label)}</span>` : `<span class="pill ${pc}">${esc(plab)}</span>`;
    const fails = items.filter((i) => i.state === 'failed');
    return `<details class="card eproj" ${j?.poseo || pl?.state === 'waiting' || pl?.state === 'uploading' ? 'open' : ''}><summary><b>${esc(p.title)}</b> <span class="muted small">${esc(p.channel || '')}</span><span class="grow"></span>${state}</summary>
      ${j?.poseo ? steps(j) + (j.progress ? `<p class="small muted">${esc(j.progress)}</p>` : '') : ''}
      ${pl?.state === 'waiting' ? `<p><a class="btn sm gold" href="#/approvals">Review &amp; approve plan ${esc(pl.id)} →</a></p>` : ''}
      <div class="estrip">
        <div><span class="small muted">Copy written</span><b>${p.copy} / ${p.clips.length}</b><div class="bar"><i style="width:${pct(p.copy, p.clips.length)}%"></i></div></div>
        <div><span class="small muted">In plan</span><b>${items.length}</b></div>
        <div><span class="small muted">Posted</span><b>${cnt('posted')} / ${items.length}</b><div class="bar"><i style="width:${pct(cnt('posted'), items.length)}%"></i></div></div>
        <div><span class="small muted">Waiting</span><b>${cnt('queued') + cnt('uploading')}</b></div>
        <div><span class="small muted">Failed</span><b style="${fails.length ? 'color:var(--crit)' : ''}">${fails.length}</b></div></div>
      ${pl ? `<p class="small muted">Plan <span class="mono">${esc(pl.id)}</span> · made ${ago(pl.created)}${pl.not_connected.length ? ' · enabled but not connected: ' + esc(pl.not_connected.join(', ')) : ''}</p>` : ''}
      ${p.platforms.length ? `<table class="t etab"><tr><th>Clip</th>${p.platforms.map((x) => `<th>${PLAT_ICON[x] || esc(x)}</th>`).join('')}</tr>
        ${p.clips.map((n) => { const it = items.find((i) => i.clip === n);
          return `<tr><td>${n}${it?.title ? ` <span class="small muted">${esc(it.title)}</span>` : ''}</td>${p.platforms.map((x) => cell(p.cells[n + ':' + x])).join('')}</tr>`; }).join('')}</table>
        <p class="small muted">✓ posted (click for link) · ⏳ uploading now · ○ in plan, waiting · ✗ failed (hover for the error) · · not planned</p>` : ''}
      ${contents(p)}
      ${fails.length ? `<div class="small"><b>Failed uploads</b><ul>${fails.map((f) => `<li>Clip ${f.clip} → ${esc(f.platform)}: ${esc(f.error.slice(0, 200))}</li>`).join('')}</ul></div>` : ''}
      ${pl?.skipped.length ? `<details class="small muted"><summary>Skipped (${pl.skipped.length})</summary><ul>${pl.skipped.map((s) => `<li>${esc(s)}</li>`).join('')}</ul></details>` : ''}
      <div class="small muted mono">${esc(p.name)}</div></details>`;
  };
  const byp = Object.entries(t.by_platform).map(([k, v]) => `${PLAT_ICON[k] || k} ${v}`).join(' · ') || 'nothing yet';
  el.innerHTML = `<div class="row nf"><img src="${esc(po.avatar || '/assets/agents/poseo.png')}" style="width:46px;height:46px;border-radius:10px"><div><h1 style="margin:0">Poseo's publish plans</h1>
    <p class="lead" style="margin:2px 0 0">${esc(live.text || live.status || 'Idle')}${live.status ? ` <span class="pill">${esc(live.status)}</span>` : ''}</p></div><span class="grow"></span><button class="btn sm" id="p-ref">↻ Refresh</button></div><br>
  <div class="grid3"><div class="tile"><b>${t.posted_today}</b><span>uploads posted today</span></div>
    <div class="tile"><b>${t.queued}</b><span>uploads waiting in plans</span></div>
    <div class="tile"><b style="${t.failed_today ? 'color:var(--crit)' : ''}">${t.failed_today}</b><span>failed today</span></div></div><br>
  <div class="card"><h3>📣 All time</h3><p><b>${t.posted}</b> posts live · ${byp}</p></div>
  ${r.projects.map(proj).join('') || '<div class="empty">No finished clips yet. Poseo starts once Edith packages clips into final/.</div>'}`;
  $('#p-ref').onclick = () => viewPoseo(el);
}

// ------------------------------------------------------------------ REPORTS
async function viewReports(el) {
  const [reps, acts] = await Promise.all([api('/api/reports'), api('/api/activity?limit=500&since=' + (Date.now() / 1000 - 86400))]);
  const t = S.st.today = await api('/api/summary');
  const hours = {}; for (const a of acts) { const h = fmtTime(a.t).slice(0, 2) + ':00'; (hours[h] ||= []).push(a); }
  el.innerHTML = `<h1>Reports</h1><p class="lead">Dakie sends the daily report at ${S.st.settings.report_time} PH and the weekly report on ${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][S.st.settings.weekly_day]} (with the team meeting).</p>
  <div class="grid3"><div class="tile"><b>${t.streams_found}</b><span>streams found</span></div><div class="tile"><b>${t.clips_edited} / ${t.target}</b><span>clips edited</span></div><div class="tile"><b>${t.posts}</b><span>posts live</span></div></div><br>
  <div class="row nf"><button class="btn gold" id="r-d">Send daily report now</button><button class="btn" id="r-w">Send weekly report</button><button class="btn" id="r-m">Hold a team meeting</button><button class="btn" id="r-i">Lukie: study viral Shorts</button></div><br>
  <div class="grid2"><div class="card"><h3>⏱ Timeline (last 24 h)</h3>${Object.entries(hours).map(([h, xs]) => `<div class="bgroup">${h}</div>${xs.map((x) => `<div class="small" style="margin:3px 0"><b>${esc(nameOf(x.agent))}</b> ${esc(x.text)}</div>`).join('')}`).join('') || '<div class="empty">Quiet day.</div>'}</div>
  <div class="card"><h3>🏆 Reports</h3>${reps.map((r) => `<details ${r === reps[0] ? 'open' : ''}><summary><b>${r.kind === 'weekly' ? 'Weekly' : 'Daily'}</b> · ${esc(r.day)}</summary><pre class="logbox">${esc(r.text)}</pre></details>`).join('') || '<div class="empty">No reports yet.</div>'}</div></div>`;
  $('#r-d').onclick = () => act(() => api('/api/reports/daily', 'POST', {}), 'Daily report sent').then(() => viewReports(el));
  $('#r-w').onclick = () => act(() => api('/api/reports/weekly', 'POST', {}), 'Weekly report sent (checking YouTube views can take a minute)').then(() => viewReports(el));
  $('#r-m').onclick = () => act(() => api('/api/meeting', 'POST', {}), 'Everyone is heading to the 3F meeting room');
  $('#r-i').onclick = () => act(() => api('/api/insights/run', 'POST', {}), 'Lukie is studying viral Shorts (uses a few credits)');
}

// ------------------------------------------------------------------ SETTINGS
async function viewSettings(el) {
  const s = S.st.settings; S.st.claude = await api('/api/claude/status'); const c = S.st.claude;
  const st = await api('/api/state'); const sec = st.secrets_set;
  const gate = (k, label, note) => `<tr><td><b>${label}</b><div class="small muted">${note}</div></td><td><select data-gate="${k}"><option value="dakie" ${s.approvals[k] === 'dakie' ? 'selected' : ''}>Dakie decides</option><option value="owner" ${s.approvals[k] === 'owner' ? 'selected' : ''}>I decide</option><option value="timed" ${s.approvals[k] === 'timed' ? 'selected' : ''}>I decide, Dakie after ${s.takeover_min || 5} min</option></select></td></tr>`;
  el.innerHTML = `<h1>Settings</h1><p class="lead">Everything runs on this Mac at http://localhost:4747.</p>
  <div class="grid2"><div>
    <div class="card"><h3>🤖 Claude engine</h3>
      <div>${c.loggedIn ? '<span class="pill green">Signed in</span>' : '<span class="pill red">Not signed in</span>'} <span class="small muted">${esc(c.version || '')} ${esc(c.authMethod || '')}</span></div>
      <div class="small muted mono" style="margin:6px 0;word-break:break-all">${esc(c.bin || 'not found')}</div>
      <div class="row nf"><button class="btn gold sm" onclick="window.__login()">Sign in (opens Terminal)</button><button class="btn sm" id="s-chk">Check again</button></div>
      <p class="small muted">Or in Terminal: <code>agentzee login</code>. Agents use your Claude plan; the office animation never does.</p></div>
    <div class="card"><h3>⏰ Autopilot (PH time)</h3>
      <label class="toggle"><input type="checkbox" data-k="autopilot" ${s.autopilot ? 'checked' : ''}>Run the daily routine automatically</label><br><br>
      <label class="toggle"><input type="checkbox" data-k="auto_start_jobs" ${s.auto_start_jobs ? 'checked' : ''}>Start approved streams automatically (one at a time)</label><br><br>
      <div class="row"><label class="f"><span>Lukie's research</span><input type="time" data-k="research_time" value="${s.research_time}"></label><label class="f"><span>Daily report</span><input type="time" data-k="report_time" value="${s.report_time}"></label><label class="f"><span>Jannet's cleanup</span><input type="time" data-k="cleanup_time" value="${s.cleanup_time}"></label></div>
      <label class="f"><span>Weekly report + meeting day</span><select data-k="weekly_day" data-num>${['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].map((d, i) => `<option value="${i}" ${s.weekly_day === i ? 'selected' : ''}>${d}</option>`).join('')}</select></label>
      <label class="toggle"><input type="checkbox" data-k="weekly_insights" ${s.weekly_insights ? 'checked' : ''}>Lukie studies viral Shorts weekly</label></div>
    <div class="card"><h3>🎯 Targets</h3><div class="row"><label class="f"><span>Streams per day</span><input type="number" data-k="links_per_day" data-num value="${s.links_per_day}"></label><label class="f"><span>Clips per stream</span><input type="number" data-k="clips_per_stream" data-num value="${s.clips_per_stream}"></label></div>
      <div class="row"><label class="f"><span>Min views</span><input type="number" data-k="min_views" data-num value="${s.min_views}"></label><label class="f"><span>Max views</span><input type="number" data-k="max_views" data-num value="${s.max_views}"></label><label class="f"><span>Min length (min)</span><input type="number" data-k="min_duration_min" data-num value="${s.min_duration_min}"></label><label class="f" title="Skip streams longer than this (long transcripts slow Edith down). 0 = no limit"><span>Max length (min)</span><input type="number" data-k="max_duration_min" data-num min="0" value="${s.max_duration_min}"></label></div>
      <label class="toggle"><input type="checkbox" data-k="english_only" ${s.english_only !== false ? 'checked' : ''}>Lukie only picks English-language streams</label><br><br>
      <label class="toggle"><input type="checkbox" data-k="allow_yellow_rights" ${s.allow_yellow_rights ? 'checked' : ''}>Clip YELLOW-rights streams without asking me (I have the streamers' permission or a clipping program)</label></div>
  </div><div>
    <div class="card"><h3>✅ Who approves what</h3><table class="t">
      ${gate('research_plan', "Lukie's daily stream plan", 'Rule check: views, length, not used before')}
      ${gate('top10', 'Top 10 of 20 moments', 'Dakie picks with AI (or takes over if you run out of time)')}
      ${gate('final_clips', 'Finished clips', 'Dakie checks frames with AI; can send back to Edith')}
      ${gate('publish_meta', 'Titles, captions, hashtags, SEO', 'Dakie reviews with AI; can send back to Poseo')}
      ${gate('publish_run', 'Publishing to your accounts', 'Recommended: you. TikTok needs your account set to Private first.')}
      ${gate('cleanup', 'Moving files to the Trash', 'Dakie verifies the publish logs first')}
      <tr><td><b>Dakie takes over after</b><div class="small muted">For gates set to “I decide, Dakie after N min”. If you don't answer in time, Dakie reviews and decides. Your answer wins if you reply first.</div></td><td><input type="number" min="1" max="1440" data-k="takeover_min" data-num value="${s.takeover_min || 5}" style="width:80px"> <span class="small muted">minutes</span></td></tr>
      <tr><td><b>System changes (Kodah)</b><div class="small muted">Always you</div></td><td><span class="pill gold">I decide</span></td></tr>
      <tr><td><b>RED rights</b><div class="small muted">Always you</div></td><td><span class="pill gold">I decide</span></td></tr></table></div>
    <div class="card"><h3>📱 Reports & approvals on your phone</h3>
      <label class="toggle"><input type="checkbox" data-n="mac" ${s.notify.mac ? 'checked' : ''}>macOS notifications</label><br><br>
      <label class="toggle"><input type="checkbox" data-n="telegram" ${s.notify.telegram ? 'checked' : ''}><b>Telegram</b> (two-way: approve from your phone)</label>
      <div class="small muted" style="margin:6px 0">Create a bot with @BotFather, paste its token, send your bot any message, then click “Find my chat”. ${sec.telegram_token ? '✅ token saved' : ''} ${sec.telegram_chat_id ? '✅ chat linked' : ''}</div>
      <div class="row"><input type="password" id="tg-tok" placeholder="Bot token (saved locally, never shown again)"><button class="btn sm" id="tg-save" style="flex:none">Save</button><button class="btn sm" id="tg-find" style="flex:none">Find my chat</button></div><br>
      <label class="toggle"><input type="checkbox" data-n="whatsapp" ${s.notify.whatsapp ? 'checked' : ''}><b>WhatsApp</b> (Meta Cloud API, one-way)</label>
      <div class="small muted" style="margin:6px 0">From your Meta app → WhatsApp → API Setup: access token, phone number ID, and your number (with country code, e.g. 63917…). ${sec.whatsapp_token ? '✅ saved' : ''}</div>
      <div class="row"><input type="password" id="wa-tok" placeholder="Access token"><input id="wa-pid" placeholder="Phone number ID"><input id="wa-to" placeholder="Your number"></div>
      <div class="row nf" style="margin-top:8px"><button class="btn sm" id="wa-save">Save WhatsApp</button><button class="btn sm gold" id="n-test">Send a test</button></div></div>
    <div class="card"><h3>🎬 Clipping engine</h3>${st.engine.installed ? '<span class="pill green">Connected</span>' : '<span class="pill red">Missing</span>'} <b>dakie-clips</b><div class="small muted mono" style="margin-top:6px">${esc(st.engine.path)}<br>${esc(st.engine.commit || '')}</div><p class="small muted">Agent-zee (repo <a href="https://github.com/raycreatesbuzzness-dakie/dakie-agentzee" target="_blank">dakie-agentzee</a>) drives this engine (repo <a href="https://github.com/raycreatesbuzzness-dakie/dakie-clips" target="_blank">dakie-clips</a>). Update both with <code>agentzee update</code>.</p></div>
    <div class="card"><h3>🔌 Publishing accounts</h3><pre class="logbox" id="pubst">Loading…</pre><p class="small muted">Connect or reconnect accounts in Terminal: <code>dakie publish setup youtube|meta|tiktok</code>.</p></div>
    <div class="card"><h3>🛠 System</h3><label class="f"><span>Kodah's file permissions</span><select data-k="kodah_permission"><option value="acceptEdits" ${s.kodah_permission === 'acceptEdits' ? 'selected' : ''}>Edit files + safe commands (recommended)</option><option value="plan" ${s.kodah_permission === 'plan' ? 'selected' : ''}>Plan only (no changes)</option></select></label>
      <button class="btn" id="s-restart">Restart server</button> <span class="small muted">Stop everything: <code>agentzee stop</code></span></div>
  </div></div>`;
  api('/api/publish/status').then((r) => { const p = $('#pubst'); if (p) p.textContent = r.text; });
  const save = (patch) => act(() => api('/api/settings', 'POST', patch), 'Saved').then((ns) => { S.st.settings = ns; });
  $$('[data-k]', el).forEach((i) => i.addEventListener('change', () => { const v = i.type === 'checkbox' ? i.checked : i.hasAttribute('data-num') ? Number(i.value) : i.value; save({ [i.dataset.k]: v }).then(() => { if (i.dataset.k === 'takeover_min') viewSettings(el); }); }));
  $$('[data-gate]', el).forEach((i) => i.addEventListener('change', () => save({ approvals: { [i.dataset.gate]: i.value } })));
  $$('[data-n]', el).forEach((i) => i.addEventListener('change', () => save({ notify: { [i.dataset.n]: i.checked } })));
  $('#s-chk').onclick = async () => { S.st.claude = await api('/api/claude/status?force=1'); viewSettings(el); };
  $('#tg-save').onclick = () => act(() => api('/api/secrets', 'POST', { telegram_token: $('#tg-tok').value.trim() }), 'Telegram token saved').then(() => { $('#tg-tok').value = ''; });
  $('#tg-find').onclick = () => act(() => api('/api/telegram/find-chat', 'POST', {})).then((r) => toast(r.chat_id ? 'Chat linked ✅ Turn on Telegram and send a test.' : 'No message found. Send your bot “hi” first, then try again.', 6000));
  $('#wa-save').onclick = () => act(() => api('/api/secrets', 'POST', { whatsapp_token: $('#wa-tok').value.trim(), whatsapp_phone_id: $('#wa-pid').value.trim(), whatsapp_to: $('#wa-to').value.trim().replace(/[^0-9]/g, '') }), 'WhatsApp saved').then(() => { $('#wa-tok').value = ''; });
  $('#n-test').onclick = () => act(() => api('/api/notify/test', 'POST', {})).then((r) => toast('Sent: ' + Object.entries(r).map(([k, v]) => `${k} ${v ? '✅' : '❌'}`).join(' ')));
  $('#s-restart').onclick = () => act(() => api('/api/system/restart', 'POST', {}), 'Restarting… the page reconnects by itself');
}

boot().catch((e) => { document.body.innerHTML = `<div style="padding:40px;color:#fff">Couldn't load Agent-zee: ${esc(e.message)}</div>`; });
