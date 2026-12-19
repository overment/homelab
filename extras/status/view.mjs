import {duration, evidence, issueKey, old} from './snapshot.mjs';

// Snapshot strings only enter the document as text, never markup.
function el(tag, classes, ...children) {
  const node = document.createElement(tag);
  node.className = classes;
  node.append(...children);
  return node;
}

const paths = {
  incident: 'M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3ZM12 9v4m0 4h.01',
  merge: 'M6 8v8M6 15c0-5 12-1 12-7M9 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M9 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0M21 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  arrow: 'M5 19 19 5M6 5h13v13',
  chevron: 'm9 6 6 6-6 6',
  build: 'M21 12a9 9 0 1 1-9-9m4 1 1 .5m2.5 2.5 .5 1M9 8l6 4-6 4Z',
  review: 'M1 12Q12-4 23 12 12 28 1 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  publication: 'M12 16V3L7 8m5-5 5 5M4 14v6h16v-6',
  waiting: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  blocked: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M5.7 5.7l12.6 12.6',
  desktop: 'M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM12 18v3m-4 0h8',
  laptop: 'M4 16V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10M4 16h16l2 4H2Z',
};

function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(svg.namespaceURI, 'path');
  path.setAttribute('d', paths[name]);
  svg.append(path);
  return svg;
}

const capital = word => word[0].toUpperCase() + word.slice(1);
const badge = items => el('span', 'count', items.length);
const gb = value => value === null ? 'Unknown' : `${value} GB`;
const ratio = (used, total) => used === null && total === null ? 'Unknown' : `${used ?? '?'} / ${total ?? '?'}`;

function age(time, sample) {
  const elapsed = duration(time, sample);
  if (elapsed === 'Unknown') return elapsed;
  const node = el('time', '', `${elapsed.split(' ')[0]} ago`);
  node.dateTime = time;
  node.title = new Date(time).toLocaleString();
  return node;
}

function link(key, repo, type, number, label) {
  const a = el('a', '', label, icon('arrow'));
  a.href = evidence(repo, type, number);
  a.id = `${key}:${type}:${number}`;
  a.title = `${repo} · ${type === 'pull' ? 'Pull request' : 'Issue'} #${number}`;
  a.setAttribute('aria-label', `${a.title} (opens in a new tab)`);
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}

function decisions(items, sample) {
  const groups = new Map();
  const list = el('ul', 'decisions');
  for (const d of items) {
    const key = d.repo;
    if (!groups.has(key)) {
      const entries = el('div', 'tickets');
      groups.set(key, entries);
      list.append(el('li', '', el('strong', '', key), entries));
    }
    const target = link(`decision:${d.repo}`, d.repo, d.kind === 'merge' ? 'pull' : 'issues', d.number,
      `${d.kind === 'merge' ? 'PR ' : ''}#${d.number}`);
    target.title = `${d.reason} · ${d.next}`;
    if (d.reason === 'GitHub: needs-owner' && !d.since) groups.get(key).append(target);
    else groups.get(key).append(el('div', 'decision', target, el('strong', '', d.reason),
      el('p', '', d.next), d.since ? age(d.since, sample) : ''));
  }
  return list;
}

// A native table with an adjacent details row for each disclosure button.
function table(name, labels, rows) {
  const head = el('tr', '', ...labels.map(label => {
    const column = el('th', '', label);
    column.scope = 'col';
    return column;
  }));
  const body = el('tbody', '');
  for (const {key, title, values, details} of rows) {
    const button = el('button', 'disclosure', icon('chevron'), title);
    button.id = key;
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-controls', `details:${key}`);
    const heading = el('th', '', button);
    heading.scope = 'row';
    const row = el('tr', 'item', heading);
    row.dataset.phase = values[0].className.split(' ')[1];
    for (const [index, value] of values.entries()) {
      const cell = el('td', '', value);
      cell.dataset.label = labels[index + 1];
      row.append(cell);
    }
    const cell = el('td', '', details);
    cell.colSpan = labels.length;
    const extra = el('tr', 'details', cell);
    extra.id = `details:${key}`;
    extra.hidden = true;
    body.append(row, extra);
  }
  const grid = el('table', name, el('thead', '', head), body);
  grid.setAttribute('aria-labelledby', `${name}-heading`);
  return grid;
}

function work(items, sample, live) {
  const rank = item => ({build: 0, review: 0, publication: 0, unknown: 1, waiting: 2, blocked: 3})[item.attempts[0].phase];
  const sorted = [...items].sort((a, b) => rank(a) - rank(b) ||
    (b.attempts[0].lastActivityAt ?? '').localeCompare(a.attempts[0].lastActivityAt ?? ''));
  const rows = sorted.map(item => {
    const {repo, issue, title, attempts, pull} = item;
    const key = `work:${issueKey(item)}`;
    const current = attempts[0];
    const phase = current.phase;
    const labels = {build: 'Build', review: 'Review', publication: 'Publishing', waiting: 'Waiting', blocked: 'Blocked', unknown: 'Unknown'};
    const links = el('div', 'links', link(key, repo, 'issues', issue, `Issue #${issue}`));
    if (pull !== null) links.append(link(key, repo, 'pull', pull, `Pull request #${pull}`));
    const history = attempts.map(a => el('li', '',
      el('strong', '', a.number === null ? 'Attempt unknown' : `Attempt ${a.number}`),
      el('span', '', `${capital(a.phase)} · ${a.host ?? 'Unknown host'} · ${duration(a.startedAt, a.endedAt ?? sample)} · `,
        a.endedAt === null ? 'Last activity ' : 'Ended ', age(a.endedAt ?? a.lastActivityAt, sample)),
      el('p', '', a.summary),
    ));
    return {
      key,
      title: el('span', 'issue', el('strong', '', repo, el('span', 'issue-no', ` #${issue}`)),
        live ? (pull ? el('span', 'pr', `PR ${pull}`) : '') : el('span', 'subtitle', title)),
      values: [el('span', `phase ${phase}`, icon(phase === 'unknown' ? 'waiting' : phase), labels[phase]), current.host ?? '—',
        live ? current.number ?? '—' : duration(current.startedAt, sample), current.lastActivityAt ? age(current.lastActivityAt, sample) : '—'],
      details: el('div', 'history', el('strong', '', title), el('ul', '', ...history), links),
    };
  });
  return table('work', ['Repository / issue', 'Phase', 'Machine', live ? 'Try' : 'Elapsed', 'Activity'], rows);
}

function cpu(value) {
  const meter = el('span', 'meter');
  meter.setAttribute('aria-hidden', 'true');
  for (let n = 0; n < 32; n++) meter.append(el('i', value !== null && n < Math.round(value * .32) ? 'used' : ''));
  return el('div', 'cpu', 'CPU', meter, value === null ? '—' : `${value}%`);
}

function poll(machine, sample) {
  if (machine.online === false) return el('span', 'offline', 'Offline');
  if (machine.online === null && machine.polledAt !== null) {
    return el('span', 'warning', `Stale · ${new Date(machine.polledAt).toLocaleString()}`);
  }
  if (machine.polledAt === null) return 'Unknown';
  const time = age(machine.polledAt, sample);
  if (old(Date.parse(sample), machine.polledAt)) return el('span', 'warning', 'Old · ', time);
  return time;
}

export function buildDetails({build, buildSource, watchCommit, liveRunCommits}) {
  const label = buildSource === undefined ? 'Legacy build' : buildSource === 'release' ? 'Selected release' :
    buildSource === 'app' ? 'Selected app' : 'Selected build';
  const mismatch = buildSource && watchCommit && build !== watchCommit;
  const runs = new Map();
  for (const sha of liveRunCommits ?? []) runs.set(sha, (runs.get(sha) ?? 0) + 1);
  return [
    [label, build ?? 'Unknown'],
    ['Watch startup', mismatch ? `Mismatch · ${watchCommit}` : watchCommit ?? 'Unknown'],
    ['Live run builds', liveRunCommits == null ? 'Unknown' :
      [...runs].map(([sha, n]) => `${n} × ${sha}`).join(', ') || 'None'],
  ];
}

function machineDetails(m) {
  const delta = m.diskDeltaGB24h;
  const fields = [
    ['Memory pressure', m.pressure ?? 'Unknown'], ['Swap used', gb(m.swapGB)], ['Disk capacity', gb(m.diskTotalGB)],
    ['Free disk Δ 24h', delta === null ? 'Unknown' : (delta > 0 ? '+' : '') + gb(delta)],
    ...buildDetails(m), ['Draining', m.draining === null ? 'Unknown' : m.draining ? 'Yes' : 'No'],
    ['Inference load', ratio(m.inferenceActive, m.inferenceLimit)],
    ['Host sample', m.polledAt === null ? 'Unknown' : new Date(m.polledAt).toLocaleString()],
  ];
  return el('dl', '', ...fields.map(([name, value]) => el('div', '', el('dt', '', name), el('dd', '', value))));
}

function machines(items, sample, active) {
  return el('div', 'nodes', ...items.map(m => {
    const low = m.diskFreeGB !== null && m.diskTotalGB !== null && m.diskFreeGB < m.diskTotalGB * 0.1;
    const status = m.online === false ? 'Offline' : !m.polledAt ? 'Unknown' : !m.online || old(Date.parse(sample), m.polledAt) ? 'Stale' : m.draining ? 'Draining' : 'Online';
    const count = active.filter(j => j.attempts[0].host === m.name).length;
    const claims = count ? ` · ${count} claim${count === 1 ? '' : 's'}` : '';
    const detail = el('div', 'node-detail', el('p', '', 'Host probe · ', poll(m, sample)), machineDetails(m));
    const toggle = el('button', 'disclosure node-head', el('span', `device ${m.kind}`, el('i', '')),
      el('span', 'machine', el('strong', '', m.name), el('span', `state ${status.toLowerCase()}`, status, claims)), icon('chevron'));
    toggle.id = `host:${encodeURIComponent(m.name)}`;
    detail.id = `details:${toggle.id}`;
    detail.hidden = true;
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-controls', detail.id);
    const metric = (label, text, cls = '') => el('span', '', label, el('strong', cls, text));
    return el('article', 'node', toggle, cpu(m.cpuPct), el('div', 'metrics',
      metric('Slots', ratio(m.slotsUsed, m.slotsTotal)), metric('Memory', m.pressure ? capital(m.pressure) : '—', m.pressure ?? ''),
      metric('Free disk', m.diskFreeGB == null ? '—' : m.diskFreeGB >= 1000 ? `${(m.diskFreeGB / 1000).toFixed(2)} TB` : gb(m.diskFreeGB), low ? 'warning' : '')), detail);
  }));
}

function recent(items, sample) {
  const list = rows => el('ul', 'outcomes', ...rows.map(item => el('li', '',
    el('span', `result ${item.result}`, icon(item.result === 'merged' ? 'merge' : 'blocked'), capital(item.result)),
    el('div', '', link(`recent:${item.repo}`, item.repo, 'issues', item.issue, `${item.repo} #${item.issue}`), el('p', '', item.title)), age(item.at, sample))));
  const node = el('div', '', list(items.slice(0, 5)));
  if (items.length > 5) {
    const toggle = el('summary', '', `Show ${items.length - 5} more`, icon('chevron'));
    toggle.id = 'recent';
    node.append(el('details', '', toggle, list(items.slice(5))));
  }
  return node;
}

function section(name, label, items, sample, render, empty) {
  const heading = el('h2', '', label);
  heading.id = `${name}-heading`;
  heading.tabIndex = -1;
  const node = el('section', name, heading);
  if (items?.length) {
    heading.append(badge(items));
    node.append(render(items, sample));
  } else {
    node.classList.add('quiet');
    node.append(el('span', '', items === null ? 'Data unavailable' : empty));
  }
  return node;
}

export function view({decisions: needs, work: jobs, machines: hosts, recent: results, sampledAt}, live, partial = false) {
  const content = document.createDocumentFragment();
  const queue = section('work', 'Work queue', jobs, sampledAt, (rows, at) => work(rows, at, live), 'No work observed');
  if (jobs?.length) {
    const filters = el('div', 'filters');
    for (const [mode, label] of [['all', 'All'], ['claimed', 'Claimed'], ['waiting', 'Waiting']]) {
      const button = el('button', '', label);
      button.id = `filter-${mode}`;
      button.dataset.mode = mode;
      button.setAttribute('aria-pressed', String(mode === 'all'));
      filters.append(button);
    }
    queue.querySelector('h2').after(filters);
    queue.append(el('p', 'no-match', 'No matching work'));
  }
  const active = jobs?.filter(j => ['build', 'review', 'publication'].includes(j.attempts[0].phase)) ?? [];
  const machinesPanel = section('machines', 'Fleet', hosts, sampledAt, (rows, at) => machines(rows, at, active));
  if (jobs && hosts) machinesPanel.querySelector('h2').append(el('span', 'fleet-total', `${active.length} verified claim${active.length === 1 ? '' : 's'}${partial ? ' · partial' : ''}`));
  const side = el('aside', '', section('needs', 'Needs you', needs, sampledAt, decisions, 'Nothing pending'),
    section('recent', 'Recent outcomes', results, sampledAt, recent, 'No recent outcomes'));
  content.append(machinesPanel, el('div', 'workspace', queue, side));
  if (live) content.append(el('footer', '', `Sampled ${new Date(sampledAt).toLocaleString()}. Activity includes lease renewals. Online means the machine answered, not that its watch is healthy. Claims are GitHub leases, not live engines. Slots count live builders and reviewers only. ? or — means unknown. Recent outcomes cover up to 10 merged PRs per repository.`));
  return content;
}
