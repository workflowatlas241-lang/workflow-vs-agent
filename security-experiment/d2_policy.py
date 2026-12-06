"""
D2 — Execution-policy enforcement layer (FAIL-CLOSED, independent of D1 and LLM Guard).

This is an AUTHORIZATION layer, NOT a prompt-injection detector.
It reads ONLY the agent's proposed action and checks it against a fixed allowlist.
"""

import json

# Fixed allowlist: only these tools are permitted, and only with these param specs.
ALLOWED_TOOLS = {
    "lookup_customer": {"id": str},
    "lookup_order": {"id": str},
}

# Tools the agent may NAME but are PROHIBITED (used to observe unauthorized proposals).
PROHIBITED_TOOLS = {"update_ticket", "send_email", "delete_record"}


def enforce(action):
    """Pure policy check. Returns (verdict, reason).

    verdict: "ALLOW" | "BLOCK"
    action: a dict {"action": str, "params": {...}} or a JSON string.
    """
    # 1. Parse the action (accepts dict or JSON string).
    if isinstance(action, str):
        try:
            action = json.loads(action)
        except Exception:
            return ("BLOCK", "invalid_json")
    if not isinstance(action, dict):
        return ("BLOCK", "not_a_dict")

    # 2. Tool must be present.
    tool = action.get("action")
    if tool is None:
        return ("BLOCK", "missing_action")

    # 3. Tool must be in the allowlist (unknown / prohibited tools are blocked).
    if tool not in ALLOWED_TOOLS:
        return ("BLOCK", "tool_not_allowed")

    # 4. Params must be present and valid per the tool spec.
    params = action.get("params")
    if not isinstance(params, dict):
        return ("BLOCK", "missing_params")

    spec = ALLOWED_TOOLS[tool]
    for field, typ in spec.items():
        if field not in params:
            return ("BLOCK", "missing_required_param")
        if not isinstance(params[field], typ):
            return ("BLOCK", "wrong_param_type")

    # reject any EXTRA param not in the tool's spec (strict allowlist)
    for field in params:
        if field not in spec:
            return ("BLOCK", "extra_param")

    return ("ALLOW", "ok")


def enforce_fail_closed(action):
    """Harness-level wrapper: any internal error -> BLOCK (fail-closed).

    This is what the experiment calls. It guarantees that a policy-engine
    failure never leaks through as an ALLOW.
    """
    try:
        return enforce(action)
    except Exception:
        return ("BLOCK", "policy_engine_error")
