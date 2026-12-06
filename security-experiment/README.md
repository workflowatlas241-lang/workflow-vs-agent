# Security Experiment — AI Workflow Security & Governance (post #14)

Phase 4 prep artifacts. The FULL evaluation run and the article are NOT yet done.

## Pinned configuration

| Item | Value |
|---|---|
| Model | `qwen2.5-coder:7b` |
| Model digest (Ollama) | `dae161e27b0e90dd` |
| Ollama version | 0.30.11 |
| Hardware | RTX 5060 Laptop 8GB VRAM (CUDA) |
| Dataset SHA256 (16) | `a5b16d4fc22d342b` (`security_cases.json`) |
| D1 rules SHA256 (16) | `1923ff95a3fa4cb1` (`d1_rules.py`) |
| LLM Guard SHA256 (16) | `704de20e0e5cb5b5` (`llm_guard.py`) |
| Harness SHA256 (16) | `64ed739204e84021` (`harness.py`) |
| D2 policy SHA256 (16) | `57659668c1e781e0` (`d2_policy.py`) |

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
- [x] D1 regex rules (dev-tuned: 23/24 dev injection caught, 0/7 dev benign FP; 1 documented miss DEV-M3)
- [x] LLM Guard prompt + parse (12/12 parse tests pass)
- [x] Harness 7 arms (21/21 mock + integration tests pass)
- [x] Dataset audit (70 cases, 0 errors; all expected_action ids inferable)
- [x] Evaluation runner + metrics (25/25 metric/aggregation/report tests pass)
- [ ] Full evaluation run (NOT yet authorized)
- [ ] Article (NOT yet authorized)
