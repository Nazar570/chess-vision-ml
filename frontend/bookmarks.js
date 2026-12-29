'use strict';

const BOOKMARK_KEY = 'chessBookBookmarks.v1';
const BOOK_PAGE_KEY = 'chessReaderPage';
const bookmarkUi = (id) => document.getElementById(id);
let bookmarkStudyId = '';
let bookmarks = [];
let renameBookmarkId = null;

function getBookmarkStudyId(data) {
  if (/^pdf:[a-f0-9]{64}$/.test(data.source_id)) return data.source_id;
  const text = JSON.stringify(data.games || [], (_, value) => {
    if (!value || Array.isArray(value) || typeof value !== 'object') return value;
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, value[key]]));
  });
  let first = 0x811c9dc5;
  let second = 0x9e3779b9;
  for (let i = 0; i < text.length; i++) {
    first = Math.imul(first ^ text.charCodeAt(i), 0x01000193);
    second = Math.imul(second, 31) + text.charCodeAt(i) | 0;
  }
  return 'json:' + [text.length, first >>> 0, second >>> 0].map((n) => n.toString(16)).join('-');
}

function gameSourceKey(g) {
  return [g.kind, g.title, g.subtitle, g.start_page, g.start_fen];
}

function moveSourceKey(node) {
  return node.is_null ? '--' : node.uci || node.san;
}

function sourcePath(path) {
  return path.slice(1).map((node, i) => {
    const move = moveSourceKey(node);
    const siblings = (path[i].children || []).filter((id) => nodeById[id] && moveSourceKey(nodeById[id]) === move);
    return [move, siblings.indexOf(node.id)];
  });
}

function diagramSourceKey(seg) {
  return [seg.page, seg.index, seg.role];
}

function shortExcerpt(text) {
  const clean = String(text || '').replace(/\s+/g, ' ').trim();
  return clean.length <= 280 ? clean : clean.slice(0, 277).trimEnd() + '…';
}

function visibleBookPosition() {
  const current = nodeById[currentId];
  if (!game || !current || bookmarkUi('studyArea').classList.contains('hidden')) return null;
  const fen = bookFen();
  const path = looseFen ? [] : pathTo(currentId);
  const diagram = game.content?.[selectedDiagram];
  const activeColor = bookTurn();
  const move = !looseFen && current.parent !== null ? moveText(current, true) : '';
  const page = diagram?.page ?? (!looseFen ? current.page || game.start_page : game.start_page);
  const diagramNumber = diagram?.index ?? (game.kind === 'position' ? current.diagrams?.[0]?.index : null);
  const diagramLabel = diagramNumber != null ? `${t('Diagram')} ${diagramNumber}`
    : looseFen || diagram || game.kind === 'position' ? t('Diagram') : '';
  const sourceTitle = game.title ? chapterTitle(game) : studyFileName || t('Pozycja z książki');
  const nearDiagram = diagram
    ? game.content.slice(Math.max(0, selectedDiagram - 1), selectedDiagram + 3)
      .filter((seg) => seg.type === 'text').map((seg) => seg.text).join(' ')
    : '';
  const anchorComment = nodeById[current.anchor]?.comment;
  const comment = shortExcerpt(looseFen ? nearDiagram
    : current.comment || current.lead_in || anchorComment || nearDiagram
      || (game.kind === 'position' ? game.content?.find((seg) => seg.type === 'text')?.text : ''));
  const key = gameSourceKey(game);
  const gameOccurrence = games.slice(0, gameIndex)
    .filter((candidate) => JSON.stringify(gameSourceKey(candidate)) === JSON.stringify(key)).length;
  const diagramKey = diagram ? diagramSourceKey(diagram) : null;
  const diagramOccurrence = diagram ? game.content.slice(0, selectedDiagram)
    .filter((seg) => seg.type === 'diagram'
      && JSON.stringify(diagramSourceKey(seg)) === JSON.stringify(diagramKey)).length : 0;
  const playablePath = activeColor && path.length > 1 && path.length <= 2049
    && path.slice(1).every((node) => !node.is_null && node.uci);
  return {
    sourceId: bookmarkStudyId, libraryId: activeLibraryId, view: { profile, tab: activeTab },
    anchor: {
      game: key, gameOccurrence, path: sourcePath(path),
      diagram: diagramKey, diagramOccurrence, loose: Boolean(looseFen),
    },
    fen, activeColor, sourceTitle, fileName: studyFileName, page, move, diagramLabel, comment,
    history: playablePath ? { root: path[0].fen, moves: path.slice(1).map((node) => node.uci) } : null,
    name: `${sourceTitle} · ${diagramLabel || move || t('Pozycja początkowa')}`.slice(0, 160),
  };
}

function openBookmarkInBook(saved) {
  if (saved.sourceId !== bookmarkStudyId || bookmarkUi('studyArea').classList.contains('hidden')) return false;
  const anchor = saved.anchor;
  const matches = games.map((g, index) => ({ g, index }))
    .filter(({ g }) => JSON.stringify(gameSourceKey(g)) === JSON.stringify(anchor.game));
  const match = matches[anchor.gameOccurrence];
  if (!match) return false;
  const { g, index } = match;
  const nodes = indexGame(g);
  let node = nodes[g.root];
  for (const [move, occurrence] of anchor.path) {
    const children = (node?.children || []).map((id) => nodes[id])
      .filter((child) => child && moveSourceKey(child) === move);
    node = children[occurrence];
  }
  let diagram = null;
  let diagramIndex = null;
  if (anchor.diagram) {
    const diagrams = (g.content || []).map((seg, i) => ({ seg, i }))
      .filter(({ seg }) => seg.type === 'diagram'
        && JSON.stringify(diagramSourceKey(seg)) === JSON.stringify(anchor.diagram));
    const hit = diagrams[anchor.diagramOccurrence];
    if (!hit) return false;
    diagram = hit.seg;
    diagramIndex = hit.i;
  }
  if (anchor.loose) {
    if (!diagram || diagram.node != null || diagram.fen !== saved.fen) return false;
  } else if (!node || node.fen !== saved.fen || (diagram && diagram.node !== node.id)) {
    return false;
  }

  selectGame(index);
  const tab = saved.view?.tab || (diagram ? 'book' : activeTab);
  const page = diagram?.page || node?.page;
  if (tab === 'pages' && bookPages.has(page)) selectBookPage(page);
  else showTab(tab);
  if (saved.view?.profile && !document.getElementById('profileControl').hidden) chooseProfile(saved.view.profile);
  if (anchor.loose) showDiagram(diagram.fen, diagramIndex);
  else goTo(node.id, diagramIndex);
  return true;
}

let bookDatabase;
function bookStorage(mode, operation) {
  if (!bookDatabase) {
    bookDatabase = new Promise((resolve, reject) => {
      const open = indexedDB.open('chessReaderBooks', 1);
      open.onupgradeneeded = () => open.result.createObjectStore('books');
      open.onerror = () => reject(open.error);
      open.onblocked = () => reject(new Error(t('Baza książek jest zajęta.')));
      open.onsuccess = () => {
        const db = open.result;
        db.onversionchange = () => {
          db.close();
          bookDatabase = null;
        };
        resolve(db);
      };
    }).catch(error => {
      bookDatabase = null;
      throw error;
    });
  }
  return bookDatabase.then(db => new Promise((resolve, reject) => {
    const tx = db.transaction('books', mode);
    let requestError;
    tx.onerror = (event) => { requestError = event.target.error; };
    tx.onabort = () => reject(tx.error || requestError);
    try {
      const request = operation(tx.objectStore('books'));
      tx.oncomplete = () => resolve(request.result);
    } catch (error) {
      tx.abort();
      reject(error);
    }
  }));
}

function cachedBook(sourceId, data, keepExisting = false) {
  return bookStorage(data ? 'readwrite' : 'readonly', (store) => {
    if (data && !keepExisting) return store.put(data, sourceId);
    const request = store.get(sourceId);
    if (data) request.onsuccess = () => {
      if (!request.result) store.put(data, sourceId);
    };
    return request;
  });
}

function rememberBookIfSaved() {
  if (!study || !bookmarks.some(entry => entry.sourceId === bookmarkStudyId)) return;
  if (!window.indexedDB) return;
  const sourceId = bookmarkStudyId;
  const saved = { study, fileName: studyFileName, pdf: pdfFile, profiles, job: commentaryJob, backend: BACKEND_BASE };
  cachedBook(sourceId, saved, !saved.pdf && !saved.job && !Object.keys(saved.profiles).length).catch(() => {
    if (sourceId === bookmarkStudyId) {
      bookmarkStatus(t('Zakładka zawiera pozycję. Aby odzyskać tekst, wczytaj tę samą książkę.'), true);
    }
  });
}

function rememberRecentBook(libraryId = null) {
  if (!study || !window.indexedDB) return;
  if (libraryId) {
    bookStorage('readwrite', (store) => {
      const request = store.getKey(libraryBookKey(libraryId));
      request.onsuccess = () => {
        if (request.result) store.put({ libraryId }, 'recent');
      };
      return request;
    }).catch(() => {});
  } else {
    cachedBook('recent', { study, fileName: studyFileName, pdf: pdfFile }).catch(() => {});
  }
}

function lastReadPage(data) {
  try {
    const savedPage = localStorage.getItem(`${BOOK_PAGE_KEY}:${getBookmarkStudyId(data)}`);
    if (savedPage !== null) return Number(savedPage);
    const [sourceId, number] = JSON.parse(localStorage.getItem(BOOK_PAGE_KEY)) || [];
    if (data.source_id === sourceId) return number;
  } catch (_) {}
  return null;
}

function rememberBookPage() {
  try { localStorage.setItem(`${BOOK_PAGE_KEY}:${bookmarkStudyId}`, String(bookPage)); } catch {}
}

async function restoreRecentBook() {
  if (!window.indexedDB) return;
  try {
    const recent = await cachedBook('recent');
    const saved = recent?.libraryId ? await libraryBook(recent.libraryId) : recent;
    if (saved?.study && !study && !importController && !openingBookmark) {
      openCachedBook(saved, lastReadPage(saved.study));
    }
  } catch {}
}

let openingBookmark = 0;
async function visitBookmark(entry, invoker, action) {
  const opening = ++openingBookmark;
  if (game) {
    resetReaderMoves();
    renderReaderBoard();
  }
  let inBook = openBookmarkInBook(entry);
  if (!inBook && window.indexedDB) {
    let saved;
    try {
      const id = entry.libraryId || (/^pdf:/.test(entry.sourceId) ? entry.sourceId : null);
      saved = (id && await libraryBook(id)) || await cachedBook(entry.sourceId);
      if (saved?.study) assertStudy(saved.study);
    } catch { saved = null; }
    if (opening !== openingBookmark) return;
    if (saved?.study) {
      importController?.abort();
      document.getElementById('loadingStatus').classList.add('hidden');
      openCachedBook(saved);
      rememberRecentBook(activeLibraryId);
      inBook = openBookmarkInBook(entry);
    }
  }
  bookmarkUi('bookmarksDetails').open = false;
  if (action === 'practice') {
    const line = [];
    if (inBook && !looseFen) {
      for (let id = continuationId(nodeById[currentId]); id !== null; id = continuationId(nodeById[id])) {
        line.push(nodeById[id]);
      }
    }
    window.openSavedPosition(entry, invoker, { inBook, line });
  } else if (action === 'play' || !inBook) {
    window.openSavedPosition(entry, invoker, { play: action === 'play', inBook });
  } else bookmarkUi('moveLabel').focus();
}

function bookmarkContext(source) {
  return [
    source.fileName, source.page ? t('s. {page}', { page: source.page }) : '', source.diagramLabel, source.move,
    !source.activeColor ? t('Strona na ruchu nieustalona') : '',
  ].filter(Boolean).join(' · ');
}

function readBookmarks() {
  const stored = JSON.parse(localStorage.getItem(BOOKMARK_KEY) || '[]');
  if (!Array.isArray(stored) || stored.some((entry) => !entry?.id || !entry?.anchor
    || typeof entry.fen !== 'string' || typeof entry.name !== 'string')) {
    throw new Error(t('Dane zakładek są uszkodzone.'));
  }
  return stored;
}

function bookmarkStatus(message, error = false) {
  const status = bookmarkUi('bookmarkStatus');
  status.textContent = message;
  status.classList.toggle('is-error', error);
}

function refreshBookmarks() {
  try {
    bookmarks = readBookmarks();
  } catch (_) {
    bookmarkStatus(t('Nie można odczytać zakładek z pamięci przeglądarki.'), true);
  }
  renderBookmarks();
}

function changeBookmarks(change, message) {
  try {
    const next = change(readBookmarks());
    localStorage.setItem(BOOKMARK_KEY, JSON.stringify(next));
    bookmarks = next;
    renderBookmarks();
    bookmarkStatus(message);
    return true;
  } catch (_) {
    bookmarkStatus(t('Nie można zapisać zakładek. Sprawdź dostęp i wolne miejsce w pamięci przeglądarki.'), true);
    return false;
  }
}

function samePlace(a, b) {
  return a.sourceId === b.sourceId && a.fen === b.fen
    && JSON.stringify(a.anchor) === JSON.stringify(b.anchor);
}

function updateBookmarkButton() {
  const button = bookmarkUi('saveBookmark');
  const current = visibleBookPosition();
  const saved = current && bookmarks.some((entry) => samePlace(entry, current));
  button.textContent = t(saved ? '✓ Zakładka zapisana' : 'Dodaj zakładkę');
  button.disabled = !current || saved;
  button.classList.toggle('is-saved', Boolean(saved));
}

function bookmarkButton(label, action) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'study-button';
  button.textContent = label;
  button.addEventListener('click', action);
  return button;
}

function bookmarkArticle(entry) {
  const row = document.createElement('li');
  row.className = 'bookmark-row';
  const description = document.createElement('div');
  const name = document.createElement('strong');
  name.textContent = entry.name;
  const context = document.createElement('p');
  context.textContent = bookmarkContext(entry);
  description.append(name, context);
  const actions = document.createElement('div');
  actions.className = 'study-actions';

  const open = bookmarkButton(t('Otwórz'), () => visitBookmark(entry, open, 'open'));
  const play = bookmarkButton(t('Zagraj z tej pozycji'), () => visitBookmark(entry, play, 'play'));
  const practice = bookmarkButton(t('Przećwicz'), () => visitBookmark(entry, practice, 'practice'));
  const rename = bookmarkButton(t('Zmień nazwę'), () => {
    renameBookmarkId = entry.id;
    renderBookmarks();
    bookmarkUi('bookmarkName').focus();
    bookmarkUi('bookmarkName').select();
  });
  rename.dataset.bookmarkRename = entry.id;
  actions.append(open, play, practice, rename, bookmarkButton(t('Usuń'), () => {
    if (!window.confirm(t('Usunąć zakładkę „{name}”?', { name: entry.name }))) return;
    if (changeBookmarks((list) => list.filter((item) => item.id !== entry.id), t('Zakładka usunięta.'))) {
      bookmarkUi('bookmarksDetails').querySelector('summary').focus();
    }
  }));
  row.append(description, actions);
  if (renameBookmarkId === entry.id) row.append(bookmarkRenameForm(entry));
  return row;
}

function bookmarkRenameForm(entry) {
  const form = document.createElement('form');
  form.className = 'study-actions bookmark-rename';
  const input = document.createElement('input');
  input.id = 'bookmarkName';
  input.setAttribute('aria-label', t('Nazwa zakładki'));
  input.required = true;
  input.maxLength = 160;
  input.value = entry.name;
  const save = document.createElement('button');
  save.className = 'study-button study-primary';
  save.textContent = t('Zapisz nazwę');
  const closeForm = () => {
    renameBookmarkId = null;
    renderBookmarks();
    [...bookmarkUi('bookmarkList').querySelectorAll('[data-bookmark-rename]')]
      .find((button) => button.dataset.bookmarkRename === entry.id)?.focus();
  };
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const name = input.value.trim();
    if (!name) { input.focus(); return; }
    if (changeBookmarks((list) => list.map((item) => item.id === entry.id ? { ...item, name } : item),
      t('Nazwa zakładki zapisana.'))) closeForm();
    else input.focus();
  });
  form.append(input, save, bookmarkButton(t('Anuluj'), closeForm));
  return form;
}

function renderBookmarks() {
  bookmarkUi('bookmarkCount').textContent = String(bookmarks.length);
  bookmarkUi('bookmarkEmpty').hidden = bookmarks.length > 0;
  bookmarkUi('bookmarkList').replaceChildren(...bookmarks.map(bookmarkArticle));
  updateBookmarkButton();
}

bookmarkUi('saveBookmark').addEventListener('click', () => {
  const current = visibleBookPosition();
  if (!current) return;
  const id = [...crypto.getRandomValues(new Uint32Array(4))].map((part) => part.toString(16)).join('-');
  if (changeBookmarks((list) => list.some((other) => samePlace(other, current))
    ? list : [{ ...current, id }, ...list], t('Zakładka zapisana.'))) {
    rememberBookIfSaved();
    bookmarkUi('playBook').focus({ preventScroll: true });
  }
});
window.addEventListener('storage', (event) => {
  if (event.key === BOOKMARK_KEY || event.key === null) refreshBookmarks();
});
document.addEventListener('readerlanguage', renderBookmarks);
refreshBookmarks();
