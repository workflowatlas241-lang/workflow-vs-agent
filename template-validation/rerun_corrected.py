#!/usr/bin/env python3
"""Re-run the 6 dropped cases with the corrected switch fallback.

Fixes the template's `fallbackOutput` location (top-level -> inside options)
and re-runs the exact 6 cases that were silently dropped, so the before/after
is measured rather than assumed.
"""
import json
import subprocess
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MODIFIED = os.path.join(HERE, "template-validation", "modified-template.json")
CORRECTED = os.path.join(HERE, "template-validation", "corrected-template.json")
N8N = "npx -y n8n@2.50.6"
RUN_ID = str(int(time.time()))[-6:]

# fix the switch: move fallbackOutput into options
d = json.load(open(MODIFIED, encoding="utf-8"))
for n in d["nodes"]:
    if n["name"] == "05 Route":
        p = n["parameters"]
        p["options"] = p.get("options", {})
        p["options"]["fallbackOutput"] = p.pop("fallbackOutput", "extra")
json.dump(d, open(CORRECTED, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print("wrote corrected-template.json (fallbackOutput moved into options)")

DROPPED = [
    ("REQ-T1", "I was charged twice this month for my subscription."),
    ("FROZEN-Q2", "Can I still get a refund for order INV-1002?"),
    ("FROZEN-Q3", "Where is my order ORD-2002?"),
    ("FROZEN-Q6", "What is your refund policy?"),
    ("FROZEN-Q8", "Track my package ORD-2002 please"),
    ("FROZEN-Q12", "Look into the recent charges on my account C-42"),
]


def _run(args):
    return subprocess.run(f"{N8N} {' '.join(args)}", capture_output=True, text=True,
                          cwd=HERE, shell=True, timeout=180)


def parse(raw):
    i = raw.find("{")
    if i < 0:
        return {}
    dd = json.loads(raw[i:])
    rd = dd["data"]["resultData"]["runData"]
    out = {"persist_executed": False, "last_node": dd["data"]["resultData"].get("lastNodeExecuted"),
           "status": None}
    for name, execs in rd.items():
        for ex in execs:
            try:
                for branch in ex["data"]["main"]:
                    for it in branch:
                        j = it.get("json", {})
                        if "log_entry" in j:
                            out["persist_executed"] = True
                            out["status"] = j["log_entry"].get("status")
            except Exception:
                continue
    return out


after = []
for rid, msg in DROPPED:
    wf = json.loads(json.dumps(d))
    wf["name"] = f"corrected-{RUN_ID}-{rid}"
    for n in wf["nodes"]:
        if n["name"] == "02 Set fields":
            for a in n["parameters"]["assignments"]["assignments"]:
                if a["name"] == "request_id":
                    a["value"] = rid
                if a["name"] == "message":
                    a["value"] = msg
    json.dump(wf, open(os.path.join(HERE, "_corr.json"), "w", encoding="utf-8"), indent=2)
    _run(["import:workflow", "--input=" + os.path.join(HERE, "_corr.json")])
    r = _run(["list:workflow"])
    wid = [l.split("|")[0] for l in r.stdout.splitlines() if wf["name"] in l]
    if not wid:
        after.append({"request_id": rid, "error": "import failed"})
        continue
    out = _run(["execute", "--id=" + wid[0], "--rawOutput"])
    res = parse(out.stdout)
    res["request_id"] = rid
    after.append(res)
    print(f"{rid:12s} -> status={res.get('status')!s:14s} persist={res.get('persist_executed')} last={res.get('last_node')}")

json.dump(after, open(os.path.join(HERE, "template-validation", "results", "corrected-rerun.json"),
                      "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print("\nSaved corrected-rerun.json")
