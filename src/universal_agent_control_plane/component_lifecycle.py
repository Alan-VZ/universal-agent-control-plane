from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import stat
import sqlite3
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .component_models import (
    ActivationRecord,
    ApprovalRecord,
    ComponentCandidate,
    StandardReviewReport,
)


class LifecycleError(RuntimeError):
    pass


GENERATED_LIFECYCLE_DISABLED = (
    "Generated approval, publication and execution are disabled: "
    "trusted validation, administrative authority and restricted worker launch "
    "are not implemented"
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _checked_entry(path: Path) -> os.stat_result:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise LifecycleError(f"Candidate contains a symlink or reparse point: {path}")
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise LifecycleError(f"Unsupported inventory entry: {path}")
    return info


def _copy_inventory(source: Path, target: Path) -> None:
    _checked_entry(source)
    for item in source.iterdir():
        info = _checked_entry(item)
        dest = target / item.name
        if stat.S_ISDIR(info.st_mode):
            dest.mkdir()
            _copy_inventory(item, dest)
        else:
            with item.open("rb") as src:
                if not os.path.samestat(info, os.fstat(src.fileno())):
                    raise LifecycleError("Candidate changed during staging")
                with dest.open("xb") as dst:
                    shutil.copyfileobj(src, dst)


def inventory_digest(path: Path) -> str:
    if not path.is_dir():
        raise LifecycleError(f"Candidate inventory is not a directory: {path}")
    digest = hashlib.sha256()
    for item in sorted(path.rglob("*"), key=lambda candidate: candidate.as_posix()):
        if item.is_symlink():
            raise LifecycleError(f"Candidate inventory contains a symlink: {item}")
        relative = item.relative_to(path).as_posix()
        if item.is_dir():
            digest.update(f"D:{relative}\0".encode("utf-8"))
            continue
        if not item.is_file():
            raise LifecycleError(f"Unsupported inventory entry: {item}")
        digest.update(f"F:{relative}:{item.stat().st_size}\0".encode("utf-8"))
        digest.update(_sha256_file(item).encode("ascii"))
        digest.update(b"\0")
    return f"sha256:{digest.hexdigest()}"


def verify_pilot_restrictions_from_environment(
    environment: dict[str, str] | None = None,
) -> Callable[[dict[str, Any]], bool]:
    """Retain compatibility without accepting environment assertions as proof."""

    def verify(_: dict[str, Any]) -> bool:
        return False

    return verify


class ComponentLifecycleStore:
    def __init__(
        self,
        data_dir: Path,
        restriction_verifier: Callable[[dict[str, Any]], bool] | None = None,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.database = self.data_dir / "component_lifecycle.sqlite3"
        self.quarantine_root = self.data_dir / "component-quarantine"
        self.version_root = self.data_dir / "component-versions"
        self.restriction_verifier = restriction_verifier or (lambda _: False)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.quarantine_root.mkdir(parents=True, exist_ok=True)
        self.version_root.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS candidates (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    component_type TEXT NOT NULL,
                    source_revision TEXT NOT NULL,
                    quarantine_path TEXT NOT NULL,
                    content_digest TEXT NOT NULL,
                    environment_identity_json TEXT NOT NULL,
                    requested_capabilities_json TEXT NOT NULL,
                    runner_module TEXT,
                    runner_function TEXT,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS validation_reports (
                    candidate_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS validation_submissions (
                    id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    submitted_status TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    content_digest TEXT NOT NULL,
                    environment_identity_json TEXT NOT NULL,
                    granted_capabilities_json TEXT NOT NULL,
                    policy_version TEXT NOT NULL,
                    origin TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activations (
                    id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    approval_id TEXT NOT NULL,
                    content_digest TEXT NOT NULL,
                    immutable_path TEXT NOT NULL,
                    state TEXT NOT NULL,
                    external_sync TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS lifecycle_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    candidate_id TEXT NOT NULL,
                    record_id TEXT,
                    detail_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=5)
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _audit(self, action: str, candidate_id: str, record_id: str | None, detail: Any) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO lifecycle_audit(action,candidate_id,record_id,detail_json,created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (action, candidate_id, record_id, _json(detail), _now()),
            )

    def create_candidate(
        self,
        name: str,
        component_type: str,
        source_revision: str,
        source_path: Path,
        environment_identity: dict[str, Any],
        requested_capabilities: dict[str, Any],
        runner_module: str | None,
        runner_function: str | None,
    ) -> ComponentCandidate:
        if not name or len(name) > 128:
            raise LifecycleError("Candidate name must be 1-128 characters")
        if component_type != "runner":
            raise LifecycleError(f"Unsupported component type: {component_type}")
        if not source_path.is_dir():
            raise LifecycleError(f"Candidate source is not a directory: {source_path}")
        _checked_entry(source_path)
        _checked_entry(self.quarantine_root)
        source_path = source_path.resolve()

        candidate_id = str(uuid.uuid4())
        quarantine = self.quarantine_root / candidate_id
        if quarantine.resolve().is_relative_to(source_path):
            raise LifecycleError("Candidate source contains the quarantine destination")
        quarantine.mkdir()
        owned = quarantine.lstat()
        try:
            _copy_inventory(source_path, quarantine)
            digest = inventory_digest(quarantine)
            timestamp = _now()
            candidate = ComponentCandidate(
                id=candidate_id,
                name=name,
                component_type=component_type,
                source_revision=source_revision,
                quarantine_path=str(quarantine),
                content_digest=digest,
                environment_identity=environment_identity,
                requested_capabilities=requested_capabilities,
                runner_module=runner_module,
                runner_function=runner_function,
                state="Quarantined",
                created_at=timestamp,
                updated_at=timestamp,
            )
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO candidates(
                        id,name,component_type,source_revision,quarantine_path,
                        content_digest,environment_identity_json,
                        requested_capabilities_json,runner_module,runner_function,
                        state,created_at,updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        candidate.id,
                        candidate.name,
                        candidate.component_type,
                        candidate.source_revision,
                        candidate.quarantine_path,
                        candidate.content_digest,
                        _json(candidate.environment_identity),
                        _json(candidate.requested_capabilities),
                        candidate.runner_module,
                        candidate.runner_function,
                        candidate.state,
                        candidate.created_at,
                        candidate.updated_at,
                    ),
                )
        except BaseException as error:
            try:
                if not os.path.samestat(owned, _checked_entry(quarantine)):
                    raise LifecycleError("Quarantine ownership changed")
                shutil.rmtree(quarantine)
                outcome = "removed"
            except Exception as cleanup:
                outcome = f"retained ({type(cleanup).__name__})"
            logging.getLogger(__name__).error(
                "Staging failed id=%s path=%s error=%s cleanup=%s",
                candidate_id, quarantine, type(error).__name__, outcome,
            )
            raise
        self._audit("candidate.submit", candidate.id, candidate.id, {"state": candidate.state})
        return candidate

    def candidate(self, candidate_id: str) -> ComponentCandidate | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM candidates WHERE id = ?", (candidate_id,)
            ).fetchone()
        if row is None:
            return None
        return self._candidate_row(row)

    def list_candidates(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM candidates ORDER BY created_at DESC"
            ).fetchall()
        return [self._candidate_row(row).to_dict() for row in rows]

    def store_validation(
        self,
        candidate_id: str,
        status: str,
        evidence: dict[str, Any],
    ) -> dict[str, Any]:
        candidate = self.candidate(candidate_id)
        if candidate is None:
            raise LifecycleError(f"Unknown candidate: {candidate_id}")
        valid_statuses = {"Passed", "Failed", "Incomplete", "Not run", "Not applicable"}
        if status not in valid_statuses:
            raise LifecycleError(f"Invalid validation status: {status}")
        if not isinstance(evidence, dict):
            raise LifecycleError("Submitted validation evidence must be a JSON object")
        report = self.generate_report(candidate, status, evidence)
        timestamp = _now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO validation_submissions(
                    id,candidate_id,submitted_status,evidence_json,created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), candidate_id, status, _json(evidence), timestamp),
            )
        self._audit(
            "candidate.validation.submit",
            candidate_id,
            candidate_id,
            {"submittedStatus": status, "status": "Incomplete", "provenance": "Unverified"},
        )
        return report.to_dict()

    def report(self, candidate_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT submitted_status,evidence_json FROM validation_submissions "
                "WHERE candidate_id=? ORDER BY rowid DESC LIMIT 1",
                (candidate_id,),
            ).fetchone()
            if row is None:
                row = connection.execute(
                    "SELECT status,evidence_json FROM validation_reports WHERE candidate_id=?",
                    (candidate_id,),
                ).fetchone()
        if row is None:
            return None
        candidate = self.candidate(candidate_id)
        if candidate is None:
            raise LifecycleError(f"Unknown candidate: {candidate_id}")
        return self.generate_report(candidate, row[0], json.loads(row[1])).to_dict()

    def generate_report(
        self,
        candidate: ComponentCandidate,
        status: str,
        evidence: dict[str, Any],
    ) -> StandardReviewReport:
        return StandardReviewReport(
            candidate_id=candidate.id,
            decision_summary={
                "name": candidate.name,
                "componentType": candidate.component_type,
                "proposedVersion": candidate.content_digest,
                "requestedDecision": "Inspection only; generated lifecycle disabled",
                "validationStatus": "Incomplete",
                "currentState": candidate.state,
            },
            identity={
                "sourceRevision": candidate.source_revision,
                "contentDigest": candidate.content_digest,
                "environmentIdentity": candidate.environment_identity,
            },
            changes={
                "previous": None,
                "proposed": "Submitted candidate inventory; not protected immutable storage",
                "assessment": "Unknown; no trusted comparison evidence",
            },
            access={"requestedCapabilities": candidate.requested_capabilities},
            effects={
                "read": None,
                "create": None,
                "change": None,
                "delete": None,
                "publish": None,
                "send": None,
                "assessment": "Unknown; submitted evidence is not authoritative",
            },
            validation={
                "status": "Incomplete",
                "submittedStatus": status,
                "provenance": "Unverified",
                "approvalEligible": False,
                "evidence": evidence,
            },
            open_issues=[
                {"issue": "Trusted validation is unavailable; submitted findings are unverified"}
            ],
            recovery={
                "disable": "Generated lifecycle operations are unconditionally disabled",
                "rollback": "Not implemented",
                "irreversibleEffects": None,
            },
            approval_record={
                "reviewer": None,
                "decision": None,
                "timestamp": None,
                "activationId": None,
            },
        )

    def approve(
        self,
        candidate_id: str,
        reviewer: str,
        approval_token: str,
        granted_capabilities: dict[str, Any],
        policy_version: str,
        expected_reviewer: str,
        expected_token: str,
    ) -> ApprovalRecord:
        """Refuse approval regardless of supplied or expected credentials."""
        raise LifecycleError(GENERATED_LIFECYCLE_DISABLED)

    def publish(
        self,
        candidate_id: str,
        restriction_verifier: Callable[[dict[str, Any]], bool],
    ) -> ActivationRecord:
        """Refuse publication without consulting caller-injected verifiers."""
        raise LifecycleError(GENERATED_LIFECYCLE_DISABLED)

    def approval(self, candidate_id: str) -> ApprovalRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM approvals WHERE candidate_id=? AND decision='Approved' "
                "ORDER BY created_at DESC LIMIT 1",
                (candidate_id,),
            ).fetchone()
        if row is None:
            return None
        return ApprovalRecord(
            id=row[0],
            candidate_id=row[1],
            reviewer=row[2],
            decision=row[3],
            content_digest=row[4],
            environment_identity=json.loads(row[5]),
            granted_capabilities=json.loads(row[6]),
            policy_version=row[7],
            origin=row[8],
            created_at=row[9],
        )

    def active_activation(self, candidate_id: str) -> ActivationRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM activations WHERE candidate_id=? AND state='Active' "
                "ORDER BY created_at DESC LIMIT 1",
                (candidate_id,),
            ).fetchone()
        if row is None:
            return None
        return ActivationRecord(
            id=row[0],
            candidate_id=row[1],
            approval_id=row[2],
            content_digest=row[3],
            immutable_path=row[4],
            state=row[5],
            external_sync=row[6],
            created_at=row[7],
            updated_at=row[8],
        )

    def revoke(self, candidate_id: str) -> dict[str, Any]:
        activation = self.active_activation(candidate_id)
        if activation is None:
            raise LifecycleError("Candidate has no active activation")
        timestamp = _now()
        with self._connect() as connection:
            connection.execute(
                "UPDATE activations SET state='Revoked', updated_at=? WHERE candidate_id=? AND state='Active'",
                (timestamp, candidate_id),
            )
            connection.execute(
                "UPDATE candidates SET state='Revoked', updated_at=? WHERE id=?",
                (timestamp, candidate_id),
            )
        self._audit("candidate.revoke", candidate_id, activation.id, {"state": "Revoked"})
        return {"candidateId": candidate_id, "activationId": activation.id, "state": "Revoked"}

    def status(self, candidate_id: str) -> dict[str, Any]:
        candidate = self.candidate(candidate_id)
        if candidate is None:
            raise LifecycleError(f"Unknown candidate: {candidate_id}")
        report = self.report(candidate_id)
        approval = self.approval(candidate_id)
        activation = self.active_activation(candidate_id)
        return {
            "generatedLifecycle": {
                "enabled": False,
                "reason": GENERATED_LIFECYCLE_DISABLED,
            },
            "candidate": candidate.to_dict(),
            "report": report,
            "approval": approval.to_dict() if approval else None,
            "activation": activation.to_dict() if activation else None,
        }

    def execute(self, candidate_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Refuse execution even for historical active records."""
        raise LifecycleError(GENERATED_LIFECYCLE_DISABLED)

    def _candidate_row(self, row: tuple[Any, ...]) -> ComponentCandidate:
        return ComponentCandidate(
            id=row[0],
            name=row[1],
            component_type=row[2],
            source_revision=row[3],
            quarantine_path=row[4],
            content_digest=row[5],
            environment_identity=json.loads(row[6]),
            requested_capabilities=json.loads(row[7]),
            runner_module=row[8],
            runner_function=row[9],
            state=row[10],
            created_at=row[11],
            updated_at=row[12],
        )
