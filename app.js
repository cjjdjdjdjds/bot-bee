'use strict';
/* Сайт законов Республики Пчёлка: загрузка txt-документов, парсинг в главы/статьи, вкладки, поиск. */

const VK_URL = 'https://vk.ru/bee.gamebot';

const DOCS = [
  { id: 'constitution', file: 'zakons.txt',      tab: 'Конституция',   name: 'Конституция Республики Пчёлка', kicker: 'Основной закон',             desc: 'Высшая юридическая сила: основы строя, права и обязанности граждан, полномочия всех фракций и пределы власти.' },
  { id: 'gov',          file: 'pravo_ustav.txt', tab: 'Правительство', name: 'Устав Правительства',           kicker: 'Государственное управление', desc: 'Указы и их нумерация, государственные новости, налоги до 25%, сбор в казну и амнистия.' },
  { id: 'police',       file: 'police_ustav.txt', tab: 'Полиция',      name: 'Устав полиции',                 kicker: 'Правоохранительные органы',  desc: 'Розыск от 1 до 5 звёзд, планшет, сцена задержания, тюрьма, штрафы и досрочное освобождение.' },
  { id: 'hospital',     file: 'bol_ustav.txt',    tab: 'Больница',     name: 'Устав больницы',                kicker: 'Здравоохранение',            desc: 'Права пациента, врачебная тайна, триаж и экстренная помощь — независимо от статуса и розыска.' },
  { id: 'media',        file: 'smi_ustav.txt',    tab: 'СМИ',          name: 'Устав новостной программы',     kicker: 'Средства массовой информации', desc: 'Новости и срочные эфиры: проверка сведений, опровержения и журналистская этика.' }
];
const ROMAN = ['I', 'II', 'III', 'IV', 'V'];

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
/* Статья выводится как в настоящих сводах законов: «Статья 7. Текст…» с продолжения абзаца. */
function articleHTML(art) {
  let segs = art.segments, title = '';
  if (segs.length > 1 && segs[0].type === 'p' && segs[0].text.endsWith(':') && segs[0].text.length <= 140) {
    title = segs[0].text.slice(0, -1);
    segs = segs.slice(1);
  }
  const no = '<span class="art-no">Статья ' + esc(art.num) + '.</span> ';
  if (title) return '<p>' + no + rich(title) + ':</p>' + segmentsHTML(segs);
  if (segs.length && segs[0].type === 'p') {
    return '<p>' + no + rich(segs[0].text) + '</p>' + segmentsHTML(segs.slice(1));
  }
  return '<p>' + no + '</p>' + segmentsHTML(segs);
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

function docById(id) { return DOCS.find((d) => d.id === id) || DOCS[0]; }

function renderDoc(meta, doc) {
  const total = countArticles(doc);
  const nCh = doc.chapters.filter((c) => c.articles.length).length;

  els.docKicker.textContent = meta.kicker;
  els.docTitle.textContent = meta.name;
  els.docDesc.textContent = meta.desc;
  els.docMeta.textContent = total + ' ' + plural(total, ['статья', 'статьи', 'статей'])
    + (nCh ? ' · ' + nCh + ' ' + plural(nCh, ['глава', 'главы', 'глав']) : '');

  let html = '', tocHtml = '';
  doc.chapters.forEach((ch, ci) => {
    const hasIntro = ch.segments.some((s) => (s.type === 'p' && s.text) || (s.type === 'list' && s.items.length));
    if (!ch.articles.length && !hasIntro) return;
    const st = splitChapterTitle(ch.title);
    const cid = 'ch-' + ci;
    if (ch.title) {
      tocHtml += '<a href="#' + cid + '" data-ch="' + cid + '">' + esc(st.title) + '</a>';
    }
    html += '<section class="chapter" id="' + cid + '">';
    if (ch.title) {
      html += '<h3 class="chapter-title">'
        + (st.eyebrow ? '<span class="ch-eyebrow">' + esc(st.eyebrow) + '</span>' : '')
        + '<span class="ch-name">' + esc(st.title) + '</span></h3>';
    }
    if (hasIntro) html += '<div class="chapter-intro">' + segmentsHTML(ch.segments) + '</div>';
    ch.articles.forEach((art) => {
      html += '<div class="article" data-search="' + esc(articleText(art)) + '">' + articleHTML(art) + '</div>';
    });
    html += '</section>';
  });

  els.content.innerHTML = html;
  els.toc.innerHTML = tocHtml;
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
  document.querySelectorAll('.doctab, .idx-row').forEach((b) => b.classList.toggle('active', b.dataset.doc === meta.id));
  els.searchInput.value = '';
  els.emptySearch.hidden = true;
  try { history.replaceState(null, '', '#' + meta.id); } catch (e) { /* file:// */ }

  if (!parsed[meta.id]) {
    els.content.innerHTML = '<p class="loading">Загружаем документ…</p>';
    els.toc.innerHTML = '';
    try {
      const r = await fetch(meta.file);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      parsed[meta.id] = parseDoc(await r.text());
    } catch (e) {
      els.content.innerHTML = '<div class="empty"><p>Не удалось загрузить документ «' + esc(meta.name) + '». Попробуйте открыть страницу через веб-сервер.</p>'
        + '<p style="margin-top:10px"><a href="' + VK_URL + '" target="_blank" rel="noopener">Бот «Пчёлка» в VK</a></p></div>';
      return;
    }
  }
  renderDoc(meta, parsed[meta.id]);
  if (scroll) els.docView.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

const THEME_KEY = 'bee-theme';
function preferredTheme() {
  try {
    const p = localStorage.getItem(THEME_KEY) || 'system';
    return ['light', 'dark', 'system'].includes(p) ? p : 'system';
  } catch (e) { return 'system'; }
}
function resolveTheme(pref) {
  return pref === 'system' ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : pref;
}
function applyTheme(pref, save) {
  document.documentElement.dataset.theme = resolveTheme(pref);
  document.documentElement.dataset.themePref = pref;
  if (save) { try { localStorage.setItem(THEME_KEY, pref); } catch (e) {} }
  document.querySelectorAll('[data-set-theme]').forEach((b) => {
    b.setAttribute('aria-pressed', b.dataset.setTheme === pref ? 'true' : 'false');
  });
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = document.documentElement.dataset.theme === 'dark' ? '#171410' : '#faf7f1';
}

function init() {
  els = {
    navTabs: document.getElementById('navTabs'),
    docIndex: document.getElementById('docIndex'),
    docKicker: document.getElementById('docKicker'),
    docTitle: document.getElementById('docTitle'),
    docDesc: document.getElementById('docDesc'),
    docMeta: document.getElementById('docMeta'),
    toc: document.getElementById('toc'),
    content: document.getElementById('content'),
    docView: document.getElementById('docView'),
    searchInput: document.getElementById('searchInput'),
    emptySearch: document.getElementById('emptySearch'),
    statArticles: document.getElementById('statArticles')
  };

  DOCS.forEach((d, i) => {
    const tab = document.createElement('button');
    tab.type = 'button'; tab.className = 'doctab'; tab.dataset.doc = d.id; tab.textContent = d.tab;
    tab.addEventListener('click', () => selectDoc(d.id, true));
    els.navTabs.appendChild(tab);

    const row = document.createElement('button');
    row.type = 'button'; row.className = 'idx-row'; row.dataset.doc = d.id;
    row.innerHTML = '<span class="idx-no">' + ROMAN[i] + '.</span>'
      + '<span class="idx-main"><span class="idx-name">' + esc(d.name) + '</span>'
      + '<span class="idx-desc">' + esc(d.desc) + '</span></span>'
      + '<span class="idx-count" id="count-' + d.id + '"></span>';
    row.addEventListener('click', () => selectDoc(d.id, true));
    els.docIndex.appendChild(row);
  });

  applyTheme(preferredTheme(), false);
  document.querySelectorAll('[data-set-theme]').forEach((b) => {
    b.addEventListener('click', () => applyTheme(b.dataset.setTheme, true));
  });
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const onMq = () => { if (preferredTheme() === 'system') applyTheme('system', false); };
  if (mq.addEventListener) mq.addEventListener('change', onMq); else if (mq.addListener) mq.addListener(onMq);

  els.searchInput.addEventListener('input', () => applyFilter(els.searchInput.value));
  document.getElementById('clearSearch').addEventListener('click', () => {
    els.searchInput.value = ''; applyFilter(''); els.searchInput.focus();
  });

  /* Переходы по главам внутри документа — без смены «адреса документа» в хэше */
  els.toc.addEventListener('click', (e) => {
    const a = e.target.closest('a[data-ch]');
    if (!a) return;
    e.preventDefault();
    const target = document.getElementById(a.dataset.ch);
    if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });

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
