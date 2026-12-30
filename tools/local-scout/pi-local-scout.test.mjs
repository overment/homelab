import assert from 'node:assert/strict';
import { execFile, execFileSync } from 'node:child_process';
import { promisify } from 'node:util';
const execFileAsync = promisify(execFile);
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs';
import { createServer } from 'node:http';
import { homedir, tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const SIBLING = join(HERE, 'pi-local-scout.mjs');
const SCRIPT = existsSync(SIBLING) ? SIBLING : join(dirname(HERE), 'bin', 'pi-local-scout.mjs');
const PATH_GUARD = existsSync(SIBLING)
  ? join(HERE, 'local-scout-path-guard.ts')
  : join(dirname(HERE), 'bin', 'local-scout-path-guard.ts');

function setupEnv() {
  const base = mkdtempSync(join(tmpdir(), 'pi-local-scout-test-'));
  const piDir = join(base, '.pi');
  const agentDir = join(piDir, 'agent');
  mkdirSync(join(agentDir, 'npm', 'node_modules', 'pi-subagents'), { recursive: true, mode: 0o700 });
  mkdirSync(join(agentDir, 'extensions', 'subagent'), { recursive: true, mode: 0o700 });
  chmodSync(piDir, 0o700);
  chmodSync(agentDir, 0o700);
  return { base, agentDir };
}


async function runScriptAsync(args, extraEnv = {}) {
  try {
    const { stdout, stderr } = await execFileAsync(process.execPath, [SCRIPT, ...args], {
      encoding: "utf8",
      env: { ...process.env, ...extraEnv },
    });
    return { code: 0, stdout, stderr };
  } catch (err) {
    return {
      code: err.code ?? 1,
      stdout: String(err.stdout || ""),
      stderr: String(err.stderr || ""),
    };
  }
}

function runScript(args, extraEnv = {}) {
  try {
    const out = execFileSync(process.execPath, [SCRIPT, ...args], {
      encoding: 'utf8',
      env: { ...process.env, ...extraEnv },
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    return { code: 0, stdout: out, stderr: '' };
  } catch (err) {
    return {
      code: err.status ?? 1,
      stdout: String(err.stdout || ''),
      stderr: String(err.stderr || ''),
    };
  }
}

test('disabled by default when config is absent or enabled=false', () => {
  const { base, agentDir } = setupEnv();
  try {
    const cfgPath = join(base, 'local-scout.json');
    writeFileSync(cfgPath, JSON.stringify({ enabled: false, provider: 'local-scout' }), { mode: 0o600 });

    const check = runScript(['--check', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(check.code, 0);
    assert.match(check.stdout, /disabled/i);

    const apply = runScript(['--apply', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(apply.code, 0);
    assert.equal(existsSync(join(agentDir, 'agents', 'local-scout.md')), false);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('apply, check, idempotency, provider preservation, and clean remove', () => {
  const { base, agentDir } = setupEnv();
  try {
    const modelsPath = join(agentDir, 'models.json');
    writeFileSync(
      modelsPath,
      JSON.stringify(
        {
          $schema: 'https://pi.dev/schemas/models.schema.json',
          providers: {
            openai: { models: [{ id: 'gpt-example' }] },
          },
        },
        null,
        2,
      ),
      { mode: 0o644 },
    );
    const agentsMd = join(agentDir, 'AGENTS.md');
    writeFileSync(agentsMd, '# User rules\n\nKeep responses concise.\n', { mode: 0o600 });
    const subCfg = join(agentDir, 'extensions', 'subagent', 'config.json');
    writeFileSync(subCfg, JSON.stringify({ customFlag: true }, null, 2), { mode: 0o600 });

    const cfgPath = join(base, 'local-scout.json');
    writeFileSync(
      cfgPath,
      JSON.stringify({
        enabled: true,
        provider: 'local-scout',
        baseUrl: 'http://127.0.0.1:11434/v1',
        api: 'openai-completions',
        credential: '$TEST_LOCAL_SCOUT_CRED',
        model: {
          id: 'example/scout-35b',
          name: 'Example Scout',
          contextWindow: 65536,
          maxTokens: 4096,
          reasoning: true,
          thinking: 'high',
          thinkingLevelMap: { off: 'none', minimal: null, medium: null, high: 'high' },
          compat: { thinkingFormat: 'openai', supportsReasoningEffort: true },
          samplingParams: { temperature: 0 },
        },
        limits: { maxParallel: 3, softToolCalls: 15, hardToolCalls: 20, timeoutMs: 60000 },
      }),
      { mode: 0o600 },
    );

    const beforeCheck = runScript(['--check', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(beforeCheck.code, 1);

    const apply1 = runScript(['--apply', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(apply1.code, 0, apply1.stderr);

    const apply2 = runScript(['--apply', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(apply2.code, 0, apply2.stderr);

    const check = runScript(['--check', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(check.code, 0, check.stderr);

    const models = JSON.parse(readFileSync(modelsPath, 'utf8'));
    assert.deepEqual(models.providers.openai, { models: [{ id: 'gpt-example' }] });
    assert.equal(models.providers['local-scout'].baseUrl, 'http://127.0.0.1:11434/v1');
    assert.deepEqual(models.providers['local-scout'].models[0].cost, {
      input: 0,
      output: 0,
      cacheRead: 0,
      cacheWrite: 0,
    });

    const agentDoc = readFileSync(join(agentDir, 'agents', 'local-scout.md'), 'utf8');
    assert.match(agentDoc, /^model: local-scout\/example\/scout-35b$/m);
    assert.match(agentDoc, /^tools: read, grep, find, ls$/m);
    assert.match(agentDoc, /^inheritGlobalContext: false$/m);
    assert.match(agentDoc, /^toolBudget: \{"soft":15,"hard":20,"block":"\*"\}$/m);
    assert.match(agentDoc, /^timeoutMs: 60000$/m);
    assert.match(agentDoc, /subagentOnlyExtensions: .*local-scout\/path-guard\.ts/);
    assert.equal(existsSync(join(agentDir, 'extensions', 'local-scout-path-guard.ts')), false);

    const agentsText = readFileSync(agentsMd, 'utf8');
    assert.match(agentsText, /# User rules/);
    assert.match(agentsText, /<!-- homelab:local-scout -->/);
    assert.doesNotMatch(agentsText, /interactive Pi only/);
    assert.match(agentsText, /interactive and non-interactive Pi/);
    assert.match(agentsText, /Before .*searches in parallel, consider .*`local-scout`/);
    assert.match(agentsText, /No required first tool or number of waves/);
    assert.match(agentsText, /next wave/i);
    assert.doesNotMatch(agentsText, /judge[s]? poorly|not why/);
    assert.match(agentDoc, /counterexample/);
    assert.match(agentDoc, /inference/);
    const paused = join(agentDir, 'local-scout', 'local-scout.md.paused');
    writeFileSync(paused, agentDoc);
    for (const mode of ['--apply', '--remove']) {
      const attempt = runScript([mode, '--config', cfgPath, '--agent-dir', agentDir]);
      assert.equal(attempt.code, 1);
      assert.match(attempt.stderr, /paused/i);
      assert.equal(readFileSync(paused, 'utf8'), agentDoc);
    }
    rmSync(paused);
    assert.match(agentsText, /<!-- \/homelab:local-scout -->/);

    assert.deepEqual(JSON.parse(readFileSync(subCfg, 'utf8')), { customFlag: true });

    const remove = runScript(['--remove', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(remove.code, 0, remove.stderr);

    const afterModels = JSON.parse(readFileSync(modelsPath, 'utf8'));
    assert.deepEqual(afterModels.providers.openai, { models: [{ id: 'gpt-example' }] });
    assert.equal('local-scout' in afterModels.providers, false);
    assert.equal(existsSync(join(agentDir, 'agents', 'local-scout.md')), false);
    assert.equal(existsSync(join(agentDir, 'local-scout')), false);
    assert.equal(readFileSync(agentsMd, 'utf8'), '# User rules\n\nKeep responses concise.\n');
    assert.deepEqual(JSON.parse(readFileSync(subCfg, 'utf8')), { customFlag: true });
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('verify checks live /models endpoint with $ENV and !command auth without echoing credential', async () => {
  const { base, agentDir } = setupEnv();
  const expectedAuth = 'synthetic-check-value-987654';
  const server = createServer((req, res) => {
    if (req.url === '/v1/models') {
      if (req.headers.authorization !== ['Bearer', expectedAuth].join(' ')) {
        res.writeHead(401, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'unauthorized' }));
        return;
      }
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ object: 'list', data: [{ id: 'example/scout-35b' }] }));
      return;
    }
    res.writeHead(404);
    res.end();
  });

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();

  try {
    const cfgPath = join(base, 'local-scout.json');
    writeFileSync(
      cfgPath,
      JSON.stringify({
        enabled: true,
        provider: 'local-scout',
        baseUrl: `http://127.0.0.1:${port}/v1`,
        credential: `!printf %s "$SCOUT_CMD_VAL"`,
        model: { id: 'example/scout-35b', reasoning: true, thinking: 'high' },
      }),
      { mode: 0o600 },
    );

    const apply = runScript(['--apply', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(apply.code, 0, apply.stderr);

    const badVerify = await runScriptAsync(['--verify', '--config', cfgPath, '--agent-dir', agentDir], {
      SCOUT_CMD_VAL: 'wrong-key',
    });
    assert.equal(badVerify.code, 1);
    assert.match(badVerify.stderr, /HTTP 401/);
    assert.equal(badVerify.stderr.includes('wrong-key'), false);

    const goodVerify = await runScriptAsync(['--verify', '--config', cfgPath, '--agent-dir', agentDir], {
      SCOUT_CMD_VAL: expectedAuth,
    });
    assert.equal(goodVerify.code, 0, goodVerify.stderr);
    assert.match(goodVerify.stdout, /verified live/);
    assert.equal(goodVerify.stdout.includes(expectedAuth), false);
    assert.equal(goodVerify.stderr.includes(expectedAuth), false);
  } finally {
    server.close();
    rmSync(base, { recursive: true, force: true });
  }
});

test('refuses symlinked AGENTS.md or AGENTS.override.md', () => {
  const { base, agentDir } = setupEnv();
  try {
    const target = join(base, 'elsewhere.md');
    writeFileSync(target, 'hi', { mode: 0o600 });
    symlinkSync(target, join(agentDir, 'AGENTS.md'));
    const cfgPath = join(base, 'local-scout.json');
    writeFileSync(
      cfgPath,
      JSON.stringify({
        enabled: true,
        baseUrl: 'http://127.0.0.1:11434/v1',
        credential: 'local-placeholder',
        model: { id: 'example/model' },
      }),
      { mode: 0o600 },
    );
    const res = runScript(['--apply', '--config', cfgPath, '--agent-dir', agentDir]);
    assert.equal(res.code, 1);
    assert.match(res.stderr, /Unsafe file/);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('local-scout-path-guard enforces repo-root read-only scope including symlinks', async () => {
  const mod = await import(PATH_GUARD);
  const { resolveScopedPath, default: registerGuard } = mod;

  const base = mkdtempSync(join(tmpdir(), 'path-guard-test-'));
  const repo = join(base, 'repo');
  const outside = join(base, 'outside');
  mkdirSync(join(repo, 'src'), { recursive: true });
  mkdirSync(outside, { recursive: true });
  writeFileSync(join(repo, 'src', 'app.ts'), 'export const x = 1;\n');
  writeFileSync(join(outside, 'private-note.txt'), 'nope\n');
  symlinkSync(join(outside, 'private-note.txt'), join(repo, 'src', 'escape-link.txt'));
  symlinkSync(join(repo, 'src', 'app.ts'), join(repo, 'src', 'safe-link.ts'));

  try {
    assert.equal(resolveScopedPath(repo, undefined).ok, true);
    assert.equal(resolveScopedPath(repo, 'src/app.ts').ok, true);
    assert.equal(resolveScopedPath(repo, '@src/app.ts').ok, true);
    assert.equal(resolveScopedPath(repo, 'src/safe-link.ts').ok, true);
    assert.equal(resolveScopedPath(repo, 'src/missing-inside.ts').ok, true);

    assert.equal(resolveScopedPath(repo, '../outside/private-note.txt').ok, false);
    assert.equal(resolveScopedPath(repo, join(outside, 'private-note.txt')).ok, false);
    assert.equal(resolveScopedPath(repo, '~/private-note.txt').ok, false);
    assert.equal(resolveScopedPath(repo, 'src/escape-link.txt').ok, false);
    assert.equal(resolveScopedPath(repo, '../outside/does-not-exist.txt').ok, false);

    let handler;
    registerGuard({
      on(event, fn) {
        if (event === 'tool_call') handler = fn;
      },
    });
    assert.equal(typeof handler, 'function');
    assert.equal(handler({ toolName: 'read', input: { path: 'src/app.ts' } }, { cwd: repo }), undefined);
    assert.equal(handler({ toolName: 'bash', input: { command: 'ls' } }, { cwd: repo })?.block, true);
    assert.equal(handler({ toolName: 'edit', input: { path: 'src/app.ts' } }, { cwd: repo })?.block, true);
    assert.equal(handler({ toolName: 'subagent', input: {} }, { cwd: repo })?.block, true);
    assert.equal(handler({ toolName: 'read', input: { path: 'src/escape-link.txt' } }, { cwd: repo })?.block, true);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('the guard hands Pi the checked path, so file URLs and odd spaces cannot escape', async () => {
  const { resolveScopedPath, default: registerGuard } = await import(PATH_GUARD);
  const repo = realpathSync(mkdtempSync(join(tmpdir(), 'path-guard-test-')));
  let handler;
  registerGuard({ on: (_event, fn) => { handler = fn; } });
  try {
    for (const path of ['file:///etc/hosts', '@file:///etc/hosts', '\u00a0/etc/hosts', undefined, 'src/app.ts']) {
      const event = { toolName: 'read', input: { path } };
      if (handler(event, { cwd: repo })?.block) continue;
      assert.ok(event.input.path === repo || event.input.path.startsWith(`${repo}/`), String(path));
    }
    for (const root of ['/', homedir(), dirname(homedir())]) {
      assert.equal(resolveScopedPath(root, 'anything').ok, false);
    }
  } finally {
    rmSync(repo, { recursive: true, force: true });
  }
});

function enabledConfig(base, provider) {
  const file = join(base, 'config.json');
  writeFileSync(file, JSON.stringify({
    enabled: true, provider, baseUrl: 'http://127.0.0.1:9/v1', credential: 'unused', model: { id: 'example-model' },
  }), { mode: 0o600 });
  return file;
}

test('never replaces or removes a provider or agent that it did not create', () => {
  const { base, agentDir } = setupEnv();
  try {
    const models = join(agentDir, 'models.json');
    const original = `${JSON.stringify({ providers: { openai: { models: [{ id: 'mine' }] } } }, null, 2)}\n`;
    writeFileSync(models, original);
    const args = ['--agent-dir', agentDir, '--config', enabledConfig(base, 'openai')];
    assert.equal(runScript(['--apply', ...args]).code, 1);
    assert.equal(runScript(['--remove', ...args]).code, 0);
    assert.equal(readFileSync(models, 'utf8'), original);

    mkdirSync(join(agentDir, 'agents'));
    const agent = join(agentDir, 'agents', 'local-scout.md');
    writeFileSync(agent, 'my own agent');
    const other = ['--agent-dir', agentDir, '--config', enabledConfig(base, 'scouts')];
    assert.equal(runScript(['--apply', ...other]).code, 1);
    assert.equal(runScript(['--remove', ...other]).code, 0);
    assert.equal(readFileSync(agent, 'utf8'), 'my own agent');
    assert.equal(readFileSync(models, 'utf8'), original);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('extra models join the provider with their own address, and scouts keep the first model', () => {
  const { base, agentDir } = setupEnv();
  try {
    const config = enabledConfig(base, 'scouts');
    const plain = JSON.parse(readFileSync(config, 'utf8'));
    const args = ['--agent-dir', agentDir, '--config', config];
    const good = { id: 'other/model', baseUrl: 'http://127.0.0.1:10/v1/', input: ['text', 'image'], contextWindow: 131072, maxTokens: 65536 };
    for (const extraModels of [
      {},
      [null],
      [{ ...good, id: 'example-model' }],
      [good, good],
      [{ ...good, baseUrl: 'file:///etc/hosts' }],
      [{ ...good, baseUrl: null }],
      [{ ...good, input: ['image'] }],
      [{ ...good, input: ['text', 'video'] }],
      [{ ...good, input: 'text' }],
      [{ ...good, maxTokens: 262144 }],
    ]) {
      writeFileSync(config, JSON.stringify({ ...plain, extraModels }));
      assert.equal(runScript(['--apply', ...args]).code, 1, JSON.stringify(extraModels));
    }
    writeFileSync(config, JSON.stringify({ ...plain, model: { ...plain.model, baseUrl: 'http://127.0.0.1:10/v1' } }));
    assert.equal(runScript(['--apply', ...args]).code, 1);
    assert.equal(existsSync(join(agentDir, 'models.json')), false);

    writeFileSync(config, JSON.stringify({ ...plain, extraModels: [good] }));
    assert.equal(runScript(['--apply', ...args]).code, 0);
    assert.equal(runScript(['--check', ...args]).code, 0);
    const [scout, extra] = JSON.parse(readFileSync(join(agentDir, 'models.json'), 'utf8')).providers.scouts.models;
    assert.equal(scout.id, 'example-model');
    assert.equal('baseUrl' in scout, false);
    assert.deepEqual(scout.input, ['text']);
    assert.equal(extra.baseUrl, 'http://127.0.0.1:10/v1');
    assert.deepEqual(extra.input, ['text', 'image']);
    assert.match(readFileSync(join(agentDir, 'agents', 'local-scout.md'), 'utf8'), /^model: scouts\/example-model$/m);

    writeFileSync(config, JSON.stringify(plain));
    assert.equal(runScript(['--check', ...args]).code, 1);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('verify asks each address for the models configured there', async () => {
  const { base, agentDir } = setupEnv();
  const serve = async (id) => {
    const server = createServer((req, res) => {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ data: [{ id }] }));
    });
    await new Promise((done) => server.listen(0, '127.0.0.1', done));
    return server;
  };
  const servers = [await serve('example-model'), await serve('other/model')];
  try {
    const [first, second] = servers.map((server) => `http://127.0.0.1:${server.address().port}/v1`);
    const config = enabledConfig(base, 'scouts');
    const plain = { ...JSON.parse(readFileSync(config, 'utf8')), baseUrl: first };
    const args = ['--agent-dir', agentDir, '--config', config];
    writeFileSync(config, JSON.stringify({ ...plain, extraModels: [{ id: 'other/model', baseUrl: second }] }));
    assert.equal((await runScriptAsync(['--apply', ...args])).code, 0);
    const good = await runScriptAsync(['--verify', ...args]);
    assert.equal(good.code, 0, good.stderr);
    writeFileSync(config, JSON.stringify({ ...plain, extraModels: [{ id: 'other/model' }] }));
    assert.equal((await runScriptAsync(['--apply', ...args])).code, 0);
    const bad = await runScriptAsync(['--verify', ...args]);
    assert.equal(bad.code, 1);
    assert.match(bad.stderr, /other\/model/);
  } finally {
    for (const server of servers) server.close();
    rmSync(base, { recursive: true, force: true });
  }
});

test('takes out the toolActivation that earlier versions wrote, and only that', () => {
  for (const mode of ['--apply', '--remove']) {
    const { base, agentDir } = setupEnv();
    try {
      const config = enabledConfig(base, 'scouts');
      writeFileSync(config, JSON.stringify({ ...JSON.parse(readFileSync(config, 'utf8')), toolActivation: 'auto' }));
      const args = ['--agent-dir', agentDir, '--config', config];
      const subCfg = join(agentDir, 'extensions', 'subagent', 'config.json');
      const state = join(agentDir, 'local-scout', 'state.json');
      mkdirSync(join(agentDir, 'local-scout'), { mode: 0o700 });
      writeFileSync(state, JSON.stringify({ provider: 'scouts', managedToolActivation: true, previousToolActivation: 'dynamic' }));
      writeFileSync(subCfg, JSON.stringify({ toolActivation: 'auto', customFlag: true }));
      assert.equal(runScript([mode, ...args]).code, 0);
      assert.deepEqual(JSON.parse(readFileSync(subCfg, 'utf8')), { customFlag: true });
      if (mode === '--remove') continue;
      assert.deepEqual(JSON.parse(readFileSync(state, 'utf8')), { provider: 'scouts' });
      assert.equal(runScript(['--check', ...args]).code, 0);

      const own = JSON.stringify({ toolActivation: 'eager' });
      writeFileSync(subCfg, own);
      assert.equal(runScript(['--apply', ...args]).code, 0);
      assert.equal(readFileSync(subCfg, 'utf8'), own);
      const check = runScript(['--check', ...args]);
      assert.equal(check.code, 1);
      assert.match(check.stderr, /toolActivation/);

      rmSync(subCfg);
      assert.equal(runScript(['--apply', ...args]).code, 0);
      assert.equal(existsSync(subCfg), false);
      assert.equal(runScript(['--check', ...args]).code, 0);
    } finally {
      rmSync(base, { recursive: true, force: true });
    }
  }
});

test('a malformed block stops before any write, and text after the block survives repeated applies', () => {
  const { base, agentDir } = setupEnv();
  try {
    const args = ['--agent-dir', agentDir, '--config', enabledConfig(base, 'scouts')];
    const agentsMd = join(agentDir, 'AGENTS.md');
    writeFileSync(agentsMd, '<!-- homelab:local-scout -->\nunfinished\n');
    assert.equal(runScript(['--apply', ...args]).code, 1);
    assert.equal(existsSync(join(agentDir, 'models.json')), false);

    writeFileSync(agentsMd, '# Mine\n');
    assert.equal(runScript(['--apply', ...args]).code, 0);
    writeFileSync(agentsMd, `${readFileSync(agentsMd, 'utf8')}\n## Added later\n`);
    const once = readFileSync(agentsMd, 'utf8');
    assert.equal(runScript(['--apply', ...args]).code, 0);
    assert.equal(runScript(['--apply', ...args]).code, 0);
    assert.equal(readFileSync(agentsMd, 'utf8'), once);
    assert.equal(runScript(['--remove', ...args]).code, 0);
    assert.equal(readFileSync(agentsMd, 'utf8'), '# Mine\n\n## Added later\n');
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('extra folders open sibling repositories and nothing else', async () => {
  const { resolveScopedPath } = await import(PATH_GUARD);
  const base = realpathSync(mkdtempSync(join(tmpdir(), 'path-guard-test-')));
  const work = join(base, 'work');
  for (const dir of ['one', 'two']) mkdirSync(join(work, dir), { recursive: true });
  writeFileSync(join(base, 'key'), 'nope');
  symlinkSync(join(base, 'key'), join(work, 'two', 'link'));
  const allowed = (start, path, extra = [work]) => resolveScopedPath(start, path, extra).ok;
  try {
    const one = join(work, 'one');
    assert.equal(allowed(one, '../two/file.ts'), true);
    assert.equal(allowed(one, '../two/file.ts', []), false);
    for (const path of ['../two/link', '../../key', '~/.ssh/id_ed25519', '~/.config', '~', '/etc/hosts', `${work}-other`]) {
      assert.equal(allowed(one, path), false, path);
    }
    assert.equal(allowed(one, '/etc/hosts', ['~', '/']), false);
    assert.equal(allowed(homedir(), join(work, 'two')), true);
    assert.equal(allowed(homedir(), undefined), false);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('the installed guard holds the configured folders, and hidden or outside folders are refused', () => {
  const { base, agentDir } = setupEnv();
  try {
    const config = enabledConfig(base, 'scouts');
    const plain = JSON.parse(readFileSync(config, 'utf8'));
    const args = ['--agent-dir', agentDir, '--config', config];
    for (const folder of ['~', '~/', '/', '/etc', '~/.ssh', '~/work/.git', '~/work/../.ssh', '~/work/']) {
      writeFileSync(config, JSON.stringify({ ...plain, extraFolders: [folder] }));
      assert.equal(runScript(['--apply', ...args]).code, 1, folder);
    }
    assert.equal(existsSync(join(agentDir, 'models.json')), false);
    writeFileSync(config, JSON.stringify({ ...plain, extraFolders: ['~/work'] }));
    assert.equal(runScript(['--apply', ...args]).code, 0);
    assert.equal(runScript(['--check', ...args]).code, 0);
    assert.match(readFileSync(join(agentDir, 'local-scout', 'path-guard.ts'), 'utf8'), /EXTRA_FOLDERS: readonly string\[\] = \["~\/work"\];/);
    writeFileSync(config, JSON.stringify(plain));
    assert.equal(runScript(['--check', ...args]).code, 1);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});
