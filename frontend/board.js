const colorName = { w: 'Białe', b: 'Czarne' };
const pieceName = { p: 'pion', n: 'skoczek', b: 'goniec', r: 'wieża', q: 'hetman', k: 'król' };
const files = 'abcdefgh';

function validFenShape(fen) {
  if (typeof fen !== 'string') return false;
  const [placement, turn, castling, enPassant, halfmove, fullmove, extra] = fen.trim().split(/\s+/);
  if (extra || !/^[wb]$/.test(turn) || !/^(?:-|K?Q?k?q?)$/.test(castling) ||
      !/^(?:-|[a-h][36])$/.test(enPassant) || !/^\d+$/.test(halfmove) || !/^[1-9]\d*$/.test(fullmove)) return false;
  const ranks = placement.split('/');
  return ranks.length === 8 && ranks.every(rank => /^[1-8prnbqkPRNBQK]+$/.test(rank) &&
    [...rank].reduce((length, token) => length + (Number(token) || 1), 0) === 8);
}

function fenWithTurn(fen, turn) {
  return fen.replace(/^(\s*\S+\s+)[wb]/, (_, placement) => placement + turn);
}

function fenPieces(fen) {
  const pieces = {};
  fen.trim().split(/\s+/)[0].split('/').forEach((rank, row) => {
    let col = 0;
    for (const token of rank) {
      if (/^[1-8]$/.test(token)) col += Number(token);
      else {
        const lower = token.toLowerCase();
        if (row < 8 && col < 8 && pieceName[lower]) {
          pieces[files[col] + (8 - row)] = (lower === token ? 'b' : 'w') + lower.toUpperCase();
        }
        col++;
      }
    }
  });
  return pieces;
}

function squareLabel(square, code) {
  return `${square}, ${code ? t(pieceName[code[1].toLowerCase()]) + ' (' + t(colorName[code[0]].toLowerCase()) + ')' : t('puste')}`;
}

function makeBoardSquare(square, code, row, col, interactive) {
  const cell = document.createElement(interactive ? 'button' : 'div');
  if (interactive) {
    cell.type = 'button';
    cell.tabIndex = row === 0 && col === 0 ? 0 : -1;
  }
  cell.className = `training-square ${(row + col) % 2 ? 'dark-square' : 'light-square'}`;
  cell.classList.add(`square-${square}`);
  cell.dataset.square = square;
  cell.dataset.label = squareLabel(square, code);
  cell.setAttribute('aria-label', cell.dataset.label);
  if (code) {
    const image = document.createElement('img');
    image.src = `vendor/chessboard/img/chesspieces/wikipedia/${code}.png`;
    image.alt = '';
    image.dataset.piece = code;
    image.draggable = false;
    cell.append(image);
  }
  if (col === 0 || row === 7) {
    if (col === 0) cell.append(boardCoordinate('rank', square[1]));
    if (row === 7) cell.append(boardCoordinate('file', square[0]));
  }
  return cell;
}

function boardCoordinate(axis, value) {
  const coordinate = document.createElement('span');
  coordinate.className = `coord-${axis}`;
  coordinate.textContent = value;
  coordinate.setAttribute('aria-hidden', 'true');
  return coordinate;
}

function paintBoard(boardEl, fen, flipped, interactive) {
  const pieces = fenPieces(fen);
  const layout = `${flipped}/${interactive}`;
  if (boardEl.dataset.layout !== layout) {
    const squares = [];
    for (let row = 0; row < 8; row++) {
      for (let col = 0; col < 8; col++) {
        const square = files[flipped ? 7 - col : col] + (flipped ? row + 1 : 8 - row);
        squares.push(makeBoardSquare(square, pieces[square], row, col, interactive));
      }
    }
    boardEl.replaceChildren(...squares);
    boardEl.dataset.layout = layout;
  } else {
    for (const cell of boardEl.querySelectorAll('[data-square]')) {
      const square = cell.dataset.square;
      const code = pieces[square];
      let image = cell.querySelector('img');
      if (code === image?.dataset.piece) continue;
      if (code) {
        if (!image) {
          image = document.createElement('img');
          image.alt = '';
          image.draggable = false;
          cell.prepend(image);
        }
        image.dataset.piece = code;
        image.src = `vendor/chessboard/img/chesspieces/wikipedia/${code}.png`;
      } else image.remove();
      cell.dataset.label = squareLabel(square, code);
      cell.setAttribute('aria-label', cell.dataset.label);
    }
  }
  return boardEl.querySelectorAll('[data-square]');
}

function createBoardInput(board, promotionBox, { canPlay, canSelect, legalMoves, loadLegal, play, onPromotion }) {
  let selected = '';
  let promotion = null;
  let drag = null;
  let skipClick = false;
  let revision = 0;
  let byPointer = false;

  function focusSquare(cell, focus = true) {
    if (!cell) return;
    board.querySelector('[tabindex="0"]')?.setAttribute('tabindex', '-1');
    cell.tabIndex = 0;
    if (focus) cell.focus({ preventScroll: true });
  }

  function refresh(last) {
    const playable = canPlay();
    const legal = playable ? legalMoves() : [];
    const sources = legal && new Set(legal.map((move) => move.slice(0, 2)));
    for (const cell of board.querySelectorAll('[data-square]')) {
      const square = cell.dataset.square;
      const target = Boolean(selected && legal?.some((move) => move.startsWith(selected + square)));
      const source = playable && (sources ? sources.has(square) : canSelect(cell));
      cell.classList.toggle('is-source', source);
      cell.classList.toggle('is-target', target);
      cell.classList.toggle('is-selected', square === selected);
      if (last !== undefined) {
        cell.classList.toggle('is-last', square === last?.slice(0, 2) || square === last?.slice(2, 4));
      }
      if (cell.tagName === 'BUTTON') {
        cell.setAttribute('aria-pressed', String(square === selected));
        cell.setAttribute('aria-label', cell.dataset.label + (target ? `, ${t('legalny cel')}` : ''));
      }
    }
    board.classList.toggle('is-playable', playable);
  }

  function stopDrag() {
    drag?.ghost?.remove();
    if (drag) document.body.classList.remove('board-piece-held');
    drag = null;
  }

  function reset() {
    revision++;
    stopDrag();
    selected = '';
    promotion = null;
    promotionBox.hidden = true;
    promotionBox.replaceChildren();
    refresh();
  }

  function promotionChoice(matches, from, to) {
    promotion = from;
    const caption = document.createElement('p');
    caption.textContent = t('Wybierz figurę do promocji');
    const button = (label, action) => {
      const control = document.createElement('button');
      control.type = 'button';
      control.textContent = label;
      control.addEventListener('click', action);
      return control;
    };
    const options = ['q', 'r', 'b', 'n'].flatMap((piece) => {
      const uci = matches.find((move) => move.endsWith(piece));
      if (!uci) return [];
      const label = t(pieceName[piece]);
      return [button(label[0].toUpperCase() + label.slice(1), () => {
        reset();
        focusSquare(to);
        play(uci);
      })];
    });
    promotionBox.replaceChildren(caption, ...options, button(t('Anuluj'), cancelPromotion));
    promotionBox.hidden = false;
    onPromotion?.();
    options[0].focus();
  }

  function cancelPromotion() {
    const from = promotion;
    reset();
    onPromotion?.();
    focusSquare(from);
  }

  async function choose(to, from = board.querySelector('.is-selected')) {
    if (!canPlay() || promotion) return;
    if (!from) {
      selected = to && canSelect(to) ? to.dataset.square : '';
      refresh();
      return;
    }
    reset();
    if (!to || from === to) return;
    const current = revision;
    const legal = legalMoves() ?? await loadLegal();
    if (!legal || current !== revision || !canPlay()) return;
    const route = from.dataset.square + to.dataset.square;
    const matches = legal.filter((move) => move.startsWith(route));
    if (matches.length === 1) play(matches[0]);
    else if (matches.length > 1) promotionChoice(matches, from, to);
  }

  board.addEventListener('click', (event) => {
    const cell = event.target.closest('button[data-square]');
    if (!cell || skipClick) return;
    focusSquare(cell, false);
    choose(cell);
  });
  board.addEventListener('keydown', (event) => {
    const cell = event.target.closest('button[data-square]');
    const direction = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -8, ArrowDown: 8 }[event.key];
    if (!cell || !direction || byPointer) return;
    event.preventDefault();
    const cells = [...board.querySelectorAll('button[data-square]')];
    const index = cells.indexOf(cell);
    if (direction === -1 && index % 8 === 0 || direction === 1 && index % 8 === 7) return;
    focusSquare(cells[index + direction]);
  });
  board.addEventListener('pointerdown', () => { byPointer = true; });
  window.addEventListener('keydown', (event) => {
    if (['Tab', 'Enter', ' '].includes(event.key)) byPointer = false;
  }, true);
  promotionBox.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    cancelPromotion();
  });
  board.addEventListener('pointerdown', (event) => {
    const cell = event.target.closest('button[data-square]');
    if (!cell || !event.isPrimary || event.button !== 0 || promotion || !canPlay() || !canSelect(cell)) return;
    drag = { cell, pointer: event.pointerId, x: event.clientX, y: event.clientY, ghost: null };
    document.body.classList.add('board-piece-held');
  });
  window.addEventListener('pointermove', (event) => {
    if (drag?.pointer !== event.pointerId) return;
    if (!drag.ghost && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) >= 8) {
      drag.ghost = drag.cell.querySelector('img').cloneNode();
      drag.ghost.className = 'training-ghost';
      drag.ghost.style.width = `${drag.cell.offsetWidth}px`;
      document.body.append(drag.ghost);
      selected = drag.cell.dataset.square;
      refresh();
    }
    if (drag.ghost) {
      drag.ghost.style.left = `${event.clientX}px`;
      drag.ghost.style.top = `${event.clientY}px`;
    }
  });
  window.addEventListener('pointerup', (event) => {
    if (drag?.pointer !== event.pointerId) return;
    const { cell, ghost } = drag;
    stopDrag();
    if (!ghost) return;
    skipClick = true;
    setTimeout(() => { skipClick = false; }, 0);
    const hovered = document.elementFromPoint(event.clientX, event.clientY)?.closest('button[data-square]');
    const to = board.contains(hovered) ? hovered : null;
    focusSquare(to);
    choose(to, cell);
  });
  window.addEventListener('pointercancel', (event) => {
    if (drag?.pointer === event.pointerId) reset();
  });
  return { refresh, reset, get promoting() { return Boolean(promotion); } };
}

function paintBoardArrows(board, moves, flipped) {
  const key = `${flipped}:${moves.join(' ')}`;
  const existing = board.querySelector('.hint-arrow');
  if (existing?.dataset.moves === key) return;
  existing?.remove();
  if (!moves.length) return;

  const namespace = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(namespace, 'svg');
  svg.setAttribute('viewBox', '0 0 8 8');
  svg.setAttribute('class', 'hint-arrow');
  svg.setAttribute('aria-hidden', 'true');
  svg.dataset.moves = key;
  const center = (square) => {
    const x = files.indexOf(square[0]) + 0.5;
    const y = 8.5 - Number(square[1]);
    return flipped ? [8 - x, 8 - y] : [x, y];
  };
  for (let rank = moves.length - 1; rank >= 0; rank--) {
    const uci = moves[rank];
    const [x, y] = center(uci.slice(0, 2));
    const [tx, ty] = center(uci.slice(2, 4));
    const length = Math.hypot(tx - x, ty - y);
    if (!length) continue;
    const dx = (tx - x) / length;
    const dy = (ty - y) / length;
    const endX = tx - 0.27 * dx;
    const endY = ty - 0.27 * dy;
    const arrow = document.createElementNS(namespace, 'g');
    arrow.dataset.uci = uci;
    if (rank) arrow.setAttribute('class', 'hint-alternative');
    const line = document.createElementNS(namespace, 'path');
    line.setAttribute('d', `M ${x} ${y} L ${endX} ${endY}`);
    line.setAttribute('class', 'hint-line');
    const head = document.createElementNS(namespace, 'path');
    head.setAttribute('d', `M ${tx} ${ty} L ${endX - dy * 0.21} ${endY + dx * 0.21} L ${endX + dy * 0.21} ${endY - dx * 0.21} Z`);
    arrow.append(line, head);
    svg.append(arrow);
  }
  board.append(svg);
}

const boardSizeKey = 'chessBoardSize';
const resizeHandles = document.querySelectorAll('.board-resize');
const minBoardSize = 45;
const maxBoardSize = 100;
let boardSize = 80;

function setBoardSize(value, save = false) {
  boardSize = Math.max(minBoardSize, Math.min(maxBoardSize, value));
  document.documentElement.style.setProperty('--board-scale', boardSize / 100);
  for (const handle of resizeHandles) {
    handle.setAttribute('aria-valuenow', Math.round(boardSize));
    handle.setAttribute('aria-valuetext', `${Math.round(boardSize)}%`);
  }
  if (save) {
    try { localStorage.setItem(boardSizeKey, boardSize); } catch {}
  }
}

try {
  const stored = Number(localStorage.getItem(boardSizeKey));
  if (Number.isFinite(stored) && stored > 0) boardSize = stored;
} catch {}
setBoardSize(boardSize);

for (const handle of resizeHandles) {
  let resize = null;
  handle.setAttribute('aria-valuemin', minBoardSize);
  handle.setAttribute('aria-valuemax', maxBoardSize);
  handle.addEventListener('pointerdown', (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    const width = handle.parentElement.getBoundingClientRect().width;
    if (!width) return;
    resize = { id: event.pointerId, x: event.clientX, y: event.clientY, width, size: boardSize };
    handle.setPointerCapture(event.pointerId);
  });
  handle.addEventListener('pointermove', (event) => {
    if (resize?.id !== event.pointerId) return;
    const dx = event.clientX - resize.x;
    const dy = event.clientY - resize.y;
    const delta = Math.abs(dx) >= Math.abs(dy) ? dx : dy;
    setBoardSize(resize.size * (1 + delta / resize.width));
  });
  handle.addEventListener('lostpointercapture', (event) => {
    if (resize?.id !== event.pointerId) return;
    resize = null;
    setBoardSize(boardSize, true);
  });
  handle.addEventListener('keydown', (event) => {
    const sizes = {
      ArrowLeft: boardSize - 3, ArrowUp: boardSize + 3,
      ArrowRight: boardSize + 3, ArrowDown: boardSize - 3,
      Home: minBoardSize, End: maxBoardSize,
    };
    if (!Object.hasOwn(sizes, event.key)) return;
    event.preventDefault();
    setBoardSize(sizes[event.key], true);
  });
}
