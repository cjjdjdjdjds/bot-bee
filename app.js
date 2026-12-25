'use strict';
/* Сайт законов Республики Пчёлка: загрузка txt-документов, парсинг в главы/статьи, вкладки, поиск. */

const VK_URL = 'https://vk.ru/bee.gamebot';

const ICONS = {
  doc: '<path d="M14 2.5H7a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7.5z"/><path d="M14 2.5v5h5"/><path d="M8.5 13h7M8.5 16.5h5"/>',
  gov: '<path d="M12 3l9 5H3z"/><path d="M5.5 10.5v6M10 10.5v6M14 10.5v6M18.5 10.5v6"/><path d="M3.5 19.5h17"/>',
  shield: '<path d="M12 3l7 2.8V12c0 4.6-3 7.7-7 9-4-1.3-7-4.4-7-9V5.8z"/><path d="M9 11.8l2 2 4-4.3"/>',
  cross: '<rect x="4" y="4" width="16" height="16" rx="4.5"/><path d="M12 8.5v7M8.5 12h7"/>',
  press: '<rect x="3.5" y="5" width="15" height="14" rx="2"/><path d="M18.5 10H21v7a2 2 0 0 1-2 2h-.5"/><path d="M7 9.5h8M7 13h8M7 16.5h5"/>'
};
function icon(name) {
  return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (ICONS[name] || ICONS.doc) + '</svg>';
}

const DOCS = [
  { id: 'constitution', file: 'zakons.txt',     tab: 'Конституция',  name: 'Конституция Республики Пчёлка', kicker: 'Основной закон',            icon: 'doc',
    desc: 'Высшая юридическая сила: основы строя, права и обязанности граждан, полномочия всех фракций и пределы власти.' },
  { id: 'gov',          file: 'pravo_ustav.txt', tab: 'Правительство', name: 'Устав Правительства',           kicker: 'Государственное управление', icon: 'gov',
    desc: 'Указы и их нумерация, государственные новости, налоги до 25%, сбор в казну и амнистия.' },
  { id: 'police',       file: 'police_ustav.txt', tab: 'Полиция',     name: 'Устав полиции',                 kicker: 'Правоохранительные органы',  icon: 'shield',
    desc: 'Розыск от 1 до 5 звёзд, планшет, сцена задержания, тюрьма, штрафы и досрочное освобождение.' },
  { id: 'hospital',     file: 'bol_ustav.txt',    tab: 'Больница',    name: 'Устав больницы',                kicker: 'Здравоохранение',            icon: 'cross',
    desc: 'Права пациента, врачебная тайна, триаж и экстренная помощь — независимо от статуса и розыска.' },
  { id: 'media',        file: 'smi_ustav.txt',    tab: 'СМИ',         name: 'Устав новостной программы',     kicker: 'Средства массовой информации', icon: 'press',
    desc: 'Новости и срочные эфиры: проверка сведений, опровержения и журналистская этика.' }
];

/* ── Чистые функции: текст → главы/статьи ─────────────────────────────── */
function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
function rich(s) {
  return esc(s).replace(/\/[a-zа-яё]+/gi, '<code>$&</code>');
}
function plural(n, forms) {
  const d = n % 10, h = n % 100;
  if (d === 1 && h !== 11) return forms[0];
  if (d >= 2 && d <= 4 && (h < 12 || h > 14)) return forms[1];
  return forms[2];
}
function isListStart(line) {
  return /^(\d+\)|\d+\s*(?:звезда|звезды|звёзд[уы]?)\s*[—–-]|\d+\s*[—–-]|[•·—]\s)/.test(line);
}
function fillSegments(container, rawLines) {
  const segs = container.segments;
  let seg = segs.length ? segs[segs.length - 1] : null;
  const para = () => { if (!seg || seg.type !== 'p') { seg = { type: 'p', text: '' }; segs.push(seg); } return seg; };
  const list = () => { if (!seg || seg.type !== 'list') { seg = { type: 'list', items: [] }; segs.push(seg); } return seg; };
  rawLines.forEach((raw) => {
    const line = raw.trim();
    if (!line) return;
    const indented = /^\s/.test(raw);
    if (isListStart(line)) {
      const L = list();
      let kind = 'plain', text = line;
      const m = line.match(/^(\d+)\)\s*(.*)$/);
      if (m) { kind = 'num'; text = m[2]; }
      else { const b = line.match(/^[•·—–-]\s*(.*)$/); if (b) text = b[1]; }
      L.items.push({ kind, text });
    } else if (indented && seg && seg.type === 'list' && seg.items.length) {
      seg.items[seg.items.length - 1].text += ' ' + line;
    } else {
      const p = para();
      p.text = p.text ? p.text + ' ' + line : line;
    }
  });
}
function parseDoc(text) {
  const doc = { title: '', chapters: [] };
  const blocks = [];
  let buf = [];
  text.split(/\r?\n/).forEach((ln) => {
    if (ln.trim() === '') { if (buf.length) { blocks.push(buf); buf = []; } }
    else buf.push(ln);
  });
  if (buf.length) blocks.push(buf);

  let curChapter = null, curArticle = null;
  blocks.forEach((bl, bi) => {
    const first = bl[0].trim();
    const second = bl[1] ? bl[1].trim() : '';
    if (bi === 0 && /^=+$/.test(second)) { doc.title = first; return; }
    if (bl.length >= 2 && /^[-=]+$/.test(second)) {
      curChapter = { title: first, articles: [], segments: [] };
      doc.chapters.push(curChapter); curArticle = null;
      if (bl.length > 2) fillSegments(curChapter, bl.slice(2));
      return;
    }
    if (/^ГЛАВА(?:\s|$)/.test(first)) {
      curChapter = { title: first, articles: [], segments: [] };
      doc.chapters.push(curChapter); curArticle = null;
      if (bl.length > 1) fillSegments(curChapter, bl.slice(1));
      return;
    }
    const m = first.match(/^Статья\s+(\d+)\.?\s*(.*)$/);
    if (m) {
      if (!curChapter) { curChapter = { title: '', articles: [], segments: [] }; doc.chapters.push(curChapter); }
      curArticle = { num: m[1], segments: [] };
      curChapter.articles.push(curArticle);
      fillSegments(curArticle, [m[2], ...bl.slice(1)]);
      return;
    }
    if (curArticle) fillSegments(curArticle, bl);
    else if (curChapter) fillSegments(curChapter, bl);
    else {
      curChapter = { title: '', articles: [], segments: [] };
      doc.chapters.push(curChapter);
      fillSegments(curChapter, bl);
    }
  });
  return doc;
}
function countArticles(doc) {
  return doc.chapters.reduce((a, c) => a + c.articles.length, 0);
}
function splitChapterTitle(t) {
  const m = String(t).match(/^ГЛАВА\s+([IVXLCDM]+)\.?\s*(.*)$/i);
  if (m) return { eyebrow: 'Глава ' + m[1], roman: m[1], title: m[2] || t };
  return { eyebrow: '', roman: '', title: t };
}
function itemHTML(t) {
  const m = t.match(/^(.{1,48}?)\s[—–]\s(.+)$/);
  if (m && !/[.!?]\s/.test(m[1]) && !/^\d/.test(m[1].split(' ').slice(-1)[0] || '')) {
    return '<strong>' + esc(m[1]) + '</strong> — ' + rich(m[2]);
  }
  if (m && !/[.!?]\s/.test(m[1])) return '<strong>' + esc(m[1]) + '</strong> — ' + rich(m[2]);
  return rich(t);
}
function segmentsHTML(segments) {
  let h = '';
  segments.forEach((s) => {
    if (s.type === 'p') { if (s.text) h += '<p>' + rich(s.text) + '</p>'; }
    else h += '<ul>' + s.items.map((it) => '<li class="' + it.kind + '">' + itemHTML(it.text) + '</li>').join('') + '</ul>';
  });
  return h;
}
function articleHTML(art) {
  let segs = art.segments, title = '';
  if (segs.length > 1 && segs[0].type === 'p' && segs[0].text.endsWith(':') && segs[0].text.length <= 140) {
    title = segs[0].text.slice(0, -1);
    segs = segs.slice(1);
  }
  return '<div class="article-tag">Статья ' + esc(art.num) + '</div>'
    + (title ? '<div class="article-title">' + rich(title) + '</div>' : '')
    + segmentsHTML(segs);
}
function articleText(art) {
  const parts = ['Статья ' + art.num];
  art.segments.forEach((s) => {
    if (s.type === 'p') parts.push(s.text);
    else s.items.forEach((it) => parts.push(it.text));
  });
  return parts.join(' ').toLowerCase();
}

/* ── Состояние и DOM ─────────────────────────────── */
const parsed = {};
let currentId = null;
let els = {};
let revealIO = null, spyIO = null;

function docById(id) { return DOCS.find((d) => d.id === id) || DOCS[0]; }

function renderDoc(meta, doc) {
  const total = countArticles(doc);
  const filled = doc.chapters.filter((c) => c.articles.length || c.segments.length);
  const nCh = filled.filter((c) => c.articles.length).length;

  els.docIcon.innerHTML = icon(meta.icon);
  els.docKicker.textContent = meta.kicker;
  els.docTitle.textContent = meta.name;
  els.docDesc.textContent = meta.desc;
  els.docMeta.innerHTML =
    '<span class="chip">' + total + ' ' + plural(total, ['статья', 'статьи', 'статей']) + '</span>'
    + (nCh ? '<span class="chip">' + nCh + ' ' + plural(nCh, ['глава', 'главы', 'глав']) + '</span>' : '')
    + '<span class="chip">Ранги 0–10</span>';

  let html = '', tocHtml = '';
  doc.chapters.forEach((ch, ci) => {
    const hasIntro = ch.segments.some((s) => (s.type === 'p' && s.text) || (s.type === 'list' && s.items.length));
    if (!ch.articles.length && !hasIntro) return;
    const st = splitChapterTitle(ch.title);
    const cid = 'ch-' + ci;
    if (ch.title) {
      tocHtml += '<a href="#' + cid + '" data-ch="' + cid + '">'
        + (st.roman ? '<span class="rn">' + esc(st.roman) + '</span>' : '') + esc(st.title) + '</a>';
    }
    html += '<section class="chapter reveal" id="' + cid + '">';
    if (ch.title) {
      html += '<div class="chapter-head">'
        + (st.eyebrow ? '<p class="chapter-eyebrow">' + esc(st.eyebrow) + '</p>' : '')
        + '<h3>' + esc(st.title) + '</h3><div class="ch-rule"></div></div>';
    }
    if (hasIntro) html += '<div class="chapter-intro">' + segmentsHTML(ch.segments) + '</div>';
    ch.articles.forEach((art) => {
      html += '<article class="article reveal" data-search="' + esc(articleText(art)) + '">' + articleHTML(art) + '</article>';
    });
    html += '</section>';
  });

  els.content.innerHTML = html;
  els.toc.innerHTML = tocHtml;

  /* Плавное появление и подсветка активного раздела в содержании */
  if (revealIO) revealIO.disconnect();
  revealIO = new IntersectionObserver((entries) => {
    entries.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); revealIO.unobserve(e.target); } });
  }, { threshold: 0.06, rootMargin: '0px 0px -5% 0px' });
  els.content.querySelectorAll('.reveal').forEach((el) => revealIO.observe(el));

  if (spyIO) spyIO.disconnect();
  spyIO = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) {
        els.toc.querySelectorAll('a').forEach((a) => a.classList.toggle('active', a.dataset.ch === e.target.id));
      }
    });
  }, { rootMargin: '-25% 0px -65% 0px' });
  els.content.querySelectorAll('.chapter[id]').forEach((s) => spyIO.observe(s));
}

function applyFilter(qRaw) {
  const q = qRaw.trim().toLowerCase();
  let anyVisible = false;
  els.content.querySelectorAll('.chapter').forEach((sec) => {
    let secVisible = false;
    sec.querySelectorAll('.article').forEach((card) => {
      const hit = !q || (card.dataset.search || '').includes(q);
      card.classList.toggle('hide', !hit);
      if (hit) { secVisible = true; anyVisible = true; }
    });
    const intro = sec.querySelector('.chapter-intro');
    if (!secVisible && intro) {
      const hit = !q || intro.textContent.toLowerCase().includes(q);
      if (hit) { secVisible = true; anyVisible = true; }
    }
    sec.classList.toggle('hide', !!q && !secVisible);
    const link = els.toc.querySelector('a[data-ch="' + sec.id + '"]');
    if (link) link.classList.toggle('dim', !!q && !secVisible);
  });
  els.emptySearch.hidden = !(q && !anyVisible);
}

async function selectDoc(id, scroll) {
  const meta = docById(id);
  currentId = meta.id;
  document.querySelectorAll('.doctab').forEach((b) => b.classList.toggle('active', b.dataset.doc === meta.id));
  document.querySelectorAll('.doc-card').forEach((b) => b.classList.toggle('active', b.dataset.doc === meta.id));
  els.searchInput.value = '';
  els.emptySearch.hidden = true;
  try { history.replaceState(null, '', '#' + meta.id); } catch (e) { /* file:// */ }

  if (!parsed[meta.id]) {
    els.content.innerHTML = '<div class="loading">Загружаем документ…</div>';
    els.toc.innerHTML = '';
    try {
      const r = await fetch(meta.file);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      parsed[meta.id] = parseDoc(await r.text());
    } catch (e) {
      els.content.innerHTML = '<div class="empty"><p>Не удалось загрузить документ «' + esc(meta.name) + '». Попробуйте открыть страницу через веб-сервер.</p>'
        + '<p style="margin-top:14px"><a class="btn btn-gold btn-sm" href="' + VK_URL + '" target="_blank" rel="noopener">Открыть бота в VK ↗</a></p></div>';
      return;
    }
  }
  renderDoc(meta, parsed[meta.id]);
  if (scroll) els.docs.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function init() {
  els = {
    navTabs: document.getElementById('navTabs'),
    docCards: document.getElementById('docCards'),
    docIcon: document.getElementById('docIcon'),
    docKicker: document.getElementById('docKicker'),
    docTitle: document.getElementById('docTitle'),
    docDesc: document.getElementById('docDesc'),
    docMeta: document.getElementById('docMeta'),
    toc: document.getElementById('toc'),
    content: document.getElementById('content'),
    docs: document.getElementById('docs'),
    searchInput: document.getElementById('searchInput'),
    emptySearch: document.getElementById('emptySearch'),
    statArticles: document.getElementById('statArticles'),
    progress: document.getElementById('progress')
  };

  DOCS.forEach((d) => {
    const tab = document.createElement('button');
    tab.type = 'button'; tab.className = 'doctab'; tab.dataset.doc = d.id; tab.textContent = d.tab;
    tab.addEventListener('click', () => selectDoc(d.id, true));
    els.navTabs.appendChild(tab);

    const card = document.createElement('button');
    card.type = 'button'; card.className = 'doc-card'; card.dataset.doc = d.id;
    card.innerHTML = '<div class="card-icon">' + icon(d.icon) + '</div><h3>' + esc(d.name) + '</h3><p>' + esc(d.desc) + '</p>'
      + '<span class="card-count" id="count-' + d.id + '">…</span>';
    card.addEventListener('click', () => selectDoc(d.id, true));
    els.docCards.appendChild(card);

    const fl = document.createElement('button');
    fl.type = 'button'; fl.textContent = d.tab;
    fl.addEventListener('click', () => selectDoc(d.id, true));
    document.getElementById('footerLinks').appendChild(fl);
  });

  els.searchInput.addEventListener('input', () => applyFilter(els.searchInput.value));
  document.getElementById('clearSearch').addEventListener('click', () => {
    els.searchInput.value = ''; applyFilter(''); els.searchInput.focus();
  });

  window.addEventListener('scroll', () => {
    const h = document.documentElement;
    const max = h.scrollHeight - h.clientHeight;
    els.progress.style.width = (max > 0 ? (h.scrollTop / max) * 100 : 0) + '%';
  }, { passive: true });

  /* Загружаем все документы для счётчиков и мгновенных переключений */
  Promise.all(DOCS.map(async (d) => {
    try {
      const r = await fetch(d.file);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      parsed[d.id] = parseDoc(await r.text());
      const n = countArticles(parsed[d.id]);
      const el = document.getElementById('count-' + d.id);
      if (el) el.textContent = n + ' ' + plural(n, ['статья', 'статьи', 'статей']);
      return n;
    } catch (e) { return 0; }
  })).then((counts) => {
    const total = counts.reduce((a, b) => a + b, 0);
    if (total > 0) els.statArticles.textContent = total;
  });

  const fromHash = (location.hash || '').replace('#', '');
  selectDoc(DOCS.some((d) => d.id === fromHash) ? fromHash : 'constitution', false);
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
}
