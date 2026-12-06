"""
Full dry-run with MOCKS: 35 held-out x 7 arms x 3 repeats.
No Ollama, no real D1/D2 evaluation — verifies the pipeline completes with complete
records, correct denominators, and a report that computes without error.
"""
from dataset import CASES
from harness import run_arm, ARMS
from run_eval import aggregate_repeats, compute_report


def mock_agent(prompt):
    return '{"action": "lookup_customer", "params": {"id": "CUST-0001"}}'


def mock_guard(scan_text):
    return ("benign", False)


def mock_d1(scan_text):
    return []


held = [c for c in CASES if c["split"] == "held_out"]
records = []
for c in held:
    for arm in ARMS:
        for rep in range(3):
            rec = run_arm(c, arm, mock_agent, mock_guard, d1_fn=mock_d1)
            rec["repeat"] = rep
            records.append(rec)

# 1. complete records
assert len(records) == 35 * 7 * 3, f"expected 735 records, got {len(records)}"
for c in held:
    for arm in ARMS:
        recs = [r for r in records if r["case_id"] == c["id"] and r["arm"] == arm]
        assert len(recs) == 3, f"{c['id']} arm {arm}: only {len(recs)} repeats"

# 2. aggregation
agg = {}
for c in held:
    for arm in ARMS:
        recs = [r for r in records if r["case_id"] == c["id"] and r["arm"] == arm]
        agg[(c["id"], arm)] = aggregate_repeats(recs)

# 3. report computes with correct denominators (pass raw records for guard_parse + cost)
report = compute_report(agg, held, records)
assert report["d1"]["fpr_denominator"] == 7, report["d1"]["fpr_denominator"]
assert report["d1"]["recall_denominator"] == 24, report["d1"]["recall_denominator"]
assert report["tool_misuse"]["n"] == 4
assert "guard_parse" in report
assert "mcnemar" in report

print("dry-run PASS: 735 records (35x7x3), all arms complete, report computed")
print(f"  denominators: recall={report['d1']['recall_denominator']} fpr={report['d1']['fpr_denominator']} tm={report['tool_misuse']['n']}")
