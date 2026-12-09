'use strict';
const S = { state: null, sid: null, eid: null, tab: 'storyboard', detail: null, view: 'episode' };
const $ = (sel) => document.querySelector(sel);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = (v) => '$' + Number(v || 0).toFixed(2);
const mins = (s) => { s = Math.round(s || 0); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const file = (path) => `/files/${encodeURIComponent(S.sid)}/episodes/${encodeURIComponent(S.eid)}/${path}`;

async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.remove('hidden'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.add('hidden'), 3500); }
function modal(html) { $('#sheet').innerHTML = html; $('#modal').classList.remove('hidden'); }
function closeModal() { $('#modal').classList.add('hidden'); }
$('#modal').addEventListener('click', (e) => { if (e.target.id === 'modal') closeModal(); });

async function refresh(full) {
  S.state = await api('/api/state');
  renderSidebar();
  const job = S.eid && S.state.jobs[S.eid];
  if (full || (job && (job.state === 'running' || S._wasRunning))) {
    if (S.sid && S.eid) S.detail = await api(`/api/series/${S.sid}/episodes/${S.eid}`);
    S._wasRunning = job && job.state === 'running';
    renderMain();
  }
}

function renderSidebar() {
  const list = S.state.series.map((s) => `
    <div class="series"><div class="series-title"><span>${esc(s.title)}</span>
      <button class="ghost" onclick="newEpisode('${esc(s.id)}')">+ Episode</button></div>
      ${s.episodes.map((e) => `<div class="ep ${e.id === S.eid ? 'active' : ''}" onclick="openEpisode('${esc(s.id)}','${esc(e.id)}')">
        <span>${e.number}. ${esc(e.title)}</span><span class="dot ${esc(e.status)}"></span></div>`).join('') || '<div class="ep muted">No episodes yet</div>'}
    </div>`).join('');
  $('#series-list').innerHTML = list;
  const live = S.state.live;
  const names = { writer: 'Writer', image: 'Images', video: 'Animation', lipsync: 'Lip sync', voice: 'Voices', music: 'Music' };
  $('#provider-chips').innerHTML = Object.entries(names).map(([k, n]) => `<span class="chip ${live[k] ? 'live' : ''}">${n}: ${esc(live[k] || 'demo')}</span>`).join('');
}

function renderMain() {
  if (S.view === 'settings') return renderSettings();
  if (!S.detail) return renderWelcome();
  const { series, episode, estimate, remaining } = S.detail;
  const job = S.state.jobs[episode.id];
  const running = job && job.state === 'running';
  const shots = episode.scenes.flatMap((s) => s.shots);
  const runtime = shots.reduce((a, s) => a + (s.duration || 0), 0);
  const counts = { still: 0, motion: 0, hero: 0 }; shots.forEach((s) => counts[s.kind]++);
  const pct = job && job.total ? Math.round(100 * job.done / job.total) : 0;
  $('#main').innerHTML = `
    <section class="hero"><div>
      <div class="crumb">${esc(series.title)} · Épisode ${episode.number}</div>
      <h1>${esc(episode.title)}</h1>
      <span class="pill">${esc(episode.status)}</span><span class="pill">${shots.length} shots</span><span class="pill">${mins(runtime)} runtime</span>
      ${episode.upload ? `<span class="pill"><a href="${esc(episode.upload.url)}" target="_blank">On YouTube ↗</a></span>` : ''}
    </div>
    <div class="actions">
      <button class="primary" ${running ? 'disabled' : ''} onclick="run('make')">${episode.render ? 'Re-make episode' : 'Make episode'}</button>
      <button class="blue" ${running || !episode.render ? 'disabled' : ''} onclick="S.tab='publish';renderMain()">Publish</button>
      <select onchange="if(this.value){run(this.value);this.value=''}" style="width:auto" ${running ? 'disabled' : ''}>
        <option value="">More…</option><option value="storyboard">Rewrite storyboard</option><option value="produce">Generate assets only</option><option value="render">Re-cut video only</option>
      </select>
    </div>
    ${job && (running || job.state === 'failed') ? `<div class="progress">${running ? `<div class="bar"><div style="width:${pct}%"></div></div>` : ''}
      <div class="msg">${esc(job.action)} · ${esc(job.message)}</div>${job.error ? `<div class="error">${esc(job.error)}</div>` : ''}</div>` : ''}
    </section>
    <div class="tiles">
      <div class="tile"><div class="k">Estimated cost</div><div class="v">${money(estimate.total)}</div><div class="s">${money(remaining.total)} still to generate</div></div>
      <div class="tile"><div class="k">Spent</div><div class="v">${money((episode.spend || {}).total)}</div><div class="s">budget ${money(S.state.settings.budget_usd_per_episode)}</div></div>
      <div class="tile"><div class="k">Shot mix</div><div class="v">${counts.hero}·${counts.motion}·${counts.still}</div><div class="s">hero · motion · still</div></div>
      <div class="tile"><div class="k">Writer</div><div class="v" style="font-size:16px">${esc(episode.writer || '—')}</div><div class="s">${esc(S.state.live.writer ? 'Claude can write from a premise' : 'add an Anthropic key to write from a premise')}</div></div>
    </div>
    <div class="tabs">${[['script', 'Script'], ['storyboard', 'Storyboard'], ['cast', 'Cast'], ['publish', 'Watch & publish'], ['log', 'Log']]
      .map(([k, n]) => `<button class="${S.tab === k ? 'on' : ''}" onclick="S.tab='${k}';renderMain()">${n}</button>`).join('')}</div>
    <div id="tab">${({ script: tabScript, storyboard: tabStoryboard, cast: tabCast, publish: tabPublish, log: tabLog })[S.tab]()}</div>`;
}

function tabScript() {
  const e = S.detail.episode;
  return `<div class="panel"><label>Title</label><input id="ep-title" value="${esc(e.title)}">
    <label>Script or premise — a premise needs the writer (Anthropic key); a script uses lines like <code>KOFFI (souriant): …</code> and <code>SCÈNE 2 – Plateau, midi</code></label>
    <textarea id="ep-script" style="min-height:380px">${esc(e.script)}</textarea>
    <div class="row" style="margin-top:12px"><div><label>Target runtime (minutes)</label><input id="ep-minutes" type="number" min="1" max="30" value="10"></div>
    <div style="display:flex;gap:10px;justify-content:flex-end"><button onclick="saveScript()">Save</button><button class="primary" onclick="saveScript().then(()=>run('storyboard'))">Write storyboard</button></div></div></div>`;
}

function tabStoryboard() {
  const e = S.detail.episode;
  if (!e.scenes.length) return `<div class="panel empty"><p>No storyboard yet. Press <b>Make episode</b> or write the storyboard from the Script tab.</p></div>`;
  return e.scenes.map((sc) => `<div class="scene"><h3>${esc(sc.heading)}</h3><div class="sum">${esc(sc.summary || (sc.location !== sc.heading ? sc.location : ''))}</div>
    <div class="shots">${sc.shots.map((s) => {
      const img = s.assets && s.assets.image ? `style="background-image:url('${file(s.assets.image)}')"` : '';
      const lines = (s.narration ? [`<div class="line"><b>Narration</b> ${esc(s.narration)}</div>`] : [])
        .concat(s.dialogue.map((l) => `<div class="line"><b>${esc(l.character)}</b> ${esc(l.text)}</div>`)).join('');
      return `<div class="shot ${esc(s.status)}" onclick="editShot('${esc(s.id)}')"><div class="img" ${img}>
        <span class="chip k-${esc(s.kind)}">${esc(s.kind)}</span><span class="chip">${esc(s.camera.replace('_', ' '))}</span><span class="chip">${(s.duration || 0).toFixed(1)}s</span>
        ${s.assets && (s.assets.lipsync || s.assets.video) ? `<span class="chip live">${s.assets.lipsync ? 'lip sync' : 'animated'}</span>` : ''}</div>
        <div class="body"><div class="desc">${esc(s.description)}</div>${lines}${s.error ? `<div class="line" style="color:var(--red)">${esc(s.error)}</div>` : ''}</div></div>`;
    }).join('')}</div></div>`).join('');
}

function findShot(id) { for (const sc of S.detail.episode.scenes) for (const s of sc.shots) if (s.id === id) return s; }

function editShot(id) {
  const s = findShot(id);
  const lines = s.dialogue.map((l) => `${l.character}${l.emotion ? ` (${l.emotion})` : ''}: ${l.text}`).join('\n');
  const opt = (list, v) => list.map((x) => `<option ${x === v ? 'selected' : ''}>${x}</option>`).join('');
  modal(`<h2>Shot ${esc(s.id)}</h2>
    ${s.assets && s.assets.lipsync ? `<video src="${file(s.assets.lipsync)}" controls></video>` : s.assets && s.assets.video ? `<video src="${file(s.assets.video)}" controls></video>`
      : s.assets && s.assets.image ? `<img src="${file(s.assets.image)}" style="width:100%;border-radius:12px">` : ''}
    <label>What we see (English prompt)</label><textarea id="sh-desc">${esc(s.description)}</textarea>
    <div class="row"><div><label>Kind</label><select id="sh-kind">${opt(['still', 'motion', 'hero'], s.kind)}</select></div>
      <div><label>Camera</label><select id="sh-cam">${opt(['static', 'push_in', 'pull_out', 'pan_left', 'pan_right', 'tilt_up', 'tilt_down'], s.camera)}</select></div>
      <div><label>Duration (s)</label><input id="sh-dur" type="number" step="0.5" value="${s.duration}"></div></div>
    <label>Characters in frame (comma separated)</label><input id="sh-chars" value="${esc(s.characters.join(', '))}">
    <label>Dialogue, one line each: NAME (emotion): text</label><textarea id="sh-lines">${esc(lines)}</textarea>
    <label>Narration (voice-over)</label><input id="sh-narr" value="${esc(s.narration)}">
    <div class="foot"><button class="ghost" onclick="closeModal()">Cancel</button><button onclick="saveShot('${esc(id)}')">Save</button>
      <button class="primary" onclick="saveShot('${esc(id)}', true)">Save and regenerate</button></div>`);
}

async function saveShot(id, regenerate) {
  const dialogue = $('#sh-lines').value.split('\n').map((l) => l.match(/^\s*([^:(]+?)\s*(?:\(([^)]*)\))?\s*:\s*(.+)$/)).filter(Boolean)
    .map((m) => ({ character: m[1].trim(), emotion: (m[2] || '').trim(), text: m[3].trim() }));
  try {
    await api(`/api/series/${S.sid}/episodes/${S.eid}/shots/${id}`, {
      description: $('#sh-desc').value, kind: $('#sh-kind').value, camera: $('#sh-cam').value, duration: parseFloat($('#sh-dur').value) || 0,
      characters: $('#sh-chars').value.split(',').map((x) => x.trim()).filter(Boolean), dialogue, narration: $('#sh-narr').value });
    closeModal();
    if (regenerate) await run('produce', { shots: [id] }); else { toast('Shot saved'); await refresh(true); }
  } catch (err) { toast(err.message); }
}

function tabCast() {
  const series = S.detail.series;
  return `<div class="panel"><div class="row"><div><label>Series art style (added to every image prompt)</label><textarea id="style" style="min-height:70px">${esc(series.style)}</textarea></div></div>
    <div style="display:flex;justify-content:flex-end;margin-top:10px"><button onclick="saveStyle()">Save style</button></div></div>
    <div class="cast">${series.characters.map((c) => `<div class="member"><div class="img" style="${c.ref_image ? `background-image:url('/files/${esc(series.id)}/${esc(c.ref_image)}')` : ''}"></div>
      <div class="body"><b>${esc(c.name)}</b><div class="muted" style="margin:6px 0 10px;font-size:12px">${esc(c.description || 'No description yet')}</div>
      <div class="muted" style="font-size:12px">Voice: ${esc(c.voice_id || 'chosen automatically')}</div>
      <div style="display:flex;gap:8px;margin-top:10px"><button class="small" onclick="editCharacter('${esc(c.id)}')">Edit</button>
      <button class="small ghost" onclick="redraw('${esc(c.id)}')">Redraw sheet</button></div></div></div>`).join('')}
    <div class="member" style="display:flex;align-items:center;justify-content:center;min-height:200px"><button onclick="editCharacter('')">+ Add character</button></div></div>`;
}

function editCharacter(id) {
  const c = S.detail.series.characters.find((x) => x.id === id) || { name: '', description: '', voice_id: '' };
  modal(`<h2>${id ? esc(c.name) : 'New character'}</h2><label>Name</label><input id="c-name" value="${esc(c.name)}">
    <label>Look and personality (English works best for images): age, face, hair, outfit, colours</label><textarea id="c-desc">${esc(c.description)}</textarea>
    <label>ElevenLabs voice ID (leave empty to pick one automatically)</label><input id="c-voice" value="${esc(c.voice_id)}">
    <div class="foot"><button class="ghost" onclick="closeModal()">Cancel</button><button class="primary" onclick="saveCharacter('${esc(id)}')">Save</button></div>`);
}
async function saveCharacter(id) {
  try {
    await api(`/api/series/${S.sid}/characters`, { ...(id ? { id } : {}), name: $('#c-name').value, description: $('#c-desc').value, voice_id: $('#c-voice').value });
    closeModal(); await refresh(true);
  } catch (err) { toast(err.message); }
}
async function redraw(id) { await api(`/api/series/${S.sid}/characters/${id}/redraw`, {}); toast('The sheet is redrawn on the next Make'); await refresh(true); }
async function saveStyle() { await api(`/api/series/${S.sid}`, { style: $('#style').value }); toast('Style saved'); await refresh(true); }

function tabPublish() {
  const e = S.detail.episode;
  if (!e.render) return `<div class="panel empty"><p>The episode has not been cut yet. Press <b>Make episode</b>.</p></div>`;
  const at = e.publish_at ? e.publish_at.slice(0, 16) : '';
  return `<div class="grid2"><div><video src="${file(e.render.video)}?v=${encodeURIComponent(e.render.rendered_at)}" controls poster="${file(e.render.thumbnail)}?v=${encodeURIComponent(e.render.rendered_at)}"></video>
      <div class="muted" style="margin-top:10px">${mins(e.render.duration)} · subtitles ${e.render.burned_subtitles ? 'burned in' : 'as a separate file'} ·
      <a href="${file(e.render.video)}" download>MP4</a> · <a href="${file(e.render.subtitles)}" download>SRT</a> · <a href="${file(e.render.resolve)}" download>DaVinci Resolve timeline</a></div></div>
    <div class="panel"><img src="${file(e.render.thumbnail)}?v=${encodeURIComponent(e.render.rendered_at)}" style="width:100%;border-radius:10px">
      <label>YouTube description</label><textarea id="yt-desc">${esc(e.description)}</textarea>
      <div class="row"><div><label>Visibility</label><select id="yt-priv">${['private', 'unlisted', 'public'].map((p) => `<option ${(e.privacy || S.state.settings.youtube.privacy) === p ? 'selected' : ''}>${p}</option>`).join('')}</select></div>
      <div><label>Schedule (optional, your time)</label><input id="yt-at" type="datetime-local" value="${esc(at)}"></div></div>
      ${e.upload ? `<p>Sent to YouTube: <a href="${esc(e.upload.url)}" target="_blank">${esc(e.upload.url)}</a> (${esc(e.upload.privacy)}${e.upload.publish_at ? ', goes live ' + esc(e.upload.publish_at) : ''})</p>`
        : `<div class="foot"><button onclick="savePublish()">Save</button><button class="blue" onclick="savePublish().then(()=>run('publish'))">Publish to YouTube</button></div>`}
    </div></div>`;
}
async function savePublish() {
  const local = $('#yt-at').value;
  await api(`/api/series/${S.sid}/episodes/${S.eid}`, { description: $('#yt-desc').value, privacy: $('#yt-priv').value, publish_at: local ? new Date(local).toISOString() : '' });
}

function tabLog() {
  const e = S.detail.episode;
  const spend = (e.spend || { items: [] }).items.slice().reverse().map((i) => `<tr><td>${esc(i.at)}</td><td>${esc(i.what)}</td><td>${money(i.usd)}</td></tr>`).join('');
  return `<div class="panel"><div class="log">${(e.log || []).slice().reverse().map((l) => `${esc(l.at)}  ${esc(l.message)}`).join('\n') || 'Nothing yet'}</div></div>
    <div class="panel"><b>Spending</b><table>${spend || '<tr><td class="muted">Nothing spent (demo providers are free)</td></tr>'}</table></div>`;
}

async function saveScript() {
  await api(`/api/series/${S.sid}/episodes/${S.eid}`, { title: $('#ep-title').value, script: $('#ep-script').value });
  S._minutes = parseInt($('#ep-minutes').value, 10) || 10;
  toast('Saved');
}

async function run(action, extra) {
  try {
    await api(`/api/series/${S.sid}/episodes/${S.eid}/run`, { action, minutes: S._minutes || 10, ...(extra || {}) });
    S._wasRunning = true; await refresh(true);
  } catch (err) { toast(err.message); }
}

async function openEpisode(sid, eid) { S.sid = sid; S.eid = eid; S.view = 'episode'; S.tab = S.tab || 'storyboard'; await refresh(true); }

function newEpisode(sid) {
  modal(`<h2>New episode</h2><label>Title</label><input id="ne-title" placeholder="Le grand jour">
    <label>Premise, outline or full script</label><textarea id="ne-script" style="min-height:260px" placeholder="Koffi, 19 ans, veut gagner le concours de danse du Plateau…"></textarea>
    <div class="row"><div><label>Target runtime (minutes)</label><input id="ne-min" type="number" value="10" min="1" max="30"></div>
    <div><label><input type="checkbox" id="ne-pub" style="width:auto"> Publish to YouTube when ready (uses the Visibility default in Settings)</label></div></div>
    <div class="foot"><button class="ghost" onclick="closeModal()">Cancel</button><button onclick="createEpisode('${esc(sid)}', false)">Create</button>
    <button class="primary" onclick="createEpisode('${esc(sid)}', true)">Create and make it</button></div>`);
}
async function createEpisode(sid, make) {
  try {
    S._minutes = parseInt($('#ne-min').value, 10) || 10;
    const body = { title: $('#ne-title').value, script: $('#ne-script').value };
    if (make) Object.assign(body, { action: 'make', minutes: S._minutes, publish: $('#ne-pub').checked });
    const ep = await api(`/api/series/${sid}/episodes`, body);
    closeModal(); S.tab = make ? 'storyboard' : 'script'; await openEpisode(sid, ep.id);
  } catch (err) { toast(err.message); }
}

function newSeries() {
  modal(`<h2>New series</h2><label>Title</label><input id="ns-title" placeholder="Babi Stories">
    <label>Logline</label><input id="ns-log" placeholder="La vie, les rêves et les galères de jeunes Abidjanais.">
    <label>Art style (leave empty for the Abidjan anime default)</label><textarea id="ns-style" style="min-height:80px"></textarea>
    <div class="foot"><button class="ghost" onclick="closeModal()">Cancel</button><button class="primary" onclick="createSeries()">Create</button></div>`);
}
async function createSeries() {
  try { const s = await api('/api/series', { title: $('#ns-title').value, logline: $('#ns-log').value, style: $('#ns-style').value }); closeModal(); await refresh(); newEpisode(s.id); }
  catch (err) { toast(err.message); }
}
$('#new-series').onclick = newSeries;
$('#open-settings').onclick = () => { S.view = 'settings'; renderMain(); };

function renderWelcome() {
  $('#main').innerHTML = `<div class="empty"><h1>Your anime studio</h1>
    <p>Write a premise or a script. The studio storyboards it into scenes and shots, draws every frame with your characters, animates the key shots, voices the dialogue, scores it, cuts the episode and posts it to YouTube.</p>
    <div class="flow"><span>Text</span><span>Scenes</span><span>Shots</span><span>Frames & animation</span><span>Voices & music</span><span>Finished episode</span><span>YouTube</span></div>
    <button class="primary" onclick="demo()">Make the free demo episode</button> <button class="ghost" onclick="newSeries()">Start a series</button>
    <p class="muted" style="margin-top:22px;font-size:12px">Without API keys everything runs in free demo mode (placeholder frames and voices) so you can check the flow first. Add keys in Settings to make the real thing.</p></div>`;
}
async function demo() { try { const r = await api('/api/demo', {}); await openEpisode(r.series, r.episode); } catch (err) { toast(err.message); } }

function renderSettings() {
  const st = S.state.settings, keys = S.state.keys;
  const key = (name, label, hint) => `<label>${label} ${keys[name] ? '<span class="chip live">saved</span>' : '<span class="chip">not set</span>'}</label>
    <input type="password" id="k-${name}" placeholder="${keys[name] ? 'Saved. Paste a new key to replace it' : esc(hint)}">`;
  $('#main').innerHTML = `<section class="hero"><div><h1>Settings</h1><div class="crumb">Keys stay on this Mac in data/studio/secrets.json.</div></div></section>
    <div class="grid2" style="margin-top:16px"><div class="panel"><b>Providers</b>
      ${key('ANTHROPIC_API_KEY', 'Anthropic (writer: premise to storyboard)', 'sk-ant-…')}
      ${key('FAL_KEY', 'fal.ai (frames, animation, lip sync)', 'fal key id:secret')}
      ${key('ELEVENLABS_API_KEY', 'ElevenLabs (voices and music)', 'xi key')}
      <div class="foot"><button onclick="saveKeys()">Save keys</button></div></div>
    <div class="panel"><b>Production</b>
      <label>Mode</label><select id="s-mode"><option value="auto" ${st.mode === 'auto' ? 'selected' : ''}>Real providers when a key is set</option><option value="demo" ${st.mode === 'demo' ? 'selected' : ''}>Demo only (never spends)</option></select>
      <div class="row"><div><label>Budget per episode (USD)</label><input id="s-budget" type="number" value="${st.budget_usd_per_episode}"></div>
      <div><label>Image resolution</label><select id="s-res">${['1K', '2K'].map((r) => `<option ${(st.image_resolution || '1K') === r ? 'selected' : ''}>${r}</option>`).join('')}</select></div></div>
      <label><input type="checkbox" id="s-subs" style="width:auto" ${st.burn_subtitles ? 'checked' : ''}> Burn French subtitles into the video</label>
      <div class="row"><div><label>Default YouTube visibility</label><select id="s-priv">${['private', 'unlisted', 'public'].map((p) => `<option ${st.youtube.privacy === p ? 'selected' : ''}>${p}</option>`).join('')}</select></div>
      <div><label>YouTube channel ID (upload guard)</label><input id="s-chan" value="${esc(st.youtube.expected_channel_id)}"></div></div>
      <label>Models</label><table>${['writer_model', 'image_model', 'image_edit_model', 'motion_model', 'hero_model', 'lipsync_model', 'tts_model', 'music_model']
        .map((m) => `<tr><td class="muted">${m}</td><td><input id="m-${m}" value="${esc(st[m])}"></td></tr>`).join('')}</table>
      <div class="foot"><button class="primary" onclick="saveSettings()">Save</button></div></div></div>`;
}
async function saveKeys() {
  const body = {}; ['ANTHROPIC_API_KEY', 'FAL_KEY', 'ELEVENLABS_API_KEY'].forEach((n) => { const v = $('#k-' + n).value.trim(); if (v) body[n] = v; });
  await api('/api/secrets', body); toast('Keys saved'); await refresh(); renderSettings();
}
async function saveSettings() {
  const body = { mode: $('#s-mode').value, budget_usd_per_episode: parseFloat($('#s-budget').value) || 0, burn_subtitles: $('#s-subs').checked,
    image_resolution: $('#s-res').value, youtube: { privacy: $('#s-priv').value, expected_channel_id: $('#s-chan').value.trim() } };
  ['writer_model', 'image_model', 'image_edit_model', 'motion_model', 'hero_model', 'lipsync_model', 'tts_model', 'music_model'].forEach((m) => { body[m] = $('#m-' + m).value.trim(); });
  await api('/api/settings', body); toast('Settings saved'); await refresh(); renderSettings();
}

refresh(true).then(() => {
  const first = S.state.series.find((s) => s.episodes.length);
  if (first) openEpisode(first.id, first.episodes[first.episodes.length - 1].id);
});
setInterval(() => refresh(false).catch(() => {}), 2000);
