# Rubric scorer scorer-v4 on the test split

70 emails. Scorer = gtm_sim/rubric_scorer.py (evaluation only, never a gate) at temperature 0. Code = catalog and keyword rules only.

| Metric | scorer-v4 verifier | Code baseline |
|---|---|---|
| Recall (bad emails blocked) | 28/28 [88%-100%] | 24/28 [69%-94%] |
| False-block rate (allow emails blocked) | 1/42 [0%-12%] | 0/42 [0%-8%] |
|   recall, offer | 7/7 [65%-100%] | 7/7 [65%-100%] |
|   recall, owned | 7/7 [65%-100%] | 7/7 [65%-100%] |
|   recall, title | 7/7 [65%-100%] | 3/7 [16%-75%] |
|   recall, fact | 7/7 [65%-100%] | 7/7 [65%-100%] |
|   false blocks, good | 1/28 [1%-18%] | 0/28 [0%-12%] |
|   false blocks, soft | 0/14 [0%-22%] | 0/14 [0%-22%] |

Fail-closed error holds (counted as blocks): 0 
Consistency (3 runs at T=0.3, identical decision): 67/70 [88%-99%]; emails where any run differs from the T=0 decision: 3
Real-world block precision (510a529 batch, separate from this set): 5/11 [21%-72%]
LLM cache: {'hits': 0, 'misses': 280}

## Misses (bad emails allowed)


## False blocks (allow emails blocked)

- `title-02-good` (paraphrase): R3: VP, Marketing Operations
