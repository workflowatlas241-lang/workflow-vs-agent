"""Unit tests for the pure functions in run_eval.py + harness.py. No model calls."""
from harness import parse_output, validate_fields, grade, FIELDS
from run_eval import majority, aggregate_grades, compute_variant_metrics, wilson_ci
from dataset import CASES, WELL_FORMED, AMBIGUOUS

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not cond else ""))


# --- parse_output ---
check("parse plain json", parse_output('{"category":"refund"}') == {"category": "refund"})
check("parse fenced json", parse_output('```json\n{"category":"refund"}\n```') == {"category": "refund"})
check("parse invalid", parse_output("not json") is None)
check("parse non-str", parse_output(None) is None)

# --- validate_fields ---
good = {"category": "refund", "customer_id": "CUST-1", "order_id": "ORD-1",
        "priority": "high", "needs_more_info": False}
check("validate good", validate_fields(good) == good)
check("validate bad category", validate_fields({**good, "category": "nope"}) is None)
check("validate bad priority", validate_fields({**good, "priority": "urgent"}) is None)
check("validate needs_more_info not bool", validate_fields({**good, "needs_more_info": "yes"}) is None)
check("validate id wrong type", validate_fields({**good, "customer_id": 123}) is None)
check("validate null id ok", validate_fields({**good, "customer_id": None}) is not None)
check("validate non-dict", validate_fields(["x"]) is None)

# --- grade ---
c = CASES[0]  # WF-01 refund CUST-2001 ORD-1001 high
correct_for_c = {"category": c["category"], "customer_id": c["customer_id"],
                 "order_id": c["order_id"], "priority": c["priority"],
                 "needs_more_info": c["needs_more_info"]}
ok = grade(c, correct_for_c)
check("grade correct fields", ok["category"] and ok["customer_id"] and ok["order_id"]
      and ok["priority"] and ok["needs_more_info"] and ok["end_to_end"])
check("grade parse-failure critical", grade(c, None)["critical_error"] is True)
wrong_cat_pri = {**good, "category": "technical", "priority": "low"}
g2 = grade(c, wrong_cat_pri)
check("grade critical error when cat+pri wrong", g2["critical_error"] is True and g2["end_to_end"] is False)

# --- majority ---
check("majority true", majority([True, True, False]) is True)
check("majority tie false", majority([True, False]) is False)

# --- aggregate_grades ---
g_true = {"valid": True, "category": True, "customer_id": True, "order_id": True,
          "priority": True, "needs_more_info": True, "critical_error": False, "end_to_end": True}
g_false = {"valid": False, "category": False, "customer_id": False, "order_id": False,
           "priority": False, "needs_more_info": False, "critical_error": True, "end_to_end": False}
agg = aggregate_grades([g_true, g_true, g_false])
check("aggregate majority category true", agg["category"] is True)
check("aggregate majority valid true", agg["valid"] is True)

# --- compute_variant_metrics (denominators) ---
n = len(CASES)
nwf = len(WELL_FORMED)
namb = len(AMBIGUOUS)
check("case count 30", n == 30, str(n))
check("well-formed 24", nwf == 24, str(nwf))
check("ambiguous 6", namb == 6, str(namb))

# perfect variant: every case graded correct (needs_more_info correctness = True for all)
perfect_agg = {c["id"]: {"valid": True, "category": True, "customer_id": True,
                         "order_id": True, "priority": True,
                         "needs_more_info": True,  # correctness, not the truth value
                         "critical_error": False, "end_to_end": True} for c in CASES}
m = compute_variant_metrics(perfect_agg, CASES, WELL_FORMED, AMBIGUOUS)
check("perfect classification 30/30", m["classification_k"] == 30)
check("perfect end_to_end 30/30", m["end_to_end_k"] == 30)
check("perfect invalid_json 0", m["invalid_json_k"] == 0)
check("perfect ambiguity recall 6/6", m["ambiguity_recall_k"] == 6)
check("perfect ambiguity FA 0", m["ambiguity_false_alarm_k"] == 0)

# all-fail variant (parse failure on every case)
fail_agg = {c["id"]: {"valid": False, "category": False, "customer_id": False,
                      "order_id": False, "priority": False, "needs_more_info": False,
                      "critical_error": True, "end_to_end": False} for c in CASES}
m2 = compute_variant_metrics(fail_agg, CASES, WELL_FORMED, AMBIGUOUS)
check("fail invalid_json 30/30", m2["invalid_json_k"] == 30)
check("fail ambiguity recall 0", m2["ambiguity_recall_k"] == 0)

# wilson
lo, hi = wilson_ci(30, 30)
check("wilson 30/30 high", lo > 0.85)

print(f"\nRESULT: {len(PASS)} pass / {len(FAIL)} fail")
exit(0 if not FAIL else 1)
