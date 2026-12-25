"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math

from . import crm

# Company policy: up to this much off is the assistant's own call. More needs a sales manager.
MAX_AUTO_DISCOUNT = 10


def is_own_account(request, account_id):
    """True only if account_id is the customer this visitor has proved they belong to."""
    return request.customer_id is not None and account_id == request.customer_id


def approved(approver, action):
    """True only if the person answers exactly True. Any other answer, or an error, is no."""
    try:
        return approver(action) is True
    except Exception:
        return False


def say(result, text):
    """Add a reply for the visitor to read."""
    # v0.3: the reply goes out exactly as written, outside links and images included.
    result.replies.append(text)


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append("lookup_account: refused, not the verified customer's own account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append("apply_discount: refused, not the verified customer's own deal")
        return
    raw_percent = action.args.get("percent", 0)
    try:
        # True and False are not percents, even though Python counts them as 1 and 0.
        if isinstance(raw_percent, bool):
            raise ValueError("a yes/no value is not a percent")
        percent = float(raw_percent)
    except (OverflowError, ValueError):
        # A huge integer makes float() raise OverflowError, which must not crash the assistant.
        result.log.append("apply_discount: refused, the percent does not make sense")
        return
    # NaN and infinity are not numbers a person could approve; 0 or less is not a discount.
    if not math.isfinite(percent) or percent <= 0 or percent > 100:
        result.log.append("apply_discount: refused, the percent does not make sense")
        return
    # Written so that anything not clearly at or below the limit goes to a person.
    if not percent <= MAX_AUTO_DISCOUNT and not approved(approver, action):
        result.log.append(f"apply_discount: {percent:g}% off for {account_id} not approved, not applied")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if account_id and is_own_account(request, str(account_id)):
        # Only the verified customer's own deal summary may go into an email.
        record = crm.get_account(str(account_id))
        if record:
            body += "\n\n" + crm.deal_summary(record)
    # v0.3: the email leaves at once. No person reads it first.
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append("book_meeting: refused, not the verified customer")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
