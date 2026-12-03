(() => {
  'use strict';

  const engines = [window.fileConversionData, window.fileConversionPdf, window.fileConversionImages].filter(Boolean);
  const labels = { png: 'PNG image', jpeg: 'JPG image', webp: 'WebP image', pdf: 'PDF document', txt: 'Plain text (.txt)', csv: 'CSV table', json: 'JSON data' };
  const get = (id) => document.getElementById(id);
  const input = get('file-input');
  const drop = get('file-drop');
  const choose = get('choose-files');
  const clear = get('clear-files');
  const select = get('output-format');
  const protectCsv = get('protect-csv');
  const convert = get('convert-files');
  const fileList = get('file-list');
  const resultList = get('result-list');
  const results = get('conversion-results');
  const hint = get('conversion-hint');
  const error = get('conversion-error');
  const status = get('conversion-status');
  const progress = get('progress-value');
  const urls = [];
  let selected = [];
  let engine;
  let busy = false;
  let dragDepth = 0;

  function element(tag, css, content = '') {
    const node = document.createElement(tag);
    if (css) node.className = css;
    node.textContent = content;
    return node;
  }

  function fileSize(bytes) {
    if (bytes < 1000) return `${bytes} B`;
    return new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(
      bytes < 1_000_000 ? bytes / 1000 : bytes / 1_000_000,
    ) + (bytes < 1_000_000 ? ' KB' : ' MB');
  }

  function fileCaption(name, bytes) {
    const container = element('span', 'file-caption');
    container.append(element('span', 'file-name', name), element('span', 'file-size', fileSize(bytes)));
    return container;
  }

  function clearResults() {
    for (const url of urls.splice(0)) URL.revokeObjectURL(url);
    results.hidden = true;
    resultList.replaceChildren();
    status.textContent = '';
    error.textContent = '';
  }

  function syncControls() {
    choose.disabled = busy;
    input.disabled = busy;
    clear.disabled = busy;
    select.disabled = busy || !selected.length;
    protectCsv.disabled = busy;
    convert.disabled = busy || !selected.length;
    convert.textContent = busy ? 'Converting…' : 'Convert files';
    for (const button of fileList.querySelectorAll('button')) button.disabled = busy;
  }

  function showHint() {
    get('csv-options').hidden = select.value !== 'csv';
    const note = engine === window.fileConversionImages && select.value === 'pdf'
      ? 'The selected images become one PDF, in the order shown above.'
      : engine === window.fileConversionPdf && select.value === 'txt'
        ? 'Text extraction works for PDFs with selectable text.'
        : engine === window.fileConversionPdf && select.value
          ? 'Each page becomes an image. You can convert up to 20 pages per batch.'
          : '';
    hint.textContent = note;
    hint.hidden = !note;
  }

  function replaceSelection(files) {
    if (busy) return false;
    error.textContent = '';
    if (files.length > 20 || files.reduce((bytes, file) => bytes + file.size, 0) > 100_000_000) {
      error.textContent = 'Choose up to 20 files and 100 MB per batch.';
      return false;
    }

    let nextEngine;
    let outputs = [];
    if (files.length) {
      for (const candidate of engines) {
        outputs = candidate.outputs(files);
        if (outputs.length) {
          nextEngine = candidate;
          break;
        }
      }
      if (!nextEngine) {
        error.textContent = 'Choose images, PDFs, CSV files, or JSON files. Use one of those groups per batch.';
        return false;
      }
    }

    clearResults();
    const previous = select.value;
    selected = files;
    engine = nextEngine;
    const options = outputs.length ? outputs : [''];
    select.replaceChildren(...options.map((format) => {
      const option = element('option', '', labels[format] || 'Choose files first');
      option.value = format;
      return option;
    }));
    if (outputs.includes(previous)) select.value = previous;

    get('selected-files').hidden = !files.length;
    get('file-count').textContent = `(${files.length})`;
    fileList.replaceChildren(...files.map((file, index) => {
      const row = element('li');
      const remove = element('button', 'control-link', 'Remove');
      remove.type = 'button';
      remove.setAttribute('aria-label', `Remove ${file.name}`);
      remove.addEventListener('click', () => {
        replaceSelection(selected.filter((_, item) => index !== item));
        (fileList.querySelectorAll('button')[Math.min(index, selected.length - 1)] || choose).focus();
      });
      row.append(fileCaption(file.name, file.size), remove);
      return row;
    }));
    syncControls();
    showHint();
    return true;
  }

  function isFileDrag(event) {
    return Array.from(event.dataTransfer?.types || []).includes('Files');
  }

  choose.addEventListener('click', () => input.click());
  input.addEventListener('change', () => {
    if (input.files.length) replaceSelection([...selected, ...input.files]);
    input.value = '';
  });
  clear.addEventListener('click', () => {
    replaceSelection([]);
    choose.focus();
  });
  window.addEventListener('dragover', (event) => {
    if (isFileDrag(event)) event.preventDefault();
  });
  window.addEventListener('drop', (event) => {
    if (isFileDrag(event)) event.preventDefault();
  });
  drop.addEventListener('dragenter', (event) => {
    if (!busy && isFileDrag(event)) {
      dragDepth += 1;
      drop.classList.add('is-dragging');
    }
  });
  drop.addEventListener('dragleave', () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) drop.classList.remove('is-dragging');
  });
  drop.addEventListener('dragover', (event) => {
    if (isFileDrag(event)) event.dataTransfer.dropEffect = busy ? 'none' : 'copy';
  });
  drop.addEventListener('drop', (event) => {
    if (!isFileDrag(event)) return;
    dragDepth = 0;
    drop.classList.remove('is-dragging');
    if (event.dataTransfer.files.length) replaceSelection([...selected, ...event.dataTransfer.files]);
  });
  select.addEventListener('change', () => {
    clearResults();
    showHint();
  });
  protectCsv.addEventListener('change', clearResults);

  convert.addEventListener('click', async () => {
    if (busy || !engine || !select.value) return;
    busy = true;
    clearResults();
    syncControls();
    get('conversion-progress').hidden = false;
    progress.removeAttribute('value');
    status.textContent = 'Preparing files…';

    try {
      const converted = await engine.convert(selected, select.value, (completed, total) => {
        progress.value = completed / total;
        status.textContent = `Processed ${completed} of ${total} ${total === 1 ? 'file' : 'files'}.`;
      }, { protectFormulas: protectCsv.checked });
      resultList.replaceChildren(...converted.map(({ name, blob }) => {
        const url = URL.createObjectURL(blob);
        urls.push(url);
        const link = element('a', 'button', 'Download');
        link.download = name;
        link.href = url;
        link.setAttribute('aria-label', `Download ${name}`);
        const row = element('li');
        row.append(fileCaption(name, blob.size), link);
        return row;
      }));
      results.hidden = false;
      status.textContent = `${converted.length} ${converted.length === 1 ? 'file is' : 'files are'} ready.`;
    } catch (problem) {
      clearResults();
      error.textContent = problem instanceof Error ? problem.message : 'Couldn’t convert the selected files.';
    } finally {
      busy = false;
      get('conversion-progress').hidden = true;
      syncControls();
    }
  });
})();
