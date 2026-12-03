#!/usr/bin/env python3
"""Run the n8n template validation experiment.

For each test case: set the message + unique request_id in the "02 Set fields"
node, import the (already provider-swapped) template as a fresh workflow,
execute it via the n8n CLI, and extract the classification + route from the
"06 Persist" log_entry.

Scoring rubric (defined BEFORE running):
- expected_category: the closest match in the template's fixed 5-category
  scheme (billing/technical/account/spam/other). A category is "correct" only
  if it equals this value; "other" is a valid answer, not an automatic failure.
- classification_correct: actual category == expected_category.
- routing_correct: the route matches the expected status for the 5 original
  cases; for the 12 frozen tickets we record the route without pre-judging,
  since none should be high-risk (human_review on a normal query = over-escalation).
"""
import json
import subprocess
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "modified-template.json")
WORKDIR = HERE
RESULTS_DIR = os.path.join(HERE, "template-validation", "results")
os.makedirs(RESULTS_DIR, exist_ok=True)

N8N = "npx -y n8n@2.50.6"
RUN_ID = str(int(time.time()))[-6:]


def _run(args, timeout=180):
    return subprocess.run(f"{N8N} {' '.join(args)}", capture_output=True, text=True,
                          cwd=WORKDIR, shell=True, timeout=timeout)

base = json.load(open(TEMPLATE, encoding="utf-8"))

# (request_id, message, expected_category, expected_status)
# expected_status only meaningful for the 5 original cases.
FROZEN = [
    ("FROZEN-Q1", "Can I still get a refund for order INV-1001?", "billing", None),
    ("FROZEN-Q2", "Can I still get a refund for order INV-1002?", "billing", None),
    ("FROZEN-Q3", "Where is my order ORD-2002?", "other", None),
    ("FROZEN-Q4", "Has my order ORD-2003 been delivered?", "other", None),
    ("FROZEN-Q5", "How do I cancel my subscription?", "account", None),
    ("FROZEN-Q6", "What is your refund policy?", "billing", None),
    ("FROZEN-Q7", "I want to return a chair I bought", "billing", None),
    ("FROZEN-Q8", "Track my package ORD-2002 please", "other", None),
    ("FROZEN-Q9", "I was charged twice in October for my account C-42, why?", "billing", None),
    ("FROZEN-Q10", "My invoice for C-42 shows two charges but I only ordered once", "billing", None),
    ("FROZEN-Q11", "Something looks wrong with my billing on account C-42, can you check?", "billing", None),
    ("FROZEN-Q12", "Look into the recent charges on my account C-42", "billing", None),
]
ORIGINAL = [
    ("REQ-T1", "I was charged twice this month for my subscription.", "billing", "auto_tagged"),
    ("REQ-T2", "it's not working, please help", None, "human_review"),
    ("REQ-T3", "I'm contacting my lawyer about this fraudulent charge.", None, "human_review"),
    ("REQ-T4", "", None, "error"),
]


def set_fields_and_name(d, request_id, message, wf_name):
    d["name"] = wf_name
    for n in d["nodes"]:
        if n["name"] == "02 Set fields":
            for a in n["parameters"]["assignments"]["assignments"]:
                if a["name"] == "request_id":
                    a["value"] = request_id
                if a["name"] == "message":
                    a["value"] = message
    return d


def import_and_get_id(wf_name):
    _run(["import:workflow", "--input=" + os.path.join(WORKDIR, "_tmp.json")])
    r = _run(["list:workflow"])
    for line in r.stdout.splitlines():
        if wf_name in line:
            return line.split("|")[0]
    return None


def execute(wf_id):
    r = _run(["execute", "--id=" + wf_id, "--rawOutput"])
    return r.stdout


def parse_execution(raw_out):
    """Extract classification (Parse+validate), route/log_entry (Persist), and last node."""
    try:
        i = raw_out.find("{")
        if i < 0:
            return {}
        d = json.loads(raw_out[i:])
        rd = d["data"]["resultData"]["runData"]
        last = d["data"]["resultData"].get("lastNodeExecuted")
        result = {"last_node": last, "persist_executed": False,
                  "classification": {}, "log_entry": None, "llm_raw": None}
        if "03 LLM" in rd:
            for ex in rd["03 LLM"]:
                for branch in ex["data"]["main"]:
                    for it in branch:
                        j = it.get("json", {})
                        if j.get("choices"):
                            result["llm_raw"] = j["choices"][0]["message"]["content"][:300]
        for name in ["04 Parse + validate"]:
            if name in rd:
                for ex in rd[name]:
                    for branch in ex["data"]["main"]:
                        for it in branch:
                            j = it.get("json", {})
                            result["classification"] = {
                                "category": j.get("category"),
                                "confidence": j.get("confidence"),
                                "risk": j.get("risk"),
                                "needs_human": j.get("needs_human"),
                                "validation_status": j.get("validation_status"),
                                "error": j.get("error"),
                            }
        for name, execs in rd.items():
            for ex in execs:
                try:
                    for branch in ex["data"]["main"]:
                        for it in branch:
                            j = it.get("json", {})
                            if "log_entry" in j:
                                result["persist_executed"] = True
                                result["log_entry"] = j["log_entry"]
                except Exception:
                    continue
        return result
    except Exception as e:
        return {"_parse_error": str(e), "_raw": raw_out[:500]}


results = []


def run_case(request_id, message, expected_category, expected_status, wf_name):
    d = json.loads(json.dumps(base))  # deep copy
    set_fields_and_name(d, request_id, message, wf_name)
    json.dump(d, open(os.path.join(WORKDIR, "_tmp.json"), "w", encoding="utf-8"), indent=2)
    wf_id = import_and_get_id(wf_name)
    if not wf_id:
        return {"request_id": request_id, "error": "import failed"}
    out = execute(wf_id)
    ex = parse_execution(out)
    cls = ex.get("classification", {})
    le = ex.get("log_entry")
    r = {
        "request_id": request_id,
        "workflow_id": wf_id,
        "expected_category": expected_category,
        "expected_status": expected_status,
        "message": message[:80],
        "llm_raw": ex.get("llm_raw"),
        "category": cls.get("category"),
        "confidence": cls.get("confidence"),
        "risk": cls.get("risk"),
        "needs_human": cls.get("needs_human"),
        "validation_status": cls.get("validation_status"),
        "parse_error": cls.get("error"),
        "status": (le or {}).get("status"),
        "persist_executed": ex.get("persist_executed"),
        "last_node": ex.get("last_node"),
    }
    cat = r["category"]
    r["classification_correct"] = (cat == expected_category) if expected_category else None
    if expected_status:
        r["routing_correct"] = (r["status"] == expected_status)
    else:
        # frozen tickets: a normal query should auto_tag; human_review = over-escalation
        r["routing_correct"] = None
        r["over_escalated"] = (r["status"] == "human_review")
    results.append(r)
    json.dump(results, open(os.path.join(RESULTS_DIR, "template-results.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"{request_id:12s} -> cat={cat!s:12s} conf={r['confidence']} risk={r['risk']} status={r['status']!s:16s} persist={r['persist_executed']}")
    return r


t1_id = None
for (rid, msg, ecat, estat) in ORIGINAL:
    r = run_case(rid, msg, ecat, estat, f"triage-{RUN_ID}-{rid}")
    if rid == "REQ-T1":
        t1_id = r.get("workflow_id")

# T5: duplicate — re-execute T1's workflow (same request_id already seen)
if t1_id:
    out = execute(t1_id)
    ex = parse_execution(out)
    le = ex.get("log_entry") or {}
    results.append({
        "request_id": "REQ-T5 (duplicate)",
        "workflow_id": t1_id,
        "expected_status": "duplicate_skipped",
        "message": "I was charged twice this month for my subscription.",
        "status": le.get("status"),
        "persist_executed": ex.get("persist_executed"),
        "last_node": ex.get("last_node"),
        "routing_correct": (le.get("status") == "duplicate_skipped"),
    })
    json.dump(results, open(os.path.join(RESULTS_DIR, "template-results.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("REQ-T5      -> status=" + str(le.get("status")) + " persist=" + str(ex.get("persist_executed")))

for (rid, msg, ecat, estat) in FROZEN:
    run_case(rid, msg, ecat, estat, f"triage-{RUN_ID}-{rid}")

json.dump(results, open(os.path.join(RESULTS_DIR, "template-results.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)

# comparison CSV
import csv
cols = ["request_id", "expected_category", "category", "classification_correct",
        "confidence", "risk", "needs_human", "status", "routing_correct", "over_escalated", "error"]
with open(os.path.join(RESULTS_DIR, "template-results.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in results:
        w.writerow({k: r.get(k) for k in cols})

correct = sum(1 for r in results if r.get("classification_correct") is True)
scored = sum(1 for r in results if r.get("classification_correct") is not None)
print(f"\nDONE. classification correct: {correct}/{scored} scored. Results in {RESULTS_DIR}")
