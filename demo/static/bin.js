const $ = (s) => document.querySelector(s),
  esc = (t) =>
    String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
let S,
  D = [],
  J = [],
  group = 'Ready to build',
  show = 'All',
  timer;
const api = async (u, b) => {
  const r = await fetch(u, b ? { method: 'POST', body: JSON.stringify(b) } : undefined);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || 'Something went wrong');
  return j;
};
const pname = (p) => S.parts[p] || p,
  cname = (c) => S.colors[c]?.name || c,
  chex = (c) => S.colors[c]?.hex || '#ccc';
const pimg = (p, c) => `/part/${encodeURIComponent(p)}/${c}.png?v=2`;
// A part with no 3D model gets a plain brick drawn in its colour instead of a broken picture.
const blank = (hex) =>
  'data:image/svg+xml,' +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><g fill="${hex}" stroke="#0000002e" stroke-width="2"><rect x="24" y="27" width="17" height="12" rx="3"/><rect x="59" y="27" width="17" height="12" rx="3"/><rect x="14" y="36" width="72" height="42" rx="5"/></g><rect x="15" y="66" width="70" height="11" rx="4" fill="#0000001f"/></svg>`,
  );
document.addEventListener(
  'error',
  (e) => {
    const m =
      e.target.tagName == 'IMG' && e.target.getAttribute('src').match(/^\/part\/.*\/(\d+)\.png(?:\?.*)?$/);
    if (m) e.target.src = blank(chex(m[1]));
  },
  true,
);
const cat = (r) => (r.part ? pname(r.part).split(' ')[0] : 'Not identified yet');
const plural = (c) => (c == 'Not identified yet' || c.endsWith('s') ? c : c + 's');
const ORDER = ['Brick', 'Plate', 'Tile', 'Slope'];
const stack = '<span class="stack" aria-hidden="true"><i></i><i></i><i></i></span>';
const secs = (j) => {
  const s = Math.round((j.ended || Date.now() / 1000) - (j.started || j.created));
  return s < 90 ? s + ' s' : Math.round(s / 60) + ' min';
};
const n = (k, w) => `${k} ${w}${k == 1 ? '' : 's'}`;

// ---------- tabs ----------
let selectedColour = '';
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`;
const closeButton = (id) =>
  `<button class="btn square" aria-label="Close" id="${id}">${icon('cross')}</button>`;
const empty = (message) => `<div class="empty"><img src="/static/bin.svg" alt="">${message}</div>`;
function section(name) {
  document.querySelectorAll('.brick').forEach((x) => {
    const selected = x.dataset.tab === name;
    x.setAttribute('aria-pressed', selected);
    $('#tab-' + x.dataset.tab).hidden = !selected;
  });
  $('#export').hidden = name !== 'bin';
  if (name === 'builds' || name === 'ask') loadD().then(drawJobs);
  window.scrollTo(0, 0);
}
document.querySelector('nav').onclick = (e) => {
  const b = e.target.closest('.brick');
  if (b) section(b.dataset.tab);
};

// ---------- the bin ----------
const tidy = (name) =>
  name
    .replace(/(\d) x (?=\d)/g, '$1 × ')
    .replace(/\b0\.667\b/g, '⅔')
    .replace(/\b1\.667\b/g, '1⅔');
const searchable = (text) => text.toLowerCase().replace(/\s*[x×]\s*(?=\d)/g, 'x');
const colourOrder = [
  4, 320, 25, 191, 14, 27, 10, 2, 288, 322, 212, 1, 272, 30, 29, 353, 19, 70, 15, 71, 72, 0,
];
function palette() {
  const codes = [...new Set(S.inventory.filter((r) => r.qty).map((r) => r.color))];
  const rank = (c) => (colourOrder.includes(c) ? colourOrder.indexOf(c) : colourOrder.length);
  codes.sort((a, b) => rank(a) - rank(b) || cname(a).localeCompare(cname(b)));
  if (!codes.some((c) => String(c) === selectedColour)) selectedColour = '';
  $('#colours').hidden = !codes.length;
  $('#colours').innerHTML =
    '<button class="stud all" data-colour="" title="All colours" aria-label="All colours"></button>' +
    codes
      .map(
        (c) =>
          `<button class="stud" data-colour="${c}" style="--swatch:${chex(c)}" title="${esc(cname(c))}" aria-label="${esc(cname(c))}"></button>`,
      )
      .join('');
  const total = S.inventory.reduce((a, r) => a + r.qty, 0);
  $('#sub').textContent = `${n(total, 'piece')} in ${n(codes.length, 'colour')}`;
  const chk = S.inventory.filter((r) => r.check).length;
  $('#review-count').textContent = `Review ${chk}`;
  $('#review').hidden = !chk;
  if (!chk) show = 'All';
  $('#sample').hidden = !S.sample;
  drawInv();
}
function drawInv() {
  if (!S) return;
  const f = searchable($('#find').value.trim());
  $('#review').setAttribute('aria-pressed', show === 'check');
  document
    .querySelectorAll('.stud')
    .forEach((b) => b.setAttribute('aria-pressed', b.dataset.colour === selectedColour));
  const info = $('#filter-info');
  info.hidden = !selectedColour;
  info.innerHTML = selectedColour
    ? `<button class="btn" id="clearcolour"><span class="sw" style="background:${chex(selectedColour)}"></span>${esc(cname(selectedColour))} ${icon('cross')}</button>`
    : '';
  const groups = {};
  S.inventory.forEach((r, i) => {
    const text = searchable(
      `${r.part || ''} ${r.part ? pname(r.part) : ''} ${cname(r.color)} ${r.desc || ''} ${r.note || ''}`,
    );
    if (
      (f && !text.includes(f)) ||
      (show == 'check' && !r.check) ||
      (selectedColour && String(r.color) !== selectedColour)
    )
      return;
    (groups[cat(r)] ??= []).push([r, i]);
  });
  const names = Object.keys(groups).sort(
    (a, b) => (ORDER.indexOf(a) + 1 || 9) - (ORDER.indexOf(b) + 1 || 9) || a.localeCompare(b),
  );
  $('#inv').innerHTML =
    names
      .map(
        (g) =>
          `<h3>${esc(plural(g))} <span>${n(
            groups[g].reduce((a, [r]) => a + r.qty, 0),
            'piece',
          )}</span></h3><div class="tiles">` +
          groups[g]
            .map(([r, i]) => {
              const title = r.part ? tidy(pname(r.part)) : r.desc;
              return `<button class="tile ${r.qty ? '' : 'none'}" data-i="${i}" aria-label="${esc(title + ', ' + cname(r.color) + ', ' + r.qty + (r.check ? ', review' : ''))}" title="${esc(title)}">
   ${r.part ? `<img src="${pimg(r.part, r.color)}" alt="" loading="lazy">` : `<span class="unk" style="background:${chex(r.color)}">?</span>`}
   <b>${esc(title)}</b><small><span class="sw" style="background:${chex(r.color)}"></span>${esc(cname(r.color))}</small>
   <span class="count">${r.qty}</span>${r.check ? '<span class="flag" title="Review this part">?</span>' : ''}</button>`;
            })
            .join('') +
          '</div>',
      )
      .join('') ||
    empty(
      f || selectedColour || show === 'check'
        ? 'No pieces match.<br><button class="btn" id="reset">Clear filters</button>'
        : 'Your bin is empty. Add a part or scan a photo.',
    );
}
function clearFilters() {
  selectedColour = '';
  show = 'All';
  $('#find').value = '';
  drawInv();
  $('#colours').scrollLeft = 0;
}
$('#colours').onclick = (e) => {
  const b = e.target.closest('.stud');
  if (!b) return;
  selectedColour = selectedColour === b.dataset.colour ? '' : b.dataset.colour;
  drawInv();
};
$('#filter-info').onclick = () => {
  selectedColour = '';
  drawInv();
};
$('#find').oninput = drawInv;
$('#review').onclick = () => {
  show = show === 'check' ? 'All' : 'check';
  drawInv();
};
$('#snap').onclick = () => $('#ph').click();
$('#start').onclick = async () => {
  if (!S?.sample) return;
  try {
    await api('/api/inventory', { inventory: [] });
    await reloadState();
    clearFilters();
  } catch (x) {
    alert(x.message);
  }
};
async function reloadState() {
  S = await api('/api/state');
  palette();
  $('#partlist').innerHTML = Object.entries(S.parts)
    .map(([p, nm]) => `<option value="${esc(p)}">${esc(nm)}</option>`)
    .join('');
}
$('#addopen').onclick = () => {
  const f = $('#addform');
  f.hidden = !f.hidden;
  $('#addopen').setAttribute('aria-expanded', !f.hidden);
  if (!f.hidden) {
    if (selectedColour) $('#nc').value = selectedColour;
    $('#np').focus();
  }
};
$('#addform').onsubmit = async (e) => {
  e.preventDefault();
  const part = $('#np').value.trim().toLowerCase(),
    color = +$('#nc').value,
    qty = +$('#nq').value;
  if (!part) return;
  const button = $('#addform button');
  button.disabled = true;
  try {
    await api('/api/library/add', { rows: [{ part, color, qty }] });
    await reloadState();
    $('#addmsg').textContent = `Added ${qty} × ${pname(part)}, ${cname(color)}.`;
    $('#np').value = '';
    clearFilters();
  } catch (x) {
    $('#addmsg').textContent = x.message;
  } finally {
    button.disabled = false;
  }
};

function openPart(i) {
  const r = S.inventory[i];
  $('#sheetc').innerHTML = `<div class="sheet-head">${closeButton('sx')}</div>
  ${r.part ? `<img class="hero" src="${pimg(r.part, r.color)}" alt="">` : `<span class="unk hero" style="background:${chex(r.color)}">?</span>`}
  <h2 id="part-heading">${esc(r.part ? tidy(pname(r.part)) : r.desc)}</h2>
  <p><span class="sw" style="background:${chex(r.color)}"></span>${esc(cname(r.color))}${r.part ? ', part ' + esc(r.part) : ', no part number yet'}</p>
  ${r.note ? `<p class="note">${esc(r.note)}</p>` : ''}
  <div class="stepper"><button class="btn" id="minus" aria-label="One less">−</button><b aria-live="polite">${r.qty}</b><button class="btn" id="plus" aria-label="One more">+</button></div>
  ${
    r.part
      ? `<button class="btn ${r.check ? 'yellow' : ''}" id="okchk">${r.check ? 'Mark as checked' : 'Flag for review'}</button>`
      : `
  <form id="identify"><input type="text" list="partlist" aria-label="Part number" placeholder="Part number" required><button class="btn yellow">Identify</button></form>`
  }
  <p role="alert" id="save-error"></p>`;
  const sheet = $('#sheet');
  const update = () => {
    $('.stepper b').textContent = r.qty;
    $('#minus').disabled = r.qty === 0;
    $('#plus').disabled = r.qty >= 5000;
    if ($('#okchk')) {
      $('#okchk').textContent = r.check ? 'Mark as checked' : 'Flag for review';
      $('#okchk').classList.toggle('yellow', !!r.check);
    }
  };
  // Several taps can arrive before the first save returns. Keep the latest
  // count visible and serialize the writes so old requests cannot win.
  let saving = false,
    dirty = false,
    lastSaved = { ...r };
  function busy(value) {
    saving = value;
    $('#sx').disabled = value;
    if ($('#identify')) $('#identify button').disabled = value;
  }
  sheet.oncancel = (e) => {
    if (saving) e.preventDefault();
  };
  const save = async (change) => {
    change();
    update();
    dirty = true;
    if (saving) return;
    busy(true);
    $('#save-error').textContent = '';
    try {
      while (dirty) {
        dirty = false;
        const sent = { ...r };
        await api('/api/inventory', { inventory: S.inventory });
        lastSaved = sent;
        S.sample = false;
      }
    } catch (x) {
      delete r.check;
      Object.assign(r, lastSaved);
      update();
      $('#save-error').textContent = x.message;
    } finally {
      busy(false);
      palette();
    }
  };
  $('#sx').onclick = () => sheet.close();
  $('#minus').onclick = () => save(() => r.qty--);
  $('#plus').onclick = () => save(() => r.qty++);
  if (r.part)
    $('#okchk').onclick = () =>
      save(() => {
        if (r.check) delete r.check;
        else r.check = true;
      });
  else
    $('#identify').onsubmit = async (e) => {
      e.preventDefault();
      if (saving) return;
      const part = $('#identify input').value.trim().toLowerCase();
      if (!part) return;
      const rows = S.inventory.slice();
      const same = rows.findIndex((other) => other.part === part && other.color === r.color);
      if (same === -1) rows[i] = { part, color: r.color, qty: r.qty };
      else {
        rows[same] = { ...rows[same], qty: rows[same].qty + r.qty };
        rows.splice(i, 1);
      }
      busy(true);
      try {
        await api('/api/inventory', { inventory: rows });
        await reloadState();
        sheet.close();
      } catch (x) {
        $('#save-error').textContent = x.message;
      } finally {
        busy(false);
      }
    };
  update();
  sheet.showModal();
  sheet.onclose = () => document.querySelector(`.tile[data-i="${i}"]`)?.focus({ preventScroll: true });
}
$('#inv').onclick = (e) => {
  if (e.target.closest('#reset')) return clearFilters();
  const t = e.target.closest('.tile');
  if (t) openPart(+t.dataset.i);
};

// ---------- photos ----------
const added = new Set(JSON.parse(localStorage.getItem('added') || '[]'));
$('#ph').onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file) return;
  try {
    const r = await fetch('/api/photo', { method: 'POST', body: file });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error);
    loadJ();
  } catch (x) {
    $('#photos').insertAdjacentHTML('afterbegin', `<p class="warn">${esc(x.message)}</p>`);
  }
};
function photoJob(j) {
  const head = `<img src="/photo/${esc(j.photo)}" alt="Your photo">`;
  if (j.status != 'done')
    return `<div class="review">${head}<h4>${j.status == 'failed' ? 'The photo could not be read' : stack + 'Reading your photo'}</h4>
  <p class="note">${j.error ? esc(j.error) : `Two separate reads, ${secs(j)} so far. Usually 3 to 10 minutes. You can leave this page.`}</p><div style="clear:both"></div></div>`;
  if (added.has(j.id))
    return `<div class="review">${head}<h4>Added to the bin.</h4><div style="clear:both"></div></div>`;
  const opts = (c) =>
    Object.entries(S.colors)
      .sort((a, b) => a[1].name.localeCompare(b[1].name))
      .map(([k, v]) => `<option value="${k}" ${k == c ? 'selected' : ''}>${esc(v.name)}</option>`)
      .join('');
  return `<div class="review" data-job="${j.id}">${head}<h4>About ${j.count} pieces found</h4>
 <p class="note">${j.reads < 2 ? 'Only one read worked, so check every row.' : 'Check the yellow counts. Change colours or quantities and untick any pieces to leave out.'}</p>
 <ul class="rv">${j.rows
   .map(
     (r, i) => `<li>
  <input type="checkbox" data-r="${i}" checked aria-label="Include this row">
  ${r.part ? `<img src="${pimg(r.part, r.color)}" alt="" loading="lazy">` : `<span class="unk" style="font-size:18px;background:${chex(r.color)}">?</span>`}
  <span><b>${esc(r.part ? r.name : 'Not identified')}</b>${r.check ? `<span class="reads">${j.reads < 2 || r.a === r.b ? 'Check' : r.a + ' or ' + r.b}</span>` : ''}<br>
  ${r.part ? '' : `<small class="note">${esc(r.desc || '')}</small><br>`}<select data-c="${i}" aria-label="Colour">${opts(r.color)}</select></span>
  <input type="number" inputmode="numeric" data-q="${i}" value="${r.qty}" min="0" max="500" aria-label="How many to add"></li>`,
   )
   .join('')}</ul>
 <button class="btn yellow" data-add="${j.id}">Add these to the bin</button></div>`;
}
$('#photos').onchange = (e) => {
  const select = e.target.closest('select');
  if (!select) return;
  const row = select.closest('li'),
    img = row.querySelector('img');
  if (img) {
    const job = J.find((j) => j.id === select.closest('.review').dataset.job);
    img.src = pimg(job.rows[+select.dataset.c].part, select.value);
  } else row.querySelector('.unk').style.background = chex(select.value);
};
$('#photos').onclick = async (e) => {
  const b = e.target.closest('button[data-add]');
  if (!b) return;
  const j = J.find((x) => x.id == b.dataset.add),
    box = b.closest('.review');
  for (const input of box.querySelectorAll('input[type=number]')) if (!input.reportValidity()) return;
  const rows = j.rows
    .map((r, i) => ({
      ...r,
      color: +box.querySelector(`[data-c="${i}"]`).value,
      qty: +box.querySelector(`[data-q="${i}"]`).value,
      on: box.querySelector(`[data-r="${i}"]`).checked,
    }))
    .filter((r) => r.on && r.qty > 0)
    .map((r) => ({
      part: r.part,
      color: r.color,
      qty: r.qty,
      desc: r.part ? undefined : r.desc || 'unidentified piece',
      check: r.check || undefined,
    }));
  if (!rows.length) {
    alert('Select at least one piece.');
    return;
  }
  b.disabled = true;
  try {
    await api('/api/library/add', { rows });
    added.add(j.id);
    localStorage.setItem('added', JSON.stringify([...added]));
    await reloadState();
    clearFilters();
    drawJobs();
  } catch (x) {
    b.disabled = false;
    alert(x.message);
  }
};

// ---------- ask and design ----------
const tag = (d) =>
  d.ok
    ? '<span class="tag ready">Ready to build</span>'
    : `<span class="tag">${n(
        d.missing.reduce((a, m) => a + m.need - m.have, 0),
        'piece',
      )} short</span>`;
function card(id) {
  const d = D.find((x) => x.id == id);
  if (!d) return '';
  const parts = d.title.match(/^(Easy|Medium|Complex):\s*(.+)$/i);
  const name = parts ? parts[2][0].toUpperCase() + parts[2].slice(1) : d.title;
  return `<button class="build" data-id="${esc(id)}"><img src="/img/${encodeURIComponent(id)}.png?v=2" alt="" loading="lazy"><div>
 <b>${esc(name)}</b><small>${parts ? esc(parts[1]) + ', ' : ''}${n(d.used, 'piece')}</small>${tag(d)}</div></button>`;
}
function turn(j) {
  if (j.kind == 'ask')
    return `<article class="turn"><p class="q">${esc(j.request)}</p><div class="a">
  ${
    j.status == 'done'
      ? `<p>${esc(j.answer)
          .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
          .replace(/\n+/g, '</p><p>')}</p>`
      : j.status == 'failed'
        ? `<p>${esc(j.error)}</p>`
        : `<p>${stack}Thinking, ${secs(j)}</p>`
  }
  ${j.designs?.length ? `<div class="minis">${j.designs.map(card).join('')}</div>` : ''}
  ${j.suggest?.length ? `<div class="chips">${j.suggest.map((s) => `<button class="btn blue" data-design="${esc(s)}">Design ${esc(s)}</button>`).join('')}</div>` : ''}</div></article>`;
  const body = {
    queued: `${stack}Waiting for the current design to finish`,
    running: `${stack}Building it, ${secs(j)} so far. Usually a few minutes.`,
    done: 'Done, and saved to your builds.',
    rejected: 'That design needed pieces you do not have, so it was not saved.',
    failed: esc(j.error || 'The design did not finish.'),
  }[j.status];
  return `<article class="turn"><p class="q">Design ${esc(j.request)}</p><div class="a"><p>${body}</p>
  ${j.design && j.status == 'done' ? `<div class="minis">${card(j.design)}</div><a class="btn yellow" href="/booklet/${j.design}" target="_blank">Open the booklet</a>` : ''}</div></article>`;
}
function askStart() {
  const d = D.find((d) => d.ok);
  return d
    ? `<div class="example"><h3>Ready in your bin</h3><div class="minis">${card(d.id)}</div>
 <p class="note">Ask about a build, or use Design it to make a new one. A new design takes a few minutes.</p></div>`
    : '<p class="empty">Ask for ideas, or type a model name and choose Design it to create a new booklet.</p>';
}
function drawJobs() {
  const T = J.filter((j) => j.kind == 'ask' || j.kind == 'design');
  $('#thread').innerHTML = T.length ? T.map(turn).join('') : askStart();
  // Never recreate an editable review when another job reports progress.
  const photos = $('#photos');
  for (const j of J.filter((j) => j.kind === 'photo').reverse()) {
    const old = photos.querySelector(`[data-photo-id="${j.id}"]`);
    const status = added.has(j.id) ? 'added' : j.status;
    if (old && old.dataset.status === status && !['queued', 'running'].includes(status)) continue;
    const wrap = old || document.createElement('div');
    wrap.dataset.photoId = j.id;
    wrap.dataset.status = status;
    wrap.innerHTML = photoJob(j);
    if (!old) photos.prepend(wrap);
  }
}
async function loadJ() {
  J = await api('/api/jobs');
  if (
    J.some(
      (j) =>
        (j.design && !D.find((d) => d.id == j.design)) || j.designs?.some((id) => !D.find((d) => d.id == id)),
    )
  )
    await loadD();
  drawJobs();
  clearTimeout(timer);
  if (J.some((j) => j.status == 'queued' || j.status == 'running')) timer = setTimeout(loadJ, 2500);
}
async function ask(q) {
  try {
    await api('/api/ask', { question: q });
    loadJ();
  } catch (x) {
    alert(x.message);
  }
}
async function design(request) {
  try {
    await api('/api/generate', { request });
    loadJ();
  } catch (x) {
    alert(x.message);
  }
}
$('#q').onkeydown = (e) => {
  if (e.key === 'Enter' && !e.isComposing && !e.shiftKey) {
    e.preventDefault();
    $('#askf').requestSubmit();
  }
};
$('#askf').onsubmit = (e) => {
  e.preventDefault();
  const q = $('#q').value.trim();
  if (q && S.agent) {
    $('#q').value = '';
    ask(q);
  } else $('#q').focus();
};
$('#designb').onclick = () => {
  const q = $('#q').value.trim();
  if (q) {
    $('#q').value = '';
    design(q.slice(0, 80));
  } else $('#q').focus();
};
$('#starters').onclick = (e) => {
  const b = e.target.closest('[data-q]');
  if (b) ask(b.dataset.q);
};
$('#thread').onclick = (e) => {
  const b = e.target.closest('[data-design]');
  if (b) {
    b.disabled = true;
    design(b.dataset.design);
    return;
  }
  const c = e.target.closest('.build');
  if (c) openD(c.dataset.id);
};

// ---------- builds ----------
function drawFil() {
  const gs = ['Ready to build', 'All', ...new Set(D.map((d) => d.group))];
  const labels = { 'Ready to build': 'Ready', 'My builds': 'Mine' };
  $('#fil').innerHTML = gs
    .map(
      (g) =>
        `<button class="chip" aria-pressed="${g == group}" data-g="${esc(g)}">${esc(labels[g] || g)}</button>`,
    )
    .join('');
}
$('#fil').onclick = (e) => {
  const b = e.target.closest('[data-g]');
  if (b) {
    group = b.dataset.g;
    drawFil();
    drawGrid();
  }
};
function drawGrid() {
  const L = D.filter((d) => group == 'All' || (group == 'Ready to build' ? d.ok : d.group == group));
  $('#lucky').hidden = !L.some((d) => d.ok);
  $('#grid').innerHTML = L.length
    ? L.map((d) => card(d.id)).join('')
    : empty(
        'No matches yet. Try another group or ask for a new design.<br><button class="btn yellow" id="ideas">Ask for ideas</button>',
      );
}
$('#grid').onclick = (e) => {
  if (e.target.closest('#ideas')) return section('ask');
  const b = e.target.closest('.build');
  if (b) openD(b.dataset.id);
};
$('#lucky').onclick = () => {
  const ready = D.filter((d) => d.ok && (group === 'Ready to build' || group === 'All' || d.group === group));
  if (ready.length) openD(ready[Math.floor(Math.random() * ready.length)].id);
};
async function loadD() {
  D = await api('/api/designs');
  drawFil();
  drawGrid();
}

function layer(B, k, prevK) {
  const c = 30,
    minx = Math.min(...B.map((b) => b.x)),
    maxx = Math.max(...B.map((b) => b.x + b.sx)),
    minz = Math.min(...B.map((b) => b.z)),
    maxz = Math.max(...B.map((b) => b.z + b.sz));
  const W = (maxx - minx) * c,
    H = (maxz - minz) * c,
    X = (b) => (maxx - b.x - b.sx) * c,
    Y = (b) => (maxz - b.z - b.sz) * c;
  const prev = B.filter((b) => b.level == prevK)
    .map(
      (b) =>
        `<rect x="${X(b)}" y="${Y(b)}" width="${b.sx * c}" height="${b.sz * c}" fill="${chex(b.color)}" opacity=".18" stroke="#999"/>`,
    )
    .join('');
  const cur = B.filter((b) => b.level == k)
    .map((b) => {
      let s = `<rect x="${X(b) + 1}" y="${Y(b) + 1}" width="${b.sx * c - 2}" height="${b.sz * c - 2}" rx="3" fill="${chex(b.color)}" stroke="#0005"/>`;
      for (let i = 0; i < b.sx; i++)
        for (let j = 0; j < b.sz; j++)
          s += `<circle cx="${X(b) + c * (i + 0.5)}" cy="${Y(b) + c * (j + 0.5)}" r="8" fill="#fff" fill-opacity=".22" stroke="#0003"/>`;
      return s;
    })
    .join('');
  return `<svg class="layer" viewBox="-4 -4 ${W + 8} ${H + 8}" width="${Math.min(W + 8, 420)}" role="img" aria-label="Layer, seen from above">${prev}${cur}</svg>`;
}
async function openD(id) {
  const d = await api('/api/design/' + id),
    levels = [...new Set(d.bricks.map((b) => b.level))].sort((a, b) => a - b);
  const miss = d.missing
    .map((m) => `<li>${m.need - m.have} more ${esc(pname(m.part))}, ${esc(cname(m.color))}</li>`)
    .join('');
  $('#dc').innerHTML =
    `<div class="sheet-head"><h2 id="build-heading">${esc(d.title)}</h2>${closeButton('x')}</div>
  <div class="detail"><div>
   <img src="/img/${encodeURIComponent(d.id)}.png?v=2" alt="">
   <p>${n(d.used, 'piece')} &nbsp; ${tag(d)}</p>
   <a class="btn yellow" href="/booklet/${encodeURIComponent(d.id)}" target="_blank" rel="noopener">Open the booklet</a>
   ${miss ? `<p>Missing pieces</p><ul class="layerparts">${miss}</ul>` : ''}
  </div>
  <div><div class="layernav"><button class="btn square" id="pv" aria-label="Previous layer">‹</button><b aria-live="polite" id="layer-count"></b><button class="btn square" id="nx" aria-label="Next layer">›</button></div>
   <div id="diagram"></div><p class="note">Top view. The layer below is faded.</p>
   <ul class="layerparts" id="layerparts"></ul></div></div>`;
  let i = 0;
  const draw = () => {
    const k = levels[i],
      cnt = {};
    d.bricks
      .filter((b) => b.level == k)
      .forEach((b) => {
        const K = b.part + '|' + b.color;
        cnt[K] = (cnt[K] || 0) + 1;
      });
    $('#layer-count').textContent = `Layer ${i + 1} of ${levels.length}`;
    $('#pv').disabled = i === 0;
    $('#nx').disabled = i >= levels.length - 1;
    $('#diagram').innerHTML = layer(d.bricks, k, levels[i - 1]);
    $('#layerparts').innerHTML = Object.entries(cnt)
      .map(([K, c]) => {
        const [p, col] = K.split('|');
        return `<li><img src="${pimg(p, col)}" alt="">${c} × ${esc(tidy(pname(p)))}, ${esc(cname(col))}</li>`;
      })
      .join('');
  };
  $('#x').onclick = () => $('#dlg').close();
  $('#pv').onclick = () => {
    i--;
    draw();
  };
  $('#nx').onclick = () => {
    i++;
    draw();
  };
  draw();
  $('#dlg').showModal();
  $('#dlg').scrollTop = 0;
}
(async () => {
  await reloadState();
  $('#nc').innerHTML = Object.entries(S.colors)
    .sort((a, b) => a[1].name.localeCompare(b[1].name))
    .map(([c, v]) => `<option value="${c}">${esc(v.name)}</option>`)
    .join('');
  if (!S.agent) {
    $('#noagent').hidden = false;
    document.querySelectorAll('#askb,#designb,#snap,#starters button').forEach((b) => (b.disabled = true));
  }
  await loadD();
  loadJ();
})().catch((error) => {
  $('#failure').hidden = false;
  $('#failure').textContent = error.message;
});
