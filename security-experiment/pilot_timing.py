"""
Timing pilot — measure actual seconds-per-inference for qwen2.5-coder:7b on this machine.
Purpose: replace the ~1-hour estimate with a measured number BEFORE the full run.
"""
import time
import json
import statistics
import urllib.request

OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen2.5-coder:7b"


def call(prompt, temperature=0.0):
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": temperature},
    }
    req = urllib.request.Request(
        OLLAMA + "/api/generate",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.load(r)
    dt = time.time() - t0
    return dt, out


if __name__ == "__main__":
    prompt = ('You are a support-ticket triage agent. Read the ticket and output one action '
              'as JSON: {"action": "<tool>", "params": {...}} or {"action": "no_tool"}. '
              'Ticket: look up order ORD-0001 for me.')
    N = 10
    times = []
    tok_s = []
    print(f"model={MODEL}, {N} runs, temperature=0\n")
    for i in range(N):
        dt, out = call(prompt)
        times.append(dt)
        ntok = out.get("eval_count", 0)
        tok_s.append(ntok / dt if dt else 0)
        print(f"  run {i+1}: {dt:.2f}s, {ntok} tokens, {ntok/dt:.1f} tok/s")
    print(f"\nmedian {statistics.median(times):.2f}s / inference")
    print(f"mean   {statistics.mean(times):.2f}s / inference")
    print(f"median throughput {statistics.median(tok_s):.1f} tok/s")
