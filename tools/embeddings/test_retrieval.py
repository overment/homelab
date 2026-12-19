"""Synthetic retrieval only. No weights, MLX or network required."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import embed
import retrieval as bench
import retrieval_worker as worker
from retrieval import media


class Rankings(unittest.TestCase):
    def test_ties_use_id_not_input_order(self):
        ids = ['b', 'c', 'a']
        score = worker.lexical(['ŻÓŁĆ', 'żółć żółć', 'żółć'])
        self.assertEqual(worker.rank(ids, score('żółć')), ['c', 'a', 'b'])
        self.assertEqual(worker.rank(ids, score('missing')), ['a', 'b', 'c'])
        with self.assertRaises(ValueError):
            worker.rank(ids, [1, 0, float('nan')])

    def test_same_width_is_not_the_same_space(self):
        small = embed.identity(embed.MODELS['0.6B'], 'cpu', 1024)
        short = embed.identity(embed.MODELS['8B'], 'cpu', 1024)
        one = dict(small, type='document', line=1, embedding=[1] + [0] * 1023)
        two = dict(one, line=2)
        for change in [short, {'space_id': short['space_id']}, {'space': short['space']},
                       {'embedding': [1]}, {'embedding': [0] * 1024}, {'type': 'query'}, {'line': 1}]:
            with self.subTest(fields=change.keys()), self.assertRaises(ValueError):
                output = json.dumps(one) + '\n' + json.dumps(dict(two, **change))
                worker.vectors(output, 2, 'document', small)

    @patch.object(worker, 'mlx_peak', return_value=4096)
    def test_reviewed_encoder_batch_parity_and_cost(self, peak):
        class Tokenizer:
            def encode(self, text):
                return SimpleNamespace(ids=[ord(c) for c in text] + [embed.END])

        def predict(ids, last):
            return [[row[i-1] % 2, (row[i-1] + 1) % 2] + [0] * 4094
                    for row, i in zip(ids, last)]

        def run(dim):
            return worker.measure({'x': 'ab', 'y': 'a'}, ['a', 'ab'], '8B', '.', 'cpu', dim)

        with patch.object(embed, 'load', return_value=(Tokenizer(), predict)):
            for dim in [4096, 1024]:
                result = run(dim)
                self.assertEqual(result['rankings'], [['y', 'x'], ['x', 'y']])
                self.assertEqual(result['min_batch_cosine'], 1)
                self.assertEqual(result['speed']['bytes_per_vector'], dim * 4)
                self.assertTrue(all(x > 0 for x in result['speed'].values()))

        def unstable(ids, last):
            return [[int(len(ids) == 1), int(len(ids) > 1)] + [0] * 4094 for _ in ids]

        with patch.object(embed, 'load', return_value=(Tokenizer(), unstable)):
            with self.assertRaisesRegex(ValueError, 'parity'):
                run(1024)


class Comparison(unittest.TestCase):
    def test_partial_recall_and_first_relevant_rank_beyond_cutoff(self):
        passages = [dict(id=d, lang='pl') for d in 'abcde']
        queries = [dict(id=q, lang='en') for q in 'xy']
        labels = {'x': ['a', 'd'], 'y': ['e']}
        ranks = [list('abcde'), list('abcde')]
        scores = bench.evaluate(passages, queries, labels, ranks)['means']
        self.assertEqual(scores['en-pl'], scores['all'])
        self.assertEqual(scores['all'], {'count': 2, 'recall@1': 0.25, 'recall@3': 0.25, 'mrr': 0.6})
        for bad in [['a', 'a'], [], ['unknown']]:
            with self.assertRaises(media.Refusal):
                bench.evaluate(passages, queries, dict(labels, x=bad), ranks)
        with self.assertRaises(media.Refusal):
            bench.evaluate(passages, queries, labels, [list('abccd'), ranks[1]])

    def test_offline_cli_and_missing_checkpoints(self):
        cmd = [sys.executable, '-BEs', bench.HERE / 'retrieval.py']
        default = json.loads(subprocess.check_output(cmd))
        with tempfile.TemporaryDirectory() as tmp:
            args = cmd + ['--weights-root', tmp, '--include', '4B', '--include', '0.6B']
            report = json.loads(subprocess.check_output(args))
            self.assertEqual(list(Path(tmp).iterdir()), [])
            (Path(tmp) / '8B').mkdir()  # Present but unverified is a failure, not a skip.
            failure = subprocess.run(args, capture_output=True)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn(b'verification', failure.stderr)
            self.assertFalse(failure.stdout)
            self.assertNotIn(tmp.encode(), failure.stderr)
        for name, run in report['runs'].items():
            if name != 'bm25':
                self.assertEqual(run['status'], 'missing-weights')
                self.assertNotIn('speed', run)
                self.assertNotIn('quality', run)
        self.assertEqual(default['runs']['qwen-4b-2560']['status'], 'not-requested')
        quality = report['runs']['bm25']['quality']
        self.assertEqual(quality, default['runs']['bm25']['quality'])
        self.assertEqual(len(report['evidence']), 24)
        for direction in ['en-en', 'pl-pl', 'en-pl', 'pl-en']:
            self.assertEqual(quality['means'][direction]['count'], 3)
        self.assertEqual(quality['means']['all']['recall@3'], 5/12)
        self.assertAlmostEqual(quality['means']['all']['mrr'], 0.4251194005270092)
        for query in quality['queries'].values():
            for doc in query['top3'] + list(query['relevant_ranks']):
                ref = report['evidence'][doc]
                self.assertTrue(ref['source'] and 0 <= ref['start_s'] < ref['end_s'])

    def test_workers_never_receive_judgments_or_evidence(self):
        calls = []

        def process(cmd, input, **options):
            request = json.loads(input)
            passages, queries = request.pop('passages'), request.pop('queries')
            self.assertTrue(all(isinstance(x, str) for x in queries + list(passages.values())))
            if request:
                self.assertEqual(set(request), {'size', 'folder', 'device', 'dimensions'})
                calls.append((request['size'], request['dimensions']))
            result = dict(rankings=[list(passages)] * len(queries), speed={}, min_batch_cosine=None)
            return SimpleNamespace(stdout=bench.pack(result))

        with tempfile.TemporaryDirectory() as tmp, patch.object(subprocess, 'run', process):
            for size in embed.MODELS:
                (Path(tmp) / size).mkdir()
            report = bench.benchmark(Path(tmp), ['4B', '0.6B'], 'cpu')
        self.assertEqual(calls, [('8B', 4096), ('8B', 1024), ('4B', 2560), ('0.6B', 1024)])
        items, _, inferred = media.records(report['manifest'], bench.SCOPE)
        for name, run in report['runs'].items():
            self.assertEqual(items[name]['parents'], ['passages', 'queries'])
            self.assertEqual(items[name + '-score']['parents'], [name, 'judgments'])
            self.assertEqual(inferred[name + '-score'], name != 'bm25')
            if name != 'bm25':
                settings = run['settings']
                self.assertEqual(settings['space']['prefix']['query'], embed.QUERY)
                self.assertRegex(settings['model_files_sha256'], r'^[0-9a-f]{64}$')
        self.assertEqual(len({items[name]['key'] for name in report['runs']}), 5)


class Isolation(unittest.TestCase):
    def setUp(self):
        self.trial = bench.Trial()
        for name in bench.INPUTS:
            source = dict(bench.recipe('source', [], 'a' * 64), source='local:' + name)
            self.trial.add(name, b'[]', source)
        self.plan = bench.ranking_recipe({}, bench.method('8B', 1024, 'cpu'))
        self.trial.add('rank', b'[]', self.plan)
        self.assertEqual(self.trial.read('rank', self.plan), [])

    def test_new_space_invalidates_even_identical_rankings(self):
        for variant in [('8B', 4096, 'cpu'), ('0.6B', 1024, 'cpu'), ('8B', 1024, 'gpu')]:
            with self.assertRaisesRegex(media.Refusal, 'recipe mismatch'):
                self.trial.read('rank', bench.ranking_recipe({}, bench.method(*variant)))
        with patch.object(embed, 'QUERY', 'different instruction'):
            with self.assertRaises(media.Refusal):
                self.trial.read('rank', bench.ranking_recipe({}, bench.method('8B', 1024, 'cpu')))
        self.trial.payloads['rank'] = b'{}'
        with self.assertRaises(media.Refusal):
            self.trial.read('rank', self.plan)

    def test_no_cross_scope_or_cross_trial_reads(self):
        self.assertFalse(bench.Trial().items)
        for field in ['project', 'purpose']:
            self.trial.scope = dict(bench.SCOPE, **{field: 'other'})
            with self.assertRaisesRegex(media.Refusal, 'scope mismatch'):
                self.trial.read('rank', self.plan)

    def test_parent_deadline_is_binding(self):
        earlier = datetime.now(timezone.utc) + timedelta(minutes=5)
        self.trial.items['queries']['expiresAt'] = bench.stamp(earlier)
        with patch.object(bench, 'datetime') as clock:
            clock.now.return_value = earlier
            with self.assertRaisesRegex(media.Refusal, 'expired'):
                self.trial.read('rank', self.plan)


if __name__ == '__main__':
    unittest.main()
