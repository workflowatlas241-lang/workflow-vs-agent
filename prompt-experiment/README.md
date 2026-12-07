# Prompt Engineering Under Workflow Constraints — experiment

Measures six prompt variants (P0–P5, each adding one component) on a support-ticket
triage workflow, on a local model. Reproducible practical evaluation, NOT a novelty claim.

## Pins
- Model: qwen2.5-coder:7b (digest `dae161e27b0e90dd`), Ollama 0.30.11, temperature 0.
- Hardware: RTX 5060 Laptop 8GB VRAM (CUDA).
- Dataset: 30 held-out synthetic support tickets (24 well-formed + 6 ambiguous), `dataset.py`.
- Variants: P0 baseline → P5 over-specified, `prompts.py` (each adds one component).
- Runs: 30 cases × 6 variants × 3 repeats = 540 records, `raw_records.json`.
- Report: `report.json` (recomputed from raw records; no inference on recompute).

## Files
- `dataset.py` — 30 frozen cases + ground truth.
- `prompts.py` — the six prompt variants.
- `harness.py` — parse/validate/grade (pure).
- `run_eval.py` — runner + metrics (pure metric functions unit-tested).
- `test_metrics.py` — 29/29 unit checks.

## Metrics (per variant, 30 held-out)
- classification accuracy, id extraction accuracy, priority accuracy
- critical error rate (wrong category AND wrong priority)
- end-to-end success (all fields correct + valid JSON)
- invalid JSON rate
- ambiguity recall (6) + false-alarm rate (24)
- token consumption (input + output)

## Reproducibility
Raw model outputs are retained in `raw_records.json` (this run keeps them, unlike the
security run). Recompute the report without inference: see `run_eval.compute_variant_metrics`
and the aggregation in `run_eval.run_full`.
