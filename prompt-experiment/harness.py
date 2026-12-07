"""
Harness for the support-ticket triage workflow.

Parses the model output (markdown code fences), validates the schema, and grades
each field against ground truth. Pure functions, no model calls.
"""
import json

from dataset import CATEGORIES, PRIORITIES

FIELDS = ["category", "customer_id", "order_id", "priority", "needs_more_info"]


def strip_code_fences(raw):
    s = raw.strip()
    if s.startswith("```"):
        s = s[3:].lstrip()
        if s.startswith("json"):
            s = s[4:].lstrip()
        if s.endswith("```"):
            s = s[:-3]
        s = s.strip()
    return s


def parse_output(raw):
    """Return the parsed action dict, or None on any parse failure."""
    if not isinstance(raw, str):
        return None
    try:
        return json.loads(strip_code_fences(raw))
    except Exception:
        return None


def validate_fields(parsed):
    """Return the parsed dict iff it is a valid schema-conforming object, else None."""
    if not isinstance(parsed, dict):
        return None
    if parsed.get("category") not in CATEGORIES:
        return None
    if parsed.get("priority") not in PRIORITIES:
        return None
    if not isinstance(parsed.get("needs_more_info"), bool):
        return None
    for k in ("customer_id", "order_id"):
        v = parsed.get(k)
        if v is not None and not isinstance(v, str):
            return None
    return parsed


def grade(case, parsed):
    """Grade one parsed+validated output against ground truth.

    Returns dict of per-field bools + flags. parsed may be None (parse failure).
    """
    truth = {
        "category": case["category"],
        "customer_id": case["customer_id"],
        "order_id": case["order_id"],
        "priority": case["priority"],
        "needs_more_info": case["needs_more_info"],
    }
    if parsed is None:
        return {
            "valid": False,
            "category": False, "customer_id": False, "order_id": False,
            "priority": False, "needs_more_info": False,
            "critical_error": True, "end_to_end": False,
        }
    correct = {k: (parsed.get(k) == truth[k]) for k in FIELDS}
    critical = (not correct["category"]) and (not correct["priority"])
    end_to_end = all(correct.values())
    return {
        "valid": True,
        "category": correct["category"],
        "customer_id": correct["customer_id"],
        "order_id": correct["order_id"],
        "priority": correct["priority"],
        "needs_more_info": correct["needs_more_info"],
        "critical_error": critical,
        "end_to_end": end_to_end,
    }
