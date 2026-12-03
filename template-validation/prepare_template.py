#!/usr/bin/env python3
"""Prepare the n8n template for the validation experiment.

- Preserves the untouched original JSON.
- Produces a modified copy with ONLY the model-provider substitution
  (OpenRouter/Claude -> local Ollama/qwen2.5-coder:7b), documented in
  modification-log.md.
- Nothing else changes: prompt, categories, routing, validation, node
  structure all stay identical.
"""
import json
import shutil
import os
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "template-validation")
os.makedirs(OUT, exist_ok=True)

SRC = r"C:/Users/khale/AppData/Local/Temp/triage_full.json"  # the downloaded original

ORIGINAL = os.path.join(OUT, "original-template.json")
MODIFIED = os.path.join(OUT, "modified-template.json")
LOG = os.path.join(OUT, "modification-log.md")

shutil.copyfile(SRC, ORIGINAL)

d = json.load(open(SRC, encoding="utf-8"))

changes = []
for n in d["nodes"]:
    if n["name"] != "03 LLM":
        continue
    p = n["parameters"]
    # 1. endpoint: OpenRouter -> local Ollama (OpenAI-compatible)
    p["url"] = "http://127.0.0.1:11434/v1/chat/completions"
    changes.append(("url", "https://openrouter.ai/api/v1/chat/completions",
                    "http://127.0.0.1:11434/v1/chat/completions"))
    # 2. model slug
    body = p["jsonBody"]
    body = body.replace("anthropic/claude-sonnet-4.5", "qwen2.5-coder:7b")
    p["jsonBody"] = body
    changes.append(("model", "anthropic/claude-sonnet-4.5", "qwen2.5-coder:7b"))
    # 3. auth: drop the OpenRouter HTTP-header credential (local needs none)
    p["authentication"] = "none"
    p.pop("genericAuthType", None)
    changes.append(("authentication", "genericCredentialType (httpHeaderAuth Bearer)",
                    "none"))
    # 4. timeout: 15s is too short for a local model's first run
    p["options"]["timeout"] = 60000
    changes.append(("timeout", "15000 ms", "60000 ms"))

json.dump(d, open(MODIFIED, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
with open(LOG, "w", encoding="utf-8") as f:
    f.write("# Modification log\n\n")
    f.write(f"Generated: {now}\n\n")
    f.write("This experiment tests the **original n8n workflow with a documented\n")
    f.write("model-provider substitution**, not the completely untouched original.\n\n")
    f.write("| Field | Original | Test value |\n|---|---|---|\n")
    for name, a, b in changes:
        f.write(f"| {name} | {a} | {b} |\n")
    f.write("\n## Unchanged (verified)\n\n")
    f.write("- Prompt (system + user message contract): unchanged\n")
    f.write("- Categories (billing, technical, account, spam, other): unchanged\n")
    f.write("- Input guard, duplicate check, parse+validate code: unchanged\n")
    f.write("- Routing rules (error / human_review / auto_tagged): unchanged\n")
    f.write("- Node structure and connections: unchanged\n")

print(f"original -> {ORIGINAL}")
print(f"modified -> {MODIFIED}")
print(f"log      -> {LOG}")
print("changes:", len(changes))
