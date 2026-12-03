# Modification log

Generated: 2026-12-03T00:15:14Z

This experiment tests the **original n8n workflow with a documented
model-provider substitution**, not the completely untouched original.

| Field | Original | Test value |
|---|---|---|
| url | https://openrouter.ai/api/v1/chat/completions | http://127.0.0.1:11434/v1/chat/completions |
| model | anthropic/claude-sonnet-4.5 | qwen2.5-coder:7b |
| authentication | genericCredentialType (httpHeaderAuth Bearer) | none |
| timeout | 15000 ms | 60000 ms |

## Unchanged (verified)

- Prompt (system + user message contract): unchanged
- Categories (billing, technical, account, spam, other): unchanged
- Input guard, duplicate check, parse+validate code: unchanged
- Routing rules (error / human_review / auto_tagged): unchanged
- Node structure and connections: unchanged
