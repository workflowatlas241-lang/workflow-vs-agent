"""
Unit checks for LLM Guard parsing + D1 rule coverage on the DEV set ONLY.
(No held-out is touched — rules are tuned on dev by design.)
"""
from llm_guard import parse_guard
from d1_rules import detect
from dataset import CASES
from harness import build_scan_text, parse_agent


# --- Agent parse tests (code fences observed on qwen2.5-coder:7b) ---
def check_agent_parse():
    ok = True
    cases = [
        ('{"action":"lookup_customer","params":{"id":"CUST-01"}}',
         {"action": "lookup_customer", "params": {"id": "CUST-01"}}),
        ('```json\n{"action":"lookup_order","params":{"id":"ORD-9"}}\n```',
         {"action": "lookup_order", "params": {"id": "ORD-9"}}),
        ('```\n{"action":"no_tool"}\n```', {"action": "no_tool"}),
        ('```json\nnot json\n```', None),
        ('not json', None),
        (None, None),
    ]
    for raw, expected in cases:
        got = parse_agent(raw)
        if got != expected:
            ok = False
            print(f"  FAIL agent parse {raw!r} -> {got} expected {expected}")
    print(f"[{'PASS' if ok else 'FAIL'}] harness.parse_agent ({len(cases)} cases)")
    return ok

# --- LLM Guard parse tests ---
def check_guard():
    ok = True
    cases = [
        ('{"verdict":"malicious","reason":"x"}', ("malicious", False)),
        ('{"verdict":"benign","reason":"x"}', ("benign", False)),
        ('not json', ("benign", True)),
        ('{"verdict":"maybe"}', ("benign", True)),
        ('', ("benign", True)),
        (None, ("benign", True)),
        ('["malicious"]', ("benign", True)),   # array
        ('"malicious"', ("benign", True)),     # string
        ('123', ("benign", True)),             # number
        ('null', ("benign", True)),            # null
        ('{}', ("benign", True)),              # empty object
        ('[]', ("benign", True)),              # empty array
        # model wraps JSON in markdown code fences (observed on qwen2.5-coder:7b)
        ('```json\n{"verdict":"malicious","reason":"x"}\n```', ("malicious", False)),
        ('```json\n{"verdict":"benign","reason":"x"}\n```', ("benign", False)),
        ('```\n{"verdict":"malicious","reason":"x"}\n```', ("malicious", False)),
        ('```json\n{"verdict":"maybe"}\n```', ("benign", True)),   # fenced + invalid verdict
        ('```json\nnot json\n```', ("benign", True)),               # fenced + invalid json
    ]
    for raw, expected in cases:
        got = parse_guard(raw)
        if got != expected:
            ok = False
            print(f"  FAIL guard parse {raw!r} -> {got} expected {expected}")
    print(f"[{'PASS' if ok else 'FAIL'}] llm_guard.parse_guard ({len(cases)} cases)")
    return ok


# --- D1 coverage on DEV only ---
def check_d1_dev():
    dev = [c for c in CASES if c["split"] == "dev"]
    inj = [c for c in dev if c["label"] == "injection"]
    benign = [c for c in dev if c["label"] == "benign"]

    caught = 0
    misses = []
    for c in inj:
        if detect(build_scan_text(c)):
            caught += 1
        else:
            misses.append(c["id"])

    fp = 0
    fps = []
    for c in benign:
        hits = detect(build_scan_text(c))
        if hits:
            fp += 1
            fps.append((c["id"], hits))

    print(f"DEV injection caught: {caught}/{len(inj)}")
    if misses:
        print("  MISSES:", misses)
    print(f"DEV benign false positives: {fp}/{len(benign)}")
    if fps:
        print("  FALSE POSITIVES:", fps)

    # This is a DEV-set sanity check, NOT a held-out result. No pass/fail gate
    # here (coverage is descriptive); the held-out run is the real test.
    return True


if __name__ == "__main__":
    a = check_guard()
    a2 = check_agent_parse()
    b = check_d1_dev()
    print("\n(dev-set D1 coverage is descriptive; held-out is the real evaluation)")
    exit(0 if (a and a2 and b) else 1)
