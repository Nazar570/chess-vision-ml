'use strict';

const libraryUi = (id) => document.getElementById(id);
const libraryIndexPrefix = 'library-index:';
const libraryBookKey = (id) => `library-book:${id}`;
const libraryJobs = new Map();
let libraryEntries = [];
let libraryRefresh = 0;
let duplicateBookId = null;

async function libraryFileId(file, isPdf) {
  const bytes = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  const hex = Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${isPdf ? 'pdf' : 'json'}:${hex}`;
}

function libraryEntry(id) {
  return cachedBook(libraryIndexPrefix + id);
}

function libraryBook(id) {
  return cachedBook(libraryBookKey(id));
}

function addLibraryBook(id, saved) {
  const { study: data, fileName } = saved;
  return bookStorage('readwrite', (store) => {
    const request = store.add({ id, title: data.title || fileName, fileName }, libraryIndexPrefix + id);
    store.add({ ...saved, libraryId: id }, libraryBookKey(id));
    return request;
  });
}

function saveLibraryCommentary(id, job, available, pending) {
  return bookStorage('readwrite', (store) => {
    const key = libraryBookKey(id);
    const request = store.get(key);
    request.onsuccess = () => {
      const saved = request.result;
      if (saved?.job === job) {
        store.put({ ...saved, profiles: available, job: pending ? job : null }, key);
      }
    };
    return request;
  });
}

function watchLibraryCommentary(saved) {
  const { libraryId: id, job, backend } = saved;
  if (libraryJobs.has(job)) return;
  const run = pollCommentary(job, backend, saved.profiles, async (available, pending, retryOnOpen) => {
    try {
      if (!retryOnOpen) await saveLibraryCommentary(id, job, available, pending);
    } catch (error) {
      libraryStatus(error?.name === 'QuotaExceededError'
        ? 'Brak miejsca w pamięci przeglądarki. Nie zapisano skrótu komentarza.'
        : 'Nie udało się zapisać skrótu komentarza w bibliotece.', true);
    }
    if (commentaryJob === job) receiveCommentary(available, pending);
  });
  libraryJobs.set(job, run);
  run.finally(() => libraryJobs.delete(job));
}

function libraryStatus(message, error = false) {
  const status = libraryUi('libraryStatus');
  status.textContent = t(message);
  status.classList.toggle('is-error', error);
}

function showLibrarySaveError(error) {
  libraryStatus(error?.name === 'QuotaExceededError'
    ? 'Brak miejsca w pamięci przeglądarki. Nie zapisano książki w bibliotece.'
    : 'Nie udało się zapisać książki w bibliotece. Sprawdź dostęp do pamięci przeglądarki.', true);
}

function showDuplicateBook(id) {
  duplicateBookId = id;
  libraryUi('duplicateBook').hidden = !id;
  if (id) {
    libraryUi('importDetails').open = true;
    libraryUi('openDuplicateBook').focus();
  }
}

async function openLibraryBook(id) {
  const opening = ++openingBookmark;
  importController?.abort();
  libraryUi('loadingStatus').classList.add('hidden');
  libraryStatus('');
  try {
    const saved = await libraryBook(id);
    if (opening !== openingBookmark) return;
    if (!saved) throw new Error();
    openCachedBook(saved, lastReadPage(saved.study));
    rememberRecentBook(id);
    libraryUi('errorStatus').classList.add('hidden');
    libraryUi('libraryDetails').open = false;
    libraryUi('importDetails').open = false;
    libraryUi('sourceFile').focus();
    showDuplicateBook(null);
  } catch {
    if (opening === openingBookmark) libraryStatus('Nie udało się otworzyć książki z biblioteki.', true);
  }
}

async function removeLibraryBook(entry) {
  if (!window.confirm(t('Usunąć książkę „{name}” z biblioteki?', { name: entry.title }))) return;
  try {
    await bookStorage('readwrite', (store) => {
      const key = libraryBookKey(entry.id);
      const request = store.get(key);
      request.onsuccess = () => {
        const saved = request.result;
        if (saved && bookmarks.some(bookmark => bookmark.sourceId === saved.sourceId)) {
          const { libraryId, ...bookmarkCopy } = saved;
          store.put(bookmarkCopy, saved.sourceId);
        }
        store.delete(key);
        store.delete(libraryIndexPrefix + entry.id);
      };
      const recent = store.get('recent');
      recent.onsuccess = () => {
        if (recent.result?.libraryId === entry.id) store.delete('recent');
      };
      return request;
    });
    if (duplicateBookId === entry.id) showDuplicateBook(null);
    libraryStatus('Książka usunięta z biblioteki.');
    await refreshLibrary();
    libraryUi('libraryDetails').querySelector('summary').focus();
  } catch {
    libraryStatus('Nie udało się usunąć książki z biblioteki.', true);
  }
}

function renderLibrary() {
  libraryUi('libraryEmpty').hidden = libraryEntries.length > 0;
  libraryUi('libraryList').replaceChildren(...libraryEntries.map(entry => {
    const row = document.createElement('li');
    row.className = 'bookmark-row';
    const title = document.createElement('strong');
    title.textContent = entry.title;
    row.append(title);
    if (entry.fileName !== entry.title) {
      const file = document.createElement('p');
      file.textContent = entry.fileName;
      row.append(file);
    }
    const actions = document.createElement('div');
    actions.className = 'study-actions';
    actions.append(
      bookmarkButton(t('Otwórz'), () => openLibraryBook(entry.id)),
      bookmarkButton(t('Usuń'), () => removeLibraryBook(entry)),
    );
    row.append(actions);
    return row;
  }));
}

async function refreshLibrary() {
  const refresh = ++libraryRefresh;
  try {
    const entries = await bookStorage('readonly', (store) =>
      store.getAll(IDBKeyRange.bound(libraryIndexPrefix, libraryIndexPrefix + '\uffff')));
    if (refresh !== libraryRefresh) return;
    libraryEntries = entries.sort((a, b) => a.title.localeCompare(b.title, document.documentElement.lang));
    renderLibrary();
  } catch {
    if (refresh === libraryRefresh) libraryStatus('Nie można odczytać biblioteki z pamięci przeglądarki.', true);
  }
}

libraryUi('libraryDetails').addEventListener('toggle', (event) => {
  if (event.target.open) refreshLibrary();
});
libraryUi('pdfFile').addEventListener('change', () => showDuplicateBook(null));
libraryUi('openDuplicateBook').addEventListener('click', () => openLibraryBook(duplicateBookId));
document.addEventListener('readerlanguage', renderLibrary);
