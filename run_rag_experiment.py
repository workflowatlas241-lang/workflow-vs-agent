#!/usr/bin/env python3
"""
RAG workflow automation — 3-arm benchmark (local, free).

Three retrieval arms answer the SAME frozen support tickets using a REAL
vector-search corpus (chunked knowledge base, embedded with nomic-embed-text,
retrieved by cosine similarity):

  N  no-rag      : the model answers with NO retrieval (relies on training data).
  S  standard    : fixed pipeline — embed query -> top-k vector search -> generate.
  A  agentic     : the model gets a search tool and decides WHEN/WHAT to retrieve
                   (it can skip search or run it several times).

Same 12 tickets and same generation model (qwen2.5-coder:7b) as the other
experiments in this repo, so the numbers are comparable.

Usage:
  python run_rag_experiment.py --seeds 3
  python run_rag_experiment.py --quick          # 1 seed, fast sanity check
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
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# The knowledge base: a realistic support corpus, chunked per topic.
# ---------------------------------------------------------------------------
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

GOLD_CHUNKS = {
    "Q1": ["order_INV-1001", "refund_policy"],
    "Q2": ["order_INV-1002", "refund_policy"],
    "Q3": ["order_ORD-2002"],
    "Q4": ["order_ORD-2003"],
    "Q5": ["cancellation_policy"],
    "Q6": ["refund_policy"],
    "Q7": ["refund_policy"],
    "Q8": ["order_ORD-2002"],
    "Q9": ["payments_C-42"],
    "Q10": ["payments_C-42"],
    "Q11": ["payments_C-42"],
    "Q12": ["payments_C-42"],
}


def load_dataset(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def dataset_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()[:16]


def ollama_chat(model, messages, tools=None, fmt=None, seed=1):
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {"seed": seed, "temperature": 0.0, "num_predict": 512},
    }
    if tools:
        payload["tools"] = tools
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
            raise SystemExit(f"\nModel '{model}' is NOT pulled. Fix: ollama pull {model}\n")
        raise SystemExit(f"\nOllama returned HTTP {e.code} {e.reason}.\n")
    except urllib.error.URLError as e:
        raise SystemExit(f"\nCould not reach Ollama at {OLLAMA}. Run: ollama serve\n{e}\n")
    return out, (time.time() - t0)


def embed_texts(texts):
    payload = {"model": EMBED_MODEL, "input": texts}
    req = urllib.request.Request(
        OLLAMA + "/api/embed",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.loads(r.read())
    return out.get("embeddings", [])


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = (sum(x * x for x in a)) ** 0.5
    nb = (sum(y * y for y in b)) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


# precomputed at startup
CHUNK_VECS = []
EMBED_CACHE = {}


def get_embedding(text):
    if text not in EMBED_CACHE:
        EMBED_CACHE[text] = embed_texts([text])[0]
    return EMBED_CACHE[text]


def retrieve(query, top_k=TOP_K):
    qv = get_embedding(query)
    scored = [(cosine(qv, CHUNK_VECS[i]), CHUNKS[i]) for i in range(len(CHUNKS))]
    scored.sort(key=lambda x: -x[0])
    return [{"id": c["id"], "text": c["text"], "score": round(s, 4)} for s, c in scored[:top_k]]


def format_context(hits):
    return "\n".join(f"[{h['id']} -> {h['text']}]" for h in hits)


def parse_tool_calls_from_text(content):
    c = (content or "").strip()
    if not (c.startswith("{") and c.endswith("}")):
        return None
    try:
        obj = json.loads(c)
    except json.JSONDecodeError:
        return None
    if isinstance(obj, dict) and "name" in obj and "arguments" in obj:
        return [{"function": {"name": obj["name"], "arguments": obj["arguments"]}}]
    return None


SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search",
        "description": "Search the support knowledge base for relevant passages. Returns the top matching passages with their sources.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}


def run_no_rag(model, question, seed):
    msgs = [
        {"role": "system", "content": "You are a support assistant. Answer the customer. You have NO access to any store data, so answer from what you know."},
        {"role": "user", "content": question},
    ]
    out, lat = ollama_chat(model, msgs, seed=seed)
    answer = out.get("message", {}).get("content") or ""
    return {
        "answer": answer,
        "model_calls": 1,
        "input_tokens": out.get("prompt_eval_count", 0),
        "output_tokens": out.get("eval_count", 0),
        "latency_sec": lat,
        "retrieved": [],
        "transcript": msgs + [{"role": "assistant", "content": answer}],
    }


def run_standard(model, question, seed):
    hits = retrieve(question)
    context = format_context(hits)
    msgs = [
        {"role": "system", "content": "You are a support assistant. Answer the customer using ONLY the retrieved passages below. If the passages do not contain the answer, say so."},
        {"role": "user", "content": question},
        {"role": "user", "content": f"Retrieved passages:\n{context}"},
    ]
    out, lat = ollama_chat(model, msgs, seed=seed)
    answer = out.get("message", {}).get("content") or ""
    return {
        "answer": answer,
        "model_calls": 1,
        "input_tokens": out.get("prompt_eval_count", 0),
        "output_tokens": out.get("eval_count", 0),
        "latency_sec": lat,
        "retrieved": [h["id"] for h in hits],
        "transcript": msgs + [{"role": "assistant", "content": answer}],
    }


def run_agentic(model, question, seed, max_steps=4):
    msgs = [
        {"role": "system", "content": "You are a support assistant. You can call a search tool to look up store policies, orders, and payments. Decide for yourself whether you need to search, and search as many times as needed. Answer the customer. Never invent data."},
        {"role": "user", "content": question},
    ]
    calls = 0
    input_tokens = 0
    output_tokens = 0
    latency = 0.0
    searches = []
    for _ in range(max_steps):
        out, lat = ollama_chat(model, msgs, tools=[SEARCH_TOOL], seed=seed)
        calls += 1
        input_tokens += out.get("prompt_eval_count", 0)
        output_tokens += out.get("eval_count", 0)
        latency += lat
        msg = out.get("message", {})
        tcs = msg.get("tool_calls") or []
        if not tcs:
            parsed = parse_tool_calls_from_text(msg.get("content") or "")
            if parsed:
                tcs = parsed
                msg["content"] = ""
            else:
                answer = msg.get("content", "") or ""
                return {
                    "answer": answer,
                    "model_calls": calls,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "latency_sec": latency,
                    "retrieved": searches,
                    "transcript": msgs + [{"role": "assistant", "content": answer}],
                }
        msgs.append({"role": "assistant", "content": msg.get("content", ""), "tool_calls": tcs})
        for tc in tcs:
            fn = tc.get("function", {})
            name = fn.get("name", "")
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            if name == "search":
                hits = retrieve(args.get("query", question))
                searches.extend(h["id"] for h in hits)
                result = format_context(hits)
            else:
                result = json.dumps({"error": f"unknown tool {name}"})
            msgs.append({"role": "tool", "content": result})
    return {
        "answer": "(no final answer — hit step limit)",
        "model_calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "latency_sec": latency,
        "retrieved": searches,
        "transcript": msgs,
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
    print("Embedded.")

    print("=" * 72)
    print("RAG workflow automation — 3-arm benchmark")
    print(f"generate: {GENERATE_MODEL} | embed: {EMBED_MODEL} | top_k: {TOP_K}")
    print(f"dataset SHA256 (first 16): {dh}")
    print(f"questions: {len(questions)} | seeds: {seeds}")
    print("=" * 72)

    try:
        _, _ = ollama_chat(GENERATE_MODEL, [{"role": "user", "content": "ping"}], seed=1)
    except SystemExit as e:
        print(e)
        return

    per_run = []
    runs_dir = os.path.join(HERE, "runs_rag")
    os.makedirs(runs_dir, exist_ok=True)
    for seed in range(1, seeds + 1):
        for q in questions:
            for arm in ("no-rag", "standard", "agentic"):
                t0 = time.time()
                if arm == "no-rag":
                    run = run_no_rag(GENERATE_MODEL, q["question"], seed)
                elif arm == "standard":
                    run = run_standard(GENERATE_MODEL, q["question"], seed)
                else:
                    run = run_agentic(GENERATE_MODEL, q["question"], seed)
                run["seed"] = seed
                run["question_id"] = q["id"]
                run["arm"] = arm
                run["question"] = q["question"]
                run["outcome"], missing = grade(run.get("answer", ""), q)
                if missing:
                    run["missing_facts"] = missing
                # retrieval hit: did the arm surface at least one gold chunk?
                gold = set(GOLD_CHUNKS.get(q["id"], []))
                run["retrieval_hit"] = bool(gold & set(run.get("retrieved", [])))
                run["wall_sec"] = round(time.time() - t0, 2)
                per_run.append(run)
                fn = os.path.join(runs_dir, f"{arm}_{q['id']}_seed{seed}.json")
                with open(fn, "w", encoding="utf-8") as f:
                    json.dump(run, f, indent=2, ensure_ascii=False)
                tag = {"success": "OK ", "facts_only": "F/O", "wrong": "BAD"}[run["outcome"]]
                print(f"  [{tag}] seed{seed} {arm:9s} {q['id']}: hit={int(run['retrieval_hit'])} {q['question'][:40]}")

    summary = {}
    for arm in ("no-rag", "standard", "agentic"):
        rows = [r for r in per_run if r["arm"] == arm]
        outcomes = {"success": 0, "facts_only": 0, "wrong": 0}
        for r in rows:
            outcomes[r["outcome"]] += 1
        total = len(rows)
        calls = [r["model_calls"] for r in rows]
        itoks = [r["input_tokens"] for r in rows]
        otoks = [r["output_tokens"] for r in rows]
        lats = [r["latency_sec"] for r in rows]
        hits = sum(1 for r in rows if r["retrieval_hit"])
        summary[arm] = {
            "runs": total,
            "success": outcomes["success"],
            "facts_only": outcomes["facts_only"],
            "wrong": outcomes["wrong"],
            "correct_answer_rate_pct": pct(outcomes["success"], total),
            "facts_retrieved_rate_pct": pct(outcomes["success"] + outcomes["facts_only"], total),
            "retrieval_hit_rate_pct": pct(hits, total),
            "avg_model_calls": round(statistics.mean(calls), 2) if calls else 0,
            "avg_input_tokens": round(statistics.mean(itoks), 1) if itoks else 0,
            "avg_output_tokens": round(statistics.mean(otoks), 1) if otoks else 0,
            "median_latency_sec": round(statistics.median(lats), 2) if lats else 0,
        }

    out_path = os.path.join(HERE, "results_rag.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"generate_model": GENERATE_MODEL, "embed_model": EMBED_MODEL,
                   "top_k": TOP_K, "seeds": seeds, "dataset_sha256_16": dh,
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "corpus": CHUNKS, "summary": summary}, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 76)
    print("RESULTS (real numbers from local Ollama + local vector search)")
    print("=" * 76)
    hdr = f"{'arm':9s} {'runs':>4s} {'success':>7s} {'wrong':>5s} {'correct%':>8s} {'retr_hit%':>9s} {'calls':>5s} {'in_tok':>7s} {'med_lat':>7s}"
    print(hdr)
    for arm in ("no-rag", "standard", "agentic"):
        s = summary[arm]
        print(f"{arm:9s} {s['runs']:>4d} {s['success']:>7d} {s['wrong']:>5d} {s['correct_answer_rate_pct']:>8.1f} {s['retrieval_hit_rate_pct']:>9.1f} {s['avg_model_calls']:>5.2f} {s['avg_input_tokens']:>7.1f} {s['median_latency_sec']:>7.2f}")
    print("\nSaved: results_rag.json")


if __name__ == "__main__":
    main()
