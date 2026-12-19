'use strict';

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const https = require('node:https');
const { directory, parseOrigin, lookup, healthy } = require('./policy.cjs');
const { createHash } = require('node:crypto');
const { fork } = require('node:child_process');

const maxAge = 3 * 60 * 1000;
const threshold = 3;
const timeout = 5000;

function privateFile(file) {
  const fd = fs.openSync(file, fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
  try {
    const stat = fs.fstatSync(fd);
    if (!stat.isFile() || stat.uid !== process.getuid() || stat.nlink !== 1 ||
        (stat.mode & 0o7777) !== 0o600 || stat.size > 1024) throw Error();
    const bytes = Buffer.alloc(1025);
    if (fs.readSync(fd, bytes) !== stat.size) throw Error();
    return bytes.toString('latin1', 0, stat.size);
  } finally {
    fs.closeSync(fd);
  }
}

function origin(home) {
  return parseOrigin(privateFile(path.join(home, '.config', directory, 'origin')));
}

// Node shutdown can wait for a blocked system lookup even after request.destroy().
// Only the child uses DNS. The parent keeps the lock and records the timeout.
function isolatedProbe(url) {
  return new Promise((resolve, reject) => {
    const child = fork(__filename, ['probe'], {
      stdio: 'ignore', execArgv: [], timeout, killSignal: 'SIGKILL',
    });
    child.once('error', reject);
    child.once('exit', code => {
      if (code === 2) reject(Error()); // Configuration changed before the child started.
      else resolve(code === 0);
    });
    child.send(url);
  });
}

function probe(target) {
  return new Promise(resolve => {
    // One deadline for DNS, connection, TLS, headers and the entire response.
    const timer = setTimeout(() => finish(false), timeout);
    let request, finished = false;
    function finish(ok) {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      request?.destroy();
      resolve(ok);
    }
    try {
      request = https.get(`${target}/healthz`, {
        agent: false, lookup, rejectUnauthorized: true, maxHeaderSize: 8192,
      }, response => {
        response.on('error', () => finish(false));
        if (response.statusCode !== 200) return finish(false);
        const chunks = [];
        let size = 0;
        response.on('data', chunk => {
          size += chunk.length;
          if (size > 1024) return finish(false);
          chunks.push(chunk);
        });
        response.on('end', () => finish(response.complete && healthy(Buffer.concat(chunks).toString('utf8'))));
        response.on('close', () => finish(false));
      });
      request.on('error', () => finish(false));
    } catch { finish(false); }
  });
}

function load(file, target) {
  let text;
  try { text = privateFile(file); } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
  const state = JSON.parse(text);
  if (text !== JSON.stringify(state) || Object.keys(state).length !== 6) throw Error();
  validate(state);
  return state.target === target ? state : null;
}

function validate({ lastAttempt, lastSuccess, misses, incident, transitionAt }) {
  const time = n => Number.isSafeInteger(n) && n > 0 && n <= lastAttempt;
  if (!time(lastAttempt) || lastAttempt > Date.now() ||
      !(lastSuccess === null || time(lastSuccess)) ||
      !Number.isSafeInteger(misses) || misses < 0 || (!misses && lastSuccess !== lastAttempt) ||
      incident !== (misses >= threshold) ||
      !(transitionAt === null || time(transitionAt))) throw Error();
  if (incident) {
    // The third miss opens the incident. A later success would have closed it.
    if (transitionAt === null || (lastSuccess !== null && transitionAt <= lastSuccess) ||
        (misses === threshold && transitionAt !== lastAttempt)) throw Error();
  } else if (transitionAt !== null && (lastSuccess === null || transitionAt > lastSuccess)) throw Error();
}

function status(state) {
  if (!state || Date.now() - state.lastAttempt >= maxAge) return 'unknown';
  if (state.incident) return 'down';
  return state.misses ? 'miss' : 'healthy';
}

async function check(file, url, target, request) {
  // macOS O_EXLOCK, as in the watchdog. A crash releases the writer lock.
  const { O_RDWR, O_CREAT, O_NOFOLLOW, O_NONBLOCK } = fs.constants;
  if (process.platform !== 'darwin') throw Error();
  const O_EXLOCK = 0x20;
  const lock = fs.openSync(`${file}.lock`, O_RDWR | O_CREAT | O_NOFOLLOW | O_NONBLOCK | O_EXLOCK, 0o600);
  try {
    const previous = load(file, target);
    const ok = await request(url);
    const lastAttempt = Date.now();
    const misses = ok ? 0 : (previous?.misses ?? 0) + 1;
    if (previous && lastAttempt < previous.lastAttempt) throw Error();
    const incident = misses >= threshold;
    const changed = incident !== (previous?.incident ?? false);
    const state = {
      target, lastAttempt, lastSuccess: ok ? lastAttempt : previous?.lastSuccess ?? null,
      misses, incident, transitionAt: changed ? lastAttempt : previous?.transitionAt ?? null,
    };
    validate(state);
    const temp = `${file}.new`;
    fs.rmSync(temp, { force: true });
    fs.writeFileSync(temp, JSON.stringify(state), { flag: 'wx', mode: 0o600, flush: true });
    fs.renameSync(temp, file);
    if (changed) return incident ? 'incident' : 'recovery';
    return status(state);
  } finally {
    fs.closeSync(lock);
  }
}

async function run(command, home, request = probe) {
  try {
    const url = origin(home);
    const target = createHash('sha256').update(url).digest('hex');
    const dir = path.join(home, '.local/share', directory);
    if (command === 'check') fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    const stat = fs.lstatSync(dir);
    if (!stat.isDirectory() || stat.uid !== process.getuid() || (stat.mode & 0o7777) !== 0o700) throw Error();
    const file = path.join(dir, 'state.json');
    if (command === 'status') return status(load(file, target));
    if (command === 'check' && !process.env.NODE_DEBUG && !process.env.NODE_DEBUG_NATIVE) {
      return await check(file, url, target, request);
    }
  } catch { /* Never log the origin, errors or response. */ }
  return 'unknown';
}

module.exports = { run, healthy };
if (require.main === module) {
  const command = process.argv.length === 3 ? process.argv[2] : null;
  if (command === 'probe' && process.send) {
    process.exitCode = 2;
    process.once('message', async url => {
      try {
        if (url !== origin(os.homedir())) return;
        process.exitCode = await probe(url) ? 0 : 1;
      } catch { /* No diagnostic output from the child. */ }
    });
  } else {
    run(command, os.homedir(), isolatedProbe).then(result => {
      fs.writeSync(1, `${result}\n`);
      process.exitCode = ['healthy', 'recovery'].includes(result) ? 0 : 1;
    });
  }
}
