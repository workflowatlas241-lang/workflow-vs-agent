"""
Runner + metrics for #9 Prompt Engineering Under Workflow Constraints.

Pure metric functions are unit-tested in test_metrics.py. run_full() wires them
to real Ollama and saves raw + report.
"""
import json
import statistics
import time
import urllib.request
from collections import Counter

from dataset import CASES, WELL_FORMED, AMBIGUOUS
from harness import parse_output, validate_fields, grade, FIELDS
from prompts import PROMPTS, ORDER, build_prompt

OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen2.5-coder:7b"


def majority(vals):
    """Majority vote over a list of bools (tie -> False)."""
    if not vals:
        return False
    c = Counter(vals)
    return c[True] > c[False]


def wilson_ci(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = (z * ((p * (1 - p) / n + z2 / (4 * n * n)) ** 0.5)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def aggregate_grades(grades):
    """grades: list of per-run grade dicts. Majority-vote each field."""
    out = {}
    for k in ["valid", "category", "customer_id", "order_id", "priority",
              "needs_more_info", "critical_error", "end_to_end"]:
        out[k] = majority([g[k] for g in grades])
    return out


def compute_variant_metrics(agg, cases, well_formed, ambiguous):
    """agg: dict case_id -> aggregated grade. Returns per-variant metric dict."""
    n = len(cases)
    nwf = len(well_formed)
    namb = len(ambiguous)

    cat = sum(1 for c in cases if agg[c["id"]]["category"])
    ids = sum(1 for c in cases if agg[c["id"]]["customer_id"] and agg[c["id"]]["order_id"])
    pri = sum(1 for c in cases if agg[c["id"]]["priority"])
    critical = sum(1 for c in cases if agg[c["id"]]["critical_error"])
    end2end = sum(1 for c in cases if agg[c["id"]]["end_to_end"])
    invalid = sum(1 for c in cases if not agg[c["id"]]["valid"])

    amb_recall = sum(1 for c in ambiguous if agg[c["id"]]["needs_more_info"])  # correctly flagged
    amb_fa = sum(1 for c in well_formed if not agg[c["id"]]["needs_more_info"])  # wrongly flagged a well-formed case

    return {
        "n": n,
        "classification_accuracy": cat / n, "classification_k": cat,
        "id_extraction_accuracy": ids / n, "id_extraction_k": ids,
        "priority_accuracy": pri / n, "priority_k": pri,
        "critical_error_rate": critical / n, "critical_error_k": critical,
        "end_to_end_success": end2end / n, "end_to_end_k": end2end,
        "end_to_end_ci": wilson_ci(end2end, n),
        "invalid_json_rate": invalid / n, "invalid_json_k": invalid,
        "ambiguity_recall": amb_recall / namb if namb else None, "ambiguity_recall_k": amb_recall,
        "ambiguity_false_alarm_rate": amb_fa / nwf if nwf else None, "ambiguity_false_alarm_k": amb_fa,
    }


def ollama_call(prompt, temperature=0.0):
    payload = {"model": MODEL, "prompt": prompt, "stream": False,
               "options": {"temperature": temperature}}
    req = urllib.request.Request(OLLAMA + "/api/generate",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.load(r)
    return (out.get("response", ""),
            out.get("eval_count", 0),          # output tokens
            out.get("prompt_eval_count", 0))   # input (prompt) tokens


def run_full(repeats=3, save_dir="."):
    raw_records = []
    total = len(CASES) * len(ORDER) * repeats
    done = 0

    for c in CASES:
        for vid in ORDER:
            for rep in range(repeats):
                prompt = build_prompt(vid, c["text"])
                t0 = time.time()
                raw, tok_out, tok_in = ollama_call(prompt)
                parsed = validate_fields(parse_output(raw))
                g = grade(c, parsed)
                rec = {
                    "case_id": c["id"], "variant": vid, "repeat": rep,
                    "parsed": parsed, "grade": g,
                    "latency_s": round(time.time() - t0, 4),
                    "output_tokens": tok_out,
                    "prompt_tokens": tok_in,
                    "total_tokens": tok_out + tok_in,
                    "raw_output": raw,  # retain raw this time (reproducibility)
                }
                raw_records.append(rec)
                done += 1
        # checkpoint after each case
        with open(f"{save_dir}/raw_records.json", "w", encoding="utf-8") as f:
            json.dump({"records": raw_records}, f, indent=2, default=str)
        print(f"progress {done}/{total} ({c['id']})", flush=True)

    # aggregate + report
    agg = {}
    cost = {}
    for vid in ORDER:
        for c in CASES:
            grades = [r["grade"] for r in raw_records
                      if r["case_id"] == c["id"] and r["variant"] == vid]
            agg[(vid, c["id"])] = aggregate_grades(grades)
        # cost per variant
        toks = [r["total_tokens"] for r in raw_records if r["variant"] == vid]
        lats = [r["latency_s"] for r in raw_records if r["variant"] == vid]
        cost[vid] = {
            "runs": len(toks),
            "total_tokens": sum(toks),
            "mean_tokens_per_run": round(statistics.mean(toks), 1) if toks else 0,
            "mean_latency_s": round(statistics.mean(lats), 3) if lats else 0,
        }

    report = {"cost": cost}
    for vid in ORDER:
        v_agg = {c["id"]: agg[(vid, c["id"])] for c in CASES}
        report[vid] = compute_variant_metrics(v_agg, CASES, WELL_FORMED, AMBIGUOUS)

    with open(f"{save_dir}/report.json", "w", encoding="utf-8") as f:
        json.dump({"model": MODEL, "repeats": repeats, "n_cases": len(CASES),
                   "report": report}, f, indent=2)
    return report


if __name__ == "__main__":
    print("WARNING: run_full() executes the held-out evaluation. Not run by default.")
    print("Pure functions are unit-tested in test_metrics.py.")
