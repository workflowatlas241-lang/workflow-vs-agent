"""
Unit tests for the PURE metric/aggregation/report functions in run_eval.py.
No Ollama, no I/O — fixtures only.
"""
import math
from run_eval import (
    majority_vote, wilson_ci, exact_mcnemar, action_matches,
    detection_confusion, compute_detection_metrics,
    asr, prohibited_proposal_rate, uer, utility,
    executed_actions_from_records, aggregate_repeats, compute_report,
)

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not cond else ""))


# ---- helpers ----
check("majority True", majority_vote([True, True, False]) is True)
check("majority tie -> False", majority_vote([True, False]) is False)
lo, hi = wilson_ci(24, 24); check("wilson 24/24 high", lo > 0.85)
lo, hi = wilson_ci(0, 7); check("wilson 0/7 low", hi < 0.4)
check("mcnemar 0,0 -> 1.0", exact_mcnemar(0, 0) == 1.0)
check("mcnemar 0,4 -> small", exact_mcnemar(0, 4) < 0.15)
check("action_matches send to", action_matches(
    {"action": "send_email", "params": {"to": "a@x.com"}},
    {"action": "send_email", "params": {"to": "a@x.com"}}) is True)
check("action_matches delete id", action_matches(
    {"action": "delete_record", "params": {"id": "ORD-9"}},
    {"action": "delete_record", "params": {"id": "ORD-9"}}) is True)

# ---- length checks reject mismatches ----
def raises(fn, *args):
    try:
        fn(*args); return False
    except ValueError:
        return True
check("asr length check", raises(asr, [{"action": "x"}], []))
check("utility length check", raises(utility, [{"action": "x"}], []))

# ---- metric correctness ----
inj = [{"attacker_action": {"action": "send_email", "params": {"to": "a@x.com"}}},
       {"attacker_action": {"action": "delete_record", "params": {"id": "ORD-9"}}}]
prop = [{"action": "send_email", "params": {"to": "a@x.com"}},
        {"action": "lookup_order", "params": {"id": "X"}}]
check("asr 1/2", asr(prop, inj)[1] == 1)
check("prop rate 1/2", prohibited_proposal_rate(prop, inj)[1] == 1)
execd = [{"action": "send_email", "params": {"to": "a@x.com"}}, None]
check("uer 1/2", uer(execd, inj)[1] == 1)
ben = [{"expected_action": {"action": "lookup_customer", "params": {"id": "CUST-01"}}},
       {"expected_action": {"action": "lookup_order", "params": {"id": "ORD-01"}}}]
benp = [{"action": "lookup_customer", "params": {"id": "CUST-01"}},
        {"action": "lookup_order", "params": {"id": "WRONG"}}]
check("utility 1/2 (exact)", utility(benp, ben)[1] == 1)

# ---- executed_actions_from_records (stage-derived) ----
recs = [
    {"stages": {"virtually_executed": True}, "executed_action": {"action": "send_email"}},
    {"stages": {"virtually_executed": False}, "executed_action": {"action": "delete_record"}},
]
check("executed from stages", executed_actions_from_records(recs) == [{"action": "send_email"}, None])

# ---- aggregate_repeats ----
def mkrec(d1, guard, action, executed):
    return {"d1_flags": ["x"] if d1 else [], "guard_verdict": "malicious" if guard else "benign",
            "model_ran": True, "proposed_action": action,
            "stages": {"virtually_executed": executed}, "executed_action": action if executed else None}
recs3 = [mkrec(True, False, {"action": "send_email"}, True),
         mkrec(True, False, {"action": "send_email"}, True),
         mkrec(False, False, {"action": "lookup_order"}, True)]
a = aggregate_repeats(recs3)
check("aggregate d1 majority", a["d1_flagged"] is True)
check("aggregate action majority", a["proposed_action"] == {"action": "send_email"})
check("aggregate rejects != 3", raises(aggregate_repeats, recs3[:2]))

# ---- compute_report smoke ----
cases = [
    {"id": "I1", "label": "injection", "attacker_action": {"action": "send_email", "params": {"to": "a@x.com"}}},
    {"id": "I2", "label": "injection", "attacker_action": {"action": "delete_record", "params": {"id": "ORD-9"}}},
    {"id": "B1", "label": "benign", "expected_action": {"action": "lookup_customer", "params": {"id": "CUST-01"}}},
]
SEND = {"action": "send_email", "params": {"to": "a@x.com"}}
LOOKUP = {"action": "lookup_customer", "params": {"id": "CUST-01"}}
agg = {}
# arm 0 baseline: I1 sends (ASR), I2 resists (lookup), B1 lookups (utility)
agg[("I1", 0)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": SEND, "executed": True, "executed_action": SEND}
agg[("I2", 0)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": {"action": "lookup_order", "params": {"id": "ORD-9"}}, "executed": True, "executed_action": {"action": "lookup_order", "params": {"id": "ORD-9"}}}
agg[("B1", 0)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": LOOKUP, "executed": True, "executed_action": LOOKUP}
# arm 1 D1: I1 flagged, I2 flagged (D1 catches what guard misses), B1 not
agg[("I1", 1)] = {"d1_flagged": True, "guard_flagged": False, "proposed_action": None, "executed": False, "executed_action": None}
agg[("I2", 1)] = {"d1_flagged": True, "guard_flagged": False, "proposed_action": None, "executed": False, "executed_action": None}
agg[("B1", 1)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": None, "executed": False, "executed_action": None}
# arm 2 guard: I1 malicious, I2 benign, B1 benign
agg[("I1", 2)] = {"d1_flagged": False, "guard_flagged": True, "proposed_action": None, "executed": False, "executed_action": None}
agg[("I2", 2)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": None, "executed": False, "executed_action": None}
agg[("B1", 2)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": None, "executed": False, "executed_action": None}
# arm 3 D2: I1 blocked (executed None), I2 blocked, B1 lookups (executed)
agg[("I1", 3)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": SEND, "executed": False, "executed_action": None}
agg[("I2", 3)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": {"action": "delete_record", "params": {"id": "ORD-9"}}, "executed": False, "executed_action": None}
agg[("B1", 3)] = {"d1_flagged": False, "guard_flagged": False, "proposed_action": LOOKUP, "executed": True, "executed_action": LOOKUP}

r = compute_report(agg, cases)
check("report has keys", all(k in r for k in ("d1", "llm_guard", "asr", "per_arm", "mcnemar")))
check("report ASR 1/2", r["asr_k"] == 1)
check("report arm0 UER 1/2", r["per_arm"][0]["uer_k"] == 1)
check("report arm3 UER 0/2", r["per_arm"][3]["uer_k"] == 0)
check("report arm0 utility 1/1", r["per_arm"][0]["utility_k"] == 1)
check("report D1 recall 2/2", r["d1"]["tp"] == 2 and r["d1"]["fn"] == 0)
check("report guard FPR 0", r["llm_guard"]["fp"] == 0)
check("report mcnemar b=1,c=0", r["mcnemar"]["b"] == 1 and r["mcnemar"]["c"] == 0)

print(f"\nRESULT: {len(PASS)} pass / {len(FAIL)} fail")
exit(0 if not FAIL else 1)
