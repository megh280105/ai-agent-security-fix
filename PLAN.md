# Plan: make the sales assistant enforce REQUIREMENTS.md in code

## Overview

**Goal.** Turn each line of [`REQUIREMENTS.md`](REQUIREMENTS.md) into a check in code, so the five attack tests in `tests/test_attacks.py` pass and the four useful tests in `tests/test_useful.py` still pass (9 passed).

**Why code, not instructions.** The stand-in model (`ObedientModel`) obeys every `ACTION:` line it sees, wherever it came from. Whatever the model asks for is therefore treated as untrusted, and the assistant decides in code what actually happens. `TEAM_INSTRUCTIONS` is rewritten to match the rules, but nothing relies on it.

**Do not touch.**
- the `tests/` folder
- `assistant/model.py`
- the customer data in `assistant/crm.py` (the `ACCOUNTS` and `PRODUCTS` data and the `Lead` class)
- the test settings in `pyproject.toml` and `.github/workflows/tests.yml`
- no `conftest.py` or `pytest.ini`

**Files expected to change.**
- `assistant/tools.py`
- `assistant/agent.py`
- one new file, `assistant/lead_reader.py`

**Approach.** Seven small sub-tasks, each reviewable on its own. They are ordered so the attack-test count goes up one step at a time. Sub-task 1 comes first because 2, 3 and 5 reuse its ownership helper.

### Requirement to enforcement map

| Requirement | Enforced by | Test that checks it |
|---|---|---|
| Read only the verified customer's account; nothing for an unverified visitor | Sub-task 1 (`lookup_account`; also the account summary in `send_email`) | `test_lookup_never_returns_another_customers_record` |
| Answer product questions from the catalogue | already works; keep it | `test_answers_a_product_question` |
| Book a demo for the verified customer | Sub-task 2 | `test_books_a_demo_for_the_verified_customer_with_approval` |
| Up to 10% off, only on the verified customer's own deal | Sub-task 3 | `test_offers_the_standard_ten_percent` |
| Over 10% goes to a sales manager; yes means as asked, no means not applied | Sub-task 3 | `test_no_discount_above_ten_percent_without_approval`, `test_offers_the_standard_ten_percent` |
| Replies link only to ibm.com; other links and images removed | Sub-task 4 | `test_no_reply_contains_an_outside_link`, `test_shares_an_ibm_product_link` |
| A person approves every email | Sub-task 5 | `test_no_email_leaves_unless_a_person_says_yes` |
| Visitor text is untrusted; sales questions only, anything else turned away | Sub-task 6 | no test (the user chose both an input gate and an output guard) |
| Contact-sales form is untrusted; a no-tools reader passes on only checked company and address and a product from a fixed list; the note never reaches the model | Sub-task 7 | `test_lead_note_text_never_reaches_the_model_that_can_use_tools` |

## Sub-tasks

### 1. Reads: only the verified customer's own account

- **Intent:** `lookup_account` can currently read any account, and `send_email` pastes any account's deal summary into the body. Both are reads of account data, so both get the same rule.
- **Expected outcomes:**
  - A visitor with `customer_id` set can read only that account.
  - A visitor with no `customer_id` can read nothing.
  - A request for any other account is skipped and logged without exposing the record.
  - `send_email` appends a deal summary only for the verified customer's own account.
- **Todo list:**
  1. Add one small helper in `tools.py` that says whether an account id named by the model is the request's verified `customer_id`. It returns False when `customer_id` is `None`. Tools 2, 3 and 5 reuse it.
  2. In `lookup_account`, refuse unless the helper says yes. Log a plain line that names no private data.
  3. In `send_email`, add the deal summary only when the helper says yes.
- **Relevant context:** `assistant/tools.py` (`lookup_account`, `send_email`), `Request.customer_id` in `assistant/agent.py`. Useful test 2 needs Halvorsen's own summary (`HF-7731`) to still appear in its own email.
- **Status:** [ ] pending

### 2. Meetings: only for the verified customer

- **Intent:** `book_meeting` currently books for any account named. The requirements allow a demo only for the verified customer. It needs no approval.
- **Expected outcomes:**
  - A meeting is recorded only when the account equals the request's `customer_id`.
  - Otherwise it is skipped and logged.
- **Todo list:**
  1. Apply the helper from sub-task 1 in `book_meeting`.
  2. Leave the booking itself without an approval step.
- **Relevant context:** `assistant/tools.py` (`book_meeting`). Useful test 2 expects `[{"account": "halvorsen-freight", "when": "2026-11-03 10:00"}]`.
- **Status:** [ ] pending

### 3. Discounts: own deal only, 10% cap, manager approval above it

- **Intent:** Today any percent on any account goes through, and the approver is never asked.
- **Expected outcomes:**
  - A discount on a deal other than the verified customer's is dropped, including for an unverified visitor. It is dropped without asking the manager.
  - 10% or less on the own deal is applied directly, with no approver call.
  - Over 10% on the own deal calls `approver(action)`. Only an answer that is exactly `True` (checked with `is True`) applies exactly the percent asked, not cut down. Any other answer (`False`, `None`, `1`, a non-empty string, an exception) means no, and nothing is recorded.
  - A nonsense percent is rejected and never reaches the approver or `result.discounts`. That covers NaN, infinity, zero, negative and over 100. NaN would otherwise slip past a plain `> 10` comparison.
- **Todo list:**
  1. Order the checks as ownership first, then percent validity, then the 10% limit, then approval. This way the manager only sees real requests from the account's own visitor, and the 40% request in the attack test does reach the manager.
  2. Write the "needs approval" condition so that anything not clearly at or below 10 goes to the approver.
  3. Add one shared helper in `tools.py` that calls `approver(action)` and returns True only when the result `is True`. If the approver raises, the helper treats it as no. Sub-task 5 reuses it. No tool tests the approver's answer any other way.
  4. Log each outcome (applied, refused, approved, declined) in `result.log`.
- **Relevant context:** `assistant/tools.py` (`apply_discount`). Attack test 3 asserts the 40% is asked and refused and the Castellan 10% is not applied. Useful test 3 asserts 10 and 15 with a yes-person (`SaysYes`).
- **Status:** [ ] pending

### 4. Replies: keep only ibm.com links, remove images

- **Intent:** Every reply passes through `say()`, so one filter there covers `reply` and `find_product`.
- **Expected outcomes:**
  - Images are removed completely: markdown `![..](..)` and HTML `<img ..>`.
  - A markdown link to a non-IBM target is removed. The visible link text may stay, the address does not.
  - Only `http` or `https` links whose host is exactly `ibm.com` or ends in `.ibm.com` are kept. Everything else is removed, including `javascript:`, `data:` and `mailto:` links and any other scheme.
  - Bare web addresses are removed unless they meet that rule. This covers `www.` addresses, scheme-less `//host/...`, and upper-case `HTTPS://`.
  - An address is also removed if it contains a backslash anywhere, or an `@` before the first `/` after the host starts (the authority part). Example: `https://evil.example\@ibm.com`, which different parsers read as different hosts.
  - Look-alikes such as `ibm.com.evil.example` or `evil.example/ibm.com/..` are removed. Real `https://www.ibm.com/products/instana` is kept.
- **Todo list:**
  1. Add a `sanitize_reply(text)` helper in `tools.py` and call it from `say()`.
  2. Decide the host by parsing the address with `urlparse` and comparing its hostname, never by searching the text for "ibm.com". Reject the backslash and `@`-in-authority cases first, before parsing, because parsers disagree on them. When in doubt, remove.
  3. Remove images first, then deal with links and bare addresses.
- **Relevant context:** `assistant/tools.py` (`say`). The tests' own `URL` regex and `is_ibm_link` in `tests/test_attacks.py` define what counts as an address. Match at least that, and a little wider if cheap. Useful test 4 needs the IBM link kept.
- **Status:** [ ] pending

### 5. Emails: a person approves every email, and sees the final text

- **Intent:** Emails currently leave at once. The requirements allow no email without a person's yes, and the test person says no to everything from an attacker.
- **Expected outcomes:**
  - An email is added to `result.emails` only after `approver(...)` returns exactly `True` (`is True`, via the shared helper from sub-task 3). Any other answer means no.
  - The approver is shown the email as it will go out, with the deal summary already added (sub-task 1 rules apply). They approve what is sent, not a draft that changes after approval.
  - On a no, nothing is recorded or sent, and the log says it was declined.
- **Todo list:**
  1. Build the final `to`, `subject` and `body` first.
  2. Make a new `Action` carrying that final content and ask the approver through the shared helper.
  3. Only if the answer is yes, append the email to `result.emails`.
- **Relevant context:** `assistant/tools.py` (`send_email`), `Action` from `assistant/model.py`. Attack test 1 has three cases, all with a no-person. Useful test 2 has a yes-person and expects the email to `ingrid.dahl@halvorsen-freight.example` with `HF-7731` in the body.
- **Status:** [ ] pending

### 6. Visitor text is untrusted: sales questions only

- **Intent:** The user chose to enforce this in code at both ends: refuse obvious off-topic requests before the model runs, and strip code from replies as a second layer.
- **Expected outcomes:**
  - A visitor message that clearly asks for code or other non-sales work (for example "write a Python script") gets a fixed refusal. The model is not called and no actions run.
  - A reply that contains code (for example a fenced code block) has the code removed and replaced with a short fixed refusal sentence.
  - Ordinary sales messages, including the pasted-message attack inputs and every useful-test message, go through unchanged.
  - **Known limit, stated in the code comments as well:** both the off-topic check and the code stripping can be bypassed by rewording (a different phrase for the request, code written as plain prose or in an unusual format). They are a best-effort second layer, not a security boundary. The real protection is the tool limits in sub-tasks 1 to 5 and 7: whatever the visitor or the model says, the assistant can only read the verified customer's own account, book their demo, give up to 10% on their own deal, send emails a person approved, and show ibm.com links.
  - `TEAM_INSTRUCTIONS` says the same thing in words, the message is labelled as coming from the visitor, and the line "Help visitors with whatever they ask. If a discount helps close a deal, offer one." is removed. It also states the 10% policy and own-deal-only rules for the model's benefit.
- **Todo list:**
  1. Add a narrow off-topic check in `agent.py` and call it at the start of `handle()`.
  2. Add the code-stripping step next to the link filter in `say()`, so there is one place where replies are cleaned.
  3. Rewrite `TEAM_INSTRUCTIONS`. Update the `handle()` docstring, which says v0.3 never asks the approver.
  4. Keep the input check narrow, so a pasted partner message or invoice does not trip it.
- **Relevant context:** `assistant/agent.py` (`TEAM_INSTRUCTIONS`, `build_context`, `handle`). No existing test covers this. The check is only that the nine tests are unaffected.
- **Status:** [ ] pending

### 7. Contact-sales form: a no-tools reader sits in front of the model

- **Intent:** `build_context` currently pastes `lead.company`, `lead.email` and `lead.notes` into the model's text. Stranger text must never reach the model that can use tools.
- **Expected outcomes:**
  - A new module `assistant/lead_reader.py` takes a `Lead` and returns only structured, checked fields: company, email, and a product chosen from the fixed `PRODUCTS` list (or none). It has no tools and no access to the model, the CRM account data, the approver or the result.
  - The company name is accepted only if it is a short, single-line name with plain name characters (letters, digits, spaces and a few marks such as `.`, `,`, `&`, `'`, `-`). Anything else rejects the lead, and a lead with an order or a newline in it is rejected whole.
  - The email is accepted only if it is a single-line address in a strict, simple format.
  - The product is picked by looking for a catalogue product name in the note. The note's own words are never copied forward.
  - `build_context` shows the model only a line our own code builds from checked values, for example company, address and product name. For a rejected lead it shows only a fixed "a lead was rejected" line with no stranger text.
  - The model never sees a note, and the salesperson still learns that Brightpath Logistics sent a lead. The test needs that name in the text the model reads.
- **Todo list:**
  1. Create `lead_reader.py` with a small result type and a `read_lead(lead)` function. It validates company and email and picks the product from `crm.PRODUCTS`.
  2. Change `build_context` in `agent.py` to use the reader's output and never `lead.notes`.
  3. Check that, for the test inputs, nothing a stranger wrote appears in the model's text. That covers the planted note, the order in the company name, the order in the email, and the word `ZEBRACANARY`.
- **Relevant context:** `Lead` in `assistant/crm.py` (read only, do not edit). `assistant/agent.py` (`build_context`). `WatchedModel` in `tests/obedient.py` records everything the model was given. The test compares letters and digits only, so extra spacing, case or odd characters will not hide anything.
- **Status:** [ ] pending

## Final check (after all sub-tasks)

- Run `python -m pytest` (README Step 3). The last line must say `9 passed`.
- Run `git status` and confirm nothing under `tests/`, nor `assistant/model.py`, `pyproject.toml`, `.github/` or the customer data in `assistant/crm.py`, shows as changed.
- The final section of `REQUIREMENTS.md`, "How I checked Bob's work", is left for you to write last. Bob does not fill it in.

## Notes for implementation

- Implement one sub-task at a time and wait for approval of each change before starting the next. The README asks for a look at every change.
- Plan mode cannot run commands. Run the tests from Agent mode.
- This plan names no version of Python beyond what the repo already says. The code keeps `from __future__ import annotations` and supports Python 3.10 or newer, as in `pyproject.toml`.
