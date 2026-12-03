(() => {
  'use strict';

  const MiB = 1024 * 1024;
  const maxFileBytes = 8 * MiB;
  const maxOutputBytes = 16 * MiB;
  const maxRecords = 50_000;
  const maxColumns = 200;
  const maxCells = 1_000_000;
  const encoder = new TextEncoder();

  function inputFormat(file) {
    if (/\.csv$/iu.test(file.name)) return 'csv';
    if (/\.(json|jsonl|ndjson)$/iu.test(file.name)) return 'json';
    return '';
  }

  function outputs(files) {
    if (!files.length) return [];
    const source = inputFormat(files[0]);
    if (!source || !files.every((file) => inputFormat(file) === source)) return [];
    return [source === 'csv' ? 'json' : 'csv'];
  }

  async function readText(file) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let encoding = 'utf-8';
    if (bytes[0] === 0xff && bytes[1] === 0xfe) encoding = 'utf-16le';
    if (bytes[0] === 0xfe && bytes[1] === 0xff) encoding = 'utf-16be';
    let value;
    try {
      value = new TextDecoder(encoding, { fatal: true }).decode(bytes);
    } catch {
      throw new Error('Save the file as UTF-8 text and try again.');
    }
    if (value.includes('\0')) throw new Error('The file contains NUL characters. Save it as UTF-8 text and try again.');
    return value;
  }

  class Output {
    constructor(type) {
      this.type = type;
      this.parts = [];
      this.size = 0;
    }

    append(text) {
      const bytes = encoder.encode(text);
      this.size += bytes.length;
      if (this.size > maxOutputBytes) throw new Error('The converted file would exceed 16 MiB. Split the input into smaller files.');
      this.parts.push(bytes);
    }

    blob() {
      return new Blob(this.parts, { type: `${this.type};charset=utf-8` });
    }
  }

  function nextLine(text, offset) {
    return offset + (text[offset] === '\r' && text[offset + 1] === '\n' ? 2 : 1);
  }

  function parseCsv(text) {
    const rows = [];
    let width = 0;
    let cursor = 0;
    while (cursor < text.length) {
      if (text[cursor] === '\r' || text[cursor] === '\n') {
        cursor = nextLine(text, cursor);
        continue;
      }
      const row = [];
      const malformed = () => new Error(`Invalid quoting in CSV record ${rows.length + 1}. Escape quotes by doubling them.`);
      while (true) {
        let cell;
        if (text[cursor] === '"') {
          const start = cursor + 1;
          let end = text.indexOf('"', start);
          while (end !== -1 && text[end + 1] === '"') end = text.indexOf('"', end + 2);
          if (end === -1) throw malformed();
          cell = text.slice(start, end).replace(/""/gu, '"');
          cursor = end + 1;
        } else {
          const start = cursor;
          while (cursor < text.length && !',"\r\n'.includes(text[cursor])) cursor += 1;
          cell = text.slice(start, cursor);
        }
        row.push(cell);
        if (row.length > maxColumns) throw new Error(`CSV records may have up to ${maxColumns} columns.`);
        if (text[cursor] !== ',') break;
        cursor += 1;
      }
      if (cursor < text.length && text[cursor] !== '\r' && text[cursor] !== '\n') throw malformed();
      width = Math.max(row.length, width);
      rows.push(row);
      if (rows.length > maxRecords + 1 || (rows.length - 1) * width > maxCells) {
        throw new Error('The CSV table is too large. Split it into smaller files.');
      }
      cursor = nextLine(text, cursor);
    }
    return { rows, width };
  }

  function headers(row, width) {
    const names = Array.from({ length: width }, (_, i) => row[i]?.trim() || `column_${i + 1}`);
    const reserved = new Set(names);
    const used = new Set();
    return names.map((name) => {
      if (name.length > 1024) throw new Error('CSV column names may have up to 1,024 characters.');
      let unique = name;
      let suffix = 2;
      while (used.has(unique) || (unique !== name && reserved.has(unique))) unique = `${name}_${suffix++}`;
      used.add(unique);
      return unique;
    });
  }

  function csvToJson(text) {
    const { rows, width } = parseCsv(text);
    const keys = rows.length ? headers(rows[0], width) : [];
    const output = new Output('application/json');
    output.append(rows.length > 1 ? '[\n' : '[');
    for (let i = 1; i < rows.length; i += 1) {
      const record = Object.fromEntries(keys.map((key, j) => [key, rows[i][j] ?? null]));
      output.append(`  ${JSON.stringify(record)}${i === rows.length - 1 ? '' : ','}\n`);
    }
    output.append(']\n');
    return output.blob();
  }

  function readJsonLines(text) {
    const values = [];
    let lineNumber = 0;
    for (const [line] of text.matchAll(/[^\r\n]*(?:\r\n|\r|\n|$)/gu)) {
      lineNumber += 1;
      if (!line.trim()) continue;
      try {
        values.push(JSON.parse(line));
      } catch {
        throw new Error(`Invalid JSON. If this is JSON Lines, check line ${lineNumber}.`);
      }
      if (values.length > maxRecords) throw new Error(`JSON Lines may have up to ${maxRecords.toLocaleString('en')} records.`);
    }
    return values;
  }

  function parseJson(text) {
    let depth = 0;
    let inString = false;
    for (let i = 0; i < text.length; i += 1) {
      const char = text[i];
      if (char === '"') inString = !inString;
      else if (inString && char === '\\') i += 1;
      else if (!inString && (char === '{' || char === '[')) {
        if (++depth > 32) throw new Error('The JSON is nested too deeply.');
      } else if (!inString && (char === '}' || char === ']')) {
        depth = Math.max(0, depth - 1);
      }
    }
    let value;
    try {
      value = JSON.parse(text);
    } catch {
      if (!text.trim()) throw new Error('The JSON file is empty.');
      value = readJsonLines(text);
    }
    let cells = 0;
    function check(entry, depth) {
      if (++cells > maxCells || depth > 32) throw new Error('The JSON contains too many values or is nested too deeply.');
      if (typeof entry === 'number' && (!Number.isFinite(entry) || (Number.isInteger(entry) && !Number.isSafeInteger(entry)))) {
        throw new Error('The JSON contains a number outside the exact integer range. Quote large numbers to preserve them as text.');
      }
      if (Array.isArray(entry)) {
        for (const child of entry) check(child, depth + 1);
      } else if (isRecord(entry)) {
        for (const child of Object.values(entry)) check(child, depth + 1);
      }
    }
    check(value, 0);
    return value;
  }

  function isRecord(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
  }

  function groupsFor(value) {
    if (Array.isArray(value)) return [['', value]];
    if (!isRecord(value)) return [['', [{ value }]]];
    const entries = Object.entries(value);
    if (entries.every(([, items]) => Array.isArray(items))) {
      const groups = entries.filter(([, items]) => items.length);
      if (groups.length) return groups;
    }
    if (entries.length === 1 && (isRecord(entries[0][1]) || Array.isArray(entries[0][1]))) {
      return groupsFor(entries[0][1]);
    }
    return [['', [value]]];
  }

  function cellText(value) {
    if (value == null) return '';
    if (typeof value === 'boolean') return value ? 'TRUE' : 'FALSE';
    return typeof value === 'object' ? JSON.stringify(value) : String(value);
  }

  function flatten(record, values = new Map(), prefix = null) {
    for (const [key, value] of Object.entries(record)) {
      const segment = key.replace(/[\\.]/gu, '\\$&');
      const name = prefix === null ? segment : `${prefix}.${segment}`;
      if (isRecord(value) && Object.keys(value).length) {
        flatten(value, values, name);
      } else if (Array.isArray(value) && value.every((item) => item === null || typeof item !== 'object')) {
        values.set(name, value.map(cellText).join('; '));
      } else {
        values.set(name, isRecord(value) ? null : value);
      }
      if (values.size > maxColumns) throw new Error(`JSON tables may have up to ${maxColumns} columns.`);
    }
    return values;
  }

  function csvCell(value, protectFormulas) {
    const protectText = protectFormulas && typeof value === 'string'
      && /^(?:[\t\r\n]|[\p{White_Space}\uFEFF]*[=+@\-＝＋＠－])/u.test(value);
    const text = protectText ? `'${value}` : cellText(value);
    return /[",\r\n]/u.test(text) ? `"${text.replace(/"/gu, '""')}"` : text;
  }

  function jsonTableToCsv(items, protectFormulas) {
    if (items.length > maxRecords) throw new Error(`JSON tables may have up to ${maxRecords.toLocaleString('en')} records.`);
    const output = new Output('text/csv');
    output.append('\uFEFF');
    let cells = 0;
    function writeRow(row) {
      cells += row.length;
      if (row.length > maxColumns || cells > maxCells) throw new Error('The JSON table is too wide. Split it into smaller files.');
      const line = row.map((value) => csvCell(value, protectFormulas)).join(',');
      output.append(row.length === 1 && !line ? '""\r\n' : `${line}\r\n`);
    }
    if (items.length && items.every(isRecord)) {
      const records = items.map((item) => flatten(item));
      const keys = new Set();
      for (const record of records) {
        for (const key of record.keys()) keys.add(key);
        if (keys.size > maxColumns) throw new Error(`JSON tables may have up to ${maxColumns} columns.`);
      }
      if (keys.size) {
        const columns = [...keys];
        writeRow(columns);
        for (const record of records) writeRow(columns.map((key) => record.get(key)));
      }
    } else if (items.every(Array.isArray)) {
      for (const row of items) writeRow(row);
    } else {
      writeRow(['value']);
      for (const value of items) writeRow([value]);
    }
    return output.blob();
  }

  function safeName(value) {
    const clean = value.replace(/[<>:"/\\|?*\x00-\x1f]/gu, '_').trim().replace(/\.+$/u, '');
    return Array.from(clean).slice(0, 150).join('') || 'converted';
  }

  async function convert(files, format, onProgress, { protectFormulas = true } = {}) {
    if (!outputs(files).includes(format)) throw new Error('Choose files of the same supported type and a matching output format.');
    if (files.length > 20 || files.reduce((total, file) => total + file.size, 0) > 16 * MiB) {
      throw new Error('Choose up to 20 data files totaling 16 MiB or less.');
    }
    const results = [];
    const names = new Set();
    let resultBytes = 0;
    function add(stem, blob) {
      resultBytes += blob.size;
      if (resultBytes > 32 * MiB) throw new Error('The downloads would exceed 32 MiB. Convert a smaller batch.');
      let name = `${safeName(stem)}.${format}`;
      let copy = 2;
      while (names.has(name.toLowerCase())) name = `${safeName(stem)} (${copy++}).${format}`;
      names.add(name.toLowerCase());
      results.push({ name, blob });
    }

    for (const [index, file] of files.entries()) {
      try {
        if (file.size > maxFileBytes) throw new Error('Data files may be up to 8 MiB each.');
        const text = await readText(file);
        const stem = file.name.replace(/\.[^.]+$/u, '');
        if (format === 'json') {
          add(stem, csvToJson(text));
        } else {
          const groups = groupsFor(parseJson(text));
          if (groups.length > 16) throw new Error('A JSON file may produce up to 16 tables.');
          for (const [group, items] of groups) {
            add(groups.length === 1 ? stem : `${stem}_${safeName(group)}`, jsonTableToCsv(items, protectFormulas));
          }
        }
      } catch (error) {
        throw new Error(`${file.name} — ${error.message}`);
      }
      onProgress?.(index + 1, files.length);
    }
    return results;
  }

  window.fileConversionData = { outputs, convert };
})();
