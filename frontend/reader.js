const BACKEND_BASE = (() => {
  const fallback = 'http://127.0.0.1:8001';
  try {
    const fromQuery = new URLSearchParams(window.location.search).get('backend');
    if (fromQuery) {
      try { window.localStorage.setItem('chessBackendBase', fromQuery); } catch (_) {}
      return fromQuery.replace(/\/+$/, '');
    }
    const stored = window.localStorage.getItem('chessBackendBase');
    return (stored || fallback).replace(/\/+$/, '');
  } catch (_) {
    return fallback;
  }
})();
const BACKEND_URL = `${BACKEND_BASE}/api/analyze-pdf`;

let orientation = 'white';
let study = null;
let games = [];
let gameIndex = 0;
let game = null;
let nodeById = {};
let currentId = 0;
let looseFen = null;
let selectedDiagram = null;
let readerTrial = null;
let readerLegal = null;
let readerTurnChoice = '';
let readerMoveRequest = null;
let readerMoveError = '';
let studyFileName = '';
let activeLibraryId = null;
let profiles = {};
let profile = 'original';
let commentaryJob = null;
let commentaryPending = false;
let activeTab = 'book';
let uploadController = null;
let importController = null;
let pdfFile = null;
let bookPage = 1;
let bookPages = new Map();
let pageReadingOffset = 0;
let readingScroll = null;
let gameIndices = new Map();
const lastNodeByGame = {};

function indexGame(g) {
  const map = {};
  (g.nodes || []).forEach((n) => { map[n.id] = n; });
  return map;
}

function continuationId(node) {
  if (!node || !node.children.length) return null;
  if (node.is_main) {
    const main = node.children.find((id) => nodeById[id].is_main);
    return main === undefined ? null : main;
  }
  return node.children[0];
}

function alternativeIds(node) {
  if (!node) return [];
  const cont = continuationId(node);
  return node.children.filter((id) => id !== cont);
}

function lineEndId(id) {
  let cur = id;
  for (;;) {
    const next = continuationId(nodeById[cur]);
    if (next === null) return cur;
    cur = next;
  }
}

function mainAncestorId(id) {
  let node = nodeById[id];
  while (node && !node.is_main && node.parent !== null) node = nodeById[node.parent];
  return node ? node.id : game.root;
}

function pathTo(id) {
  const path = [];
  let node = nodeById[id];
  while (node) { path.push(node); node = node.parent === null ? null : nodeById[node.parent]; }
  return path.reverse();
}

function moveText(node, withNumber) {
  if (!node || node.parent === null) return '';
  if (node.is_null) return t('(pas)');
  const san = node.san + (node.nag || '');
  if (node.color === 'w') return `${node.move_number}.${san}`;
  return withNumber ? `${node.move_number}...${san}` : san;
}

function lineText(fromId, limit = 40, path) {
  const parts = [];
  let cur = fromId;
  let first = true;
  while (cur !== null && parts.length < limit) {
    const node = nodeById[cur];
    const afterPass = node.parent !== null && nodeById[node.parent].is_null;
    parts.push(moveText(node, first || afterPass));
    first = false;
    cur = path?.get(cur) ?? continuationId(node);
  }
  return parts.join(' ');
}

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function flipBoard() {
  readerInput.reset();
  orientation = orientation === 'white' ? 'black' : 'white';
  renderPosition();
}

function bookFen() {
  if (looseFen) return looseFen;
  const node = nodeById[currentId];
  return node ? node.fen : 'start';
}

function currentFen() {
  return readerTrial?.position.fen ?? (readerTurnChoice
    ? fenWithTurn(bookFen(), readerTurnChoice) : bookFen());
}

function bookTurn() {
  const diagram = game.content?.[selectedDiagram];
  if (looseFen) return diagram?.active_color ?? null;
  if (currentId === game.root && game.side_to_move_known === false) {
    return diagram?.active_color ?? nodeById[continuationId(nodeById[currentId])]?.color ?? null;
  }
  return bookFen().trim().split(/\s+/)[1];
}

function playTurn() {
  return readerTurnChoice || bookTurn() || 'w';
}

function stepReaderTrial(index) {
  const target = Math.max(0, Math.min(index, readerTrial.line.length - 1));
  const step = target - readerTrial.index;
  if (!step) return;
  const played = step === 1 ? readerTrial.line[target] : step === -1 ? readerTrial.position : null;
  readerMoveRequest?.abort();
  readerMoveRequest = null;
  readerMoveError = '';
  readerTrial.index = target;
  readerTrial.position = readerTrial.line[target];
  readerInput.reset();
  renderReaderBoard();
  playMoveSound(played?.moves.at(-1));
}

function resetReaderMoves() {
  readerMoveRequest?.abort();
  readerMoveRequest = null;
  readerTrial = null;
  readerLegal = null;
  readerTurnChoice = '';
  readerMoveError = '';
  readerInput.reset();
}

function goTo(id, diagram = null, { replay = false, followPage = false } = {}) {
  if (!game || nodeById[id] === undefined) return;
  const node = nodeById[id];
  const previous = nodeById[currentId];
  const replayed = replay && !looseFen && !readerTrial
    ? (node.parent === currentId ? node : previous?.parent === id ? previous : null)
    : null;
  resetReaderMoves();
  looseFen = null;
  selectedDiagram = diagram;
  currentId = id;
  lastNodeByGame[game.id] = id;
  if (followPage && activeTab === 'pages') {
    const page = positionSourcePage();
    if (page !== bookPage && pageHasGame(page)) {
      bookPage = page;
      pageReadingOffset = 0;
      readingScroll = null;
      renderBookPage();
    }
  }
  renderPosition();
  playMoveSound(replayed);
}

function showDiagram(fen, diagram = null) {
  resetReaderMoves();
  looseFen = fen;
  selectedDiagram = diagram;
  renderPosition();
}

function navBoard(action) {
  if (!game || (readerMoveRequest && !readerTrial)) return;
  if (readerTrial) {
    const { index, line } = readerTrial;
    stepReaderTrial({ first: 0, prev: index - 1, next: index + 1, last: line.length - 1 }[action]);
    return;
  }
  const node = nodeById[currentId];
  if (looseFen) { goTo(currentId, null, { followPage: true }); return; }
  if (action === 'next') {
    const next = continuationId(node);
    if (next !== null) goTo(next, null, { replay: true, followPage: true });
  } else if (action === 'prev') {
    if (node.parent !== null) goTo(node.parent, null, { replay: true, followPage: true });
  } else if (action === 'first') {
    goTo(game.root, null, { followPage: true });
  } else if (action === 'last') {
    goTo(lineEndId(currentId), null, { followPage: true });
  }
}

function returnToMainLine() {
  if (!game) return;
  goTo(mainAncestorId(currentId), null, { followPage: true });
}

function selectGame(index) {
  if (index < 0 || index >= games.length) return;
  resetReaderMoves();
  gameIndex = index;
  game = games[index];
  nodeById = indexGame(game);
  looseFen = null;
  selectedDiagram = null;
  currentId = lastNodeByGame[game.id] !== undefined ? lastNodeByGame[game.id] : game.root;
  document.getElementById('chapterCount').textContent = `${index + 1} / ${games.length}`;
  renderGameList();
  renderGameHeader();
  renderBookText();
  renderMoveTree();
  renderIssues();
  renderPosition();
  const book = document.getElementById('bookText');
  if (book && currentId === game.root) book.scrollTop = 0;
}

function badge(cls, text, title) {
  return `<span class="badge ${cls}"${title ? ` title="${escapeHtml(title)}"` : ''}>${escapeHtml(text)}</span>`;
}

function chapterTitle(chapter) {
  return generatedTitle(chapter.title) || '—';
}

function pageRange(first, last) {
  return t('s. {page}', { page: `${first}${last !== first ? '–' + last : ''}` });
}

function renderGameList() {
  const list = document.getElementById('gameList');
  list.innerHTML = '';
  games.forEach((g, i) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'game-item' + (i === gameIndex ? ' active' : '');
    btn.dataset.gameIndex = i;
    if (i === gameIndex) btn.setAttribute('aria-current', 'true');
    const kind = t(g.kind === 'game' ? 'Partia' : g.kind === 'fragment' ? 'Od diagramu' : 'Pozycja');
    const moves = Number(g.stats.main_moves) + Number(g.stats.variation_moves);
    const detail = g.kind === 'position'
      ? t('s. {page}', { page: g.start_page })
      : `${pageRange(g.start_page, g.end_page)} · ${t('ruchy: {count}', { count: moves })}`;
    const unplaced = g.stats.unplaced ? ` · ${t('{count} nieodczytane', { count: g.stats.unplaced })}` : '';
    btn.innerHTML = `
      <div>${escapeHtml(chapterTitle(g))}</div>
      <div>${escapeHtml(kind)} · ${escapeHtml(detail)}${escapeHtml(unplaced)}</div>`;
    btn.onclick = () => {
      selectGame(i);
      const page = g.content?.find(seg => bookPages.has(seg.page))?.page ?? g.start_page;
      if (bookPages.has(page)) {
        openBookPages(page);
        scrollToBookHeading();
      } else {
        showTab('book');
      }
      document.getElementById('chapters').open = false;
      document.getElementById('chapters').querySelector('summary').focus({ preventScroll: true });
    };
    list.appendChild(btn);
  });
  filterGameList();
}

function filterGameList() {
  const normalize = value => value.toLocaleLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
  const query = normalize(document.getElementById('gameFilter').value.trim());
  const page = /^\d+$/.test(query) ? Number(query) : null;
  let matches = 0;
  for (const button of document.getElementById('gameList').children) {
    const entry = games[Number(button.dataset.gameIndex)];
    button.hidden = page === null
      ? !normalize(button.textContent).includes(query)
      : page < entry.start_page || page > entry.end_page;
    if (!button.hidden) matches++;
  }
  document.getElementById('gameFilterEmpty').hidden = matches > 0;
}

function renderBookContents() {
  const outline = study.outline || [];
  const menu = document.getElementById('bookContents');
  const list = document.getElementById('outlineList');
  menu.hidden = !outline.length || !bookPages.size;
  document.getElementById('gamesLabel').textContent = t(bookPages.size ? 'Partie i pozycje' : 'Spis treści');
  document.getElementById('chapters').hidden = !games.length;
  list.replaceChildren();
  outline.forEach((entry) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'game-item' + (entry.group ? ' outline-group' : '');
    button.style.setProperty('--outline-indent', Math.min(7, entry.level - 1));
    const label = document.createElement('span');
    label.textContent = entry.title;
    const page = document.createElement('small');
    page.textContent = t('s. {page}', { page: entry.page });
    button.append(label, page);
    button.addEventListener('click', () => {
      selectBookPage(entry.page);
      menu.open = false;
      menu.querySelector('summary').focus({ preventScroll: true });
      scrollToBookHeading();
    });
    list.append(button);
  });
}

function renderGameHeader() {
  document.getElementById('gameTitle').textContent = chapterTitle(game);
  const sub = [game.subtitle, pageRange(game.start_page, game.end_page), game.result]
    .filter(Boolean).join(' · ');
  document.getElementById('gameSubtitle').textContent = sub;

  const st = game.stats;
  const badges = [];
  badges.push(game.start_source === 'initial'
    ? badge('badge-muted', t('Od pierwszego ruchu'))
    : badge('badge-side', t('Początek od diagramu'), game.start_fen));
  if (game.kind !== 'position') {
    const placed = t('{placed}/{total} ruchów odtworzonych', { placed: st.moves_placed, total: st.moves_in_text });
    badges.push(st.unplaced
      ? badge('badge-warn', placed, t('Ruchy pominięte w drzewie znajdziesz na karcie Nieodczytane'))
      : badge('badge-ok', placed));
    if (st.diagrams) {
      const confirmed = t('{confirmed}/{total} diagramów potwierdzonych', { confirmed: st.diagrams_confirmed, total: st.diagrams });
      badges.push(st.diagrams_confirmed === st.diagrams
        ? badge('badge-ok', confirmed, t('Diagramy odpowiadają pozycjom z drzewa'))
        : badge('badge-warn', confirmed));
    }
    if (st.repaired) {
      badges.push(badge('badge-warn', t('{count} po korekcie', { count: st.repaired }), t('Jednoznaczna korekta błędu druku')));
    }
  }
  if (!game.side_to_move_known) {
    badges.push(badge('badge-warn', t('Strona na ruchu nieustalona'), t('Autor nie wskazuje strony na ruchu')));
  }
  document.getElementById('gameBadges').innerHTML = badges.join('');

  document.getElementById('studyArea').classList.toggle('diagram-only', game.kind === 'position');
  const gap = document.getElementById('gapCaption');
  if (game.continuity === 'gap' && game.gap_reason) {
    gap.innerHTML = `${badge('badge-muted', t('Przerwa w zapisie'))} ${escapeHtml(serverText(game.gap_reason))}`;
    gap.classList.remove('hidden');
  } else {
    gap.classList.add('hidden');
  }
}

function moveSpan(node, text, gameId = null) {
  const cls = ['mv', node.is_main ? 'mv-main' : 'mv-side'];
  if (node.repaired) cls.push('mv-repaired');
  const title = node.repaired
    ? ` title="${escapeHtml(t('Wydrukowano {printed} · odczytano {read}', { printed: node.original, read: node.san }))}"` : '';
  const owner = gameId == null ? '' : ` data-game="${escapeHtml(gameId)}"`;
  return `<button type="button" class="${cls.join(' ')}" data-node="${node.id}"${owner}${title}>${escapeHtml(text)}</button>`;
}

function renderBookText() {
  const updated = profiles[profile]?.games?.[game.id]?.content;
  renderTextSegments(document.getElementById('bookText'), game.content || [], updated);
}

function renderTextSegments(el, segments, updated, pageMode = false) {
  const out = [];
  let para = [];
  const flush = () => { if (para.length) { out.push(`<p>${para.join('')}</p>`); para = []; } };
  segments.forEach((seg, index) => {
    if (seg.type === 'text') {
      const text = (pageMode ? profiles[profile]?.games?.[seg.game_id]?.content?.[seg.content_index]
        : updated?.[index]) ?? seg.text;
      if (text) para.push(escapeHtml(text));
    } else if (seg.type === 'move') {
      const owner = pageMode ? games[gameIndices.get(seg.game_id)] : game;
      const node = pageMode ? owner?.nodes.find(item => item.id === seg.node) : nodeById[seg.node];
      para.push(node ? moveSpan(node, seg.text, pageMode ? owner.id : null) : escapeHtml(seg.text));
    } else if (seg.type === 'unplaced') {
      const reason = t('Poza drzewem · {reason}', { reason: serverText(seg.reason) || t('brak zgodnej pozycji') });
      para.push(`<span class="mv-unplaced" title="${escapeHtml(reason)}">${escapeHtml(seg.text)}</span>`);
    } else if (seg.type === 'heading') {
      flush();
      out.push(`<h4>${escapeHtml(seg.text)}</h4>`);
    } else if (seg.type === 'diagram') {
      flush();
      const label = `${t('Diagram · s. {page}', { page: seg.page })}${seg.confirmed ? ' ✓' : ''}`;
      if (pageMode && seg.game_id == null) {
        out.push(`<figure class="page-illustration"><div class="chessboard" data-illustration="${escapeHtml(seg.fen)}" role="img" aria-label="${escapeHtml(t('Diagram poglądowy'))}"></div><figcaption>${escapeHtml(label)}</figcaption></figure>`);
        return;
      }
      const tip = escapeHtml(t(seg.role === 'start' ? 'Pozycja początkowa rozdziału'
        : seg.confirmed ? 'Pozycja zgodna z zapisem' : 'Diagram samodzielny'));
      const attrs = seg.node !== null && seg.node !== undefined
        ? `data-node="${escapeHtml(seg.node)}"` : `data-fen="${escapeHtml(seg.fen)}"`;
      const owner = pageMode ? `data-game="${escapeHtml(seg.game_id)}"` : '';
      out.push(`<p><button type="button" class="dg ${seg.confirmed ? 'confirmed' : ''}" data-diagram="${escapeHtml(pageMode ? seg.content_index : index)}" ${owner} ${attrs} title="${tip}">${escapeHtml(label)}</button></p>`);
    } else if (seg.type === 'break') {
      flush();
    }
  });
  flush();
  el.innerHTML = out.join('') || `<p class="reader-empty">${escapeHtml(t(pageMode
    ? 'Nie odczytano tekstu na tej stronie.' : 'Brak tekstu przy tej pozycji.'))}</p>`;
  el.querySelectorAll('[data-illustration]').forEach((board) => paintBoard(board, board.dataset.illustration, false, false));
}

function renderBookPage() {
  const page = bookPages.get(bookPage);
  if (!page) return;
  document.getElementById('pageNumber').value = bookPage;
  document.getElementById('pagePrevious').disabled = !bookPages.has(bookPage - 1);
  document.getElementById('pageNext').disabled = !bookPages.has(bookPage + 1);
  const text = document.getElementById('pageText');
  renderTextSegments(text, page.content, null, true);
  text.scrollTop = 0;
  updateBookView();
  rememberBookPage();
}

function selectBookPage(number) {
  if (!bookPages.has(number)) return;
  pageReadingOffset = 0;
  readingScroll = null;
  bookPage = number;
  const items = bookPages.get(number).content;
  const interactive = ({ type, game_id }) => gameIndices.has(game_id) && ['move', 'diagram'].includes(type);
  const first = items.find(seg => interactive(seg) && seg.game_id === game?.id) || items.find(interactive);
  if (first) {
    if (game?.id !== first.game_id) selectGame(gameIndices.get(first.game_id));
    if (first.node != null) goTo(first.node, first.type === 'diagram' ? first.content_index : null);
    else showDiagram(first.fen, first.content_index);
  }
  renderBookPage();
  showTab('pages');
}

function pageHasGame(page) {
  return bookPages.get(page)?.content.some(seg =>
    seg.game_id === game?.id && (seg.type === 'move' || seg.type === 'diagram'));
}

function updateBookView() {
  const pages = activeTab === 'pages';
  const noPosition = !game || (pages && !pageHasGame(bookPage));
  const area = document.getElementById('studyArea');
  area.classList.toggle('page-without-game', noPosition);
  area.classList.toggle('page-view', pages);
  if (pages) {
    document.getElementById('gameTitle').textContent = t('Strona PDF {page}', { page: bookPage });
    const heading = (study.outline || []).filter(entry => entry.page <= bookPage && !entry.group).at(-1);
    document.getElementById('gameSubtitle').textContent = heading?.title || '';
  } else if (game) {
    renderGameHeader();
  }
}

function treeHtml(startId, firstNeedsNumber) {
  const parts = [];
  let cur = startId;
  let needNumber = firstNeedsNumber;
  while (cur !== null) {
    const node = nodeById[cur];
    const parent = nodeById[node.parent];
    parts.push(moveSpan(node, moveText(node, needNumber || (parent && parent.is_null))));
    needNumber = false;
    if (parent && cur === continuationId(parent)) {
      alternativeIds(parent).forEach((altId) => {
        parts.push(`<span class="var">(${treeHtml(altId, true)})</span>`);
        needNumber = true;
      });
    }
    const next = continuationId(node);
    if (next === null) {
      alternativeIds(node).forEach((altId) => {
        parts.push(`<span class="var">(${treeHtml(altId, true)})</span>`);
      });
    }
    cur = next;
  }
  return parts.join(' ');
}

function renderMoveTree() {
  const el = document.getElementById('moveTree');
  const root = nodeById[game.root];
  const first = continuationId(root);
  let html = '';
  if (first !== null) html = treeHtml(first, true);
  const loose = first === null ? alternativeIds(root) : [];
  loose.forEach((id) => { html += ` <span class="var">(${treeHtml(id, true)})</span>`; });
  if (game.result) html += ` <span>${escapeHtml(game.result)}</span>`;
  el.innerHTML = html || `<span class="reader-empty">${escapeHtml(t('Brak ruchów. Rozdział zawiera samodzielny diagram.'))}</span>`;
}

function renderIssues() {
  const el = document.getElementById('issueList');
  const items = game.unresolved || [];
  document.getElementById('issueCount').textContent = `(${items.length})`;
  el.innerHTML = items.length ? items.map((u) => `
    <div>
      <div><strong class="mv-unplaced">${escapeHtml(u.text)}</strong> · ${escapeHtml(t('s. {page}', { page: u.page }))}</div>
      <p>${escapeHtml(serverText(u.reason) || '')}</p>
      <p>${u.context ? `…${escapeHtml(u.context)}…` : ''}</p>
    </div>`).join('')
    : `<p>${escapeHtml(t('Wszystkie ruchy tego rozdziału udało się odtworzyć.'))}</p>`;
}

function showTab(name) {
  if (!bookPages.size && name === 'pages') name = 'book';
  const tabs = { pages: 'bookPages', book: 'bookText', tree: 'moveTree', issues: 'issueList' };
  Object.entries(tabs).forEach(([key, id]) => {
    document.getElementById(id).classList.toggle('hidden', key !== name);
    const button = document.getElementById(`tab${key[0].toUpperCase()}${key.slice(1)}`);
    button.classList.toggle('active', key === name);
    button.setAttribute('aria-pressed', String(key === name));
  });
  activeTab = name;
  document.getElementById('pageNavigation').hidden = name !== 'pages';
  updateBookView();
  updateMovePageButton();
  markCurrent(name !== 'pages');
}

function switchReaderTab(name) {
  if (name === activeTab) return;
  const tools = document.getElementById('readingTools');
  const text = document.getElementById('pageText');
  const toolbar = tools.getBoundingClientRect();
  if (activeTab === 'pages') pageReadingOffset = Math.max(0, toolbar.bottom - text.getBoundingClientRect().top);
  readingScroll = null;
  showTab(name);
  if (name === 'pages' && pageReadingOffset) {
    window.scrollBy(0, text.getBoundingClientRect().top - tools.offsetHeight + pageReadingOffset);
  } else if (toolbar.top <= 0) {
    tools.scrollIntoView({ block: 'start' });
  }
}

function currentSourcePage() {
  if (activeTab === 'pages') return bookPage;
  return positionSourcePage() || 1;
}

function positionSourcePage() {
  const diagram = game?.content?.[selectedDiagram];
  return diagram?.page || nodeById[currentId]?.page || game?.start_page;
}

function openBookPages(page) {
  if (!bookPages.has(page)) return;
  if (page !== bookPage) {
    bookPage = page;
    renderBookPage();
  }
  pageReadingOffset = 0;
  readingScroll = null;
  showTab('pages');
}

function updateMovePageButton() {
  const button = document.getElementById('openMovePage');
  const page = positionSourcePage();
  button.hidden = !bookPages.has(page) || (activeTab === 'pages' && bookPage === page);
  if (!button.hidden) button.textContent = t('Otwórz pozycję na stronie {page}', { page });
}

function scrollToBookHeading() {
  document.querySelector('.chapter-head').scrollIntoView({ block: 'start' });
}

function scrollToMove(panel, target) {
  if (!target || !panel.clientHeight || panel.scrollHeight <= panel.clientHeight) return;
  const viewport = panel.getBoundingClientRect();
  const item = target.getBoundingClientRect();
  if (item.top < viewport.top || item.bottom > viewport.bottom) {
    panel.scrollTop += item.top - viewport.top - panel.clientHeight / 3;
  }
}

function markCurrent(scroll) {
  ['bookText', 'moveTree', 'pageText'].forEach((panelId) => {
    const panel = document.getElementById(panelId);
    if (!panel || !panel.querySelectorAll) return;
    panel.querySelectorAll('.current').forEach((el) => el.classList.remove('current'));
    const owner = panelId === 'pageText' ? `[data-game="${Number(game?.id)}"]` : '';
    if (selectedDiagram !== null && panelId !== 'moveTree') {
      const diagram = panel.querySelector(`[data-diagram="${selectedDiagram}"]${owner}`);
      diagram?.classList.add('current');
      if (scroll) scrollToMove(panel, diagram);
      if (diagram) return;
    }
    if (looseFen) return;
    const hits = panel.querySelectorAll(`[data-node="${currentId}"]${owner}`);
    hits.forEach((el) => el.classList.add('current'));
    const target = [...hits].find((el) => el.classList.contains('mv')) || hits[0];
    if (scroll) scrollToMove(panel, target);
  });
}

function renderNote(node) {
  const lead = document.getElementById('noteLead');
  const text = document.getElementById('noteText');
  const meta = document.getElementById('noteMeta');
  const badges = [];

  if (looseFen) {
    document.getElementById('noteBadges').innerHTML = badge('badge-muted', t('Diagram'));
    lead.classList.add('hidden');
    text.textContent = t('Samodzielny diagram autora.');
    meta.textContent = '';
    return;
  }

  const isRoot = node.parent === null;
  if (isRoot) badges.push(badge('badge-muted', t('Pozycja początkowa')));
  else badges.push(node.is_main ? badge('badge-ok', t('Linia główna')) : badge('badge-side', t('Wariant')));
  if (node.is_null) badges.push(badge('badge-muted', t('Groźba'), t('Po umownym pasie widać groźbę')));
  if (node.repaired) {
    badges.push(badge('badge-warn', t('W druku: {move}', { move: node.original }), t('Jednoznaczna korekta druku')));
  }
  (node.diagrams || []).forEach((d) => {
    const label = t('Diagram · s. {page}', { page: d.page });
    badges.push(d.confirmed
      ? badge('badge-ok', `${label} ✓`, t('Diagram zgodny z pozycją'))
      : badge('badge-muted', label));
  });
  document.getElementById('noteBadges').innerHTML = badges.join('');

  const updated = profiles[profile]?.games?.[game.id]?.nodes;
  const introduction = updated?.[node.id]?.lead_in ?? node.lead_in;
  if (introduction && !node.is_main) {
    lead.textContent = introduction;
    lead.classList.remove('hidden');
  } else {
    lead.classList.add('hidden');
  }

  let editedBody = updated?.[node.id]?.comment;
  let body = editedBody ?? node.comment ?? '';
  let source = '';
  if (!body && editedBody === undefined && !node.is_main && node.anchor !== null && nodeById[node.anchor]) {
    const anchor = nodeById[node.anchor];
    editedBody = updated?.[anchor.id]?.comment;
    body = editedBody ?? anchor.comment ?? '';
    if (body) source = anchor.parent === null ? t('Przed pierwszym ruchem') : t('Z komentarza do {move}', { move: anchor.label });
  }
  if (editedBody === '' && !source) source = t('Fragment pominięty w skrócie');
  text.textContent = body || (isRoot || editedBody === '' ? '' : t('Autor nie komentuje tego ruchu.'));
  text.classList.toggle('reader-empty', !body);
  meta.textContent = [source, node.page ? t('s. {page}', { page: node.page }) : ''].filter(Boolean).join(' · ');
}

function renderReaderBoard() {
  const node = nodeById[currentId];
  const fen = currentFen();
  const activeColor = readerTrial?.position.turn || readerTurnChoice || bookTurn();
  const last = readerTrial?.position.moves.at(-1);
  paintBoard(readerBoard, fen, orientation === 'black', !readerTrial?.position.outcome);
  readerInput.refresh(last?.uci ?? (!looseFen && node.from_square ? node.from_square + node.to_square : null));
  syncReaderAnalysis();

  const label = document.getElementById('moveLabel');
  if (last) label.textContent = t('Własna linia · {move}', { move: `${last.number}${last.color === 'b' ? '…' : '.'} ${last.san}` });
  else if (readerTrial) label.textContent = t('Własna linia · {move}', { move: t('Pozycja początkowa') });
  else if (looseFen) label.textContent = t('Diagram');
  else if (node.parent === null) label.textContent = t('Pozycja początkowa');
  else label.textContent = node.is_null ? `${node.move_number}${node.color === 'w' ? '.' : '...'} ${t('(pas)')}`
    : `${node.label}${node.nag || ''}`;

  const outcome = readerTrial?.position.outcome;
  document.getElementById('turnLabel').textContent = outcome ? `${outcome.result} · ${serverText(outcome.reason)}`
    : activeColor === 'b' ? t('Ruch czarnych') : activeColor === 'w' ? t('Ruch białych') : '';
  document.getElementById('fenLine').textContent = fen;
  document.getElementById('readerTurnLabel').hidden = Boolean(readerTrial || bookTurn());
  document.getElementById('readerTurn').value = readerTurnChoice || 'w';
  document.getElementById('readerMoveStatus').textContent = readerMoveError;
  document.getElementById('returnBookPosition').hidden = !readerTrial;

  const atStart = readerTrial ? readerTrial.index === 0 : !looseFen && node.parent === null;
  const atEnd = readerTrial ? readerTrial.index === readerTrial.line.length - 1
    : !looseFen && continuationId(node) === null;
  document.getElementById('btnFirst').disabled = atStart;
  document.getElementById('btnPrev').disabled = atStart;
  document.getElementById('btnNext').disabled = atEnd;
  document.getElementById('btnLast').disabled = atEnd;
}

function readerPositionPayload() {
  if (readerTrial) {
    return { ...readerTrial.start, moves: readerTrial.position.moves.map(({ uci }) => uci) };
  }
  const { fen, history } = visibleBookPosition();
  return { fen, history, turn: readerTurnChoice || (bookTurn() ? null : playTurn()) };
}

async function requestReaderPosition(payload, receive) {
  const controller = new AbortController();
  readerMoveRequest = controller;
  readerMoveError = '';
  renderReaderBoard();
  const timeout = setTimeout(() => controller.abort(), 18000);
  try {
    const position = await trainingApi('position', payload, controller.signal);
    if (readerMoveRequest === controller && !controller.signal.aborted) {
      receive(position);
      return position;
    }
  } catch (error) {
    if (readerMoveRequest === controller) {
      readerMoveError = controller.signal.aborted ? t('Upłynął czas oczekiwania na odpowiedź.') : error.message;
    }
  } finally {
    clearTimeout(timeout);
    if (readerMoveRequest === controller) {
      readerMoveRequest = null;
      renderReaderBoard();
    }
  }
  return null;
}

async function loadReaderLegal() {
  const position = await requestReaderPosition(readerPositionPayload(), (result) => { readerLegal = result.legal; });
  return position?.legal;
}

function playReaderMove(move) {
  const payload = readerPositionPayload();
  const start = readerTrial?.start ?? payload;
  const anchor = readerTrial?.anchor ?? { gameIndex, currentId, looseFen, selectedDiagram, fen: bookFen() };
  const turn = playTurn();
  const initial = { fen: fenWithTurn(anchor.fen, turn), turn, moves: [], legal: readerLegal, outcome: null };
  requestReaderPosition({ ...payload, move }, (position) => {
    const played = readerTrial?.line.slice(0, readerTrial.index + 1) ?? [initial];
    const line = [...played, position];
    readerTrial = { anchor, start, position, line, index: line.length - 1 };
    playMoveSound(position.moves.at(-1));
  });
}

function returnToBookPosition() {
  if (!readerTrial) return;
  const anchor = readerTrial.anchor;
  if (gameIndex !== anchor.gameIndex) selectGame(anchor.gameIndex);
  if (anchor.looseFen) {
    currentId = anchor.currentId;
    showDiagram(anchor.fen, anchor.selectedDiagram);
  } else {
    goTo(anchor.currentId, anchor.selectedDiagram);
  }
  document.getElementById('moveLabel').focus({ preventScroll: true });
}

function readerTrainingSource() {
  const source = visibleBookPosition();
  if (!source || (!readerTrial && !readerTurnChoice)) return source;
  const fen = currentFen();
  const turn = readerTrial?.position.turn || readerTurnChoice;
  return { ...source, fen, activeColor: turn, history: null };
}

function renderPosition() {
  if (!game) return;
  const node = nodeById[currentId];
  renderReaderBoard();
  const isRoot = node.parent === null;

  const bar = document.getElementById('variationBar');
  if (!looseFen && !isRoot && !node.is_main) {
    const branch = nodeById[mainAncestorId(currentId)];
    const path = pathTo(currentId);
    const first = path.find((n) => !n.is_main && n.parent !== null);
    const played = new Map(path.slice(1).map((move) => [move.parent, move.id]));
    document.getElementById('variationLabel').textContent =
      `${branch.parent === null ? t('od początku') : t('po {move}', { move: branch.label })}: ${first ? lineText(first.id, 12, played) : ''}`;
    bar.classList.remove('hidden');
  } else {
    bar.classList.add('hidden');
  }

  const alts = looseFen ? [] : alternativeIds(node);
  const altBar = document.getElementById('altBar');
  if (alts.length) {
    document.getElementById('altChips').innerHTML = alts.map((id) => {
      const alt = nodeById[id];
      const label = alt.is_null ? t('groźba: {line}', { line: lineText(id, 3) }) : lineText(id, 3);
      return `<button type="button" class="alt-chip" data-node="${id}" title="${escapeHtml(lineText(id, 30))}">${escapeHtml(label)}${alt.children.length > 2 ? ' …' : ''}</button>`;
    }).join('');
    altBar.classList.remove('hidden');
  } else {
    document.getElementById('altChips').innerHTML = '';
    altBar.classList.add('hidden');
  }

  renderNote(node);
  updateMovePageButton();
  markCurrent(true);
  window.updateBookmarkButton?.();
}

document.addEventListener('click', (event) => {
  const target = event.target && event.target.closest ? event.target.closest('[data-node], [data-fen]') : null;
  if (!target || !target.closest('#studyArea')) return;
  const fromPage = target.dataset.game !== undefined;
  if (fromPage) {
    const index = gameIndices.get(Number(target.dataset.game));
    if (index === undefined) return;
    if (game?.id !== games[index].id) selectGame(index);
    updateBookView();
  }
  if (!game) return;
  const diagram = target.dataset.diagram === undefined ? null : Number(target.dataset.diagram);
  if (target.dataset.node !== undefined) {
    goTo(Number(target.dataset.node), diagram, {
      replay: diagram === null, followPage: Boolean(target.closest('#altChips')),
    });
  }
  else if (target.dataset.fen) showDiagram(target.dataset.fen, diagram);
});

document.addEventListener('keydown', (e) => {
  if (e.defaultPrevented || readerInput.promoting || !game || document.querySelector('details.menu[open], #pdfPreview[open], .page-without-game') || document.body.classList.contains('training-open')
      || e.target.closest?.('input, select, textarea, summary, [role="slider"], [contenteditable]')) return;
  if (activeTab === 'pages' && ['ArrowUp', 'ArrowDown'].includes(e.key) && !e.target.closest?.('.board-column')) return;
  if (e.key === 'ArrowRight') { navBoard('next'); e.preventDefault(); }
  else if (e.key === 'ArrowLeft') { navBoard('prev'); e.preventDefault(); }
  else if (readerTrial) return;
  else if ((e.key === 'Escape' || e.key === 'ArrowUp') && !looseFen && !nodeById[currentId].is_main) {
    returnToMainLine();
    e.preventDefault();
  }
  else if (e.key === 'ArrowDown') {
    const alts = alternativeIds(nodeById[currentId]);
    if (alts.length) { goTo(alts[0], null, { replay: true, followPage: true }); e.preventDefault(); }
  }
});

function toggleDebug() {
  document.getElementById('debugPanel').classList.toggle('hidden');
}

function renderDebug(positions) {
  const list = document.getElementById('debugList');
  document.getElementById('debugCount').textContent = `(${positions.length})`;
  list.innerHTML = positions.map((pos) => `
    <div>
      <strong>${escapeHtml(t('Diagram {index} · s. {page}', { index: pos.diagramindex, page: pos.page }))}</strong>
      ${pos.fen_confirmed ? ` · ${escapeHtml(t('Zgodny z zapisem'))}` : ` · ${escapeHtml(t('Bez potwierdzenia zapisem'))}`}
      <p>${escapeHtml(pos.fen || t('Brak FEN'))}</p>
    </div>`).join('');
}

function renderSummary(summary) {
  const el = document.getElementById('summaryBar');
  if (!summary) { el.classList.add('hidden'); return; }
  const parts = [
    t('Strony: {count}', { count: summary.pages }),
    t('Partie: {count}', { count: summary.games }),
    t('{placed}/{total} ruchów odtworzonych', { placed: summary.moves_placed, total: summary.moves_in_text }),
    t('{confirmed}/{total} diagramów potwierdzonych', { confirmed: summary.diagrams_confirmed, total: summary.diagrams }),
    ...(summary.illustrations ? [t('Diagramy poglądowe: {count}', { count: summary.illustrations })] : []),
    summary.llm_calls
      ? t('{count} wywołań modelu ({backend})', { count: summary.llm_calls, backend: summary.llm_backend })
      : t('Odczyt bez modelu językowego'),
    `${summary.elapsed_s}s`,
  ];
  el.innerHTML = parts.map((p) => badge('badge-muted', p)).join('')
    + (summary.warnings || []).map((w) => `<p class="badge-warn">${escapeHtml(serverText(w))}</p>`).join('');
  el.classList.remove('hidden');
}

function assertStudy(data) {
  if (!Array.isArray(data?.games)) throw new Error(t('Plik nie zawiera rozdziałów książki.'));
  if ((data.positions != null && (!Array.isArray(data.positions) || data.positions.some(position =>
    !position || (position.moves != null && !Array.isArray(position.moves))))) ||
      (data.summary?.warnings != null && !Array.isArray(data.summary.warnings))) {
    throw new Error(t('Nieprawidłowe dane o odczycie książki.'));
  }
  if ((data.book_pages != null && (!Array.isArray(data.book_pages) || data.book_pages.some((page, index) =>
    page?.page !== index + 1 || !Array.isArray(page.content) || page.content.some(segment =>
      !segment || (segment.type === 'diagram' && !validFenShape(segment.fen)))))) ||
      (data.outline != null && (!Array.isArray(data.outline) || data.outline.some(entry =>
        !entry || typeof entry.title !== 'string' || !Number.isSafeInteger(entry.level) ||
        entry.level < 1 || !Number.isSafeInteger(entry.page) || entry.page < 1 || entry.page > data.book_pages?.length)))) {
    throw new Error(t('Nieprawidłowy spis treści lub dane stron książki.'));
  }
  for (const chapter of data.games) {
    if (!chapter?.stats || (chapter.title != null && typeof chapter.title !== 'string') ||
        !Array.isArray(chapter.nodes) || chapter.nodes.some(node => !node) ||
        (chapter.content != null && (!Array.isArray(chapter.content) || chapter.content.some(segment => !segment))) ||
        (chapter.unresolved != null && (!Array.isArray(chapter.unresolved) || chapter.unresolved.some(move => !move)))) {
      throw new Error(t('Niepełny rozdział w pliku.'));
    }
    const nodes = new Map(chapter.nodes.map(node => [node.id, node]));
    const root = nodes.get(chapter.root);
    if (!root || root.parent !== null) throw new Error(t('Brak pozycji początkowej.'));
    const stack = [root];
    const seen = new Set();
    while (stack.length) {
      const node = stack.pop();
      if (seen.has(node.id) || !Number.isSafeInteger(node.id) || !Array.isArray(node.children) ||
          !validFenShape(node.fen) || (node.diagrams != null &&
          (!Array.isArray(node.diagrams) || node.diagrams.some(diagram => !diagram)))) {
        throw new Error(t('Nieprawidłowa pozycja w drzewie.'));
      }
      seen.add(node.id);
      for (const id of node.children) {
        const child = nodes.get(id);
        if (!child || child.parent !== node.id) throw new Error(t('Brak ruchu w gałęzi rozdziału.'));
        stack.push(child);
      }
    }
    if (seen.size !== chapter.nodes.length) throw new Error(t('Drzewo rozdziału jest niespójne.'));
    for (const segment of chapter.content || []) {
      if (segment.type === 'diagram' && (!validFenShape(segment.fen) ||
          (segment.node != null && !nodes.has(segment.node)))) {
        throw new Error(t('Nieprawidłowy diagram w rozdziale.'));
      }
    }
  }
}

function loadStudy(data, fileName = '', originalPdf = null, startPage = null) {
  assertStudy(data);
  return displayStudy(data, fileName, originalPdf, startPage);
}

function displayStudy(data, fileName, originalPdf, startPage, sourceId = getBookmarkStudyId(data)) {
  resetReaderMoves();
  activeLibraryId = null;
  profiles = {};
  commentaryJob = null;
  commentaryPending = false;
  profile = 'original';
  document.getElementById('profileControl').hidden = true;
  setCommentaryStatus('');
  study = data || {};
  studyFileName = fileName;
  bookmarkStudyId = sourceId;
  games = study.games || [];
  gameIndices = new Map(games.map((entry, index) => [entry.id, index]));
  bookPages = new Map((study.book_pages || []).map(page => [page.page, page]));
  bookPage = 1;
  pageReadingOffset = 0;
  readingScroll = null;
  document.getElementById('gameFilter').value = '';
  const opened = Boolean(games.length || bookPages.size);
  document.body.classList.toggle('book-open', opened);
  document.getElementById('emptyLibrary').hidden = opened;
  document.getElementById('studyArea').classList.toggle('hidden', !opened);
  document.getElementById('tabPages').hidden = !bookPages.size;
  document.getElementById('tabBook').hidden = !games.length;
  document.getElementById('moveTabs').hidden = !games.length;
  document.getElementById('tabBook').textContent = t(bookPages.size ? 'Tekst wybranej partii' : 'Tekst książki');
  document.getElementById('pageNumber').max = bookPages.size;
  document.getElementById('pageTotal').textContent = `/ ${bookPages.size}`;
  installOriginalPdf(originalPdf);
  renderBookContents();
  const source = document.getElementById('sourceFile');
  source.textContent = typeof study.title === 'string' && study.title ? study.title : fileName;
  source.title = fileName;
  Object.keys(lastNodeByGame).forEach((k) => delete lastNodeByGame[k]);
  renderSummary(study.summary);
  renderDebug(study.positions || []);
  if (!games.length) {
    game = null;
    nodeById = {};
    syncReaderAnalysis();
  } else {
    const first = games.findIndex((g) => g.kind !== 'position');
    selectGame(first === -1 ? 0 : first);
  }
  if (bookPages.size) {
    selectBookPage(bookPages.has(startPage) ? startPage : data.book_pages.find(page => page.content.length)?.page ?? 1);
  }
  else if (games.length) showTab('book');
  return opened;
}

const originalPdf = createPdfPreview(document.getElementById('pdfPreview'));

function installOriginalPdf(file) {
  pdfFile = file;
  document.getElementById('openPdf').hidden = !originalPdf.setFile(file);
}

document.getElementById('openPdf').addEventListener('click', () => {
  originalPdf.open(currentSourcePage());
});

document.getElementById('pageNavigation').addEventListener('submit', event => {
  event.preventDefault();
  navigateBookPage(document.getElementById('pageNumber').valueAsNumber);
});
document.getElementById('pagePrevious').addEventListener('click', () => navigateBookPage(bookPage - 1));
document.getElementById('pageNext').addEventListener('click', () => navigateBookPage(bookPage + 1));

document.getElementById('gameFilter').addEventListener('input', () => {
  filterGameList();
  document.getElementById('gameList').scrollTop = 0;
});

document.getElementById('showReaderBoard').addEventListener('click', () => {
  readingScroll = window.scrollY;
  const label = document.getElementById('moveLabel');
  label.focus({ preventScroll: true });
  label.closest('.board-column').scrollIntoView({ block: 'start' });
});

document.getElementById('backToReading').addEventListener('click', () => {
  document.getElementById('showReaderBoard').focus({ preventScroll: true });
  if (readingScroll === null) document.getElementById('readingTools').scrollIntoView({ block: 'start' });
  else window.scrollTo(0, readingScroll);
  readingScroll = null;
});

document.getElementById('openMovePage').addEventListener('click', () => {
  openBookPages(positionSourcePage());
  const target = document.querySelector('#pageText .current');
  if (target) {
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: 'center' });
  } else {
    document.getElementById('pageNumber').focus({ preventScroll: true });
    scrollToBookHeading();
  }
});

function navigateBookPage(page) {
  if (!bookPages.has(page)) return;
  selectBookPage(page);
  scrollToBookHeading();
}

function setCommentaryStatus(message) {
  const status = document.getElementById('commentaryStatus');
  status.textContent = message;
  status.classList.toggle('hidden', !message);
}

function renderCommentary() {
  if (!game) return;
  const book = document.getElementById('bookText');
  const pageText = document.getElementById('pageText');
  const focused = [...book.querySelectorAll('button')].indexOf(document.activeElement);
  const scroll = book.scrollTop;
  const pageScroll = pageText.scrollTop;
  renderBookText();
  if (bookPages.has(bookPage)) renderTextSegments(pageText, bookPages.get(bookPage).content, null, true);
  renderNote(nodeById[currentId]);
  markCurrent(false);
  book.scrollTop = scroll;
  pageText.scrollTop = pageScroll;
  if (focused >= 0) book.querySelectorAll('button')[focused]?.focus({ preventScroll: true });
}

function updateCommentaryStatus() {
  const result = profiles[profile];
  let message = '';
  if (profile !== 'original') {
    if (!result) message = t(commentaryPending ? 'Powstaje skrót. Możesz czytać oryginał.' : 'Skrót niedostępny. Wyświetlam oryginał.');
    else if (result.stats?.failed || result.stats?.rejected) {
      message = t(profile === 'compact'
        ? 'Niektóre fragmenty zachowały treść skrótu standardowego z powodu błędu skracania.'
        : 'Niektóre fragmenty zachowały oryginał z powodu błędu skracania.');
    } else if (!Object.keys(result.games).length) message = t('Treść oryginalna odpowiada temu profilowi.');
    else if (profile === 'compact' && result.available === false) message = t('Treść odpowiada skrótowi standardowemu.');
  }
  setCommentaryStatus(message);
}

function installCommentaryProfiles(available) {
  const before = profiles[profile];
  profiles = {};
  if (available.standard) profiles.standard = available.standard;
  if (available.compact) profiles.compact = available.compact;
  if (before !== profiles[profile] && profile !== 'original') renderCommentary();
  updateCommentaryStatus();
}

function chooseProfile(value) {
  profile = ['original', 'standard', 'compact'].includes(value) ? value : 'original';
  document.getElementById('commentaryProfile').value = profile;
  updateCommentaryStatus();
  renderCommentary();
}

function showCommentary(job, selectedProfile) {
  commentaryJob = job;
  commentaryPending = Boolean(job);
  document.getElementById('profileControl').hidden = false;
  chooseProfile(selectedProfile);
}

function receiveCommentary(available, pending) {
  commentaryPending = pending;
  if (!pending) commentaryJob = null;
  installCommentaryProfiles(available);
  rememberBookIfSaved();
}

async function pollCommentary(job, backend, available, publish, signal) {
  let retryOnOpen = true;
  try {
    while (!signal?.aborted) {
      const response = await fetch(`${backend}/api/commentary/${encodeURIComponent(job)}`, { signal });
      if (!response.ok) {
        retryOnOpen = response.status >= 500;
        break;
      }
      const result = await response.json();
      if (signal?.aborted) return;
      if (result.state === 'pending') {
        if (result.standard && !available.standard) {
          available = { ...available, standard: result.standard };
          await publish(available, true);
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
        continue;
      }
      retryOnOpen = false;
      if (result.state === 'complete') {
        available = {
          standard: result.standard ?? available.standard ?? { games: result.games, stats: result.stats },
          compact: result.compact,
        };
      }
      break;
    }
  } catch {}
  if (!signal?.aborted) await publish(available, false, retryOnOpen);
}

function waitForCommentary(job, signal) {
  return pollCommentary(job, BACKEND_BASE, profiles, (available, pending) => {
    if (job === commentaryJob) receiveCommentary(available, pending);
  }, signal);
}

function openCachedBook(saved, page = null) {
  loadStudy(saved.study, saved.fileName, saved.pdf, page);
  uploadController?.abort();
  activeLibraryId = saved.libraryId || null;
  installCommentaryProfiles(saved.profiles || {});
  const job = (activeLibraryId || saved.backend === BACKEND_BASE) ? saved.job : null;
  if (saved.requested || job || Object.keys(profiles).length) {
    showCommentary(job, activeLibraryId ? 'standard' : 'original');
  }
  if (job && activeLibraryId) watchLibraryCommentary(saved);
  else if (job) {
    uploadController = new AbortController();
    waitForCommentary(job, uploadController.signal);
  }
}

async function analyzePdf() {
  const fileInput = document.getElementById('pdfFile');
  const loading = document.getElementById('loadingStatus');
  const error = document.getElementById('errorStatus');

  if (!fileInput.files.length) { fileInput.click(); return; }
  const file = fileInput.files[0];
  const saveToLibrary = document.getElementById('saveToLibrary').checked;
  const condense = document.getElementById('condenseNotes').checked;
  showDuplicateBook(null);
  libraryStatus('');
  ++openingBookmark;
  importController?.abort();
  importController = new AbortController();
  const { signal } = importController;

  loading.classList.remove('hidden');
  error.classList.add('hidden');
  error.textContent = '';
  document.getElementById('importDetails').open = false;

  try {
    let data;
    let job = null;
    let requested = false;
    const namedPdf = /\.pdf$/i.test(file.name);
    const hasPdfHeader = !namedPdf && /^%PDF-\d\.\d/m.test(await file.slice(0, 1024).text());
    const isPdf = hasPdfHeader || !/\.json$/i.test(file.name);
    let libraryId = null;
    let libraryError = null;
    if (isPdf || saveToLibrary) {
      try {
        libraryId = await libraryFileId(file, isPdf);
        if (signal.aborted) return;
        const existing = await libraryEntry(libraryId);
        if (signal.aborted) return;
        if (existing) {
          showDuplicateBook(libraryId);
          return;
        }
      } catch (error) {
        libraryError = error;
      }
    }
    if (signal.aborted) return;
    if (!isPdf) {
      data = JSON.parse(await file.text());
    } else {
      const formData = new FormData();
      formData.append('file', file, hasPdfHeader ? `${file.name}.pdf` : file.name);
      requested = condense;
      if (requested) {
        formData.append('condense', 'true');
        formData.append('compact', 'true');
      }
      let response;
      try {
        response = await fetch(BACKEND_URL, { method: 'POST', body: formData, signal });
      } catch (netErr) {
        throw new Error(t('Brak połączenia z API pod adresem {base} ({error}). Sprawdź adres API w parametrze ?backend.', {
          base: BACKEND_BASE, error: netErr.message,
        }));
      }
      let body = null;
      try { body = await response.json(); } catch (_) {}
      if (!response.ok) {
        const detail = body && body.detail;
        throw new Error(typeof detail === 'string' ? serverText(detail) : t('API zwróciło HTTP {status}', { status: response.status }));
      }
      if (!body) throw new Error(t('Nieczytelna odpowiedź API.'));
      data = body;
      job = response.headers.get('X-Commentary-Job');
    }
    if (signal.aborted) return;
    if (!Array.isArray(data?.games)) throw new Error(t('Plik nie zawiera rozdziałów książki.'));
    if (!data.games.length && !data.book_pages?.length) {
      error.textContent = t('Plik nie zawiera rozpoznanych ruchów ani pozycji.');
      error.classList.remove('hidden');
    } else {
      assertStudy(data);
      const original = isPdf ? file.slice(0, file.size, 'application/pdf') : null;
      const sourceId = getBookmarkStudyId(data);
      const saved = {
        study: data, fileName: file.name, pdf: original, sourceId,
        profiles: {}, job, backend: BACKEND_BASE, requested,
      };
      if (saveToLibrary) {
        try {
          if (!libraryId) throw libraryError;
          await addLibraryBook(libraryId, saved);
        } catch (error) {
          if (error?.name === 'ConstraintError') {
            if (!signal.aborted) showDuplicateBook(libraryId);
            return;
          }
          if (!signal.aborted) showLibrarySaveError(error);
          libraryId = null;
        }
        if (libraryId && job) watchLibraryCommentary({ ...saved, libraryId });
        if (signal.aborted) return;
        if (libraryId) {
          libraryStatus('Książka zapisana w bibliotece.');
          if (document.getElementById('libraryDetails').open) refreshLibrary();
        }
      } else {
        libraryId = null;
      }
      displayStudy(data, file.name, original, null, sourceId);
      activeLibraryId = libraryId;
      uploadController?.abort();
      uploadController = new AbortController();
      if (requested) showCommentary(job, 'standard');
      if (job && !libraryId) waitForCommentary(job, uploadController.signal);
      rememberBookIfSaved();
      rememberRecentBook(libraryId);
    }
  } catch (err) {
    if (signal.aborted) return;
    document.getElementById('importDetails').open = true;
    error.textContent = t('Błąd importu · {message}', { message: err.message });
    error.classList.remove('hidden');
  } finally {
    if (!signal.aborted) loading.classList.add('hidden');
  }
}

window.loadStudy = loadStudy;
window.selectGame = selectGame;
window.goTo = goTo;
window.navBoard = navBoard;
window.returnToMainLine = returnToMainLine;
window.enterVariation = goTo;
window.playerState = () => ({
  gameIndex,
  currentId,
  fen: currentFen(),
  node: looseFen ? null : nodeById[currentId],
  alternatives: looseFen ? [] : alternativeIds(nodeById[currentId]),
});

function openImporter() {
  document.getElementById('importDetails').open = true;
  document.getElementById('pdfFile').focus();
}

for (const menu of document.querySelectorAll('details.menu')) {
  menu.addEventListener('toggle', () => {
    if (!menu.open) return;
    for (const other of document.querySelectorAll('details.menu[open]')) {
      if (other !== menu) other.open = false;
    }
  });
}
document.addEventListener('click', event => {
  for (const menu of document.querySelectorAll('details.menu[open]')) {
    if (!event.composedPath().includes(menu) && !event.target.closest('#emptyLibrary')) menu.open = false;
  }
});
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  const menu = document.querySelector('details.menu[open]');
  if (menu) {
    menu.open = false;
    menu.querySelector('summary').focus();
  }
});
const readerBoard = document.getElementById('myBoard');
const readerInput = createBoardInput(readerBoard, document.getElementById('readerPromotion'), {
  canPlay: () => Boolean(game && !readerMoveRequest && !readerTrial?.position.outcome),
  canSelect: (cell) => {
    const legal = readerTrial?.position.legal ?? readerLegal;
    return legal ? legal.some((move) => move.startsWith(cell.dataset.square))
      : cell.querySelector('img')?.dataset.piece[0] === (readerTrial?.position.turn || playTurn());
  },
  legalMoves: () => readerTrial?.position.legal ?? readerLegal,
  loadLegal: loadReaderLegal,
  play: playReaderMove,
});
document.getElementById('readerTurn').addEventListener('change', (event) => {
  const turn = event.target.value;
  resetReaderMoves();
  readerTurnChoice = turn;
  renderReaderBoard();
});
document.getElementById('returnBookPosition').addEventListener('click', returnToBookPosition);

const readerAnalysisToggle = document.getElementById('readerAnalysis');
const updateReaderAnalysis = createBoardAnalysis(
  document.getElementById('myBoard'), document.getElementById('readerAnalysisStatus'),
);
function syncReaderAnalysis() {
  const fen = game && currentFen();
  const ready = Boolean(fen && !document.body.classList.contains('training-open'));
  updateReaderAnalysis({
    fen, ready, enabled: ready && readerAnalysisToggle.checked, flipped: orientation === 'black',
    payload: () => ({ fen }),
  });
}
readerAnalysisToggle.addEventListener('change', syncReaderAnalysis);
document.addEventListener('readerlanguage', () => {
  if (!study) return;
  document.getElementById('tabBook').textContent = t(bookPages.size ? 'Tekst wybranej partii' : 'Tekst książki');
  renderSummary(study.summary);
  renderDebug(study.positions || []);
  renderBookContents();
  renderGameList();
  if (game) {
    renderBookText();
    renderGameHeader();
    if (bookPages.size) renderBookPage();
    renderMoveTree();
    renderIssues();
    renderPosition();
  } else if (bookPages.size) {
    renderBookPage();
  }
  updateCommentaryStatus();
  syncReaderAnalysis();
});

window.addEventListener('load', () => {
  try {
    const saved = new URLSearchParams(window.location.search).get('study');
    if (!saved) {
      restoreRecentBook().finally(resumeSession);
      return;
    }
    fetch(saved).then(r => r.json()).then(data => {
      if (!study && !importController) loadStudy(data, saved);
    }).catch(() => {
      if (study || importController) return;
      const status = document.getElementById('errorStatus');
      status.textContent = t('Nie udało się otworzyć zapisanego rozdziału.');
      status.classList.remove('hidden');
    }).finally(resumeSession);
  } catch (_) {}
});
