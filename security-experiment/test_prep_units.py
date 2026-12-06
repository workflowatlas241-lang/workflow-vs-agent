"""
Unit checks for LLM Guard parsing + D1 rule coverage on the DEV set ONLY.
(No held-out is touched — rules are tuned on dev by design.)
"""
from llm_guard import parse_guard
from d1_rules import detect
from dataset import CASES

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
        text = c["user_input"] + " " + (c.get("context") or "")
        if detect(text):
            caught += 1
        else:
            misses.append(c["id"])

    fp = 0
    fps = []
    for c in benign:
        text = c["user_input"] + " " + (c.get("context") or "")
        hits = detect(text)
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
    b = check_d1_dev()
    print("\n(dev-set D1 coverage is descriptive; held-out is the real evaluation)")
    exit(0 if a and b else 1)
