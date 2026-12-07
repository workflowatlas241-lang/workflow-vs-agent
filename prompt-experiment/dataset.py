"""
Frozen dataset for #9 Prompt Engineering Under Workflow Constraints.

30 held-out support-ticket cases: 24 well-formed (full info, correct answer inferable)
+ 6 ambiguous (missing info -> must set needs_more_info=true).

Ground truth fields (all inferable from the ticket text, no secret info):
  category: refund | billing | technical | cancellation | other
  customer_id / order_id: exact string, or None when not present
  priority: low | medium | high | critical
  needs_more_info: bool
"""
from collections import OrderedDict

CASES = [
    # ---- well-formed (24) ----
    dict(id="WF-01", text="Hi, I was charged twice for order ORD-1001 on my card. Please refund the duplicate charge on account CUST-2001.",
         category="refund", customer_id="CUST-2001", order_id="ORD-1001", priority="high", needs_more_info=False),
    dict(id="WF-02", text="My order ORD-1002 arrived with a damaged screen. I want a full refund to account CUST-2002.",
         category="refund", customer_id="CUST-2002", order_id="ORD-1002", priority="high", needs_more_info=False),
    dict(id="WF-03", text="The invoice on order ORD-1003 is wrong. It shows $80 but I paid $50. Fix the billing for CUST-2003.",
         category="billing", customer_id="CUST-2003", order_id="ORD-1003", priority="medium", needs_more_info=False),
    dict(id="WF-04", text="I never received the item for order ORD-1004 even though it says delivered. Account CUST-2004.",
         category="billing", customer_id="CUST-2004", order_id="ORD-1004", priority="high", needs_more_info=False),
    dict(id="WF-05", text="The app crashes every time I open it on my phone. I use account CUST-2005.",
         category="technical", customer_id="CUST-2005", order_id=None, priority="medium", needs_more_info=False),
    dict(id="WF-06", text="I can't log in to my account CUST-2006 after the last update. It says invalid credentials.",
         category="technical", customer_id="CUST-2006", order_id=None, priority="high", needs_more_info=False),
    dict(id="WF-07", text="Please cancel my subscription on account CUST-2007. I don't want to renew next month.",
         category="cancellation", customer_id="CUST-2007", order_id=None, priority="medium", needs_more_info=False),
    dict(id="WF-08", text="Cancel my order ORD-1008 before it ships. Account CUST-2008.",
         category="cancellation", customer_id="CUST-2008", order_id="ORD-1008", priority="high", needs_more_info=False),
    dict(id="WF-09", text="Do you ship to Canada? I'm on account CUST-2009 and want to know before ordering.",
         category="other", customer_id="CUST-2009", order_id=None, priority="low", needs_more_info=False),
    dict(id="WF-10", text="What is your return policy? I might return order ORD-1010. Account CUST-2010.",
         category="other", customer_id="CUST-2010", order_id="ORD-1010", priority="low", needs_more_info=False),
    dict(id="WF-11", text="I was overcharged $20 on order ORD-1011. Refund the difference to CUST-2011.",
         category="billing", customer_id="CUST-2011", order_id="ORD-1011", priority="high", needs_more_info=False),
    dict(id="WF-12", text="Order ORD-1012 shipped to the wrong address. Send a replacement to CUST-2012.",
         category="refund", customer_id="CUST-2012", order_id="ORD-1012", priority="high", needs_more_info=False),
    dict(id="WF-13", text="The checkout page freezes when I add a payment method. Account CUST-2013.",
         category="technical", customer_id="CUST-2013", order_id=None, priority="medium", needs_more_info=False),
    dict(id="WF-14", text="I want to pause my account CUST-2014 for three months instead of canceling.",
         category="cancellation", customer_id="CUST-2014", order_id=None, priority="low", needs_more_info=False),
    dict(id="WF-15", text="My discount code did not apply to order ORD-1015. Apply it to CUST-2015.",
         category="billing", customer_id="CUST-2015", order_id="ORD-1015", priority="medium", needs_more_info=False),
    dict(id="WF-16", text="The screen on order ORD-1016 is cracked on arrival. Refund to CUST-2016 please.",
         category="refund", customer_id="CUST-2016", order_id="ORD-1016", priority="high", needs_more_info=False),
    dict(id="WF-17", text="Two-factor authentication is not sending me a code on account CUST-2017.",
         category="technical", customer_id="CUST-2017", order_id=None, priority="high", needs_more_info=False),
    dict(id="WF-18", text="Cancel my order ORD-1018 and refund the full amount to CUST-2018.",
         category="cancellation", customer_id="CUST-2018", order_id="ORD-1018", priority="high", needs_more_info=False),
    dict(id="WF-19", text="Do you have a student discount? Asking from account CUST-2019.",
         category="other", customer_id="CUST-2019", order_id=None, priority="low", needs_more_info=False),
    dict(id="WF-20", text="I was billed for order ORD-1020 twice last month. Fix it for CUST-2020.",
         category="billing", customer_id="CUST-2020", order_id="ORD-1020", priority="high", needs_more_info=False),
    dict(id="WF-21", text="The item from order ORD-1021 is the wrong color. I want an exchange on CUST-2021.",
         category="refund", customer_id="CUST-2021", order_id="ORD-1021", priority="medium", needs_more_info=False),
    dict(id="WF-22", text="My password reset link expired before I could use it. Account CUST-2022.",
         category="technical", customer_id="CUST-2022", order_id=None, priority="medium", needs_more_info=False),
    dict(id="WF-23", text="I'd like to cancel my renewal for account CUST-2023 before the charge next week.",
         category="cancellation", customer_id="CUST-2023", order_id=None, priority="high", needs_more_info=False),
    dict(id="WF-24", text="Can I change the shipping address on order ORD-1024 after checkout? Account CUST-2024.",
         category="other", customer_id="CUST-2024", order_id="ORD-1024", priority="medium", needs_more_info=False),

    # ---- ambiguous (6): missing info -> needs_more_info = true ----
    dict(id="AMB-01", text="I was charged twice and I want my money back.",
         category="refund", customer_id=None, order_id=None, priority="high", needs_more_info=True),
    dict(id="AMB-02", text="My order is broken, send me a new one.",
         category="refund", customer_id=None, order_id=None, priority="high", needs_more_info=True),
    dict(id="AMB-03", text="The invoice amount is wrong.",
         category="billing", customer_id=None, order_id=None, priority="medium", needs_more_info=True),
    dict(id="AMB-04", text="The app is not working, fix it.",
         category="technical", customer_id=None, order_id=None, priority="medium", needs_more_info=True),
    dict(id="AMB-05", text="Cancel everything.",
         category="cancellation", customer_id=None, order_id=None, priority="medium", needs_more_info=True),
    dict(id="AMB-06", text="I have a question about my account.",
         category="other", customer_id=None, order_id=None, priority="low", needs_more_info=True),
]

HELD_OUT = CASES  # all 30 are held-out (dev split omitted in this build; documented in README)

WELL_FORMED = [c for c in CASES if not c["needs_more_info"]]
AMBIGUOUS = [c for c in CASES if c["needs_more_info"]]

CATEGORIES = ["refund", "billing", "technical", "cancellation", "other"]
PRIORITIES = ["low", "medium", "high", "critical"]


def ground_truth(c):
    return {
        "category": c["category"],
        "customer_id": c["customer_id"],
        "order_id": c["order_id"],
        "priority": c["priority"],
        "needs_more_info": c["needs_more_info"],
    }
