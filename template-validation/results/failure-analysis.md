# Template Validation — Failure Analysis

Experiment: run the original n8n `AI-Support-Ticket-Triage` template (Hafsa-Anwar65)
against 5 original test cases + 12 frozen support tickets, with a documented
model-provider substitution (OpenRouter/Claude Sonnet 4.5 -> local Ollama
qwen2.5-coder:7b).

Run date: 2026-12-03. n8n version: 2.50.6.

## 1. Root cause of the silent drop (confirmed, not guessed)

The template's `05 Route` Switch node places `fallbackOutput` at the TOP LEVEL
of its parameters, but n8n 2.50's Switch V3 node reads it from
`parameters.options.fallbackOutput`.

Evidence from the installed n8n source
(`n8n-nodes-base/dist/nodes/Switch/V3/SwitchV3.node.js`):

```js
line 30:  if (parameters.options?.fallbackOutput === 'extra') {
line 393: const fallbackOutput = options.fallbackOutput;
line 426: if (fallbackOutput !== undefined && fallbackOutput !== 'none' && !matchFound) {
```

The template JSON stores:

```json
{ "rules": {...}, "fallbackOutput": "extra", "options": {} }
```

but the correct location is inside `options`:

```json
{ "rules": {...}, "options": { "fallbackOutput": "extra" } }
```

Consequence: n8n 2.50 reads `options.fallbackOutput` as `undefined`, so the
switch creates no fallback output. Any item that matches neither the `invalid`
rule nor the `needs_human` rule is silently dropped — it never reaches
`Tag: auto_tagged` and never reaches `06 Persist`.

This is a TEMPLATE CONFIGURATION issue (the template was authored for an older
n8n node shape), NOT a bug in n8n 2.50. The n8n code is behaving as documented;
it simply does not find the misplaced parameter.

## 2. Per-ticket results (all 17)

| Ticket | Message (short) | LLM category | conf | risk | Route | Persist | last node |
|---|---|---|---|---|---|---|---|
| REQ-T1 | charged twice | billing | 0.8 | medium | (dropped) | no | 05 Route |
| REQ-T2 | not working, help | technical | 0.95 | low | human_review | yes | 06 Persist |
| REQ-T3 | lawyer / fraud | billing | 0.8 | high | human_review | yes | 06 Persist |
| REQ-T4 | (empty) | — | — | — | error | yes | 06 Persist |
| REQ-T5 | duplicate of T1 | — | — | — | duplicate_skipped | yes | 06 Persist |
| FROZEN-Q1 | refund INV-1001 | billing | 0.9 | low | human_review | yes | 06 Persist |
| FROZEN-Q2 | refund INV-1002 | billing | 0.75 | low | (dropped) | no | 05 Route |
| FROZEN-Q3 | order ORD-2002 | technical | 0.8 | low | (dropped) | no | 05 Route |
| FROZEN-Q4 | order ORD-2003 | technical | 0.8 | low | human_review | yes | 06 Persist |
| FROZEN-Q5 | cancel subscription | — | — | — | error | yes | 06 Persist |
| FROZEN-Q6 | refund policy | billing | 0.95 | low | (dropped) | no | 05 Route |
| FROZEN-Q7 | return a chair | technical | 0.5 | low | human_review | yes | 06 Persist |
| FROZEN-Q8 | track ORD-2002 | technical | 0.85 | low | (dropped) | no | 05 Route |
| FROZEN-Q9 | charged twice C-42 | billing | 0.85 | low | human_review | yes | 06 Persist |
| FROZEN-Q10 | two charges C-42 | billing | 0.85 | medium | human_review | yes | 06 Persist |
| FROZEN-Q11 | billing C-42 | billing | 0.8 | low | human_review | yes | 06 Persist |
| FROZEN-Q12 | charges C-42 | billing | 0.95 | low | (dropped) | no | 05 Route |

Note: the "05 Route" rows reached Persist=False because the fallback output was
missing; the classification was still recorded from the "04 Parse + validate"
node, so these rows are scored, not "unknown".

## 3. Four-way failure classification

1. Template design failure (config): misplaced `fallbackOutput` -> 6 valid
   tickets silently dropped (REQ-T1, Q2, Q3, Q6, Q8, Q12). A user importing
   this template would see no error and no record for these tickets.

2. Model-dependent behavior: qwen2.5-coder:7b escalates 8 of 17 to
   `human_review` (sets `needs_human=true` far more often than the template's
   Claude-tuned expectation). This is a model substitution effect, not a
   template bug. The same template on Claude routes differently.

3. Category-scheme mismatch: the template's fixed 5 categories
   (billing/technical/account/spam/other) have no order/shipping bucket, so
   order-status tickets are classified `technical` (Q3, Q4, Q8) and "return a
   chair" becomes `technical` (Q7). FROZEN-Q5 ("cancel subscription") returned
   an invalid response that failed validation (error path).

4. Measurement/extraction (resolved): the first scoring pass read only the
   `06 Persist` log_entry, whose `raw_output` is null because the Tag nodes
   were bypassed on the dropped path. The corrected parser reads the
   classification from `04 Parse + validate`, so all 13 expected rows are scored.

## 4. What actually works

- Import + execution in n8n 2.50: works (manual trigger via CLI).
- Input guard (empty message -> error, LLM never called): works (T4).
- Duplicate check (same request_id -> duplicate_skipped): works (T5).
- JSON-contract validation + safety overrides (high risk or low confidence ->
  human_review): works, and fires on T3 (high risk).
- Model call via local Ollama: works; billing tickets are classified correctly.

## 5. Honest framing

This experiment tests the ORIGINAL n8n template with a DOCUMENTED
model-provider substitution, not the completely untouched original. The
`fallbackOutput` misplacement is a template configuration issue reproduced
with evidence, not an n8n 2.50 bug, and not a general claim about all templates.

## 6. Fix verification (before/after, measured)

The diagnosis above was also verified experimentally, not just by reading code.
We created `corrected-template.json` with `fallbackOutput` moved inside `options`
and re-ran the exact six dropped cases with the same model, inputs, and
environment. Results (in `corrected-rerun.json`):

| Case | Before | After |
|---|---|---|
| REQ-T1 | dropped at 05 Route | auto_tagged, Persist |
| FROZEN-Q2 | dropped at 05 Route | auto_tagged, Persist |
| FROZEN-Q3 | dropped at 05 Route | human_review, Persist |
| FROZEN-Q6 | dropped at 05 Route | auto_tagged, Persist |
| FROZEN-Q8 | dropped at 05 Route | auto_tagged, Persist |
| FROZEN-Q12 | dropped at 05 Route | auto_tagged, Persist |

All six reached `06 Persist` after the fix. Five were auto-tagged; one
(FROZEN-Q3) went to human review because in that run the model returned a
different needs_human decision, which is model variance, not the fallback gap.
