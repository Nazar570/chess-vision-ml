'use strict';

const trainingUi = (id) => document.getElementById(id);
let training = null;

function setTrainingVisible(id, visible) {
  trainingUi(id).classList.toggle('hidden', !visible);
}

function cancelTrainingRequest() {
  training.request?.controller.abort();
  training.request = null;
}

async function trainingResponse(path, body, signal) {
  let response;
  try {
    response = await fetch(`${BACKEND_BASE}/api/training/${path}`, body ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body), signal,
    } : { signal, cache: 'no-store' });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error(t('Nie można połączyć się z lokalnym backendem.'));
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === 'string' ? serverText(data.detail)
      : t('Backend zwrócił nieprawidłową odpowiedź ({status}).', { status: response.status }));
  }
  return response;
}

async function trainingApi(path, body, signal) {
  const response = await trainingResponse(path, body, signal);
  const data = await response.json().catch(() => null);
  if (!data) throw new Error(t('Backend zwrócił nieprawidłową odpowiedź ({status}).', { status: response.status }));
  return data;
}

async function runTrainingRequest(kind, task, receive, retry = null) {
  cancelTrainingRequest();
  const active = training;
  const controller = new AbortController();
  const request = { kind, controller };
  active.request = request;
  active.error = '';
  active.retry = null;
  renderTraining();
  const current = () => training === active && active.request === request;
  const timeout = setTimeout(() => {
    if (!current()) return;
    active.request = null;
    controller.abort();
    active.error = t('Upłynął czas oczekiwania na odpowiedź.');
    active.retry = retry;
    renderTraining();
  }, 18000);

  let result;
  try {
    result = await task(controller.signal);
  } catch (error) {
    if (current()) {
      active.request = null;
      active.error = error.message;
      active.retry = retry;
      renderTraining();
    }
    return;
  } finally {
    clearTimeout(timeout);
  }
  if (!current()) return;
  active.request = null;
  receive(result);
  renderTraining();
}

function openSavedPosition(source, invoker, { play = false, inBook = false, line = null } = {}) {
  if (training) {
    cancelTrainingRequest();
    trainingInput.reset();
    updateTrainingAnalysis(null);
  }
  const exercise = line && { line, ply: 0, legal: null };
  const unavailable = exercise && (!line.some((node) => !node.is_null)
    || line.some((node) => !node.is_null && !/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(node.uci)));
  training = {
    source, invoker, inBook,
    mode: exercise ? 'practice-setup' : play ? 'setup' : 'saved',
    exercise, unavailable,
    player: exercise ? '' : source.activeColor || '', turn: '', explicitColor: false,
    level: 0, engine: null, request: null, position: null, initial: null,
    positionHistory: [], reviewPly: null,
    error: '', retry: null, hint: null, profile: 'quick', flipped: null,
  };
  trainingUi('trainingAnalysis').checked = !exercise && !play && readerAnalysisToggle.checked;
  document.body.classList.add('training-open');
  syncReaderAnalysis();
  setTrainingVisible('trainingPanel', true);
  if (play) loadTrainingEngine();
  renderTraining();
  trainingUi('trainingHeading').focus();
}

function trainingSession() {
  if (!training) return null;
  const { invoker, request, retry, error, hint, ...saved } = training;
  return { ...saved, analysis: trainingUi('trainingAnalysis').checked };
}

function resumeTraining({ analysis, ...saved }, inBook) {
  training = {
    ...saved, inBook: saved.inBook && inBook, invoker: null,
    request: null, retry: null, error: '', hint: null,
  };
  trainingUi('trainingAnalysis').checked = analysis;
  document.body.classList.add('training-open');
  syncReaderAnalysis();
  setTrainingVisible('trainingPanel', true);
  if (training.mode === 'setup' && !training.engine) loadTrainingEngine();
  else if (training.mode === 'play') engineTurn();
  else if (training.mode === 'practice') prepareExerciseTurn();
  renderTraining();
}

function leaveTraining(forceHome = false) {
  const { mode, exercise, inBook, invoker } = training;
  cancelTrainingRequest();
  trainingInput.reset();
  if (!forceHome && !exercise && mode !== 'saved' && !inBook) {
    Object.assign(training, {
      mode: 'saved', position: null, initial: null, error: '', retry: null,
      hint: null, positionHistory: [], reviewPly: null,
    });
    renderTraining();
    trainingUi('trainingHeading').focus();
    return;
  }
  updateTrainingAnalysis(null);
  training = null;
  setTrainingVisible('trainingPanel', false);
  document.body.classList.remove('training-open');
  syncReaderAnalysis();
  const returnFocus = inBook ? trainingUi('playBook')
    : invoker?.isConnected ? invoker : trainingUi('bookmarksDetails').querySelector('summary');
  returnFocus.focus();
}

function loadTrainingEngine() {
  runTrainingRequest('capabilities', (signal) => trainingApi('engine', null, signal), (engine) => {
    training.engine = engine;
  });
}

function trainingPayload(ply = training.position?.moves.length) {
  return {
    fen: training.source.fen,
    turn: training.source.activeColor ? null : training.turn,
    history: training.source.history,
    moves: training.position?.moves.slice(0, ply).map((move) => move.uci) || [],
  };
}

function startTraining() {
  if (training.mode === 'practice-setup' && training.player && !training.unavailable) {
    training.mode = 'practice';
    restartTraining();
    trainingUi('trainingHeading').focus({ preventScroll: true });
    trainingUi('trainingBoard').scrollIntoView?.({ block: 'nearest' });
    return;
  }
  if (training.mode !== 'setup' || !training.player || (!training.source.activeColor && !training.turn)) return;
  const start = trainingPayload();
  const engine = training.engine;
  runTrainingRequest('start', async (signal) => {
    const position = await trainingApi('position', start, signal);
    if (position.outcome) {
      throw new Error(t('Gra z tej pozycji jest zakończona · {reason} ({result}).', {
        reason: serverText(position.outcome.reason), result: position.outcome.result,
      }));
    }
    return { position, engine: engine || await trainingApi('engine', null, signal) };
  }, (result) => {
    Object.assign(training, { mode: 'play', initial: result.position, engine: result.engine });
    setTrainingPosition(result.position);
    renderTraining();
    trainingUi('trainingHeading').focus({ preventScroll: true });
    trainingUi('trainingBoard').scrollIntoView?.({ block: 'nearest' });
    engineTurn();
  }, startTraining);
}

function playerTurn() {
  return training?.reviewPly === null && playerTurnOnBoard();
}

function displayedTrainingPosition() {
  return training.reviewPly === null ? training.position : training.positionHistory[training.reviewPly];
}

function exerciseFen() {
  const { line, ply } = training.exercise;
  return line[ply - 1]?.fen ?? training.source.fen;
}

function prepareExerciseTurn() {
  const exercise = training.exercise;
  exercise.legal = null;
  const next = exercise.line[exercise.ply];
  if (!next) return;
  const fen = exerciseFen();
  if (next.is_null || fen.trim().split(/\s+/)[1] !== training.player) {
    runTrainingRequest('bookReply', (signal) => new Promise((resolve) => {
      const timer = setTimeout(resolve, 350);
      signal.addEventListener('abort', () => {
        clearTimeout(timer);
        resolve();
      }, { once: true });
    }), () => {
      advanceExercise();
    });
  } else {
    runTrainingRequest('bookLegal', async (signal) => {
      const { legal } = await trainingApi('book-legal', { fen }, signal);
      if (!legal.includes(next.uci)) throw new Error(t('Dalszy ruch w tej linii jest niedostępny.'));
      return legal;
    }, (legal) => { exercise.legal = legal; }, prepareExerciseTurn);
  }
}

function playExerciseMove(move) {
  if (!canSelectTrainingSquare()) return;
  const exercise = training.exercise;
  training.hint = null;
  if (move !== exercise.line[exercise.ply].uci) {
    training.error = t('Inny ruch niż w książce. Spróbuj ponownie.');
  } else {
    training.error = '';
    advanceExercise();
  }
  renderTraining();
}

function advanceExercise() {
  const exercise = training.exercise;
  const move = exercise.line[exercise.ply];
  exercise.ply++;
  playMoveSound(move);
  prepareExerciseTurn();
}

function playerTurnOnBoard() {
  if (training?.mode !== 'play') return false;
  const position = displayedTrainingPosition();
  return !position.outcome && position.turn === training.player;
}

function canSelectTrainingSquare() {
  if (training?.exercise) return Boolean(training.exercise.legal);
  return playerTurnOnBoard() && (!training.request || training.request.kind === 'hint');
}

function engineTurn() {
  if (training.mode !== 'play' || training.reviewPly !== null || training.position.outcome || playerTurn()) return;
  const body = { ...trainingPayload(), level: training.level };
  runTrainingRequest('engine', (signal) => trainingApi('engine', body, signal), (position) => {
    setTrainingPosition(position, body.moves.length);
  }, engineTurn);
}

function trainingAction(action) {
  if (action.move ? !canSelectTrainingSquare() : !playerTurn()) return;
  const body = { ...trainingPayload(training.reviewPly ?? undefined), ...action };
  trainingInput.reset();
  training.hint = null;
  runTrainingRequest('validate', (signal) => trainingApi('position', body, signal), (position) => {
    training.reviewPly = null;
    setTrainingPosition(position, action.move ? body.moves.length : null);
    engineTurn();
  }, () => trainingAction(action));
}

function setTrainingPosition(position, previousPly = null) {
  training.position = position;
  const { fen, legal, turn, outcome, moves } = position;
  training.positionHistory.length = moves.length + 1;
  training.positionHistory[moves.length] = { fen, legal, turn, outcome };
  if (previousPly !== null && moves.length === previousPly + 1) playMoveSound(moves.at(-1));
}

function moveTrainingHistory(offset) {
  if (training?.mode !== 'play') return false;
  return goToTrainingPly((training.reviewPly ?? training.position.moves.length) + offset);
}

function goToTrainingPly(target) {
  if (training.request?.kind === 'validate') return false;
  const latest = training.position.moves.length;
  const current = training.reviewPly ?? latest;
  if (target < 0 || target > latest || target === current) return false;
  cancelTrainingRequest();
  trainingInput.reset();
  Object.assign(training, {
    reviewPly: target === latest ? null : target,
    hint: null, error: '', retry: null,
  });
  engineTurn();
  renderTraining();
  if (Math.abs(target - current) === 1) {
    playMoveSound(training.position.moves[Math.max(target, current) - 1]);
  }
  return true;
}

function restartTraining() {
  cancelTrainingRequest();
  trainingInput.reset();
  Object.assign(training, {
    hint: null, error: '', retry: null,
    reviewPly: null, positionHistory: [],
  });
  if (training.exercise) {
    training.exercise.ply = 0;
    prepareExerciseTurn();
    renderTraining();
    return;
  }
  setTrainingPosition(training.initial);
  renderTraining();
  engineTurn();
}

function toggleHint() {
  if (training.hint || training.request?.kind === 'hint') {
    hideHint();
  } else if (training.exercise && canSelectTrainingSquare() && !trainingInput.promoting) {
    training.hint = training.exercise.line[training.exercise.ply];
    renderTraining();
  } else if (playerTurn() && canSelectTrainingSquare() && !trainingInput.promoting) {
    const body = { ...trainingPayload(), level: training.level, hint: training.profile };
    runTrainingRequest('hint', (signal) => trainingApi('engine', body, signal), (hint) => {
      training.hint = hint;
    }, toggleHint);
  }
}

function hideHint() {
  if (training.request?.kind === 'hint') cancelTrainingRequest();
  if (training.retry === toggleHint) {
    training.error = '';
    training.retry = null;
  }
  training.hint = null;
  renderTraining();
}

function trainingMessage() {
  if (training.error) return training.error;
  const busy = {
    capabilities: 'Sprawdzam lokalny silnik…', start: 'Sprawdzam pozycję…',
    engine: 'Stockfish myśli…', validate: 'Sprawdzam ruch…',
    bookReply: training.exercise?.line[training.exercise.ply]?.is_null ? 'Umowny pas w książce…' : 'Ruch książki…',
    bookLegal: 'Sprawdzam pozycję…',
  };
  const pending = busy[training.request?.kind];
  if (pending) return t(pending);
  if (training.unavailable) return t(training.inBook
    ? 'Brak dalszych ruchów w tej linii.'
    : 'Pozycja z książki jest niedostępna. Wczytaj książkę zapisaną w zakładce.');
  if (training.mode === 'practice') {
    return training.exercise.ply === training.exercise.line.length
      ? t('Linia ukończona.')
      : `${t('Twój ruch')} · ${t(colorName[training.player])}`;
  }
  if (training.mode !== 'play') return '';
  if (training.reviewPly !== null) return t(playerTurnOnBoard()
    ? 'Przeglądasz partię · Możesz zagrać od tej pozycji' : 'Przeglądasz partię');
  const { outcome, turn, check } = training.position;
  if (outcome) return `${outcome.result} · ${serverText(outcome.reason)}${outcome.claimed ? ` ${t('(na żądanie)')}` : ''}`;
  return `${t(playerTurn() ? 'Twój ruch' : 'Ruch silnika')} · ${t(colorName[turn])}${check ? ` · ${t('szach')}` : ''}`;
}

function renderTraining() {
  const { mode, exercise, unavailable, source, position, engine, request, player, hint } = training;
  const setup = mode === 'setup' || (mode === 'practice-setup' && !unavailable);
  const play = mode === 'play';
  const practicing = mode === 'practice';
  trainingUi('trainingPanel').classList.toggle('is-setup', setup || Boolean(unavailable));
  trainingUi('trainingHeading').textContent = t(exercise ? 'Ćwiczenie pamięciowe'
    : setup ? 'Gra od pozycji' : play ? 'Partia ze Stockfishem' : 'Zapisana pozycja');
  trainingUi('trainingBack').textContent = t(training.inBook ? '← Powrót do książki'
    : exercise || mode === 'saved' ? '← Powrót do zakładek' : '← Powrót do zapisanej pozycji');
  trainingUi('trainingTitle').textContent = exercise || mode === 'saved' ? source.name : source.sourceTitle;
  trainingUi('trainingContext').textContent = bookmarkContext(source);
  const comment = trainingUi('trainingComment');
  comment.textContent = mode === 'saved' ? source.comment : '';
  comment.hidden = !comment.textContent;
  setTrainingVisible('snapshotControls', mode === 'saved');
  setTrainingVisible('trainingSetup', setup);
  setTrainingVisible('trainingTurnLabel', mode === 'setup' && !source.activeColor);
  setTrainingVisible('trainingAnalysisControls', !unavailable);
  trainingUi('trainingTurn').value = training.turn;
  trainingUi('trainingColor').value = player;
  const starting = request?.kind === 'start';
  trainingUi('trainingTurn').disabled = starting;
  trainingUi('trainingColor').disabled = starting;

  setTrainingVisible('trainingLevelLabel', mode !== 'saved' && Boolean(engine));
  const engineInfo = trainingUi('trainingEngineInfo');
  setTrainingVisible('trainingEngineInfo', mode !== 'saved' && Boolean(engine));
  if (engine) {
    const select = trainingUi('trainingLevel');
    const options = JSON.stringify([language, engine.levels]);
    if (select.dataset.options !== options) {
      select.replaceChildren(...engine.levels.map(({ id, label, elo }) =>
        new Option(elo == null ? serverText(label)
          : t('{label} (ok. {elo} Elo UCI)', { label: serverText(label), elo }), id)));
      select.dataset.options = options;
    }
    select.value = training.level;
    select.disabled = starting || request?.kind === 'validate';
    engineInfo.textContent = engine.name;
  }
  setTrainingVisible('trainingStart', setup);
  trainingUi('trainingStart').textContent = t(exercise ? 'Rozpocznij' : 'Zagraj');
  trainingUi('trainingStart').disabled = Boolean(request) || !player || (!exercise && (!engine || (!source.activeColor && !training.turn)));
  setTrainingVisible('trainingReloadEngine', mode === 'setup' && !engine && !request && Boolean(training.error));
  setTrainingVisible('trainingRetry', Boolean(training.retry));
  setTrainingVisible('trainingRestart', play || practicing);
  setTrainingVisible('trainingClaim', play && playerTurn() && Boolean(position.claim));
  trainingUi('trainingClaim').disabled = trainingInput.promoting || request?.kind === 'validate';
  if (play && position.claim) {
    trainingUi('trainingClaim').setAttribute('aria-label', t('Zgłoś remis · {claim}', { claim: serverText(position.claim) }));
  }

  const status = trainingUi('trainingStatus');
  status.textContent = trainingMessage();
  status.classList.toggle('is-error', Boolean(training.error || unavailable));
  const hintPending = request?.kind === 'hint';
  setTrainingVisible('hintControls', exercise ? canSelectTrainingSquare() : play && playerTurn());
  setTrainingVisible('hintProfileLabel', !exercise);
  trainingUi('hintProfile').value = training.profile;
  trainingUi('showHint').textContent = t(hintPending ? 'Anuluj podpowiedź' : hint ? 'Schowaj podpowiedź' : 'Podpowiedź');
  trainingUi('showHint').disabled = trainingInput.promoting || request?.kind === 'validate';
  trainingUi('hintText').textContent = hintPending ? t('Stockfish szuka podpowiedzi…')
    : hint ? t('Podpowiedź {san} · {from} → {to}', { san: hint.san, from: hint.uci.slice(0, 2), to: hint.uci.slice(2, 4) }) : '';

  const latest = play ? position.moves.length : 0;
  const ply = training.reviewPly ?? latest;
  trainingUi('trainingPrev').hidden = !play;
  trainingUi('trainingNext').hidden = !play;
  trainingUi('trainingPrev').disabled = ply === 0 || request?.kind === 'validate';
  trainingUi('trainingNext').disabled = ply === latest;
  trainingUi('trainingPly').textContent = play && ply < latest ? t('Pozycja {ply} z {total}', { ply, total: latest }) : '';
  setTrainingVisible('trainingHistory', latest > 0);
  const san = trainingUi('trainingSan');
  const plies = play ? position.moves.map((move) => move.uci).join(' ') : '';
  if (san.dataset.plies !== plies) {
    san.replaceChildren(...(play ? position.moves : []).map((move, index) => {
      const row = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.ply = index + 1;
      button.textContent = `${move.number}${move.color === 'b' ? '…' : '.'} ${move.san}`;
      row.append(button);
      return row;
    }));
    san.dataset.plies = plies;
  }
  const active = play && ply > 0 ? san.children[ply - 1].firstElementChild : null;
  const previous = san.querySelector('[aria-current]');
  if (previous !== active) {
    previous?.removeAttribute('aria-current');
    active?.setAttribute('aria-current', 'step');
    scrollToMove(san, active);
  }
  for (const button of san.querySelectorAll('button')) button.disabled = request?.kind === 'validate';
  const fen = exercise ? exerciseFen() : training.positionHistory[ply]?.fen
    || (setup && training.turn ? fenWithTurn(source.fen, training.turn) : source.fen);
  const flipped = training.flipped ?? (player === 'b');
  trainingUi('trainingFen').textContent = fen;
  paintBoard(trainingBoard, fen, flipped, practicing || (play && (training.reviewPly === null || playerTurnOnBoard())));
  trainingInput.refresh((exercise ? exercise.line[exercise.ply - 1] : position?.moves[ply - 1])?.uci || null);
  trainingUi('trainingFlip').setAttribute('aria-pressed', String(flipped));
  updateTrainingAnalysis({
    enabled: trainingUi('trainingAnalysis').checked && (!play || ply < latest || !position.outcome),
    ready: !request && (!play || training.reviewPly !== null || playerTurn()),
    fen, flipped, hint: hint?.uci,
    payload: () => play ? trainingPayload(ply) : { fen },
  });
}

const trainingBoard = trainingUi('trainingBoard');
const trainingInput = createBoardInput(trainingBoard, trainingUi('promotionBox'), {
  canPlay: canSelectTrainingSquare,
  canSelect: (cell) => trainingLegalMoves().some((move) => move.startsWith(cell.dataset.square)),
  legalMoves: trainingLegalMoves,
  play: (move) => training.exercise ? playExerciseMove(move) : trainingAction({ move }),
  onPromotion: renderTraining,
});

function trainingLegalMoves() {
  return training.exercise ? training.exercise.legal : displayedTrainingPosition().legal;
}
const updateTrainingAnalysis = createBoardAnalysis(trainingBoard, trainingUi('trainingAnalysisStatus'));

document.addEventListener('keydown', (event) => {
  if (training?.mode !== 'play' || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey
      || trainingInput.promoting || event.target.closest?.('input, select, textarea, [role="slider"], [contenteditable]')) return;
  if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    if (moveTrainingHistory(event.key === 'ArrowLeft' ? -1 : 1)) event.preventDefault();
  }
});

trainingUi('playBook').addEventListener('click', (event) => {
  const source = readerTrainingSource();
  if (source) openSavedPosition(source, event.currentTarget, { play: true, inBook: true });
});
trainingUi('playSaved').addEventListener('click', () => {
  training.mode = 'setup';
  if (!training.engine) loadTrainingEngine();
  renderTraining();
  trainingUi('trainingHeading').focus();
});
trainingUi('trainingBack').addEventListener('click', () => leaveTraining());
trainingUi('homeLink').addEventListener('click', (event) => {
  event.preventDefault();
  if (training) leaveTraining(true);
  document.querySelectorAll('details.menu[open]').forEach((menu) => { menu.open = false; });
  window.scrollTo(0, 0);
});
trainingUi('trainingStart').addEventListener('click', startTraining);
trainingUi('trainingRestart').addEventListener('click', restartTraining);
trainingUi('trainingPrev').addEventListener('click', () => moveTrainingHistory(-1));
trainingUi('trainingNext').addEventListener('click', () => moveTrainingHistory(1));
trainingUi('trainingSan').addEventListener('click', (event) => {
  const move = event.target.closest('button[data-ply]');
  if (move) goToTrainingPly(Number(move.dataset.ply));
});
trainingUi('trainingFlip').addEventListener('click', () => {
  trainingInput.reset();
  training.flipped = !(training.flipped ?? (training.player === 'b'));
  renderTraining();
});
trainingUi('trainingAnalysis').addEventListener('change', (event) => {
  if (event.target.checked) renderTraining();
  else hideHint();
});
trainingUi('trainingReloadEngine').addEventListener('click', loadTrainingEngine);
trainingUi('trainingRetry').addEventListener('click', () => training.retry?.());
trainingUi('trainingClaim').addEventListener('click', () => trainingAction({ claim: true }));
trainingUi('showHint').addEventListener('click', toggleHint);
trainingUi('hintProfile').addEventListener('change', (event) => {
  training.profile = event.target.value;
  hideHint();
});
trainingUi('trainingTurn').addEventListener('change', (event) => {
  training.turn = event.target.value;
  if (!training.explicitColor) training.player = training.turn;
  training.error = '';
  training.retry = null;
  renderTraining();
});
trainingUi('trainingColor').addEventListener('change', (event) => {
  training.player = event.target.value;
  training.explicitColor = Boolean(training.player);
  renderTraining();
});
trainingUi('trainingLevel').addEventListener('change', (event) => {
  training.level = Number(event.target.value);
  engineTurn();
});
document.addEventListener('readerlanguage', () => {
  if (training) renderTraining();
});
