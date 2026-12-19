'use strict';
// One trusted Playwright installation, in an already network-isolated job.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { fork } = require('node:child_process');
const { once } = require('node:events');

const html = `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'">
<p id="proof">before</p><script>document.getElementById('proof').textContent = String(6 * 7)</script>`;
const version = /^\d{1,4}(?:\.\d{1,4}){1,3}$/;

// Only these reason codes cross the worker boundary. No driver text or paths.
const states = {
  'synthetic-dom': 'verified', 'expected-executable': 'absent', access: 'denied',
  'driver-metadata': 'unknown', 'executable-path': 'unknown', 'engine-version': 'unknown',
  driver: 'incompatible', executable: 'incompatible', engine: 'incompatible',
  'missing-display': 'start-failure', 'wrong-dom': 'start-failure', 'temp-directory': 'start-failure',
  operation: 'start-failure', timeout: 'start-failure', 'driver-exit': 'start-failure',
};

function failure(error) {
  if (error.name === 'TimeoutError') return 'timeout';
  if (/(?:cannot|unable to|failed to) (?:open|connect to) display|missing x server|no display available/i.test(error.message))
    return 'missing-display';
  if (['EACCES', 'EPERM'].includes(error.code) || /\b(EACCES|EPERM|permission denied|operation not permitted)\b/i.test(error.message))
    return 'access';
  if (['ENOEXEC', 'EBADARCH'].includes(error.code) || /bad cpu type|exec format error|incompatible architecture/i.test(error.message))
    return 'executable';
  return 'operation';
}

async function probe(driver, driverPin, enginePin) {
  let pkg;
  try {
    pkg = JSON.parse(fs.readFileSync(path.join(driver, 'package.json'), 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT' || error instanceof SyntaxError) return 'driver-metadata';
    throw error;
  }
  if (typeof pkg?.version !== 'string' || !version.test(pkg.version)) return 'driver-metadata';
  if (pkg.name !== 'playwright-core' || pkg.version !== driverPin) return 'driver';
  const { webkit } = require(path.join(driver, 'index.js'));
  const executablePath = webkit.executablePath();
  if (typeof executablePath !== 'string' || !path.isAbsolute(executablePath)) return 'executable-path';
  const browsers = process.env.PLAYWRIGHT_BROWSERS_PATH;
  if (!path.normalize(executablePath).startsWith(path.resolve(browsers) + path.sep)) return 'executable-path';
  try {
    if (!fs.realpathSync(executablePath).startsWith(fs.realpathSync(browsers) + path.sep)) return 'executable-path';
    if (!fs.statSync(executablePath).isFile()) return 'executable';
    fs.accessSync(executablePath, fs.constants.X_OK);
  } catch (error) {
    if (error.code === 'ENOENT') return 'expected-executable';
    throw error;
  }

  const browser = await webkit.launch({ executablePath, headless: true, timeout: 5000 });
  try {
    const actual = browser.version();
    if (typeof actual !== 'string' || !version.test(actual)) return 'engine-version';
    if (actual !== enginePin) return 'engine';
    const context = await browser.newContext({ offline: true, serviceWorkers: 'block', acceptDownloads: false });
    try {
      await context.route('**/*', route => route.abort());
      const page = await context.newPage();
      await page.setContent(html, { timeout: 3000 });
      const proof = await page.textContent('#proof', { timeout: 1000 });
      return proof === '42' ? 'synthetic-dom' : 'wrong-dom';
    } finally {
      await context.close();
    }
  } finally {
    await browser.close();
  }
}

async function isolated(args) {
  if (!path.isAbsolute(os.tmpdir())) return 'temp-directory';
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'webkit-check-'));
  try {
    // Set HOME and TMPDIR before loading the driver; never forward its logs.
    const child = fork(__filename, [], {
      cwd: root, execArgv: ['--no-global-search-paths'],
      stdio: ['ignore', 'ignore', 'ignore', 'ipc'], timeout: 15000, killSignal: 'SIGKILL',
      env: { HOME: root, CFFIXED_USER_HOME: root, TMPDIR: root, PATH: '/usr/bin:/bin',
             PLAYWRIGHT_BROWSERS_PATH: args[1] },
    });
    const closed = once(child, 'close');
    let result;
    child.on('message', message => { result = result === undefined ? message : null; });
    child.send(args);
    const [code, signal] = await closed;
    if (code === 124 || signal === 'SIGKILL') return 'timeout';
    return code === 0 && typeof result === 'string' && Object.hasOwn(states, result) ? result : 'driver-exit';
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

async function main([role, ...args]) {
  const [driver, browsers, driverPin, enginePin] = args;
  if (!['builder', 'reviewer'].includes(role) || args.length !== 4 ||
      !path.isAbsolute(driver) || !path.isAbsolute(browsers) || !version.test(driverPin) || !version.test(enginePin)) {
    console.error('Usage: node webkit-check.cjs builder|reviewer DRIVER_DIR BROWSERS_DIR DRIVER_VERSION ENGINE_VERSION');
    process.exitCode = 2;
    return;
  }
  const reason = await isolated(args).catch(failure);
  const state = states[reason];
  console.log(JSON.stringify({ role, state, reason, testedAt: new Date().toISOString() }));
  process.exitCode = state === 'verified' ? 0 : 1;
}

if (process.send) {
  // Allow Playwright's exit handlers to tear down a stuck launch before the outer deadline.
  setTimeout(() => process.exit(124), 12000);
  process.once('message', ([driver, , driverPin, enginePin]) => {
    probe(driver, driverPin, enginePin).catch(failure).then(result => process.send(result, () => process.exit(0)));
  });
} else {
  main(process.argv.slice(2));
}
