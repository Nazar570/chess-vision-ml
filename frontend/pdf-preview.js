function createPdfPreview(dialog) {
  const assets = new URL('./node_modules/pdfjs-dist/', document.baseURI);
  const pageNumber = document.getElementById('pdfPageNumber');
  const pageTotal = document.getElementById('pdfPageTotal');
  const previous = document.getElementById('pdfPrevious');
  const next = document.getElementById('pdfNext');
  const zoom = document.getElementById('pdfZoom');
  const pageBox = document.getElementById('pdfPage');
  const viewport = document.getElementById('pdfCanvas');
  const status = document.getElementById('pdfStatus');
  const external = document.getElementById('pdfNewTab');
  let url = '';
  let module;
  let loadingTask;
  let renderTask;
  let currentPage = 1;
  let request = 0;

  function clearPage() {
    ++request;
    renderTask?.cancel();
    renderTask = null;
    viewport.replaceChildren();
  }

  async function renderPage(number) {
    if (!url || !Number.isSafeInteger(number) || number < 1) return;
    clearPage();
    const active = request;
    const currentUrl = url;
    currentPage = number;
    pageNumber.value = number;
    external.href = `${url}#page=${number}`;
    previous.disabled = number <= 1;
    next.disabled = !pageNumber.max || number >= Number(pageNumber.max);
    status.textContent = t('Wczytuję stronę…');
    try {
      module ??= import(new URL('build/pdf.min.mjs', assets).href);
      const pdfjs = await module;
      if (currentUrl !== url || active !== request) return;
      pdfjs.GlobalWorkerOptions.workerSrc = new URL('build/pdf.worker.min.mjs', assets).href;
      loadingTask ??= pdfjs.getDocument({
        url: currentUrl,
        cMapUrl: new URL('cmaps/', assets).href,
        standardFontDataUrl: new URL('standard_fonts/', assets).href,
        wasmUrl: new URL('wasm/', assets).href,
        iccUrl: new URL('iccs/', assets).href,
        isEvalSupported: false,
      });
      const pdf = await loadingTask.promise;
      if (active !== request) return;
      pageNumber.max = pdf.numPages;
      pageTotal.textContent = `/ ${pdf.numPages}`;
      if (number > pdf.numPages) {
        await renderPage(pdf.numPages);
        return;
      }
      next.disabled = number === pdf.numPages;
      const page = await pdf.getPage(number);
      if (active !== request) return;
      const original = page.getViewport({ scale: 1 });
      const fitWidth = Math.min(1080, Math.max(100, pageBox.clientWidth - 24));
      const scaled = page.getViewport({ scale: fitWidth / original.width * Number(zoom.value) });
      const density = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(10000000 / (scaled.width * scaled.height)));
      const canvas = document.createElement('canvas');
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', t('Oryginalna strona PDF {page}', { page: number }));
      canvas.width = Math.ceil(scaled.width * density);
      canvas.height = Math.ceil(scaled.height * density);
      canvas.style.width = `${scaled.width}px`;
      canvas.style.height = `${scaled.height}px`;
      renderTask = page.render({
        canvas, viewport: scaled, transform: [density, 0, 0, density, 0, 0],
        annotationMode: pdfjs.AnnotationMode.ENABLE,
      });
      await renderTask.promise;
      if (active !== request) return;
      renderTask = null;
      status.textContent = '';
      viewport.replaceChildren(canvas);
      pageBox.scrollTo(0, 0);
    } catch {
      if (active !== request) return;
      status.textContent = t('Podgląd tej strony jest niedostępny. Spróbuj otworzyć PDF w nowej karcie.');
    }
  }

  dialog.addEventListener('close', () => { if (!dialog.open) clearPage(); });
  document.addEventListener('readerlanguage', () => {
    if (dialog.open) renderPage(currentPage);
  });
  document.getElementById('pdfNavigation').addEventListener('submit', event => {
    event.preventDefault();
    renderPage(pageNumber.valueAsNumber);
  });
  previous.addEventListener('click', () => renderPage(currentPage - 1));
  next.addEventListener('click', () => renderPage(currentPage + 1));
  zoom.addEventListener('change', () => renderPage(currentPage));

  return {
    setFile(file) {
      if (dialog.open) dialog.close();
      clearPage();
      loadingTask?.destroy().catch(() => {});
      loadingTask = null;
      if (url) URL.revokeObjectURL(url);
      url = file && typeof URL.createObjectURL === 'function' ? URL.createObjectURL(file) : '';
      external.removeAttribute('href');
      pageNumber.removeAttribute('max');
      pageTotal.textContent = '';
      return Boolean(url);
    },
    open(page) {
      if (!url) return;
      if (!dialog.open) dialog.showModal();
      renderPage(page);
    },
  };
}
