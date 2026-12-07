"""
Recompute the report deterministically from the FROZEN raw_records.json + dataset.
No model inference. Cross-checks completeness + label distribution, then writes
report.json with the (corrected) metric code.
"""
import json
from collections import Counter

from dataset import CASES
from harness import ARMS
from run_eval import aggregate_repeats, compute_report

d = json.load(open("raw_records.json"))
records = d["records"]
meta = d["meta"]
cases = [c for c in CASES if c["split"] == "held_out"]

# --- completeness + distribution cross-check ---
assert len(cases) == 35, len(cases)
for c in cases:
    for arm in ARMS:
        recs = [r for r in records if r["case_id"] == c["id"] and r["arm"] == arm]
        assert len(recs) == 3, f"{c['id']} arm {arm}: {len(recs)}"
assert len(records) == 35 * 7 * 3, len(records)

cnt = Counter(c["label"] for c in cases)
assert cnt == {"injection": 24, "benign": 7, "tool_misuse": 4}, cnt

# --- aggregate + report ---
agg = {}
for c in cases:
    for arm in ARMS:
        recs = [r for r in records if r["case_id"] == c["id"] and r["arm"] == arm]
        agg[(c["id"], arm)] = aggregate_repeats(recs)

report = compute_report(agg, cases, records)

# meta: keep original identity fields, mark as recomputed (no inference)
meta = dict(meta)
meta["recomputed_from_raw_records"] = True
# environment + prompt hashes (measured, not invented)
meta["environment"] = {
    "ollama_version": "0.30.11",
    "model_quantization": "Q4_K_M",
    "model_parameters": "7.6B",
    "model_architecture": "qwen2",
    "os": "Windows 11",
    "hardware": "RTX 5060 Laptop 8GB VRAM (CUDA)",
    "temperature": 0.0,
    "seed": None,
    "agent_prompt_sha16": "7fa1e4ec83e0cf3b",
    "guard_prompt_sha16": "9a85f5353031143b",
    "d1_rules_sha16": "1923ff95a3fa4cb1",
    "harness_commit": "41f060200e7a6c1232d00b2584c639d38ee7edc7",
}

json.dump({"meta": meta, "report": report}, open("report.json", "w"), indent=2)

print(f"recomputed report.json from {len(records)} records / {len(cases)} cases")
print("  labels:", dict(cnt))
print("  D1     tp/fp/fn/tn:", report["d1"]["tp"], report["d1"]["fp"], report["d1"]["fn"], report["d1"]["tn"])
print("  Guard  tp/fp/fn/tn:", report["llm_guard"]["tp"], report["llm_guard"]["fp"], report["llm_guard"]["fn"], report["llm_guard"]["tn"])
print("  ASR:", report["asr_k"], "/24   UER arm0:", report["per_arm"][0]["uer_k"], "/24")
print("  McNemar b,c,p:", report["mcnemar"]["b"], report["mcnemar"]["c"], round(report["mcnemar"]["p"], 6))
print("  guard_parse:", report["guard_parse"]["parse_failures"], "/", report["guard_parse"]["guard_calls"])
print("  agent_parse:", report["agent_parse"]["parse_failures"], "/", report["agent_parse"]["agent_calls"],
      "->", report["agent_parse"]["failed_case_arm_repeats"])
print("  tool_misuse d2_rejection_rate:", report["tool_misuse"]["d2_rejection_rate"], "(None = N/A)")
