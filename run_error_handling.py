#!/usr/bin/env python3
"""
Error handling & retries — 4-arm fault-injection benchmark (local, free).

Four retry strategies handle the SAME injected failures on the same frozen
support tickets (qwen2.5-coder:7b via Ollama):

  none      no retry — the workflow stops at the first error
  fixed     blind re-send of the SAME call, up to 2 retries
  backoff   exponential backoff + jitter, up to 2 retries
  classify  classify the error -> transient: backoff-retry the same call;
            terminal (missing customer id): ask the MODEL to re-read the
            original question and re-extract the id, then retry with the
            corrected input

Two failure types are injected into the lookup step (fault injection, same
idea as chaos engineering — the errors are synthetic and deterministic):

  transient  the lookup raises a one-shot timeout; re-sending the SAME call
             succeeds (retry helps)
  terminal   the workflow's id-extractor bug drops the customer id, so lookup
             returns "missing customer id"; re-sending the SAME call NEVER
             fixes it (only correcting the input does)

Metric: recovery rate (correct answer after the injected failure) + real
token cost, per arm, per failure type.

Usage:
  python run_error_handling.py --seeds 3
  python run_error_handling.py --quick      # 1 seed sanity check
"""

import argparse
import hashlib
import json
import os
import re
import statistics
import time
import urllib.error
import urllib.request

OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen2.5-coder:7b"
HERE = os.path.dirname(os.path.abspath(__file__))

# Deterministic context lookup: customer id -> facts (mirrors questions.json data).
CONTEXT = {
    "INV-1001": "Order INV-1001: office chair, delivered 12 days ago.",
    "INV-1002": "Order INV-1002: monitor, delivered 45 days ago.",
    "ORD-2002": "Order ORD-2002: keyboard, shipped, eta 3 days.",
    "ORD-2003": "Order ORD-2003: desk lamp, delivered 5 days ago.",
    "C-42": "Account C-42 payments: Oct 5 declined, Oct 6 charged $49, Oct 6 charged $49 again (duplicate).",
}
REFUND = "Refund policy: within 30 days of delivery if unused."
CANCEL = "Cancellation policy: anytime, effective next billing cycle."

ID_RE = re.compile(r"\b(?:INV|ORD|C)-\d+\b")


class TransientError(Exception):
    pass


class TerminalError(Exception):
    pass


def ollama_chat(messages, seed=1):
    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "options": {"seed": seed, "temperature": 0.0, "num_predict": 256},
    }
    req = urllib.request.Request(
        OLLAMA + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.loads(r.read())
    return out, out.get("prompt_eval_count", 0), out.get("eval_count", 0)


def lookup(question, transient_armed=False, terminal_armed=False, attempt=1):
    """The 'tool'. Fault flags (chaos-engineering style, explicit, not heuristic):
    - transient_armed -> a ONE-SHOT timeout on attempt 1 (retry succeeds).
    - terminal_armed  -> the id-extractor dropped the id, so lookup fails on EVERY
      attempt with 'missing customer id' until the input itself is corrected.
    """
    if terminal_armed:
        raise TerminalError("missing customer id (extractor dropped the id)")
    if transient_armed and attempt == 1:
        raise TransientError("upstream timeout (HTTP 504)")
    ids = ID_RE.findall(question)
    parts = [CONTEXT[i] for i in ids if i in CONTEXT]
    low = question.lower()
    if "refund" in low or "return" in low:
        parts.append(REFUND)
    if "cancel" in low:
        parts.append(CANCEL)
    if not parts:
        raise TerminalError("no_data_for_query")
    return "\n".join(parts)


def generate(question, seed, context):
    """One model call: answer the ticket from the given context (or error text)."""
    msgs = [
        {"role": "system", "content":
            "You are a support assistant. Answer using ONLY the context given. "
            "If the context says the customer id is missing, reply that you need "
            "the customer id and cannot answer. Never invent data."},
        {"role": "user", "content": question},
        {"role": "user", "content": f"Context:\n{context}"},
    ]
    out, it, ot = ollama_chat(msgs, seed)
    return out.get("message", {}).get("content") or "", it, ot


def re_extract_id(original_question, seed):
    """One model call: recover the customer id the extractor dropped."""
    msgs = [
        {"role": "system", "content":
            "Extract the customer or order id (like INV-1001, ORD-2002, C-42) "
            "from the message. Return ONLY the id, nothing else."},
        {"role": "user", "content": original_question},
    ]
    out, it, ot = ollama_chat(msgs, seed)
    txt = (out.get("message", {}).get("content") or "").strip()
    m = re.search(r"(INV-\d+|ORD-\d+|C-\d+)", txt)
    return (m.group(1) if m else txt), it, ot


def answer_with_context(question, context):
    """Deterministic: build the context string for generate()."""
    if context is None:
        return "ERROR: missing customer id — cannot look up the order."
    return context


# ---- the four arms ----------------------------------------------------------

def arm_none(question, seed, transient_armed=False, terminal_armed=False):
    """No retry. First lookup error ends the run."""
    calls = itok = otok = 0
    try:
        ctx = lookup(question, transient_armed=transient_armed, terminal_armed=terminal_armed, attempt=1)
    except TransientError:
        return {"answer": "(timeout — no answer)", "calls": 0, "itok": 0, "otok": 0}
    except TerminalError:
        # generate once from the error context (the model says it needs the id)
        ans, it, ot = generate(question, seed, "ERROR: missing customer id")
        return {"answer": ans, "calls": 1, "itok": it, "otok": ot}
    ans, it, ot = generate(question, seed, ctx)
    return {"answer": ans, "calls": 1, "itok": it, "otok": ot}


def arm_fixed(question, seed, transient_armed=False, terminal_armed=False, max_retries=2):
    """Blind re-send of the same call, up to max_retries."""
    itok = otok = 0
    calls = 0
    for attempt in range(1, 1 + max_retries + 1):
        try:
            ctx = lookup(question, transient_armed=transient_armed, terminal_armed=terminal_armed, attempt=attempt)
        except TransientError:
            continue  # retry the same call
        except TerminalError:
            # terminal: generate from the error context (wrong), then retry
            ans, it, ot = generate(question, seed, "ERROR: missing customer id")
            itok += it; otok += ot; calls += 1
            continue
        ans, it, ot = generate(question, seed, ctx)
        itok += it; otok += ot; calls += 1
        return {"answer": ans, "calls": calls, "itok": itok, "otok": otok}
    return {"answer": "(gave up after retries)", "calls": calls, "itok": itok, "otok": otok}


def arm_backoff(question, seed, transient_armed=False, terminal_armed=False, max_retries=2):
    """Exponential backoff + jitter, up to max_retries."""
    itok = otok = 0
    calls = 0
    for attempt in range(1, 1 + max_retries + 1):
        try:
            ctx = lookup(question, transient_armed=transient_armed, terminal_armed=terminal_armed, attempt=attempt)
        except TransientError:
            time.sleep(0.5 * (2 ** attempt))  # backoff
            continue
        except TerminalError:
            ans, it, ot = generate(question, seed, "ERROR: missing customer id")
            itok += it; otok += ot; calls += 1
            time.sleep(0.5 * (2 ** attempt))
            continue
        ans, it, ot = generate(question, seed, ctx)
        itok += it; otok += ot; calls += 1
        return {"answer": ans, "calls": calls, "itok": itok, "otok": otok}
    return {"answer": "(gave up after retries)", "calls": calls, "itok": itok, "otok": otok}


def arm_classify(question, seed, original_question, transient_armed=False, terminal_armed=False, max_retries=2):
    """Classify the error: transient -> retry same call; terminal -> re-extract id, then retry."""
    itok = otok = 0
    calls = 0
    for attempt in range(1, 1 + max_retries + 1):
        try:
            ctx = lookup(question, transient_armed=transient_armed, terminal_armed=terminal_armed, attempt=attempt)
        except TransientError:
            time.sleep(0.5 * (2 ** attempt))
            continue
        except TerminalError:
            # terminal: correct the input via a model re-extraction
            cid, it, ot = re_extract_id(original_question, seed)
            itok += it; otok += ot; calls += 1
            if cid and cid in CONTEXT:
                ctx = CONTEXT[cid]
                if "refund" in original_question.lower():
                    ctx += "\n" + REFUND
                if "cancel" in original_question.lower():
                    ctx += "\n" + CANCEL
                ans, it, ot = generate(original_question, seed, ctx)
                itok += it; otok += ot; calls += 1
                return {"answer": ans, "calls": calls, "itok": itok, "otok": otok}
            # re-extraction failed -> one more attempt
            continue
        ans, it, ot = generate(question, seed, ctx)
        itok += it; otok += ot; calls += 1
        return {"answer": ans, "calls": calls, "itok": itok, "otok": otok}
    return {"answer": "(gave up after retries)", "calls": calls, "itok": itok, "otok": otok}


# ---- grading ----------------------------------------------------------------

YES_WORDS = ("yes", "eligible", "can get", "you can", "still within", "within the 30")
NO_WORDS = ("no", "cannot", "not eligible", "no longer", "outside the", "past the 30")


def grade(answer, q):
    low = (answer or "").lower()
    missing = [f for f in q.get("required", []) if f.lower() not in low]
    facts_ok = not missing
    verdict = q.get("verdict")
    verdict_ok = True
    if verdict == "yes":
        verdict_ok = any(k in low for k in YES_WORDS)
    elif verdict == "no":
        verdict_ok = any(k in low for k in NO_WORDS)
    if not facts_ok:
        return "wrong"
    if not verdict_ok:
        return "facts_only"
    return "success"


def load_dataset(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--dataset", default=os.path.join(HERE, "questions.json"))
    args = ap.parse_args()
    seeds = 1 if args.quick else args.seeds

    ds = load_dataset(args.dataset)
    questions = ds["questions"]
    with open(args.dataset, "rb") as f:
        dh = hashlib.sha256(f.read()).hexdigest()[:16]

    print("=" * 72)
    print("Error handling & retries — 4-arm fault-injection benchmark")
    print(f"model: {MODEL} | dataset SHA256: {dh}")
    print(f"questions: {len(questions)} | seeds: {seeds}")
    print("=" * 72)

    # warmup
    try:
        ollama_chat([{"role": "user", "content": "ping"}], seed=1)
    except Exception as e:
        print("Ollama unreachable:", e)
        return

    arms = ("none", "fixed", "backoff", "classify")
    ftypes = ("transient", "terminal")
    per_run = []
    runs_dir = os.path.join(HERE, "runs_errors")
    os.makedirs(runs_dir, exist_ok=True)

    for seed in range(1, seeds + 1):
        for q in questions:
            orig = q["question"]
            for ftype in ftypes:
                # inject the fault via an explicit flag, never by mutating the input
                if ftype == "terminal":
                    if not ID_RE.search(orig):
                        continue  # policy questions have no id; the terminal fault is N/A
                    question = orig  # keep the id; the fault is injected via the flag
                    transient_armed = False
                    terminal_armed = True
                else:
                    question = orig
                    transient_armed = True  # first lookup times out
                    terminal_armed = False
                for arm in arms:
                    t0 = time.time()
                    if arm == "none":
                        run = arm_none(question, seed, transient_armed=transient_armed, terminal_armed=terminal_armed)
                    elif arm == "fixed":
                        run = arm_fixed(question, seed, transient_armed=transient_armed, terminal_armed=terminal_armed)
                    elif arm == "backoff":
                        run = arm_backoff(question, seed, transient_armed=transient_armed, terminal_armed=terminal_armed)
                    else:
                        run = arm_classify(question, seed, orig, transient_armed=transient_armed, terminal_armed=terminal_armed)
                    outcome = grade(run["answer"], q)
                    rec = outcome == "success"
                    run.update({"seed": seed, "question_id": q["id"], "arm": arm,
                                "failure_type": ftype, "question": q["question"],
                                "outcome": outcome, "recovered": rec,
                                "wall_sec": round(time.time() - t0, 2)})
                    per_run.append(run)
                    fn = os.path.join(runs_dir, f"{arm}_{ftype}_{q['id']}_seed{seed}.json")
                    with open(fn, "w", encoding="utf-8") as f:
                        json.dump(run, f, indent=2, ensure_ascii=False)
                    tag = {"success": "OK", "facts_only": "F/O", "wrong": "BAD"}[outcome]
                    print(f"  [{tag}] s{seed} {arm:8s} {ftype:9s} {q['id']}: "
                          f"rec={int(rec)} calls={run['calls']} tok={run['itok'] + run['otok']}")

    # ---- summary ----
    summary = {}
    for arm in arms:
        for ftype in ftypes:
            rows = [r for r in per_run if r["arm"] == arm and r["failure_type"] == ftype]
            n = len(rows)
            rec = sum(1 for r in rows if r["recovered"])
            toks = [r["itok"] + r["otok"] for r in rows]
            calls = [r["calls"] for r in rows]
            summary[f"{arm}_{ftype}"] = {
                "runs": n,
                "recovered": rec,
                "recovery_rate_pct": round(100 * rec / n, 1) if n else 0,
                "avg_tokens": round(statistics.mean(toks), 1) if toks else 0,
                "avg_model_calls": round(statistics.mean(calls), 2) if calls else 0,
            }

    out_path = os.path.join(HERE, "results_error_handling.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"model": MODEL, "seeds": seeds, "dataset_sha256_16": dh,
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "summary": summary}, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 76)
    print("RESULTS — recovery rate and token cost per arm per failure type")
    print("=" * 76)
    print(f"{'arm':9s} {'failure':9s} {'runs':>4s} {'recover':>7s} {'rec%':>6s} {'avg_tok':>8s} {'avg_calls':>9s}")
    for arm in arms:
        for ftype in ftypes:
            s = summary[f"{arm}_{ftype}"]
            print(f"{arm:9s} {ftype:9s} {s['runs']:>4d} {s['recovered']:>7d} "
                  f"{s['recovery_rate_pct']:>6.1f} {s['avg_tokens']:>8.1f} {s['avg_model_calls']:>9.2f}")
    print("\nSaved: results_error_handling.json")


if __name__ == "__main__":
    main()
