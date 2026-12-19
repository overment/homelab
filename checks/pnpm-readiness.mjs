// The operator supplies the reviewed, unpacked pnpm package, never a PATH shim.
import { spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import {
  lstatSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync,
} from 'node:fs';
import { isAbsolute, join, resolve } from 'node:path';

const version = '10.11.0';
const store = '/nix/store/';
const [provider, ...extra] = process.argv.slice(2);

function check() {
  if (process.env.LIMEN_INSIDE_THE_SANDBOX !== 'sandbox-exec') return 'not-a-mac-job';
  if (extra.length || !provider?.startsWith(store) || resolve(provider) !== provider ||
      !/^[0-9a-df-np-sv-z]{32}-/.test(provider.slice(store.length))) return 'expected-approved-store-package';

  const bundle = `${provider}/dist/pnpm.cjs`;
  const manifest = `${provider}/package.json`;
  try {
    for (const file of [manifest, bundle]) {
      if (realpathSync(file) !== file || !lstatSync(file).isFile()) return 'invalid-package';
    }
    const pkg = JSON.parse(readFileSync(manifest, 'utf8'));
    if (pkg.name !== 'pnpm') return 'invalid-package';
    if (pkg.version !== version) return 'wrong-version';
  } catch (error) {
    return error.code === 'ENOENT' ? 'missing-package' : 'unusable-package';
  }

  if (!isAbsolute(process.env.TMPDIR ?? '')) return 'missing-job-scratch';
  const root = mkdtempSync(join(realpathSync(process.env.TMPDIR), 'pnpm-readiness-'));
  try {
    const home = join(root, 'home');
    const cwd = join(root, 'work');
    const tmp = join(root, 'tmp');
    for (const dir of [home, cwd, tmp]) mkdirSync(dir);
    const name = `fixture-${randomUUID()}`;
    writeFileSync(join(cwd, 'package.json'), JSON.stringify({ name, version: '1.0.0', private: true }));
    writeFileSync(join(cwd, 'pnpm-workspace.yaml'), 'packages:\n  - packages/*\n');
    const env = {
      HOME: home, TMPDIR: tmp, PATH: home, CI: 'true',
      PNPM_HOME: join(home, 'pnpm'), npm_config_store_dir: join(home, 'store'),
      npm_config_userconfig: join(home, '.npmrc'), npm_config_globalconfig: join(home, 'global.npmrc'),
      npm_config_manage_package_manager_versions: 'false', npm_config_update_notifier: 'false',
      npm_config_offline: 'true', npm_config_ignore_scripts: 'true', npm_config_ignore_pnpmfile: 'true',
    };
    function run(...args) {
      const result = spawnSync(process.execPath, [
        '--no-global-search-paths', '--permission', `--allow-fs-read=${provider}`,
        `--allow-fs-read=${root}`, `--allow-fs-write=${root}`, bundle, ...args,
      ], {
        cwd, env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
        timeout: 5000, killSignal: 'SIGKILL', maxBuffer: 65536,
      });
      if (result.error || result.status !== 0) return null;
      return result.stdout.trim();
    }
    const reported = run('--version');
    if (!reported) return 'unusable-package';
    if (reported !== version) return 'wrong-version';
    // List the generated project itself, not dependencies or scripts from a checkout.
    try {
      const rows = JSON.parse(run('list', '--depth=-1', '--json'));
      if (Array.isArray(rows) && rows.length === 1 && rows[0].name === name &&
          rows[0].version === '1.0.0' && rows[0].path === cwd) return 'ready';
    } catch { /* Invalid output is not proof, even with exit status zero. */ }
    return 'list-failed';
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

let status;
try { status = check(); } catch { status = 'scratch-failed'; }
console.log(`pnpm required=${version} tool=${status} project=not-tested`);
if (status !== 'ready') process.exitCode = 1;
