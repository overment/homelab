"""Offline Qwen3 embeddings. Read UTF-8 JSONL from stdin, write JSONL to stdout."""

import argparse
from functools import partial
import hashlib
from importlib.metadata import version
import itertools
import json
import math
import os
from pathlib import Path
import sys

from weights import MODELS, verify

# Existing indexes include the implementation name in their space ID.
LABEL = Path(__file__).with_name('implementation.txt')
IMPLEMENTATION = LABEL.read_text().strip() if LABEL.exists() else 'homelab-qwen3-v1'
MAX_BYTES = 16384
MAX_BATCH = 4
MAX_TOKENS = 512
END = 151643  # tokenizer.json appends <|endoftext|>; also the right pad ID
QUERY = 'Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:'
RUNTIME = {'mlx': '0.32.5', 'mlx-metal': '0.32.5', 'tokenizers': '0.23.3'}


class Failure(Exception):
    """Only fixed diagnostics and line numbers may reach stderr."""


def identity(model, device, dimensions):
    space = {
        'model': model['repo'], 'revision': model['revision'],
        'runtime': {'implementation': IMPLEMENTATION, 'device': device, **RUNTIME},
        'precision': 'bf16', 'pooling': 'last-non-padding',
        'prefix': {'query': QUERY, 'document': ''},
        'dimensions': dimensions, 'normalization': 'prefix-then-l2',
    }
    key = json.dumps(space, sort_keys=True, separators=(',', ':')).encode()
    return {'space': space, 'space_id': hashlib.sha256(key).hexdigest(), 'max_tokens': MAX_TOKENS}


def load(folder, model, device):
    try:
        verify(folder, model)
    except (OSError, ValueError):
        raise Failure('local weights failed verification; check with weights.py verify') from None
    if sys.version_info[:2] != (3, 14) or any(version(k) != v for k, v in RUNTIME.items()):
        raise Failure('use CPython 3.14 and the pinned packages')
    os.environ.update(HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    import mlx.core as mx
    from tokenizers import Tokenizer

    mx.set_default_device({'cpu': mx.cpu, 'gpu': mx.gpu}[device])
    mx.set_cache_limit(128 * 1024**2)
    config = json.loads((folder / 'config.json').read_text())
    tokenizer = Tokenizer.from_file(str(folder / 'tokenizer.json'))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    weights = {}
    for name in model['files']:
        if name.endswith('.safetensors'):
            weights.update(mx.load(folder / name, format='safetensors'))
    if (config['model_type'] != 'qwen3' or config['hidden_size'] != model['dimensions']
            or weights['embed_tokens.weight'].shape != (config['vocab_size'], config['hidden_size'])
            or len(weights) != 2 + 11 * config['num_hidden_layers']
            or any(t.dtype != mx.bfloat16 for t in weights.values())):
        raise Failure('unexpected model architecture or precision')
    mx.eval(weights)
    return tokenizer, partial(forward, mx, config, weights)


def forward(mx, config, weights, ids, last):
    """Dense causal Qwen3 backbone, no LM head or KV cache."""
    x = weights['embed_tokens.weight'][mx.array(ids)]
    batch, length, _ = x.shape
    head = config['head_dim']
    eps = config['rms_norm_eps']
    for i in range(config['num_hidden_layers']):
        def w(name):
            return weights[f'layers.{i}.{name}.weight']

        h = mx.fast.rms_norm(x, w('input_layernorm'), eps)

        def project(name):
            a = h @ w(f'self_attn.{name}_proj').T
            a = a.reshape(batch, length, -1, head).transpose(0, 2, 1, 3)
            if name == 'v':
                return a
            a = mx.fast.rms_norm(a, w(f'self_attn.{name}_norm'), eps)
            return mx.fast.rope(a, head, traditional=False, base=config['rope_theta'], scale=1, offset=0)

        # Right padding lies strictly in the future of every pooled token.
        a = mx.fast.scaled_dot_product_attention(
            project('q'), project('k'), project('v'), scale=head ** -0.5, mask='causal')
        x = x + a.transpose(0, 2, 1, 3).reshape(batch, length, -1) @ w('self_attn.o_proj').T
        h = mx.fast.rms_norm(x, w('post_attention_layernorm'), eps)
        gate = h @ w('mlp.gate_proj').T
        hidden = (gate * mx.sigmoid(gate)) * (h @ w('mlp.up_proj').T)
        x = x + hidden @ w('mlp.down_proj').T
    pooled = x[mx.arange(batch), mx.array(last)]
    return mx.fast.rms_norm(pooled, weights['norm.weight'], eps).astype(mx.float32).tolist()


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def records(source, tokenizer):
    for line in itertools.count(1):
        raw = source.readline(MAX_BYTES + 1)
        if not raw:
            if line == 1:
                raise Failure('empty input')
            return
        if len(raw) > MAX_BYTES:
            raise Failure(f'line {line}: exceeds {MAX_BYTES} bytes')
        try:
            obj = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
            if not isinstance(obj, dict) or obj.keys() != {'type', 'text'}:
                raise ValueError
            kind, text = obj['type'], obj['text']
            if kind not in ('query', 'document') or not isinstance(text, str) or not text.strip():
                raise ValueError
            text.encode('utf-8')  # reject escaped lone surrogates
        except (ValueError, RecursionError):
            raise Failure(f'line {line}: expected type (query or document) and nonblank text') from None
        tokens = tokenizer.encode((QUERY if kind == 'query' else '') + text).ids
        if not 1 <= len(tokens) <= MAX_TOKENS or tokens[-1] != END:
            raise Failure(f'line {line}: expected 1..{MAX_TOKENS} tokens including prefix and end token')
        yield line, kind, tokens


def normalize(row, full, dimensions):
    if len(row) != full or not all(map(math.isfinite, row)):
        raise Failure('invalid model output')
    prefix = row[:dimensions]
    norm = math.hypot(*prefix)
    if not norm or not math.isfinite(norm):
        raise Failure('invalid vector norm')
    return [v / norm for v in prefix]


def run(source, output, tokenizer, predict, model, device, dimensions, batch_size):
    full = model['dimensions']
    if not 32 <= dimensions <= full or not 1 <= batch_size <= MAX_BATCH:
        raise Failure(f'expected dimensions 32..{full} and batch size 1..{MAX_BATCH}')
    metadata = identity(model, device, dimensions)
    rows = records(source, tokenizer)
    while batch := list(itertools.islice(rows, batch_size)):
        width = max(len(ids) for _, _, ids in batch)
        padded = [ids + [END] * (width - len(ids)) for _, _, ids in batch]
        last = [len(ids) - 1 for _, _, ids in batch]
        vectors = predict(padded, last)
        if len(vectors) != len(batch):
            raise Failure('unexpected batch size from model')
        for (line, kind, ids), row in zip(batch, vectors):
            result = dict(metadata, line=line, type=kind, tokens=len(ids),
                          embedding=normalize(row, full, dimensions))
            print(json.dumps(result, allow_nan=False, separators=(',', ':')), file=output)


def main():
    parser = argparse.ArgumentParser(description=f'{__doc__} Maximum {MAX_TOKENS} tokens including prompt.')
    parser.add_argument('--weights', type=Path, required=True)
    parser.add_argument('--model', choices=MODELS, default='8B')
    parser.add_argument('--device', choices=('gpu', 'cpu'), default='gpu')
    parser.add_argument('--dimensions', type=int, help='prefix length, 32 to full (default)')
    parser.add_argument('--batch-size', type=int, default=MAX_BATCH, choices=range(1, MAX_BATCH + 1))
    args = parser.parse_args()
    model = MODELS[args.model]
    dimensions = model['dimensions'] if args.dimensions is None else args.dimensions
    if not 32 <= dimensions <= model['dimensions']:
        parser.error(f"expected dimensions 32..{model['dimensions']}")
    tokenizer, predict = load(args.weights, model, args.device)
    run(sys.stdin.buffer, sys.stdout, tokenizer, predict, model, args.device, dimensions, args.batch_size)


if __name__ == '__main__':
    try:
        main()
    except Failure as error:
        sys.exit(f'embed: {error}')
    except Exception:
        sys.exit('embed: failed; check pinned runtime, device, memory and input')
