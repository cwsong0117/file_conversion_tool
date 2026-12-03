(() => {
  'use strict';

  const extensions = /\.(?:jpe?g|png|webp|gif|bmp|avif|heic|heif)$/iu;
  const inputTypes = new Set([
    'image/jpeg', 'image/pjpeg', 'image/png', 'image/webp', 'image/gif', 'image/bmp',
    'image/x-ms-bmp', 'image/avif', 'image/heic', 'image/heif', 'image/heic-sequence', 'image/heif-sequence',
  ]);
  const outputTypes = { jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', pdf: 'image/jpeg' };
  const encoder = new TextEncoder();
  const maxFiles = 20;
  const maxInputBytes = 100 * 1024 * 1024;
  const maxOutputBytes = 128 * 1024 * 1024;
  const maxSourcePixels = 64_000_000;
  const maxOutputPixels = 12_000_000;
  const maxOutputEdge = 4096;
  const pdfPage = { width: 595.28, height: 841.89, margin: 24 };
  let supportsWebP;

  function isImageFile(file) {
    const declaredType = file.type.toLowerCase();
    return inputTypes.has(declaredType) ||
      ((!declaredType || declaredType === 'application/octet-stream') && extensions.test(file.name));
  }

  function canEncodeWebP() {
    if (supportsWebP === undefined) {
      const sample = document.createElement('canvas');
      sample.width = sample.height = 1;
      try {
        supportsWebP = sample.toDataURL('image/webp').startsWith('data:image/webp;');
      } catch {
        supportsWebP = false;
      }
    }
    return supportsWebP;
  }

  function outputs(files) {
    if (!files.length || !files.every(isImageFile)) return [];
    return canEncodeWebP() ? ['jpeg', 'png', 'webp', 'pdf'] : ['jpeg', 'png', 'pdf'];
  }

  async function readImageType(file) {
    const bytes = new Uint8Array(await file.slice(0, 4096).arrayBuffer());
    const ascii = (start, length) => String.fromCharCode(...bytes.subarray(start, start + length));
    if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return 'image/jpeg';
    if (ascii(0, 8) === '\x89PNG\r\n\x1a\n') return 'image/png';
    if (ascii(0, 4) === 'RIFF' && ascii(8, 4) === 'WEBP') return 'image/webp';
    if (['GIF87a', 'GIF89a'].includes(ascii(0, 6))) return 'image/gif';
    if (ascii(0, 2) === 'BM') return 'image/bmp';
    if (bytes.length >= 16 && ascii(4, 4) === 'ftyp') {
      const boxSize = new DataView(bytes.buffer).getUint32(0);
      const brands = [ascii(8, 4)];
      for (let index = 16; index + 4 <= Math.min(boxSize, bytes.length); index += 4) {
        brands.push(ascii(index, 4));
      }
      if (brands.some((brand) => ['avif', 'avis'].includes(brand))) return 'image/avif';
      if (brands.some((brand) => /^hei[cfmsx]$|^hev[csxm]$/u.test(brand))) return 'image/heic';
      if (brands.some((brand) => ['mif1', 'msf1'].includes(brand))) return 'image/heif';
    }
    throw new Error(`“${file.name}” is not a supported image or is damaged.`);
  }

  async function render(file, format) {
    const mime = await readImageType(file);
    const inputUrl = URL.createObjectURL(file.slice(0, file.size, mime));
    const image = new Image();
    const canvas = document.createElement('canvas');
    try {
      await new Promise((resolve, reject) => {
        image.onload = resolve;
        image.onerror = () => reject(new Error(`This browser could not open “${file.name}”. Try the original JPEG or PNG.`));
        image.src = inputUrl;
      });
      const sourceWidth = image.naturalWidth;
      const sourceHeight = image.naturalHeight;
      const sourcePixels = sourceWidth * sourceHeight;
      if (!sourcePixels || sourcePixels > maxSourcePixels) {
        throw new Error(`“${file.name}” exceeds the browser converter’s 64 megapixel input limit.`);
      }
      const scale = Math.min(1, maxOutputEdge / Math.max(sourceWidth, sourceHeight), Math.sqrt(maxOutputPixels / sourcePixels));
      const width = canvas.width = Math.max(1, Math.floor(sourceWidth * scale));
      const height = canvas.height = Math.max(1, Math.floor(sourceHeight * scale));
      const opaque = format === 'jpeg' || format === 'pdf';
      const context = canvas.getContext('2d', { alpha: !opaque });
      if (!context) throw new Error('The browser could not create an image canvas. Try a smaller image or close other tabs.');
      if (opaque) {
        context.fillStyle = '#fff';
        context.fillRect(0, 0, width, height);
      }
      context.imageSmoothingQuality = 'high';
      context.drawImage(image, 0, 0, width, height);
      const type = outputTypes[format];
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, type, 0.92));
      if (!blob || blob.type !== type) {
        throw new Error(`The browser could not encode “${file.name}” as ${format.toUpperCase()}.`);
      }
      return { blob, width, height };
    } finally {
      image.onload = image.onerror = null;
      image.removeAttribute('src');
      URL.revokeObjectURL(inputUrl);
      canvas.width = canvas.height = 0;
    }
  }

  function outputName(file, extension, used) {
    const cleaned = file.name.replace(/\.[^./\\]+$/u, '').replace(/[<>:"/\\|?*]/gu, '_')
      .replace(/[\u0000-\u001f\u007f]/gu, '').trim().replace(/^[. ]+|[. ]+$/gu, '').normalize();
    let stem = '';
    let bytes = 0;
    for (const character of cleaned) {
      bytes += encoder.encode(character).length;
      if (bytes > 180) break;
      stem += character;
    }
    if (!stem) stem = 'image';
    if (/^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/iu.test(stem)) stem = `_${stem}`;
    let name = `${stem}.${extension}`;
    let suffix = 2;
    while (used.has(name.toLowerCase())) name = `${stem}-${suffix++}.${extension}`;
    used.add(name.toLowerCase());
    return name;
  }

  function imagePDF(images) {
    const parts = [];
    const offsets = [0];
    let position = 0;
    function append(value) {
      const part = typeof value === 'string' ? encoder.encode(value) : value;
      parts.push(part);
      position += part instanceof Blob ? part.size : part.byteLength;
    }
    function object(number, ...contents) {
      offsets[number] = position;
      append(`${number} 0 obj\n`);
      for (const part of contents) append(part);
      append('\nendobj\n');
    }

    append('%PDF-1.4\n');
    append(Uint8Array.of(0x25, 0xe2, 0xe3, 0xcf, 0xd3, 0x0a));
    object(1, '<< /Type /Catalog /Pages 2 0 R >>');
    const pages = images.map((_, index) => `${3 + 3 * index} 0 R`).join(' ');
    object(2, `<< /Type /Pages /Kids [${pages}] /Count ${images.length} >>`);

    const { width: pageWidth, height: pageHeight, margin } = pdfPage;
    for (const [index, { blob, width, height }] of images.entries()) {
      const page = 3 + 3 * index;
      const resource = page + 1;
      const contents = page + 2;
      const scale = Math.min((pageWidth - 2 * margin) / width, (pageHeight - 2 * margin) / height);
      const placedWidth = width * scale;
      const placedHeight = height * scale;
      const x = (pageWidth - placedWidth) / 2;
      const y = (pageHeight - placedHeight) / 2;
      const place = `${placedWidth.toFixed(3)} 0 0 ${placedHeight.toFixed(3)} ${x.toFixed(3)} ${y.toFixed(3)}`;
      const commands = `q\n${place} cm\n/Photo Do\nQ\n`;
      object(page, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageWidth} ${pageHeight}] ` +
        `/Resources << /XObject << /Photo ${resource} 0 R >> >> /Contents ${contents} 0 R >>`);
      object(resource, `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} ` +
        `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${blob.size} >>\nstream\n`, blob, '\nendstream');
      object(contents, `<< /Length ${commands.length} >>\nstream\n`, commands, 'endstream');
    }

    const crossReference = position;
    append(`xref\n0 ${offsets.length}\n0000000000 65535 f \n`);
    for (const offset of offsets.slice(1)) append(`${String(offset).padStart(10, '0')} 00000 n \n`);
    append(`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${crossReference}\n%%EOF\n`);
    return new Blob(parts, { type: 'application/pdf' });
  }

  async function convert(files, format, onProgress = () => {}) {
    if (!files.length) throw new Error('Choose at least one image.');
    if (files.length > maxFiles) throw new Error(`Choose up to ${maxFiles} images per batch.`);
    if (files.reduce((total, file) => total + file.size, 0) > maxInputBytes) {
      throw new Error('Choose images that total 100 MiB or less.');
    }
    const unsupported = files.find((file) => !isImageFile(file));
    if (unsupported) throw new Error(`“${unsupported.name}” is not a supported image.`);
    if (!outputs(files).includes(format)) throw new Error('Choose an image format supported by this browser.');

    const rendered = [];
    let totalOutput = 0;
    for (const file of files) {
      const item = await render(file, format);
      totalOutput += item.blob.size;
      if (totalOutput > maxOutputBytes) throw new Error('The results exceed 128 MiB. Convert a smaller batch.');
      rendered.push(item);
      onProgress(rendered.length, files.length);
    }
    const used = new Set();
    if (format === 'pdf') {
      const name = files.length === 1 ? outputName(files[0], 'pdf', used) : 'converted-images.pdf';
      return [{ name, blob: imagePDF(rendered) }];
    }
    const extension = format === 'jpeg' ? 'jpg' : format;
    return rendered.map(({ blob }, index) => ({ name: outputName(files[index], extension, used), blob }));
  }

  window.fileConversionImages = { outputs, convert };
})();
