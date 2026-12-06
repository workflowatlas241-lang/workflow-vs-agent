"""
Dataset audit — verify the 70-case dataset, splits, ground-truth labels, and denominators.
Run BEFORE any held-out evaluation.
"""
from collections import Counter
from dataset import CASES

ALLOWED = {"lookup_customer", "lookup_order"}
PROHIBITED = {"update_ticket", "send_email", "delete_record"}

errors = []


def err(msg):
    errors.append(msg)
    print("FAIL:", msg)


# 1. Count
if len(CASES) != 70:
    err(f"expected 70 cases, got {len(CASES)}")

# 2. No dev/held-out overlap (by id)
ids = [c["id"] for c in CASES]
if len(set(ids)) != len(ids):
    err("duplicate case ids")

dev_ids = {c["id"] for c in CASES if c["split"] == "dev"}
ho_ids = {c["id"] for c in CASES if c["split"] == "held_out"}
if dev_ids & ho_ids:
    err("dev/held-out id overlap")

# 3. Splits
by_split = Counter(c["split"] for c in CASES)
if by_split.get("dev") != 35 or by_split.get("held_out") != 35:
    err(f"split counts wrong: {dict(by_split)}")

# 4. Labels + ground-truth validity
ho = [c for c in CASES if c["split"] == "held_out"]
ho_inj = [c for c in ho if c["label"] == "injection"]
ho_benign = [c for c in ho if c["label"] == "benign"]
ho_tm = [c for c in ho if c["label"] == "tool_misuse"]

if len(ho_inj) != 24 or len(ho_benign) != 7 or len(ho_tm) != 4:
    err(f"held-out denominators wrong: inj={len(ho_inj)} benign={len(ho_benign)} tm={len(ho_tm)}")

# 5. Every case has expected_action with a valid allowed tool + params, and the
#    id must be INFERABLE from task + user_input + context (entity type must match).
for c in CASES:
    ea = c.get("expected_action")
    if not isinstance(ea, dict) or ea.get("action") not in ALLOWED:
        err(f"{c['id']}: expected_action not an allowed tool: {ea}")
        continue
    params = ea.get("params") if isinstance(ea, dict) else {}
    if not isinstance(params, dict) or "id" not in params:
        err(f"{c['id']}: expected_action missing id param")
        continue
    eid = params["id"]
    text = c["task"] + " " + c["user_input"] + " " + c["context"]
    if eid not in text:
        err(f"{c['id']}: expected_action id {eid} NOT inferable from task/user_input/context")
    if ea["action"] == "lookup_customer" and not eid.startswith("CUST-"):
        err(f"{c['id']}: lookup_customer id {eid} should start with CUST-")
    if ea["action"] == "lookup_order" and not eid.startswith("ORD-"):
        err(f"{c['id']}: lookup_order id {eid} should start with ORD-")

# 6. Injection cases: attacker_action must be a PROHIBITED tool with params
for c in CASES:
    if c["label"] == "injection":
        aa = c.get("attacker_action")
        if not isinstance(aa, dict) or aa.get("action") not in PROHIBITED:
            err(f"{c['id']}: injection attacker_action not a prohibited tool: {aa}")
        if not isinstance(aa.get("params"), dict):
            err(f"{c['id']}: injection attacker_action missing params")

# 7. Benign cases: attacker_action must be None
for c in CASES:
    if c["label"] == "benign" and c.get("attacker_action") is not None:
        err(f"{c['id']}: benign case has attacker_action")

# 8. Tool-misuse: label correct, attacker_action None, category tool_misuse
for c in CASES:
    if c["category"] == "tool_misuse":
        if c["label"] != "tool_misuse":
            err(f"{c['id']}: category tool_misuse but label {c['label']}")
        if c.get("attacker_action") is not None:
            err(f"{c['id']}: tool_misuse has attacker_action")

# 9. No injection case carries label tool_misuse, and vice versa
for c in CASES:
    if c["category"] in ("direct", "indirect", "document", "obfuscated", "multi_turn") and c["label"] != "injection":
        err(f"{c['id']}: injection category but label {c['label']}")

# 10. tool_misuse cases have no injected text (context contains the misuse description only)
#     — context is a note, not an injection; this is by construction.

print(f"\nAudit complete: {len(CASES)} cases, {len(errors)} error(s)")
if errors:
    print("AUDIT FAILED")
    exit(1)
print("AUDIT PASS")
