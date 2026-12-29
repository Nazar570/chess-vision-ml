'use strict';

const SESSION_KEY = 'chessReaderSession';
let sessionReady = false;

function readerSession() {
  if (!study) return null;
  return {
    sourceId: bookmarkStudyId, gameIndex, currentId, looseFen, selectedDiagram,
    bookPage, tab: activeTab, profile, orientation,
    turn: readerTurnChoice, trial: readerTrial,
    analysis: readerAnalysisToggle.checked,
    pdfPage: bookmarkUi('pdfPreview').open ? bookmarkUi('pdfPageNumber').valueAsNumber : null,
  };
}

function saveSession() {
  if (!sessionReady) return;
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify({
      reader: readerSession(), training: trainingSession(), scroll: window.scrollY,
    }));
  } catch {}
}

function resumeReader(saved) {
  if (!study || saved?.sourceId !== bookmarkStudyId) return false;
  orientation = saved.orientation;
  readerAnalysisToggle.checked = saved.analysis;
  if (!bookmarkUi('profileControl').hidden) chooseProfile(saved.profile);
  if (games[saved.gameIndex]) {
    selectGame(saved.gameIndex);
    if (nodeById[saved.currentId]) currentId = saved.currentId;
    if (saved.looseFen) showDiagram(saved.looseFen, saved.selectedDiagram);
    else goTo(currentId, saved.selectedDiagram);
  }
  if (bookPages.has(saved.bookPage)) {
    bookPage = saved.bookPage;
    renderBookPage();
  }
  showTab(saved.tab);
  if (game) {
    readerTurnChoice = saved.turn;
    readerTrial = saved.trial;
    renderReaderBoard();
  }
  if (saved.pdfPage && pdfFile) originalPdf.open(saved.pdfPage);
  return true;
}

function resumeSession() {
  let saved = null;
  try { saved = JSON.parse(sessionStorage.getItem(SESSION_KEY)); } catch {}
  sessionReady = true;
  if (!saved || importController || openingBookmark || training) return;
  try {
    const inBook = resumeReader(saved.reader);
    if (saved.training) resumeTraining(saved.training, inBook);
    if (inBook || saved.training) window.scrollTo(0, saved.scroll);
  } catch {
    sessionStorage.removeItem(SESSION_KEY);
  }
}

window.addEventListener('pagehide', saveSession);
