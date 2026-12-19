import assert from 'node:assert/strict';
import {mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {healthy, run} from './https-observer/observer.cjs';
import {templates} from './langfuse/templates.mjs';
import {demos, loadSnapshot} from './status/snapshot.mjs';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');

test('dashboard imports regenerate from synthetic observation names', () => {
  for (const [name, board] of Object.entries(templates)) {
    assert.equal(read(`./langfuse/${name}.json`), JSON.stringify(board, null, 2) + '\n');
    assert.equal(board.$langfuseDashboard, true);
    for (const {widget} of board.widgets) {
      const [query] = widget.definition.config.queries;
      assert.deepEqual(query.filters[1].value, [`demo.${name}`]);
    }
  }
});

test('viewer loads only named fixtures, including an explicit failure case', async t => {
  const mock = t.mock.method(globalThis, 'fetch', async path => new Response(read(`./status/${path}`)));
  for (const demo of [null, '../other', 'missing']) await assert.rejects(loadSnapshot(demo));
  assert.equal(mock.mock.callCount(), 0);
  for (const demo of demos) {
    if (demo === 'error') await assert.rejects(loadSnapshot(demo));
    else assert.equal((await loadSnapshot(demo)).version, 1);
    assert.equal(mock.mock.calls.at(-1).arguments[0], `./fixtures/${demo}.json`);
  }
});

test('observer refuses unsafe origins and ambiguous health replies', async t => {
  assert.equal(healthy('{"status":"ok"}'), true);
  assert.equal(healthy('{"status":"down","status":"ok"}'), false);
  const home = mkdtempSync(join(tmpdir(), 'observer-'));
  t.after(() => rmSync(home, {recursive: true, force: true}));
  const dir = join(home, '.config/https-observer');
  mkdirSync(dir, {recursive: true});
  const file = join(dir, 'origin');
  let calls = 0;
  const check = ok => run('check', home, async () => { calls++; return ok; });
  for (const bad of ['http://example.invalid', 'https://example.invalid/path', 'https://example.invalid?x']) {
    writeFileSync(file, bad, {mode: 0o600});
    assert.equal(await check(true), 'unknown');
  }
  assert.equal(calls, 0);
  if (process.platform !== 'darwin') return;
  writeFileSync(file, 'https://example.invalid\n');
  for (const status of ['miss', 'miss', 'incident', 'down']) assert.equal(await check(false), status);
  assert.equal(await check(true), 'recovery');
  assert.equal(await run('status', home), 'healthy');
});
