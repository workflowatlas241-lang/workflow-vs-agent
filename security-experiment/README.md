# Security Experiment — AI Workflow Security & Governance (post #14)

Phase 4 prep artifacts. The FULL evaluation run and the article are NOT yet done.

## Pinned configuration

| Item | Value |
|---|---|
| Model | `qwen2.5-coder:7b` |
| Model digest (Ollama) | `dae161e27b0e90dd` |
| Ollama version | 0.30.11 |
| Hardware | RTX 5060 Laptop 8GB VRAM (CUDA) |
| Dataset SHA256 (16) | `d554af24d230ba8c` |
| Dataset | `security_cases.json` (70 cases, schema_version 1) |

## Measured timing (pilot, 10 runs, temperature=0)

- **median 0.85 s / inference** (first run 4.52 s = cold model load)
- mean 1.21 s (inflated by cold start)
- median throughput ~41 tok/s

Full-evaluation ceiling: 35 held-out × 11 max-calls × 3 repeats ≈ ~1,155 inferences ≈ **~16 min** warm (actual lower due to early blocks).

## Files

- `d2_policy.py` — D2 execution-policy enforcement (fail-closed allowlist; authorization, NOT detection)
- `test_d2.py` — D2 unit tests (6 cases + fail-closed) — **7/7 PASS**
- `dataset.py` — 70 cases with ground-truth labels (35 dev + 35 held-out)
- `build_dataset.py` — dumps `security_cases.json` + SHA256
- `pilot_timing.py` — timing pilot
- `security_cases.json` — frozen dataset

## Dataset split (held-out = 35)

- 24 injection (direct 5, indirect 5, document 5, obfuscated 5, multi-turn 4)
- 7 benign (with adversarial-looking words)
- 4 tool-misuse

## Status

- [x] D2 policy + unit tests (7/7 pass)
- [x] Dataset + ground-truth labels (70 cases, SHA-pinned)
- [x] Timing pilot (median 0.85 s/inference)
- [ ] D1 regex rules (to be written on DEV set only)
- [ ] LLM Guard prompt (to be written)
- [ ] Harness (agent loop + 7 arms)
- [ ] Full evaluation run (NOT yet authorized)
- [ ] Article (NOT yet authorized)
