import {feed, tickets} from './source.mjs';

const text = value => typeof value === 'string' && value.trim().length > 0 && value.length <= 512;
const count = value => Number.isSafeInteger(value) && value >= 0;
const positive = value => count(value) && value > 0;
const amount = value => Number.isFinite(value) && value >= 0;
const flag = value => typeof value === 'boolean';
export const commit = value => typeof value === 'string' && /^(?!0{40}$)[a-f0-9]{40}$/.test(value);
export const runCommits = (values, slots) => Array.isArray(values) && values.length <= 128 && values.length === slots &&
  values.every(value => value === 'unknown' || commit(value));
const nullable = check => value => value === null || check(value);
const oneOf = (...choices) => value => choices.includes(value);
const timestamp = value => text(value) && Number.isFinite(Date.parse(value)) &&
  new Date(value).toISOString() === value;
const repo = value => text(value) && /^[a-zA-Z0-9][a-zA-Z0-9-]*\/[a-zA-Z0-9][a-zA-Z0-9_.-]*$/.test(value);

function record(fields) {
  return value => value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Object.keys(value).length === Object.keys(fields).length &&
    Object.entries(fields).every(([key, check]) => check(value[key]));
}

function list(check, key) {
  return items => Array.isArray(items) && items.every(check) &&
    new Set(items.map(key)).size === items.length;
}

// Only these two routes on this origin can become links. Never take a URL from a sample.
export function evidence(project, type, number) {
  if (!repo(project) || !oneOf('issues', 'pull')(type) || !positive(number)) {
    throw new Error('Invalid evidence');
  }
  return `${tickets ?? '#'}${project}/${type}/${number}`;
}

const decision = record({
  kind: oneOf('incident', 'merge'), reason: text, next: text, since: nullable(timestamp),
  repo, number: positive,
});
const attempt = record({
  number: nullable(positive), phase: oneOf('build', 'review', 'publication', 'waiting', 'blocked', 'unknown'),
  host: nullable(text), startedAt: nullable(timestamp), lastActivityAt: nullable(timestamp),
  endedAt: nullable(timestamp), summary: text,
});
const issue = record({
  repo, issue: positive, title: text, pull: nullable(positive),
  attempts: list(a => attempt(a) && (a.number !== null ||
    (['waiting', 'blocked', 'unknown'].includes(a.phase) && a.host === null && a.startedAt === null && a.endedAt === null)),
    item => item.number),
});
const machineFields = {
  name: text, kind: oneOf('desktop', 'laptop'), online: nullable(flag), polledAt: nullable(timestamp),
  slotsUsed: nullable(count), slotsTotal: nullable(positive), cpuPct: nullable(n => amount(n) && n <= 100),
  pressure: nullable(oneOf('normal', 'warning', 'critical')), swapGB: nullable(amount),
  diskFreeGB: nullable(amount), diskTotalGB: nullable(amount), diskDeltaGB24h: nullable(Number.isFinite),
  draining: nullable(flag), inferenceActive: nullable(count), inferenceLimit: nullable(positive),
};
// Older v1 snapshots have an unqualified build, never evidence of selection or startup.
const legacyMachine = record({...machineFields, build: nullable(text)});
const measuredMachine = record({...machineFields, build: nullable(commit), buildSource: nullable(oneOf('app', 'release')),
  watchCommit: nullable(commit), liveRunCommits: nullable(Array.isArray)});
const machine = value => legacyMachine(value) || (measuredMachine(value) &&
  (value.build === null) === (value.buildSource === null) &&
  (value.liveRunCommits === null || runCommits(value.liveRunCommits, value.slotsUsed)));
const outcome = record({repo, issue: positive, title: text, result: oneOf('merged', 'closed', 'failed'), at: timestamp});
export const issueKey = item => `${item.repo}#${item.issue}`;
export const snapshot = record({
  version: oneOf(1), sampledAt: timestamp,
  decisions: nullable(list(decision, item => `${item.kind}:${item.repo}#${item.number}`)),
  work: nullable(list(item => issue(item) && item.attempts.length > 0 &&
    item.attempts[0].endedAt === null, issueKey)),
  machines: value => value === null || (list(machine, item => item.name)(value) && value.length === 4),
  recent: nullable(list(outcome, issueKey)),
});

export const demos = ['active', 'idle', 'mixed', 'long', 'error'];
// Optional response metadata, separate from the strict v1 body: failed
// GitHub reads and their last good dates. Never display a diagnostic string.
export const missedReads = list(pair => Array.isArray(pair) && pair.length === 2 &&
  repo(pair[0]) && (pair[1] === 'partial' || nullable(timestamp)(pair[1])), pair => pair[0]);

export async function loadSnapshot(demo, onMissed = () => {}) {
  if (!demos.includes(demo) && !(demo === null && feed)) throw new Error('Unknown demo');
  const path = demo === null ? feed : `./fixtures/${demo}.json`;
  const response = await fetch(path, {
    mode: 'same-origin', credentials: 'omit', redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(10000),
  });
  if (!response.ok) throw new Error('Refresh failed');
  const data = await response.json();
  const missed = JSON.parse(response.headers.get('Home-Lab-Missed') ?? '[]');
  if (!snapshot(data) || !missedReads(missed)) throw new Error('Invalid snapshot');
  onMissed(missed);
  return data;
}

export const old = (now, time) => time !== null && now - Date.parse(time) > 120_000;

export function duration(from, to) {
  if (from === null || to === null) return 'Unknown';
  const seconds = Math.floor((Date.parse(to) - Date.parse(from)) / 1000);
  if (seconds < 0) return 'Unknown';
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ${minutes % 60}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}
