const fs = require('fs');
const path = require('path');
const assert = require('assert');
const { createHash } = require('crypto');
const { JSDOM, requestInterceptor } = require('jsdom');
const { Chess } = require('chess.js');

const FIXTURE = process.argv[2]
  || path.join(__dirname, '..', 'backend', 'tests', 'fixtures', 'qc_game_pages_8_10_study.json');

const BOOK_MAIN_LINE = ('e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e6 f3 Be7 Qd2 b5 g4 Bb7 O-O-O O-O '
  + 'h4 Nc6 Nxc6 Bxc6 g5 Nd7 Ne2 d5 Nd4 Bb7 Bh3 Ne5 Qe1 Nc4 f4 Nxe3 Qxe3 Qa5 Kb1 dxe4 Nxe6 Rfe8').split(' ');

const ORIGIN = 'http://study.test/';
const MIME = { '.js': 'application/javascript', '.css': 'text/css', '.png': 'image/png', '.json': 'application/json' };

const localFiles = requestInterceptor((request) => {
  if (request.url.startsWith(ORIGIN)) {
    const file = path.join(__dirname, decodeURIComponent(new URL(request.url).pathname));
    if (file.startsWith(__dirname) && fs.existsSync(file)) {
      return new Response(fs.readFileSync(file), {
        headers: { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' },
      });
    }
    return new Response('', { status: 404 });
  }
  return new Response('', { headers: { 'Content-Type': 'application/javascript' } });
});

let passed = 0;
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`  ok  ${name}`);
  } catch (err) {
    console.error(`FAIL  ${name}\n      ${err.message}`);
    process.exitCode = 1;
  }
}

function placement(fen) { return fen.split(' ')[0]; }

function boardPlacement(document) {
  const rows = [];
  for (let rank = 8; rank >= 1; rank -= 1) {
    let row = '';
    let empty = 0;
    for (const file of 'abcdefgh') {
      const img = document.querySelector(`#myBoard .square-${file}${rank} img`);
      const piece = img && img.getAttribute('data-piece');
      if (!piece) { empty += 1; continue; }
      if (empty) { row += empty; empty = 0; }
      row += piece[0] === 'w' ? piece[1] : piece[1].toLowerCase();
    }
    rows.push(row + (empty || ''));
  }
  return rows.join('/');
}

async function loadPage(restoredBookmarks = null, muted = false, { session = null, fetch = null } = {}) {
  const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
  const dom = new JSDOM(html, {
    url: `${ORIGIN}index.html${session ? '?study=/saved.json' : ''}`,
    runScripts: 'dangerously',
    resources: { interceptors: [localFiles] },
    pretendToBeVisual: true,
    beforeParse(window) {
      if (restoredBookmarks) window.localStorage.setItem('chessBookBookmarks.v1', restoredBookmarks);
      if (session) window.sessionStorage.setItem('chessReaderSession', session);
      if (fetch) window.fetch = fetch;
      if (muted) window.localStorage.setItem('chessReaderSoundMuted', 'true');
      window.playedSounds = [];
      window.HTMLMediaElement.prototype.play = function () {
        window.playedSounds.push(this.src.split('/').pop());
        return Promise.reject(new window.DOMException('Autoplay blocked', 'NotAllowedError'));
      };
      window.HTMLMediaElement.prototype.pause = () => {};
      Object.defineProperty(window.HTMLElement.prototype, 'offsetWidth', { get() { return 400; } });
      Object.defineProperty(window.HTMLElement.prototype, 'clientWidth', { get() { return 400; } });
      window.HTMLElement.prototype.scrollIntoView = () => {};
      window.scrollTo = () => {};
      window.TextDecoder = TextDecoder;
      window.alert = () => {};
    },
  });
  await new Promise((resolve) => {
    if (dom.window.document.readyState === 'complete') resolve();
    else dom.window.addEventListener('load', () => resolve());
  });
  return dom;
}

async function trainingChecks(study, second) {
  const dom = await loadPage();
  const w = dom.window;
  const soundFor = (san) => san.includes('x') ? 'piece-capture.mp3' : 'piece-placement.mp3';
  const $ = (id) => w.document.getElementById(id);
  const entries = () => JSON.parse(w.localStorage.getItem('chessBookBookmarks.v1'));
  const sourceId = (char) => 'pdf:' + char.repeat(64);
  const book = { ...study, source_id: sourceId('a') };
  const game = book.games[0];
  const byId = Object.fromEntries(game.nodes.map((node) => [node.id, node]));
  const nested = game.nodes.find((node) => !node.is_main && !node.is_null
    && !byId[node.parent]?.is_main && byId[node.parent]?.children.indexOf(node.id) > 0) || game.nodes.find(
    (node) => !node.is_main && !node.is_null && byId[node.parent]?.is_main && !byId[node.parent]?.is_null,
  );
  const trainingFen = () => $('trainingFen').textContent;
  const practiceButton = (row) => [...row.querySelectorAll('button')].find((button) => button.textContent === 'Przećwicz');
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  const waitFor = async (condition) => {
    const deadline = Date.now() + 2000;
    while (!condition()) {
      if (Date.now() >= deadline) throw new Error('Timed out waiting for the study player');
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
  };
  const levels = [1320, 1788, 2255, 2722, null].map((elo, id) => ({ id, elo, label: `Poziom ${id + 1}` }));
  const calls = [];
  let deferredEngine = null;
  let deferredHint = null;
  let failEngine = false;
  let delayEngine = false;
  let delayHint = false;
  let delayAnalysis = false;
  let delayRefinement = false;
  let deferredAnalysis;
  let deferredRefinement;

  w.fetch = async (url, options) => {
    if (!options.body) return Response.json({ name: 'Stockfish test', levels });
    const body = JSON.parse(options.body);
    calls.push(body);
    const start = body.fen.split(' ');
    if (body.turn) start[1] = body.turn;
    const chess = new Chess(start.join(' '));
    if (url.endsWith('/book-legal')) {
      return Response.json({ legal: chess.moves({ verbose: true }).map((move) => move.lan) });
    }
    const moves = [];
    function push(uci) {
      const number = chess.moveNumber();
      const { color, san } = chess.move(uci);
      moves.push({ number, color, san, uci });
    }
    for (const uci of body.moves || []) push(uci);
    if (url.endsWith('/analysis/stream')) {
      const suggestions = chess.moves({ verbose: true }).slice(0, 4)
        .map(({ from, to, promotion }) => from + to + (promotion || ''));
      const encoder = new TextEncoder();
      const result = new Response(new ReadableStream({
        start(controller) {
          const send = (depth, cp, moves) => controller.enqueue(encoder.encode(
            JSON.stringify({ depth, score: { cp, mate: null }, moves }) + '\n',
          ));
          const finish = () => {
            send(9, -80, suggestions.slice(1));
            controller.close();
          };
          send(1, 25, suggestions.slice(0, 1));
          if (delayRefinement && !delayAnalysis) deferredRefinement = finish;
          else finish();
        },
      }));
      if (!delayAnalysis) return result;
      delayAnalysis = false;
      return new Promise((resolve) => { deferredAnalysis = () => resolve(result); });
    }
    const engine = url.endsWith('/engine');
    let response;
    if (body.hint) {
      const { from, to, promotion, san } = chess.moves({ verbose: true })[0];
      response = Response.json({ uci: from + to + (promotion || ''), san });
    } else if (engine && failEngine) {
      response = Response.json({ detail: 'Kontrolowana awaria silnika' }, { status: 503 });
    } else {
      if (body.move || engine) {
        const { from, to, promotion } = chess.moves({ verbose: true })[0];
        push(body.move || from + to + (promotion || ''));
      }
      const legal = chess.moves({ verbose: true }).map(({ from, to, promotion }) => from + to + (promotion || ''));
      response = Response.json({
        fen: moves.length ? chess.fen() : start.join(' '), legal, moves, turn: chess.turn(),
        outcome: chess.isGameOver() ? { reason: 'Koniec', result: '1/2-1/2' } : null,
      });
    }
    if (body.hint && delayHint) return new Promise((resolve) => { deferredHint = () => resolve(response); });
    if (engine && delayEngine) return new Promise((resolve) => { deferredEngine = () => resolve(response); });
    return response;
  };

  w.loadStudy(book, 'books.pdf');
  w.goTo(nested.id);
  w.showTab('tree');
  $('saveBookmark').click();
  check('bookmarks preserve a variation, exact FEN and source context', () => {
    assert.strictEqual(entries()[0].fen, nested.fen);
    assert.strictEqual(entries()[0].sourceId, sourceId('a'));
    assert.ok(entries()[0].anchor.path.length);
    assert.strictEqual(entries()[0].view.tab, 'tree');
    assert.ok(entries()[0].history.moves.length);
    assert.match($('bookmarkStatus').textContent, /zapisana/);
    assert.ok($('saveBookmark').disabled);
  });

  w.loadStudy({ ...book, source_id: sourceId('b') }, 'other.pdf');
  w.goTo(nested.id);
  $('saveBookmark').click();
  const linked = $('bookText').querySelector('.dg[data-node]');
  linked.click();
  $('saveBookmark').click();
  w.goTo(Number(linked.dataset.node));
  $('saveBookmark').click();
  check('different books and diagram anchors keep separate bookmarks at the same FEN', () => {
    assert.strictEqual(entries().length, 4);
    assert.strictEqual(entries()[2].fen, entries()[3].fen);
    assert.notStrictEqual(entries()[2].sourceId, entries()[3].sourceId);
    assert.strictEqual(entries()[0].fen, entries()[1].fen);
    assert.strictEqual(entries()[0].anchor.diagram, null);
    assert.ok(entries()[1].anchor.diagram);
  });

  const standalone = structuredClone(second);
  standalone.games[1].content = [
    { type: 'diagram', node: 0, page: 4, index: 2, role: 'unlinked', fen: standalone.games[1].start_fen },
    { type: 'diagram', page: 4, index: 3, role: 'unlinked', fen: standalone.games[1].start_fen },
  ];
  w.loadStudy(standalone, 'workbook.json');
  w.selectGame(1);
  const diagrams = $('bookText').querySelectorAll('.dg');
  diagrams[0].click();
  $('saveBookmark').click();
  diagrams[1].click();
  $('saveBookmark').click();
  check('a standalone diagram preserves its identity and an unknown turn', () => {
    assert.strictEqual(entries()[0].activeColor, null);
    assert.strictEqual(entries()[0].history, null);
    assert.strictEqual(entries()[0].diagramLabel, 'Diagram 3');
    assert.strictEqual(entries()[1].diagramLabel, 'Diagram 2');
  });

  const reloaded = await loadPage(w.localStorage.getItem('chessBookBookmarks.v1'));
  const d = reloaded.window.document;
  const savedRow = d.querySelector('#bookmarkList li:last-child');
  savedRow.querySelector('button').click();
  check('a refreshed player opens the saved position without a book or backend', () => {
    assert.ok(d.getElementById('studyArea').classList.contains('hidden'));
    assert.strictEqual(d.getElementById('trainingFen').textContent, nested.fen);
    assert.strictEqual(d.getElementById('trainingHeading').textContent, 'Zapisana pozycja');
  });
  d.getElementById('trainingBack').click();
  practiceButton(savedRow).click();
  check('a missing book gives a message and keeps the bookmarked board visible', () => {
    assert.match(d.getElementById('trainingStatus').textContent, /Wczytaj książkę/);
    assert.strictEqual(d.getElementById('trainingFen').textContent, nested.fen);
    assert.ok(d.getElementById('trainingStart').classList.contains('hidden'));
  });
  d.getElementById('trainingBack').click();
  reloaded.window.loadStudy(book);
  savedRow.querySelector('button').click();
  check('a reimport restores the original branch with its exact FEN', () => {
    assert.strictEqual(reloaded.window.playerState().fen, nested.fen);
    assert.strictEqual(reloaded.window.playerState().currentId, nested.id);
    assert.ok(!d.getElementById('variationBar').classList.contains('hidden'));
    assert.ok(!d.getElementById('moveTree').classList.contains('hidden'));
  });
  reloaded.window.close();

  $('bookmarkList').querySelector('button').click();
  check('opening a standalone diagram restores the marked diagram and its setup asks for both colors', () => {
    assert.strictEqual($('bookText').querySelector('.dg.current').dataset.diagram, '1');
    $('playBook').click();
    assert.ok(!$('trainingTurnLabel').classList.contains('hidden'));
    assert.strictEqual($('trainingColor').value, '');
    assert.ok($('trainingStart').disabled);
    $('trainingBack').click();
  });

  w.loadStudy(book);
  const fork = game.nodes.find((node) => !node.is_main && node.children.length > 1
    && node.children.every((id) => !byId[id].is_null));
  const [bookMove, alternate] = fork.children.map((id) => byId[id]);
  const reply = byId[bookMove.children[0]];
  const chooseColor = (color) => {
    $('trainingColor').value = color;
    $('trainingColor').dispatchEvent(new w.Event('change'));
    $('trainingStart').click();
  };
  const playMove = (uci) => {
    for (const square of [uci.slice(0, 2), uci.slice(2, 4)]) {
      $('trainingBoard').querySelector(`button[data-square="${square}"]`).click();
    }
  };
  const practiceLatest = () => practiceButton($('bookmarkList').firstElementChild).click();
  w.goTo(fork.id);
  $('saveBookmark').click();
  practiceLatest();
  check('bookmark practice starts at the saved variation and asks for a colour', () => {
    assert.strictEqual(trainingFen(), fork.fen);
    assert.strictEqual($('trainingColor').value, '');
    assert.ok($('trainingStart').disabled);
    assert.ok(!$('trainingAnalysisControls').classList.contains('hidden'));
    assert.ok(!$('trainingAnalysis').checked);
  });
  chooseColor(bookMove.color);
  await waitFor(() => $('trainingBoard').classList.contains('is-playable'));
  $('trainingAnalysis').click();
  await waitFor(() => $('trainingBoard').querySelector('.hint-arrow'));
  check('optional Stockfish analysis in practice uses the bookmarked position', () => {
    assert.strictEqual(calls.at(-1).fen, fork.fen);
    assert.ok(!$('trainingBoard').parentElement.querySelector('.board-evaluation').hidden);
    $('trainingAnalysis').click();
    assert.ok(!$('trainingBoard').querySelector('.hint-arrow'));
  });
  const beforeIllegal = $('trainingStatus').textContent;
  w.playedSounds.length = 0;
  const legalMoves = new Chess(fork.fen).moves({ verbose: true });
  const from = bookMove.uci.slice(0, 2);
  const invalid = [...$('trainingBoard').querySelectorAll('[data-square]')].find(({ dataset: { square } }) =>
    square !== from && !legalMoves.some((move) => move.from === from && move.to === square));
  playMove(from + invalid.dataset.square);
  check('an illegal practice move leaves the piece in place without a message', () => {
    assert.strictEqual(trainingFen(), fork.fen);
    assert.strictEqual($('trainingStatus').textContent, beforeIllegal);
    assert.ok($('trainingBoard').querySelector(`[data-square="${from}"] img`));
  });
  playMove(alternate.uci);
  check('a different legal move at the fork preserves the bookmarked position', () => {
    assert.match($('trainingStatus').textContent, /Inny ruch niż w książce/);
    assert.strictEqual(trainingFen(), fork.fen);
    assert.deepStrictEqual(w.playedSounds, []);
  });
  $('showHint').click();
  check('practice hint shows the book move and keeps the same position', () => {
    assert.match($('hintText').textContent, new RegExp(bookMove.san));
    assert.ok($('trainingBoard').querySelector('.hint-arrow').dataset.moves.endsWith(bookMove.uci));
    assert.strictEqual(trainingFen(), fork.fen);
  });
  playMove(bookMove.uci);
  assert.strictEqual(trainingFen(), bookMove.fen);
  $('trainingRestart').click();
  await waitFor(() => $('trainingBoard').classList.contains('is-playable'));
  check('restart restores the bookmark and clears any pending reply and hint', () => {
    assert.strictEqual(trainingFen(), fork.fen);
    assert.ok(!$('trainingBoard').querySelector('.hint-arrow'));
  });
  playMove(bookMove.uci);
  await waitFor(() => trainingFen() === reply.fen);
  check('the automatic book reply completes the variation at its leaf', () => {
    assert.match($('trainingStatus').textContent, /Linia ukończona/);
    assert.ok(!$('trainingBoard').classList.contains('is-playable'));
    assert.deepStrictEqual(w.playedSounds, [soundFor(bookMove.san), soundFor(bookMove.san), soundFor(reply.san)]);
  });
  $('trainingBack').click();
  practiceLatest();
  chooseColor(reply.color);
  await waitFor(() => $('trainingBoard').classList.contains('is-playable'));
  check('choosing the other colour lets the book play first', () => {
    assert.strictEqual(trainingFen(), bookMove.fen);
    playMove(reply.uci);
    assert.strictEqual(trainingFen(), reply.fen);
    assert.match($('trainingStatus').textContent, /Linia ukończona/);
  });
  $('trainingBack').click();
  w.goTo(reply.id);
  $('saveBookmark').click();
  practiceLatest();
  check('a bookmarked leaf reports that no further moves are available', () => {
    assert.match($('trainingStatus').textContent, /Brak dalszych ruchów/);
    assert.ok($('trainingStart').classList.contains('hidden'));
  });
  $('trainingBack').click();

  w.goTo(game.root);
  const original = JSON.stringify(book.games);
  const originalFen = w.playerState().fen;
  $('playBook').click();
  await settle();
  check('the unrestricted opponent level has no Elo estimate', () => {
    const options = $('trainingLevel').options;
    assert.strictEqual(options[3].textContent, 'Poziom 4 (ok. 2722 Elo UCI)');
    assert.strictEqual(options[4].textContent, 'Poziom 5');
  });
  $('trainingColor').value = 'b';
  $('trainingColor').dispatchEvent(new w.Event('change'));
  w.playedSounds.length = 0;
  $('trainingStart').click();
  $('trainingStart').click();
  await settle();
  check('Stockfish moves first when the player chooses Black', () => {
    assert.strictEqual($('trainingSan').children.length, 1);
    assert.match($('trainingStatus').textContent, /Twój ruch · Czarne/);
    assert.notStrictEqual(trainingFen(), originalFen);
    assert.strictEqual(calls.at(-1).level, 0);
    assert.deepStrictEqual(w.playedSounds, ['piece-placement.mp3']);
  });

  $('hintProfile').value = 'deep';
  $('hintProfile').dispatchEvent(new w.Event('change'));
  const beforeHint = trainingFen();
  $('showHint').click();
  await settle();
  check('a hint uses its own profile, shows an arrow and leaves FEN and SAN unchanged', () => {
    assert.strictEqual(calls.at(-1).hint, 'deep');
    assert.ok($('trainingBoard').querySelector('.hint-arrow'));
    assert.strictEqual(trainingFen(), beforeHint);
    assert.strictEqual($('trainingSan').children.length, 1);
  });

  $('showHint').click();
  delayHint = true;
  $('showHint').click();
  const chess = new Chess(beforeHint);
  const playerMove = chess.moves({ verbose: true })[0];
  failEngine = true;
  for (const square of [playerMove.from, playerMove.to]) w.document.querySelector(`#trainingBoard button[data-square="${square}"]`).click();
  await settle();
  deferredHint();
  await settle();
  check('a stale hint after a move is discarded and a failed reply preserves the played move', () => {
    assert.ok(!$('trainingBoard').querySelector('.hint-arrow'));
    assert.strictEqual($('trainingSan').children.length, 2);
    assert.match($('trainingStatus').textContent, /Kontrolowana awaria/);
    assert.deepStrictEqual(w.playedSounds, ['piece-placement.mp3', soundFor(playerMove.san)]);
  });

  failEngine = false;
  delayEngine = true;
  $('trainingRetry').click();
  const oldReply = deferredEngine;
  delayEngine = false;
  $('trainingRestart').click();
  await settle();
  const afterRestart = trainingFen();
  oldReply();
  await settle();
  check('a stale engine response cannot add a move after restart', () => {
    assert.strictEqual(trainingFen(), afterRestart);
    assert.strictEqual($('trainingSan').children.length, 1);
    assert.strictEqual(calls.at(-1).moves.length, 0);
  });

  delayEngine = true;
  $('trainingRestart').click();
  const previousLevelReply = deferredEngine;
  delayEngine = false;
  $('trainingLevel').value = '4';
  $('trainingLevel').dispatchEvent(new w.Event('change'));
  await settle();
  const afterLevelChange = trainingFen();
  previousLevelReply();
  await settle();
  check('changing level during the engine turn replaces the pending request', () => {
    assert.strictEqual(calls.at(-1).level, 4);
    assert.strictEqual(trainingFen(), afterLevelChange);
    assert.strictEqual($('trainingSan').children.length, 1);
  });

  $('trainingAnalysis').click();
  await waitFor(() => $('trainingBoard').querySelector('.hint-arrow'));
  w.playedSounds.length = 0;
  $('trainingPrev').click();
  check('reviewing the initial position immediately clears live arrows and locks play', () => {
    assert.strictEqual(trainingFen(), originalFen);
    assert.strictEqual($('trainingSan').children.length, 1);
    assert.ok(!$('trainingBoard').querySelector('.hint-arrow, button[data-square]'));
    assert.ok($('trainingPrev').disabled);
  });
  await waitFor(() => $('trainingBoard').querySelector('.hint-arrow'));
  $('trainingNext').click();
  await waitFor(() => $('trainingBoard').querySelector('.hint-arrow'));
  $('trainingAnalysis').click();
  check('going forward resumes play and switching analysis off clears the analysis arrows', () => {
    assert.strictEqual(trainingFen(), afterLevelChange);
    assert.ok($('trainingBoard').querySelector('button.is-source'));
    assert.ok(!$('trainingBoard').querySelector('.hint-arrow'));
    assert.deepStrictEqual(w.playedSounds, ['piece-placement.mp3', 'piece-placement.mp3']);
  });

  delayEngine = true;
  const nextMove = new Chess(afterLevelChange).moves({ verbose: true })[0];
  for (const square of [nextMove.from, nextMove.to]) {
    w.document.querySelector(`#trainingBoard button[data-square="${square}"]`).click();
  }
  await settle();
  const interruptedReply = deferredEngine;
  $('trainingPrev').click();
  assert.strictEqual(trainingFen(), afterLevelChange);
  assert.strictEqual($('trainingSan').children.length, 2);
  delayEngine = false;
  $('trainingNext').click();
  await settle();
  const resumedFen = trainingFen();
  interruptedReply();
  await settle();
  check('reviewing during the engine turn preserves the submitted move and resumes with one reply', () => {
    assert.strictEqual($('trainingSan').children.length, 3);
    assert.strictEqual(trainingFen(), resumedFen);
    assert.match($('trainingStatus').textContent, /Twój ruch · Czarne/);
  });

  $('trainingSan').querySelector('button').click();
  const choices = new Chess(afterLevelChange).moves({ verbose: true });
  const alternative = choices.find((move) => move.lan !== nextMove.lan);
  const squares = $('trainingBoard').querySelectorAll('button[data-square]');
  const illegalTarget = [...squares].find(({ dataset: { square } }) => square !== alternative.from
    && !choices.some((move) => move.from === alternative.from && move.to === square));
  const clickSquare = (square) => $('trainingBoard').querySelector(`button[data-square="${square}"]`).click();
  clickSquare(alternative.from);
  illegalTarget.click();
  check('an illegal move during review leaves the entire recorded game intact', () => {
    assert.strictEqual(trainingFen(), afterLevelChange);
    assert.strictEqual($('trainingSan').children.length, 3);
    assert.ok(!$('trainingBoard').querySelector('.is-selected'));
  });
  delayEngine = true;
  clickSquare(alternative.from);
  clickSquare(alternative.to);
  await settle();
  check('a legal move during review replaces the continuation and starts an engine reply', () => {
    assert.strictEqual($('trainingSan').children.length, 2);
    assert.ok($('trainingSan').lastElementChild.textContent.endsWith(` ${alternative.san}`));
    assert.deepStrictEqual(calls.at(-1).moves.slice(1), [alternative.lan]);
    assert.match($('trainingStatus').textContent, /Stockfish myśli/);
    assert.ok($('trainingNext').disabled);
  });
  delayEngine = false;
  deferredEngine();
  await settle();
  assert.strictEqual($('trainingSan').children.length, 3);

  $('trainingBack').click();
  check('training leaves the source tree and reader position unchanged', () => {
    assert.strictEqual(w.playerState().fen, originalFen);
    assert.strictEqual(JSON.stringify(book.games), original);
    assert.ok($('trainingPanel').classList.contains('hidden'));
  });

  delayAnalysis = true;
  delayRefinement = true;
  $('readerAnalysis').click();
  await waitFor(() => deferredAnalysis);
  $('btnNext').click();
  const readerArrows = () => $('myBoard').querySelector('.hint-arrow')?.dataset.moves;
  await waitFor(readerArrows);
  const firstArrows = readerArrows();
  assert.match($('readerAnalysisStatus').textContent, /Głębokość 1$/);
  assert.match($('boardWrap').querySelector('.board-evaluation').getAttribute('aria-label'), /Białe/);
  await waitFor(() => deferredRefinement);
  deferredRefinement();
  await waitFor(() => readerArrows() && readerArrows() !== firstArrows);
  const currentArrows = readerArrows();
  check('deeper analysis refreshes the visible suggestions for the same position', () => {
    assert.ok(currentArrows);
    assert.match($('readerAnalysisStatus').textContent, /Głębokość 9$/);
    assert.match($('boardWrap').querySelector('.board-evaluation').getAttribute('aria-label'), /Czarne/);
  });
  deferredAnalysis();
  await settle();
  check('reader analysis discards a late result for the previous FEN', () => {
    assert.notStrictEqual(w.playerState().fen, originalFen);
    assert.strictEqual(readerArrows(), currentArrows);
  });
  $('readerAnalysis').click();
  const callCount = calls.length;
  $('btnPrev').click();
  await new Promise((resolve) => setTimeout(resolve, 150));
  check('switching reader analysis off prevents requests on later positions', () => {
    assert.ok(!$('myBoard').querySelector('.hint-arrow'));
    assert.ok($('boardWrap').querySelector('.board-evaluation').hidden);
    assert.strictEqual(calls.length, callCount);
  });

  const numberOfBookmarks = entries().length;
  const firstRow = $('bookmarkList').firstElementChild;
  $('bookmarksDetails').open = true;
  firstRow.querySelector('[data-bookmark-rename]').click();
  const openWhileRenaming = $('bookmarksDetails').open;
  $('bookmarkName').value = 'Mój diagram';
  $('bookmarkName').form.querySelector('.study-primary').click();
  check('the bookmark menu stays open while a bookmark is renamed', () => {
    assert.ok(openWhileRenaming);
    assert.ok($('bookmarksDetails').open);
    w.document.body.click();
    assert.ok(!$('bookmarksDetails').open);
  });
  w.confirm = () => false;
  $('bookmarkList').firstElementChild.querySelector('button:last-child').click();
  check('rename persists and deleting a bookmark requires confirmation', () => {
    assert.strictEqual(entries()[0].name, 'Mój diagram');
    w.confirm = () => true;
    $('bookmarkList').firstElementChild.querySelector('button:last-child').click();
    assert.strictEqual(entries().length, numberOfBookmarks - 1);
  });
  w.close();
}

async function positionBackend(url, options) {
  const body = JSON.parse(options.body);
  const start = body.fen.split(' ');
  if (body.turn) start[1] = body.turn;
  const chess = new Chess(start.join(' '));
  const moves = [...(body.moves ?? []), body.move].filter(Boolean).map((uci) => {
    const color = chess.turn();
    const number = chess.moveNumber();
    const move = chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    return { uci, san: move.san, color, number };
  });
  return Response.json({
    fen: chess.fen(), turn: chess.turn(), moves, outcome: null,
    legal: chess.moves({ verbose: true }).map((move) => move.lan),
  });
}

async function ownMoveChecks(study) {
  const dom = await loadPage();
  const w = dom.window;
  const $ = (id) => w.document.getElementById(id);
  const square = (name) => w.document.querySelector(`#myBoard button[data-square="${name}"]`);
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  const press = (key, target = w.document) => target.dispatchEvent(
    new w.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  const fen = () => placement(w.playerState().fen);
  w.fetch = positionBackend;
  const play = async (from, to) => {
    for (const name of [from, to]) {
      square(name).dispatchEvent(new w.MouseEvent('pointerdown', { bubbles: true }));
      square(name).click();
    }
    for (let i = 0; i < 5; i++) await settle();
  };

  const game = study.games[0];
  w.loadStudy({ ...study, games: [{ ...game, side_to_move_known: false }] });
  w.goTo(game.root);
  const start = fen();
  await play('d2', 'd4');
  const first = fen();
  check('pieces move before any book move is replayed, even if the side is not marked', () => {
    assert.notStrictEqual(first, start);
    assert.ok(!$('returnBookPosition').hidden);
  });
  await play('g8', 'f6');
  const second = fen();

  w.playedSounds.length = 0;
  press('ArrowLeft', square('f6'));
  const back = fen();
  press('ArrowLeft');
  const origin = fen();
  press('ArrowLeft');
  press('ArrowUp');
  press('ArrowDown');
  press('Escape');
  check('arrows step back through the reader\'s own moves and stop where they began', () => {
    assert.deepStrictEqual([back, origin, fen()], [first, start, start]);
    assert.ok($('btnPrev').disabled && $('btnFirst').disabled && !$('btnNext').disabled);
    assert.ok(!$('returnBookPosition').hidden);
    assert.strictEqual(w.playedSounds.length, 2);
  });
  press('ArrowRight');
  const forward = fen();
  $('btnLast').click();
  check('forward arrows restore the reader\'s own moves', () => {
    assert.deepStrictEqual([forward, fen()], [first, second]);
    assert.ok($('btnNext').disabled && $('btnLast').disabled);
  });
  press('Enter', square('e7'));
  const beforeKeys = fen();
  press('ArrowLeft', square('e7'));
  check('keyboard players still move between squares with the arrows', () => {
    assert.strictEqual(fen(), beforeKeys);
    assert.strictEqual(w.document.activeElement, square('d7'));
  });
  $('btnPrev').click();
  await play('e7', 'e6');
  check('a new move after stepping back replaces the moves ahead', () => {
    assert.ok($('btnNext').disabled);
    assert.match($('moveLabel').textContent, /e6/);
  });
  $('returnBookPosition').click();
  let release;
  w.fetch = async (url, options) => {
    if (JSON.parse(options.body).move) await new Promise((resolve) => { release = resolve; });
    return positionBackend(url, options);
  };
  await play('d2', 'd4');
  press('ArrowRight');
  press('ArrowLeft');
  release();
  await settle();
  await settle();
  check('an arrow pressed before the first own move is confirmed does not leave it', () => {
    assert.strictEqual(fen(), first);
    assert.ok(!$('returnBookPosition').hidden);
  });
  press('ArrowLeft');
  check('the arrows then step through that own move', () => {
    assert.strictEqual(fen(), start);
    assert.ok(!$('returnBookPosition').hidden);
  });
  w.fetch = positionBackend;
  $('returnBookPosition').click();
  press('ArrowRight');
  check('after returning to the book the arrows follow the book again', () => {
    assert.ok($('returnBookPosition').hidden);
    assert.strictEqual(w.playerState().currentId, game.nodes.find((node) => node.id === game.root).children[0]);
  });

  const lone = { ...game, side_to_move_known: false, content: [],
    nodes: [{ ...game.nodes.find((node) => node.id === game.root), children: [] }] };
  w.loadStudy({ ...study, games: [lone] });
  check('an unknown side starts with the choice shown and White selected', () => {
    assert.ok(!$('readerTurnLabel').hidden);
    assert.strictEqual($('readerTurn').value, 'w');
  });
  $('readerTurn').value = 'b';
  $('readerTurn').dispatchEvent(new w.Event('change'));
  await play('e7', 'e5');
  check('the chosen side moves first when the book does not say', () => {
    assert.notStrictEqual(fen(), start);
  });
  w.close();
}

async function refreshChecks(study) {
  const levels = [1320, 1788, 2255, 2722, null].map((elo, id) => ({ id, elo, label: `Poziom ${id + 1}` }));
  let served = study;
  const fetch = async (url, options) => {
    if (String(url).endsWith('/saved.json')) return Response.json(served);
    if (!options.body) return Response.json({ name: 'Stockfish test', levels });
    const body = JSON.parse(options.body);
    if (url.endsWith('/engine')) {
      const { legal } = await (await positionBackend(url, options)).json();
      return positionBackend(url, { body: JSON.stringify({ ...body, move: legal[0] }) });
    }
    return positionBackend(url, options);
  };
  const waitFor = async (condition) => {
    const deadline = Date.now() + 2000;
    while (!condition()) {
      if (Date.now() >= deadline) throw new Error('Timed out waiting for the refreshed page');
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
  };
  const open = async (session) => {
    const { window: w } = await loadPage(null, false, { session, fetch });
    const $ = (id) => w.document.getElementById(id);
    const play = async (board, from, to) => {
      for (const name of [from, to]) w.document.querySelector(`#${board} button[data-square="${name}"]`).click();
      await new Promise((resolve) => setTimeout(resolve, 30));
    };
    return { w, $, play };
  };
  const refresh = async (page) => {
    page.w.dispatchEvent(new page.w.Event('pagehide'));
    const session = page.w.sessionStorage.getItem('chessReaderSession');
    page.w.close();
    const next = await open(session);
    await waitFor(() => !next.$('studyArea').classList.contains('hidden'));
    await new Promise((resolve) => setTimeout(resolve, 30));
    return next;
  };

  const game = study.games[0];
  const later = game.nodes.find((node) => node.is_main && node.move_number === 5 && node.color === 'b');
  let page = await open('{}');
  await waitFor(() => !page.$('studyArea').classList.contains('hidden'));
  page.w.goTo(later.id);
  page.$('tabTree').click();
  await page.play('myBoard', 'a2', 'a3');
  await page.play('myBoard', 'h7', 'h6');
  page.$('btnPrev').click();
  const own = page.w.playerState().fen;
  page = await refresh(page);
  check('a refresh keeps the tab, the book position and the reader\'s own line', () => {
    assert.strictEqual(page.w.playerState().currentId, later.id);
    assert.strictEqual(page.w.playerState().fen, own);
    assert.match(page.$('moveLabel').textContent, /a3/);
    assert.ok(page.$('tabTree').classList.contains('active'));
    page.$('btnNext').click();
    assert.match(page.$('moveLabel').textContent, /h6/);
  });
  page.$('returnBookPosition').click();
  check('a refreshed own line still returns to its book position', () => {
    assert.strictEqual(page.w.playerState().fen, later.fen);
  });

  page.$('playBook').click();
  await waitFor(() => !page.$('trainingStart').disabled);
  page.$('trainingLevel').value = '3';
  page.$('trainingLevel').dispatchEvent(new page.w.Event('change'));
  page.$('trainingStart').click();
  await waitFor(() => page.$('trainingHeading').textContent === 'Partia ze Stockfishem');
  await page.play('trainingBoard', 'a2', 'a3');
  await waitFor(() => page.$('trainingSan').children.length === 2);
  const played = [page.$('trainingSan').textContent, page.$('trainingFen').textContent];
  page = await refresh(page);
  check('a refresh keeps the game with its moves and level', () => {
    assert.ok(!page.$('trainingPanel').classList.contains('hidden'));
    assert.deepStrictEqual([page.$('trainingSan').textContent, page.$('trainingFen').textContent], played);
    assert.strictEqual(page.$('trainingLevel').value, '3');
    page.$('trainingPrev').click();
    assert.notStrictEqual(page.$('trainingFen').textContent, played[1]);
    page.$('trainingNext').click();
  });
  await page.play('trainingBoard', 'b2', 'b3');
  await waitFor(() => page.$('trainingSan').children.length === 4);
  check('the refreshed game goes on from the same position', () => {
    assert.ok(page.$('trainingSan').textContent.startsWith(played[0]));
  });
  page.$('trainingBack').click();
  check('leaving a refreshed game returns to the book position', () => {
    assert.ok(page.$('trainingPanel').classList.contains('hidden'));
    assert.strictEqual(page.w.playerState().currentId, later.id);
  });

  page.w.goTo(game.root);
  page.$('saveBookmark').click();
  [...page.$('bookmarkList').querySelectorAll('button')].find((button) => button.textContent === 'Przećwicz').click();
  await waitFor(() => page.$('trainingHeading').textContent === 'Ćwiczenie pamięciowe');
  page.$('trainingColor').value = 'w';
  page.$('trainingColor').dispatchEvent(new page.w.Event('change'));
  page.$('trainingStart').click();
  await new Promise((resolve) => setTimeout(resolve, 30));
  await page.play('trainingBoard', 'e2', 'e4');
  await waitFor(() => page.$('trainingFen').textContent.includes(' w '));
  const practised = page.$('trainingFen').textContent;
  page = await refresh(page);
  check('a refresh keeps the practised line where it was', () => {
    assert.strictEqual(page.$('trainingHeading').textContent, 'Ćwiczenie pamięciowe');
    assert.strictEqual(page.$('trainingFen').textContent, practised);
  });
  await page.play('trainingBoard', 'g1', 'f3');
  check('the refreshed exercise accepts the next book move', () => {
    assert.notStrictEqual(page.$('trainingFen').textContent, practised);
  });
  page.$('trainingBack').click();
  page.w.goTo(later.id);
  served = { ...study, source_id: 'pdf:' + 'd'.repeat(64) };
  page = await refresh(page);
  check('a position saved for one book is not applied to another', () => {
    assert.strictEqual(page.w.playerState().currentId, game.root);
  });
  page.w.close();
}

async function main() {
  const study = JSON.parse(fs.readFileSync(FIXTURE, 'utf8'));
  const dom = await loadPage();
  const { window } = dom;
  const { document } = window;
  const $ = (id) => document.getElementById(id);
  const click = (el) => el.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
  const key = (k) => document.dispatchEvent(new window.KeyboardEvent('keydown', { key: k, bubbles: true }));
  const state = () => window.playerState();

  console.log(`Study player test on ${path.basename(FIXTURE)}`);

  check('the shared local board renderer loads with the reader', () => {
    assert.strictEqual(typeof window.paintBoard, 'function');
    assert.strictEqual(typeof window.loadStudy, 'function');
    assert.ok($('studyArea').classList.contains('hidden'));
  });

  check('each asset is requested by its content, so a browser never runs an outdated copy', () => {
    const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
    const assets = [...html.matchAll(/(?:src|href)="([\w-]+\.(?:js|css))(?:\?v=(\w+))?"/g)];
    assert.ok(assets.length >= 11);
    for (const [, file, version] of assets) {
      const hash = createHash('sha256').update(fs.readFileSync(path.join(__dirname, file))).digest('hex');
      assert.strictEqual(version, hash.slice(0, 8), `set ?v=${hash.slice(0, 8)} for ${file} in index.html`);
    }
  });

  check('loadStudy shows the game from the PDF', () => {
    assert.strictEqual(window.loadStudy(study), true);
    assert.ok(!$('studyArea').classList.contains('hidden'));
    assert.strictEqual($('gameTitle').textContent, 'Nigel Short – Ljubomir Ljubojevic');
    assert.strictEqual($('gameList').querySelectorAll('button').length, study.games.length);
    assert.match($('gameBadges').textContent, /96\/96 ruchów odtworzonych/);
    assert.match($('gameBadges').textContent, /7\/7 diagramów potwierdzonych/);
    assert.match($('summaryBar').textContent, /Odczyt bez modelu językowego/);
  });

  const game = study.games[0];
  const nodes = Object.fromEntries(game.nodes.map((n) => [n.id, n]));

  check('every backend position is confirmed by chess.js', () => {
    let checked = 0;
    for (const node of game.nodes) {
      if (node.parent === null) continue;
      const parent = nodes[node.parent];
      if (node.is_null) {
        assert.strictEqual(placement(node.fen), placement(parent.fen), node.label);
        assert.notStrictEqual(node.fen.split(' ')[1], parent.fen.split(' ')[1], node.label);
        continue;
      }
      const chess = new Chess(parent.fen);
      const move = chess.move(node.san);
      assert.strictEqual(move.from + move.to, node.uci.slice(0, 4), node.label);
      assert.strictEqual(placement(chess.fen()), placement(node.fen), node.label);
      checked += 1;
    }
    assert.strictEqual(checked, 96);
  });

  check('the board starts at the initial position', () => {
    assert.strictEqual(state().currentId, game.root);
    assert.strictEqual(boardPlacement(document), 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR');
    assert.strictEqual($('moveLabel').textContent, 'Pozycja początkowa');
    assert.ok($('btnPrev').disabled && !$('btnNext').disabled);
  });

  check('→ steps through the whole main line exactly as the book prints it', () => {
    const chess = new Chess();
    const played = [];
    for (let i = 0; i < BOOK_MAIN_LINE.length; i += 1) {
      click($('btnNext'));
      const { node } = state();
      assert.ok(node.is_main, `step ${i + 1} left the main line`);
      played.push(node.san);
      chess.move(BOOK_MAIN_LINE[i]);
      assert.strictEqual(boardPlacement(document), placement(chess.fen()), `board after ${node.label}`);
      assert.ok($('variationBar').classList.contains('hidden'), 'side-line bar must stay hidden');
    }
    assert.deepStrictEqual(played, BOOK_MAIN_LINE);
    assert.deepStrictEqual(window.playedSounds, BOOK_MAIN_LINE.map((san) =>
      san.includes('x') ? 'piece-capture.mp3' : 'piece-placement.mp3'));
    assert.strictEqual($('moveLabel').textContent, '21...Rfe8?');
    assert.ok($('btnNext').disabled, 'end of the main line on these pages');
  });

  $('muteMoveSound').click();
  const muted = window.localStorage.getItem('chessReaderSoundMuted');
  const soundCount = window.playedSounds.length;
  $('btnFirst').click();
  $('btnNext').click();
  const mutedPage = await loadPage(null, muted === 'true');
  check('mute suppresses playback and persists across page loads', () => {
    assert.strictEqual(muted, 'true');
    assert.strictEqual(state().node.san, 'e4');
    assert.strictEqual(window.playedSounds.length, soundCount);
    const restored = mutedPage.window.document.getElementById('muteMoveSound');
    assert.strictEqual(restored.getAttribute('aria-pressed'), 'true');
    restored.click();
    assert.strictEqual(mutedPage.window.localStorage.getItem('chessReaderSoundMuted'), 'false');
  });
  mutedPage.window.close();
  $('muteMoveSound').click();
  $('btnLast').click();

  check('← and ⏮ go back; the keyboard works too', () => {
    window.playedSounds.length = 0;
    click($('btnPrev'));
    assert.strictEqual(state().node.label, '21.Nxe6');
    key('ArrowLeft');
    assert.strictEqual(state().node.label, '20...dxe4');
    key('ArrowRight');
    assert.strictEqual(state().node.label, '21.Nxe6');
    click($('btnFirst'));
    assert.strictEqual(state().currentId, game.root);
    click($('btnLast'));
    assert.strictEqual(state().node.label, '21...Rfe8');
    assert.deepStrictEqual(window.playedSounds, [
      'piece-placement.mp3', 'piece-capture.mp3', 'piece-capture.mp3',
    ]);
  });

  const byLabel = (label, parentLabel) => game.nodes.find(
    (n) => n.label === label && (!parentLabel || nodes[n.parent].label === parentLabel),
  );

  check('a side line is offered at its branch point and can be entered', () => {
    window.goTo(byLabel('13...Nd7').id);
    assert.ok(!$('altBar').classList.contains('hidden'));
    const chip = $('altChips').querySelector('.alt-chip');
    assert.match(chip.textContent, /^14\.h5 Ne5 15\.f4/);
    click(chip);
    assert.strictEqual(state().node.label, '14.h5');
    assert.strictEqual(state().node.is_main, false);
    assert.ok(!$('variationBar').classList.contains('hidden'));
    assert.match($('variationLabel').textContent, /^po 13\.\.\.Nd7: 14\.h5 Ne5 15\.f4 Ng4 16\.Rg1 Nxe3 17\.Qxe3/);
    assert.strictEqual($('noteLead').textContent, 'Even the crude:');
  });

  check('→ follows the side line, not the game, and the board shows it', () => {
    const chess = new Chess(byLabel('13...Nd7').fen);
    chess.move('h5');
    const line = ['Ne5', 'f4', 'Ng4', 'Rg1', 'Nxe3', 'Qxe3'];
    for (const san of line) {
      click($('btnNext'));
      chess.move(san);
      assert.strictEqual(state().node.san, san);
      assert.strictEqual(state().node.is_main, false);
      assert.strictEqual(boardPlacement(document), placement(chess.fen()));
    }
    assert.ok($('btnNext').disabled, 'the side line ends here');
    assert.match($('noteText').textContent, /^disdaining long-term considerations/);
  });

  check('"Return to main line" goes back to where the side line left the game', () => {
    click($('btnReturnMain'));
    assert.strictEqual(state().node.label, '13...Nd7');
    assert.ok($('variationBar').classList.contains('hidden'));
    click($('btnNext'));
    assert.strictEqual(state().node.label, '14.Ne2');
    assert.strictEqual(state().node.is_main, true);
  });

  check('clicking a move in the book text jumps to it', () => {
    const target = byLabel('17...Bc5');
    const span = $('bookText').querySelector(`.mv[data-node="${target.id}"]`);
    assert.ok(span, 'move is clickable in the book text');
    assert.match(span.textContent, /17\.\.\.Bc5!/);
    click(span);
    assert.strictEqual(state().currentId, target.id);
    assert.ok(span.classList.contains('current'));
    assert.strictEqual($('noteLead').textContent, 'The easiest path to equality lay in');
    click($('btnLast'));
    assert.strictEqual(state().node.label, '23.Bg2');
    assert.strictEqual($('noteText').textContent, 'and Black has been allowed to solve his problems.');
    key('Escape');
    assert.strictEqual(state().node.label, '17.Qe1');
  });

  check('a threat ("threatening 17...Nxf3") is playable as a pass plus the move', () => {
    const rc8 = byLabel('16...Rc8');
    window.goTo(rc8.id);
    assert.strictEqual(state().alternatives.length, 1);
    const chip = $('altChips').querySelector('.alt-chip');
    assert.match(chip.textContent, /^groźba:/);
    click(chip);
    assert.strictEqual(state().node.is_null, true);
    assert.strictEqual(boardPlacement(document), placement(rc8.fen));
    click($('btnNext'));
    assert.strictEqual(state().node.label, '17...Nxf3');
    assert.strictEqual($('noteLead').textContent, 'threatening');
    window.goTo(rc8.id);
    click($('btnNext'));
    assert.strictEqual(state().node.label, '17.Qg2');
  });

  check('the book note belongs to the move shown; uncommented moves say so', () => {
    window.goTo(byLabel('7.f3').id);
    assert.match($('noteText').textContent, /^Given that I had defeated Garry Kasparov/);
    assert.match($('noteBadges').textContent, /Linia główna/);
    assert.match($('noteBadges').textContent, /Diagram · s\. 1 ✓/);
    window.goTo(byLabel('5...a6').id);
    assert.strictEqual($('noteText').textContent, 'Autor nie komentuje tego ruchu.');
    window.goTo(byLabel('12.Nxc6').id);
    assert.match($('noteText').textContent, /^An important decision/);
  });

  check('no note text is shown that the book does not print', () => {
    const book = game.content.map((s) => (s.type === 'break' ? ' ' : s.text || '')).join('').replace(/\s+/g, ' ');
    for (const node of game.nodes) {
      for (const text of [node.lead_in, node.comment]) {
        for (const part of (text || '').split('\n').map((t) => t.replace(/\s+/g, ' ').trim()).filter(Boolean)) {
          assert.ok(book.includes(part), `${node.label}: "${part.slice(0, 60)}" is not in the book text`);
        }
      }
    }
  });

  check('a diagram in the book text opens the position it confirms', () => {
    const diagrams = [...$('bookText').querySelectorAll('.dg')];
    assert.strictEqual(diagrams.length, 7);
    assert.ok(diagrams.every((d) => d.classList.contains('confirmed')));
    click(diagrams[2]);
    assert.strictEqual(state().node.label, '15...Ng4');
    assert.strictEqual(state().node.is_main, false);
    assert.strictEqual(boardPlacement(document), placement(state().node.fen));
  });

  check('the move tree lists the game with side lines in brackets', () => {
    const tree = $('moveTree');
    assert.strictEqual(tree.querySelectorAll('.mv').length, 96 + 1);
    assert.strictEqual(tree.querySelectorAll('.mv-main').length, 42);
    const text = tree.textContent.replace(/\s+/g, ' ');
    assert.ok(text.startsWith('1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6'), text.slice(0, 60));
    assert.ok(text.includes('14.Ne2!? (14.h5 Ne5 15.f4 Ng4 16.Rg1 Nxe3 17.Qxe3) 14...d5'), 'side line after the move it replaces');
    assert.ok(text.includes('(19...Qb6 20.e5 (20.g6!?) 20...Bc5)'), 'nested side line');
    assert.ok(text.includes('16.h5 Rc8 17.Qg2! ((pas) 17...Nxf3)'), 'threat shown as a pass');
    click(tree.querySelector(`.mv[data-node="${byLabel('20.g6').id}"]`));
    assert.strictEqual(state().node.label, '20.g6');
  });

  check('nothing is reported as unplaced for this game', () => {
    assert.ok(!$('moveTabs').hidden);
    assert.strictEqual($('issueCount').textContent, '(0)');
    $('tabIssues').click();
    assert.strictEqual($('tabIssues').getAttribute('aria-pressed'), 'true');
    assert.ok(!$('issueList').classList.contains('hidden'));
    assert.match($('issueList').textContent, /Wszystkie ruchy tego rozdziału udało się odtworzyć/);
    assert.strictEqual($('bookText').querySelectorAll('.mv-unplaced').length, 0);
    $('tabTree').click();
  });

  const second = {
    games: [
      {
        id: 0, kind: 'fragment', title: 'Rook ending', subtitle: '', start_page: 3, end_page: 3,
        start_fen: 'r2k4/8/8/8/8/8/2K4R/8 w - - 0 1', start_source: 'diagram', side_to_move_known: true,
        result: null, continuity: 'gap', gap_reason: 'The book skips ahead to this diagram.',
        root: 0, main_line: [1, 2],
        nodes: [
          { id: 0, parent: null, ply: 2, move_number: null, color: null, san: null, label: '', uci: null,
            from_square: null, to_square: null, fen: 'r2k4/8/8/8/8/8/2K4R/8 w - - 0 1', is_main: true, is_null: false,
            nag: '', original: '', repaired: false, repair_source: null, page: 3, children: [1], anchor: null,
            lead_in: '', comment: '', diagrams: [] },
          { id: 1, parent: 0, ply: 3, move_number: 1, color: 'w', san: 'Rh8+', label: '1.Rh8+', uci: 'h2h8',
            from_square: 'h2', to_square: 'h8', fen: 'r2k3R/8/8/8/8/8/2K5/8 b - - 1 1', is_main: true, is_null: false,
            nag: '', original: '1.Rh3+', repaired: true, repair_source: 'ocr', page: 3, children: [2], anchor: null,
            lead_in: '', comment: '', diagrams: [] },
          { id: 2, parent: 1, ply: 4, move_number: 1, color: 'b', san: 'Kc7', label: '1...Kc7', uci: 'd8c7',
            from_square: 'd8', to_square: 'c7', fen: 'r6R/2k5/8/8/8/8/2K5/8 w - - 2 2', is_main: true, is_null: false,
            nag: '', original: 'Kc7', repaired: false, repair_source: null, page: 3, children: [], anchor: null,
            lead_in: '', comment: 'The king must step aside.', diagrams: [] },
        ],
        content: [
          { type: 'diagram', node: 0, fen: 'r2k4/8/8/8/8/8/2K4R/8 w - - 0 1', page: 3, index: 1, role: 'start',
            confirmed: true, source: 'font', confidence: 1 },
          { type: 'move', text: '1.Rh3+', node: 1 }, { type: 'text', text: ' ' },
          { type: 'move', text: 'Kc7', node: 2 }, { type: 'text', text: ' The king must step aside. ' },
          { type: 'unplaced', text: '2.Rxb8', reason: 'no position in this game where the move is legal at this move number' },
          { type: 'break', page: 3 },
        ],
        unresolved: [{ text: '2.Rxb8', page: 3, reason: 'no position in this game where the move is legal at this move number',
          context: '1.Rh3+ Kc7 The king must step aside. 2.Rxb8' }],
        stats: { moves_in_text: 3, moves_placed: 2, unplaced: 1, main_moves: 2, variation_moves: 0, repaired: 1,
          diagrams: 1, diagrams_confirmed: 1 },
      },
      {
        id: 1, kind: 'position', title: 'Position 7', subtitle: '', start_page: 4, end_page: 4,
        start_fen: '6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1', start_source: 'diagram', side_to_move_known: false,
        result: null, continuity: 'full', gap_reason: null, root: 0, main_line: [],
        nodes: [{ id: 0, parent: null, ply: 2, move_number: null, color: null, san: null, label: '', uci: null,
          from_square: null, to_square: null, fen: '6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1', is_main: true,
          is_null: false, nag: '', original: '', repaired: false, repair_source: null, page: 4, children: [],
          anchor: null, lead_in: '', comment: '', diagrams: [] }],
        content: [], unresolved: [],
        stats: { moves_in_text: 0, moves_placed: 0, unplaced: 0, main_moves: 0, variation_moves: 0, repaired: 0,
          diagrams: 1, diagrams_confirmed: 0 },
      },
    ],
    positions: [],
    summary: { pages: 4, games: 1, positions: 1, moves_in_text: 3, moves_placed: 2, unplaced: 1, diagrams: 2,
      diagrams_confirmed: 1, llm_calls: 2, llm_backend: 'gemini:gemini-2.5-flash', elapsed_s: 9.1,
      warnings: ['Page 2 could not be transcribed: timeout'] },
  };

  check('a section that starts mid-game opens on the diagram position, not the initial one', () => {
    assert.strictEqual(window.loadStudy(second), true);
    assert.strictEqual($('gameTitle').textContent, 'Rook ending');
    assert.strictEqual(boardPlacement(document), 'r2k4/8/8/8/8/8/2K4R/8');
    assert.match($('gameBadges').textContent, /Początek od diagramu/);
    assert.match($('gameBadges').textContent, /2\/3 ruchów odtworzonych/);
    assert.ok(!$('gapCaption').classList.contains('hidden'));
    assert.match($('summaryBar').textContent, /2 wywołań modelu \(gemini:gemini-2\.5-flash\)/);
    assert.match($('summaryBar').textContent, /Nie udało się odczytać strony 2: timeout/);
  });

  check('the language switch translates the interface and leaves the book text alone', () => {
    const note = $('noteText').textContent;
    $('languageMenu').querySelector('[data-language="en"]').click();
    assert.strictEqual(document.documentElement.lang, 'en');
    assert.strictEqual($('languageMenu').querySelector('.language-code').textContent, 'EN');
    assert.match($('tabTree').textContent, /Move tree/);
    assert.match($('summaryBar').textContent, /Page 2 could not be transcribed: timeout/);
    assert.match(document.querySelector('.report summary').textContent, /Reading details/);
    assert.strictEqual($('noteText').textContent, note);
    $('languageMenu').querySelector('[data-language="pl"]').click();
    assert.strictEqual(document.documentElement.lang, 'pl');
    assert.match($('tabTree').textContent, /Drzewo ruchów/);
    assert.match($('summaryBar').textContent, /Nie udało się odczytać strony 2: timeout/);
    assert.strictEqual($('noteText').textContent, note);
  });

  check('a repaired move shows what was printed; an unplaced move is marked, not played', () => {
    click($('btnNext'));
    assert.strictEqual(boardPlacement(document), 'r2k3R/8/8/8/8/8/2K5/8');
    assert.match($('noteBadges').textContent, /W druku: 1\.Rh3\+/);
    assert.ok($('bookText').querySelector('.mv-repaired'));
    const unplaced = $('bookText').querySelectorAll('.mv-unplaced');
    assert.strictEqual(unplaced.length, 1);
    assert.strictEqual(unplaced[0].textContent, '2.Rxb8');
    assert.strictEqual(unplaced[0].hasAttribute('data-node'), false);
    assert.match($('issueCount').textContent, /\(1\)/);
    assert.match($('issueList').textContent, /2\.Rxb8/);
    assert.match($('issueList').textContent, /w tej partii nie ma pozycji/);
    click($('btnNext'));
    assert.strictEqual($('noteText').textContent, 'The king must step aside.');
    assert.ok($('btnNext').disabled);
  });

  check('a bare diagram is a position with no moves and no claimed side to move', () => {
    window.selectGame(1);
    assert.strictEqual($('gameTitle').textContent, 'Pozycja 7');
    assert.strictEqual(boardPlacement(document), '6k1/5ppp/8/8/8/8/5PPP/3R2K1');
    assert.strictEqual($('turnLabel').textContent, '');
    assert.match($('gameBadges').textContent, /Strona na ruchu nieustalona/);
    assert.ok($('btnNext').disabled && $('btnPrev').disabled);
    assert.match($('moveTree').textContent, /Brak ruchów/);
  });

  check('an empty study is reported as empty', () => {
    assert.strictEqual(window.loadStudy({ games: [], positions: [], summary: null }), false);
  });

  const uploaded = structuredClone(second);
  const sampleGame = uploaded.games[0];
  const story = 'I remember how glad I felt that day.';
  sampleGame.nodes[2].comment = story;
  sampleGame.content[4].text = ` ${story} `;
  Object.defineProperty($('pdfFile'), 'files', { value: [new window.File(['%PDF'], 'book.pdf')] });
  $('condenseNotes').checked = true;
  let finishCommentary;
  window.fetch = async (url, options) => {
    if (url.endsWith('/api/analyze-pdf')) {
      assert.strictEqual(options.body.get('condense'), 'true');
      assert.strictEqual(options.body.get('compact'), 'true');
      return Response.json(uploaded, { headers: { 'X-Commentary-Job': 'test-job' } });
    }
    assert.ok(url.endsWith('/api/commentary/test-job'));
    return new Promise((resolve) => { finishCommentary = resolve; });
  };
  await window.analyzePdf();
  window.goTo(2);
  const before = state();
  check('the original study is playable while commentary is pending', () => {
    assert.strictEqual(before.node.label, '1...Kc7');
    assert.strictEqual($('noteText').textContent, story);
    assert.ok($('bookText').textContent.includes(story));
    assert.match($('commentaryStatus').textContent, /Powstaje skrót/);
  });
  const choose = value => {
    $('commentaryProfile').value = value;
    $('commentaryProfile').dispatchEvent(new window.Event('change'));
  };
  choose('compact');
  $('tabTree').click();
  $('saveBookmark').click();
  choose('original');
  window.selectGame(1);
  $('bookmarkList').querySelector('button').click();
  check('a bookmark reopened while its job is pending restores its chapter, node and tab', () => {
    assert.strictEqual(state().gameIndex, before.gameIndex);
    assert.strictEqual(state().currentId, before.currentId);
    assert.strictEqual(state().fen, before.fen);
    assert.ok(!$('moveTree').classList.contains('hidden'));
    assert.strictEqual($('commentaryProfile').value, 'compact');
    assert.match($('commentaryStatus').textContent, /Powstaje skrót/);
  });
  $('tabBook').click();
  choose('original');
  const focusedMove = $('bookText').querySelector('.mv.current');
  focusedMove.focus();
  const standardStory = 'I remember how glad I felt.';
  const standardGames = { 0: { content: { 4: standardStory }, nodes: { 2: { comment: standardStory } } } };
  const compactGames = { 0: { content: { 4: '' }, nodes: { 2: { comment: '' } } } };
  finishCommentary(Response.json({
    state: 'complete',
    games: standardGames,
    stats: { failed: 0, rejected: 0 },
    compact: { games: compactGames, stats: { edited: 1 }, available: true },
  }));
  await new Promise((resolve) => setTimeout(resolve, 0));
  check('a completed job respects the original selection and offers both abridgments', () => {
    assert.strictEqual($('commentaryProfile').value, 'original');
    assert.strictEqual(window.document.activeElement, focusedMove);
    assert.deepStrictEqual([...$('commentaryProfile').options].map(option => option.value), ['original', 'standard', 'compact']);
    assert.strictEqual($('noteText').textContent, story);
    choose('standard');
    assert.strictEqual($('noteText').textContent, standardStory);
    choose('compact');
    assert.strictEqual($('noteText').textContent, '');
    assert.ok(!$('bookText').textContent.includes(story));
    assert.ok(!$('profileControl').hidden);
    assert.strictEqual(state().fen, before.fen);
    assert.strictEqual(state().currentId, before.currentId);
    choose('original');
    assert.strictEqual($('noteText').textContent, story);
    assert.ok($('bookText').textContent.includes(story));
    assert.strictEqual(state().fen, before.fen);
  });

  window.fetch = async () => Response.json({
    name: 'Stockfish test', levels: [{ id: 0, label: 'Łatwy', elo: 1320 }],
  });
  check('returning from the training setup preserves the chosen commentary view', () => {
    choose('compact');
    $('playBook').click();
    $('trainingBack').click();
    assert.strictEqual($('noteText').textContent, '');
    assert.strictEqual(state().currentId, before.currentId);
    assert.strictEqual(state().fen, before.fen);
    choose('original');
    assert.strictEqual($('noteText').textContent, story);
  });

  let finishOldJob;
  window.fetch = async (url) => url.endsWith('/api/analyze-pdf')
    ? Response.json(uploaded, { headers: { 'X-Commentary-Job': 'old-job' } })
    : new Promise(resolve => { finishOldJob = resolve; });
  await window.analyzePdf();
  window.loadStudy(study, 'inna-książka.json');
  const replacement = state();
  finishOldJob(Response.json({ state: 'complete', games: standardGames, stats: {} }));
  await new Promise(resolve => setTimeout(resolve, 0));
  check('late commentary cannot change a newly opened book', () => {
    assert.strictEqual($('sourceFile').textContent, 'inna-książka.json');
    assert.strictEqual(state().fen, replacement.fen);
    assert.ok($('profileControl').hidden);
  });
  check('invalid nested JSON leaves the active book intact', () => {
    const invalid = structuredClone(study);
    invalid.games[0].nodes[2].fen = 'not a fen';
    assert.throws(() => window.loadStudy(invalid), /Nieprawidłowa pozycja/);
    assert.throws(() => window.loadStudy({ ...study, positions: {} }), /Nieprawidłowe dane/);
    assert.strictEqual($('sourceFile').textContent, 'inna-książka.json');
    assert.strictEqual(state().fen, replacement.fen);
  });

  check('the page view shows the chosen abridgment of linked commentary', () => {
    const paged = structuredClone(uploaded);
    const linked = paged.games[0];
    paged.book_pages = [{
      page: 1,
      content: linked.content.map((segment, index) => ({ ...segment, game_id: linked.id, content_index: index })),
    }];
    window.loadStudy(paged, 'strony.json');
    window.installCommentaryProfiles({
      standard: { games: standardGames, stats: {} },
      compact: { games: compactGames, stats: {}, available: true },
    });
    $('profileControl').hidden = false;
    assert.ok(!$('bookPages').classList.contains('hidden'));
    assert.ok($('pageText').textContent.includes(story));
    choose('standard');
    assert.ok($('pageText').textContent.includes(standardStory));
    assert.ok(!$('pageText').textContent.includes(story));
    choose('compact');
    assert.ok(!$('pageText').textContent.includes('I remember'));
    choose('original');
    assert.ok($('pageText').textContent.includes(story));
  });

  check('opening a chapter keeps its introduction visible above the selected diagram', () => {
    const diagramIndex = game.content.findIndex((segment) => segment.type === 'diagram');
    const diagram = { ...game.content[diagramIndex], game_id: game.id, content_index: diagramIndex };
    const introduction = 'The introduction comes before the first diagram.';
    const text = $('pageText');
    const getBounds = window.HTMLElement.prototype.getBoundingClientRect;
    Object.defineProperties(text, {
      clientHeight: { value: 300 },
      scrollHeight: { value: 800 },
      getBoundingClientRect: { value: () => ({ top: 0, bottom: 300 }) },
    });
    window.HTMLElement.prototype.getBoundingClientRect = function () {
      if (this.dataset.diagram !== undefined && text.contains(this)) return { top: 500, bottom: 532 };
      return getBounds.call(this);
    };
    try {
      window.loadStudy({
        ...study,
        outline: [{ title: 'Chapter 1', page: 2, level: 1 }],
        book_pages: [
          { page: 1, content: [{ type: 'text', text: 'Preface' }] },
          { page: 2, content: [{ type: 'text', text: introduction }, { type: 'break' }, diagram] },
        ],
      });
      $('outlineList').querySelector('button').click();
      assert.strictEqual($('pageNumber').value, '2');
      assert.strictEqual(text.querySelector('p').textContent, introduction);
      assert.strictEqual(text.scrollTop, 0);
      const selected = text.querySelector('.dg.current');
      assert.ok(selected);
      selected.click();
      assert.ok(text.scrollTop > 0);
    } finally {
      window.HTMLElement.prototype.getBoundingClientRect = getBounds;
    }
  });

  check('board navigation follows the played move across three PDF pages', () => {
    const paged = {
      ...study,
      book_pages: [1, 2, 3].map(page => ({
        page,
        content: [
          { type: 'text', text: `Page ${page}` },
          ...game.nodes.filter(node => node.parent !== null && node.page === page).map(node => ({
            type: 'move', node: node.id, game_id: game.id, text: node.san,
          })),
        ],
      })),
    };
    window.loadStudy(paged, 'strony.json');
    const expectPage = (page, label) => {
      assert.strictEqual(state().node.label, label);
      assert.strictEqual($('pageNumber').value, String(page));
      assert.match($('pageText').textContent, new RegExp(`^Page ${page}`));
      assert.strictEqual($('pageText').querySelector('.current').dataset.node, String(state().currentId));
      assert.ok($('openMovePage').hidden);
      assert.strictEqual(window.lastReadPage(paged), page);
    };
    $('pageText').querySelector(`[data-node="${byLabel('11...Nc6').id}"]`).click();
    key('ArrowRight');
    expectPage(2, '12.Nxc6');
    $('pageText').querySelector(`[data-node="${byLabel('16.Bh3').id}"]`).click();
    $('btnNext').click();
    expectPage(3, '16...Ne5');
    $('btnPrev').click();
    expectPage(2, '16.Bh3');
    $('pageText').querySelector(`[data-node="${byLabel('12.Nxc6').id}"]`).click();
    key('ArrowLeft');
    expectPage(1, '11...Nc6');

    $('tabTree').click();
    $('btnNext').click();
    assert.strictEqual($('tabTree').getAttribute('aria-pressed'), 'true');
    $('openMovePage').click();
    expectPage(2, '12.Nxc6');
    assert.strictEqual(document.activeElement, $('pageText').querySelector('.current'));
  });

  check('the game list can be filtered by title or by a page in the game', () => {
    const filter = $('gameFilter');
    const list = $('gameList');
    const search = value => {
      filter.value = value;
      filter.dispatchEvent(new window.Event('input', { bubbles: true }));
      return [...list.querySelectorAll('button:not([hidden])')];
    };
    list.scrollTop = 42;
    assert.ok(search('ljubojevic').length);
    assert.strictEqual(list.scrollTop, 0);
    assert.ok(search(String(game.end_page)).length);
    assert.strictEqual(search('brak-takiej-partii').length, 0);
    assert.ok(!$('gameFilterEmpty').hidden);
    assert.strictEqual(search('').length, study.games.length);
  });

  check('each book keeps its own reading page and existing saved pages still open', () => {
    const pages = [1, 2, 3].map(page => ({ page, content: [{ type: 'text', text: `Page ${page}` }] }));
    const first = { ...study, source_id: 'pdf:' + 'a'.repeat(64), book_pages: pages };
    const second = { ...study, source_id: 'pdf:' + 'b'.repeat(64), book_pages: pages };
    window.localStorage.setItem('chessReaderPage', JSON.stringify([first.source_id, 2]));
    assert.strictEqual(window.lastReadPage(first), 2);
    assert.strictEqual(window.lastReadPage(second), null);
    window.loadStudy(first, 'first.pdf', null, window.lastReadPage(first));
    $('pageNext').click();
    window.loadStudy(second, 'second.pdf');
    $('pageNext').click();
    assert.strictEqual(window.lastReadPage(first), 3);
    assert.strictEqual(window.lastReadPage(second), 2);
  });

  dom.window.close();
  await trainingChecks(study, second);
  await ownMoveChecks(study);
  await refreshChecks(study);
  if (process.exitCode) {
    console.error('\nStudy player test FAILED');
  } else {
    console.log(`\nAll ${passed} study player checks passed`);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
