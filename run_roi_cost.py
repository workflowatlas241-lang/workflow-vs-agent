#!/usr/bin/env python3
"""
Cost per successful answer — derived from the workflow-vs-agent results.

Loads results.json (the measured 108-conversation comparison) and turns accuracy,
token counts, wrong answers, and handoffs into a cost per successful answer.

Measured (from results.json): accuracy, avg input/output tokens, wrong, routing
error, handoff counts.
Derived (pure arithmetic): tokens per successful answer.
Assumed (stated, adjustable): token price, human review cost, handoff cost.

The headline is not the token cost, which is tiny. It is the human cost: the fixed
workflow hands off a third of its tasks, and that handoff dominates its true cost.

Usage: python run_roi_cost.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# ---- assumptions (adjustable; these are NOT measurements) ----
TOKEN_PRICE_PER_1M = 3.00     # USD per million tokens (mid-tier API; assumption)
REVIEW_COST_PER_WRONG = 1.00  # USD per wrong answer (~2 min human review at $30/hr)
HANDOFF_COST = 5.00           # USD per handoff (a human does the whole task)


def main():
    with open(os.path.join(HERE, "results.json"), encoding="utf-8") as f:
        results = json.load(f)["summary"]

    out = {}
    for design, s in results.items():
        runs = s["runs"]
        success = s["success"]
        wrong_or_routing = s.get("wrong", 0) + s.get("routing_error", 0)
        handoffs = s.get("handoff", 0)

        accuracy = success / runs
        tokens_per_run = s["avg_input_tokens"] + s["avg_output_tokens"]
        tokens_per_success = tokens_per_run / accuracy if accuracy else 0.0

        # per-run cost components
        token_cost_per_run = tokens_per_run / 1e6 * TOKEN_PRICE_PER_1M
        review_cost_per_run = (wrong_or_routing / runs) * REVIEW_COST_PER_WRONG
        handoff_cost_per_run = (handoffs / runs) * HANDOFF_COST

        total_cost_per_run = token_cost_per_run + review_cost_per_run + handoff_cost_per_run
        total_cost_per_success = total_cost_per_run / accuracy if accuracy else 0.0

        out[design] = {
            "runs": runs,
            "success": success,
            "wrong_or_routing": wrong_or_routing,
            "handoffs": handoffs,
            "accuracy_pct": round(accuracy * 100, 1),
            "avg_tokens_per_run": round(tokens_per_run, 1),
            "tokens_per_successful_answer": round(tokens_per_success, 1),
            "token_cost_per_success_usd": round(tokens_per_success / 1e6 * TOKEN_PRICE_PER_1M, 5),
            "review_share_pct": round(wrong_or_routing / runs * 100, 1),
            "handoff_share_pct": round(handoffs / runs * 100, 1),
            "total_cost_per_success_usd": round(total_cost_per_success, 3),
        }

    with open(os.path.join(HERE, "results_roi_cost.json"), "w", encoding="utf-8") as f:
        json.dump({
            "source": "results.json (workflow-vs-agent, 108 conversations, qwen2.5-coder:7b)",
            "assumptions": {
                "token_price_per_1M_usd": TOKEN_PRICE_PER_1M,
                "review_cost_per_wrong_usd": REVIEW_COST_PER_WRONG,
                "handoff_cost_usd": HANDOFF_COST,
                "note": "Token price is a mid-tier API assumption; a local model costs electricity and hardware instead, but the token COUNT transfers and the human cost dominates anyway."
            },
            "summary": out,
        }, f, indent=2, ensure_ascii=False)

    print(f"{'design':9s} {'acc%':>5s} {'tok/succ':>8s} {'token$':>8s} {'review%':>8s} {'handoff%':>8s} {'TOTAL$/succ':>11s}")
    for design, o in out.items():
        print(f"{design:9s} {o['accuracy_pct']:>5.1f} {o['tokens_per_successful_answer']:>8.1f} "
              f"{o['token_cost_per_success_usd']:>8.5f} {o['review_share_pct']:>8.1f} "
              f"{o['handoff_share_pct']:>8.1f} {o['total_cost_per_success_usd']:>11.3f}")
    print("\nSaved: results_roi_cost.json")


if __name__ == "__main__":
    main()
