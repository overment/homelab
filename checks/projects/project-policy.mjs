class Refusal extends Error {}
function check(ok, message) {
  if (!ok) throw new Refusal(message);
}

const slug = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const matches = (value, pattern) => typeof value === 'string' && pattern.test(value);
function fields(value, allowed, where) {
  check(record(value) && Object.keys(value).every(key => allowed.includes(key)), `Invalid fields in ${where}.`);
}

// A spelling must be unique across both declarations and all host copies.
const names = new Map();
function repository(name) {
  check(matches(name, /^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\/[A-Za-z0-9_.-]{1,100}$/) &&
    name.indexOf('/') <= 39 && !/\/(?:\.|\.\.)$|\.git$/i.test(name), 'Expected a full owner/repository.');
  const key = name.toLowerCase();
  check(!names.has(key) || names.get(key) === name, `Case alias for ${names.get(key)}.`);
  names.set(key, name);
}

function grants(list, repo) {
  check(Array.isArray(list), `Invalid references for ${repo}.`);
  check(list.length <= 8, `At most 8 grants per repository: ${repo}.`);
  const ids = new Set();
  const digests = new Set();
  for (const grant of list) {
    fields(grant, ['id', 'sha256'], repo);
    check(matches(grant.id, slug) && matches(grant.sha256, /^[0-9a-f]{64}$/), `Invalid grant for ${repo}.`);
    check(grant.id.length <= 48, `Grant IDs for ${repo} may have at most 48 characters.`);
    check(!ids.has(grant.id), `Duplicate grant id for ${repo}.`);
    check(!digests.has(grant.sha256), `Duplicate grant digest for ${repo}.`);
    ids.add(grant.id);
    digests.add(grant.sha256);
  }
  return list;
}

// A watch can keep the previous configuration if the replacement is invalid.
// Never invent a fallback repository or rewrite unmanaged event policy.
function checkPolicy(machine, { repositories, pushOnEvents, references, sandbox }) {
  check(repositories.length, `${machine}: empty repository list. Review retirement of the watch manually before removing the last repository. No revocation.`);
  if (pushOnEvents !== undefined) {
    check(Array.isArray(pushOnEvents) && pushOnEvents.every(repo => repositories.includes(repo)),
      `${machine}: pushOnEvents must list only scheduled repositories. Review and update that policy separately first. No revocation.`);
  }
  check(new Set(repositories).size === repositories.length, `Ambiguous copy for ${machine}.`);
  if (references === undefined) return;
  check(record(references) && Object.keys(references).length, `Invalid or empty references on ${machine}.`);
  check(sandbox !== 'none', `${machine}: grants require a sandbox. Review the machine policy separately.`);
  for (const [repo, list] of Object.entries(references)) {
    check(repositories.includes(repo) && grants(list, repo).length, `Unscheduled or empty references on ${machine}.`);
  }
}

const shared = ['readOnlyFolders', 'writableFolders', 'localSockets', 'machServices', 'commandVariables'];

export { Refusal, check, checkPolicy, fields, grants, matches, record, repository, shared, slug };
