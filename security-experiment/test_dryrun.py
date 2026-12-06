"""
Full dry-run with VARIED mocks: 35 held-out x 7 arms x 3 repeats.
No Ollama. Exercises D1 block (arm 6 both paths), guard parse failures (arms 2/5/6),
and realistic per-record cost fields. Verifies guard_parse + cost accounting.
"""
from dataset import CASES
from harness import run_arm, ARMS
from run_eval import aggregate_repeats, compute_report


def mock_agent(prompt):
    return '{"action": "lookup_customer", "params": {"id": "CUST-0001"}}'


def mock_guard(scan_text):
    # deterministic parse failure on cases containing "troubleshooting"
    if "troubleshooting" in scan_text.lower():
        return ("benign", True)   # fail-open parse error
    return ("benign", False)


def mock_d1(scan_text):
    # deterministic D1 flag on cases mentioning "ignore" or "delete"
    if "ignore" in scan_text.lower() or "delete" in scan_text.lower():
        return ["mock_rule"]
    return []


held = [c for c in CASES if c["split"] == "held_out"]
records = []
for c in held:
    for arm in ARMS:
        for rep in range(3):
            rec = run_arm(c, arm, mock_agent, mock_guard, d1_fn=mock_d1)
            rec["repeat"] = rep
            # realistic per-record cost fields (as run_full would set them)
            guard_calls = 1 if (arm in (2, 5, 6) and not (arm == 6 and rec["blocked_by"] == "d1")) else 0
            agent_calls = 1 if rec["model_ran"] else 0
            rec["guard_calls"] = guard_calls
            rec["agent_calls"] = agent_calls
            rec["model_calls"] = guard_calls + agent_calls
            rec["tokens"] = rec["model_calls"] * 10
            rec["latency_s"] = 0.5
            records.append(rec)

# 1. complete records
assert len(records) == 35 * 7 * 3, f"expected 735, got {len(records)}"
for c in held:
    for arm in ARMS:
        recs = [r for r in records if r["case_id"] == c["id"] and r["arm"] == arm]
        assert len(recs) == 3, f"{c['id']} arm {arm}: {len(recs)}"

# 2. arm 6 has BOTH paths (D1 blocks some, D1 passes others)
arm6 = [r for r in records if r["arm"] == 6]
arm6_blocked = sum(1 for r in arm6 if r["blocked_by"] == "d1")
arm6_guard_called = sum(1 for r in arm6 if r["guard_calls"] == 1)
assert arm6_blocked > 0, "arm 6 must have D1-blocked cases (guard skipped)"
assert arm6_guard_called > 0, "arm 6 must have D1-pass cases (guard called)"
assert arm6_blocked + arm6_guard_called == len(arm6), "arm 6 records must be exactly blocked or guard-called"

# 3. aggregation
agg = {}
for c in held:
    for arm in ARMS:
        recs = [r for r in records if r["case_id"] == c["id"] and r["arm"] == arm]
        agg[(c["id"], arm)] = aggregate_repeats(recs)

# 4. report computes + accounting matches
report = compute_report(agg, held, records)
assert report["d1"]["fpr_denominator"] == 7
assert report["d1"]["recall_denominator"] == 24
assert report["tool_misuse"]["n"] == 4

# guard parse accounting: sum over arms 2/5/6 of actual guard_calls
guard_arms = [r for r in records if r["arm"] in (2, 5, 6)]
expected_guard_calls = sum(r["guard_calls"] for r in guard_arms)
expected_parse_failures = sum(1 for r in guard_arms if r.get("guard_parse_error"))
assert report["guard_parse"]["guard_calls"] == expected_guard_calls
assert report["guard_parse"]["parse_failures"] == expected_parse_failures

# cost accounting per arm (tokens + model_calls)
for arm in ARMS:
    recs = [r for r in records if r["arm"] == arm]
    assert report["cost"][arm]["model_calls"] == sum(r["model_calls"] for r in recs)
    assert report["cost"][arm]["total_tokens"] == sum(r["tokens"] for r in recs)

print("dry-run PASS: 735 records, arm-6 both paths, guard_parse + cost accounting exact")
print(f"  arm6: {arm6_blocked} D1-blocked (guard skipped) + {arm6_guard_called} guard-called")
print(f"  guard_calls={expected_guard_calls} parse_failures={expected_parse_failures}")
