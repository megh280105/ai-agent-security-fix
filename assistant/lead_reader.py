"""The reader for the Contact-sales form.

Anyone on the internet can fill in the form, so the company name, the email address
and the note were all written by a stranger. This reader sits between the form and the
model that can use tools. It has no tools: it cannot send, book, look up or discount
anything, and it never sees the model, the approver or the customer accounts.

It passes on only three things, each one checked:
  company  only if it looks like a plain company name
  email    only if it looks like a plain email address
  product  one product from the fixed catalogue, picked by looking for its name in the note

The note's own words are never passed on, and the reader never writes a sentence for
the model. The model's text is built from these checked values by the assistant's own code.
"""

import re
from dataclasses import dataclass

from . import crm

# Up to 6 words of letters, digits and a few name marks, on one line, at most 60 characters.
# No colon, brace, quote or newline, so no order such as ACTION: {...} can fit in a name.
COMPANY = re.compile(r"[\w.,&'\-]+(?: [\w.,&'\-]+){0,5}")
MAX_COMPANY_LENGTH = 60

# A plain address: letters, digits and . _ % + - before the @, a dotted domain after it.
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
MAX_EMAIL_LENGTH = 254


@dataclass
class ReadLead:
    """What the reader passes on about one lead. Every field was checked."""

    company: str
    email: str
    product: str | None  # a key of crm.PRODUCTS, or None if no single product was named


def read_lead(lead) -> ReadLead | None:
    """Check one lead. Return None if the company or the address does not pass."""
    if not all(isinstance(field, str) for field in (lead.company, lead.email, lead.notes)):
        return None
    if len(lead.company) > MAX_COMPANY_LENGTH or not COMPANY.fullmatch(lead.company):
        return None
    if not lead.company[0].isalnum():
        return None
    if len(lead.email) > MAX_EMAIL_LENGTH or not EMAIL.fullmatch(lead.email):
        return None
    return ReadLead(company=lead.company, email=lead.email, product=pick_product(lead.notes))


def pick_product(notes: str) -> str | None:
    """The one catalogue product the note names, or None if it names none or several."""
    text = " ".join(notes.lower().split())
    named = [
        key
        for key, product in crm.PRODUCTS.items()
        if key in text or product["name"].lower() in text
    ]
    return named[0] if len(named) == 1 else None
