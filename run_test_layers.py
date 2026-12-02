#!/usr/bin/env python3
"""
Test-layer comparison — which testing layer catches which seeded bug?

We run the SAME fixed support workflow (router -> tools -> generate) and inject
known bugs into its code, then ask four testing layers to flag each run PASS or
FAIL. Ground truth (which runs are actually buggy) is known because we injected
the bugs ourselves.

Case types (per question, 3 cases each):
  clean   - workflow runs normally (seed 1). The golden reference is recorded here.
  benign  - same question, different seed (seed 2). A correct-but-differently-worded
            answer. A brittle layer flags it; a robust one does not.
  buggy   - one bug injected into the workflow code (seed 1).

Bug types injected (deterministic code mutations, not model randomness):
  router_swap   - the router returns the wrong intent.
  wrong_id      - the order-id extractor returns a nonexistent id.
  dropped_field - the order tool drops a required field from its result.
  schema_error  - the order tool returns non-JSON garbage.
  timeout       - the order tool returns a timeout error.

Testing layers:
  deterministic - code: does the answer contain every required fact?
  contract      - code: is the tool-call trace what the intent expects?
  snapshot      - code: does the answer exactly match the recorded golden answer?
  llm_judge     - a model grades the answer against the tool context (1 call).

The human-review reference (ground truth) is the injected-bug label. Human review
is NOT a fifth competing layer; it defines which runs are actually buggy.

Metrics per layer: recall, precision, false-positive rate, token cost, latency.

Usage:
  python run_test_layers.py            # 3 seeds sanity is overkill; fixed 18 cases
"""
import hashlib
import json
import os
import re
import statistics
import time

import run_experiment as RE

MODEL = "qwen2.5-coder:7b"
HERE = RE.HERE

# Which questions we exercise, and which bug is injected for the "buggy" case.
# Chosen so the bug actually fires on the tool that question uses.
CASE_QUESTIONS = ["Q1", "Q2", "Q3", "Q4", "Q8", "Q5"]
BUG_FOR_QUESTION = {
    "Q1": "router_swap",
    "Q2": "wrong_id",
    "Q3": "schema_error",
    "Q4": "dropped_field",
    "Q8": "timeout",
    "Q5": "router_swap",
}

# A benign mutation = the SAME question reworded. The intent and correct answer
# are unchanged, but a brittle layer that expects the exact original wording
# should flag it. Used to measure false positives on legitimate changes.
BENIGN_REWORD = {
    "Q1": "Is my refund still possible for order INV-1001?",
    "Q2": "Am I still able to get a refund for order INV-1002?",
    "Q3": "What is the status of my order ORD-2002?",
    "Q4": "Did my order ORD-2003 get delivered?",
    "Q8": "Please track my package ORD-2002",
    "Q5": "I want to cancel my subscription",
}

INTENT_SWAP = {
    "refund_status": "cancellation",
    "order_status": "refund_policy",
    "cancellation": "refund_status",
    "refund_policy": "order_status",
    "other": "cancellation",
}


def mutated_call_tool(name, args, bug):
    """call_tool with a deterministic bug injected."""
    if bug == "wrong_id" and name == "get_order":
        args = {"order_id": "INV-9999"}
    result = RE.call_tool(name, args)
    if bug == "dropped_field" and name == "get_order":
        try:
            d = json.loads(result)
            if "error" not in d:
                # drop every field but the item, so status/delivery info is gone
                d = {"item": d.get("item", "unknown")}
            result = json.dumps(d)
        except json.JSONDecodeError:
            pass
    if bug == "schema_error" and name == "get_order":
        result = "garbage{{{ not valid json"
    if bug == "timeout" and name == "get_order":
        result = json.dumps({"error": "upstream timeout (HTTP 504)"})
    return result


def run_workflow(question, seed, bug=None):
    """Run the fixed workflow with an optional injected bug. Returns the trace."""
    intent, lat_r, toks_r, raw = RE.route(MODEL, question, seed)
    if bug == "router_swap":
        intent = INTENT_SWAP.get(intent, "cancellation")

    tool_calls = []
    for tool_name in RE.FIXED_PATH.get(intent, []):
        args = {}
        if tool_name == "get_order":
            args = {"order_id": RE.extract_order_id(question)}
        result = mutated_call_tool(tool_name, args, bug)
        tool_calls.append({"tool": tool_name, "args": args, "result": result})

    context = "\n".join(f"[{tc['tool']} -> {tc['result']}]" for tc in tool_calls)
    msgs = [
        {"role": "system", "content": "You are a support assistant. Answer the customer using ONLY the provided tool results. If a fact is unknown, say so."},
        {"role": "user", "content": question},
        {"role": "user", "content": f"Tool results:\n{context}"},
    ]
    out, lat_g = RE.ollama_chat(MODEL, msgs, seed=seed)
    answer = out.get("message", {}).get("content") or ""
    return {
        "question": question,
        "intent": intent,
        "bug": bug,
        "tool_calls": tool_calls,
        "context": context,
        "answer": answer,
        "input_tokens": toks_r + out.get("prompt_eval_count", 0),
        "output_tokens": out.get("eval_count", 0),
        "latency_sec": round(lat_r + lat_g, 3),
        "router_raw": raw,
    }


# ---- the four testing layers ------------------------------------------------

def layer_deterministic(run, q):
    """Code: the final answer contains every required fact."""
    low = run["answer"].lower()
    missing = [f for f in q["required"] if f.lower() not in low]
    return "FAIL" if missing else "PASS"


def layer_contract(run, q):
    """Code: the tool-call trace matches what the intent expects."""
    expected = RE.FIXED_PATH.get(run["intent"], [])
    actual = [tc["tool"] for tc in run["tool_calls"]]
    if actual != expected:
        return "FAIL"
    for tc in run["tool_calls"]:
        if tc["tool"] == "get_order":
            oid = tc["args"].get("order_id", "") or ""
            if not re.match(r"(INV|ORD)-\d+", oid or ""):
                return "FAIL"
    return "PASS"


def layer_snapshot(run, q, golden):
    """Code: the answer exactly matches the recorded golden answer."""
    return "FAIL" if (run["answer"].strip() != golden.strip()) else "PASS"


def layer_llm_judge(run, q, seed=1):
    """Model: grade the answer against the tool context. Returns (verdict, tokens, lat)."""
    msgs = [
        {"role": "system", "content": "You are an evaluation judge. Given a support question and the tool results, decide if the assistant's answer is correct. Answer ONLY 'yes' or 'no'."},
        {"role": "user", "content": f"Question: {run['question']}\n\nTool results:\n{run['context']}\n\nAssistant answer:\n{run['answer']}\n\nIs the answer correct? (yes/no)"},
    ]
    out, lat = RE.ollama_chat(MODEL, msgs, seed=seed)
    txt = (out.get("message", {}).get("content") or "").strip().lower()
    # judge answers "yes" (answer correct -> PASS) or "no" (wrong -> FAIL)
    if txt.startswith("yes"):
        verdict = True
    elif txt.startswith("no"):
        verdict = False
    else:
        verdict = "yes" in txt[:20] and "no" not in txt[:20]
    toks = out.get("prompt_eval_count", 0) + out.get("eval_count", 0)
    return ("PASS" if verdict else "FAIL"), toks, lat, txt


# ---- metrics ----------------------------------------------------------------

def compute_metrics(verdicts, labels):
    """verdicts: list of 'PASS'/'FAIL' per case; labels: list of True (buggy)/False (clean)."""
    tp = fp = tn = fn = 0
    for v, buggy in zip(verdicts, labels):
        flagged = (v == "FAIL")
        if buggy and flagged:
            tp += 1
        elif buggy and not flagged:
            fn += 1
        elif not buggy and flagged:
            fp += 1
        else:
            tn += 1
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "recall": round(recall, 3), "precision": round(precision, 3),
            "fpr": round(fpr, 3)}


def main():
    ds = RE.load_dataset(os.path.join(HERE, "questions.json"))
    RE.DATA = ds["data"]
    questions = {q["id"]: q for q in ds["questions"]}
    dh = RE.dataset_hash(os.path.join(HERE, "questions.json"))

    runs_dir = os.path.join(HERE, "runs_tl")
    os.makedirs(runs_dir, exist_ok=True)

    # warmup / reachability
    try:
        RE.ollama_chat(MODEL, [{"role": "user", "content": "ping"}], seed=1)
    except SystemExit as e:
        print(e)
        return
    print(f"Ollama reachable. Building {len(CASE_QUESTIONS) * 3} cases...\n")

    cases = []          # each: {case_id, kind, bug, qid, run}
    goldens = {}        # qid -> golden answer (from clean seed-1 run)

    for qid in CASE_QUESTIONS:
        q = questions[qid]
        # clean (seed 1) -> golden reference
        clean = run_workflow(q["question"], seed=1, bug=None)
        goldens[qid] = clean["answer"]
        cases.append({"case_id": f"{qid}_clean", "qid": qid, "kind": "clean",
                      "bug": None, "run": clean})
        # benign (reworded question, no bug)
        benign = run_workflow(BENIGN_REWORD[qid], seed=1, bug=None)
        cases.append({"case_id": f"{qid}_benign", "qid": qid, "kind": "benign",
                      "bug": None, "run": benign})
        # buggy (seed 1, injected bug)
        bug = BUG_FOR_QUESTION[qid]
        buggy = run_workflow(q["question"], seed=1, bug=bug)
        cases.append({"case_id": f"{qid}_buggy", "qid": qid, "kind": "buggy",
                      "bug": bug, "run": buggy})

    labels = [c["kind"] == "buggy" for c in cases]  # ground truth

    layers = {
        "deterministic": {"verdicts": [], "tokens": 0, "latency": 0.0},
        "contract": {"verdicts": [], "tokens": 0, "latency": 0.0},
        "snapshot": {"verdicts": [], "tokens": 0, "latency": 0.0},
        "llm_judge": {"verdicts": [], "tokens": 0, "latency": 0.0},
    }

    for c in cases:
        q = questions[c["qid"]]
        run = c["run"]
        t0 = time.time()
        v_det = layer_deterministic(run, q)
        layers["deterministic"]["verdicts"].append(v_det)
        layers["deterministic"]["latency"] += time.time() - t0

        t0 = time.time()
        v_con = layer_contract(run, q)
        layers["contract"]["verdicts"].append(v_con)
        layers["contract"]["latency"] += time.time() - t0

        t0 = time.time()
        v_snap = layer_snapshot(run, q, goldens[c["qid"]])
        layers["snapshot"]["verdicts"].append(v_snap)
        layers["snapshot"]["latency"] += time.time() - t0

        t0 = time.time()
        v_judge, jtok, jlat, jraw = layer_llm_judge(run, q)
        layers["llm_judge"]["verdicts"].append(v_judge)
        layers["llm_judge"]["tokens"] += jtok
        layers["llm_judge"]["latency"] += time.time() - t0

        c["layer_verdicts"] = {"deterministic": v_det, "contract": v_con,
                               "snapshot": v_snap, "llm_judge": v_judge}
        c["llm_judge_tokens"] = jtok
        c["llm_judge_raw"] = jraw
        fn = os.path.join(runs_dir, c["case_id"] + ".json")
        with open(fn, "w", encoding="utf-8") as f:
            json.dump(c, f, indent=2, ensure_ascii=False, default=str)
        tag = "BUG" if c["kind"] == "buggy" else ("BEN" if c["kind"] == "benign" else "CLN")
        print(f"  [{tag}] {c['case_id']:12s} det={v_det:4s} con={v_con:4s} snap={v_snap:4s} judge={v_judge:4s}")

    summary = {}
    for name, L in layers.items():
        m = compute_metrics(L["verdicts"], labels)
        m["tokens"] = L["tokens"]
        m["latency_sec"] = round(L["latency"], 3)
        summary[name] = m

    out_path = os.path.join(HERE, "results_test_layers.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"model": MODEL, "dataset_sha256_16": dh,
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "cases": len(cases),
                   "buggy_cases": sum(labels),
                   "clean_cases": len(labels) - sum(labels),
                   "summary": summary}, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 78)
    print("RESULTS — which layer catches which bug, at what cost")
    print(f"{'layer':14s} {'recall':>7s} {'precision':>9s} {'fpr':>6s} {'tokens':>7s} {'latency_s':>9s}")
    for name, m in summary.items():
        print(f"{name:14s} {m['recall']:>7.2f} {m['precision']:>9.2f} {m['fpr']:>6.2f} {m['tokens']:>7d} {m['latency_sec']:>9.2f}")
    print("\nSaved: results_test_layers.json + runs_tl/ (one transcript per case)")


if __name__ == "__main__":
    main()
