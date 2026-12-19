import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdtempSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {run as search} from '../brave-search/brave-search.mjs';
import {run as scrape} from '../firecrawl-local/firecrawl-local.mjs';
import {run as transcribe} from '../transcribe/transcribe.mjs';

const fixture = 'offline-example';
const env = Object.fromEntries(['BRAVE_SEARCH_API_KEY', 'GEMINI_API_KEY', 'FIRECRAWL_API_KEY'].map(name => [name, fixture]));

test('no credentials or invalid arguments: no network', async t => {
  const mock = t.mock.method(globalThis, 'fetch', () => { throw Error(); });
  await assert.rejects(search(['orchards'], {}));
  await assert.rejects(search(['--count', '21', 'orchards'], env));
  await assert.rejects(transcribe(['file.wav'], {}));
  for (const origin of ['http://example.invalid', 'https://example.invalid/path', 'https://example.invalid?x']) {
    await assert.rejects(scrape(['https://example.com/'], {FIRECRAWL_ORIGIN: origin}));
  }
  for (const target of ['http://example.com', 'https://127.0.0.1/', 'https://example.com/?x']) {
    await assert.rejects(scrape([target], env));
  }
  assert.match(await search(['--check'], env), /not authenticated/);
  assert.equal(mock.mock.callCount(), 0);
});

test('Brave parameters and header, no redirects or echoed keys', async t => {
  const mock = t.mock.method(globalThis, 'fetch', async () => Response.json({web: {results: [
    {title: 'Pear', url: 'https://example.invalid/pear'},
  ]}}));
  assert.match(await search(['--lang', 'en', 'pear tree'], env), /Pear/);
  const [url, options] = mock.mock.calls[0].arguments;
  assert.equal(new URL(url).searchParams.get('q'), 'pear tree');
  assert.equal(options.headers.get('X-Subscription-Token'), fixture);
  assert.equal(options.redirect, 'error');
  mock.mock.mockImplementation(async () => Response.json({echo: fixture}));
  await assert.rejects(search(['pear'], env));
});

test('local scraper defaults to loopback and accepts a configured TLS origin', async t => {
  const mock = t.mock.method(globalThis, 'fetch', async () => Response.json({success: true, data: {markdown: '# Demo'}}));
  const target = 'https://example.com/';
  assert.equal(await scrape([target], {}), '# Demo');
  assert.equal(mock.mock.calls[0].arguments[0], 'http://127.0.0.1:3002/v2/scrape');
  await scrape([target], {...env, FIRECRAWL_ORIGIN: 'https://example.invalid'});
  const [url, options] = mock.mock.calls[1].arguments;
  assert.equal(url, 'https://example.invalid/v2/scrape');
  assert.equal(options.redirect, 'error');
  assert.deepEqual(JSON.parse(options.body), {url: target, formats: ['markdown']});
});

test('synthetic audio goes to a fake Gemini client; only complete transcripts returned', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'audio-'));
  t.after(() => rmSync(dir, {recursive: true, force: true}));
  const file = join(dir, 'tone.wav');
  execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'sine=d=1', file]);
  const mock = t.mock.method(globalThis, 'fetch', async () => Response.json({candidates: [
    {finishReason: 'STOP', content: {parts: [{text: '[tone]'}]}},
  ]}));
  assert.equal(await transcribe(['--lang', 'English', file], env), '[tone]');
  const [, options] = mock.mock.calls[0].arguments;
  assert.equal(options.headers.get('x-goog-api-key'), fixture);
  const body = JSON.parse(options.body);
  assert.match(body.systemInstruction.parts[0].text, /English/);
  assert.equal(body.contents[0].parts[0].inlineData.mimeType, 'audio/flac');
  mock.mock.mockImplementation(async () => Response.json({candidates: [{finishReason: 'MAX_TOKENS'}]}));
  await assert.rejects(transcribe([file], env));
});
