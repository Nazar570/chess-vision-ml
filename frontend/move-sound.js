'use strict';

const moveSoundKey = 'chessReaderSoundMuted';
const muteSoundButton = document.getElementById('muteMoveSound');
const moveSounds = {
  placement: new Audio('audio/piece-placement.mp3'),
  capture: new Audio('audio/piece-capture.mp3'),
};
let moveSoundMuted = false;
try { moveSoundMuted = localStorage.getItem(moveSoundKey) === 'true'; } catch {}

function renderMoveSoundButton() {
  muteSoundButton.setAttribute('aria-pressed', String(moveSoundMuted));
}

muteSoundButton.addEventListener('click', () => {
  moveSoundMuted = !moveSoundMuted;
  try { localStorage.setItem(moveSoundKey, String(moveSoundMuted)); } catch {}
  if (moveSoundMuted) {
    for (const sound of Object.values(moveSounds)) sound.pause();
  }
  renderMoveSoundButton();
});
renderMoveSoundButton();

function playMoveSound(move) {
  if (moveSoundMuted || !move?.san || move.is_null) return;
  // Standard algebraic notation marks every capture, including en passant, with x.
  const sound = move.san.includes('x') ? moveSounds.capture : moveSounds.placement;
  try {
    sound.currentTime = 0;
    sound.play().catch(() => {});
  } catch {
    // Audio availability must not affect the board.
  }
}
