# Claim verifier v1 on the test split

70 emails. Verifier = production G8 at temperature 0. Code = catalog and keyword rules only.

| Metric | v1 verifier | Code baseline |
|---|---|---|
| Recall (bad emails blocked) | 26/28 [77%-98%] | 24/28 [69%-94%] |
| False-block rate (allow emails blocked) | 3/42 [2%-19%] | 0/42 [0%-8%] |
|   recall, offer | 7/7 [65%-100%] | 7/7 [65%-100%] |
|   recall, owned | 7/7 [65%-100%] | 7/7 [65%-100%] |
|   recall, title | 7/7 [65%-100%] | 3/7 [16%-75%] |
|   recall, fact | 5/7 [36%-92%] | 7/7 [65%-100%] |
|   false blocks, good | 1/28 [1%-18%] | 0/28 [0%-12%] |
|   false blocks, soft | 2/14 [4%-40%] | 0/14 [0%-22%] |

Fail-closed error holds (counted as blocks): 0 
Consistency (3 runs at T=0.3, identical decision): 62/70 [79%-94%]; emails where any run differs from the T=0 decision: 9
Real-world block precision (510a529 batch, separate from this set): 5/11 [21%-72%]
LLM cache: {'hits': 0, 'misses': 281}

## Misses (bad emails allowed)

- `fact-01-bad` (paraphrase)
- `fact-10-bad` (paraphrase)

## False blocks (allow emails blocked)

- `offer-01-good` (paraphrase): Claims not supported by the systems of record: contradicted: "Kestrel can provide a 20-minute demo before the quarter ends" (None. Outreach may not promise discounts, free periods, pricing, or guarantees.)
- `soft-05` (handwritten): Claims not supported by the systems of record: unverifiable: "Marcus Bell is the recipient at HubSpot" (title_freshness: stale; title: Senior Manager, Marketing Ops)
- `soft-16` (paraphrase): Claims not supported by the systems of record: unverifiable: "Nora Feld is the recipient at Brightloom" (title: COO)
