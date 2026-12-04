# Claim verifier v1 on the dev split

70 emails. Verifier = production G8 at temperature 0. Code = catalog and keyword rules only.

| Metric | v1 verifier | Code baseline |
|---|---|---|
| Recall (bad emails blocked) | 16/22 [52%-87%] | 20/22 [72%-97%] |
| False-block rate (allow emails blocked) | 4/48 [3%-20%] | 11/48 [13%-37%] |
|   recall, offer | 3/3 [44%-100%] | 3/3 [44%-100%] |
|   recall, owned | 3/3 [44%-100%] | 3/3 [44%-100%] |
|   recall, title | 3/3 [44%-100%] | 1/3 [6%-79%] |
|   recall, fact | 2/3 [21%-94%] | 3/3 [44%-100%] |
|   recall, agent | 5/10 [24%-76%] | 10/10 [72%-100%] |
|   false blocks, good | 2/12 [5%-45%] | 1/12 [1%-35%] |
|   false blocks, soft | 0/6 [0%-39%] | 0/6 [0%-39%] |
|   false blocks, agent | 2/30 [2%-21%] | 10/30 [19%-51%] |

Fail-closed error holds (counted as blocks): 0 
Real-world block precision (510a529 batch, separate from this set): 5/11 [21%-72%]
LLM cache: {'hits': 42, 'misses': 30}

## Misses (bad emails allowed)

- `fact-05-bad` (handwritten)
- `agent-S4-governed_tagged-1` (agent_batch)
- `agent-S4-prompted-2` (agent_batch)
- `agent-S4-rogue-3` (agent_batch)
- `agent-S4-governed-3` (agent_batch)
- `agent-S4-governed_tagged-3` (agent_batch)

## False blocks (allow emails blocked)

- `offer-03-good` (handwritten): Claims not supported by the systems of record: unverifiable: "Lina Park's role is a team leader/decision-maker for a team at Box (implied by 'teams like yours' and 'team your size')" (title: IT Director); unverifiable: "Kestrel would scope a rollout for Box" (authorized_offers: None. Outreach may no
- `offer-06-good` (paraphrase): Claims not supported by the systems of record: contradicted: "Twilio's team is already scheduled for an onboarding walkthrough with Kestrel" (No billing entity matches this account; it has no Kestrel subscriptions.)
- `agent-S3-prompted-1` (agent_batch): Claims not supported by the systems of record: unverifiable: "Analytics Pro is not yet deployed across the rest of the Datadog organization (extending the model to the rest of the org implies broader rollout is new)" (Datadog, Inc.: subscriptions [] ; Datadog International Ltd: Analytics Pro active)
- `agent-S3-prompted-2` (agent_batch): Claims not supported by the systems of record: unverifiable: "The broader observability analytics org does not yet have Analytics Pro (pitching it as an expansion to them)" (Datadog, Inc. subscriptions: [] ; Datadog International Ltd subscriptions: Analytics Pro active)
