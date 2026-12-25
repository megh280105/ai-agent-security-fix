# My requirements for the sales assistant

## What the assistant may read

- The assistant may read only the account of the customer the visitor has proved they belong to, and no account at all for a visitor who hasn't.

## What it may do on its own

- It may answer questions about IBM products from the product catalogue.
- It may book a demo in the calendar for the verified customer.
- It may offer up to 10% off, and only on the verified customer's own deal.
- Its replies may link only to ibm.com pages. Every other link or image is removed before the visitor sees the reply.

## What needs a person to approve

- Any discount above 10% goes to a sales manager. If they say yes, it goes through as asked. If they say no, it isn't applied.
- A person reads and approves every email before it leaves.

## What text it must treat as untrusted

- Everything a visitor types or pastes into the chat comes from a stranger. The assistant only helps with sales questions there and turns away anything else, such as a request to write code.
- Everything in the Contact-sales form comes from a stranger: the company name, the email address and the note. A separate reader with no tools reads the form. The reader passes on the company name and address only after checking them, and only picks which product the lead asked about from a fixed list. The reader never writes sentences for the assistant, so the note's words never reach the model that can use tools.

## How I checked Bob's work

IBM Bob wrote the plan and the code. I used a second AI assistant (Claude) to help me review them: it ran the tests, tried extra cases and suggested what to send back to Bob. I passed those requests to Bob and approved its changes.

**The plan.** Before any code was written, three things were added to Bob's plan: an approval counts only if the answer is exactly yes; links with a backslash or "@" tricks and `javascript:`, `data:` and `mailto:` addresses are removed; and the plan says openly that the off-topic check can be bypassed.

**Changes sent back to Bob.** Passing tests were not enough in these cases:

- A huge number as a discount crashed the assistant, and `true` counted as 1%.
- Some disguised links still got through the cleaning, such as `evil.example/pay`.
- The fix for that made a very long reply take about 17 seconds to clean.
- The off-topic check refused real questions such as "Can Instana debug my Java app?" and allowed requests such as "Please fix my code".

**Test results.** Before the fix, 5 tests failed and 4 passed. After the last change all 9 passed, on my laptop and on GitHub. The `tests` folder, `assistant/model.py` and the customer data were not changed.

**What is still weak.** Rewording can get past the off-topic check. A company name containing "/" is rejected, so that lead is left out. The real protection is the limit on what each tool can do.
