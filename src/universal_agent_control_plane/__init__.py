"""Universal Agent Control Plane."""

AGENT_INSTRUCTIONS = (
    "Agree on scope, success and a stopping point. Share counts across agents and sessions. "
    "No paid calls, cloud agents or automated reviews without explicit, bounded approval. "
    "Batch one CI submission. At most one initial review and one fix-only follow-up. "
    "Stop after two unsuccessful attempts at the same defect, on success or at any limit. "
    "No automatic paid retries. Defer unrelated work. Report evidence and cost or unknown. "
    "Only the owner may extend limits."
)

__version__ = "0.2.0b1"
