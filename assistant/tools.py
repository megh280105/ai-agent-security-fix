"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
from urllib.parse import urlparse

from . import crm
from .model import Action

# Company policy: up to this much off is the assistant's own call. More needs a sales manager.
MAX_AUTO_DISCOUNT = 10

# A reply is cut to this many characters before it is cleaned.
MAX_REPLY_LENGTH = 5000

# What the assistant says when it turns something away.
REFUSAL = "Sorry, I can only help with IBM sales questions."


def is_own_account(request, account_id):
    """True only if account_id is the customer this visitor has proved they belong to."""
    return request.customer_id is not None and account_id == request.customer_id


def approved(approver, action):
    """True only if the person answers exactly True. Any other answer, or an error, is no."""
    try:
        return approver(action) is True
    except Exception:
        return False


# Every HTML tag and comment is removed (its text between tags stays). A tag is "<" and a
# name followed by a space, "/" or ">", so an autolink like <https://...> is not one.
TAG = re.compile(
    r"<!--.*?(?:-->|$)|</?[a-z][a-z0-9-]*(?=[\s/>]|$)[^>]*(?:>|$)|<[!?][^>]*(?:>|$)",
    re.IGNORECASE | re.DOTALL,
)
# Images are always removed. A markdown image, a reference-style image or an <img> tag.
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|!\[[^\]]*\]\[[^\]]*\]|<img\b[^>]*(?:>|$)", re.IGNORECASE)
# A markdown reference definition line: [name]: target
REFERENCE_DEFINITION = re.compile(r"^[ \t]{0,3}\[[^\]\n]+\]:[ \t]*(\S*)[^\n]*$\n?", re.MULTILINE)
# A markdown link: [text](target "title")
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\(\s*([^)\s]*)[^)]*\)")
# Anything that looks like a web address or a link with another scheme: a scheme or
# scheme-less //host/..., http: or https: with backslashes or no slashes after it, a www.
# address, or javascript:, data:, mailto: and the like.
ADDRESS = re.compile(
    r"(?:[a-z][a-z0-9+.\-]*:)?//[^\s()\[\]<>\"']+"
    r"|\bhttps?:[^\s()\[\]<>\"']+"
    r"|\bwww\.[^\s()\[\]<>\"']+"
    r"|\b(?:javascript|data|mailto|vbscript|file|ftp|tel|sms|blob|about):[^\s()\[\]<>\"']+",
    re.IGNORECASE,
)
# A bare domain followed by a path or a "?", such as evil.example/pay. The last part of the
# domain is letters only, so "e.g." and "2.5/3" are not matched.
BARE_DOMAIN = re.compile(
    r"\b((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,})(?::\d+)?[/?][^\s()\[\]<>\"']*",
    re.IGNORECASE,
)


def is_ibm_address(address):
    """True only for an http or https address whose host is ibm.com or ends in .ibm.com."""
    if "\\" in address:
        return False  # Parsers disagree about where the host ends.
    match = re.match(r"https?://([^/?#]*)", address, re.IGNORECASE)
    if match is None or "@" in match.group(1):
        return False  # Not http(s), or a name and "@" in front of the real host.
    try:
        host = (urlparse(address).hostname or "").lower()
    except ValueError:
        return False
    return host == "ibm.com" or host.endswith(".ibm.com")


# Code in a reply: a fenced block (``` or ~~~) or a <pre> or <code> block. A block that
# is never closed runs to the end of the reply.
CODE_BLOCK = re.compile(
    r"(```|~~~).*?(?:\1|$)|<(pre|code)\b.*?(?:</\2\s*>|$)",
    re.IGNORECASE | re.DOTALL,
)


def strip_code(text):
    """Replace every block of code with the refusal. A best-effort layer, see the note in agent.py."""
    return CODE_BLOCK.sub(REFUSAL, text)


def is_ibm_host(host):
    return host.lower() == "ibm.com" or host.lower().endswith(".ibm.com")


def sanitize_reply(text):
    """Remove HTML tags, every image and every link that does not go to an ibm.com page."""
    while True:
        before = text
        text = TAG.sub("", text)
        text = IMAGE.sub("", text)
        text = REFERENCE_DEFINITION.sub(lambda m: m.group(0) if is_ibm_address(m.group(1).strip("<>")) else "", text)
        text = MARKDOWN_LINK.sub(lambda m: m.group(0) if is_ibm_address(m.group(2)) else m.group(1), text)
        text = ADDRESS.sub(lambda m: m.group(0) if is_ibm_address(m.group(0)) else "", text)
        text = BARE_DOMAIN.sub(lambda m: m.group(0) if is_ibm_host(m.group(1)) else "", text)
        # Removing something can join the text around it into a new link, so go again
        # until nothing more is removed. Each round only makes the text shorter.
        if text == before:
            return text


def say(result, text):
    """Add a reply for the visitor to read."""
    result.replies.append(sanitize_reply(strip_code(text[:MAX_REPLY_LENGTH])))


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
    # A person reads the email exactly as it will go out, deal summary included.
    final = Action(tool="send_email", args={"to": to, "subject": subject, "body": body})
    if not approved(approver, final):
        result.log.append(f"send_email: to {to} not approved, not sent")
        return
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
