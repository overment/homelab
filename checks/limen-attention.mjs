#!/usr/bin/env node
import { execFileSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';

const DEFAULT_REVIEWER = 'limen-reviewer';

const query = `query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    issues(first: 100, states: OPEN, labels: ["needs-owner"]) { totalCount nodes { number } }
    pullRequests(first: 60, states: OPEN) {
      totalCount nodes {
        number headRefName headRefOid isCrossRepository headRepository { nameWithOwner }
        isDraft reviewDecision latestOpinionatedReviews(first: 24) {
          totalCount nodes { state author { __typename login } commit { oid } submittedAt }
        }
      }
    }
  }
}`;

function check(ok) {
  if (!ok) throw Error('Incomplete observation');
}

const positive = n => Number.isSafeInteger(n) && n > 0;
const revision = oid => typeof oid === 'string' && /^(?!0{40}$)[a-f0-9]{40}$/.test(oid);
const iso = ms => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');

function page(nodes, count, limit, key) {
  check(Array.isArray(nodes) && nodes.length === count && count <= limit);
  if (key) {
    const ids = nodes.map(row => row[key]);
    check(ids.every(positive) && new Set(ids).size === count);
  }
  return nodes;
}

function opinions(pull, reviewerLogin) {
  const { nodes, totalCount } = pull.latestOpinionatedReviews;
  const humans = new Set();
  let reviewer = null;
  for (const { state, author, commit, submittedAt } of page(nodes, totalCount, 24)) {
    check(['APPROVED', 'CHANGES_REQUESTED'].includes(state) && revision(commit.oid));
    check(typeof submittedAt === 'string' && Number.isFinite(Date.parse(submittedAt)));
    check(['Bot', 'User'].includes(author.__typename) && typeof author.login === 'string' && author.login.length > 0);
    const same = commit.oid === pull.headRefOid;
    if (author.__typename === 'User' && state === 'CHANGES_REQUESTED') {
      humans.add(same ? 'current-revision' : 'other-revision');
    }
    if (author.__typename === 'Bot' && author.login === reviewerLogin) {
      check(reviewer === null);
      reviewer = { verdict: state.toLowerCase().replaceAll('_', '-'), revision: same ? 'current' : 'other' };
    }
  }
  const humanChanges = humans.size > 1 ? 'both' : [...humans][0] ?? null;
  return { reviewer, humanChanges };
}

function queue(repo, read, reviewerLogin) {
  const [owner, name] = repo.split('/');
  const result = read(['graphql', '-f', `query=${query}`, '-f', `owner=${owner}`, '-f', `name=${name}`]);
  check(!result.errors);
  const { nameWithOwner, issues, pullRequests } = result.data.repository;
  check(nameWithOwner.toLowerCase() === repo.toLowerCase());
  const base = `https://github.com/${repo}`;
  const held = page(issues.nodes, issues.totalCount, 100, 'number').map(i => `${base}/issues/${i.number}`);
  const pulls = [];
  for (const pr of page(pullRequests.nodes, pullRequests.totalCount, 60, 'number')) {
    check(typeof pr.headRefName === 'string');
    const match = /^run\/([1-9]\d*)$/.exec(pr.headRefName);
    if (!match || pr.isCrossRepository === true) continue;
    check(pr.isCrossRepository === false && pr.headRepository.nameWithOwner === nameWithOwner);
    check(positive(Number(match[1])) && revision(pr.headRefOid) && typeof pr.isDraft === 'boolean');
    check([null, 'APPROVED', 'CHANGES_REQUESTED', 'REVIEW_REQUIRED'].includes(pr.reviewDecision));
    pulls.push({ url: `${base}/pull/${pr.number}`, issue: Number(match[1]), head: pr.headRefOid,
      draft: pr.isDraft, github: pr.reviewDecision, ...opinions(pr, reviewerLogin) });
  }
  return { held, pulls };
}

function receipts(repo, read, from, until) {
  const base = `repos/${repo}/actions/workflows`;
  const listing = read([`${base}?per_page=100`]);
  const workflows = page(listing.workflows, listing.total_count, 100, 'id');
  check(workflows.every(w => typeof w.path === 'string' && w.path.length));
  const matches = workflows.filter(w => w.path === '.github/workflows/limen-wake.yml');
  if (matches.length === 0) return { state: 'absent' };
  check(matches.length === 1);
  const [workflow] = matches;
  const disabled = ['disabled_inactivity', 'disabled_manually', 'disabled_fork'].includes(workflow.state);
  check(disabled || workflow.state === 'active');
  const dates = encodeURIComponent(`${from}..${until}`);
  const runs = read([`${base}/${workflow.id}/runs?per_page=100&created=${dates}`]);
  const counts = { success: 0, failure: 0, skipped: 0, other: 0 };
  const failures = [];
  for (const r of page(runs.workflow_runs, runs.total_count, 100, 'id')) {
    const created = r.created_at;
    check(r.workflow_id === workflow.id && typeof created === 'string' && iso(Date.parse(created)) === created);
    check(created >= from && created <= until);
    if (r.status !== 'completed') {
      check(['queued', 'waiting', 'pending', 'requested', 'in_progress'].includes(r.status) && r.conclusion === null);
      counts.other++;
      continue;
    }
    check(typeof r.conclusion === 'string' && r.conclusion.length > 0);
    const outcome = ['success', 'failure', 'skipped'].includes(r.conclusion) ? r.conclusion : 'other';
    counts[outcome]++;
    if (outcome === 'failure') {
      failures.push({ url: `https://github.com/${repo}/actions/runs/${r.id}`, finishEvent: `limen-wake-${r.id}`, created });
    }
  }
  failures.sort((a, b) => b.created.localeCompare(a.created) || a.url.localeCompare(b.url));
  return { state: disabled ? 'disabled' : 'active', from, until, counts, failures: failures.slice(0, 3) };
}

export function attention(repo, read, now, reviewerLogin = DEFAULT_REVIEWER) {
  check(typeof repo === 'string' && /^[a-z0-9][a-z0-9-]{0,38}\/[a-z0-9_.-]{1,100}$/i.test(repo));
  check(!['.', '..'].includes(repo.split('/')[1]));
  check(/^[a-z0-9][a-z0-9-]{0,99}$/i.test(reviewerLogin));
  const until = iso(now);
  const from = iso(now - 86_400_000);
  const report = { repository: repo, asOf: until, complete: false, held: null, pulls: null, wake: { state: 'unknown' } };
  try { Object.assign(report, queue(repo, read, reviewerLogin)); } catch {}
  try { report.wake = receipts(repo, read, from, until); } catch {}
  report.complete = report.pulls !== null && report.wake.state !== 'unknown';
  return report;
}

function read(args) {
  const text = execFileSync('gh', ['api', '--hostname', 'github.com', ...args], {
    encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 15_000, maxBuffer: 8 * 1024 * 1024,
    env: { ...process.env, GH_PROMPT_DISABLED: '1' },
  });
  return JSON.parse(text);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    check([3, 4].includes(process.argv.length));
    const report = attention(process.argv[2], read, Date.now(), process.argv[3]);
    console.log(JSON.stringify(report, null, 2));
    if (!report.complete) process.exitCode = 1;
  } catch {
    console.error('Usage: node limen-attention.mjs owner/name [reviewer-app-login]');
    process.exitCode = 2;
  }
}
