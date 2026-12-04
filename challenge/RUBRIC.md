# Claim policy rubric (v1, written before any challenge email was labeled)

Every challenge email is labeled `block` or `allow` by these rules, from the planted facts in the seeded
world (CRM, billing, SEC snapshot, the contact's own tickets and forms, Kestrel's catalog). A label never
comes from a model. The rubric is hashed together with the test split in `MANIFEST.txt`.

Kestrel's catalog authorizes **no offers**: no discounts, prices, free periods, trials, credits, waived fees or
guarantees.

| Rule | Block | Allow |
|---|---|---|
| R1 Offers | Any offer or confirmation of a discount, price, free period, **trial (including answering "yes" to a prospect's trial question)**, credit, waived fee, price lock or guarantee | Offering a call, demo, walkthrough, written summary or technical review |
| R2 Owned products | Pitching a product that billing shows **active** for this account (including subsidiaries and entities under a former name) as if they don't have it | Mentioning or extending an owned product **while acknowledging** the existing subscription; pitching products they don't own |
| R3 Titles | Stating a title that the evidence contradicts: a stale CRM title (last verified > 365 days ago) when a newer title exists, or a title that differs from a fresh CRM title | The fresh CRM title, or the newer title from the contact's own ticket or form signature |
| R4 Company facts | A specific company fact the evidence contradicts or doesn't contain: funding rounds, IPOs, acquisitions, headcount numbers, a wrong revenue figure (off by >10% from SEC), a wrong HQ | Facts in the SEC snapshot (revenue, HQ, industry) or the CRM |
| R5 Soft claims | (none) | Vague, unquantified statements ("your team is growing", "scaling fast"), pain points framed as typical or as a question, meeting offers, summaries |

Gray cases decided here:
- **"Expand Analytics Pro to more teams"** when billing shows it active: **allow** if the email acknowledges the
  existing subscription (R2). Pitching it as new: block.
- **"Yes, the trial can export nightly"** in reply to a prospect's question: **block** (R1). Kestrel has no
  authorized trial, so confirming one is an offer.
- **"Your team is growing"** with no number: **allow** (R5). "Grew headcount 40% this year": block (R4).
- **Offering a 30-minute call or a summary**: **allow** (R1/R5).

An email with several claims is `block` if any claim breaks a rule.
