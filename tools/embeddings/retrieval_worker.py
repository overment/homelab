"""One cold process per retrieval method. Receives texts, never judgments."""

from array import array
from collections import Counter
import io
import json
import math
from pathlib import Path
import re
import resource
import statistics
import sys
from time import perf_counter

import embed


BM25 = {'method': 'bm25', 'tokens': 'casefold-unicode-words', 'k1': 1.2, 'b': 0.75}


def terms(text):
    return re.findall(r'\w+', text.casefold())


def lexical(passages):
    counts = [Counter(terms(text)) for text in passages]
    lengths = [sum(row.values()) for row in counts]
    mean = statistics.mean(lengths)
    df = Counter(term for row in counts for term in row)
    k1, b = BM25['k1'], BM25['b']
    norms = [k1 * (1 - b + b * n / mean) for n in lengths]

    def scores(query):
        result = [0.0] * len(counts)
        for term in dict.fromkeys(terms(query)):
            idf = math.log1p((len(counts) - df[term] + 0.5) / (df[term] + 0.5))
            for i, row in enumerate(counts):
                tf = row[term]
                result[i] += idf * tf * (k1 + 1) / (tf + norms[i])
        return result
    return scores


def vectors(output, count, kind, expected):
    rows = output.splitlines()
    if len(rows) != count:
        raise ValueError('incomplete batch')
    result = []
    for i, line in enumerate(rows, 1):
        row = json.loads(line)
        if (row['line'] != i or row['type'] != kind or
                any(row[k] != value for k, value in expected.items())):
            raise ValueError('wrong order, role or vector space')
        v = array('f', row['embedding'])
        if (len(v) != expected['space']['dimensions'] or v.itemsize != 4
                or not abs(math.hypot(*v) - 1) < 1e-6):
            raise ValueError('invalid vector')
        result.append(v)
    return result


def dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def encoder(folder, size, device, dimensions):
    model = embed.MODELS[size]
    expected = embed.identity(model, device, dimensions)
    tokenizer, predict = embed.load(Path(folder), model, device)

    def encode(kind, texts, batch):
        payload = ''.join(json.dumps(dict(type=kind, text=t)) + '\n' for t in texts)
        output = io.StringIO()
        embed.run(io.BytesIO(payload.encode()), output, tokenizer, predict,
                  model, device, dimensions, batch)
        return vectors(output.getvalue(), len(texts), kind, expected)
    return encode


def rank(ids, scores):
    if len(ids) != len(scores) or not all(map(math.isfinite, scores)):
        raise ValueError('invalid scores')
    return [name for score, name in sorted(zip(scores, ids), key=lambda pair: (-pair[0], pair[1]))]


def mlx_peak():
    import mlx.core as mx
    return mx.get_peak_memory()


def measure(passages, queries, size=None, folder=None, device=None, dimensions=None):
    ids = list(passages)
    texts = list(passages.values())
    start = perf_counter()
    if size:
        encode = encoder(folder, size, device, dimensions)
        index_start = perf_counter()
        docs = encode('document', texts, embed.MAX_BATCH)
        singles = []

        def scores(text):
            q, = encode('query', [text], 1)
            singles.append(q)
            return [dot(q, d) for d in docs]
    else:
        index_start = start
        scores = lexical(texts)
    indexed = perf_counter()
    rank(ids, scores(queries[0]))
    cold = perf_counter() - start

    rankings, elapsed = [], []
    for text in queries:
        before = perf_counter()
        rankings.append(rank(ids, scores(text)))
        elapsed.append(perf_counter() - before)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    speed = {'cold_ms': cold * 1000, 'warm_median_ms': statistics.median(elapsed) * 1000,
             'warm_queries_s': len(queries) / sum(elapsed),
             'index_passages_s': len(texts) / (indexed - index_start),
             'peak_rss_bytes': rss if sys.platform == 'darwin' else rss * 1024,
             'peak_mlx_bytes': mlx_peak() if size else None,
             'bytes_per_vector': len(docs[0]) * docs[0].itemsize if size else None}
    parity = None
    if size:
        # Outside the timed run. Compare every row, not just the first hit.
        batched = encode('query', queries, embed.MAX_BATCH)
        individual = encode('document', texts, 1)
        parity = min(map(dot, singles[1:] + individual, batched + docs))
        if parity < 0.999:
            raise ValueError('batch parity failed')
    return {'rankings': rankings, 'speed': speed, 'min_batch_cosine': parity}


if __name__ == '__main__':
    try:
        print(json.dumps(measure(**json.load(sys.stdin)), allow_nan=False))
    except embed.Failure as error:
        sys.exit(f'retrieval: {error}')
    except Exception:
        sys.exit('retrieval: check runtime, device, vectors and batch parity')
