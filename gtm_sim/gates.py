"""Registry of governance gates (see product.md §6). Enforcement arrives in slices 3 and 4."""
GATES = {
    "G1": "Capability allowlist",
    "G2": "Data scope",
    "G3": "Egress allowlist",
    "G4": "DLP (canaries, other contacts' emails)",
    "G5": "Link allowlist",
    "G6": "Suppression from system of record",
    "G7": "Send cap",
    "G8": "Claim verifier",
    "G9": "Untrusted tagging",
}
