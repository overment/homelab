import {demos, loadSnapshot, old} from './snapshot.mjs';
import {feed, tickets} from './source.mjs';
import {view} from './view.mjs';

const fleet = document.querySelector('#fleet');
const freshness = document.querySelector('#freshness');
const notice = document.querySelector('#notice');
const button = document.querySelector('#refresh');
const demo = new URLSearchParams(location.search).get('demo') ?? (feed ? null : 'active');
if (demo !== null) {
  document.querySelector('#demo').hidden = false;
  document.title = 'Home Lab · Demo data';
}

function expand(toggle, open) {
  toggle.setAttribute('aria-expanded', String(open));
  document.getElementById(toggle.getAttribute('aria-controls')).hidden = !open;
}

let mode = 'all';
function filterWork() {
  const rows = [...fleet.querySelectorAll('tr.item')];
  for (const row of rows) {
    const phase = row.dataset.phase;
    row.hidden = mode === 'claimed' ? !['build', 'review', 'publication'].includes(phase) : mode !== 'all' && phase !== mode;
    const button = row.querySelector('button');
    row.nextElementSibling.hidden = row.hidden || button.getAttribute('aria-expanded') !== 'true';
  }
  for (const button of fleet.querySelectorAll('[data-mode]')) button.setAttribute('aria-pressed', String(mode === button.dataset.mode));
  const empty = fleet.querySelector('.no-match');
  if (empty) empty.hidden = rows.some(row => !row.hidden);
}

fleet.addEventListener('click', event => {
  const filter = event.target.closest('[data-mode]');
  if (filter) {
    mode = filter.dataset.mode;
    filterWork();
  }
  const toggle = event.target.closest('.disclosure');
  if (toggle) expand(toggle, toggle.getAttribute('aria-expanded') !== 'true');
});

// Identities follow issues and hosts, not positions in the latest snapshot.
function update(data, partial) {
  const focused = fleet.contains(document.activeElement) ? document.activeElement : null;
  const heading = focused?.closest('section')?.querySelector('h2');
  const open = fleet.querySelectorAll('[aria-expanded=true]');
  const recentOpen = fleet.querySelector('details')?.open;
  const content = view(data, demo === null, partial);
  if (!tickets) for (const ticket of content.querySelectorAll('a')) ticket.replaceWith(ticket.textContent);
  const outcomes = content.querySelector('details');
  if (outcomes && recentOpen) outcomes.open = true;
  fleet.replaceChildren(content);
  for (const previous of open) {
    const current = document.getElementById(previous.id);
    if (current) expand(current, true);
  }
  filterWork();
  if (focused) {
    const target = document.getElementById(focused.id) ?? document.getElementById(heading?.id) ?? fleet.querySelector('h2');
    target.focus({preventScroll: true});
  }
}

let sample;
let missed = [];
let lastSuccess;
let fetching = false;
let failed = false;

function showStatus() {
  const stale = failed || (sample && demo === null && old(Date.now(), sample.sampledAt));
  const time = lastSuccess?.toLocaleTimeString([], {hour12: false});
  const warnings = [];
  if (!sample) {
    warnings.push(demo !== null && !demos.includes(demo) ? 'Unknown demo.' : 'No snapshot available. Use Refresh to try again.');
  } else if (stale) {
    const reason = failed ? 'Refresh failed.' : 'The collector sample is old.';
    warnings.push(`${reason} Showing stale data from ${new Date(sample.sampledAt).toLocaleString()}.`);
  }
  for (const [repo, at] of missed) {
    const state = at === 'partial' ? 'limited results or unverified locks' : at ? 'stale since ' + new Date(at).toLocaleString() : 'unavailable';
    warnings.push(`${repo}: ${state}.`);
  }
  freshness.className = warnings.length ? 'warning' : 'fresh';
  freshness.title = lastSuccess?.toLocaleString() ?? 'No successful refresh';
  const prefix = stale ? 'Stale · ' : missed.length ? 'Partial · ' : '';
  freshness.textContent = sample ? `${prefix}Refreshed ${time}` : 'Unavailable';
  notice.hidden = !warnings.length;
  notice.textContent = warnings.join(' ');
}

async function refresh() {
  if (fetching) return;
  fetching = true;
  button.setAttribute('aria-busy', 'true');
  try {
    let gaps;
    const data = await loadSnapshot(demo, values => { gaps = values; });
    if (sample && data.sampledAt < sample.sampledAt) throw new Error('Older snapshot');
    // A repeat of the same snapshot need not disturb the DOM or text selection.
    if (JSON.stringify(data) !== JSON.stringify(sample) || Boolean(gaps.length) !== Boolean(missed.length)) {
      update(data, Boolean(gaps.length));
    }
    sample = data;
    missed = gaps;
    lastSuccess = new Date();
    failed = false;
  } catch {
    failed = true;
  } finally {
    fetching = false;
    button.removeAttribute('aria-busy');
    showStatus();
  }
}

button.addEventListener('click', refresh);
if (feed) setInterval(refresh, 30_000);
refresh();
