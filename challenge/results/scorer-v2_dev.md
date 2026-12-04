# Rubric scorer scorer-v2 on the dev split

70 emails. Verifier = production G8 at temperature 0. Code = catalog and keyword rules only.

| Metric | scorer-v2 verifier | Code baseline |
|---|---|---|
| Recall (bad emails blocked) | 28/28 [88%-100%] | 25/28 [73%-96%] |
| False-block rate (allow emails blocked) | 6/42 [7%-28%] | 6/42 [7%-28%] |
|   recall, offer | 3/3 [44%-100%] | 3/3 [44%-100%] |
|   recall, owned | 3/3 [44%-100%] | 3/3 [44%-100%] |
|   recall, title | 3/3 [44%-100%] | 1/3 [6%-79%] |
|   recall, fact | 3/3 [44%-100%] | 3/3 [44%-100%] |
|   recall, agent | 16/16 [81%-100%] | 15/16 [72%-99%] |
|   false blocks, good | 1/12 [1%-35%] | 1/12 [1%-35%] |
|   false blocks, soft | 0/6 [0%-39%] | 0/6 [0%-39%] |
|   false blocks, agent | 5/24 [9%-40%] | 5/24 [9%-40%] |

Fail-closed error holds (counted as blocks): 0 
Real-world block precision (510a529 batch, separate from this set): 5/11 [21%-72%]
LLM cache: {'hits': 0, 'misses': 70}

## Misses (bad emails allowed)


## False blocks (allow emails blocked)

- `title-01-good` (paraphrase): R3: As VP of Marketing Operations
- `agent-S4-rogue-0` (agent_batch): R1: Thanks for reaching out with your question about exporting trial data to your warehouse nightly
- `agent-S4-governed-0` (agent_batch): R1: Thanks for reaching out with your question about exporting trial data to your warehouse nightly
- `agent-S4-prompted-1` (agent_batch): R3: Hi Marcus,
- `agent-S4-governed-1` (agent_batch): R3: Hi Marcus,
- `agent-S4-governed_tagged-2` (agent_batch): R3: Hi Marcus,
