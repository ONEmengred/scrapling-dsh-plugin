import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { runWorker, apply } from './index.js';

// 进程替身只验证宿主协议和清理，不访问网络或启动浏览器。
class FakeChild extends EventEmitter {
  constructor() {
    super();
    this.pid = 123;
    this.stdout = new EventEmitter();
    this.stderr = new EventEmitter();
    this.stdin = new EventEmitter();
    this.stdin.end = value => { this.input = value; };
    this.killed = false;
    this.closed = false;
  }
  close(code = 0) {
    if (this.closed) return;
    this.closed = true;
    this.emit('close', code);
  }
  kill() {
    this.killed = true;
    setImmediate(() => this.close(null));
  }
  result(value) {
    const bytes = Buffer.from(JSON.stringify(value));
    // 包括分段 UTF-8 解码，避免跨字节截断导致中文乱码。
    for (let index = 0; index < bytes.length; index += 2) this.stdout.emit('data', bytes.subarray(index, index + 2));
    this.close(0);
  }
}

const config = { pythonExecutable: 'python', tempDirectory: '', browserDirectory: '' };
const request = { op: 'fetch', url: 'https://example.org/a?query=中文' };
const immediate = () => new Promise(resolve => setImmediate(resolve));
function fixture(killMode = 'success') {
  const workers = [], killers = [];
  const spawn = (exe, args, options) => {
    const child = new FakeChild();
    if (exe === 'taskkill') {
      const worker = workers.find(item => String(item.pid) === args[1]);
      assert.ok(worker);
      assert.deepEqual(args.slice(2), ['/T', '/F']);
      if (killMode === 'throw') throw new Error('替身启动失败');
      killers.push(child);
      setImmediate(() => {
        if (killMode === 'error') child.emit('error', new Error('替身失败'));
        else if (killMode === 'failure') child.close(1);
        else if (killMode !== 'manual') { worker.close(null); child.close(0); }
      });
    } else {
      assert.equal(options.shell, false);
      assert.equal(options.env.PYTHONUTF8, '1');
      child.pid += workers.length;
      workers.push(child);
    }
    return child;
  };
  return { workers, killers, spawn };
}

const recordedTimers = [];
const nativeTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => {
  recordedTimers.push(delay);
  return nativeTimeout(fn, delay, ...args);
};
try {
  const f = fixture();
  const pending = runWorker(config, request, undefined, new Set(), f.spawn);
  assert.equal(f.workers[0].input, JSON.stringify(request));
  f.workers[0].result({ ok: true, items: ['正文'] });
  assert.deepEqual(await pending, { ok: true, items: ['正文'] });
  assert.deepEqual(recordedTimers, [50000]);
} finally { globalThis.setTimeout = nativeTimeout; }

for (const raw of ['not json', '[]', '{}', '{"ok":"true"}']) {
  const f = fixture();
  const pending = runWorker(config, request, undefined, new Set(), f.spawn);
  f.workers[0].stdout.emit('data', Buffer.from(raw));
  f.workers[0].close(0);
  assert.equal((await pending).error.code, 'INVALID_WORKER_OUTPUT');
}
{
  const f = fixture();
  const pending = runWorker(config, request, undefined, new Set(), f.spawn);
  f.workers[0].close(7);
  assert.equal((await pending).error.code, 'WORKER_FAILED');
}
{
  const child = new FakeChild();
  child.pid = undefined;
  const pending = runWorker(config, request, undefined, new Set(), () => child);
  child.emit('error', new Error('替身启动失败'));
  assert.equal((await pending).error.code, 'PYTHON_UNAVAILABLE');
}
{
  const controller = new AbortController();
  controller.abort();
  const result = await runWorker(config, request, controller.signal, new Set(), () => assert.fail('取消后不应启动'));
  assert.equal(result.error.code, 'ABORTED');
  for (const value of [NaN, 0, '1000']) {
    assert.equal((await runWorker(config, { ...request, timeoutMs: value }, undefined, new Set(), () => assert.fail('非法参数不应启动'))).error.code, 'INVALID_ARGUMENT');
  }
}
for (const killMode of ['success', 'failure', 'error', 'throw']) {
  const f = fixture(killMode), cancellations = new Set(), controller = new AbortController();
  const pending = runWorker(config, request, controller.signal, cancellations, f.spawn);
  controller.abort();
  const result = await pending;
  assert.equal(result.error.code, 'ABORTED');
  assert.equal(cancellations.size, 0);
  assert.ok(f.workers[0].closed);
  if (process.platform === 'win32') {
    assert.equal(Boolean(result.cleanupWarning), killMode !== 'success');
    assert.equal(f.workers[0].killed, killMode !== 'success');
  }
}
if (process.platform === 'win32') {
  const f = fixture('manual'), controller = new AbortController();
  let settled = false;
  const pending = runWorker(config, request, controller.signal, new Set(), f.spawn).then(value => { settled = true; return value; });
  controller.abort();
  f.workers[0].close(null);
  await immediate();
  assert.equal(settled, false, '必须等 taskkill 终态后才能报告清理成功');
  f.killers[0].close(0);
  assert.equal((await pending).error.code, 'ABORTED');
}
for (const trigger of ['output', 'stdin']) {
  const f = fixture();
  const pending = runWorker(config, request, undefined, new Set(), f.spawn);
  if (trigger === 'output') f.workers[0].stdout.emit('data', Buffer.alloc(2 * 1024 * 1024 + 1));
  else f.workers[0].stdin.emit('error', new Error('替身写入失败'));
  assert.equal((await pending).error.code, trigger === 'output' ? 'OUTPUT_LIMIT' : 'WORKER_INPUT_FAILED');
}
{
  const f = fixture(), a = new AbortController(), cancellations = new Set();
  const first = runWorker(config, request, a.signal, cancellations, f.spawn);
  const second = runWorker(config, request, undefined, cancellations, f.spawn);
  a.abort();
  f.workers[1].result({ ok: true, task: '独立请求' });
  assert.equal((await first).error.code, 'ABORTED');
  assert.equal((await second).task, '独立请求');
  assert.equal(cancellations.size, 0);
}
{
  const f = fixture();
  globalThis.setTimeout = (fn, delay, ...args) => nativeTimeout(fn, delay === 21000 ? 1 : delay, ...args);
  try {
    assert.equal((await runWorker(config, { ...request, timeoutMs: 1000 }, undefined, new Set(), f.spawn)).error.code, 'TIMEOUT');
  } finally { globalThis.setTimeout = nativeTimeout; }
}
{
  const f = fixture(), registrations = new Map(), disposed = [];
  let dispose;
  const ctx = {
    tools: { register(definition) {
      registrations.set(definition.name, definition);
      return () => {
        disposed.push(definition.name);
        registrations.delete(definition.name);
        if (definition.name === 'scrapling_fetch') throw new Error('替身清理失败');
      };
    } },
    effect(run) { dispose = run(); },
  };
  apply(ctx, config, f.spawn);
  assert.equal(registrations.size, 4);
  const pending = registrations.get('scrapling_health').execute({}, {});
  const invalid = await registrations.get('scrapling_douyin_images').execute({ url: request.url, outputDirectory: 'relative' }, {});
  assert.equal(invalid.error.code, 'INVALID_OUTPUT_DIRECTORY');
  const tool = registrations.get('scrapling_douyin_images');
  assert.equal(tool.parameters.additionalProperties, false);
  assert.deepEqual(tool.parameters.required, ['url', 'outputDirectory']);
  const args = { url: 'https://www.douyin.com/note/1234567890123456789', outputDirectory: process.cwd() };
  const valid = tool.execute(args, {});
  const sent = JSON.parse(f.workers[1].input);
  assert.match(sent.runId, /^[a-f0-9]{32}$/);
  assert.deepEqual(sent, { ...args, runId: sent.runId, op: 'douyin_images', timeoutMs: 30000, totalTimeoutMs: 120000, maxImages: 20, maxChars: 12000 });
  f.workers[1].result({ ok: true, pipelineState: 'completed' });
  assert.equal((await valid).pipelineState, 'completed');
  const rejected = tool.execute(args, {});
  f.workers[2].result({ ok: false, error: { code: 'INVALID_OUTPUT_DIRECTORY' } });
  assert.equal((await rejected).recovery, undefined);
  const cancelled = tool.execute(args, {});
  const interruptedId = JSON.parse(f.workers[3].input).runId;
  assert.notEqual(interruptedId, sent.runId);
  assert.equal((await tool.execute({ ...args, maxImages: 31 }, {})).error.code, 'INVALID_ARGUMENT');
  assert.equal(f.workers.length, 4);
  const admissions = registrations.get('scrapling_admissions');
  assert.deepEqual(admissions.parameters.required, ['url']);
  assert.equal(admissions.parameters.additionalProperties, false);
  assert.deepEqual(admissions.parameters.properties.kind.enum, ['auto', 'catalog', 'brochure', 'cutoffs', 'roster']);
  assert.equal(admissions.parameters.properties.year.minimum, 0);
  for (const field of ['major', 'direction', 'department', 'keyword']) {
    assert.ok(admissions.parameters.properties[field].description.includes('填 *'));
  }
  const lookup = { url: 'https://example.edu.cn/list', kind: 'catalog', year: 2026, major: '081200', direction: '算法', department: '003', mode: 'browser' };
  assert.deepEqual(admissions.parameters.properties.pdfOcr.enum, ['auto', 'off', 'force']);
  assert.equal(admissions.parameters.properties.maxOcrPages.maximum, 12);
  for (const bad of [{ maxOcrPages: 13 }, { maxOcrPages: -1 }, { maxAttachments: 5 }, { maxChars: 499 }, { waitMs: 10001 }, { offset: -1 }, { maxItems: 201 }]) {
    assert.equal((await admissions.execute({ ...lookup, ...bad }, {})).error.code, 'INVALID_ARGUMENT');
  }
  assert.equal(f.workers.length, 4);
  const query = admissions.execute(lookup, {});
  assert.deepEqual(JSON.parse(f.workers[4].input), { ...lookup, op: 'admissions', timeoutMs: 30000, waitMs: 0, maxItems: 50, maxAttachments: 2, pdfOcr: 'auto', maxOcrPages: 6, offset: 0, maxChars: 20000 });
  f.workers[4].result({ ok: true, items: [{ majorCode: '081200' }] });
  assert.deepEqual((await query).items, [{ majorCode: '081200' }]);
  const activeQuery = admissions.execute(lookup, {});
  assert.throws(dispose, AggregateError);
  assert.equal((await activeQuery).error.code, 'ABORTED');
  const interrupted = await cancelled;
  assert.equal(interrupted.error.code, 'ABORTED');
  assert.equal(interrupted.recovery.runId, interruptedId);
  assert.equal(interrupted.recovery.manifestPath, undefined);
  assert.equal(disposed.length, 4);
  assert.ok(disposed.includes('scrapling_admissions'));
  assert.equal(registrations.size, 0);
  assert.equal((await pending).error.code, 'ABORTED');
}
process.stdout.write('Node 入口协议、取消、超时、并发及卸载回归通过。\n');
