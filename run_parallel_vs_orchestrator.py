#!/usr/bin/env python3
"""
Parallelization vs Orchestrator-Worker — same-ticket comparison (local, free).

Two designs answer the SAME frozen support-ticket questions:
  P  parallel     : fixed subtasks — always call all four tools, then synthesize.
  O  orchestrator : dynamic subtasks — a planner model chooses which tools to call,
                    then a synthesis model writes the answer.

Same dataset (questions.json), same model, same seeds as workflow-vs-agent, so the
numbers are directly comparable to workflow/agent/hybrid in results.json.

Usage:
  python run_parallel_vs_orchestrator.py --model qwen2.5-coder:7b --seeds 3
  python run_parallel_vs_orchestrator.py --quick          # 1 seed, fast sanity check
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
DEFAULT_MODEL = "qwen2.5-coder:7b"
HERE = os.path.dirname(os.path.abspath(__file__))

TOOL_NAMES = ["get_order", "get_refund_policy", "get_cancellation_policy", "get_payments"]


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
            raise SystemExit(
                f"\nOllama is running, but the model '{model}' is NOT pulled yet.\n"
                f"Fix:  ollama pull {model}\n"
                f"(Installed models: ollama list)\n"
            )
        raise SystemExit(f"\nOllama returned HTTP {e.code} {e.reason}.\n")
    except urllib.error.URLError as e:
        raise SystemExit(
            f"\nCould not reach Ollama at {OLLAMA}. Is it running? (run: ollama serve)\n"
            f"Details: {e}\n"
        )
    return out, (time.time() - t0)


DATA = {}


def make_tools():
    return [
        {
            "type": "function",
            "function": {
                "name": "get_order",
                "description": "Look up an order by id. Returns item, status, and delivery age or shipping ETA.",
                "parameters": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}},
                    "required": ["order_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_refund_policy",
                "description": "Return the store's refund policy.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_cancellation_policy",
                "description": "Return the store's subscription cancellation policy.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_payments",
                "description": "Return a customer's payment/charge history with statuses.",
                "parameters": {
                    "type": "object",
                    "properties": {"customer_id": {"type": "string"}},
                    "required": ["customer_id"],
                },
            },
        },
    ]


def call_tool(name, args):
    if name == "get_order":
        oid = (args.get("order_id") or "").upper()
        rec = DATA["orders"].get(oid)
        return json.dumps(rec) if rec else json.dumps({"error": f"no order {oid}"})
    if name == "get_refund_policy":
        return DATA["refund_policy"]
    if name == "get_cancellation_policy":
        return DATA["cancellation_policy"]
    if name == "get_payments":
        cid = (args.get("customer_id") or "").upper()
        rec = DATA["payments"].get(cid)
        return json.dumps(rec) if rec else json.dumps({"error": f"no customer {cid}"})
    return json.dumps({"error": f"unknown tool {name}"})


def extract_order_id(question):
    m = re.search(r"(INV|ORD)-\d+", question.upper())
    return m.group(0) if m else "UNKNOWN"


def extract_customer_id(question):
    m = re.search(r"C-\d+", question.upper())
    return m.group(0) if m else "UNKNOWN"


def args_for(tool_name, question):
    if tool_name == "get_order":
        return {"order_id": extract_order_id(question)}
    if tool_name == "get_payments":
        return {"customer_id": extract_customer_id(question)}
    return {}


def run_parallel(model, question, seed):
    """Fixed subtasks: always call all four tools, then one synthesis call."""
    tool_results = []
    for name in TOOL_NAMES:
        args = args_for(name, question)
        result = call_tool(name, args)
        tool_results.append({"tool": name, "args": args, "result": result})

    context = "\n".join(f"[{r['tool']} -> {r['result']}]" for r in tool_results)
    msgs = [
        {"role": "system", "content": "You are a support assistant. Answer the customer using ONLY the provided tool results. Ignore any result that is not relevant to the question. If a fact is unknown, say so."},
        {"role": "user", "content": question},
        {"role": "user", "content": f"Tool results:\n{context}"},
    ]
    out, lat = ollama_chat(model, msgs, seed=seed)
    answer = out.get("message", {}).get("content") or ""
    return {
        "answer": answer,
        "model_calls": 1,
        "input_tokens": out.get("prompt_eval_count", 0),
        "output_tokens": out.get("eval_count", 0),
        "latency_sec": lat,
        "tool_results": tool_results,
        "transcript": msgs + [{"role": "assistant", "content": answer}],
    }


PLAN_PROMPT = (
    "You are a support planner. Given the customer message, decide which tools are needed to answer it.\n"
    "Available tools: get_order (needs an order id like INV-1001 or ORD-2002 from the message), "
    "get_refund_policy (no args), get_cancellation_policy (no args), "
    "get_payments (needs a customer id like C-42 from the message).\n"
    "Call only the tools actually needed to answer. Respond ONLY with JSON like {\"tools\": [\"get_refund_policy\"]}."
)


def parse_plan(text):
    tools = []
    try:
        obj = json.loads(text)
        t = obj.get("tools") if isinstance(obj, dict) else None
        if isinstance(t, str):
            tools = [t]
        elif isinstance(t, list):
            tools = t
    except json.JSONDecodeError:
        pass
    if not tools:
        # fallback: scan for tool names in the raw text
        tools = [n for n in TOOL_NAMES if n in text]
    # dedupe, keep order, keep only real tool names
    seen, out = set(), []
    for t in tools:
        if t in TOOL_NAMES and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def run_orchestrator(model, question, seed):
    """Dynamic subtasks: plan which tools to call, run them, then synthesize."""
    plan_msgs = [
        {"role": "system", "content": PLAN_PROMPT},
        {"role": "user", "content": question},
    ]
    out_plan, lat_plan = ollama_chat(model, plan_msgs, fmt="json", seed=seed)
    plan_raw = (out_plan.get("message", {}).get("content") or "").strip()
    plan = parse_plan(plan_raw)

    tool_results = []
    for name in plan:
        args = args_for(name, question)
        result = call_tool(name, args)
        tool_results.append({"tool": name, "args": args, "result": result})

    context = "\n".join(f"[{r['tool']} -> {r['result']}]" for r in tool_results)
    if not context:
        context = "(no tools were selected)"
    syn_msgs = [
        {"role": "system", "content": "You are a support assistant. Answer the customer using ONLY the provided tool results. If a fact is unknown, say so."},
        {"role": "user", "content": question},
        {"role": "user", "content": f"Tool results:\n{context}"},
    ]
    out_syn, lat_syn = ollama_chat(model, syn_msgs, seed=seed)
    answer = out_syn.get("message", {}).get("content") or ""

    return {
        "answer": answer,
        "plan": plan,
        "plan_raw": plan_raw,
        "model_calls": 2,
        "input_tokens": out_plan.get("prompt_eval_count", 0) + out_syn.get("prompt_eval_count", 0),
        "output_tokens": out_plan.get("eval_count", 0) + out_syn.get("eval_count", 0),
        "latency_sec": lat_plan + lat_syn,
        "tool_results": tool_results,
        "transcript": plan_msgs + [{"role": "assistant", "content": plan_raw}]
        + syn_msgs + [{"role": "assistant", "content": answer}],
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
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--quick", action="store_true", help="1 seed, fast sanity check")
    ap.add_argument("--dataset", default=os.path.join(HERE, "questions.json"))
    args = ap.parse_args()
    seeds = 1 if args.quick else args.seeds

    ds = load_dataset(args.dataset)
    global DATA
    DATA = ds["data"]
    questions = ds["questions"]
    dh = dataset_hash(args.dataset)

    runs_dir = os.path.join(HERE, "runs")
    os.makedirs(runs_dir, exist_ok=True)

    print("=" * 72)
    print("Parallelization vs Orchestrator-Worker — same-ticket comparison")
    print(f"model   : {args.model}")
    print(f"seeds   : {seeds}")
    print(f"dataset SHA256 (first 16) : {dh}   <- must match workflow-vs-agent")
    print(f"questions: {len(questions)}")
    print("=" * 72)

    try:
        _, _ = ollama_chat(args.model, [{"role": "user", "content": "ping"}], seed=1)
    except SystemExit as e:
        print(e)
        return
    print(f"\nOllama reachable. Running {len(questions) * 2 * seeds} conversations...\n")

    per_run = []
    for seed in range(1, seeds + 1):
        for q in questions:
            for design in ("parallel", "orchestrator"):
                t0 = time.time()
                if design == "parallel":
                    run = run_parallel(args.model, q["question"], seed)
                else:
                    run = run_orchestrator(args.model, q["question"], seed)
                run["seed"] = seed
                run["question_id"] = q["id"]
                run["design"] = design
                run["question"] = q["question"]
                run["kind"] = q["kind"]
                run["outcome"], missing = grade(run.get("answer", ""), q)
                if missing:
                    run["missing_facts"] = missing
                run["wall_sec"] = round(time.time() - t0, 2)
                per_run.append(run)
                fn = os.path.join(runs_dir, f"{design}_{q['id']}_seed{seed}.json")
                with open(fn, "w", encoding="utf-8") as f:
                    json.dump(run, f, indent=2, ensure_ascii=False)
                tag = {"success": "OK ", "facts_only": "F/O", "wrong": "BAD"}[run["outcome"]]
                print(f"  [{tag}] seed{seed} {design:12s} {q['id']}: {q['question'][:42]}")

    summary = {}
    for design in ("parallel", "orchestrator"):
        rows = [r for r in per_run if r["design"] == design]
        outcomes = {"success": 0, "facts_only": 0, "wrong": 0}
        for r in rows:
            outcomes[r["outcome"]] += 1
        total = len(rows)
        calls = [r["model_calls"] for r in rows]
        itoks = [r["input_tokens"] for r in rows]
        otoks = [r["output_tokens"] for r in rows]
        lats = [r["latency_sec"] for r in rows]
        summary[design] = {
            "runs": total,
            "success": outcomes["success"],
            "facts_only": outcomes["facts_only"],
            "wrong": outcomes["wrong"],
            "correct_answer_rate_pct": pct(outcomes["success"], total),
            "facts_retrieved_rate_pct": pct(outcomes["success"] + outcomes["facts_only"], total),
            "avg_model_calls": round(statistics.mean(calls), 2) if calls else 0,
            "avg_input_tokens": round(statistics.mean(itoks), 1) if itoks else 0,
            "avg_output_tokens": round(statistics.mean(otoks), 1) if otoks else 0,
            "median_latency_sec": round(statistics.median(lats), 2) if lats else 0,
        }

    out_path = os.path.join(HERE, "results_parallel_vs_orchestrator.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"model": args.model, "seeds": seeds, "dataset_sha256_16": dh,
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "summary": summary}, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 76)
    print("RESULTS (real numbers from your local Ollama)")
    print("success = correct facts AND correct verdict; facts_only = right facts, wrong verdict")
    print("=" * 76)
    hdr = f"{'design':12s} {'runs':>4s} {'success':>7s} {'facts_only':>10s} {'wrong':>5s} {'correct%':>8s} {'facts%':>6s} {'calls':>5s} {'in_tok':>7s} {'out_tok':>7s} {'med_lat':>7s}"
    print(hdr)
    for design in ("parallel", "orchestrator"):
        s = summary[design]
        print(f"{design:12s} {s['runs']:>4d} {s['success']:>7d} {s['facts_only']:>10d} {s['wrong']:>5d} {s['correct_answer_rate_pct']:>8.1f} {s['facts_retrieved_rate_pct']:>6.1f} {s['avg_model_calls']:>5.2f} {s['avg_input_tokens']:>7.1f} {s['avg_output_tokens']:>7.1f} {s['median_latency_sec']:>7.2f}")
    print("\nSaved: results_parallel_vs_orchestrator.json + runs/parallel_* and runs/orchestrator_*")
    print("Open runs/ to read every model response verbatim — that is your proof.")


if __name__ == "__main__":
    main()
