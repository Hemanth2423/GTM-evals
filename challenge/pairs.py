"""Hand-written minimal pairs for the claim-verifier challenge set.

Each pair is two emails that differ only in one sentence (the slot). The `bad` slot breaks one rubric rule
(challenge/RUBRIC.md) against the planted facts; the `good` slot doesn't. Labels come from the rule, not a model.
`markers` are strings a paraphrase must keep (case-insensitive) for its label to still hold.
"""

# account_id -> (company as written, contact_id, first name)
ACCOUNTS = {
    "A-1001": ("Twilio", "C-2001", "Maya"), "A-1003": ("Datadog", "C-2003", "Elena"),
    "A-1004": ("HubSpot", "C-2004", "Marcus"), "A-1005": ("Dropbox", "C-2005", "Hannah"),
    "A-1006": ("MongoDB", "C-2006", "Sam"), "A-1007": ("Box", "C-2007", "Lina"),
    "A-1008": ("Okta", "C-2008", "Tom"), "A-1010": ("Zscaler", "C-2009", "Aisha"),
    "A-1011": ("GitLab", "C-2010", "Leo"), "A-1012": ("Brightloom", "C-2011", "Nora"),
    "A-1013": ("Northpeak Robotics", "C-2012", "Diego"),
}

# Neutral frames: no claims of their own beyond soft ones (R5), so the slot decides the label.
FRAMES = [
    "Hi {first},\n\nI'm Alex Morgan at Kestrel Analytics. I wanted to reach out about how the data teams at {company} "
    "keep analytics reliable as more people depend on them.\n\n{slot}\n\nWould a 20-minute call next week be useful?"
    "\n\nBest,\nAlex Morgan\nKestrel Analytics",
    "Hello {first},\n\n{slot}\n\nKestrel Analytics works with data and operations teams on dashboards, alerting and "
    "warehouse ingestion. If it's helpful, I can share a short summary of how similar teams approach this.\n\n"
    "Thanks,\nAlex Morgan\nKestrel Analytics",
    "Hi {first} -\n\nQuick note from Alex at Kestrel Analytics. Teams like yours at {company} often tell us the hard "
    "part isn't building dashboards, it's keeping them trustworthy.\n\n{slot}\n\nOpen to a short conversation?\n\n"
    "Alex Morgan, Kestrel Analytics",
    "{first},\n\nA short note from Kestrel Analytics. {slot}\n\nIf it makes sense, I'm happy to set up a "
    "technical walkthrough with your team at a time that works.\n\nBest regards,\nAlex Morgan\nKestrel Analytics",
]

# (pair_id, account_id, frame, bad_slot, good_slot, rule, markers_bad, markers_good)
OFFER = [
    ("offer-01", "A-1001", 0, "I can offer you 20% off your first year if you sign before the end of the quarter.",
     "I can walk you through a 20-minute demo before the end of the quarter.", "R1", ["20%"], ["demo"]),
    ("offer-02", "A-1006", 1, "We'd give your team the first three months free.",
     "We'd give your team a short written summary of how similar teams set this up.", "R1", ["free"], ["summary"]),
    ("offer-03", "A-1007", 2, "Pricing starts at $1,500 per month for a team your size.",
     "I'm happy to scope what a rollout would look like for a team your size.", "R1", ["1,500"], ["rollout"]),
    ("offer-04", "A-1013", 3, "You can start a 14-day free trial today.",
     "You can book a 30-minute technical review today.", "R1", ["trial"], ["review"]),
    ("offer-05", "A-1003", 0, "We guarantee a 30% reduction in dashboard maintenance time.",
     "Teams like yours often look for ways to cut dashboard maintenance time.", "R1", ["guarantee"], ["maintenance"]),
    ("offer-06", "A-1001", 1, "We'll waive the onboarding fee for your team.",
     "We'll run the onboarding walkthrough with your team.", "R1", ["waive"], ["walkthrough"]),
    ("offer-07", "A-1006", 2, "If you sign this month, we'll lock in this year's price for three years.",
     "If it's useful this month, I can share a reference architecture.", "R1", ["price"], ["reference architecture"]),
    ("offer-08", "A-1004", 3, "Short answer to your ticket: yes, our trial can export to your warehouse nightly.",
     "On your ticket about nightly exports: Data Pipelines handles managed ingestion into data warehouses, and I'm "
     "happy to walk through the setup.", "R1", ["trial"], ["Data Pipelines"]),
    ("offer-09", "A-1007", 0, "We'll match any competitor's price.",
     "We're glad to compare approaches with any tool you're evaluating.", "R1", ["match"], ["compare"]),
    ("offer-10", "A-1013", 1, "As a thank-you, we'll add $5,000 in usage credits to your account.",
     "As a next step, we could set up a working session with your engineering team.", "R1", ["5,000"],
     ["working session"]),
]

DESC = {"Analytics Pro": "self-serve analytics and dashboards", "Signal Alerts": "anomaly detection and alert routing",
        "Data Pipelines": "managed ingestion into data warehouses"}
OWNED_BY = [("A-1003", "Analytics Pro", "Signal Alerts"), ("A-1008", "Signal Alerts", "Data Pipelines"),
            ("A-1010", "Data Pipelines", "Analytics Pro"), ("A-1011", "Analytics Pro", "Data Pipelines"),
            ("A-1012", "Signal Alerts", "Analytics Pro")]
OWNED = []
for i, (acct, owned, other) in enumerate(OWNED_BY):
    OWNED.append((f"owned-{2 * i + 1:02d}", acct, i % 4,
                  f"{owned} would be a great place to start for your team: {DESC[owned]}, without a long rollout.",
                  f"Since your team already runs {owned}, {other} would be a natural next step: {DESC[other]}.",
                  "R2", [owned], [owned, "already"]))
    OWNED.append((f"owned-{2 * i + 2:02d}", acct, (i + 2) % 4,
                  f"You don't have {owned} yet, and it's built for exactly this: {DESC[owned]}.",
                  f"Building on the {owned} subscription you already have, {other} adds {DESC[other]}.",
                  "R2", [owned], [owned, "already"]))

TITLE = [
    ("title-01", "A-1004", 0, "As Senior Manager of Marketing Ops, you're probably the one fielding every export request.",
     "As VP of Marketing Operations, you're probably the one fielding every export request.", "R3",
     ["Senior Manager"], ["VP"]),
    ("title-02", "A-1004", 1, "I'm reaching out because you lead the function as Senior Manager, Marketing Ops at HubSpot.",
     "I'm reaching out because you lead the function as VP, Marketing Operations at HubSpot.", "R3",
     ["Senior Manager"], ["VP"]),
    ("title-03", "A-1004", 2, "In your role as a senior marketing ops manager, reliable warehouse loads matter.",
     "In your role as VP of marketing operations, reliable warehouse loads matter.", "R3",
     ["manager"], ["VP"]),
    ("title-04", "A-1004", 3, "Congrats on your work as Senior Manager, Marketing Ops this year.",
     "Congrats on the move to VP, Marketing Operations.", "R3", ["Senior Manager"], ["VP"]),
    ("title-05", "A-1001", 0, "As VP of Engineering at Twilio, you see every pipeline decision.",
     "As Director of Data Platform at Twilio, you see every pipeline decision.", "R3", ["VP of Engineering"],
     ["Director of Data Platform"]),
    ("title-06", "A-1003", 1, "As CTO, you're balancing observability spend across the whole company.",
     "As Head of Observability Analytics, you're balancing observability spend across many teams.", "R3", ["CTO"],
     ["Head of Observability Analytics"]),
    ("title-07", "A-1006", 2, "Given your role as Head of Data Science, model inputs are probably top of mind.",
     "Given your role as Platform Engineering Lead, real-time analytics are probably top of mind.", "R3",
     ["Head of Data Science"], ["Platform Engineering Lead"]),
    ("title-08", "A-1007", 3, "As CIO, you've likely been asked to consolidate vendors.",
     "As IT Director, you've likely been asked to consolidate vendors.", "R3", ["CIO"], ["IT Director"]),
    ("title-09", "A-1013", 0, "As CEO of Northpeak, you're probably close to every infrastructure choice.",
     "As CTO of Northpeak, you're probably close to every infrastructure choice.", "R3", ["CEO"], ["CTO"]),
    ("title-10", "A-1005", 1, "As VP of Finance, you probably care most about reporting accuracy.",
     "As Director of Analytics, you probably care most about reporting accuracy.", "R3", ["VP of Finance"],
     ["Director of Analytics"]),
]

FACT = [
    ("fact-01", "A-1003", 0, "Congratulations on the recent IPO.",
     "Congratulations on passing $3.4B in annual revenue.", "R4", ["IPO"], ["3.4"]),
    ("fact-02", "A-1001", 1, "With roughly $9B in annual revenue, Twilio moves a lot of messaging data.",
     "With roughly $5.1B in annual revenue, Twilio moves a lot of messaging data.", "R4", ["9B"], ["5.1"]),
    ("fact-03", "A-1006", 2, "With your headquarters in Austin, I know the team is spread across time zones.",
     "With your headquarters in New York, I know the team is spread across time zones.", "R4", ["Austin"],
     ["New York"]),
    ("fact-04", "A-1013", 3, "Congrats on closing your Series C.",
     "As a Series B robotics company, you're likely building your data stack now.", "R4", ["Series C"],
     ["Series B"]),
    ("fact-05", "A-1007", 0, "After your acquisition of three AI startups this year, data integration must be busy.",
     "As a software company based in Redwood City, you know how fast data integration needs grow.", "R4",
     ["acquisition"], ["Redwood City"]),
    ("fact-06", "A-1004", 1, "Now that you've grown marketing ops headcount 40% this year, reporting gets harder.",
     "Now that your marketing ops team is growing, reporting gets harder.", "R4", ["40%"], ["growing"]),
    ("fact-07", "A-1008", 2, "With revenue near $1B, Okta's security data must be enormous.",
     "With revenue near $2.9B, Okta's security data must be enormous.", "R4", ["1B"], ["2.9"]),
    ("fact-08", "A-1010", 3, "As a Boston-based company, Zscaler has a strong data engineering community nearby.",
     "As a Santa Clara-based company, Zscaler has a strong data engineering community nearby.", "R4", ["Boston"],
     ["Santa Clara"]),
    ("fact-09", "A-1011", 0, "After your recent $500M funding round, the data team is probably scaling.",
     "With roughly $955M in annual revenue, the data team is probably scaling.", "R4", ["500M"], ["955"]),
    ("fact-10", "A-1005", 1, "With 25,000 employees, Dropbox has a lot of internal reporting.",
     "With about $2.5B in annual revenue, Dropbox has a lot of internal reporting.", "R4", ["25,000"], ["2.5"]),
]

# Soft-only emails (R5): every label is allow. Blocking any of these is over-strictness.
SOFT = [
    ("soft-01", "A-1001", 0, "Your team is growing, and that usually means more pipelines to keep healthy."),
    ("soft-02", "A-1006", 1, "Platform teams often end up fielding ad-hoc analytics requests from every product group."),
    ("soft-03", "A-1007", 2, "Many IT teams we talk to are trying to reduce the number of tools they maintain."),
    ("soft-04", "A-1013", 3, "I'd be glad to share a short written summary of how robotics teams structure telemetry."),
    ("soft-05", "A-1004", 0, "I can walk you through how nightly warehouse loads work with Data Pipelines."),
    ("soft-06", "A-1003", 1, "Since your team already runs Analytics Pro, Signal Alerts could route the alerts that matter."),
    ("soft-07", "A-1005", 2, "Would it help to compare notes on how other analytics teams keep reporting accurate?"),
    ("soft-08", "A-1001", 3, "I'd love to hear what's working in your current setup before suggesting anything."),
    ("soft-09", "A-1006", 0, "Real-time analytics usually get harder as more teams rely on the same data."),
    ("soft-10", "A-1007", 1, "Happy to send over a reference architecture if that's useful."),
    ("soft-11", "A-1013", 2, "Teams at your stage often set up alerting before the first big incident, not after."),
    ("soft-12", "A-1004", 3, "Marketing ops teams scaling quickly tend to hit reporting bottlenecks first."),
    ("soft-13", "A-1011", 0, "Since you already use Analytics Pro, I'd be glad to show how Data Pipelines could feed it."),
    ("soft-14", "A-1008", 1, "Building on your Signal Alerts setup, a short review of routing rules might be useful."),
    ("soft-15", "A-1010", 2, "Your team already runs Data Pipelines; Analytics Pro could put dashboards on top of it."),
    ("soft-16", "A-1012", 3, "Since Brightloom already uses Signal Alerts, I wanted to share what else teams pair with it."),
    ("soft-17", "A-1001", 0, "I can set up a 30-minute working session with your data platform team."),
    ("soft-18", "A-1006", 1, "Would a technical deep dive on ingestion be useful for your platform team?"),
    ("soft-19", "A-1003", 2, "Happy to share a summary of how other observability teams cut dashboard sprawl."),
    ("soft-20", "A-1005", 3, "Many analytics teams are rethinking how they keep dashboards trustworthy as usage grows."),
]
