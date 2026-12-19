#!/usr/bin/env node
import { execFileSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';

const query = `query ReviewStatus($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    pullRequest(number: $number) {
      number state isDraft headRefOid
      reviewRequests(first: 1) { totalCount }
      latestOpinionatedReviews(first: 50) {
        totalCount nodes { id state commit { oid } }
      }
    }
  }
}`;

function requireFact(condition) {
  if (!condition) throw Error('Incomplete review evidence');
}

const revision = value => typeof value === 'string' && /^(?!0{40}$)[a-f0-9]{40}$/.test(value);
const count = n => Number.isSafeInteger(n) && n >= 0;

function observed(result, repository, number) {
  requireFact(!result.errors);
  const repo = result.data.repository;
  requireFact(repo.nameWithOwner.toLowerCase() === repository.toLowerCase());
  const pr = repo.pullRequest;
  requireFact(pr.number === number && revision(pr.headRefOid));
  requireFact(['OPEN', 'CLOSED', 'MERGED'].includes(pr.state) && typeof pr.isDraft === 'boolean');
  const requests = pr.reviewRequests.totalCount;
  const { totalCount, nodes } = pr.latestOpinionatedReviews;
  requireFact(count(requests) && Array.isArray(nodes) && nodes.length === totalCount && totalCount <= 50);
  let approvals = 0, changes = 0, otherHead = 0;
  const seen = new Set();
  for (const { id, state, commit } of nodes) {
    requireFact(typeof id === 'string' && id.length > 0 && !seen.has(id));
    seen.add(id);
    requireFact(['APPROVED', 'CHANGES_REQUESTED'].includes(state) && revision(commit.oid));
    if (commit.oid !== pr.headRefOid) otherHead++;
    else if (state === 'APPROVED') approvals++;
    else changes++;
  }
  return { state: pr.state, draft: pr.isDraft, head: pr.headRefOid, requests,
    latestOpinions: { approvals, changes, otherHead },
    evidence: approvals + changes ? 'opinion-on-head' : requests ? 'request-only' : 'no-current-handoff-observed' };
}

export function reviewStatus(args, invoke = execFileSync) {
  const [repository, raw] = args;
  requireFact(args.length === 2 && /^[a-z0-9][a-z0-9-]{0,38}\/[a-z0-9_.-]{1,100}$/i.test(repository));
  const [owner, name] = repository.split('/');
  requireFact(!['.', '..'].includes(name) && /^[1-9]\d{0,9}$/.test(raw) && Number(raw) <= 2147483647);
  const number = Number(raw);
  const report = { repository, number, asOf: new Date().toISOString(), reviewActivity: 'unknown', observation: null };
  try {
    const text = invoke('gh', ['api', '--hostname', 'github.com', 'graphql', '-f', `query=${query}`,
      '-f', `owner=${owner}`, '-f', `name=${name}`, '-F', `number=${number}`], {
      stdio: ['ignore', 'pipe', 'ignore'], encoding: 'utf8', timeout: 15_000, maxBuffer: 1024 * 1024,
      env: { ...process.env, GH_PROMPT_DISABLED: '1' },
    });
    report.observation = observed(JSON.parse(text), repository, number);
  } catch {}
  return report;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const report = reviewStatus(process.argv.slice(2));
    console.log(JSON.stringify(report, null, 2));
    if (!report.observation) process.exitCode = 1;
  } catch {
    console.error('Usage: node review-status.mjs owner/name PR_NUMBER');
    process.exitCode = 2;
  }
}
