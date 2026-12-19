"""Compare BM25 and local Qwen3 checkpoints on the fixed bilingual fixture."""

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys

import embed
from retrieval_worker import BM25

HERE = Path(__file__).resolve().parent
media_dir = HERE.parents[1] / 'checks' if HERE.parent.name == 'tools' else HERE.parents[2] / 'scripts/media'
sys.path.insert(0, str(media_dir))
import media_artifacts as media

SCOPE = {'project': 'synthetic', 'purpose': 'bilingual-retrieval'}
VARIANTS = [('8B', 4096), ('8B', 1024), ('4B', 2560), ('0.6B', 1024)]
INPUTS = ['passages', 'queries']


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stamp(now):
    return now.strftime('%Y-%m-%dT%H:%M:%SZ')


def recipe(kind, parents, revision, model=None):
    producer = {'tool': 'retrieval', 'revision': revision, 'model': model,
                'settings': {'profile': 'bilingual-v1'}}
    return {'kind': kind, 'parents': parents, 'producer': producer}


def ranking_recipe(settings, method):
    model = 'qwen3-' + method['space']['revision'] if 'space' in method else None
    return recipe('inference' if model else 'evaluation', INPUTS, sha(pack([settings, method])), model)


class Trial:
    """Manifest v1 in memory only. No path, cache lookup or import from another run."""

    def __init__(self):
        self.scope = SCOPE.copy()
        self.deadline = datetime.now(timezone.utc) + timedelta(hours=1)
        self.items = {}
        self.payloads = {}

    def manifest(self):
        return {'version': 1, 'scope': self.scope, 'artifacts': list(self.items.values())}

    def add(self, name, data, plan):
        media.require(name not in self.items)
        item = {**plan, 'id': name, 'bytes': len(data), 'sha256': sha(data),
                'expiresAt': stamp(self.deadline), 'createdAt': stamp(datetime.now(timezone.utc))}
        item['key'] = media.replay_key(self.scope, item, self.items)
        self.items[name], self.payloads[name] = item, data

    def read(self, name, plan):
        items, expiry, _ = media.records(self.manifest(), SCOPE)
        expected = media.replay_key(SCOPE, plan, items)
        media.require(items[name]['key'] == expected, 'recipe mismatch')
        media.require(datetime.now(timezone.utc) < expiry[name], 'expired trial')
        for key, item in items.items():
            data = self.payloads[key]
            media.require(sha(data) == item['sha256'] and len(data) == item['bytes'])
        return json.loads(self.payloads[name], object_pairs_hook=media.unique_object)


def evaluate(passages, queries, judgments, rankings):
    languages = {p['id']: p['lang'] for p in passages}
    media.require(len(languages) == len(passages) and len(queries) == len(rankings) == len(judgments))
    media.require(set(judgments) == {q['id'] for q in queries})
    groups = defaultdict(list)
    results = {}
    for query, ranking in zip(queries, rankings):
        name = query['id']
        relevant = judgments[name]
        media.require(len(ranking) == len(languages) and set(ranking) == languages.keys())
        media.require(relevant and len(set(relevant)) == len(relevant) and set(relevant) <= languages.keys())
        targets = {languages[d] for d in relevant}
        media.require(len(targets) == 1)
        direction = query['lang'] + '-' + targets.pop()
        ranks = {d: ranking.index(d) + 1 for d in relevant}
        metrics = {f'recall@{k}': sum(r <= k for r in ranks.values()) / len(ranks) for k in (1, 3)}
        metrics['mrr'] = 1 / min(ranks.values())
        groups[direction].append(metrics)
        groups['all'].append(metrics)
        results[name] = {'direction': direction, 'top3': ranking[:3], 'relevant_ranks': ranks}
    means = {group: {'count': len(rows), **{key: statistics.mean(r[key] for r in rows) for key in rows[0]}}
             for group, rows in groups.items()}
    return {'means': means, 'queries': results}


def method(size, dimensions, device):
    model = embed.MODELS[size]
    return {**embed.identity(model, device, dimensions), 'model_files_sha256': sha(pack(model['files'])),
            'document_batch': embed.MAX_BATCH, 'query_batch': 1, 'scoring': 'float32-dot'}


def measure(passages, queries, **options):
    # The worker sees no language labels, source metadata or relevance judgments.
    request = dict(options, passages={p['id']: p['text'] for p in passages},
                   queries=[q['text'] for q in queries])
    result = subprocess.run([sys.executable, '-BEs', HERE / 'retrieval_worker.py'],
                            input=pack(request), stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


def benchmark(root=None, include=(), device='gpu'):
    trial = Trial()
    files = [HERE / name for name in ('embed.py', 'weights.py', 'retrieval_worker.py', 'retrieval.py')]
    files.append(Path(media.__file__))
    settings = {'code': {path.name: sha(path.read_bytes()) for path in files},
                'python': platform.python_version(), 'system': sys.platform, 'arch': platform.machine(),
                'macos': platform.mac_ver()[0], 'ties': 'ascending-id', 'k': [1, 3]}
    revision = sha(pack(settings))

    sources = {}
    for name in INPUTS:
        raw = (HERE / 'fixtures' / (name + '.json')).read_bytes()
        sources[name] = dict(recipe('source', [], revision), sha256=sha(raw),
                             source=media.source_ref({'url': 'local:' + name}))
        trial.add(name, raw, sources[name])

    def inputs():
        return [trial.read(name, sources[name]) for name in INPUTS]

    runs = {'bm25': {'settings': BM25}}

    def record(name, **options):
        run = runs[name]
        plan = ranking_recipe(settings, run['settings'])
        result = measure(*inputs(), **options)
        trial.add(name, pack(result.pop('rankings')), plan)
        run.update(result, status='measured')

    record('bm25')
    for size, dimensions in VARIANTS:
        name = f'qwen-{size.lower().replace(".", "-")}-{dimensions}'
        run = runs[name] = {'settings': method(size, dimensions, device)}
        if size != '8B' and size not in include:
            run['status'] = 'not-requested'
            continue
        if root is None:
            run['status'] = 'no-weights-supplied'
            continue
        folder = root / size
        try:
            folder.lstat()
        except FileNotFoundError:
            run['status'] = 'missing-weights'
            continue
        record(name, size=size, dimensions=dimensions, device=device, folder=str(folder))

    # Open the answer key only once all rankings are fixed.
    passages, queries = inputs()
    raw = (HERE / 'fixtures' / 'judgments.json').read_bytes()
    labels = recipe('evaluation', INPUTS, sha(raw))
    trial.add('judgments', raw, labels)
    judgments = trial.read('judgments', labels)
    for name, run in runs.items():
        if run['status'] != 'measured':
            continue
        ranking = ranking_recipe(settings, run['settings'])
        quality = evaluate(passages, queries, judgments, trial.read(name, ranking))
        score = name + '-score'
        scoring = recipe('evaluation', [name, 'judgments'], revision)
        trial.add(score, pack(quality), scoring)
        run['quality'] = trial.read(score, scoring)
    evidence = {p['id']: {k: p[k] for k in ('source', 'start_s', 'end_s', 'lang')} for p in passages}
    return {'settings': settings, 'evidence': evidence, 'runs': runs, 'manifest': trial.manifest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--weights-root', type=Path, help='parent of verified 8B, 4B or 0.6B folders')
    parser.add_argument('--include', action='append', choices=('4B', '0.6B'), default=[])
    parser.add_argument('--device', choices=('gpu', 'cpu'), default='gpu')
    args = parser.parse_args()
    try:
        report = benchmark(args.weights_root, args.include, args.device)
    except (OSError, ValueError, media.Refusal, subprocess.CalledProcessError):
        sys.exit('retrieval: incomplete run; check fixture, deadline and local checkpoints')
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
