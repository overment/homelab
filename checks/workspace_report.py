"""Offline tool findings only. Supply a trusted operator file."""

import json
import re
import sys
from datetime import datetime, timezone


ROLES = ('builder', 'reviewer')
ACTIONS = {
    'unavailable': ('operator', 'review-access-or-availability'),
    'incompatible': ('operator', 'reconcile-recipe-and-environment'),
    'unverified': ('operator', 'obtain-current-role-proof'),
    'ready': ('consumer', 'verify-private-project-separately'),
}


def require(condition):
    if not condition:
        raise ValueError


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result))
    return result


def fields(obj, names):
    return isinstance(obj, dict) and obj.keys() == set(names.split())


def read(stream, limit):
    data = stream.read(limit + 1)
    require(len(data) <= limit)
    return json.loads(data.decode('utf-8'), object_pairs_hook=unique)


def requirements(document):
    # Schema 1. Validate paths as data; never open them or use them as arguments.
    require(fields(document, 'schema capabilities') and type(document['schema']) is int and document['schema'] == 1)
    items = document['capabilities']
    require(isinstance(items, list) and 1 <= len(items) <= 16)
    names = set()
    for item in items:
        require(fields(item, 'name required inputs') or fields(item, 'name required inputs group'))
        name, paths = item['name'], item['inputs']
        require(re.fullmatch('[a-z][a-z0-9-]{0,62}', name) and name not in names)
        names.add(name)
        require(type(item['required']) is bool and isinstance(paths, list) and 1 <= len(paths) <= 64)
        seen = {}
        for path in paths + ([item['group']] if 'group' in item else []):
            require(len(path) <= 256)
            parts = path.split('/')
            for i, part in enumerate(parts, 1):
                require(re.fullmatch('[a-zA-Z0-9._@-]+', part) and not part.endswith('.') and part.lower() != '.git')
                prefix = '/'.join(parts[:i])
                entry = prefix + ('/' if i < len(parts) else '')
                require(prefix.lower() not in seen or (entry.endswith('/') and seen[prefix.lower()] == entry))
                seen[prefix.lower()] = entry
    return items


def approved_recipe(recipe, pins, kind):
    if recipe in ('pnpm-list-v1', 'rust-check-v1'):
        return kind == 'studio' and pins == {}
    if recipe in ('godot-headless-v1', 'godot-display-v1', 'godot-capture-v1'):
        return (fields(pins, 'version sha256') and re.fullmatch('[0-9a-f]{64}', pins['sha256'])
                and len(pins['version']) <= 128 and re.fullmatch(
                    r'4\.[0-9]+(?:\.[0-9]+)?\.(?:stable|(?:alpha|beta|rc|dev)[0-9]*)(?:\.[a-zA-Z0-9_-]+)+',
                    pins['version']))
    return (recipe == 'webkit-dom-v1' and fields(pins, 'driver engine')
            and all(re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4}){1,3}', v) for v in pins.values()))


def godot(result, mode, code):
    require(fields(result, 'pin executable version headless display capture'))
    require(result['pin'] == 'valid')
    common = ('verified', 'unknown', 'timeout', 'denied', 'incompatible')
    require(result['executable'] in common + ('invalid', 'missing', 'untrusted'))
    require(result['version'] in common and result['headless'] in common)
    for graphical in ('display', 'capture'):
        allowed = common + ('unavailable',) if mode == graphical else ('not-tested',)
        require(result[graphical] in allowed)
    passed = all(value in ('valid', 'verified', 'not-tested') for value in result.values())
    require(code == (0 if passed else 1))
    for key in ('executable', 'version', mode):
        value = result[key]
        if value in ('missing', 'denied', 'unavailable'):
            return 'unavailable'
        if value in ('untrusted', 'incompatible'):
            return 'incompatible'
        if value != 'verified':
            return 'unverified'
    return 'ready'


def tool_result(recipe, role, evidence):
    code, line = evidence['exit'], evidence['stdout']
    require(type(code) is int and code in (0, 1) and isinstance(line, str))
    if recipe == 'pnpm-list-v1':
        match = re.fullmatch(r'pnpm required=10\.11\.0 tool=([a-z-]+) project=not-tested\n?', line)
        require(match)
        state = match[1]
        require(code == (0 if state == 'ready' else 1))
        return {'ready': 'ready', 'wrong-version': 'incompatible', 'missing-package': 'unavailable',
                'unusable-package': 'unavailable', 'list-failed': 'unavailable'}.get(state, 'unverified')
    if recipe == 'rust-check-v1':
        if code == 0 and line.removesuffix('\n') == 'approved: rustc 1.92.0, cargo 1.92.0, synthetic frozen check passed':
            return 'ready'
        require(code == 1)
        if re.fullmatch(r'approved: blocked \(wrong-(rustc|cargo)-version\)\n?', line):
            return 'incompatible'
        if re.fullmatch(r'(approved|default): blocked \((missing-input|unusable-input|unsafe-access|command-failed)\)\n?', line):
            return 'unavailable'
        return 'unverified'
    result = json.loads(line, object_pairs_hook=unique)
    if recipe.startswith('godot-'):
        return godot(result, recipe.split('-')[1], code)
    require(recipe == 'webkit-dom-v1' and fields(result, 'role state reason testedAt') and result['role'] == role)
    require(result['testedAt'] == evidence['observedAt'])
    state, reason = result['state'], result['reason']
    if code == 0 and (state, reason) == ('verified', 'synthetic-dom'):
        return 'ready'
    require(code == 1)
    if state == 'incompatible' and reason in ('driver', 'executable', 'engine'):
        return 'incompatible'
    if ((state, reason) in (('absent', 'expected-executable'), ('denied', 'access')) or
            state == 'start-failure' and reason in ('operation', 'missing-display', 'wrong-dom')):
        return 'unavailable'
    return 'unverified'


def timestamp(text):
    require(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{3})?Z', text))
    return datetime.fromisoformat(text[:-1] + '+00:00')


def finding(operator, role, name, now):
    policy = dict(recipe=None, use=False, provision=False)
    try:
        job = operator['roles'].get(role, {})
        binding = job.get('bindings', {}).get(name, {})
        grant = binding.get('grant')
        if not grant:
            return policy, 'unavailable'
        require(fields(job, 'privateOffline profile bindings'))
        require(fields(binding, 'grant') or fields(binding, 'grant evidence'))
        require(fields(grant, 'scope role profile revision recipe pins product use provision'))
        scope = operator['scope']
        require(fields(scope, 'repository trust machine kind') and scope['kind'] in ('studio', 'mac'))
        if grant['scope'] != scope or grant['role'] != role:
            return policy, 'unavailable'
        profile = job['profile']
        require(fields(profile, 'os arch toolchain runtimeAbi sandbox'))
        require(all(isinstance(v, str) and v.strip().casefold() not in ('', 'unknown', 'none')
                    for v in [*scope.values(), *profile.values(), grant['revision']]))
        require(job['privateOffline'] is True and grant['product'] in ('dependencies', 'build'))
        require(type(grant['use']) is bool and type(grant['provision']) is bool)
        recipe = grant['recipe']
        require(approved_recipe(recipe, grant['pins'], scope['kind']))
        if grant['profile'] != profile or profile['os'] != 'darwin' or profile['arch'] != 'arm64':
            return policy, 'incompatible'
        policy.update(recipe=recipe, use=grant['use'], provision=grant['provision'] and operator['mode'] == 'allow-install')
        if not grant['use']:
            return policy, 'unavailable'
        evidence = binding['evidence']
        require(fields(evidence, 'name grant observedAt expiresAt exit stdout') and evidence['name'] == name)
        # JSON true and 1 compare equal in Python; require the exact recorded grant, including types.
        require(json.dumps(evidence['grant'], sort_keys=True) == json.dumps(grant, sort_keys=True))
        require(timestamp(evidence['observedAt']) <= now < timestamp(evidence['expiresAt']))
        return policy, tool_result(recipe, role, evidence)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        return policy, 'unverified'


def report(document, operator, now):
    require(fields(operator, 'scope mode roles') and operator['mode'] in ('no-install', 'allow-install'))
    require(isinstance(operator['roles'], dict) and operator['roles'].keys() <= set(ROLES))
    rows = []
    for index, item in enumerate(requirements(document), 1):
        for role in ROLES:
            policy, tool = finding(operator, role, item['name'], now)
            owner, action = ACTIONS[tool]
            rows.append(dict(requirement=index, required=item['required'], role=role, **policy,
                             tool=tool, project='not-tested', owner=owner, next=action))
    return rows


def main():
    try:
        require(len(sys.argv) == 2)
        document = read(sys.stdin.buffer, 65536)
        with open(sys.argv[1], 'rb') as stream:
            operator = read(stream, 1024 * 1024)
        rows = report(document, operator, datetime.now(timezone.utc))
    except (AttributeError, KeyError, OSError, TypeError, ValueError, RecursionError):
        print('invalid declaration or operator input', file=sys.stderr)
        return 2
    print(json.dumps(rows))
    return int(any(row['required'] and row['tool'] != 'ready' for row in rows))


if __name__ == '__main__':
    sys.exit(main())
