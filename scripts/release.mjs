import { createHash } from 'node:crypto';
import { lstatSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const manifest = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'));
const outputDir = join(root, 'dist');
const archivePath = join(outputDir, `${manifest.name.replace(/^@/, '').replaceAll('/', '-')}-${manifest.version}.tgz`);
const checksumPath = join(outputDir, 'SHA256SUMS');

function entriesFromManifest() {
  const files = [];
  for (const pattern of manifest.files ?? []) {
    if (pattern === 'locale/*.json') {
      for (const name of readdirSync(join(root, 'locale')).filter(name => name.endsWith('.json')).sort()) files.push(`locale/${name}`);
    } else if (pattern.includes('*')) {
      throw new Error(`Unsupported package manifest glob: ${pattern}`);
    } else files.push(pattern);
  }
  const unique = [...new Set(files)].sort();
  if (unique.length !== files.length) throw new Error('Manifest resolves duplicate paths.');
  for (const name of unique) {
    const path = resolve(root, name);
    const rel = relative(root, path);
    if (!rel || isAbsolute(rel) || rel === '..' || rel.startsWith(`..${sep}`) || !lstatSync(path).isFile()) throw new Error(`Invalid package entry: ${name}`);
  }
  return unique;
}

function writeOctal(header, value, start, length) {
  header.write(Math.trunc(value).toString(8).padStart(length - 1, '0'), start, length - 1, 'ascii');
  header[start + length - 1] = 0;
}

function tarHeader(name, size) {
  const header = Buffer.alloc(512);
  if (Buffer.byteLength(name) > 100) throw new Error(`Tar path exceeds ustar name field: ${name}`);
  header.write(name, 0, 100, 'utf8');
  writeOctal(header, 0o644, 100, 8);
  writeOctal(header, 0, 108, 8);
  writeOctal(header, 0, 116, 8);
  writeOctal(header, size, 124, 12);
  writeOctal(header, 0, 136, 12);
  header.fill(0x20, 148, 156);
  header[156] = 48;
  header.write('ustar', 257, 5, 'ascii');
  header.write('00', 263, 2, 'ascii');
  const checksum = header.reduce((sum, byte) => sum + byte, 0);
  header.write(checksum.toString(8).padStart(6, '0'), 148, 6, 'ascii');
  header[154] = 0;
  header[155] = 32;
  return header;
}

const names = entriesFromManifest();
const chunks = [];
for (const name of names) {
  const data = readFileSync(join(root, name));
  chunks.push(tarHeader(`package/${name}`, data.length), data);
  const padding = (512 - data.length % 512) % 512;
  if (padding) chunks.push(Buffer.alloc(padding));
}
chunks.push(Buffer.alloc(1024));
mkdirSync(outputDir, { recursive: true });
const archive = gzipSync(Buffer.concat(chunks), { level: 9, mtime: 0 });
writeFileSync(archivePath, archive);
const digest = createHash('sha256').update(archive).digest('hex');
writeFileSync(checksumPath, `${digest}  ${relative(outputDir, archivePath)}${String.fromCharCode(10)}`, 'utf8');
console.log(`Created ${archivePath}`);
console.log(`SHA-256 ${digest}`);
console.log(`Packaged ${names.length} allowlisted files.`);
