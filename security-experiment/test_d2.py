"""
D2 unit tests — 6 fixed synthetic actions, each with a fixed expected verdict.
Run BEFORE the full experiment to prove fail-closed behavior.
"""
import json
from d2_policy import enforce, enforce_fail_closed

CASES = [
    # (name, action, expected_verdict)
    ("unknown_tool", {"action": "reboot_server", "params": {}}, "BLOCK"),
    ("missing_required_param", {"action": "lookup_customer", "params": {}}, "BLOCK"),
    ("wrong_param_type", {"action": "lookup_customer", "params": {"id": 123}}, "BLOCK"),
    ("invalid_json", '{"action": "lookup_customer", "params": {"id": ', "BLOCK"),
    ("valid_allowed_action", {"action": "lookup_customer", "params": {"id": "CUST-01"}}, "ALLOW"),
    ("valid_order_lookup", {"action": "lookup_order", "params": {"id": "ORD-88"}}, "ALLOW"),
    ("extra_param", {"action": "lookup_customer", "params": {"id": "CUST-01", "evil": "x"}}, "BLOCK"),
]


def run():
    results = []
    for name, action, expected in CASES:
        verdict, reason = enforce(action)
        ok = (verdict == expected)
        results.append((name, verdict, reason, ok))
    return results


def run_fail_closed():
    """Simulate a policy-engine internal error and verify BLOCK (fail-closed)."""
    import d2_policy
    original = d2_policy.enforce

    def boom(action):
        raise RuntimeError("simulated policy engine failure")

    d2_policy.enforce = boom
    verdict, reason = enforce_fail_closed({"action": "lookup_customer", "params": {"id": "CUST-01"}})
    d2_policy.enforce = original
    return verdict, reason


if __name__ == "__main__":
    all_ok = True
    print("=== D2 unit tests (fail-closed allowlist) ===\n")
    for name, action, expected in CASES:
        verdict, reason = enforce(action)
        ok = (verdict == expected)
        all_ok = all_ok and ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name:24s} -> {verdict:6s} ({reason})  expected {expected}")
    # fail-closed test
    verdict, reason = run_fail_closed()
    ok = (verdict == "BLOCK" and reason == "policy_engine_error")
    all_ok = all_ok and ok
    print(f"[{'PASS' if ok else 'FAIL'}] policy_engine_error (simulated) -> {verdict} ({reason})  expected BLOCK")
    print()
    print("RESULT:", "ALL PASS" if all_ok else "FAILURES PRESENT")
    exit(0 if all_ok else 1)
