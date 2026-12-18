'use strict';

function paintBoardEvaluation(bar, score, flipped) {
  bar.hidden = !score;
  if (!score) {
    bar.removeAttribute('aria-label');
    bar.style.removeProperty('--white-share');
    bar.querySelector('span').textContent = '';
    return;
  }
  const { cp, mate } = score;
  const roundedCp = Math.sign(cp) * Math.round(Math.abs(cp) / 10) * 10;
  const whiteShare = mate === null ? 50 + 50 * Math.tanh(roundedCp / 400) : mate > 0 ? 100 : 0;
  const label = mate !== null ? (mate < 0 ? '−' : '') + '#' + Math.abs(mate)
    : (roundedCp > 0 ? '+' : roundedCp < 0 ? '−' : '') + (Math.abs(roundedCp) / 100).toLocaleString(numberLocale(), {
      minimumFractionDigits: 1, maximumFractionDigits: 1,
    });
  const result = t((mate ?? cp) > 0 ? 'Białe mają przewagę' : (mate ?? cp) < 0 ? 'Czarne mają przewagę' : 'Równa pozycja');
  bar.dataset.flipped = String(flipped);
  bar.style.setProperty('--white-share', whiteShare + '%');
  bar.querySelector('span').textContent = label;
  bar.setAttribute('aria-label', mate === null ? t('{result}, ocena białych {score}', { result, score: label })
    : t(mate > 0 ? 'Mat dla białych w {moves}' : 'Mat dla czarnych w {moves}', { moves: Math.abs(mate) }));
}

function createBoardAnalysis(board, status) {
  const evaluation = board.parentElement.querySelector('.board-evaluation');
  const client = Array.from(crypto.getRandomValues(new Uint32Array(4)), (value) => value.toString(16)).join('-');
  let version = 0;
  let view = null;
  let position = null;
  let job = null;

  function paint() {
    const flipped = Boolean(view?.flipped);
    paintBoardArrows(board, view?.hint ? [view.hint] : position?.moves || [], flipped);
    paintBoardEvaluation(evaluation, position?.score, flipped);
    const depth = position?.depth ? t('Głębokość {depth}', { depth: position.depth }) : '';
    const message = position?.error || (job ? depth || t('Stockfish szuka pierwszego wyniku…')
      : depth || (position && !view.ready ? t('Analiza czeka na silnik…') : ''));
    status.dataset.working = String(Boolean(job));
    status.classList.toggle('is-error', Boolean(position?.error));
    if (status.textContent !== message) status.textContent = message;
  }

  function cancel() {
    if (!job) return;
    const active = job;
    job = null;
    clearTimeout(active.retry);
    clearTimeout(active.timeout);
    active.controller.abort();
    active.reader?.cancel().catch(() => {});
  }

  function start() {
    const active = position;
    const payload = view.payload();
    const request = { controller: new AbortController(), delay: 60 };
    job = request;

    const fail = (message) => {
      cancel();
      active.error = message;
      paint();
    };
    request.timeout = setTimeout(() => {
      if (job === request) fail(t('Upłynął czas oczekiwania na analizę.'));
    }, 22000);

    const receive = (data) => {
      if (data.error) throw new Error(serverText(data.error));
      if (data.interrupted) return false;
      if (!Number.isInteger(data.depth) || data.depth < active.depth || !Array.isArray(data.moves)
          || !(Number.isInteger(data.score?.cp) || Number.isInteger(data.score?.mate))) return true;
      const arrows = new Map();
      for (const move of data.moves) {
        if (typeof move !== 'string' || !/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move)) continue;
        const route = move.slice(0, 4);
        if (!arrows.has(route)) arrows.set(route, move);
      }
      if (!arrows.size) return true;
      active.moves = [...arrows.values()];
      active.depth = data.depth;
      active.score = { cp: data.score.cp ?? null, mate: data.score.mate ?? null };
      paint();
      return true;
    };

    async function read() {
      try {
        const response = await trainingResponse('analysis/stream', {
          ...payload, client, version: ++version,
        }, request.controller.signal);
        if (job !== request) {
          await response.body?.cancel();
          return;
        }

        const reader = response.body.getReader();
        request.reader = reader;
        const decoder = new TextDecoder();
        let buffer = '';
        let uninterrupted = true;
        try {
          while (job === request) {
            const { value, done } = await reader.read();
            if (job !== request || done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop();
            for (const line of lines) {
              if (line && !receive(JSON.parse(line))) uninterrupted = false;
            }
          }
        } finally {
          reader.releaseLock();
          request.reader = null;
        }
        if (job !== request) return;
        if (!uninterrupted) {
          request.retry = setTimeout(read, request.delay);
          request.delay = Math.min(request.delay * 2, 400);
          return;
        }
        active.complete = true;
        cancel();
        paint();
      } catch (error) {
        if (job === request) fail(error.message);
      }
    }

    read();
  }

  return function update(next) {
    view = next;
    const fen = next?.enabled ? next.fen : null;
    if (!fen || position?.fen !== fen) {
      cancel();
      position = fen ? { fen, moves: [], depth: 0, score: null, complete: false, error: '' } : null;
    }
    if (!next?.ready) cancel();
    else if (position && !job && !position.error && !position.complete) start();
    paint();
  };
}
