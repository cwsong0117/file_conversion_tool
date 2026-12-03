import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { cp, copyFile, mkdir, readdir, readFile, stat, writeFile } from 'node:fs/promises';
import { basename, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const site = fileURLToPath(new URL('.', import.meta.url));
const repo = resolve(site, '..');
const { values } = parseArgs({ options: { hosted: { type: 'boolean' }, output: { type: 'string' } } });
const output = values.output ? resolve(values.output) : join(site, 'dist');
const staticSizeLimit = 25 * 1024 * 1024;
const catalog = JSON.parse(await readFile(join(site, 'release-catalog.json'), 'utf8'));
const pdfSource = join(site, 'node_modules', 'pdfjs-dist');
const pdfOutput = join(output, 'vendor', 'pdfjs');

function httpsUrl(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password) throw new Error(`Invalid download URL: ${value}`);
  return url.href;
}

async function sha256(path) {
  const digest = createHash('sha256');
  for await (const chunk of createReadStream(path)) digest.update(chunk);
  return digest.digest('hex');
}

async function optionalFile(path) {
  try {
    const info = await stat(path);
    return info.isFile() ? info : null;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

async function prepareRelease({ path, url, sha256: declaredHash, bytes, ...release }) {
  if (!/^(dist\/|android\/release\/)[\w/.-]+\.(exe|apk|tar\.gz)$/u.test(path) || path.split('/').includes('..')) {
    throw new Error(`Invalid release path: ${path}`);
  }
  const filename = basename(path);
  if (declaredHash != null && (typeof declaredHash !== 'string' || !/^[\da-f]{64}$/i.test(declaredHash))) {
    throw new Error(`Invalid SHA-256 for ${filename}`);
  }
  if (url && !declaredHash) throw new Error(`Set the published file’s SHA-256 for ${filename}`);
  const artifact = join(repo, path);
  const info = await optionalFile(artifact);
  let hash = declaredHash?.toLowerCase();
  if (info) {
    const expected = hash;
    hash = await sha256(artifact);
    if (expected && expected !== hash) throw new Error(`Catalog checksum mismatch: ${filename}`);
    const sidecar = `${artifact}.sha256`;
    if (await optionalFile(sidecar)) {
      const recorded = (await readFile(sidecar, 'utf8')).trim().split(/\s+/u)[0].toLowerCase();
      if (recorded !== hash) throw new Error(`Checksum file mismatch: ${filename}`);
    }
  }

  const data = { ...release, filename, bytes: info?.size ?? bytes, sha256: hash };
  if (url) return { ...data, url: httpsUrl(url) };
  if (!info || (values.hosted && info.size > staticSizeLimit)) return data;

  const relative = `downloads/${filename}`;
  await copyFile(artifact, join(output, relative));
  await writeFile(join(output, `${relative}.sha256`), `${hash}  ${filename}\n`);
  return { ...data, url: relative };
}

for (const channel of Object.values(catalog.channels)) channel.url = httpsUrl(channel.url);
const releaseNames = catalog.releases.map(({ path }) => basename(path).toLowerCase());
if (new Set(releaseNames).size !== releaseNames.length) throw new Error('Release filenames must be unique.');
if (!await optionalFile(join(pdfSource, 'legacy/build/pdf.min.mjs'))) {
  throw new Error('Install the website dependencies first with npm ci --prefix website --omit=optional.');
}
if (values.hosted) {
  await mkdir(output, { recursive: true });
  if ((await readdir(output)).length) throw new Error('Build hosted releases into an empty output directory.');
}
await mkdir(join(output, 'assets'), { recursive: true });
await mkdir(join(output, 'downloads'), { recursive: true });
await mkdir(pdfOutput, { recursive: true });
await Promise.all([
  cp(join(site, 'src'), output, { recursive: true }),
  copyFile(join(repo, 'assets/app.png'), join(output, 'assets/app.png')),
  copyFile(join(repo, 'docs/screenshot.png'), join(output, 'assets/converter.png')),
  copyFile(join(repo, 'LICENSE'), join(output, 'license.txt')),
  copyFile(join(pdfSource, 'LICENSE'), join(pdfOutput, 'LICENSE')),
  ...['pdf.min.mjs', 'pdf.worker.min.mjs'].map((filename) => copyFile(join(pdfSource, 'legacy/build', filename), join(pdfOutput, filename))),
  ...['cmaps', 'iccs', 'standard_fonts', 'wasm'].map((directory) => cp(join(pdfSource, directory), join(pdfOutput, directory), { recursive: true })),
]);

catalog.releases = await Promise.all(catalog.releases.map(prepareRelease));
await writeFile(join(output, 'catalog.js'), `window.downloadCatalog = ${JSON.stringify(catalog, null, 2)};\n`);
const available = catalog.releases.filter((release) => release.url).length;
console.log(`Built ${output} with ${available} downloadable release${available === 1 ? '' : 's'}.`);
