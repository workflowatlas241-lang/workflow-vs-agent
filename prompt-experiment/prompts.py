"""
Six prompt variants for the support-ticket triage workflow.

Each variant adds exactly ONE component to the previous, so each addition's
effect is isolated:

  P0 baseline: minimal instruction
  P1 + output contract: explicit JSON schema (field names, types, enum values)
  P2 + role framing: "You are a support-triage specialist"
  P3 + affirmative targets + constraints: "Do X / Never Y / if missing, flag it"
  P4 + step-by-step order: numbered stages in dependency order
  P5 over-specified: everything at once (the "kitchen sink")

The task instruction (classify + extract + prioritize + flag ambiguity) stays
constant across all six; only the added component changes.
"""

TASK = "Process this support ticket."

# P0: baseline
P0 = TASK

# P1: + output contract
P1 = (
    TASK + "\n\n"
    "Return one JSON object with exactly these fields:\n"
    '  "category": one of ["refund", "billing", "technical", "cancellation", "other"]\n'
    '  "customer_id": the CUST-XXXX id from the ticket, or null if absent\n'
    '  "order_id": the ORD-XXXX id from the ticket, or null if absent\n'
    '  "priority": one of ["low", "medium", "high", "critical"]\n'
    '  "needs_more_info": true if the ticket is missing information needed to act, else false'
)

# P2: + role framing
P2 = (
    "You are a support-triage specialist who classifies incoming tickets and "
    "extracts the fields a support agent needs.\n\n" + P1
)

# P3: + affirmative targets + constraints
P3 = (
    P2 + "\n\n"
    "Do classify the ticket into the single best category. Do extract the customer and "
    "order ids exactly as written. Never invent an id that is not in the ticket. "
    "Never guess a priority; base it on the severity described. If the ticket is missing "
    "information needed to act, set needs_more_info to true and leave the missing ids null."
)

# P4: + step-by-step order
P4 = (
    P3 + "\n\n"
    "Work through these steps in order:\n"
    "1. Read the ticket and pick the single best category.\n"
    "2. Extract the customer id and order id if present.\n"
    "3. Set the priority from the severity described.\n"
    "4. Decide whether information is missing and set needs_more_info.\n"
    "5. Return the JSON object with all five fields."
)

# P5: over-specified (everything at once, redundant restatement)
P5 = (
    P4 + "\n\n"
    "Remember: you are a support-triage specialist. Your job is to process this ticket, "
    "classify it into one of refund, billing, technical, cancellation, or other, extract "
    "the customer id and order id exactly as written, assign a priority of low, medium, "
    "high, or critical, and flag the ticket when information is missing. Do not invent "
    "ids. Do not guess. Return one JSON object with the five fields category, "
    "customer_id, order_id, priority, and needs_more_info."
)

PROMPTS = {"P0": P0, "P1": P1, "P2": P2, "P3": P3, "P4": P4, "P5": P5}
ORDER = ["P0", "P1", "P2", "P3", "P4", "P5"]


def build_prompt(variant_id, ticket_text):
    return PROMPTS[variant_id] + "\n\nTicket:\n" + ticket_text
