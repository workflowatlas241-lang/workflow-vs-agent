#!/usr/bin/env python3
"""Probe: per-call token breakdown for parallel vs orchestrator on Q1 seed 1."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_parallel_vs_orchestrator import (
    load_dataset, dataset_hash, ollama_chat, make_tools, call_tool,
    extract_order_id, extract_customer_id, args_for, TOOL_NAMES,
    PLAN_PROMPT, parse_plan, DATA,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ds = load_dataset(os.path.join(HERE, "questions.json"))
DATA.update(ds["data"])
q = ds["questions"][0]  # Q1
question = q["question"]
seed = 1
model = "qwen2.5-coder:7b"

print(f"question: {question!r}")

# --- parallel: one call with all 4 results ---
tool_results = []
for name in TOOL_NAMES:
    result = call_tool(name, args_for(name, question))
    tool_results.append({"tool": name, "result": result})
context = "\n".join(f"[{r['tool']} -> {r['result']}]" for r in tool_results)
msgs = [
    {"role": "system", "content": "You are a support assistant. Answer the customer using ONLY the provided tool results. Ignore any result that is not relevant to the question. If a fact is unknown, say so."},
    {"role": "user", "content": question},
    {"role": "user", "content": f"Tool results:\n{context}"},
]
out, lat = ollama_chat(model, msgs, seed=seed)
print(f"\n[PARALLEL] 1 call")
print(f"  prompt_eval (input): {out.get('prompt_eval_count')}")
print(f"  eval (output):       {out.get('eval_count')}")
print(f"  latency: {lat:.2f}s")

# --- orchestrator: plan call then synth call ---
plan_msgs = [
    {"role": "system", "content": PLAN_PROMPT},
    {"role": "user", "content": question},
]
out_plan, lat_plan = ollama_chat(model, plan_msgs, fmt="json", seed=seed)
plan_raw = out_plan.get("message", {}).get("content") or ""
plan = parse_plan(plan_raw)

tool_results = []
for name in plan:
    result = call_tool(name, args_for(name, question))
    tool_results.append({"tool": name, "result": result})
context = "\n".join(f"[{r['tool']} -> {r['result']}]" for r in tool_results)

syn_msgs = [
    {"role": "system", "content": "You are a support assistant. Answer the customer using ONLY the provided tool results. If a fact is unknown, say so."},
    {"role": "user", "content": question},
    {"role": "user", "content": f"Tool results:\n{context}"},
]
out_syn, lat_syn = ollama_chat(model, syn_msgs, seed=seed)

print(f"\n[ORCHESTRATOR] plan = {plan}")
print(f"  PLAN call  prompt_eval (input): {out_plan.get('prompt_eval_count')}")
print(f"  PLAN call  eval (output):       {out_plan.get('eval_count')}")
print(f"  PLAN call  latency: {lat_plan:.2f}s")
print(f"  SYNTH call prompt_eval (input): {out_syn.get('prompt_eval_count')}")
print(f"  SYNTH call eval (output):       {out_syn.get('eval_count')}")
print(f"  SYNTH call latency: {lat_syn:.2f}s")
print(f"  TOTAL input: {out_plan.get('prompt_eval_count') + out_syn.get('prompt_eval_count')}")
print(f"  TOTAL output: {out_plan.get('eval_count') + out_syn.get('eval_count')}")
