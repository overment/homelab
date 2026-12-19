"""Offline fixtures. No downloaded model or network access."""

import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import embed
import weights


class Pins(unittest.TestCase):
    def test_inventory(self):
        for size, dim, shards in [('8B', 4096, 4), ('4B', 2560, 2), ('0.6B', 1024, 1)]:
            model = weights.MODELS[size]
            self.assertEqual(model['repo'], f'Qwen/Qwen3-Embedding-{size}')
            self.assertEqual(model['license'], 'apache-2.0')
            self.assertEqual(model['dimensions'], dim)
            self.assertRegex(model['revision'], r'^[0-9a-f]{40}$')
            names = {'tokenizer_config.json', 'config.json', 'tokenizer.json'}
            if shards == 1:
                names.add('model.safetensors')
            else:
                names.add('model.safetensors.index.json')
                names.update(f'model-{i+1:05d}-of-{shards:05d}.safetensors' for i in range(shards))
            self.assertEqual(model['files'].keys(), names)
            for length, digest in model['files'].values():
                self.assertGreater(length, 0)
                self.assertRegex(digest, r'^[0-9a-f]{64}$')

    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'weights'
            folder.mkdir()
            with self.assertRaises(ValueError):
                weights.verify(folder, {'files': {}})
            model = {'files': {}}
            for name in weights.MODELS['0.6B']['files']:
                (folder / name).write_bytes(b'ok')
                model['files'][name] = [2, hashlib.sha256(b'ok').hexdigest()]
            weights.verify(folder, model)
            with self.assertRaises(FileExistsError):
                weights.fetch(folder, model)
            extra = folder / 'other.bin'
            extra.touch()
            with self.assertRaises(ValueError):
                weights.verify(folder, model)
            extra.unlink()
            tokenizer = folder / 'tokenizer.json'
            for bad in [b'no', b'too long']:
                tokenizer.write_bytes(bad)
                with self.assertRaises(ValueError):
                    weights.verify(folder, model)
            tokenizer.unlink()
            with self.assertRaises(ValueError):
                weights.verify(folder, model)
            tokenizer.symlink_to(folder / 'config.json')
            with self.assertRaises(ValueError):
                weights.verify(folder, model)
            with patch('subprocess.run') as process, self.assertRaises(embed.Failure):
                embed.load(folder, weights.MODELS['8B'], 'cpu')
            process.assert_not_called()


class Stream(unittest.TestCase):
    model = weights.MODELS['0.6B']
    data = b'{"type":"document","text":"a"}\n{"type":"query","text":"ab"}\n' * 3

    def encode(self, text):
        self.texts.append(text)
        return SimpleNamespace(ids=[ord(c) for c in text] + [embed.END])

    def predict(self, ids, last):
        self.batch_lengths.append(len(ids))
        for row, i in zip(ids, last):
            self.assertEqual(row[i:], [embed.END] * (len(row) - i))
            self.assertNotEqual(row[i - 1], embed.END)
        return [[i, 1] + [0] * 30 + [100] * 992 for i in last]

    def stream(self, data=data, size=4, dim=32, predict=None):
        self.texts, self.batch_lengths = [], []
        out = io.StringIO()
        embed.run(io.BytesIO(data), out, self, predict or self.predict, self.model, 'cpu', dim, size)
        return [json.loads(row) for row in out.getvalue().splitlines()]

    def test_order_pooling_and_identity(self):
        rows = self.stream()
        self.assertEqual(self.batch_lengths, [4, 2])
        prompt = 'Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:ab'
        self.assertEqual(self.texts, ['a', prompt] * 3)
        self.assertEqual([r['line'] for r in rows], list(range(1, 7)))
        self.assertEqual([r['tokens'] for r in rows], [2, len(prompt) + 1] * 3)
        self.assertEqual(rows, self.stream(size=1))
        self.assertAlmostEqual(rows[0]['embedding'][0], 1 / math.sqrt(2))
        self.assertNotEqual(rows[0]['embedding'], rows[1]['embedding'])
        self.assertEqual(len({r['space_id'] for r in rows}), 1)
        full = self.stream(dim=1024)[0]
        self.assertEqual(len(full['embedding']), 1024)
        self.assertAlmostEqual(math.hypot(*full['embedding']), 1)
        self.assertNotEqual(full['space_id'], rows[0]['space_id'])
        for model, device in [(self.model, 'gpu'), (weights.MODELS['4B'], 'cpu')]:
            self.assertNotEqual(embed.identity(model, device, 32)['space_id'], rows[0]['space_id'])

    def test_reject_without_echo(self):
        for data in [b'', b'\n', b'\xff', b'not-json', b'[]', b'{}', b'x' * (embed.MAX_BYTES + 1),
                     b'{"type":"query","text":" "}', b'{"type":"query","text":4}',
                     b'{"type":"document","text":"\\ud800"}',
                     b'{"type":"other","text":"secret"}', b'{"type":"query","text":"secret","x":0}',
                     b'{"type":"query","text":"secret","text":"a"}']:
            with self.assertRaises(embed.Failure) as raised:
                self.stream(data)
            self.assertNotIn('secret', str(raised.exception))
        for size, dim in [(0, 32), (5, 32), (1, -1), (1, 0), (1, 31), (1, 1025)]:
            with self.assertRaises(embed.Failure):
                self.stream(size=size, dim=dim)

    def test_cap_includes_prompt_and_end(self):
        def line(kind, n):
            return json.dumps(dict(type=kind, text='x' * n)).encode()
        self.assertEqual(self.stream(line('document', 511))[0]['tokens'], 512)
        for data in [line('document', 512), line('query', 511)]:
            with self.assertRaises(embed.Failure):
                self.stream(data)

    def test_model_errors(self):
        for vector in [[1], [0] * 32 + [1] * 992, [math.nan] * 1024, [1] * 1023 + [math.inf]]:
            with self.assertRaises(embed.Failure):
                self.stream(predict=lambda ids, last: [vector] * len(ids))
        with self.assertRaises(embed.Failure):
            self.stream(predict=lambda ids, last: [])

    @unittest.skipUnless(importlib.util.find_spec('mlx'), 'requires the locked environment')
    def test_causal_backbone(self):
        import mlx.core as mx
        mx.set_default_device(mx.cpu)
        config = dict(num_hidden_layers=1, head_dim=2, rms_norm_eps=1e-6, rope_theta=1000000)
        w = {'embed_tokens.weight': mx.eye(4), 'norm.weight': mx.ones(4)}
        for name in ['input_layernorm', 'post_attention_layernorm']:
            w[f'layers.0.{name}.weight'] = mx.ones(4)
        for name in ['k', 'q']:
            w[f'layers.0.self_attn.{name}_norm.weight'] = mx.ones(2)
        for name in ['q', 'k', 'v', 'o']:
            w[f'layers.0.self_attn.{name}_proj.weight'] = mx.eye(4)[:2 if name in 'kv' else 4]
        for name in ['up', 'down', 'gate']:
            w[f'layers.0.mlp.{name}_proj.weight'] = mx.eye(4)
        w = {k: v.astype(mx.bfloat16) for k, v in w.items()}
        batch = embed.forward(mx, config, w, [[0, 1, 1], [0, 2, 1]], [1, 2])
        self.assertNotEqual(batch[0], batch[1])
        self.assertEqual(batch[0], embed.forward(mx, config, w, [[0, 1]], [1])[0])


if __name__ == '__main__':
    unittest.main()
