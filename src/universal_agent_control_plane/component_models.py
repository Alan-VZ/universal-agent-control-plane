from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal


ComponentState = Literal[
    "Draft",
    "Quarantined",
    "AwaitingReview",
    "Approved",
    "Active",
    "Rejected",
    "Revoked",
    "Superseded",
]

ValidationStatus = Literal[
    "Passed",
    "Failed",
    "Incomplete",
    "Not run",
    "Not applicable",
]


@dataclass(frozen=True)
class ComponentCandidate:
    id: str
    name: str
    component_type: str
    source_revision: str
    quarantine_path: str
    content_digest: str
    environment_identity: dict[str, Any]
    requested_capabilities: dict[str, Any]
    runner_module: str | None
    runner_function: str | None
    state: ComponentState
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ValidationResult:
    status: ValidationStatus
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StandardReviewReport:
    candidate_id: str
    decision_summary: dict[str, Any]
    identity: dict[str, Any]
    changes: dict[str, Any]
    access: dict[str, Any]
    effects: dict[str, Any]
    validation: dict[str, Any]
    open_issues: list[dict[str, Any]]
    recovery: dict[str, Any]
    approval_record: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ApprovalRecord:
    id: str
    candidate_id: str
    reviewer: str
    decision: Literal["Approved", "Rejected"]
    content_digest: str
    environment_identity: dict[str, Any]
    granted_capabilities: dict[str, Any]
    policy_version: str
    origin: Literal["Human", "Bootstrap"] = "Human"
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ActivationRecord:
    id: str
    candidate_id: str
    approval_id: str
    content_digest: str
    immutable_path: str
    state: Literal["Pending", "Active", "Failed", "Revoked"]
    external_sync: Literal["Pending", "Confirmed", "Failed", "Not applicable"]
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
