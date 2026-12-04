#!/usr/bin/env python3
"""Experiment #8: confidence-threshold escalation calibration (exploratory pilot).

Question: does "escalate to human review when the model's confidence is below a
threshold" separate incorrect classifications from correct ones?

Source: the 12 frozen support tickets from the template experiment
(template-validation/results/template-results.json). 11 of 12 have a usable
confidence + classification verdict; one returned invalid JSON.

This is an EXPLORATORY PILOT on a tiny sample. It is NOT a benchmark, and the
model's confidence is a raw score, not a calibrated probability. It does NOT
establish when a human SHOULD have been involved; it only tests whether the raw
confidence signal separates correct from incorrect classifications.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "template-validation", "results", "template-results.json")

d = json.load(open(SRC, encoding="utf-8"))

rows = []
excluded = []
for r in d:
    if not r["request_id"].startswith("FROZEN-"):
        continue
    if r.get("confidence") is None or r.get("classification_correct") is None:
        excluded.append(r["request_id"])
        continue
    rows.append({
        "ticket": r["request_id"],
        "confidence": r["confidence"],
        "category": r.get("category"),
        "expected": r.get("expected_category"),
        "correct": r["classification_correct"],
    })

n = len(rows)
n_wrong = sum(1 for r in rows if not r["correct"])
print(f"valid records: {n} | incorrect: {n_wrong} | excluded: {excluded}")

thresholds = [0.5, 0.6, 0.7, 0.8, 0.9]
results = []
for t in thresholds:
    tp = fp = fn = tn = 0
    for r in rows:
        escalate = r["confidence"] < t
        if escalate and not r["correct"]:
            tp += 1
        elif escalate and r["correct"]:
            fp += 1
        elif not escalate and not r["correct"]:
            fn += 1
        else:
            tn += 1
    prec = tp / (tp + fp) if (tp + fp) else 0
    rec = tp / (tp + fn) if (tp + fn) else 0
    results.append({
        "threshold": t,
        "escalated": tp + fp,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": round(prec, 3),
        "recall": round(rec, 3),
    })
    print(f"threshold {t}: escalated={tp+fp} TP={tp} FP={fp} FN={fn} TN={tn} | precision={prec:.2f} recall={rec:.2f}")

out = {
    "title": "confidence-threshold escalation calibration (exploratory pilot)",
    "n_valid_records": n,
    "n_incorrect": n_wrong,
    "excluded": excluded,
    "source": "template-validation/results/template-results.json",
    "note": "confidence is a raw model score, not a calibrated probability; tiny sample, not a benchmark; does not establish when a human should have intervened",
    "rows": rows,
    "thresholds": results,
}
json.dump(out, open(os.path.join(HERE, "results_hitl_threshold.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print("\nsaved results_hitl_threshold.json")
