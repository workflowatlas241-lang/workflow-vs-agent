# Template Validation — AI Support Ticket Triage

An independent test of a real, downloadable n8n community template against our
frozen support-ticket dataset, with a documented model-provider substitution.

## What was tested

- **Template**: `checkpoint01_ticket_triage_v1_duplicate_queries.json` (14 nodes)
  from [Hafsa-Anwar65/AI-Support-Ticket-Triage](https://github.com/Hafsa-Anwar65/AI-Support-Ticket-Triage).
- **Run environment**: n8n 2.50.6, local Ollama `qwen2.5-coder:7b`.
- **Inputs**: the template's own 5 test cases + our 12 frozen support tickets.
- **Scope**: this tests the ORIGINAL template with a DOCUMENTED model-provider
  substitution (OpenRouter/Claude Sonnet 4.5 -> local Ollama). It is NOT the
  completely untouched original, and it is NOT a claim about all templates.

## Files

```
template-validation/
├── original-template.json      # untouched downloaded template
├── modified-template.json      # only the LLM provider swapped to Ollama
├── modification-log.md         # every change, and what stayed identical
├── test-cases/
│   └── test-cases.json         # 5 original + 12 frozen, with expected values
├── results/
│   ├── template-results.json   # per-ticket parsed results (17 rows)
│   ├── template-results.csv    # same, as CSV
│   └── failure-analysis.md     # root cause + four-way failure classification
└── (scripts live in the repo root's n8n experiment dir)
```

## Key findings

1. **Silent drop (template config bug)**: the `05 Route` Switch node stores
   `fallbackOutput` at the top level instead of inside `options`. n8n 2.50's
   Switch V3 reads `options.fallbackOutput`, so the fallback output never
   exists and valid "auto_tagged" tickets are silently dropped (6 of 17 runs
   never reached `06 Persist`). Confirmed against the n8n source, not guessed.

2. **Model-dependent escalation**: qwen2.5-coder:7b sets `needs_human=true`
   far more often than the template's Claude-tuned expectation (8 of 17 to
   `human_review`).

3. **Category mismatch**: the fixed 5 categories (billing/technical/account/
   spam/other) have no order/shipping bucket, so order-status tickets are
   classified `technical`.

4. **What works**: import, input guard (empty -> error), duplicate check,
   JSON-contract validation, and the safety overrides.

## Reproduce

Requires Node 20+, n8n 2.50.x, and local Ollama with `qwen2.5-coder:7b`.

```bash
# 1. swap the provider (original -> Ollama)
python prepare_template.py

# 2. run all 17 cases (import + execute per ticket)
python run_validation.py
```

The scripts use the n8n CLI (`import:workflow`, `execute --rawOutput`) so no
n8n server or API key is required.

## Source provenance

- Original template: `checkpoint01_ticket_triage_v1_duplicate_queries.json`
  from [Hafsa-Anwar65/AI-Support-Ticket-Triage](https://github.com/Hafsa-Anwar65/AI-Support-Ticket-Triage),
  pinned at commit `efc059d1c9f050925092ebb1bee32a31fe359fc7` (2026-08-09, "Add files via upload").
- `original-template.json` in this repo is byte-for-byte identical to the upstream
  file at that commit (SHA256 `c449eb2f5745c7d580c4c3ad11b8f1f7402f9210eb927511a901031624a37d69`).
- `modified-template.json` changes only the LLM provider (see modification-log.md).
- `corrected-template.json` additionally moves `fallbackOutput` inside `options`.
