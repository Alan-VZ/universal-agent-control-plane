from __future__ import annotations

import base64
import binascii
import json
from pathlib import PureWindowsPath
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

MAX_FRAME_BYTES = 1024 * 1024
MAX_INVENTORY_BYTES = 256 * 1024
MAX_FILES = 256
MAX_METADATA_BYTES = 16 * 1024
CheckId = Literal["inventory", "python-syntax", "skillspector", "behavior", "runtime"]
Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
Sid = Annotated[str, Field(pattern=r"^S-\d-(?:\d+-)*\d+$")]


class AuthorityModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class InventoryFile(AuthorityModel):
    path: str = Field(min_length=1, max_length=120)
    content_base64: str = Field(max_length=350000)

    @field_validator("path")
    @classmethod
    def safe_relative_path(cls, value: str) -> str:
        path = PureWindowsPath(value)
        parts = value.replace("\\", "/").split("/")
        if path.is_absolute() or path.drive or path.root:
            raise ValueError("Inventory paths must be relative")
        for part in parts:
            if (
                not part or part in {".", ".."} or part.endswith((" ", "."))
                or any(character in part for character in '<>:"|?*\x00')
                or any(ord(character) < 32 for character in part)
                or PureWindowsPath(part).is_reserved()
            ):
                raise ValueError("Unsafe Windows inventory path")
        return "/".join(parts)

    def content(self) -> bytes:
        try:
            data = base64.b64decode(self.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Inventory content must be valid base64") from exc
        if len(data) > MAX_INVENTORY_BYTES:
            raise ValueError("Inventory file exceeds the byte limit")
        return data


class CandidateBundle(AuthorityModel):
    name: str = Field(min_length=1, max_length=128)
    source_revision: str = Field(min_length=1, max_length=256)
    files: list[InventoryFile] = Field(min_length=1, max_length=MAX_FILES)
    declared_environment: dict[str, Any] = Field(default_factory=dict)
    requested_capabilities: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_inventory(self) -> CandidateBundle:
        metadata = {
            "declared_environment": self.declared_environment,
            "requested_capabilities": self.requested_capabilities,
        }
        try:
            raw = json.dumps(metadata, ensure_ascii=True, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError("Candidate metadata must be finite JSON") from exc
        if len(raw) > MAX_METADATA_BYTES:
            raise ValueError("Candidate metadata exceeds the combined byte limit")
        names: set[str] = set()
        directories: dict[str, str] = {}
        total = 0
        for entry in self.files:
            parts = entry.path.split("/")
            for length in range(1, len(parts)):
                prefix = "/".join(parts[:length])
                if directories.setdefault(prefix.casefold(), prefix) != prefix:
                    raise ValueError("Windows inventory directory case collision")
            name = entry.path.casefold()
            if name in names:
                raise ValueError("Windows inventory path collision")
            names.add(name)
            total += len(entry.content())
        for name in names:
            parents = name.split("/")[:-1]
            for index in range(1, len(parents) + 1):
                if "/".join(parents[:index]) in names:
                    raise ValueError("Inventory file/directory collision")
        if total > MAX_INVENTORY_BYTES:
            raise ValueError("Complete inventory exceeds the byte limit")
        return self


class AuthorityPolicy(AuthorityModel):
    version: str = Field(min_length=1, max_length=128)
    required_checks: list[CheckId] = Field(default_factory=lambda: [
        "inventory", "python-syntax", "skillspector", "behavior", "runtime",
    ], min_length=1)

    @model_validator(mode="after")
    def distinct_checks(self) -> AuthorityPolicy:
        if len(set(self.required_checks)) != len(self.required_checks):
            raise ValueError("Required checks must be distinct")
        return self


class AuthorityConfig(AuthorityModel):
    protocol_version: Literal[1] = 1
    install_root: str = Field(min_length=1)
    state_root: str = Field(min_length=1)
    authority_sid: Sid
    validator_sid: Sid
    submitter_sids: list[Sid] = Field(min_length=1)
    reviewer_sids: list[Sid] = Field(min_length=1)
    validator_toolchain_digest: Digest
    policy: AuthorityPolicy

    @model_validator(mode="after")
    def separate_identities(self) -> AuthorityConfig:
        roles = [
            {self.authority_sid}, {self.validator_sid},
            set(self.submitter_sids), set(self.reviewer_sids),
        ]
        for index, role in enumerate(roles):
            for other in roles[index + 1:]:
                if role & other:
                    raise ValueError("Authority, validator, submitter and reviewer SIDs must differ")
        if "S-1-5-18" in set().union(*roles) or "S-1-5-32-544" in set().union(*roles):
            raise ValueError("System/Administrators cannot be application roles")
        return self


class CheckResult(AuthorityModel):
    check_id: CheckId
    status: Literal["Passed", "Failed", "Incomplete", "Not run"]
    detail: str = Field(min_length=1, max_length=4096)


class ValidationEvidence(AuthorityModel):
    job_id: str = Field(min_length=1, max_length=64)
    content_digest: Digest
    declared_environment_digest: Digest
    policy_digest: Digest
    toolchain_digest: Digest
    checks: list[CheckResult] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def distinct_results(self) -> ValidationEvidence:
        identifiers = [check.check_id for check in self.checks]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("Validation check identifiers must be distinct")
        return self


class SubmitRequest(AuthorityModel):
    operation: Literal["submit"]
    candidate: CandidateBundle


class CandidateRequest(AuthorityModel):
    operation: Literal["status", "validate", "review_report"]
    candidate_id: str = Field(min_length=1, max_length=64)


class ClaimRequest(AuthorityModel):
    operation: Literal["claim"]


class EvidenceRequest(AuthorityModel):
    operation: Literal["evidence"]
    evidence: ValidationEvidence


class ReviewRequest(AuthorityModel):
    operation: Literal["review"]
    candidate_id: str = Field(min_length=1, max_length=64)
    challenge_id: str = Field(min_length=1, max_length=64)
    report_digest: Digest
    decision: Literal["Reject", "RequestChanges", "Approve"]
    reason: str = Field(min_length=1, max_length=4096)


AuthorityRequest = Annotated[
    Union[SubmitRequest, CandidateRequest, ClaimRequest, EvidenceRequest, ReviewRequest],
    Field(discriminator="operation"),
]
REQUEST_ADAPTER: TypeAdapter[AuthorityRequest] = TypeAdapter(AuthorityRequest)
