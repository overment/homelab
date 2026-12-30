import { closeSync, constants, fstatSync, openSync, readFileSync } from 'node:fs';
import { isDeepStrictEqual } from 'node:util';
import { document } from '../lib/project-json.mjs';
import { check, checkPolicy, fields, matches, record, repository, shared, slug } from '../../projects/project-policy.mjs';

// Only these labels can reach the report. An unclassified field blocks comparison.
const groups = {
  routes: ['engine', 'places'],
  registrations: ['repositories', 'pushOnEvents'],
  limits: ['limits'],
  grants: ['references', 'sandbox', ...shared],
  storage: ['runsFolder'],
};
const text = value => typeof value === 'string' && value.trim() && value.isWellFormed() && !/\p{Cc}/u.test(value);
const path = value => text(value) && value.startsWith('/');
function list(values, valid) {
  check(Array.isArray(values) && values.every(valid) && new Set(values).size === values.length);
}

function validate(copy) {
  fields(copy, ['machine', ...Object.values(groups).flat()]);
  const { machine, repositories, engine, places, limits, commandVariables, sandbox, runsFolder } = copy;
  check(matches(machine, slug) && Array.isArray(repositories));
  repositories.forEach(repository);
  checkPolicy(machine, copy);
  if (engine !== undefined) {
    fields(engine, ['provider', 'model', 'thinking']);
    check(text(engine.provider) && text(engine.model) && Object.values(engine).every(text));
  }
  if (places !== undefined) {
    list(places, value => matches(value, /^[a-z0-9][a-z0-9_-]*$/));
    check(places.length);
  }
  if (limits !== undefined) {
    fields(limits, ['mostRunsAtOneTime', 'mostRunMs', 'mostReviewRounds']);
    check(Object.keys(limits).length && Object.values(limits).every(n => Number.isSafeInteger(n) && n > 0));
  }
  if (sandbox !== undefined) check(['sandbox-exec', 'bwrap', 'none'].includes(sandbox));
  if (runsFolder !== undefined) check(path(runsFolder));
  for (const key of ['readOnlyFolders', 'writableFolders', 'localSockets']) {
    if (copy[key] !== undefined) list(copy[key], path);
  }
  if (copy.machServices !== undefined) list(copy.machServices, text);
  if (commandVariables !== undefined) {
    check(record(commandVariables) && Object.entries(commandVariables).every(([name, value]) =>
      /^[A-Za-z_][A-Za-z0-9_]*$/.test(name) && text(value)));
  }
}

function fixture(file) {
  const fd = openSync(file, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd, { bigint: true });
    check(stat.isFile() && stat.nlink === 1n && stat.size <= 1024 * 1024);
    const bytes = readFileSync(fd);
    check(bytes.length === Number(stat.size));
    const source = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
    // A fractional token can round to a safe integer in JSON.parse.
    const { value } = document(source, digits => check(/^[1-9][0-9]*$/.test(digits)));
    validate(value);
    return { bytes, value, stat };
  } finally {
    closeSync(fd);
  }
}

try {
  const args = process.argv.slice(2);
  check(args.length === 2 && args.every(file => file.endsWith('.fixture.json')));
  const [a, b] = args.map(fixture);
  check(a.stat.dev !== b.stat.dev || a.stat.ino !== b.stat.ino);
  check(a.value.machine === b.value.machine);
  const changed = Object.keys(groups).filter(group =>
    groups[group].some(key => !isDeepStrictEqual(a.value[key], b.value[key])));
  if (a.bytes.equals(b.bytes)) {
    console.log('bytes=equal structure=equal');
  } else {
    console.log(changed.length ? `bytes=different structure=different changed=${changed.join(',')}` :
      'bytes=different structure=equal formatting-only');
    process.exitCode = 1;
  }
} catch {
  // Parser, policy and filesystem errors can contain private values or paths.
  console.error('comparison=unknown');
  process.exitCode = 2;
}
