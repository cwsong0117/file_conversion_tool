(() => {
  'use strict';

  const maxPdfBytes = 50_000_000;
  const maxOutputBytes = 128_000_000;
  const assetDirectory = new URL('vendor/pdfjs/', document.baseURI);
  let pdfLibrary;

  function outputs(files) {
    return files.length && files.every((file) => /\.pdf$/i.test(file.name) || file.type === 'application/pdf')
      ? ['png', 'jpeg', 'txt']
      : [];
  }

  async function loadLibrary() {
    if (location.protocol === 'file:') throw new Error('Open the converter through its local web server to convert PDFs.');
    pdfLibrary ??= import(new URL('pdf.min.mjs', assetDirectory).href).then((library) => {
      library.GlobalWorkerOptions.workerSrc = new URL('pdf.worker.min.mjs', assetDirectory).href;
      return library;
    }).catch(() => {
      pdfLibrary = undefined;
      throw new Error('The PDF converter could not load. Refresh the page in a current browser and try again.');
    });
    return pdfLibrary;
  }

  async function pageText(page) {
    const { items } = await page.getTextContent();
    return items.map((item) => 'str' in item ? item.str + (item.hasEOL ? '\n' : '') : '').join('').trim();
  }

  async function pageImage(page, format) {
    const natural = page.getViewport({ scale: 1 });
    const area = natural.width * natural.height;
    if (!Number.isFinite(area) || area <= 0) throw new Error('A PDF page has invalid dimensions.');
    const scale = Math.min(2.2, 2_400 / Math.max(natural.width, natural.height), Math.sqrt(3_000_000 / area));
    const viewport = page.getViewport({ scale });
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.ceil(viewport.width));
    canvas.height = Math.max(1, Math.ceil(viewport.height));

    try {
      await page.render({ canvas, viewport, background: '#ffffff' }).promise;
      const mime = format === 'jpeg' ? 'image/jpeg' : 'image/png';
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, mime, 0.9));
      if (!blob || blob.type !== mime) throw new Error('The browser could not save a rendered PDF page.');
      return blob;
    } finally {
      canvas.width = 0;
      canvas.height = 0;
    }
  }

  async function convert(files, format, onProgress = () => {}) {
    if (!outputs(files).includes(format)) throw new Error('Choose PDFs and select PNG, JPG, or plain text.');
    if (files.some((file) => file.size > maxPdfBytes)) throw new Error('Choose PDF files of 50 MB or less.');
    const library = await loadLibrary();
    const pageLimit = format === 'txt' ? 150 : 20;
    const results = [];
    const used = new Set();
    let pageCount = 0;
    let outputBytes = 0;

    function add(name, blob) {
      outputBytes += blob.size;
      if (outputBytes > maxOutputBytes) throw new Error('The output is too large. Convert a smaller batch.');
      const dot = name.lastIndexOf('.');
      let filename = name;
      for (let count = 2; used.has(filename.toLowerCase()); count += 1) {
        filename = `${name.slice(0, dot)} (${count})${name.slice(dot)}`;
      }
      used.add(filename.toLowerCase());
      results.push({ name: filename, blob });
    }

    for (const [index, file] of files.entries()) {
      const base = file.name.replace(/\.pdf$/i, '').trim() || 'document';
      const task = library.getDocument({
        data: new Uint8Array(await file.arrayBuffer()),
        cMapUrl: new URL('cmaps/', assetDirectory).href,
        cMapPacked: true,
        standardFontDataUrl: new URL('standard_fonts/', assetDirectory).href,
        wasmUrl: new URL('wasm/', assetDirectory).href,
        iccUrl: new URL('iccs/', assetDirectory).href,
        enableXfa: false,
        stopAtErrors: true,
        maxImageSize: 64_000_000,
      });

      try {
        const document = await task.promise;
        pageCount += document.numPages;
        if (pageCount > pageLimit) throw new Error(`Choose PDFs with up to ${pageLimit} pages in total for this output format.`);
        const text = [];
        const extension = format === 'jpeg' ? 'jpg' : format;
        for (let i = 1; i <= document.numPages; i += 1) {
          const page = await document.getPage(i);
          try {
            if (format === 'txt') {
              text.push(await pageText(page));
            } else {
              add(`${base}-page-${i}.${extension}`, await pageImage(page, format));
            }
          } finally {
            page.cleanup();
          }
        }
        if (format === 'txt') {
          if (!text.some(Boolean)) throw new Error(`“${file.name}” has no selectable text. Scanned pages can be converted to images.`);
          add(`${base}.txt`, new Blob([text.join('\n\f\n')], { type: 'text/plain;charset=utf-8' }));
        }
      } catch (error) {
        if (error.name === 'PasswordException') throw new Error(`“${file.name}” is password protected. Choose an unlocked copy.`);
        if (error.name === 'InvalidPDFException' || error.name === 'FormatError') throw new Error(`“${file.name}” could not be read as a PDF.`);
        throw error;
      } finally {
        await task.destroy();
      }
      onProgress(index + 1, files.length);
    }
    return results;
  }

  window.fileConversionPdf = { outputs, convert };
})();
