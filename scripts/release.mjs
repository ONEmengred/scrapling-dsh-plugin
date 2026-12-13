import { createHash } from 'node:crypto';
import { lstatSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const manifest = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'));
const outputDir = join(root, 'dist');
const archivePath = join(outputDir, `${manifest.name.replace(/^@/, '').replaceAll('/', '-')}-${manifest.version}.tgz`);
const checksumPath = join(outputDir, 'SHA256SUMS');

function entriesFromManifest() {
  const files = manifest.files;
  if (!Array.isArray(files) || !files.length || files.some(name => typeof name !== 'string' || !/^[a-z0-9_-][a-z0-9_.-]*(?:\/[a-z0-9_-][a-z0-9_.-]*)*$/i.test(name))) {
    throw new Error('文件清单必须逐项列出相对路径，不支持目录、通配符或上级跳转。');
  }
  const unique = [...new Set(files)].sort();
  if (unique.length !== files.length) throw new Error('manifest 解析后包含重复路径。');
  for (const name of unique) {
    const path = resolve(root, name);
    const rel = relative(root, path);
    if (!rel || isAbsolute(rel) || rel === '..' || rel.startsWith(`..${sep}`) || !lstatSync(path).isFile() || relative(realpathSync(root), realpathSync(path)) !== rel) throw new Error(`无效的打包条目：${name}`);
  }
  return unique;
}

function writeOctal(header, value, start, length) {
  header.write(Math.trunc(value).toString(8).padStart(length - 1, '0'), start, length - 1, 'ascii');
  header[start + length - 1] = 0;
}

function tarHeader(name, size) {
  const header = Buffer.alloc(512);
  if (Buffer.byteLength(name) > 100) throw new Error(`ustar 文件名字段过长：${name}`);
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
console.log(`已创建归档：${archivePath}`);
console.log(`SHA-256 校验值：${digest}`);
console.log(`已打包 ${names.length} 个白名单文件。`);
