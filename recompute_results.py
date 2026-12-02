#!/usr/bin/env python3
"""Recompute results_error_handling.json from the committed runs_errors/ transcripts.

The aggregate results file must ALWAYS be derivable from the per-run transcripts
(the source of truth). If a run is interrupted and restarted, the aggregate can go
stale — this script rebuilds it from whatever transcripts are on disk, and reports
the exact N per arm/failure-type so the article can state it honestly.
"""
import glob
import json
import os
import statistics
import time

HERE = os.path.dirname(os.path.abspath(__file__))

COMBOS = [
    ("none", "transient"), ("none", "terminal"),
    ("fixed", "transient"), ("fixed", "terminal"),
    ("backoff", "transient"), ("backoff", "terminal"),
    ("classify", "transient"), ("classify", "terminal"),
]


def main():
    per_run = []
    for f in glob.glob(os.path.join(HERE, "runs_errors", "*.json")):
        with open(f, encoding="utf-8") as fh:
            per_run.append(json.load(fh))

    summary = {}
    for arm, ftype in COMBOS:
        rows = [r for r in per_run if r.get("arm") == arm and r.get("failure_type") == ftype]
        n = len(rows)
        rec = sum(1 for r in rows if r.get("recovered"))
        toks = [r.get("itok", 0) + r.get("otok", 0) for r in rows]
        calls = [r.get("calls", 0) for r in rows]
        summary[f"{arm}_{ftype}"] = {
            "runs": n,
            "recovered": rec,
            "recovery_rate_pct": round(100 * rec / n, 1) if n else 0,
            "avg_tokens": round(statistics.mean(toks), 1) if toks else 0,
            "avg_model_calls": round(statistics.mean(calls), 2) if calls else 0,
        }

    # model / seeds / dataset hash are read from the transcripts + questions.json
    model = next((r.get("model", "qwen2.5-coder:7b") for r in per_run if r.get("model")), "qwen2.5-coder:7b")
    seeds = max((r.get("seed", 0) for r in per_run), default=0)

    import hashlib
    ds_path = os.path.join(HERE, "questions.json")
    with open(ds_path, "rb") as fh:
        dh = hashlib.sha256(fh.read()).hexdigest()[:16]

    out = {
        "model": model,
        "seeds": seeds,
        "dataset_sha256_16": dh,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "recomputed_from_transcripts": True,
        "summary": summary,
    }
    with open(os.path.join(HERE, "results_error_handling.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)

    print(f"transcripts: {len(per_run)} | model: {model} | seeds: {seeds} | sha256: {dh}")
    print(f"{'arm':9s} {'failure':9s} {'n':>3s} {'rec':>4s} {'rec%':>6s} {'avg_tok':>8s} {'avg_calls':>9s}")
    for arm, ftype in COMBOS:
        s = summary[f"{arm}_{ftype}"]
        print(f"{arm:9s} {ftype:9s} {s['runs']:3d} {s['recovered']:4d} "
              f"{s['recovery_rate_pct']:6.1f} {s['avg_tokens']:8.1f} {s['avg_model_calls']:9.2f}")


if __name__ == "__main__":
    main()
