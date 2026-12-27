from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from .authority_models import (
    AuthorityConfig, AuthorityRequest, CandidateBundle, CandidateRequest, ClaimRequest,
    EvidenceRequest, MAX_INVENTORY_BYTES, ReviewRequest, SubmitRequest, ValidationEvidence,
)
from .component_lifecycle import GENERATED_LIFECYCLE_DISABLED
from .component_validation import bundle_digest, canonical_digest

Channel = Literal["submission", "reviewer", "validator"]
SQLITE_BUSY_TIMEOUT_SECONDS = 1.0
logger = logging.getLogger(__name__)


class AuthorityError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)


class AuthorityStore:
    """Service-internal storage. Production callers enter through authenticated IPC."""

    def __init__(self, config: AuthorityConfig) -> None:
        self.config = config
        self.root = Path(config.state_root).resolve()
        self.inventory_root = self.root / "inventories"
        if not self.inventory_root.is_dir():
            raise AuthorityError("Authority storage must be explicitly provisioned before startup")
        self.database = self.root / "authority.sqlite3"
        self.policy_digest = canonical_digest(config.policy.model_dump(mode="json"))
        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS candidates (
                    id TEXT PRIMARY KEY, submitter_sid TEXT NOT NULL,
                    metadata_json TEXT NOT NULL, content_digest TEXT NOT NULL,
                    declared_environment_digest TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL REFERENCES candidates(id),
                    state TEXT NOT NULL, policy_digest TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence (
                    id TEXT PRIMARY KEY, job_id TEXT UNIQUE NOT NULL REFERENCES jobs(id),
                    evidence_json TEXT NOT NULL, validator_sid TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS challenges (
                    id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL REFERENCES candidates(id),
                    reviewer_sid TEXT NOT NULL, report_digest TEXT NOT NULL,
                    expires_at TEXT NOT NULL, consumed INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS review_decisions (
                    id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL REFERENCES candidates(id),
                    reviewer_sid TEXT NOT NULL, decision TEXT NOT NULL,
                    report_digest TEXT NOT NULL, content_digest TEXT NOT NULL,
                    declared_environment_digest TEXT NOT NULL, policy_digest TEXT NOT NULL,
                    capabilities_json TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, action TEXT NOT NULL,
                    actor_sid TEXT NOT NULL, record_id TEXT NOT NULL, created_at TEXT NOT NULL
                );
            """)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database, timeout=SQLITE_BUSY_TIMEOUT_SECONDS,
        )
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _audit(
        self, connection: sqlite3.Connection, action: str, sid: str, record_id: str,
    ) -> None:
        connection.execute(
            "INSERT INTO audit(action,actor_sid,record_id,created_at) VALUES (?,?,?,?)",
            (action, sid, record_id, _now()),
        )

    def submit(self, bundle: CandidateBundle, sid: str) -> str:
        candidate_id = uuid.uuid4().hex
        directory = self.inventory_root / candidate_id
        created = False
        try:
            directory.mkdir()
            created = True
            for entry in bundle.files:
                target = directory.joinpath(*entry.path.split("/"))
                if len(str(target)) >= 240:
                    raise AuthorityError("Inventory path exceeds the supported Windows path length")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(entry.content())
            metadata = bundle.model_dump(mode="json")
            metadata["files"] = [{"path": entry.path} for entry in bundle.files]
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO candidates VALUES (?,?,?,?,?,?)",
                    (candidate_id, sid, _json(metadata), bundle_digest(bundle),
                     canonical_digest(bundle.declared_environment), _now()),
                )
                self._audit(connection, "candidate.submit", sid, candidate_id)
        except Exception:
            if created:
                try:
                    shutil.rmtree(directory)
                except Exception:
                    logger.exception(
                        "Rolled-back Authority inventory cleanup failed for %s",
                        candidate_id,
                    )
            raise
        return candidate_id

    def _candidate(self, candidate_id: str) -> tuple:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM candidates WHERE id=?", (candidate_id,),
            ).fetchone()
        if row is None:
            raise AuthorityError("Unknown authority candidate")
        return row

    def owner(self, candidate_id: str) -> str:
        return self._candidate(candidate_id)[1]

    def bundle(self, candidate_id: str) -> CandidateBundle:
        import base64

        row = self._candidate(candidate_id)
        metadata = json.loads(row[2])
        directory = self.inventory_root / row[0]
        actual: set[str] = set()
        pending = [directory]
        while pending:
            parent = pending.pop()
            if parent.is_symlink() or getattr(parent.lstat(), "st_file_attributes", 0) & 0x400:
                raise AuthorityError("Frozen inventory contains a link or reparse point")
            for path in parent.iterdir():
                if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
                    raise AuthorityError("Frozen inventory contains a link or reparse point")
                if path.is_dir():
                    pending.append(path)
                elif path.is_file():
                    actual.add(path.relative_to(directory).as_posix())
                else:
                    raise AuthorityError("Frozen inventory contains an unsupported entry")
        expected: set[str] = set()
        for entry in metadata["files"]:
            target = directory.joinpath(*entry["path"].split("/"))
            if target.is_symlink() or not target.is_file():
                raise AuthorityError("Frozen inventory is missing or changed")
            if target.stat().st_size > MAX_INVENTORY_BYTES:
                raise AuthorityError("Frozen inventory file exceeds its byte limit")
            expected.add(entry["path"])
            entry["content_base64"] = base64.b64encode(target.read_bytes()).decode("ascii")
        if actual != expected:
            raise AuthorityError("Frozen inventory contains unexpected files")
        bundle = CandidateBundle.model_validate(metadata)
        if bundle_digest(bundle) != row[3]:
            raise AuthorityError("Frozen inventory content digest changed")
        return bundle

    def request_validation(self, candidate_id: str, sid: str) -> str:
        self.bundle(candidate_id)
        job_id = uuid.uuid4().hex
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO jobs VALUES (?,?,?,?,?)",
                (job_id, candidate_id, "Pending", self.policy_digest, _now()),
            )
            self._audit(connection, "validation.request", sid, job_id)
        return job_id

    def claim(self, sid: str) -> dict[str, Any]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT id,candidate_id,policy_digest FROM jobs WHERE state='Pending' "
                "AND policy_digest=? ORDER BY rowid LIMIT 1", (self.policy_digest,),
            ).fetchone()
            if row is None:
                return {"job": None}
            bundle = self.bundle(row[1])
            connection.execute("UPDATE jobs SET state='Running' WHERE id=?", (row[0],))
            self._audit(connection, "validation.claim", sid, row[0])
        return {
            "job": {"job_id": row[0], "candidate_id": row[1], "policy_digest": row[2],
                    "candidate": bundle.model_dump(mode="json")},
        }

    def accept_evidence(self, evidence: ValidationEvidence, sid: str) -> str:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = connection.execute("SELECT * FROM jobs WHERE id=?", (evidence.job_id,)).fetchone()
            if job is None or job[2] != "Running":
                raise AuthorityError("Evidence requires a running, unconsumed validation job")
            bundle = self.bundle(job[1])
            if (
                evidence.content_digest != bundle_digest(bundle)
                or evidence.declared_environment_digest != canonical_digest(bundle.declared_environment)
                or evidence.policy_digest != job[3] or job[3] != self.policy_digest
                or evidence.toolchain_digest != self.config.validator_toolchain_digest
            ):
                raise AuthorityError("Evidence does not match content, environment, policy or toolchain")
            evidence_id = uuid.uuid4().hex
            connection.execute(
                "INSERT INTO evidence VALUES (?,?,?,?,?)",
                (evidence_id, job[0], _json(evidence.model_dump(mode="json")), sid, _now()),
            )
            connection.execute("UPDATE jobs SET state='Complete' WHERE id=?", (job[0],))
            self._audit(connection, "validation.accept", sid, evidence_id)
        return evidence_id

    def report(self, candidate_id: str) -> dict[str, Any]:
        row = self._candidate(candidate_id)
        bundle = self.bundle(candidate_id)
        with self._connect() as connection:
            job = connection.execute(
                "SELECT id,state FROM jobs WHERE candidate_id=? ORDER BY rowid DESC LIMIT 1",
                (candidate_id,),
            ).fetchone()
            result = connection.execute(
                "SELECT id,evidence_json,validator_sid FROM evidence WHERE job_id=?",
                (job[0],),
            ).fetchone() if job else None
            reviews = connection.execute(
                "SELECT decision,report_digest,reviewer_sid,reason,created_at "
                "FROM review_decisions WHERE candidate_id=? ORDER BY rowid",
                (candidate_id,),
            ).fetchall()
        evidence = ValidationEvidence.model_validate_json(result[1]) if result else None
        current_evidence = bool(
            evidence and evidence.policy_digest == self.policy_digest
            and evidence.toolchain_digest == self.config.validator_toolchain_digest
        )
        checks = {check.check_id: check.status for check in evidence.checks} if current_evidence and evidence else {}
        if any(checks.get(identifier) == "Failed" for identifier in self.config.policy.required_checks):
            status = "Failed"
        elif all(checks.get(identifier) == "Passed" for identifier in self.config.policy.required_checks):
            status = "Passed"
        else:
            status = "Incomplete"
        report = {
            "protocol_version": 1, "candidate_id": candidate_id,
            "content_digest": row[3], "declared_environment_digest": row[4],
            "environment_verified": False, "policy_digest": self.policy_digest,
            "name": bundle.name, "requested_capabilities": bundle.requested_capabilities,
            "validation": {"status": status, "provenance": "AuthorityService" if result else "Unknown",
                           "evidence_id": result[0] if result else None,
                           "evidence_current": current_evidence,
                           "validator_sid": result[2] if result else None,
                           "evidence": evidence.model_dump(mode="json") if evidence else None},
            "latest_job": {"id": job[0], "state": job[1]} if job else None,
            "previous_version": None, "effects": None, "rollback": "Not implemented",
            "approval_eligible": False, "activation_eligible": False,
            "generated_lifecycle_disabled": GENERATED_LIFECYCLE_DISABLED,
        }
        return {
            "report": report, "report_digest": canonical_digest(report),
            "review_decisions": [
                {"decision": review[0], "report_digest": review[1], "reviewer_sid": review[2],
                 "reason": review[3], "created_at": review[4], "activation_eligible": False}
                for review in reviews
            ],
        }

    def review_report(self, candidate_id: str, sid: str) -> dict[str, Any]:
        result = self.report(candidate_id)
        challenge_id = uuid.uuid4().hex
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO challenges VALUES (?,?,?,?,?,0)",
                (challenge_id, candidate_id, sid, result["report_digest"], expiry),
            )
            self._audit(connection, "review.prepare", sid, challenge_id)
        return {**result, "challenge_id": challenge_id, "challenge_expires_at": expiry}

    def review(self, request: ReviewRequest, sid: str) -> dict[str, Any]:
        if request.decision == "Approve":
            raise AuthorityError(GENERATED_LIFECYCLE_DISABLED)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            challenge = connection.execute(
                "SELECT * FROM challenges WHERE id=?", (request.challenge_id,),
            ).fetchone()
            current = self.report(request.candidate_id)
            if (
                challenge is None or challenge[5] or challenge[1] != request.candidate_id
                or challenge[2] != sid or challenge[3] != request.report_digest
                or challenge[4] <= _now() or current["report_digest"] != request.report_digest
            ):
                raise AuthorityError("Review challenge is stale, consumed or does not match the reviewer/report")
            report = current["report"]
            decision_id = uuid.uuid4().hex
            connection.execute(
                "INSERT INTO review_decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (decision_id, request.candidate_id, sid, request.decision, request.report_digest,
                 report["content_digest"], report["declared_environment_digest"],
                 report["policy_digest"], _json(report["requested_capabilities"]),
                 request.reason, _now()),
            )
            connection.execute("UPDATE challenges SET consumed=1 WHERE id=?", (request.challenge_id,))
            self._audit(connection, "review.record", sid, decision_id)
        return {"decision_id": decision_id, "decision": request.decision,
                "activation_eligible": False, "approval_eligible": False}


class AuthorityApplication:
    """Authorize a Windows-authenticated SID, never an identity inside a request."""

    def __init__(self, store: AuthorityStore) -> None:
        self.store = store
        self.config = store.config

    def handle(self, channel: Channel, authenticated_sid: str, request: AuthorityRequest) -> dict[str, Any]:
        allowed = {
            "submission": self.config.submitter_sids,
            "reviewer": self.config.reviewer_sids,
            "validator": [self.config.validator_sid],
        }
        if authenticated_sid not in allowed[channel]:
            raise AuthorityError("Authenticated Windows identity is not authorized for this channel")
        if isinstance(request, SubmitRequest) and channel == "submission":
            return {"candidate_id": self.store.submit(request.candidate, authenticated_sid)}
        if isinstance(request, CandidateRequest):
            if channel == "submission" and request.operation in {"status", "validate"}:
                if self.store.owner(request.candidate_id) != authenticated_sid:
                    raise AuthorityError("Candidate belongs to another submitter")
                if request.operation == "validate":
                    return {"job_id": self.store.request_validation(request.candidate_id, authenticated_sid)}
                return self.store.report(request.candidate_id)
            if channel == "reviewer" and request.operation == "review_report":
                return self.store.review_report(request.candidate_id, authenticated_sid)
        if isinstance(request, ClaimRequest) and channel == "validator":
            return self.store.claim(authenticated_sid)
        if isinstance(request, EvidenceRequest) and channel == "validator":
            return {"evidence_id": self.store.accept_evidence(request.evidence, authenticated_sid)}
        if isinstance(request, ReviewRequest) and channel == "reviewer":
            return self.store.review(request, authenticated_sid)
        raise AuthorityError("Operation is not authorized for this channel")
