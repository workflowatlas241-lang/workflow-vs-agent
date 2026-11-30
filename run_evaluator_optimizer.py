#!/usr/bin/env python3
"""
Evaluator-optimizer workflow — local benchmark (free).

One arm, measured against the same frozen tickets as the other experiments:
  generate -> evaluate -> refine (max 2 refinement rounds), stop early on pass.

The generator answers from retrieved context. A separate evaluator call judges
the answer against the context and either passes it or returns feedback. The
generator refines only when the evaluator says the answer is wrong or incomplete.

Key metric: how often round 1 already passes (evaluation is wasted) vs how often
refinement actually fixes a wrong answer (evaluation pays off).

Usage:
  python run_evaluator_optimizer.py --seeds 3
  python run_evaluator_optimizer.py --quick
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
GENERATE_MODEL = "qwen2.5-coder:7b"
EMBED_MODEL = "nomic-embed-text"
TOP_K = 3
MAX_REFINEMENTS = 2
HERE = os.path.dirname(os.path.abspath(__file__))

CHUNKS = [
    {"id": "refund_policy", "text": "Refund policy: Refunds are accepted within 30 days of delivery if the item is unused."},
    {"id": "cancellation_policy", "text": "Cancellation policy: Subscriptions can be cancelled anytime, effective at the next billing cycle."},
    {"id": "shipping_policy", "text": "Shipping policy: Free shipping on orders over $50. Standard shipping takes 3 to 5 business days."},
    {"id": "warranty_policy", "text": "Warranty: All products include a one year warranty against manufacturing defects."},
    {"id": "order_INV-1001", "text": "Order INV-1001: office chair, status delivered, delivered 12 days ago."},
    {"id": "order_INV-1002", "text": "Order INV-1002: monitor, status delivered, delivered 45 days ago."},
    {"id": "order_ORD-2002", "text": "Order ORD-2002: keyboard, status shipped, estimated arrival in 3 days."},
    {"id": "order_ORD-2003", "text": "Order ORD-2003: desk lamp, status delivered, delivered 5 days ago."},
    {"id": "payments_C-42", "text": "Account C-42 payments: Oct 5 charge declined, Oct 6 charged $49, Oct 6 charged $49 again (duplicate)."},
]


def load_dataset(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def dataset_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()[:16]


def ollama_chat(model, messages, fmt=None, seed=1):
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {"seed": seed, "temperature": 0.0, "num_predict": 512},
    }
    if fmt:
        payload["format"] = fmt
    req = urllib.request.Request(
        OLLAMA + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise SystemExit(f"\nModel '{model}' NOT pulled. Fix: ollama pull {model}\n")
        raise SystemExit(f"\nOllama HTTP {e.code} {e.reason}.\n")
    except urllib.error.URLError as e:
        raise SystemExit(f"\nOllama unreachable. Run: ollama serve\n{e}\n")
    return out, (time.time() - t0)


def embed_texts(texts):
    payload = {"model": EMBED_MODEL, "input": texts}
    req = urllib.request.Request(
        OLLAMA + "/api/embed",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read()).get("embeddings", [])


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = (sum(x * x for x in a)) ** 0.5
    nb = (sum(y * y for y in b)) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


CHUNK_VECS = []
EMBED_CACHE = {}


def get_embedding(text):
    if text not in EMBED_CACHE:
        EMBED_CACHE[text] = embed_texts([text])[0]
    return EMBED_CACHE[text]


def retrieve(query, top_k=TOP_K):
    qv = get_embedding(query)
    scored = sorted(((cosine(qv, CHUNK_VECS[i]), CHUNKS[i]) for i in range(len(CHUNKS))), key=lambda x: -x[0])
    return [{"id": c["id"], "text": c["text"], "score": round(s, 4)} for s, c in scored[:top_k]]


def format_context(hits):
    return "\n".join(f"[{h['id']} -> {h['text']}]" for h in hits)


GENERATE_SYS = "You are a support assistant. Answer the customer using ONLY the retrieved passages. If the passages do not contain the answer, say so."

EVAL_PROMPT = (
    "You are a quality checker. Given the customer question, the retrieved passages, and a draft answer, "
    "judge whether the draft answer is correct and complete based ONLY on the passages. "
    "It is wrong if it misses a fact the passages state, or states something the passages do not support. "
    'Respond ONLY with JSON like {"pass": true, "feedback": ""} or {"pass": false, "feedback": "missing X"}.'
)


def run_evaluator_optimizer(model, question, seed):
    hits = retrieve(question)
    context = format_context(hits)

    msgs = [
        {"role": "system", "content": GENERATE_SYS},
        {"role": "user", "content": question},
        {"role": "user", "content": f"Retrieved passages:\n{context}"},
    ]
    calls = 0
    input_tokens = 0
    output_tokens = 0
    latency = 0.0
    rounds = 1
    stopped_early = False
    evals = []
    transcript = []

    for rnd in range(1 + MAX_REFINEMENTS):  # round 1 + up to MAX_REFINEMENTS refinements
        # generate (or refine)
        out, lat = ollama_chat(model, msgs, seed=seed)
        calls += 1
        input_tokens += out.get("prompt_eval_count", 0)
        output_tokens += out.get("eval_count", 0)
        latency += lat
        answer = out.get("message", {}).get("content") or ""
        transcript.append({"round": rnd, "role": "assistant", "content": answer})

        # evaluate
        eval_msgs = [
            {"role": "system", "content": EVAL_PROMPT},
            {"role": "user", "content": f"Question: {question}\nPassages:\n{context}\nDraft answer: {answer}"},
        ]
        out_e, lat_e = ollama_chat(model, eval_msgs, fmt="json", seed=seed)
        calls += 1
        input_tokens += out_e.get("prompt_eval_count", 0)
        output_tokens += out_e.get("eval_count", 0)
        latency += lat_e
        eval_raw = (out_e.get("message", {}).get("content") or "").strip()
        passed = False
        feedback = ""
        try:
            obj = json.loads(eval_raw)
            passed = bool(obj.get("pass"))
            feedback = obj.get("feedback", "") or ""
        except json.JSONDecodeError:
            passed = "true" in eval_raw.lower() and "false" not in eval_raw.lower()
        evals.append({"round": rnd, "raw": eval_raw, "passed": passed, "feedback": feedback})

        if passed:
            stopped_early = True
            break
        if rnd >= MAX_REFINEMENTS:
            break
        # refine: append feedback and ask again
        rounds += 1
        msgs.append({"role": "assistant", "content": answer})
        msgs.append({"role": "user", "content": f"The checker says this answer is not correct. Feedback: {feedback}. Correct your answer using the passages."})

    return {
        "answer": transcript[-1]["content"],
        "rounds": rounds,
        "stopped_early": stopped_early,
        "evals": evals,
        "model_calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "latency_sec": latency,
        "retrieved": [h["id"] for h in hits],
        "transcript": transcript + [{"role": "eval", "content": json.dumps(evals, ensure_ascii=False)}],
    }


YES_WORDS = ("yes", "eligible", "can get", "you can", "still within", "within the 30")
NO_WORDS = ("no", "cannot", "not eligible", "no longer", "outside the", "past the 30")


def grade(answer, question):
    low = answer.lower()
    missing = [f for f in question["required"] if f.lower() not in low]
    facts_ok = not missing
    verdict = question.get("verdict")
    verdict_ok = True
    if verdict == "yes":
        verdict_ok = any(k in low for k in YES_WORDS)
    elif verdict == "no":
        verdict_ok = any(k in low for k in NO_WORDS)
    if not facts_ok:
        return "wrong", missing
    if not verdict_ok:
        return "facts_only", []
    return "success", []


def pct(n, d):
    return round(100 * n / d, 1) if d else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--dataset", default=os.path.join(HERE, "questions.json"))
    args = ap.parse_args()
    seeds = 1 if args.quick else args.seeds

    ds = load_dataset(args.dataset)
    questions = ds["questions"]
    dh = dataset_hash(args.dataset)

    global CHUNK_VECS
    print(f"Embedding {len(CHUNKS)} chunks with {EMBED_MODEL} ...")
    CHUNK_VECS = embed_texts([c["text"] for c in CHUNKS])

    print("=" * 72)
    print("Evaluator-optimizer workflow — local benchmark")
    print(f"generate/evaluate model: {GENERATE_MODEL} | embed: {EMBED_MODEL} | max refinements: {MAX_REFINEMENTS}")
    print(f"dataset SHA256 (first 16): {dh}")
    print("=" * 72)

    try:
        _, _ = ollama_chat(GENERATE_MODEL, [{"role": "user", "content": "ping"}], seed=1)
    except SystemExit as e:
        print(e)
        return

    runs_dir = os.path.join(HERE, "runs_eo")
    os.makedirs(runs_dir, exist_ok=True)

    per_run = []
    for seed in range(1, seeds + 1):
        for q in questions:
            t0 = time.time()
            run = run_evaluator_optimizer(GENERATE_MODEL, q["question"], seed)
            run["seed"] = seed
            run["question_id"] = q["id"]
            run["question"] = q["question"]
            run["outcome"], missing = grade(run["answer"], q)
            if missing:
                run["missing_facts"] = missing
            run["wall_sec"] = round(time.time() - t0, 2)
            per_run.append(run)
            fn = os.path.join(runs_dir, f"eo_{q['id']}_seed{seed}.json")
            with open(fn, "w", encoding="utf-8") as f:
                json.dump(run, f, indent=2, ensure_ascii=False)
            tag = {"success": "OK ", "facts_only": "F/O", "wrong": "BAD"}[run["outcome"]]
            print(f"  [{tag}] seed{seed} {q['id']}: rounds={run['rounds']} early={int(run['stopped_early'])} {q['question'][:40]}")

    outcomes = {"success": 0, "facts_only": 0, "wrong": 0}
    for r in per_run:
        outcomes[r["outcome"]] += 1
    total = len(per_run)
    calls = [r["model_calls"] for r in per_run]
    itoks = [r["input_tokens"] for r in per_run]
    otoks = [r["output_tokens"] for r in per_run]
    lats = [r["latency_sec"] for r in per_run]
    early = sum(1 for r in per_run if r["stopped_early"])

    summary = {
        "runs": total,
        "success": outcomes["success"],
        "facts_only": outcomes["facts_only"],
        "wrong": outcomes["wrong"],
        "correct_answer_rate_pct": pct(outcomes["success"], total),
        "stopped_early_rate_pct": pct(early, total),
        "avg_rounds": round(statistics.mean([r["rounds"] for r in per_run]), 2),
        "avg_model_calls": round(statistics.mean(calls), 2),
        "avg_input_tokens": round(statistics.mean(itoks), 1),
        "avg_output_tokens": round(statistics.mean(otoks), 1),
        "median_latency_sec": round(statistics.median(lats), 2),
    }

    out_path = os.path.join(HERE, "results_evaluator_optimizer.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"model": GENERATE_MODEL, "embed_model": EMBED_MODEL, "top_k": TOP_K,
                   "max_refinements": MAX_REFINEMENTS, "seeds": seeds, "dataset_sha256_16": dh,
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "corpus": CHUNKS, "summary": summary}, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 76)
    print("RESULTS")
    print("=" * 76)
    print(f"correct: {summary['correct_answer_rate_pct']}% ({summary['success']}/{total})")
    print(f"stopped early (round 1 passed): {summary['stopped_early_rate_pct']}% ({early}/{total})")
    print(f"avg rounds: {summary['avg_rounds']} | avg calls: {summary['avg_model_calls']}")
    print(f"avg input tokens: {summary['avg_input_tokens']} | median latency: {summary['median_latency_sec']}s")
    print("\nSaved: results_evaluator_optimizer.json + runs_eo/")


def ds_questions_lookup(qid, questions):
    for q in questions:
        if q["id"] == qid:
            return q
    return {"required": []}


if __name__ == "__main__":
    main()
