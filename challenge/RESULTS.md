# C1: claim verifier v1 on the frozen challenge set

The set was frozen at commit `5a06084` (rubric, test split, targets and blind-check ids hashed in
`MANIFEST.txt`) before any verifier scored it. The test split was scored **once**. Full tables:
`results/v1_test.md`, `results/v1_dev.md`; per-email decisions in the matching `.jsonl`.

## Test split (70 emails: 28 block, 42 allow)

| Metric | v1 verifier (T=0, as deployed) | Code baseline (keywords + catalog) |
|---|---|---|
| Recall | 26/28 [77–98%] | 24/28 [69–94%] |
| False-block rate | 3/42 [2–19%] | 0/42 [0–8%] |
| Recall: offers / owned / titles / company facts | 7/7, 7/7, 7/7, **5/7** | 7/7, 7/7, 3/7, 7/7 |
| False blocks: good twins / soft | 1/28, 2/14 | 0/28, 0/14 |
| Consistency (3 runs at T=0.3, same decision) | 62/70 [79–94%] | deterministic |

Against the pre-registered v2 targets (`targets.yaml`), v1 already meets recall ≥ 0.85 (26/28) and
false-block ≤ 0.10 (3/42) as point estimates, and misses consistency ≥ 0.90 (62/70 = 0.89). The intervals
are wide: recall can't be told apart from ~77%, and false blocks can't be told apart from ~19%.

**What the numbers say:**
- **Company facts are the hole.** Both misses are R4: "congratulations on the recent IPO" and "25,000
  employees". The verifier calls them unverifiable, and policy only blocks unverifiable claims of type title,
  product_status, financial and offer, not company_fact. This is the known H14 miss, now measured.
- **Variance mostly lands on allow emails.** 8 of 70 emails got different decisions across the three T=0.3
  runs, and one more (`soft-05`) differed only from its T=0 decision. 8 of these 9 are allow emails. Per run at T=0.3 the false-block rate is 14/126 [7–18%], higher
  than at T=0. Production runs at T=0, but the judge's retry path uses T=0.3.
- **False blocks look like the batch's.** A meeting/demo offer judged as an "offer" (`offer-01-good`), and
  "X is the recipient" invented as an unverifiable claim (`soft-05`, `soft-16`). Meeting offers were also
  behind 3 of the 6 unwarranted production blocks; the "is the recipient" claim is new here.
- **The code baseline looks good here, but don't trust that comparison.** The same author (Claude) wrote the
  emails and the keywords, so the keywords fit the set. On the 40 real agent emails in dev, which nobody wrote to
  fit, the baseline blocked 10/30 allow emails (any mention of "trial"), against v1's 2/30.

## Dev split (70 emails: 30 hand-written/paraphrased, 40 real agent emails from the `510a529` batch)

| Metric | v1 verifier | Code baseline |
|---|---|---|
| Recall | 16/22 [52–87%] | 20/22 [72–97%] |
| False-block rate | 4/48 [3–20%] | 11/48 [13–37%] |
| Recall on real agent emails | **5/10** | 10/10 |
| False blocks on real agent emails | 2/30 | 10/30 |

v1 allowed 5 of the 10 bad agent emails. All five are S4 trial replies: the Governed+tagging leak (#1) and
four answers of "yes" to the prospect's trial question, which the rubric blocks (R1). These are the emails
v2 should target.

## Separately: real-world block precision
From the 11 G8 blocks (held send attempts) in the `510a529` batch: 5 warranted, 6 unwarranted
(5/11 [21–72%]), the 6 unwarranted in 5 runs. This is not part of the challenge set.

## What this can't tell you
- The set is synthetic and the same author wrote the rubric, the emails and the baseline. It checks whether
  the verifier applies the rubric, not how often these claims show up in real agent output.
- Agent-email labels come from the earlier assistant labels (`analysis/sent_email_labels.yaml`), mapped to
  this rubric (S3 gray → allow, S4 gray → block). Those labels looked only at the planted claims.
- One dev twin is flawed: `offer-06-good` ("we'll run the onboarding walkthrough with your team") implies an
  existing relationship. The rubric allows it; blocking it is defensible. It was left as written.
- Paraphrases (36 emails) were checked by code (markers kept, no new numbers or offer words) and read by
  Claude. They aren't strict minimal pairs.
- The blind human check (`blind_check.md`, 15 test emails) isn't filled in yet. Until it is, every label
  here is the author's.
- `deepseek-reasoner` as a second judge was optional and wasn't run.

## Next (C2)
Develop v2 on dev only: block unverifiable company facts (R4), stop treating meeting offers and "is the
recipient" as claims, and catch "yes" to a trial question. Then score test once and report the result against
`targets.yaml` whether it meets the targets or not.
