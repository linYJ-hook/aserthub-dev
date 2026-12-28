"""Paired offline cosine replay. No services, model calls, caches or media reads."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np

DIMENSIONS = (1024, 2560)
SEED = 20261228


def document_request(jpeg, dimension, caption=None):
    """Build one candidate document body for separate authorized encoding. Never sends."""
    if dimension not in DIMENSIONS or not jpeg.startswith(b"\xff\xd8") or len(jpeg) > 2_000_000:
        raise ValueError("Expected supported dimension and JPEG preview")
    contents = [{"image": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}]
    if caption is not None:
        if not caption.strip():
            raise ValueError("Fusion needs non-empty text")
        contents.append({"text": caption.strip()})
    return {"model": "qwen3-vl-embedding", "input": {"contents": contents},
            "parameters": {"dimension": dimension, "enable_fusion": caption is not None}}


def synthetic():
    cases = json.loads((Path(__file__).parents[1] / "v2/metrics.json").read_text(
        encoding="utf8"))["baseline"]["cases"]
    # Keep all four positives including the SQL-only item for a fully encoded trial.
    # Exclude tombstones. The fourth live item is a different color.
    answers = {str(i): list(map(str, c["gold"])) for i, c in enumerate(cases)}
    ids = [str(10*i + j) for i in range(len(cases)) for j in range(1, 6)]
    rng = np.random.default_rng(SEED)

    def noise(n):
        return rng.standard_normal((n, max(DIMENSIONS)), dtype=np.float32)

    items, colors = zip(*(c["query"] for c in cases))
    item = noise(len(set(items)))[np.unique(items, return_inverse=True)[1]]
    color = noise(len(set(colors)))[np.unique(colors, return_inverse=True)[1]]
    queries = item + 0.75*color + noise(len(cases))
    owners = np.repeat(np.arange(len(cases)), 5)
    signal = item[owners] + 0.75*color[owners]
    other = np.arange(3, len(ids), 5)
    signal[other] = item + 0.75*noise(1)  # green distractors
    visual = signal + 4*noise(len(ids))
    caption = signal + noise(len(ids))
    corrupted = caption.copy()
    # Swap a quarter of labels with another color of the same garment.
    bad = rng.choice(len(ids), len(ids)//4, replace=False)
    wrong = owners[bad]//5*5 + (owners[bad]+1)%5
    corrupted[bad] = item[wrong] + 0.75*color[wrong] + noise(len(bad))
    fixture = {"gold": answers}
    for dim in DIMENSIONS:
        def rows(keys, values):
            return dict(zip(keys, values[:, :dim], strict=True))
        fixture[str(dim)] = {
            "query": rows(answers, queries),
            "pure": rows(ids, visual),
            "fused": rows(ids, visual + caption),
            "fused_corrupt": rows(ids, visual + corrupted),
        }
    return fixture


def normalized(rows, keys, dim):
    if set(rows) != set(keys):
        raise ValueError("Unpaired row IDs")
    matrix = np.array([rows[k] for k in keys], dtype=np.float32)
    if matrix.shape != (len(keys), dim) or not np.isfinite(matrix).all():
        raise ValueError("Invalid embedding shape or values")
    lengths = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not np.isfinite(lengths).all() or (lengths == 0).any():
        raise ValueError("Invalid norm")
    return matrix / lengths


def measure(queries, docs, ids, gold):
    def rank(q):
        return np.argsort(-(docs @ q), kind="stable")[:10]

    rank(queries[0])
    elapsed = []
    hits = []
    for _ in range(5):
        for q in queries:
            start = perf_counter_ns()
            order = rank(q)
            elapsed.append((perf_counter_ns()-start)/1e6)
            if len(hits) < len(gold):
                hits.append([ids[i] for i in order])
    metrics = {"document_bytes": docs.nbytes, "timed_queries": len(elapsed),
               "p50_ms": float(np.percentile(elapsed, 50)),
               "p95_ms": float(np.percentile(elapsed, 95))}
    for k in (5, 10):
        found = [len(g.intersection(h[:k])) for g, h in zip(gold, hits)]
        metrics[f"recall@{k}"] = float(np.mean([n/len(g) for n, g in zip(found, gold)]))
        metrics[f"precision@{k}"] = float(np.mean(found)/k)
    return metrics


def evaluate(data):
    keys = sorted(data["gold"])
    ids = sorted(data["1024"]["pure"])
    gold = [set(data["gold"][k]) for k in keys]
    if not keys or len(ids) < 10 or any(not g or not g.issubset(ids) for g in gold):
        raise ValueError("Need >=10 documents and non-empty, in-corpus answers")
    digest = json.dumps([keys, ids, [sorted(g) for g in gold]], separators=(",", ":"))
    result = {"queries": len(keys), "documents": len(ids),
              "paired_ids_gold_sha256": hashlib.sha256(digest.encode()).hexdigest(),
              "concurrency": 1, "model_calls": 0, "metrics": {}}
    variants = ["pure", "fused"]
    if any("fused_corrupt" in data[str(d)] for d in DIMENSIONS):
        variants.append("fused_corrupt")
    modes = {"query": ""}
    if any("query_instruct" in data[str(d)] for d in DIMENSIONS):
        modes["query_instruct"] = "_instruct"
    for dim in DIMENSIONS:
        arm = data[str(dim)]
        for mode, suffix in modes.items():
            queries = normalized(arm[mode], keys, dim)
            for name in variants:
                docs = normalized(arm[name], ids, dim)
                result["metrics"][f"{dim}_{name}{suffix}"] = measure(queries, docs, ids, gold)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--synthetic", action="store_true")
    inputs.add_argument("--vectors", type=Path)
    args = parser.parse_args()
    if args.synthetic:
        report = {"source": "synthetic Gaussian stress test, NOT model results", "seed": SEED}
        data = synthetic()
    else:
        raw = args.vectors.read_bytes()
        report = {"source": "supplied offline vectors", "sha256": hashlib.sha256(raw).hexdigest()}
        data = json.loads(raw)
    print(json.dumps({**report, **evaluate(data)}, indent=2, allow_nan=False))
