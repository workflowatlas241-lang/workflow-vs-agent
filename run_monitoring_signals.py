#!/usr/bin/env python3
"""
Failure x Signal matrix — derived from the six workflow experiments.

Reads the six committed result files and builds a matrix mapping each measured
failure mode to the monitoring signal that would reveal it, with an explicit
evidence level per row.

Evidence levels (the whole point of this script):
  measured_detection - we actually ran a detector and recorded whether it fired
                       (only the test-layers experiment did this).
  measured_signal    - we recorded the signal's underlying data, but did NOT
                       test whether an alert on that signal would fire.
  measured_outcome   - we counted the event (e.g. a handoff), but did not test a
                       detector for it, and the event may be correct behavior.
  proposed           - a signal we suggest; we neither measured it nor tested it.

This script does NOT invent detection results. It only reports what each result
file actually recorded.

Usage: python run_monitoring_signals.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


def main():
    wf = load("results.json")["summary"]          # workflow vs agent (108 conversations)
    err = load("results_error_handling.json")["summary"]
    tl = load("results_test_layers.json")["summary"]
    rag = load("results_rag.json")["summary"]
    eo = load("results_evaluator_optimizer.json")["summary"]
    po = load("results_parallel_vs_orchestrator.json")["summary"]

    rows = []

    # 1. Wrong answers in the agent experiment: the harness grader classified them
    #    against ground truth. That is grading, not a detector test.
    rows.append({
        "failure": "wrong answer in the agent experiment",
        "observed": f"agent: {wf['agent']['wrong']} of {wf['agent']['runs']} runs classified wrong by the harness grader",
        "signal": "correctness evaluation",
        "evidence_level": "measured_outcome",
        "source": "results.json",
        "note": "graded against ground truth by the harness; a production detector was not run on these 9",
    })

    # 2. Seeded bugs in the detector test: we actually ran a deterministic
    #    fact-check on seeded bugs and recorded that it fired.
    rows.append({
        "failure": "seeded bugs in the detector test",
        "observed": f"deterministic fact-check caught {tl['deterministic']['tp']} of {tl['deterministic']['tp'] + tl['deterministic']['fn']} seeded bugs",
        "signal": "deterministic fact-check",
        "evidence_level": "measured_detection",
        "source": "results_test_layers.json",
        "note": "we ran the checker on seeded bugs and wrote down its verdicts",
    })

    # 2. Wrong answer vs a weak LLM judge: the judge passed the wrong answers.
    rows.append({
        "failure": "wrong answer missed by a same-size judge",
        "observed": f"evaluator-optimizer: evaluator passed all answers, refine loop never fired; test-layers LLM judge caught {tl['llm_judge']['tp']}/{tl['llm_judge']['tp']+tl['llm_judge']['fn']}",
        "signal": "LLM-as-judge evaluation",
        "evidence_level": "measured_detection",
        "source": "results_evaluator_optimizer.json; results_test_layers.json",
        "note": "we ran the judge and recorded that it failed to catch the wrong answers",
    })

    # 3. Handoff (fixed workflow): 12 of 36. Counted, not classified as failure,
    #    and no handoff-rate alert was tested.
    rows.append({
        "failure": "human handoff",
        "observed": f"fixed workflow: {wf['workflow']['handoff']} of {wf['workflow']['runs']} runs handed off",
        "signal": "handoff count / handoff rate",
        "evidence_level": "measured_outcome",
        "source": "results.json",
        "note": "a handoff may be correct behavior; no handoff-rate alert was tested",
    })

    # 4. Routing error (fixed + hybrid): counted by the harness's intent check.
    rows.append({
        "failure": "routing error",
        "observed": f"fixed: {wf['workflow']['routing_error']}, hybrid: {wf['hybrid']['routing_error']}",
        "signal": "routing / intent validation",
        "evidence_level": "measured_signal",
        "source": "results.json",
        "note": "recorded by the harness, but no drift baseline or time comparison was tested",
    })

    # 5. Token consumption differences: measured, but "waste" and a cost-threshold
    #    alert were not tested here.
    rows.append({
        "failure": "high token consumption",
        "observed": f"agent {wf['agent']['avg_input_tokens']+wf['agent']['avg_output_tokens']:.0f} vs fixed {wf['workflow']['avg_input_tokens']+wf['workflow']['avg_output_tokens']:.0f} vs hybrid {wf['hybrid']['avg_input_tokens']+wf['hybrid']['avg_output_tokens']:.0f} tokens/run",
        "signal": "tokens per run / cost per run",
        "evidence_level": "measured_signal",
        "source": "results.json",
        "note": "consumption is measured; a cost-threshold alert was not tested",
    })

    # 6. Blind retry on a terminal error recovers nothing (#12).
    rows.append({
        "failure": "blind retry on a terminal error",
        "observed": f"fixed/backoff terminal recovery 0 of {err['fixed_terminal']['runs']}, classify {err['classify_terminal']['recovery_rate_pct']}%",
        "signal": "retry rate / retry count",
        "evidence_level": "measured_signal",
        "source": "results_error_handling.json",
        "note": "recovery measured; a retry-rate alert was not tested",
    })

    # 7. Silent factual error (RAG): the model had the right passage and still missed.
    rows.append({
        "failure": "silent factual error (right context, wrong answer)",
        "observed": f"standard RAG retrieved correctly {rag['standard']['retrieval_hit_rate_pct']}% of the time but answered correctly only {rag['standard']['correct_answer_rate_pct']}%",
        "signal": "grounding / correctness evaluation",
        "evidence_level": "proposed",
        "source": "results_rag.json",
        "note": "the RAG run shows the miss, but a production grounding eval was not run",
    })

    out = {
        "generated_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "sources": [
            "results.json", "results_error_handling.json", "results_test_layers.json",
            "results_rag.json", "results_evaluator_optimizer.json",
            "results_parallel_vs_orchestrator.json",
        ],
        "evidence_levels": {
            "measured_detection": "we ran a detector and recorded whether it fired",
            "measured_signal": "we recorded the signal's data but did not test an alert",
            "measured_outcome": "we counted the event; it may be correct behavior; no detector tested",
            "proposed": "a suggested signal; not measured and not tested",
        },
        "matrix": rows,
    }

    with open(os.path.join(HERE, "results_monitoring_signals.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    print(f"{'failure':42s} {'evidence_level':20s}")
    print("-" * 64)
    for r in rows:
        print(f"{r['failure']:42s} {r['evidence_level']:20s}")
    print("\nSaved: results_monitoring_signals.json")


if __name__ == "__main__":
    main()
