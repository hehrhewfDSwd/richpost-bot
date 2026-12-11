// ─────────────────────────────────────────────────────────────────────────
// Richpost — Mini App редактор постов
// ─────────────────────────────────────────────────────────────────────────

const tg = window.Telegram?.WebApp;

function applyTelegramTheme() {
  if (!tg) return;
  tg.ready();
  tg.expand();
  tg.MainButton.hide();
  const p = tg.themeParams || {};
  const root = document.documentElement.style;
  if (p.bg_color) root.setProperty('--tg-bg', p.bg_color);
  if (p.secondary_bg_color) root.setProperty('--tg-secondary-bg', p.secondary_bg_color);
  if (p.section_bg_color) root.setProperty('--tg-section-bg', p.section_bg_color);
  if (p.text_color) root.setProperty('--tg-text', p.text_color);
  if (p.hint_color) root.setProperty('--tg-hint', p.hint_color);
  if (p.link_color) root.setProperty('--tg-link', p.link_color);
  if (p.button_color) root.setProperty('--tg-button', p.button_color);
  if (p.button_text_color) root.setProperty('--tg-button-text', p.button_text_color);
  if (p.destructive_text_color) root.setProperty('--tg-destructive', p.destructive_text_color);
}
applyTelegramTheme();
tg?.onEvent('themeChanged', applyTelegramTheme);

function haptic(kind) {
  try {
    if (kind === 'light' || kind === 'medium' || kind === 'heavy') {
      tg?.HapticFeedback?.impactOccurred(kind);
    } else if (kind === 'success' || kind === 'error' || kind === 'warning') {
      tg?.HapticFeedback?.notificationOccurred(kind);
    }
  } catch (_) {}
}

// ── API ──────────────────────────────────────────────────────────────────

const initDataRaw = tg?.initData || '';

async function api(path, body) {
  const resp = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': initDataRaw },
    body: JSON.stringify({ initData: initDataRaw, ...body }),
  });
  const data = await resp.json().catch(() => ({ ok: false, error: 'bad_response' }));
  if (!resp.ok && !data.error) data.error = `http_${resp.status}`;
  return data;
}

async function uploadFile(file) {
  const form = new FormData();
  form.append('file', file, file.name);
  const resp = await fetch('/api/wa/upload', {
    method: 'POST',
    headers: { 'X-Telegram-Init-Data': initDataRaw },
    body: form,
  });
  const data = await resp.json().catch(() => ({ ok: false, error: 'bad_response' }));
  return data;
}

function uploadErrorToast(result) {
  if (result && result.error === 'too_large') {
    return `Файл слишком большой, максимум ${result.max_mb || 100} МБ`;
  }
  return 'Ошибка, уже отправлена разработчику. Приступаем к фиксу, это займёт от 10 минут';
}

// ── Тост ─────────────────────────────────────────────────────────────────

let toastTimer = null;
function showToast(text) {
  const el = document.getElementById('toast');
  el.textContent = text;
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), 2600);
}

// ── SVG-иконки ───────────────────────────────────────────────────────────

// Наборы опций для раздела стиля в контекстном меню (ПКМ/долгое нажатие).
// STYLE_OPTIONS — для заголовка/цитаты/таблицы/списка/деталей, совпадает
// с apply_style() в bot.py. FORMAT_OPTIONS — только для блока "Текст",
// совпадает с form_text() в bot.py (там нет подчёркнутого/зачёркнутого/
// спойлера — эти два поля намеренно разные системы, не унифицируем).
const STYLE_OPTIONS = [
  { v: 'none', label: 'Обычный' },
  { v: 'bold', label: '<b>Ж</b>' },
  { v: 'italic', label: '<i>К</i>' },
  { v: 'underline', label: '<u>Ч</u>' },
  { v: 'strike', label: '<s>З</s>' },
  { v: 'spoiler', label: 'Спойлер' },
];
const FORMAT_OPTIONS = [
  { v: 'plain', label: 'Обычный' },
  { v: 'bold', label: '<b>Жирный</b>' },
  { v: 'italic', label: '<i>Курсив</i>' },
  { v: 'bold_italic', label: '<b><i>Ж+К</i></b>' },
];

const ICONS = {
  text: '<svg viewBox="0 0 24 24"><path d="M5 6h14M8 6v13M8 6 5 3M16 12h4M16 18h4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  photo: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="8.5" cy="9.5" r="1.5" fill="currentColor"/><path d="m4 17 5-5 3 3 4-4 4 4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  video: '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="13" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="m16 10 5-3v10l-5-3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
  collage: '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="8" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.8"/><rect x="13" y="3" width="8" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.8"/><rect x="3" y="13" width="8" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.8"/><rect x="13" y="13" width="8" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
  slideshow: '<svg viewBox="0 0 24 24"><rect x="5" y="5" width="14" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M2 9v6M22 9v6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  quote: '<svg viewBox="0 0 24 24"><path d="M7 8c-2 0-3.5 1.5-3.5 4S5 16 7 16M7 8v3.2c0 2-1 2.8-2 2.8M17 8c-2 0-3.5 1.5-3.5 4s1.5 4 3.5 4M17 8v3.2c0 2-1 2.8-2 2.8" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  table: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M3 10h18M3 16h18M9 4v16M15 4v16" stroke="currentColor" stroke-width="1.4"/></svg>',
  list: '<svg viewBox="0 0 24 24"><circle cx="5" cy="7" r="1.3" fill="currentColor"/><circle cx="5" cy="12" r="1.3" fill="currentColor"/><circle cx="5" cy="17" r="1.3" fill="currentColor"/><path d="M10 7h11M10 12h11M10 17h11" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  details: '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="m18 16 2 2 2-2" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  formula: '<svg viewBox="0 0 24 24"><path d="M17 5H8l5 7-5 7h9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  heading: '<svg viewBox="0 0 24 24"><path d="M5 5v14M15 5v14M5 12h10M19 8v11m0-11-2.5 2" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  footer: '<svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h16" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" opacity=".4"/><path d="M8 18h8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  pullquote: '<svg viewBox="0 0 24 24"><path d="M5 7h5v5H7c0 2 1 3 3 3M14 7h5v5h-3c0 2 1 3 3 3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  map: '<svg viewBox="0 0 24 24"><path d="M12 21s6-5.6 6-10.5A6 6 0 0 0 6 10.5C6 15.4 12 21 12 21Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><circle cx="12" cy="10.5" r="2.2" fill="currentColor"/></svg>',
  hr: '<svg viewBox="0 0 24 24"><path d="M4 12h16" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  audio: '<svg viewBox="0 0 24 24"><path d="M9 18V5l11-2v13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><circle cx="6.5" cy="18" r="2.5" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="17.5" cy="16" r="2.5" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
  smile: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="9" cy="10" r="1.1" fill="currentColor"/><circle cx="15" cy="10" r="1.1" fill="currentColor"/><path d="M8 14.5c1 1.3 2.4 2 4 2s3-.7 4-2" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  up: '<svg viewBox="0 0 24 24"><path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  down: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12l7 7 7-7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2m-9 0 1 13a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  pin: '<svg viewBox="0 0 24 24"><path d="M9 4h6l-1 6 4 4v2H6v-2l4-4z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M12 16v4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
};

// Полный список типов блоков — для нижнего листа
const ALL_BLOCK_TYPES = [
  { type: 'text', label: 'Текст', icon: ICONS.text },
  { type: 'heading', label: 'Заголовок', icon: ICONS.heading },
  { type: 'photo', label: 'Фото', icon: ICONS.photo },
  { type: 'video', label: 'Видео', icon: ICONS.video },
  { type: 'collage', label: 'Коллаж', icon: ICONS.collage },
  { type: 'slideshow', label: 'Слайдшоу', icon: ICONS.slideshow },
  { type: 'audio', label: 'Аудио', icon: ICONS.audio },
  { type: 'quote', label: 'Цитата', icon: ICONS.quote },
  { type: 'table', label: 'Таблица', icon: ICONS.table },
  { type: 'list', label: 'Список', icon: ICONS.list },
  { type: 'details', label: 'Детали', icon: ICONS.details },
  { type: 'formula', label: 'Формула', icon: ICONS.formula },
  { type: 'pullquote', label: 'Выноска', icon: ICONS.pullquote },
  { type: 'footer', label: 'Подвал', icon: ICONS.footer },
  { type: 'map', label: 'Карта', icon: ICONS.map },
  { type: 'hr', label: 'Разделитель', icon: ICONS.hr },
];

// Быстрый доступ в главном тулбаре — самые частые типы
const TOOLBAR_TYPES = ['text', 'photo', 'quote', 'table', 'list', 'heading'];

const TYPE_LABELS = Object.fromEntries(ALL_BLOCK_TYPES.map(b => [b.type, b.label]));

// ── Состояние ────────────────────────────────────────────────────────────

let blocks = [];
let undoStack = [];
let redoStack = [];
let saveTimer = null;

function updateUndoRedoButtons() {
  document.getElementById('btnUndo').disabled = undoStack.length === 0;
  document.getElementById('btnRedo').disabled = redoStack.length === 0;
}

function snapshotForUndo() {
  undoStack.push(JSON.stringify(blocks));
  if (undoStack.length > 25) undoStack.shift();
  redoStack = [];
  updateUndoRedoButtons();
}

function undo() {
  if (!undoStack.length) return;
  redoStack.push(JSON.stringify(blocks));
  blocks = JSON.parse(undoStack.pop());
  updateUndoRedoButtons();
  renderAll();
  scheduleSave();
}

function redo() {
  if (!redoStack.length) return;
  undoStack.push(JSON.stringify(blocks));
  blocks = JSON.parse(redoStack.pop());
  updateUndoRedoButtons();
  renderAll();
  scheduleSave();
}

function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    api('/api/wa/draft/save', { blocks }).catch(() => {});
  }, 500);
}

function defaultBlock(type) {
  switch (type) {
    case 'text': return { type: 'text', content: '', html: '', format: 'plain' };
    case 'heading': return { type: 'heading', text: '', level: 2, style: 'none' };
    case 'photo': return { type: 'photo', url: '', spoiler: false, caption: '' };
    case 'video': return { type: 'video', url: '', spoiler: false };
    case 'collage': return { type: 'collage', items: [] };
    case 'slideshow': return { type: 'slideshow', items: [] };
    case 'audio': return { type: 'audio', url: '', caption: '' };
    case 'quote': return { type: 'quote', text: '', html: '', author: '', style: 'none' };
    case 'table': return { type: 'table', rows: [['', ''], ['', '']], table_style: 'plain', style: 'none' };
    case 'list': return { type: 'list', items: [''], ordered: false, style: 'none' };
    case 'details': return { type: 'details', title: '', content: '', html: '', style: 'none' };
    case 'formula': return { type: 'formula', formula: '' };
    case 'footer': return { type: 'footer', html: '' };
    case 'pullquote': return { type: 'pullquote', html: '', author: '' };
    case 'map': return { type: 'map', lat: '', long: '', zoom: 14 };
    case 'hr': return { type: 'hr' };
    default: return { type };
  }
}

function addBlock(type) {
  snapshotForUndo();
  blocks.push(defaultBlock(type));
  renderAll();
  scheduleSave();
  haptic('light');
  // прокрутить к новому блоку
  requestAnimationFrame(() => {
    const list = document.getElementById('blockList');
    list.scrollTop = list.scrollHeight;
  });
}

function moveBlock(index, dir) {
  const j = index + dir;
  if (j < 0 || j >= blocks.length) return;
  snapshotForUndo();
  [blocks[index], blocks[j]] = [blocks[j], blocks[index]];
  renderAll();
  scheduleSave();
  haptic('light');
}

function deleteBlock(index) {
  snapshotForUndo();
  blocks.splice(index, 1);
  renderAll();
  scheduleSave();
  haptic('medium');
}

function mutate(index, patch) {
  Object.assign(blocks[index], patch);
  scheduleSave();
}

// ── Рендер ───────────────────────────────────────────────────────────────

function el(html) {
  const div = document.createElement('div');
  div.innerHTML = html.trim();
  return div.firstElementChild;
}

// Последний активный (в фокусе) rich-editable — чтобы кнопка "Эмодзи" в
// тулбаре знала, куда вставлять, даже если открыта не через кнопку рядом
// с конкретным блоком.
let lastFocusedEditable = null;

function lastEditable() {
  const all = document.querySelectorAll('.rich-editable');
  return all[all.length - 1] || null;
}

function currentEditable() {
  if (lastFocusedEditable && document.body.contains(lastFocusedEditable)) return lastFocusedEditable;
  return lastEditable();
}

function toggleEmojiPanel() {
  if (!document.getElementById('emojiPanel').classList.contains('hidden')) {
    closeEmojiPanel();
    return;
  }
  const target = currentEditable();
  if (target) { openEmojiPanel(target); return; }
  addBlock('text');
  requestAnimationFrame(() => { const t = lastEditable(); if (t) openEmojiPanel(t); });
}

// ── Кнопки панели инструментов ───────────────────────────────────────────
function toggleBoldOnSelection() {
  const t = currentEditable();
  const range = t?._getLastRange?.();
  if (!t || !range || range.collapsed) { showToast('Сначала выдели текст'); return; }
  let n = range.commonAncestorContainer;
  if (n.nodeType === Node.TEXT_NODE) n = n.parentElement;
  const inBold = !!(n && n.closest && n.closest('b, strong') && t.contains(n));
  t._applyInlineStyle(inBold ? 'none' : 'bold');
  haptic('light');
}

function openLinkSheet() {
  const t = currentEditable();
  const range = t?._getLastRange?.();
  if (!t || !range || range.collapsed) { showToast('Сначала выдели текст для ссылки'); return; }
  document.getElementById('linkInput').value = '';
  document.getElementById('linkOverlay').classList.remove('hidden');
  setTimeout(() => document.getElementById('linkInput').focus(), 60);
}

function applyLink() {
  let url = document.getElementById('linkInput').value.trim();
  if (!url) return;
  if (!/^(https?:\/\/|tg:\/\/|mailto:)/i.test(url)) url = 'https://' + url;
  const t = currentEditable();
  closeSheet('linkOverlay');
  if (t) t._applyLink?.(url);
}

function openBlockTypeSheet() {
  const grid = document.getElementById('blockTypeGrid');
  grid.innerHTML = '';
  for (const def of ALL_BLOCK_TYPES) {
    const btn = el(`<button class="sheet-grid-item">${def.icon}<span>${def.label}</span></button>`);
    btn.onclick = () => { addBlock(def.type); closeSheet('sheetOverlay'); };
    grid.appendChild(btn);
  }
  document.getElementById('sheetOverlay').classList.remove('hidden');
}

function closeSheet(id) { document.getElementById(id).classList.add('hidden'); }

// ── Drag-жест для нижних листов (шторок) ───────────────────────────────────
// Тянешь за "ручку" (или заголовок) вниз — лист следует за пальцем; отпустил
// достаточно низко — закрывается, иначе плавно возвращается на место. Вверх
// потянуть тоже можно, но выше исходной позиции лист не уходит (упирается).

function enableSheetDrag(overlay, sheet) {
  const grabZone = sheet.querySelector('.sheet-handle') || sheet;
  const titleEl = sheet.querySelector('.sheet-title');
  let dragging = false;
  let startY = 0;
  let currentY = 0;
  let sheetHeight = 0;

  function onDown(e) {
    dragging = true;
    startY = e.clientY;
    currentY = 0;
    sheetHeight = sheet.getBoundingClientRect().height || 1;
    sheet.style.transition = 'none';
    grabZone.setPointerCapture?.(e.pointerId);
  }
  function onMove(e) {
    if (!dragging) return;
    const delta = e.clientY - startY;
    currentY = Math.max(-24, delta); // чуть-чуть можно и вверх, для ощущения "упругости"
    sheet.style.transform = `translateY(${Math.max(0, currentY)}px)`;
  }
  function onUp() {
    if (!dragging) return;
    dragging = false;
    sheet.style.transition = '';
    const closeThreshold = sheetHeight * 0.28;
    if (currentY > closeThreshold) {
      haptic('light');
      overlay.classList.add('hidden');
    }
    sheet.style.transform = '';
    currentY = 0;
  }

  grabZone.style.touchAction = 'none';
  grabZone.style.cursor = 'grab';
  grabZone.addEventListener('pointerdown', onDown);
  grabZone.addEventListener('pointermove', onMove);
  grabZone.addEventListener('pointerup', onUp);
  grabZone.addEventListener('pointercancel', onUp);
  if (titleEl) {
    titleEl.style.touchAction = 'none';
    titleEl.addEventListener('pointerdown', onDown);
    titleEl.addEventListener('pointermove', onMove);
    titleEl.addEventListener('pointerup', onUp);
    titleEl.addEventListener('pointercancel', onUp);
  }
}

function enableAllSheetDrags() {
  document.querySelectorAll('.sheet-overlay').forEach(overlay => {
    const sheet = overlay.querySelector('.sheet');
    if (sheet) enableSheetDrag(overlay, sheet);
  });
}

// ── Контекстное меню (ПКМ на ПК / долгое нажатие на телефоне) ─────────────
// Быстрый доступ к стилю блока (если применимо) и к недавно загруженным
// кастомным эмодзи — без необходимости каждый раз идти в общий тулбар.

function setCaretFromPoint(div, x, y) {
  let range = null;
  if (document.caretRangeFromPoint) {
    range = document.caretRangeFromPoint(x, y);
  } else if (document.caretPositionFromPoint) {
    const pos = document.caretPositionFromPoint(x, y);
    if (pos) {
      range = document.createRange();
      range.setStart(pos.offsetNode, pos.offset);
      range.collapse(true);
    }
  }
  if (range && div.contains(range.startContainer)) {
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    div._setLastRange?.(range.cloneRange());
    return true;
  }
  return false;
}

// Если в поле уже есть реальное выделение текста (а не просто курсор) —
// сохраняем его как есть, вместо того чтобы схлопывать в точку клика.
// Так через контекстное меню можно применить стиль к выделенному фрагменту,
// а вставка эмодзи заменит выделенный текст (как в любом обычном редакторе).
function captureSelectionForMenu(div, x, y) {
  const sel = window.getSelection();
  if (sel.rangeCount > 0) {
    const range = sel.getRangeAt(0);
    if (!range.collapsed && div.contains(range.commonAncestorContainer)) {
      div._setLastRange?.(range.cloneRange());
      return;
    }
  }
  setCaretFromPoint(div, x, y);
}

function closeContextMenu() {
  document.getElementById('contextMenu').classList.add('hidden');
}

function openContextMenu(target, x, y) {
  const menu = document.getElementById('contextMenu');
  const styleRow = document.getElementById('ctxStyleRow');
  const styleHint = document.getElementById('ctxStyleHint');
  const emojiRow = document.getElementById('ctxEmojiRow');
  const emptyState = document.getElementById('ctxEmptyState');

  lastFocusedEditable = target;

  const currentRange = target._getLastRange?.();
  const hasSelection = currentRange && !currentRange.collapsed && currentRange.toString().length > 0;

  if (hasSelection) {
    // Выделен реальный фрагмент текста — стиль применяется ТОЛЬКО к нему
    // (инлайн-форматирование), не ко всему блоку.
    styleRow.classList.remove('hidden');
    styleHint.classList.remove('hidden');
    styleRow.innerHTML = '';
    for (const opt of STYLE_OPTIONS) {
      const btn = el(`<button class="ctx-style-btn">${opt.label}</button>`);
      btn.onclick = () => {
        target._applyInlineStyle(opt.v === 'none' ? 'none' : opt.v);
        haptic('light');
        closeContextMenu();
      };
      styleRow.appendChild(btn);
    }
  } else if (target._styleApi) {
    // Курсор без выделения — прежнее поведение: стиль/формат всего блока
    // (Обычный/Жирный/Курсив/Ж+К — как поддерживает format_text() в
    // bot.py для текста, у остальных — полный набор apply_style()).
    styleRow.classList.remove('hidden');
    styleHint.classList.remove('hidden');
    const current = target._styleApi.get() || target._styleApi.options[0].v;
    styleRow.innerHTML = '';
    for (const opt of target._styleApi.options) {
      const btn = el(`<button class="ctx-style-btn">${opt.label}</button>`);
      btn.classList.toggle('active', opt.v === current);
      btn.onclick = () => {
        target._styleApi.set(opt.v);
        styleRow.querySelectorAll('.ctx-style-btn').forEach(b => b.classList.toggle('active', b === btn));
        haptic('light');
      };
      styleRow.appendChild(btn);
    }
  } else {
    styleRow.classList.add('hidden');
    styleHint.classList.add('hidden');
  }

  // Сетка недавних эмодзи
  if (recentEmojis.length) {
    emojiRow.classList.remove('hidden');
    emptyState.classList.add('hidden');
    const grid = document.getElementById('ctxEmojiGrid');
    grid.innerHTML = '';
    for (const e of recentEmojis) {
      const btn = el(`<button><img src="${e.thumbUrl}" loading="lazy" /></button>`);
      btn.onclick = () => {
        target._insertEmoji(e.id, e.emoji, e.thumbUrl);
        haptic('light');
        closeContextMenu();
      };
      grid.appendChild(btn);
    }
    document.getElementById('ctxLoadMoreEmoji').onclick = () => {
      closeContextMenu();
      openEmojiPackSheet(target);
    };
  } else {
    emojiRow.classList.add('hidden');
    emptyState.classList.remove('hidden');
    document.getElementById('ctxLoadFirstEmoji').onclick = () => {
      closeContextMenu();
      openEmojiPackSheet(target);
    };
  }

  // Позиционируем и показываем, затем подгоняем под границы экрана
  menu.style.left = '0px';
  menu.style.top = '0px';
  menu.classList.remove('hidden');
  const rect = menu.getBoundingClientRect();
  const clampedX = Math.min(x, window.innerWidth - rect.width - 10);
  const clampedY = Math.min(y, window.innerHeight - rect.height - 10);
  menu.style.left = `${Math.max(10, clampedX)}px`;
  menu.style.top = `${Math.max(10, clampedY)}px`;
}

function enableContextMenu() {
  const list = document.getElementById('blockList');
  let longPressTimer = null;
  let longPressStart = null;

  list.addEventListener('contextmenu', (e) => {
    const target = e.target.closest('.rich-editable');
    if (!target) return;
    e.preventDefault();
    captureSelectionForMenu(target, e.clientX, e.clientY);
    haptic('medium');
    openContextMenu(target, e.clientX, e.clientY);
  });

  list.addEventListener('touchstart', (e) => {
    const target = e.target.closest('.rich-editable');
    if (!target || e.touches.length !== 1) return;
    const touch = e.touches[0];
    longPressStart = { x: touch.clientX, y: touch.clientY };
    longPressTimer = setTimeout(() => {
      captureSelectionForMenu(target, longPressStart.x, longPressStart.y);
      haptic('medium');
      openContextMenu(target, longPressStart.x, longPressStart.y);
      longPressTimer = null;
    }, 480);
  }, { passive: true });

  function cancelLongPress(e) {
    if (longPressTimer && longPressStart && e.touches?.[0]) {
      const t = e.touches[0];
      const moved = Math.hypot(t.clientX - longPressStart.x, t.clientY - longPressStart.y);
      if (moved > 10) { clearTimeout(longPressTimer); longPressTimer = null; }
    } else if (longPressTimer) {
      clearTimeout(longPressTimer);
      longPressTimer = null;
    }
  }
  list.addEventListener('touchmove', cancelLongPress, { passive: true });
  list.addEventListener('touchend', cancelLongPress, { passive: true });
  list.addEventListener('touchcancel', cancelLongPress, { passive: true });

  document.addEventListener('click', (e) => {
    const menu = document.getElementById('contextMenu');
    if (!menu.classList.contains('hidden') && !menu.contains(e.target)) closeContextMenu();
  });
  document.addEventListener('scroll', closeContextMenu, true);
}

// ── Режим отображения: карточки (по умолчанию) или "как в Telegraph" ──────
// Это не отдельный движок рендеринга — те же самые редактируемые поля
// (rich-editable и т.п.), просто другая CSS-обёртка: убираем "формы"
// (рамки/фон карточек, служебные кнопки по умолчанию скрыты, показываются
// по тапу на блок), типографика ближе к статье — крупные заголовки по
// уровню, курсивная подводка у цитат и т.п. Редактирование работает
// одинаково в обоих режимах.

function renderAll() {
  const listEl = document.getElementById('blockList');
  listEl.querySelectorAll('.block-card').forEach(n => n.remove());
  // как в редакторе Telegram: пустой документ = одна пустая строка для ввода
  if (blocks.length === 0) blocks.push(defaultBlock('text'));
  blocks.forEach((block, i) => listEl.appendChild(renderBlockCard(block, i)));
}

function renderBlockCard(block, index) {
  const def = ALL_BLOCK_TYPES.find(b => b.type === block.type) || { icon: '', label: block.type };
  const card = el(`
    <div class="block-card" data-block-type="${block.type}">
      <div class="block-head">
        <span class="block-type-badge">${def.icon}${def.label}</span>
        <span class="block-head-spacer"></span>
        <button class="block-mini-btn" data-act="up" ${index === 0 ? 'disabled' : ''}>${ICONS.up}</button>
        <button class="block-mini-btn" data-act="down" ${index === blocks.length - 1 ? 'disabled' : ''}>${ICONS.down}</button>
        <button class="block-mini-btn danger" data-act="del">${ICONS.trash}</button>
      </div>
      <div class="block-body"></div>
    </div>
  `);
  card.querySelector('[data-act="up"]').onclick = () => moveBlock(index, -1);
  card.querySelector('[data-act="down"]').onclick = () => moveBlock(index, 1);
  card.querySelector('[data-act="del"]').onclick = () => deleteBlock(index);

  const body = card.querySelector('.block-body');
  const renderer = BODY_RENDERERS[block.type];
  if (renderer) body.appendChild(renderer(block, index));
  if (block.type === 'heading') card.dataset.level = block.level || 2;
  return card;
}

// ── Рендереры тела блока по типу ────────────────────────────────────────

const BODY_RENDERERS = {
  text(block, index) {
    const wrap = el(`<div>
      <div class="rich-editable-wrap"></div>
      <div class="field-row chip-select" data-role="format">
        <button class="chip" data-v="plain">Обычный</button>
        <button class="chip" data-v="bold">Жирный</button>
        <button class="chip" data-v="italic">Курсив</button>
        <button class="chip" data-v="bold_italic">Ж+К</button>
      </div>
    </div>`);
    const editable = createRichEditable(block, 'Текст поста...', ({ content, html }) => {
      mutate(index, { content, html });
    }, {
      styleApi: {
        get: () => block.format,
        set: v => {
          mutate(index, { format: v });
          wrap.querySelectorAll('[data-role="format"] .chip').forEach(c => c.classList.toggle('active', c.dataset.v === v));
        },
        options: FORMAT_OPTIONS,
      },
    });
    wrap.querySelector('.rich-editable-wrap').appendChild(editable);
    wireChips(wrap, 'format', block.format || 'plain', v => mutate(index, { format: v }));
    return wrap;
  },

  heading(block, index) {
    const wrap = el(`<div>
      <div class="rich-editable-wrap"></div>
      <div class="field-row chip-select" data-role="level">
        ${[1, 2, 3, 4, 5, 6].map(l => `<button class="chip" data-v="${l}">H${l}</button>`).join('')}
      </div>
    </div>`);
    const field = richField(block.text, 'Текст заголовка', html => mutate(index, { text: html }), {
      multiline: false,
      styleApi: { get: () => block.style, set: v => mutate(index, { style: v }), options: STYLE_OPTIONS },
    });
    wrap.querySelector('.rich-editable-wrap').appendChild(field);
    wireChips(wrap, 'level', String(block.level || 2), v => {
      mutate(index, { level: Number(v) });
      wrap.closest('.block-card')?.setAttribute('data-level', v);
    });
    return wrap;
  },

  photo(block, index) { return renderSingleMedia(block, index, 'image/*', 'Нажми, чтобы выбрать фото'); },
  video(block, index) { return renderSingleMedia(block, index, 'video/*', 'Нажми, чтобы выбрать видео'); },
  audio(block, index) { return renderSingleMedia(block, index, 'audio/*', 'Нажми, чтобы выбрать аудио'); },

  collage(block, index) { return renderMultiMedia(block, index); },
  slideshow(block, index) { return renderMultiMedia(block, index); },

  quote(block, index) {
    const wrap = el(`<div>
      <div class="rich-editable-wrap"></div>
      <div class="rich-editable-wrap" style="margin-top:6px"></div>
    </div>`);
    const textField = createRichEditable(block, 'Текст цитаты...', ({ content, html }) => {
      mutate(index, { text: content, html });
    }, { styleApi: { get: () => block.style, set: v => mutate(index, { style: v }), options: STYLE_OPTIONS } });
    const authorField = richField(block.author, 'Автор (необязательно)', html => mutate(index, { author: html }), { multiline: false });
    wrap.children[0].appendChild(textField);
    wrap.children[1].appendChild(authorField);
    return wrap;
  },

  table(block, index) {
    const wrap = document.createElement('div');
    const grid = el('<div class="table-grid"></div>');
    function renderGrid() {
      grid.innerHTML = '';
      block.rows.forEach((row, r) => {
        const rowEl = el('<div class="table-row"></div>');
        row.forEach((cell, c) => {
          const cellWrap = el('<div class="table-cell-wrap"></div>');
          const field = richField(cell, r === 0 ? 'Заголовок' : 'Ячейка',
            html => { block.rows[r][c] = html; scheduleSave(); },
            { multiline: false, styleApi: { get: () => block.style, set: v => mutate(index, { style: v }), options: STYLE_OPTIONS } });
          field.classList.add('table-cell');
          cellWrap.appendChild(field);
          rowEl.appendChild(cellWrap);
        });
        grid.appendChild(rowEl);
      });
    }
    renderGrid();
    const controls = el(`<div class="table-row-controls">
      <button class="small-btn" data-act="addrow">+ строка</button>
      <button class="small-btn" data-act="addcol">+ столбец</button>
      <button class="small-btn" data-act="delrow">− строка</button>
      <button class="small-btn" data-act="delcol">− столбец</button>
    </div>`);
    controls.querySelector('[data-act="addrow"]').onclick = () => {
      block.rows.push(block.rows[0].map(() => '')); renderGrid(); scheduleSave();
    };
    controls.querySelector('[data-act="delrow"]').onclick = () => {
      if (block.rows.length > 1) { block.rows.pop(); renderGrid(); scheduleSave(); }
    };
    controls.querySelector('[data-act="addcol"]').onclick = () => {
      block.rows.forEach(row => row.push('')); renderGrid(); scheduleSave();
    };
    controls.querySelector('[data-act="delcol"]').onclick = () => {
      if (block.rows[0].length > 1) { block.rows.forEach(row => row.pop()); renderGrid(); scheduleSave(); }
    };
    wrap.appendChild(grid);
    wrap.appendChild(controls);
    const styleRow = el(`<div class="field-row chip-select" data-role="tstyle">
      <button class="chip" data-v="plain">Просто</button>
      <button class="chip" data-v="bordered">С рамкой</button>
      <button class="chip" data-v="striped">Полосы</button>
      <button class="chip" data-v="bordered_striped">Рамка+полосы</button>
    </div>`);
    wireChips(styleRow, 'tstyle', block.table_style || 'plain', v => mutate(index, { table_style: v }));
    wrap.appendChild(styleRow);
    const compactRow = el(`<div class="field-row chip-select" data-role="tcompact">
      <button class="chip" data-v="off">Обычные отступы</button>
      <button class="chip" data-v="on">Плотная</button>
    </div>`);
    wireChips(compactRow, 'tcompact', block.compact ? 'on' : 'off', v => mutate(index, { compact: v === 'on' }));
    wrap.appendChild(compactRow);
    const capWrap = el('<div class="rich-editable-wrap" style="margin-top:6px"></div>');
    capWrap.appendChild(richField(block.caption, 'Подпись к таблице (необязательно)', html => mutate(index, { caption: html }), { multiline: false }));
    wrap.appendChild(capWrap);
    return wrap;
  },

  list(block, index) {
    const wrap = document.createElement('div');
    const itemsEl = el('<div class="list-items"></div>');
    function renderItems() {
      itemsEl.innerHTML = '';
      block.items.forEach((item, i) => {
        const row = el(`<div class="list-item-row"></div>`);
        const fieldWrap = el('<div style="flex:1"></div>');
        const field = richField(item, 'Пункт списка', html => { block.items[i] = html; scheduleSave(); },
          { multiline: false, styleApi: { get: () => block.style, set: v => mutate(index, { style: v }), options: STYLE_OPTIONS } });
        fieldWrap.appendChild(field);
        const delBtn = el(`<button class="block-mini-btn danger">${ICONS.trash}</button>`);
        delBtn.onclick = () => {
          if (block.items.length > 1) { block.items.splice(i, 1); renderItems(); scheduleSave(); }
        };
        row.appendChild(fieldWrap);
        row.appendChild(delBtn);
        itemsEl.appendChild(row);
      });
    }
    renderItems();
    const addBtn = el('<button class="small-btn" style="margin-top:6px">+ пункт</button>');
    addBtn.onclick = () => { block.items.push(''); renderItems(); scheduleSave(); };
    const styleRow = el(`<div class="field-row chip-select" data-role="ordered">
      <button class="chip" data-v="false">Маркированный</button>
      <button class="chip" data-v="true">Нумерованный</button>
    </div>`);
    const olOptions = el(`<div class="ol-options"></div>`);
    const typeRow = el(`<div class="field-row chip-select" data-role="oltype">
      <button class="chip" data-v="1">1. 2. 3.</button>
      <button class="chip" data-v="a">a. b. c.</button>
      <button class="chip" data-v="A">A. B. C.</button>
      <button class="chip" data-v="i">i. ii. iii.</button>
      <button class="chip" data-v="I">I. II. III.</button>
    </div>`);
    wireChips(typeRow, 'oltype', block.ol_type || '1', v => mutate(index, { ol_type: v }));
    const startRow = el(`<div class="field-row"><input type="number" min="1" inputmode="numeric" placeholder="Начать с номера (по умолчанию 1)" value="${block.start > 1 ? block.start : ''}" /></div>`);
    startRow.querySelector('input').oninput = e => mutate(index, { start: Math.max(1, parseInt(e.target.value, 10) || 1) });
    olOptions.appendChild(typeRow);
    olOptions.appendChild(startRow);
    olOptions.style.display = block.ordered ? '' : 'none';
    wireChips(styleRow, 'ordered', String(!!block.ordered), v => {
      mutate(index, { ordered: v === 'true' });
      olOptions.style.display = v === 'true' ? '' : 'none';
    });
    wrap.appendChild(itemsEl);
    wrap.appendChild(addBtn);
    wrap.appendChild(styleRow);
    wrap.appendChild(olOptions);
    return wrap;
  },

  details(block, index) {
    const wrap = el(`<div>
      <div class="rich-editable-wrap"></div>
      <div class="rich-editable-wrap" style="margin-top:6px"></div>
    </div>`);
    const titleField = richField(block.title, 'Заголовок (виден до раскрытия)', html => mutate(index, { title: html }), { multiline: false });
    const contentBlock = { content: block.content, html: block.html };
    const contentField = createRichEditable(contentBlock, 'Содержимое (скрыто до раскрытия)', ({ content, html }) => {
      mutate(index, { content, html });
    }, { styleApi: { get: () => block.style, set: v => mutate(index, { style: v }), options: STYLE_OPTIONS } });
    wrap.children[0].appendChild(titleField);
    wrap.children[1].appendChild(contentField);
    return wrap;
  },

  formula(block, index) {
    const wrap = el(`<div>
      <input type="text" placeholder="LaTeX-формула, напр. x^2 + y^2 = z^2" value="${escapeAttr(block.formula)}" />
    </div>`);
    const input = wrap.querySelector('input');
    input.oninput = () => mutate(index, { formula: input.value });
    return wrap;
  },

  footer(block, index) {
    const wrap = el('<div class="rich-editable-wrap"></div>');
    wrap.appendChild(richField(block.html, 'Подвал: мелкий текст внизу поста…', html => mutate(index, { html }), { multiline: true }));
    return wrap;
  },

  pullquote(block, index) {
    const wrap = el(`<div>
      <div class="rich-editable-wrap"></div>
      <div class="rich-editable-wrap" style="margin-top:6px"></div>
    </div>`);
    wrap.children[0].appendChild(richField(block.html, 'Текст выноски (по центру)…', html => mutate(index, { html }), { multiline: true }));
    wrap.children[1].appendChild(richField(block.author, 'Автор (необязательно)', html => mutate(index, { author: html }), { multiline: false }));
    return wrap;
  },

  map(block, index) {
    const wrap = el(`<div class="map-fields">
      <input type="text" inputmode="decimal" data-k="lat" placeholder="Широта, напр. 41.9028" value="${escapeAttr(String(block.lat ?? ''))}" />
      <input type="text" inputmode="decimal" data-k="long" placeholder="Долгота, напр. 12.4964" value="${escapeAttr(String(block.long ?? ''))}" />
      <input type="number" min="0" max="24" inputmode="numeric" data-k="zoom" placeholder="Масштаб 0–24 (по умолчанию 14)" value="${block.zoom ?? 14}" />
    </div>`);
    wrap.querySelectorAll('input').forEach(inp => {
      inp.oninput = () => mutate(index, { [inp.dataset.k]: inp.dataset.k === 'zoom'
        ? Math.max(0, Math.min(24, parseInt(inp.value, 10) || 14))
        : inp.value.replace(',', '.').trim() });
    });
    return wrap;
  },

  hr() {
    return el(`<div class="hr-block"><span class="line"></span><span>разделитель</span><span class="line"></span></div>`);
  },
};

function renderSingleMedia(block, index, accept, placeholder) {
  const wrap = document.createElement('div');
  const preview = el('<div class="media-preview"></div>');

  function renderPreview() {
    preview.innerHTML = '';
    if (block.url) {
      if (block.type === 'photo') preview.appendChild(el(`<img src="${block.url}" />`));
      else if (block.type === 'video') preview.appendChild(el(`<video src="${block.url}" controls></video>`));
      else preview.appendChild(el(`<audio src="${block.url}" controls style="width:100%"></audio>`));
    } else {
      const ph = el(`<div class="media-placeholder">${ICONS[block.type] || ''}<span>${placeholder}</span></div>`);
      ph.onclick = () => fileInput.click();
      preview.appendChild(ph);
    }
  }

  const fileInput = el(`<input type="file" accept="${accept}" style="display:none" />`);
  fileInput.onchange = async () => {
    const file = fileInput.files[0];
    if (!file) return;
    preview.innerHTML = `<div class="media-placeholder uploading">⏳ <span>Загружаю...</span></div>`;
    const result = await uploadFile(file);
    if (result.ok) {
      block.url = result.url;
      scheduleSave();
    } else {
      showToast(uploadErrorToast(result));
      haptic('error');
    }
    renderPreview();
  };

  renderPreview();
  wrap.appendChild(preview);
  wrap.appendChild(fileInput);

  if (block.type !== 'audio') {
    const spoilerRow = el(`<div class="field-row chip-select" data-role="spoiler">
      <button class="chip" data-v="false">Обычное</button>
      <button class="chip" data-v="true">Под спойлером</button>
    </div>`);
    wireChips(spoilerRow, 'spoiler', String(!!block.spoiler), v => mutate(index, { spoiler: v === 'true' }));
    wrap.appendChild(spoilerRow);
  }

  const captionWrap = el(`<div class="rich-editable-wrap" style="margin-top:6px"></div>`);
  const captionField = richField(block.caption, 'Подпись (необязательно)', html => mutate(index, { caption: html }), { multiline: false });
  captionWrap.appendChild(captionField);
  wrap.appendChild(captionWrap);

  return wrap;
}

function renderMultiMedia(block, index) {
  const wrap = document.createElement('div');
  const grid = el('<div class="multi-media-grid"></div>');

  function renderGrid() {
    grid.innerHTML = '';
    block.items.forEach(([kind, url], i) => {
      const cell = kind === 'photo' ? el(`<img src="${url}" />`) : el(`<video src="${url}"></video>`);
      cell.onclick = () => {
        block.items.splice(i, 1);
        renderGrid();
        scheduleSave();
      };
      grid.appendChild(cell);
    });
    const addCell = el(`<div class="multi-media-add">+</div>`);
    addCell.onclick = () => fileInput.click();
    grid.appendChild(addCell);
  }

  const fileInput = el(`<input type="file" accept="image/*,video/*" multiple style="display:none" />`);
  fileInput.onchange = async () => {
    const files = Array.from(fileInput.files || []);
    fileInput.value = '';
    for (const file of files) {
      const result = await uploadFile(file);
      if (result.ok) {
        block.items.push([result.type === 'video' ? 'video' : 'photo', result.url]);
      } else {
        showToast(uploadErrorToast(result));
      }
    }
    renderGrid();
    scheduleSave();
  };

  renderGrid();
  wrap.appendChild(grid);
  wrap.appendChild(fileInput);
  const hint = el(`<div class="empty-sub" style="text-align:left">Нажми на файл в сетке, чтобы убрать его</div>`);
  wrap.appendChild(hint);
  return wrap;
}

// ── Rich-редактор текста с инлайновыми кастомными эмодзи ──────────────────
// Обычная <textarea> не может хранить "объекты" внутри текста (кастомный
// эмодзи — это не просто символ, а картинка + emoji-id). Поэтому для полей,
// где нужны кастомные эмодзи, используем contenteditable: текст — обычные
// текстовые узлы DOM, эмодзи — <img class="emoji-inline" data-emoji-id=...>.
// При сериализации: текстовые узлы -> как есть (эскейпнутые в html),
// img.emoji-inline -> его data-emoji-char в content и
// <tg-emoji emoji-id="...">char</tg-emoji> в html.
// Перенос строки — специально перехватывается на Enter и вставляется как
// обычный текстовый \n, чтобы браузер не заворачивал строки в <div>/<br> —
// тогда весь контент остаётся плоской последовательностью текстовых узлов
// и эмодзи-картинок, без вложенных блочных элементов, и сериализация надёжна.

// Соответствие тегов, которые может произвести браузер/наш код инлайн-
// форматирования, тегам, которые ожидает bot.py (STRONG/EM — то, что иногда
// подставляет браузер вместо B/I, нормализуем к тому, что нужно боту).
const INLINE_TAG_MAP = {
  B: 'b', STRONG: 'b',
  I: 'i', EM: 'i',
  U: 'u',
  S: 's', STRIKE: 's', DEL: 's',
  'TG-SPOILER': 'tg-spoiler',
};

const STYLE_TAG_MAP = { bold: 'b', italic: 'i', underline: 'u', strike: 's' };

// Оборачивает содержимое Range в новый тег. range.surroundContents() тут не
// годится — бросает исключение, если Range частично пересекает границы
// других элементов (например, только половина уже <b>жирного</b> текста).
// extractContents()+insertNode() работает всегда, независимо от того, что
// внутри выделения — хоть смешанный текст с картинками эмодзи и другими
// тегами формата.
function wrapRangeWithTag(range, tagName) {
  const wrapper = document.createElement(tagName);
  const contents = range.extractContents();
  wrapper.appendChild(contents);
  range.insertNode(wrapper);
  const sel = window.getSelection();
  const newRange = document.createRange();
  newRange.selectNodeContents(wrapper);
  sel.removeAllRanges();
  sel.addRange(newRange);
}

// Снимает форматирование (b/i/u/s/tg-spoiler) с выделенного фрагмента —
// разворачивает все элементы форматирования, которые целиком или частично
// попадают в выделение, заменяя их содержимым без самого тега.
function unwrapFormattingInRange(range) {
  const container = range.commonAncestorContainer;
  const root = container.nodeType === Node.ELEMENT_NODE ? container : container.parentElement;
  const formatTags = new Set(Object.keys(INLINE_TAG_MAP));
  const toUnwrap = [];
  if (root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT, {
      acceptNode: (el) => formatTags.has(el.tagName) && range.intersectsNode(el)
        ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP,
    });
    let n;
    while ((n = walker.nextNode())) toUnwrap.push(n);
    if (formatTags.has(root.tagName) && range.intersectsNode(root)) toUnwrap.push(root);
  }
  for (const el of toUnwrap) {
    const parent = el.parentNode;
    if (!parent) continue;
    while (el.firstChild) parent.insertBefore(el.firstChild, el);
    parent.removeChild(el);
  }
}

function serializeNode(node, out) {
  if (node.nodeType === Node.TEXT_NODE) {
    out.content += node.textContent;
    out.html += escapeHtml(node.textContent);
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return;

  if (node.classList.contains('emoji-inline')) {
    const char = node.dataset.emojiChar || '🙂';
    out.content += char;
    out.html += `<tg-emoji emoji-id="${node.dataset.emojiId}">${char}</tg-emoji>`;
    return;
  }
  if (node.tagName === 'BR') {
    out.content += '\n';
    out.html += '\n';
    return;
  }
  if (node.tagName === 'A') {
    const inner = { content: '', html: '' };
    for (const child of node.childNodes) serializeNode(child, inner);
    out.content += inner.content;
    const href = node.getAttribute('href') || '';
    out.html += inner.html ? `<a href="${escapeAttr(href)}">${inner.html}</a>` : '';
    return;
  }
  const mapped = INLINE_TAG_MAP[node.tagName];
  if (mapped) {
    const inner = { content: '', html: '' };
    for (const child of node.childNodes) serializeNode(child, inner);
    out.content += inner.content;
    out.html += inner.html ? `<${mapped}>${inner.html}</${mapped}>` : '';
    return;
  }
  // Неизвестный/служебный тег (например DIV, который иногда вставляет браузер) —
  // сам тег отбрасываем, но продолжаем разбирать то, что внутри него.
  for (const child of node.childNodes) serializeNode(child, out);
}

function serializeRichEditable(div) {
  const out = { content: '', html: '' };
  for (const node of div.childNodes) serializeNode(node, out);
  // \u200B — служебный якорь курсора после переноса строки, наружу не отдаём
  out.content = out.content.replace(/\u200B/g, '');
  out.html = out.html.replace(/\u200B/g, '');
  return out;
}

function saveCaretRange(div) {
  const sel = window.getSelection();
  if (sel.rangeCount === 0) return null;
  const range = sel.getRangeAt(0);
  if (!div.contains(range.commonAncestorContainer)) return null;
  return range.cloneRange();
}

function hydrateNode(node, target, emojiIds) {
  if (node.nodeType === Node.TEXT_NODE) {
    target.appendChild(document.createTextNode(node.textContent));
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return;

  if (node.tagName === 'TG-EMOJI') {
    // Пока рендерим как обычный символ — картинку подтянем отдельно через
    // /api/wa/emoji_resolve (см. resolveEmojiThumbnails), не блокируя показ
    // остального текста. id сохраняем сразу, чтобы дальнейшее редактирование
    // текста его не потеряло, даже если резолв ещё не подтянулся.
    const id = node.getAttribute('emoji-id') || '';
    const char = node.textContent || '🙂';
    const span = document.createElement('span');
    span.className = 'emoji-inline emoji-inline-plain';
    span.contentEditable = 'false';
    span.dataset.emojiId = id;
    span.dataset.emojiChar = char;
    span.textContent = char;
    target.appendChild(span);
    if (id) emojiIds.push(id);
    return;
  }
  if (node.tagName === 'BR') {
    target.appendChild(document.createElement('br'));
    return;
  }
  if (node.tagName === 'A') {
    const a = document.createElement('a');
    a.setAttribute('href', node.getAttribute('href') || '');
    for (const child of node.childNodes) hydrateNode(child, a, emojiIds);
    target.appendChild(a);
    return;
  }
  const mapped = INLINE_TAG_MAP[node.tagName];
  if (mapped) {
    const wrapper = document.createElement(mapped);
    for (const child of node.childNodes) hydrateNode(child, wrapper, emojiIds);
    target.appendChild(wrapper);
    return;
  }
  // Неизвестный тег — разбираем содержимое, сам тег отбрасываем
  for (const child of node.childNodes) hydrateNode(child, target, emojiIds);
}

function hydrateRichEditable(div, html) {
  const emojiIds = [];
  if (!html) return emojiIds;
  const tmp = document.createElement('div');
  tmp.innerHTML = html;
  for (const node of tmp.childNodes) hydrateNode(node, div, emojiIds);
  return emojiIds;
}

// Если картинка эмодзи не загрузилась (битая/просроченная ссылка, сетевая
// ошибка) — вместо уродливой иконки "сломанного изображения" от браузера
// превращаем её обратно в текстовый символ-заглушку (тот же вид, что и до
// резолвинга). emoji-id при этом не теряется — можно будет попробовать
// показать снова при следующей гидратации/резолве.
function attachEmojiImgFallback(img) {
  img.onerror = () => {
    if (!img.isConnected) return;
    const span = document.createElement('span');
    span.className = 'emoji-inline emoji-inline-plain';
    span.contentEditable = 'false';
    span.dataset.emojiId = img.dataset.emojiId;
    span.dataset.emojiChar = img.dataset.emojiChar;
    span.textContent = img.dataset.emojiChar || '🙂';
    img.replaceWith(span);
  };
}

async function resolveEmojiThumbnails(div, ids) {
  const unique = [...new Set(ids.filter(Boolean))];
  if (!unique.length) return;
  const result = await api('/api/wa/emoji_resolve', { ids: unique }).catch(() => null);
  if (!result || !result.ok || !div.isConnected) return;
  for (const span of div.querySelectorAll('.emoji-inline-plain')) {
    const thumbFileId = result.thumbs[span.dataset.emojiId];
    if (!thumbFileId) continue; // эмодзи удалён/пак приватный — так и оставляем символом
    const img = document.createElement('img');
    img.className = 'emoji-inline';
    img.dataset.emojiId = span.dataset.emojiId;
    img.dataset.emojiChar = span.dataset.emojiChar;
    img.src = `/api/wa/emoji_file/${thumbFileId}`;
    img.alt = span.dataset.emojiChar;
    img.contentEditable = 'false';
    attachEmojiImgFallback(img);
    span.replaceWith(img);
  }
}

// Обёртка над createRichEditable для полей, где бот хранит одно HTML-значение
// (заголовок, автор цитаты, ячейка таблицы, пункт списка) — в отличие от
// текстового блока/цитаты/деталей, у которых раздельные content+html.
function richField(initialHtml, placeholder, onChangeHtml, opts = {}) {
  const fakeBlock = { content: '', html: initialHtml || '' };
  return createRichEditable(fakeBlock, placeholder, ({ html }) => onChangeHtml(html), opts);
}

function createRichEditable(block, placeholder, onChange, opts = {}) {
  const multiline = opts.multiline !== false; // по умолчанию многострочный (как раньше)
  const div = document.createElement('div');
  div.className = 'rich-editable' + (multiline ? '' : ' rich-editable-single');
  div.contentEditable = 'true';
  div.dataset.placeholder = placeholder;
  div.setAttribute('translate', 'no');
  if (opts.styleApi) div._styleApi = opts.styleApi; // для контекстного меню (ПКМ/долгое нажатие)

  if (block.html && block.html !== escapeHtml(block.content)) {
    const idsToResolve = hydrateRichEditable(div, block.html);
    if (idsToResolve.length) resolveEmojiThumbnails(div, idsToResolve);
  } else if (block.content) {
    div.textContent = block.content;
  }

  let lastRange = null;
  const rememberRange = () => { lastRange = saveCaretRange(div); };
  div.addEventListener('keyup', rememberRange);
  div.addEventListener('mouseup', rememberRange);
  div.addEventListener('focus', () => { rememberRange(); lastFocusedEditable = div; });
  // Позволяет контекстному меню (ПКМ/долгое нажатие) явно указать точку
  // вставки — обычные focus/mouseup для этого не сработают, т.к. клик по
  // самому попапу происходит уже вне этого div.
  div._setLastRange = (range) => { lastRange = range; };
  div._getLastRange = () => lastRange;

  // Применяет форматирование ТОЛЬКО к выделенному фрагменту (в отличие от
  // block.style/format, которые применяются ко всему блоку целиком).
  // 'none' — снять форматирование с выделения. Работает и с частичным
  // выделением слова, и с выделением, пересекающим границы уже
  // отформатированных фрагментов — оборачивает заново поверх (вложенные
  // теги — это нормальный валидный HTML, Rich Message их прекрасно понимает).
  div._applyInlineStyle = (styleName) => {
    const range = lastRange;
    if (!range || range.collapsed) return false;
    div.focus();
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);

    if (styleName === 'none') {
      unwrapFormattingInRange(range);
    } else {
      const tagName = styleName === 'spoiler' ? 'tg-spoiler' : STYLE_TAG_MAP[styleName];
      wrapRangeWithTag(range, tagName);
    }

    // Выделение остаётся видимым (браузер сам сохраняет его после манипуляций
    // с DOM внутри Range), просто обновляем lastRange под актуальный Range
    const sel2 = window.getSelection();
    if (sel2.rangeCount) lastRange = sel2.getRangeAt(0).cloneRange();
    onChange(serializeRichEditable(div));
    return true;
  };

  div._applyLink = (url) => {
    const range = lastRange;
    if (!range || range.collapsed) return false;
    div.focus();
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    const a = document.createElement('a');
    a.setAttribute('href', url);
    a.appendChild(range.extractContents());
    range.insertNode(a);
    const r = document.createRange();
    r.selectNodeContents(a);
    sel.removeAllRanges();
    sel.addRange(r);
    lastRange = r.cloneRange();
    onChange(serializeRichEditable(div));
    return true;
  };

  div.addEventListener('input', () => {
    rememberRange();
    onChange(serializeRichEditable(div));
  });

  // Enter -> перенос строки как <br> (многострочные поля) или просто "готово"
  // (однострочные — заголовок, автор цитаты, ячейка таблицы, пункт списка).
  // <br> вместо голого текстового узла "\n" — у него ненадёжно позиционируется
  // курсор в contenteditable у большинства браузеров, известная особенность.
  div.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (multiline) {
        insertLineBreakAtCaret(div);
        onChange(serializeRichEditable(div));
      } else {
        div.blur();
      }
      return;
    }
    if (e.key === 'Backspace') {
      const removed = tryDeleteEmojiBeforeCaret(div);
      if (removed) {
        e.preventDefault();
        onChange(serializeRichEditable(div));
      }
    }
  });

  // Вставка из буфера: свою же разметку (текст + кастомные эмодзи, скопированные
  // из другого нашего поля) — переносим как есть, эмодзи не теряются. Всё
  // остальное (форматирование из внешних источников) — только как голый текст.
  div.addEventListener('paste', (e) => {
    e.preventDefault();
    const clipboard = e.clipboardData || window.clipboardData;
    const html = clipboard.getData('text/html');
    if (html && /class="[^"]*emoji-inline/.test(html)) {
      insertRichContentAtCaret(div, html, multiline);
    } else {
      const text = clipboard.getData('text/plain');
      insertTextAtCaret(div, multiline ? text : text.replace(/\r?\n/g, ' '));
    }
    onChange(serializeRichEditable(div));
  });

  div._insertEmoji = (id, char, thumbUrl) => {
    div.focus();
    if (lastRange && div.contains(lastRange.commonAncestorContainer)) {
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(lastRange);
    }
    const { parent, ref } = getCaretInsertionPoint(div);

    const img = document.createElement('img');
    img.className = 'emoji-inline';
    img.dataset.emojiId = id;
    img.dataset.emojiChar = char;
    img.src = thumbUrl;
    img.alt = char;
    img.contentEditable = 'false';
    attachEmojiImgFallback(img);

    // Якорь после картинки — та же история, что и с <br>: курсор "на границе
    // между дочерними узлами" рядом с contenteditable="false" элементом
    // браузер не даёт нормально редактировать/удалять. Текстовый узел с
    // zero-width space — надёжная точка для курсора и для Backspace
    // (см. tryDeleteEmojiBeforeCaret).
    const anchor = document.createTextNode('\u200B');
    parent.insertBefore(img, ref);
    parent.insertBefore(anchor, ref);

    const range = document.createRange();
    range.setStart(anchor, 1);
    range.setEnd(anchor, 1);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    lastRange = range.cloneRange();
    onChange(serializeRichEditable(div));
  };

  return div;
}

// Явно удаляет emoji-inline элемент прямо перед курсором, если он там есть.
// Возвращает true, если что-то удалили (тогда keydown-обработчик должен
// сделать preventDefault — иначе браузер попробует обработать Backspace
// сам и натворит что-то своё непредсказуемое рядом с contenteditable=false).
function tryDeleteEmojiBeforeCaret(div) {
  const sel = window.getSelection();
  if (sel.rangeCount === 0) return false;
  const range = sel.getRangeAt(0);
  if (!range.collapsed) return false;
  const container = range.startContainer;
  const offset = range.startOffset;

  let prevNode = null;
  let anchorToRemove = null;

  if (container.nodeType === Node.TEXT_NODE) {
    if (container.textContent === '\u200B' && offset <= 1) {
      // курсор внутри нашего zero-width-space якоря сразу после эмодзи
      prevNode = container.previousSibling;
      anchorToRemove = container;
    } else if (offset === 0) {
      prevNode = container.previousSibling;
    } else {
      return false; // обычный символ внутри текста — пусть браузер удаляет сам
    }
  } else {
    prevNode = container.childNodes[offset - 1] || null;
  }

  if (prevNode && prevNode.nodeType === Node.ELEMENT_NODE && prevNode.classList.contains('emoji-inline')) {
    prevNode.remove();
    if (anchorToRemove) anchorToRemove.remove();
    return true;
  }
  return false;
}

// Восстанавливает текст+кастомные эмодзи из HTML, скопированного из другого
// нашего же rich-editable поля (см. paste-обработчик в createRichEditable) —
// без этого при копировании между полями (ячейки таблицы, пункты списка и
// т.п.) эмодзи терялись бы, оставался только текст.
function insertRichContentAtCaret(div, html, multiline = true) {
  const tmp = document.createElement('div');
  tmp.innerHTML = html;
  const nodesToInsert = [];

  function walk(node) {
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) {
        if (child.textContent) nodesToInsert.push(document.createTextNode(child.textContent));
      } else if (child.nodeType === Node.ELEMENT_NODE) {
        if (child.classList?.contains('emoji-inline') && child.dataset.emojiId) {
          const isPlain = child.classList.contains('emoji-inline-plain');
          let node2;
          if (isPlain || !child.getAttribute('src')) {
            node2 = document.createElement('span');
            node2.className = 'emoji-inline emoji-inline-plain';
            node2.contentEditable = 'false';
            node2.textContent = child.dataset.emojiChar || '🙂';
          } else {
            node2 = document.createElement('img');
            node2.className = 'emoji-inline';
            node2.src = child.getAttribute('src');
            node2.alt = child.dataset.emojiChar || '🙂';
            node2.contentEditable = 'false';
            attachEmojiImgFallback(node2);
          }
          node2.dataset.emojiId = child.dataset.emojiId;
          node2.dataset.emojiChar = child.dataset.emojiChar || '🙂';
          nodesToInsert.push(node2);
        } else if (child.tagName === 'BR') {
          if (multiline) nodesToInsert.push(document.createElement('br'));
          else nodesToInsert.push(document.createTextNode(' '));
        } else {
          walk(child); // достаём текст/эмодзи из вложенных тегов, сам тег отбрасываем
        }
      }
    }
  }
  walk(tmp);
  if (!nodesToInsert.length) return;

  const { parent, ref } = getCaretInsertionPoint(div);
  let lastNode = null;
  for (const node of nodesToInsert) {
    parent.insertBefore(node, ref);
    lastNode = node;
  }

  const sel = window.getSelection();
  const range = document.createRange();
  if (lastNode.nodeType === Node.ELEMENT_NODE) {
    // после элемента (эмодзи/br) — якорь-текстовый узел, см. пояснение в _insertEmoji
    const anchor = document.createTextNode('\u200B');
    parent.insertBefore(anchor, ref);
    range.setStart(anchor, 1);
    range.setEnd(anchor, 1);
  } else {
    range.setStart(lastNode, lastNode.length);
    range.setEnd(lastNode, lastNode.length);
  }
  sel.removeAllRanges();
  sel.addRange(range);

  const idsToResolve = nodesToInsert
    .filter(n => n.classList?.contains('emoji-inline-plain'))
    .map(n => n.dataset.emojiId);
  if (idsToResolve.length) resolveEmojiThumbnails(div, idsToResolve);
}

function insertTextAtCaret(div, text) {
  const { parent, ref } = getCaretInsertionPoint(div);
  const textNode = document.createTextNode(text);
  parent.insertBefore(textNode, ref);
  const range = document.createRange();
  range.setStart(textNode, textNode.length);
  range.setEnd(textNode, textNode.length);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
}

// Вычисляет однозначную точку вставки (parent + referenceNode) из текущего
// схлопнутого каретки. ВАЖНО: используем это вместо повторных вызовов
// range.insertNode() — второй такой вызов на том же range ведёт себя не так,
// как ожидаешь (может расщепить/сдвинуть то, что вставил первый вызов).
// insertBefore(node, referenceNode) с явным referenceNode — однозначен
// независимо от того, сколько раз его вызвать подряд.
function getCaretInsertionPoint(div) {
  const sel = window.getSelection();
  let range;
  if (sel.rangeCount > 0 && div.contains(sel.getRangeAt(0).commonAncestorContainer)) {
    range = sel.getRangeAt(0);
  } else {
    range = document.createRange();
    range.selectNodeContents(div);
    range.collapse(false);
  }
  if (!range.collapsed) range.deleteContents();

  const container = range.startContainer;
  const offset = range.startOffset;

  if (container.nodeType === Node.TEXT_NODE) {
    if (offset === 0) {
      return { parent: container.parentNode, ref: container };
    }
    if (offset >= container.length) {
      return { parent: container.parentNode, ref: container.nextSibling };
    }
    const secondHalf = container.splitText(offset);
    return { parent: container.parentNode, ref: secondHalf };
  }
  return { parent: container, ref: container.childNodes[offset] || null };
}

function insertLineBreakAtCaret(div) {
  const { parent, ref } = getCaretInsertionPoint(div);
  const br = document.createElement('br');
  // Якорь для курсора сразу после <br>. ВАЖНО: не пустая строка — Chromium
  // умеет незаметно подчищать пустые текстовые узлы при последующем вводе,
  // и курсор "теряется" (следующий ввод улетает не туда). Zero-width space
  // (\u200B) браузер не трогает, а из финального content/html он вырезается
  // при сериализации — пользователь его никогда не видит.
  const anchor = document.createTextNode('\u200B');
  parent.insertBefore(br, ref);
  parent.insertBefore(anchor, ref);
  const range = document.createRange();
  range.setStart(anchor, 1);
  range.setEnd(anchor, 1);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
}

// ── Импорт пака кастомных эмодзи ───────────────────────────────────────────

let activeEmojiTarget = null; // div._insertEmoji активного редактора
let kbHeight = 0;                // последняя замеченная высота клавиатуры
let packTimer = null;

function trackKeyboardHeight() {
  const vv = window.visualViewport;
  if (!vv) return;
  const update = () => {
    const h = Math.round(window.innerHeight - vv.height - vv.offsetTop);
    if (h > 120) {
      kbHeight = h;
      document.documentElement.style.setProperty('--kb-h', h + 'px');
    }
  };
  vv.addEventListener('resize', update);
  update();
}

function isEmojiPanelOpen() {
  return !document.getElementById('emojiPanel').classList.contains('hidden');
}

// Держим фокус в тексте, но без системной клавиатуры: панель эмодзи занимает её место
function suppressKeyboard(div) {
  div.setAttribute('inputmode', 'none');
  if (document.activeElement === div) { div.blur(); div.focus(); } else { div.focus(); }
}

function openEmojiPanel(targetDiv) {
  activeEmojiTarget = targetDiv;
  const panel = document.getElementById('emojiPanel');
  panel.style.height = Math.max(260, kbHeight || 300) + 'px';
  panel.classList.remove('hidden');
  document.getElementById('btnEmoji').classList.add('active');
  suppressKeyboard(targetDiv);
  if (!document.getElementById('emojiPackInput').value.trim()) showRecentEmojis();
  requestAnimationFrame(() => targetDiv.scrollIntoView({ block: 'center', behavior: 'smooth' }));
}
// старое имя (его зовёт контекстное меню)
const openEmojiPackSheet = openEmojiPanel;

function closeEmojiPanel() {
  document.getElementById('emojiPanel').classList.add('hidden');
  document.getElementById('btnEmoji').classList.remove('active');
  document.querySelectorAll('.rich-editable[inputmode]').forEach(d => d.removeAttribute('inputmode'));
  const t = activeEmojiTarget;
  if (t && document.body.contains(t)) { t.blur(); t.focus(); } // вернуть клавиатуру
}

function insertFromPanel(item) {
  const t = (activeEmojiTarget && document.body.contains(activeEmojiTarget)) ? activeEmojiTarget : currentEditable();
  if (!t) return;
  t._insertEmoji(item.id, item.emoji, item.thumbUrl);
  rememberRecentEmoji(item.id, item.emoji, item.thumbUrl);
  haptic('light');
}

function renderEmojiGrid(items) {
  const grid = document.getElementById('emojiPackGrid');
  grid.innerHTML = '';
  for (const item of items) {
    const btn = el(`<button class="emoji-pack-item"><img src="${item.thumbUrl}" loading="lazy" /></button>`);
    btn.onmousedown = (e) => e.preventDefault(); // не сбивать фокус/позицию курсора
    btn.onclick = () => insertFromPanel(item);
    grid.appendChild(btn);
  }
}

function showRecentEmojis() {
  const status = document.getElementById('emojiPackStatus');
  status.textContent = recentEmojis.length ? 'Недавние' : 'Вставь ссылку на пак кастомных эмодзи — они появятся здесь';
  renderEmojiGrid(recentEmojis);
}

async function loadEmojiPack() {
  const link = document.getElementById('emojiPackInput').value.trim();
  const status = document.getElementById('emojiPackStatus');
  if (!link) { showRecentEmojis(); return; }
  status.textContent = 'Загружаю…';
  const result = await api('/api/wa/emoji_pack', { pack: link });
  if (document.getElementById('emojiPackInput').value.trim() !== link) return; // ввод уже изменился
  if (!result.ok) {
    status.textContent = result.error === 'not_an_emoji_pack'
      ? 'Это не пак кастомных эмодзи (обычные стикеры не подходят)'
      : 'Не удалось загрузить пак — проверь ссылку';
    renderEmojiGrid([]);
    return;
  }
  status.textContent = `${result.title || 'Пак'} · ${result.items.length}`;
  renderEmojiGrid(result.items.map(it => ({
    id: it.id, emoji: it.emoji, thumbUrl: `/api/wa/emoji_file/${it.thumb_file_id}`,
  })));
}

// ── Недавно загруженные кастомные эмодзи ────────────────────────────────
// Показываются в контекстном меню (ПКМ/долгое нажатие) для быстрой вставки,
// не открывая заново поиск пака.

const RECENT_EMOJI_LIMIT = 60;
let recentEmojis = [];
try {
  recentEmojis = JSON.parse(localStorage.getItem('richpost_recent_emojis') || '[]');
} catch (_) { recentEmojis = []; }

function rememberRecentEmoji(id, emoji, thumbUrl) {
  recentEmojis = recentEmojis.filter(e => e.id !== id);
  recentEmojis.unshift({ id, emoji, thumbUrl });
  if (recentEmojis.length > RECENT_EMOJI_LIMIT) recentEmojis.length = RECENT_EMOJI_LIMIT;
  localStorage.setItem('richpost_recent_emojis', JSON.stringify(recentEmojis));
}

function wireChips(container, role, current, onChange) {
  const chips = container.querySelectorAll(`[data-role="${role}"] .chip, .chip-select .chip`);
  const scope = container.querySelector(`[data-role="${role}"]`) || container;
  scope.querySelectorAll('.chip').forEach(chip => {
    if (chip.dataset.v === current) chip.classList.add('active');
    chip.onclick = () => {
      scope.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      onChange(chip.dataset.v);
    };
  });
}

function escapeHtml(s) { return (s || '').replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c])); }
function escapeAttr(s) { return (s || '').replace(/"/g, '&quot;'); }

// ── Отправка ─────────────────────────────────────────────────────────────

function openSendSheet() {
  if (blocks.length === 0) {
    showToast('Пост пока пуст — добавь хотя бы один блок');
    return;
  }
  document.getElementById('channelInputWrap').classList.add('hidden');
  document.getElementById('sendOverlay').classList.remove('hidden');
}

async function doSend(target, channel) {
  haptic('light');
  showToast('Отправляю...');
  const result = await api('/api/wa/send', { blocks, target, channel });
  if (result.ok) {
    haptic('success');
    showToast('Пост отправлен ✅');
    closeSheet('sendOverlay');
    blocks = [];
    undoStack = [];
    document.getElementById('btnUndo').disabled = true;
    renderAll();
  } else {
    haptic('error');
    const messages = {
      not_subscribed: 'Нужно подписаться на канал — открой бота в Telegram',
      not_channel_admin: 'Ты или бот не администратор этого канала',
      channel_required: 'Укажи канал',
      empty_post: 'Пост пуст',
    };
    showToast(messages[result.error] || 'Ошибка, уже отправлена разработчику. Приступаем к фиксу, это займёт от 10 минут');
  }
}

// ── История ──────────────────────────────────────────────────────────────

async function openHistory() {
  document.getElementById('historyOverlay').classList.remove('hidden');
  const listEl = document.getElementById('historyList');
  listEl.innerHTML = '<div class="history-empty">Загрузка...</div>';
  const result = await api('/api/wa/history/list', {});
  if (!result.ok) { listEl.innerHTML = '<div class="history-empty">Не удалось загрузить</div>'; return; }
  if (!result.items.length) {
    listEl.innerHTML = `<div class="history-empty">Пока пусто — здесь появятся последние ${result.history_limit} отправленных постов</div>`;
    return;
  }
  listEl.innerHTML = '';
  for (const item of result.items) {
    const date = new Date(item.created_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    const row = el(`<div class="history-item">
      <div class="history-item-info">
        <div class="history-item-date">${item.pinned ? '📌 ' : ''}${date}</div>
        <div class="history-item-sub">${item.blocks && item.blocks.length ? item.blocks.length + ' блоков' : 'готовый HTML'}</div>
      </div>
      <div class="history-item-actions">
        ${item.blocks && item.blocks.length ? `<button class="block-mini-btn" data-act="load">↩</button>` : ''}
        <button class="block-mini-btn" data-act="pin">${ICONS.pin}</button>
        <button class="block-mini-btn danger" data-act="del">${ICONS.trash}</button>
      </div>
    </div>`);
    const loadBtn = row.querySelector('[data-act="load"]');
    if (loadBtn) loadBtn.onclick = () => {
      snapshotForUndo();
      blocks = JSON.parse(JSON.stringify(item.blocks));
      renderAll();
      scheduleSave();
      closeSheet('historyOverlay');
      showToast('Пост загружен в редактор');
    };
    row.querySelector('[data-act="pin"]').onclick = async () => {
      const r = await api('/api/wa/history/action', { id: item.id, action: item.pinned ? 'unpin' : 'pin' });
      if (r.ok) openHistory();
      else showToast(r.error === 'pin_limit_reached' ? `Максимум ${result.pin_limit} закреплённых` : 'Ошибка');
    };
    row.querySelector('[data-act="del"]').onclick = async () => {
      await api('/api/wa/history/action', { id: item.id, action: 'delete' });
      openHistory();
    };
    listEl.appendChild(row);
  }
}

// ── Инициализация ───────────────────────────────────────────────────────

async function init() {
  renderAll();
  enableAllSheetDrags();
  enableContextMenu();
  trackKeyboardHeight();

  // Кнопки панели не должны отбирать фокус у текста (иначе пропадёт выделение/курсор)
  document.querySelectorAll('.tg-btn, .round-btn, .send-btn, .ep-close').forEach(b => {
    b.addEventListener('mousedown', e => e.preventDefault());
  });

  document.getElementById('btnUndo').onclick = undo;
  document.getElementById('btnRedo').onclick = redo;
  document.getElementById('btnAa').onclick = openBlockTypeSheet;
  document.getElementById('btnBold').onclick = toggleBoldOnSelection;
  document.getElementById('btnList').onclick = () => addBlock('list');
  document.getElementById('btnTable').onclick = () => addBlock('table');
  document.getElementById('btnLink').onclick = openLinkSheet;
  document.getElementById('btnPhoto').onclick = () => addBlock('photo');
  document.getElementById('btnFormula').onclick = () => addBlock('formula');
  document.getElementById('btnEmoji').onclick = toggleEmojiPanel;
  document.getElementById('btnCloseEmoji').onclick = closeEmojiPanel;
  document.getElementById('btnApplyLink').onclick = applyLink;
  document.getElementById('linkInput').addEventListener('keydown', e => { if (e.key === 'Enter') applyLink(); });
  document.getElementById('btnHistory').onclick = openHistory;
  document.getElementById('btnSend').onclick = openSendSheet;
  document.getElementById('btnClear').onclick = () => {
    if (blocks.length <= 1 && !JSON.stringify(blocks).match(/"(content|html|text|url)":"[^"]/)) return;
    if (confirm('Очистить весь пост?')) {
      snapshotForUndo();
      blocks = [];
      renderAll();
      scheduleSave();
    }
  };

  // Ссылка на пак: грузим сами при вставке/вводе, без отдельной кнопки
  const packInput = document.getElementById('emojiPackInput');
  packInput.addEventListener('input', () => {
    clearTimeout(packTimer);
    packTimer = setTimeout(loadEmojiPack, 400);
  });
  packInput.addEventListener('keydown', e => { if (e.key === 'Enter') { clearTimeout(packTimer); loadEmojiPack(); packInput.blur(); } });

  // Фокус в другое поле при открытой панели — вставляем эмодзи туда, клавиатуру не показываем
  document.addEventListener('focusin', (e) => {
    const t = e.target;
    if (isEmojiPanelOpen() && t.classList?.contains('rich-editable')) {
      activeEmojiTarget = t;
      t.setAttribute('inputmode', 'none');
    }
  });

  // Тап по пустому месту под текстом — продолжить писать в конце
  document.getElementById('blockList').addEventListener('click', (e) => {
    if (e.target.id !== 'blockList') return;
    const last = blocks[blocks.length - 1];
    if (last && last.type === 'text') { lastEditable()?.focus(); }
    else { addBlock('text'); requestAnimationFrame(() => lastEditable()?.focus()); }
  });

  document.querySelectorAll('.sheet-overlay').forEach(overlay => {
    overlay.addEventListener('click', e => { if (e.target === overlay) overlay.classList.add('hidden'); });
  });

  document.querySelectorAll('.send-option').forEach(btn => {
    btn.onclick = () => {
      const target = btn.dataset.target;
      if (target === 'dm') {
        doSend('dm', null);
      } else {
        document.getElementById('channelInputWrap').classList.remove('hidden');
      }
    };
  });
  document.getElementById('btnSendChannel').onclick = () => {
    const channel = document.getElementById('channelInput').value.trim();
    if (!channel) { showToast('Укажи канал'); return; }
    doSend('channel', channel);
  };

  if (initDataRaw) {
    const result = await api('/api/wa/draft/get', {});
    if (result.ok && result.blocks?.length) {
      blocks = result.blocks;
      renderAll();
    }
  } else {
    showToast('Открой редактор через кнопку в боте — вне Telegram он не авторизуется');
  }
}

init();
