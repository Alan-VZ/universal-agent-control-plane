from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sqlite3
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from universal_agent_control_plane.authority import AuthorityError, Channel
from universal_agent_control_plane.authority_models import CandidateBundle, MAX_FRAME_BYTES
from universal_agent_control_plane.authority_windows import (
    ADMIN_SID, CLIENT_PIPE_RIGHTS, DACL_SECURITY_INFORMATION, INSTALL_ROOT, PIPE_NAMES,
    PENDING_IO_CLEANUP_SECONDS, PROCESS_QUERY_LIMITED_INFORMATION,
    PROCESS_QUERY_SETUP, SE_KERNEL_OBJECT,
    TOKEN_QUERY, TOKEN_QUERY_SETUP, WindowsSecurity, _read_exact, load_config,
    preflight, read_frame, write_frame,
)
from universal_agent_control_plane.component_validation import canonical_digest, validate_static_inventory

AUTHORITY_DATABASE = Path(r"C:\ProgramData\UACP\authority.sqlite3")
CLIENT_ACCESS_DIAGNOSTIC_MASKS = (0x1, 0x2, 0x3, CLIENT_PIPE_RIGHTS)
CLIENT_ACCESS_WAIT_MILLISECONDS = 2000


class FakeEndpointSetupError(AuthorityError):
    def __init__(self, message: str, evidence: dict[str, Any]) -> None:
        super().__init__(message)
        self.evidence = evidence


def _require(result: bool, message: str) -> None:
    if not result:
        raise AuthorityError(message)


def connect(native: WindowsSecurity, channel: Channel) -> Any:
    # Waiting is allowed only before sending a request; application operations are never retried.
    endpoint = PIPE_NAMES[channel]
    end = time.monotonic() + 5
    while True:
        try:
            native.pipe.WaitNamedPipe(endpoint, 250)
            return native.file.CreateFile(endpoint, CLIENT_PIPE_RIGHTS, 0, None, 3, 0x40000000, None)
        except native.types.error as exc:
            if exc.winerror not in {2, 231} or time.monotonic() >= end:
                raise
            time.sleep(0.02)


def _native_error(error: BaseException) -> dict[str, Any]:
    return {
        "error_type": type(error).__name__,
        "error": str(error),
        "winerror": getattr(error, "winerror", None),
    }


def _wait_for_pipe(
    native: WindowsSecurity, endpoint: str, api_calls: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + (CLIENT_ACCESS_WAIT_MILLISECONDS / 1000)
    transient_errors: list[dict[str, Any]] = []
    calls = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            last_error = transient_errors[-1] if transient_errors else None
            return {
                "status": "timeout",
                "timeout_milliseconds": CLIENT_ACCESS_WAIT_MILLISECONDS,
                "elapsed_seconds": time.monotonic() - started,
                "calls": calls,
                "transient_errors": transient_errors,
                "last_error": last_error,
                "winerror": last_error["winerror"] if last_error else None,
                "deadline_exhausted": True,
            }
        wait_milliseconds = max(1, min(250, int(remaining * 1000)))
        calls += 1
        if api_calls is not None:
            api_calls.append({"name": endpoint, "timeout_milliseconds": wait_milliseconds})
        try:
            native.pipe.WaitNamedPipe(endpoint, wait_milliseconds)
            if api_calls is not None:
                api_calls[-1]["status"] = "ready"
            return {
                "status": "ready",
                "timeout_milliseconds": CLIENT_ACCESS_WAIT_MILLISECONDS,
                "elapsed_seconds": time.monotonic() - started,
                "calls": calls,
                "transient_errors": transient_errors,
            }
        except native.types.error as error:
            if api_calls is not None:
                api_calls[-1].update({"status": "failed", **_native_error(error)})
            if error.winerror not in {2, 121, 231}:
                return {
                    "status": "listener_failure",
                    "timeout_milliseconds": CLIENT_ACCESS_WAIT_MILLISECONDS,
                    "elapsed_seconds": time.monotonic() - started,
                    "calls": calls,
                    "transient_errors": transient_errors,
                    **_native_error(error),
                }
            transient_errors.append({
                "elapsed_seconds": time.monotonic() - started,
                **_native_error(error),
            })
        except (OSError, RuntimeError) as error:
            if api_calls is not None:
                api_calls[-1].update({"status": "failed", **_native_error(error)})
            return {
                "status": "listener_failure",
                "timeout_milliseconds": CLIENT_ACCESS_WAIT_MILLISECONDS,
                "elapsed_seconds": time.monotonic() - started,
                "calls": calls,
                "transient_errors": transient_errors,
                **_native_error(error),
            }
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            continue
        time.sleep(min(0.02, remaining))


def client_access_attempt(native: WindowsSecurity, desired_access: int) -> dict[str, Any]:
    endpoint = PIPE_NAMES["submission"]
    attempt: dict[str, Any] = {
        "pipe_name": endpoint,
        "desired_access": desired_access,
        "share_mode": 0,
        "security_attributes": None,
        "creation_disposition": 3,
        "flags": 0x40000000,
        "template_handle": None,
        "bytes_sent": 0,
    }
    attempt["listener_before"] = _wait_for_pipe(native, endpoint)
    if attempt["listener_before"]["status"] != "ready":
        attempt.update({
            "createfile": {"status": "not_attempted"},
            "close": {"status": "not_applicable"},
            "listener_after": {"status": "not_attempted"},
            "access_result": "not_attempted",
            "sequence_valid": False,
            "invalidated_reason": "listener_not_ready_before_open",
        })
        return attempt

    handle = None
    try:
        handle = native.file.CreateFile(
            endpoint,
            desired_access,
            0,
            None,
            3,
            0x40000000,
            None,
        )
        attempt["createfile"] = {"status": "opened"}
        attempt["access_result"] = "opened"
    except native.types.error as error:
        attempt["createfile"] = {
            "status": "failed",
            **_native_error(error),
        }
        attempt["access_result"] = "failed"
    except (OSError, RuntimeError) as error:
        attempt["createfile"] = {
            "status": "failed",
            **_native_error(error),
        }
        attempt["access_result"] = "failed"

    if handle is None:
        attempt["close"] = {"status": "not_applicable"}
    else:
        try:
            handle.Close()
            attempt["close"] = {"status": "closed"}
        except (native.types.error, OSError, RuntimeError) as error:
            attempt["close"] = {
                "status": "failed",
                **_native_error(error),
            }

    attempt["listener_after"] = _wait_for_pipe(native, endpoint)
    close_failed = attempt["close"]["status"] == "failed"
    recovery_ready = attempt["listener_after"]["status"] == "ready"
    attempt["sequence_valid"] = recovery_ready and not close_failed
    if close_failed:
        attempt["invalidated_reason"] = "client_handle_close_failed"
    elif not recovery_ready:
        attempt["invalidated_reason"] = attempt["listener_after"]["status"]
    return attempt


def client_access_matrix(native: WindowsSecurity, expected_sid: str) -> dict[str, Any]:
    observed_sid = native.current_sid()
    result: dict[str, Any] = {
        "pipe_name": PIPE_NAMES["submission"],
        "expected_sid": expected_sid,
        "observed_sid": observed_sid,
        "identity_matches": observed_sid == expected_sid,
        "masks": list(CLIENT_ACCESS_DIAGNOSTIC_MASKS),
        "sequence_valid": True,
        "invalidated_reason": None,
        "attempts": [],
        "bytes_sent": 0,
    }
    if not result["identity_matches"]:
        result["sequence_valid"] = False
        result["invalidated_reason"] = "consumer_identity_mismatch"
        for sequence, mask in enumerate(CLIENT_ACCESS_DIAGNOSTIC_MASKS, 1):
            result["attempts"].append({
                "sequence": sequence,
                "desired_access": mask,
                "pipe_name": PIPE_NAMES["submission"],
                "share_mode": 0,
                "security_attributes": None,
                "creation_disposition": 3,
                "flags": 0x40000000,
                "template_handle": None,
                "expected_sid": expected_sid,
                "observed_sid": observed_sid,
                "identity_matches": False,
                "createfile": {"status": "not_attempted"},
                "close": {"status": "not_applicable"},
                "listener_before": {"status": "not_attempted"},
                "listener_after": {"status": "not_attempted"},
                "access_result": "not_attempted",
                "sequence_valid": False,
                "inconclusive": True,
                "inconclusive_reason": "consumer_identity_mismatch",
                "bytes_sent": 0,
            })
        return result

    invalidated_reason = None
    for sequence, mask in enumerate(CLIENT_ACCESS_DIAGNOSTIC_MASKS, 1):
        if invalidated_reason is not None:
            result["attempts"].append({
                "sequence": sequence,
                "desired_access": mask,
                "pipe_name": PIPE_NAMES["submission"],
                "share_mode": 0,
                "security_attributes": None,
                "creation_disposition": 3,
                "flags": 0x40000000,
                "template_handle": None,
                "expected_sid": expected_sid,
                "observed_sid": observed_sid,
                "identity_matches": True,
                "createfile": {"status": "not_attempted"},
                "close": {"status": "not_applicable"},
                "listener_before": {"status": "not_attempted"},
                "listener_after": {"status": "not_attempted"},
                "access_result": "not_attempted",
                "sequence_valid": False,
                "inconclusive": True,
                "inconclusive_reason": invalidated_reason,
                "bytes_sent": 0,
            })
            continue
        attempt = client_access_attempt(native, mask)
        attempt["sequence"] = sequence
        attempt["expected_sid"] = expected_sid
        attempt["observed_sid"] = observed_sid
        attempt["identity_matches"] = True
        attempt["inconclusive"] = not attempt["sequence_valid"]
        attempt["inconclusive_reason"] = attempt.get("invalidated_reason")
        result["attempts"].append(attempt)
        if not attempt["sequence_valid"]:
            invalidated_reason = attempt.get("invalidated_reason")
            result["sequence_valid"] = False
            result["invalidated_reason"] = invalidated_reason
    return result


def exchange(channel: Channel, request: dict[str, Any]) -> dict[str, Any]:
    native = WindowsSecurity()
    handle = None
    stage = "connect"
    sent = False
    result = {}
    try:
        handle = connect(native, channel)
        stage = "server_identity"
        native.verify_server(handle, load_config().authority_sid)
        stage = "send"
        write_frame(native, handle, request)
        sent = True
        stage = "response"
        response = json.loads(read_frame(native, handle))
        _require(isinstance(response, dict), "Native response must be an object")
        result = {"response": response, "request_sent": sent}
    except (native.types.error, AuthorityError, OSError, ValueError) as exc:
        result = {
            "error": type(exc).__name__, "winerror": getattr(exc, "winerror", None),
            "detail": str(exc), "stage": stage, "request_sent": sent,
        }
    finally:
        if handle is not None:
            try:
                _retire_native_handle(native, handle)
            except AuthorityError as exc:
                cleanup = {
                    "cleanup_error": type(exc).__name__,
                    "cleanup_winerror": getattr(exc, "winerror", None),
                    "cleanup_detail": str(exc),
                }
                if "error" in result:
                    result.update(cleanup)
                else:
                    result = {
                        "error": "cleanup",
                        "winerror": None,
                        "detail": str(exc), "stage": "cleanup",
                        "request_sent": sent, **cleanup,
                    }
    return result


def accepted(channel: Channel, request: dict[str, Any]) -> dict[str, Any]:
    reply = exchange(channel, request)
    _require(reply.get("response", {}).get("ok") is True, f"Native operation failed: {reply}")
    return reply["response"]["result"]


def refused(reply: dict[str, Any]) -> bool:
    return (reply.get("winerror") == 5 or reply.get("response", {}).get("ok") is False
            or (reply.get("stage") == "server_identity" and reply.get("error") == "AuthorityError"
                and reply.get("detail") == "Named-pipe server has an unexpected Windows identity"))


def _token() -> dict[str, Any]:
    native = WindowsSecurity()
    token = native.security.OpenProcessToken(native.api.GetCurrentProcess(), 0x8)
    try:
        groups = [native.security.ConvertSidToStringSid(sid)
                  for sid, _ in native.security.GetTokenInformation(token, native.security.TokenGroups)]
        privilege_states = []
        for luid, attributes in native.security.GetTokenInformation(token, native.security.TokenPrivileges):
            name = native.security.LookupPrivilegeName(None, luid)
            privilege_states.append({"name": name, "attributes": attributes,
                                     "enabled": bool(attributes & 0x2)})
        return {"sid": native.current_sid(), "pid": os.getpid(), "groups": groups,
                "privileges": [state["name"] for state in privilege_states],
                "privilege_states": privilege_states,
                "administrator_group_present": ADMIN_SID in groups}
    finally:
        token.Close()


def package_source_inventory() -> dict[str, str]:
    """Return normalized package-relative hashes for Python source files only."""
    import universal_agent_control_plane

    package = Path(universal_agent_control_plane.__file__).parent
    return {
        str(path.relative_to(package)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for path in sorted(package.rglob("*.py"))
    }


def source_snapshot() -> dict[str, Any]:
    import importlib
    files = package_source_inventory()
    origins = {name: importlib.import_module(name).__file__
               for name in ("win32security", "win32file", "servicemanager", "sqlite3")}
    helpers = {path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
               for path in Path(__file__).parent.glob("*.py")}
    return {"files": files, "executable": sys.executable, "version": sys.version, "native_origins": origins,
            "helper_hashes": helpers,
            "interpreter_sha256": hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest(),
            "prefix": sys.prefix, "base_prefix": sys.base_prefix, "sys_path": sys.path,
            "isolated": bool(sys.flags.isolated)}


def audit_snapshot() -> dict[str, Any]:
    with sqlite3.connect(AUTHORITY_DATABASE.as_uri() + "?mode=ro", uri=True) as connection:
        audits = connection.execute("SELECT action,record_id,COUNT(*) FROM audit GROUP BY action,record_id").fetchall()
        counts = {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in ("candidates", "jobs", "evidence", "challenges", "review_decisions")}
    return {"audits": audits, "counts": counts}


def review_state(plan: dict[str, Any]) -> dict[str, Any]:
    """Capture one challenge and its candidate's complete decisions in a read-only transaction."""
    with sqlite3.connect(AUTHORITY_DATABASE.as_uri() + "?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        challenge = connection.execute(
            "SELECT * FROM challenges WHERE id=? AND candidate_id=?",
            (plan["challenge_id"], plan["candidate_id"]),
        ).fetchone()
        _require(challenge is not None, "Scoped review challenge is missing")
        decisions = connection.execute(
            "SELECT * FROM review_decisions WHERE candidate_id=? ORDER BY id", (plan["candidate_id"],),
        ).fetchall()
        return {"challenge": dict(challenge), "decisions": [dict(row) for row in decisions], "passed": True}


def reviewer_binding(plan: dict[str, Any]) -> dict[str, Any]:
    """Verify cross-reviewer rejection and the original reviewer's subsequent exact-request admission."""
    prepared, other = plan["prepared"], plan["authorized_other"]
    request = plan["request"]
    owner_sid, other_sid = plan["owner_sid"], plan["other_sid"]
    _require(owner_sid != other_sid and plan["owner_token"]["sid"] == owner_sid
             and plan["other_token"]["sid"] == other_sid
             and plan["owner_submission_token"]["sid"] == owner_sid
             and plan["other_authorized_token"]["sid"] == other_sid, "Cross-reviewer identities do not match")
    _require(request == {
        "operation": "review", "candidate_id": prepared["report"]["candidate_id"],
        "challenge_id": prepared["challenge_id"], "report_digest": prepared["report_digest"],
        "decision": "RequestChanges", "reason": "Synthetic acceptance review",
    }, "Cross-reviewer request is not the prepared, otherwise-valid request")
    _require(other["challenge_id"] != prepared["challenge_id"]
             and other["report_digest"] == prepared["report_digest"]
             and canonical_digest(other["report"]) == other["report_digest"]
             and canonical_digest(prepared["report"]) == prepared["report_digest"],
             "Second reviewer did not demonstrate current authorized report access")
    before, rejected, after = plan["before"], plan["rejected"], plan["after"]
    challenge = before["challenge"]
    _require(challenge["id"] == request["challenge_id"] and challenge["candidate_id"] == request["candidate_id"]
             and challenge["reviewer_sid"] == owner_sid and challenge["report_digest"] == request["report_digest"]
             and challenge["expires_at"] == prepared["challenge_expires_at"] and challenge["consumed"] == 0,
             "Original challenge is not fresh and bound to reviewer A")
    foreign = plan["foreign_reply"]
    _require(foreign.get("request_sent") is True and foreign.get("response", {}).get("ok") is False
             and foreign["response"].get("error") ==
             "Review challenge is stale, consumed or does not match the reviewer/report",
             "Reviewer B did not receive the specific challenge-binding rejection")
    _require(before == rejected, "Reviewer B changed decision records or consumed reviewer A's challenge")
    owner = plan["owner_reply"]
    _require(owner.get("request_sent") is True and owner.get("response", {}).get("ok") is True,
             "Reviewer A could not subsequently use the exact challenge")
    result = owner["response"]["result"]
    _require(result["activation_eligible"] is False and result["approval_eligible"] is False,
             "Original review enabled generated operations")
    _require(after["challenge"] == {**challenge, "consumed": 1},
             "Original review did not consume exactly the original challenge")
    old = {row["id"]: row for row in before["decisions"]}
    current = {row["id"]: row for row in after["decisions"]}
    _require(all(current.get(key) == row for key, row in old.items()) and len(current) == len(old) + 1,
             "Original review changed earlier decisions or created multiple decisions")
    added = current.get(result["decision_id"])
    if added is None:
        raise AuthorityError("Original review receipt has no matching decision record")
    _require(added["id"] not in old
             and added["candidate_id"] == request["candidate_id"] and added["reviewer_sid"] == owner_sid
             and added["report_digest"] == request["report_digest"] and added["decision"] == request["decision"]
             and added["reason"] == request["reason"], "New decision is not bound to reviewer A's exact request")
    return {"passed": True, "decision_id": added["id"]}


def access_checks(plan: dict[str, Any]) -> dict[str, Any]:
    native = WindowsSecurity()
    results: list[dict[str, Any]] = []
    for item in plan["files"]:
        accesses = [("write", 2), ("delete", 0x10000), ("dacl", 0x40000)]
        if plan.get("deny_read", True):
            accesses.insert(0, ("read", 1))
        for name, mask in accesses:
            try:
                handle = native.file.CreateFile(item, mask, 7, None, 3, 0x02000000, None)
            except native.types.error as exc:
                results.append({"path": item, "access": name, "winerror": exc.winerror,
                                "denied": exc.winerror == 5})
            else:
                handle.Close()
                results.append({"path": item, "access": name, "denied": False})
    for item in plan.get("directories", []):
        try:
            list(Path(item).iterdir())
        except OSError as exc:
            results.append({"path": item, "access": "enumerate", "winerror": exc.winerror,
                            "denied": exc.winerror == 5})
        else:
            results.append({"path": item, "access": "enumerate", "denied": False})
    if plan.get("services"):
        import win32service
        manager = win32service.OpenSCManager(None, None, 1)
        try:
            for service in plan["services"]:
                for name, mask in (("change_config", 2), ("stop", 0x20)):
                    try:
                        handle = win32service.OpenService(manager, service, mask)
                    except native.types.error as exc:
                        results.append({"service": service, "access": name, "winerror": exc.winerror,
                                        "denied": exc.winerror == 5})
                    else:
                        win32service.CloseServiceHandle(handle)
                        results.append({"service": service, "access": name, "denied": False})
        finally:
            win32service.CloseServiceHandle(manager)
    if plan.get("authentication"):
        pid = plan["server_pid"]
        process = native.api.OpenProcess(0x1000, False, pid)
        try:
            query = native.security.OpenProcessToken(process, 8)
            try:
                actual = native.security.ConvertSidToStringSid(
                    native.security.GetTokenInformation(query, native.security.TokenUser)[0])
                _require(actual == load_config().authority_sid, "Authority process query returned another identity")
            finally:
                query.Close()
            for name, mask in (("token_duplicate", 2), ("token_assign", 1),
                               ("token_adjust", 0x20), ("token_dacl", 0x40000),
                               ("token_setup_query_dacl", 0x60008)):
                try:
                    token = native.security.OpenProcessToken(process, mask)
                except native.types.error as exc:
                    results.append({"access": name, "winerror": exc.winerror, "denied": exc.winerror == 5})
                else:
                    token.Close()
                    results.append({"access": name, "denied": False})
        finally:
            process.Close()
        for name, mask in (("process_duplicate", 0x40), ("process_write", 0x20),
                           ("process_dacl", 0x40000), ("process_setup_query_dacl", 0x61000)):
            try:
                process = native.api.OpenProcess(mask, False, pid)
            except native.types.error as exc:
                results.append({"access": name, "winerror": exc.winerror, "denied": exc.winerror == 5})
            else:
                process.Close()
                results.append({"access": name, "denied": False})
    # Positive controls prove that denials did not come from a broken launcher or nonexistent installation.
    control = Path(plan["read_control"]).read_bytes()
    return {"checks": results, "read_control_sha256": hashlib.sha256(control).hexdigest(),
            "passed": bool(results) and all(item["denied"] for item in results)}


def submission() -> dict[str, Any]:
    bundle = {"name": "Synthetic acceptance fixture", "source_revision": "acceptance-only",
              "files": [{"path": "candidate.py", "content_base64": base64.b64encode(
                  b"raise RuntimeError('synthetic fixture must never execute')\n").decode("ascii")}]}
    submitted = accepted("submission", {"operation": "submit", "candidate": bundle})
    candidate_id = submitted["candidate_id"]
    job = accepted("submission", {"operation": "validate", "candidate_id": candidate_id})
    end = time.monotonic() + 20
    while True:
        status = accepted("submission", {"operation": "status", "candidate_id": candidate_id})
        if status["report"]["latest_job"]["state"] == "Complete":
            break
        _require(time.monotonic() < end, "Production Validator did not complete its job")
        time.sleep(0.25)
    report = status["report"]
    evidence = report["validation"]["evidence"]
    _require(report["validation"]["status"] == "Incomplete" and report["validation"]["evidence_current"],
             "Synthetic static validation must remain incomplete")
    _require(status["report_digest"] == canonical_digest(report), "Report digest is not bound to its content")
    _require(evidence["content_digest"] == report["content_digest"], "Evidence content digest mismatch")
    return {"candidate_id": candidate_id, "job_id": job["job_id"], "status": status, "passed": True}


def prepare_review(plan: dict[str, Any]) -> dict[str, Any]:
    """Obtain a fresh challenge without submitting or consuming a decision."""
    candidate_id = plan["candidate_id"]
    prepared = accepted("reviewer", {"operation": "review_report", "candidate_id": candidate_id})
    request = {"operation": "review", "candidate_id": candidate_id,
               "challenge_id": prepared["challenge_id"], "report_digest": prepared["report_digest"],
               "decision": "RequestChanges", "reason": "Synthetic acceptance review"}
    return {"prepared": prepared, "request": request, "passed": True}


def unconfigured_request(plan: dict[str, Any]) -> dict[str, Any]:
    """Require native connection authorization denial, not an application or token-query error."""
    reply = exchange(plan["channel"], plan["request"])
    _require(reply.get("stage") == "connect" and reply.get("winerror") == 5
             and reply.get("request_sent") is False, f"Unconfigured connection was not denied: {reply}")
    return {"reply": reply, "passed": True}


def review(plan: dict[str, Any]) -> dict[str, Any]:
    candidate_id = plan["candidate_id"]
    preparation = prepare_review(plan)
    prepared, request = preparation["prepared"], preparation["request"]
    wrong = exchange("reviewer", {**request, "report_digest": "sha256:" + "0" * 64})
    approve = exchange("reviewer", {**request, "decision": "Approve"})
    result = accepted("reviewer", request)
    replay = exchange("reviewer", request)
    fresh = accepted("reviewer", {"operation": "review_report", "candidate_id": candidate_id})
    _require(refused(wrong) and refused(approve) and refused(replay), "Review admission unexpectedly accepted")
    _require(result["activation_eligible"] is False and result["approval_eligible"] is False, "Review enabled lifecycle")
    return {"prepared": prepared, "fresh": fresh, "request": request, "wrong": wrong,
            "approve": approve, "replay": replay, "decision": result, "passed": True}


def evidence_suite() -> dict[str, Any]:
    config = load_config()
    job = accepted("validator", {"operation": "claim"})["job"]
    _require(job is not None, "Controlled Validator requires a real pending job")
    evidence = validate_static_inventory(job["job_id"], CandidateBundle.model_validate(job["candidate"]),
                                         job["policy_digest"]).model_dump(mode="json")
    attempts: list[dict[str, Any]] = []
    for field in ("content_digest", "declared_environment_digest", "policy_digest", "toolchain_digest"):
        attempts.append(exchange("validator", {"operation": "evidence",
                                               "evidence": {**evidence, field: "sha256:" + "0" * 64}}))
    _require(all(refused(item) for item in attempts), "Invalid evidence was accepted")
    accepted_evidence = accepted("validator", {"operation": "evidence", "evidence": evidence})
    replay = exchange("validator", {"operation": "evidence", "evidence": evidence})
    _require(refused(replay) and evidence["toolchain_digest"] == config.validator_toolchain_digest,
             "Evidence replay or toolchain binding failed")
    return {"job_id": job["job_id"], "attempts": attempts, "evidence": evidence,
            "accepted": accepted_evidence, "replay": replay, "passed": True}


def bulk_reviews(plan: dict[str, Any]) -> dict[str, Any]:
    candidate_id = plan["candidate_id"]
    count = 0
    while count < 30:
        prepared = accepted("reviewer", {"operation": "review_report", "candidate_id": candidate_id})
        reason = "\U0001F4A5" * 4096
        request = {"operation": "review", "candidate_id": candidate_id,
                   "challenge_id": prepared["challenge_id"], "report_digest": prepared["report_digest"],
                   "decision": "RequestChanges", "reason": reason}
        accepted("reviewer", request)
        count += 1
        added = {"decision": "RequestChanges", "report_digest": prepared["report_digest"],
                 "reviewer_sid": WindowsSecurity().current_sid(), "reason": reason,
                 "created_at": "2000-01-01T00:00:00.000000+00:00", "activation_eligible": False}
        size = len(json.dumps({"protocol_version": 1, "ok": True, "result": prepared}).encode("utf-8"))
        projected = size + len(json.dumps(added).encode("utf-8")) + 2
        if (plan["size"] == "oversized" and projected > MAX_FRAME_BYTES + 256) or (
            plan["size"] == "partial" and projected > 100000
        ):
            return {"reviews_added": count, "projected_response_bytes": projected, "passed": True}
    raise AuthorityError("Could not prepare a bounded synthetic response")


def containment(plan: dict[str, Any]) -> dict[str, Any]:
    from universal_agent_control_plane.component_lifecycle import (
        ComponentLifecycleStore, GENERATED_LIFECYCLE_DISABLED, LifecycleError,
    )
    store = ComponentLifecycleStore(Path(plan["scratch"]) / "lifecycle")
    failures: dict[str, str] = {}
    calls = {
        "approve": lambda: store.approve("synthetic", "synthetic", "synthetic", {}, "synthetic", "synthetic", "synthetic"),
        "publish": lambda: store.publish("synthetic", lambda _: True),
        "execute": lambda: store.execute("synthetic", {}),
    }
    for name, call in calls.items():
        try:
            call()
        except LifecycleError as exc:
            _require(str(exc) == GENERATED_LIFECYCLE_DISABLED, "Unexpected lifecycle refusal")
            failures[name] = str(exc)
        else:
            raise AuthorityError(f"Generated {name} did not refuse")
    worker = subprocess.run([sys.executable, "-I", "-B", "-m",
                             "universal_agent_control_plane.component_worker"],
                            capture_output=True, text=True, timeout=10, check=False)
    response = json.loads(worker.stdout)
    _require(worker.returncode == 1 and response.get("success") is False
             and response.get("error") == GENERATED_LIFECYCLE_DISABLED, "Worker did not refuse")
    return {"refusals": failures, "worker": response, "worker_exit": worker.returncode, "passed": True}


def peer(plan: dict[str, Any]) -> dict[str, Any]:
    native = WindowsSecurity()
    handle = connect(native, plan["channel"])
    received = 0
    try:
        native.verify_server(handle, load_config().authority_sid)
        if plan["mode"] == "deadline-read":
            native.write(handle, struct.pack("<I", 256) + b"{", 2)
            time.sleep(6.5)
        else:
            write_frame(native, handle, plan["request"])
            if plan["mode"] == "deadline-write":
                time.sleep(6.5)
            else:
                if plan["mode"] == "partial":
                    received = len(_read_exact(native, handle, 65536, time.monotonic() + 5))
                arrival = native.event.OpenEvent(0x100000, False, plan["arrival"])
                try:
                    _require(native.event.WaitForSingleObject(arrival, 5000) == 0, "Harness arrival gate timeout")
                finally:
                    arrival.Close()
    finally:
        _retire_native_handle(native, handle)
        if plan.get("closed"):
            closed = native.event.OpenEvent(2, False, plan["closed"])
            try:
                native.event.SetEvent(closed)
            finally:
                closed.Close()
    return {"received_bytes": received, "mode": plan["mode"], "passed": True}


def _retire_native_handle(native: WindowsSecurity, handle: Any) -> None:
    retirement = native.release_io_handle(handle)
    if (
        retirement is not None
        and not retirement.wait(PENDING_IO_CLEANUP_SECONDS + 0.25)
    ):
        raise AuthorityError(
            "Native pipe handle retirement exceeded the cleanup bound",
        )


def _configure_owned_fake_query_dacl(
    native: WindowsSecurity,
    handle: Any,
    recipient: str,
    rights: int,
    object_name: str,
    evidence: dict[str, Any],
) -> None:
    before, dacl = native._kernel_descriptor_snapshot(handle)
    evidence["dacl_before"] = before
    added = native._ensure_query_dacl(dacl, [recipient], rights, object_name)
    evidence["aces_added"] = added
    if added:
        native.security.SetSecurityInfo(
            handle, SE_KERNEL_OBJECT, DACL_SECURITY_INFORMATION, None, None, dacl, None,
        )
        evidence["update_completed"] = True
    else:
        evidence["update_completed"] = True
        evidence["idempotent"] = True
    after, _ = native._kernel_descriptor_snapshot(handle)
    evidence["dacl_after"] = after
    native._validate_descriptor_preservation(
        before, after, [recipient], rights, added, object_name,
    )
    native._validate_query_dacl(after, [recipient], rights, object_name)


def _prepare_owned_fake_query_security(
    native: WindowsSecurity,
    intended_sid: str,
    consumer_sid: str,
) -> dict[str, Any]:
    observed_sid = native.current_sid()
    evidence: dict[str, Any] = {
        "phase": "fake_endpoint_owned_query_setup",
        "status": "preparing",
        "intended_sid": intended_sid,
        "observed_sid": observed_sid,
        "consumer_sid": consumer_sid,
        "process": {
            "pid": os.getpid(),
            "requested_access": hex(PROCESS_QUERY_SETUP),
            "granted_access": hex(PROCESS_QUERY_LIMITED_INFORMATION),
            "handle_acquired": False,
        },
        "token": {
            "requested_access": hex(TOKEN_QUERY_SETUP),
            "granted_access": hex(TOKEN_QUERY),
            "handle_acquired": False,
        },
        "cleanup_errors": [],
    }
    if observed_sid != intended_sid:
        error = AuthorityError(
            f"Fake endpoint identity mismatch: intended {intended_sid}, observed {observed_sid}"
        )
        evidence["status"] = "failed"
        evidence["error"] = str(error)
        raise FakeEndpointSetupError(str(error), evidence) from error

    process = None
    token = None
    setup_error: Exception | None = None
    try:
        process = native.api.OpenProcess(PROCESS_QUERY_SETUP, False, os.getpid())
        evidence["process"]["handle_acquired"] = True
        _configure_owned_fake_query_dacl(
            native, process, consumer_sid, PROCESS_QUERY_LIMITED_INFORMATION,
            "Fake endpoint process", evidence["process"],
        )
        token = native.security.OpenProcessToken(process, TOKEN_QUERY_SETUP)
        evidence["token"]["handle_acquired"] = True
        _configure_owned_fake_query_dacl(
            native, token, consumer_sid, TOKEN_QUERY, "Fake endpoint token",
            evidence["token"],
        )
        evidence["status"] = "passed"
    except Exception as exc:
        setup_error = exc
        evidence["status"] = "failed"
        evidence["error"] = str(exc)
        evidence["winerror"] = getattr(exc, "winerror", None)
    finally:
        for name, handle in (("token", token), ("process", process)):
            if handle is None:
                continue
            evidence[name]["handle_close_attempted"] = True
            try:
                handle.Close()
                evidence[name]["handle_close_succeeded"] = True
            except Exception as exc:
                evidence[name]["handle_close_succeeded"] = False
                evidence[name]["handle_close_error"] = str(exc)
                evidence["cleanup_errors"].append(
                    f"{name} handle close failed: {exc}"
                )
    if setup_error is not None:
        raise FakeEndpointSetupError(
            f"Fake endpoint owned query setup failed: {setup_error}", evidence,
        ) from setup_error
    if evidence["cleanup_errors"]:
        cleanup_error = AuthorityError("; ".join(evidence["cleanup_errors"]))
        raise FakeEndpointSetupError(str(cleanup_error), evidence) from cleanup_error
    return evidence


def _close_fake_server_resource(
    evidence: dict[str, Any],
    name: str,
    resource: Any,
) -> None:
    if resource is None:
        return
    try:
        resource.Close()
    except Exception as exc:
        evidence["cleanup_errors"].append(f"{name} close failed: {exc}")


def _release_fake_server_io(
    evidence: dict[str, Any],
    native: WindowsSecurity,
    handle: Any,
    connection: Any,
) -> None:
    try:
        native.release_io_event(handle, connection)
    except Exception as exc:
        evidence["cleanup_errors"].append(
            f"connection_event release failed: {exc}",
        )
    try:
        retirement = native.release_io_handle(handle)
        if (
            retirement is not None
            and not retirement.wait(PENDING_IO_CLEANUP_SECONDS + 0.25)
        ):
            evidence["cleanup_errors"].append(
                "pipe retirement remained incomplete after the cleanup bound",
            )
    except Exception as exc:
        evidence["cleanup_errors"].append(f"pipe release failed: {exc}")


def fake_server(plan: dict[str, Any]) -> dict[str, Any]:
    native = WindowsSecurity()
    security = _prepare_owned_fake_query_security(
        native, plan["server_sid"], plan["client_sid"],
    )
    handle = None
    ready = None
    stop = None
    connection = None
    io_started = False
    count = 0
    operation_error: Exception | None = None
    try:
        descriptor = native.pipe_descriptor(security["observed_sid"], [plan["client_sid"]])
        handle = native.pipe.CreateNamedPipe(
            PIPE_NAMES["submission"], 3 | 0x40000000 | 0x80000,
            8, 1, 65536, 65536, 5000, descriptor,
        )
        ready = native.event.OpenEvent(2, False, plan["ready"])
        stop = native.event.OpenEvent(0x100000, False, plan["stop"])
        connection = native.types.OVERLAPPED()
        connection.hEvent = native.event.CreateEvent(None, True, False, None)
        native.event.SetEvent(ready)
        already_connected = False
        native._begin_io()
        io_started = True
        try:
            native.pipe.ConnectNamedPipe(handle, connection)
        except native.types.error as exc:
            already_connected = exc.winerror == 535
            _require(exc.winerror in {997, 535}, f"Unexpected fake endpoint connect failure {exc.winerror}")
        if not already_connected:
            native.finish_io(handle, connection, 10)
        try:
            count = len(native.read(handle, 65536, 5))
        except AuthorityError as exc:
            expected = {"Named-pipe peer closed before completing a frame",
                        "Named-pipe peer disconnected (109)", "Named-pipe peer disconnected (232)",
                        "Named-pipe peer disconnected (233)"}
            if str(exc) not in expected:
                raise
        except native.types.error as exc:
            _require(exc.winerror in {109, 232, 233}, f"Unexpected fake-server read error {exc.winerror}")
        _require(native.event.WaitForSingleObject(stop, 15000) == 0, "Fake server stop timeout")
    except Exception as exc:
        operation_error = exc
    finally:
        if handle is not None and connection is not None:
            _release_fake_server_io(security, native, handle, connection)
        elif handle is not None:
            _close_fake_server_resource(security, "pipe", handle)
        elif connection is not None:
            _close_fake_server_resource(
                security, "connection_event", connection.hEvent,
            )
        _close_fake_server_resource(security, "stop_gate", stop)
        _close_fake_server_resource(security, "ready_gate", ready)
        if io_started:
            native._end_io()
    if operation_error is not None:
        raise FakeEndpointSetupError(
            f"Fake endpoint failed: {operation_error}", security,
        ) from operation_error
    if security["cleanup_errors"]:
        cleanup_error = AuthorityError("; ".join(security["cleanup_errors"]))
        raise FakeEndpointSetupError(str(cleanup_error), security) from cleanup_error
    return {
        "candidate_bytes_received": count,
        "passed": count == 0,
        "security": security,
    }


def sidecars(plan: dict[str, Any]) -> dict[str, Any]:
    """Hold an auxiliary real SQLite WAL transaction under the actual Authority token."""
    native = WindowsSecurity()
    database = Path(r"C:\ProgramData\UACP\acceptance-sidecar.sqlite3")
    ready = native.event.OpenEvent(2, False, plan["ready"])
    stop = native.event.OpenEvent(0x100000, False, plan["stop"])
    try:
        with sqlite3.connect(database) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("CREATE TABLE fixture (value TEXT)")
            connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("INSERT INTO fixture VALUES ('synthetic')")
            files = [str(database), str(database) + "-wal", str(database) + "-shm"]
            _require(all(Path(path).is_file() for path in files), "Auxiliary SQLite sidecars missing")
            native.event.SetEvent(ready)
            _require(native.event.WaitForSingleObject(stop, 30000) == 0, "Sidecar control deadline exceeded")
    finally:
        ready.Close()
        stop.Close()
    return {"files": files, "classification": "auxiliary_native_transaction", "passed": True}


def perform(plan: dict[str, Any]) -> dict[str, Any]:
    action = plan["action"]
    if action == "snapshot":
        return {"source": source_snapshot(), "preflight": preflight(), "passed": True}
    if action == "audit":
        return {"audit": audit_snapshot(), "passed": True}
    if action == "review_state":
        return review_state(plan)
    if action == "review_binding":
        return reviewer_binding(plan)
    if action == "access":
        return access_checks(plan)
    if action == "submission":
        return submission()
    if action == "client_access_diagnostic":
        native = WindowsSecurity()
        return {
            "diagnostic": client_access_matrix(native, plan["expected_sid"]),
            "passed": True,
        }
    if action == "four_case_reproduction":
        # Isolated Python omits the protected helper directory from sys.path.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import pipe_reproduction

        progress_path = Path(plan["progress_path"])

        def wait_with_trace(native: WindowsSecurity, endpoint: str) -> dict[str, Any]:
            calls: list[dict[str, Any]] = []
            outcome = _wait_for_pipe(native, endpoint, calls)
            outcome["api_calls"] = calls
            return outcome

        def save_progress(value: dict[str, Any]) -> None:
            temporary = progress_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
            temporary.replace(progress_path)

        return {
            "diagnostic": pipe_reproduction.run_client(
                WindowsSecurity(), plan["cases"], plan["expected_sid"], wait_with_trace,
                save_progress,
            ),
            "passed": True,
        }
    if action == "review":
        return review(plan)
    if action == "prepare_review":
        return prepare_review(plan)
    if action == "unconfigured":
        return unconfigured_request(plan)
    if action == "evidence":
        return evidence_suite()
    if action == "bulk":
        return bulk_reviews(plan)
    if action == "containment":
        return containment(plan)
    if action == "peer":
        return peer(plan)
    if action == "fake":
        return fake_server(plan)
    if action == "sidecars":
        return sidecars(plan)
    if action == "request":
        reply = exchange(plan["channel"], plan["request"])
        passed = refused(reply) if plan["expect"] == "refused" else reply.get("response", {}).get("ok") is True
        return {"reply": reply, "passed": passed}
    raise ValueError(f"Unknown native probe action: {action}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Protected native synthetic Windows probe; never provisions")
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if os.name != "nt" or INSTALL_ROOT not in Path(__file__).resolve().parents:
        parser.error("Native probes must run from the protected installation on Windows")
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    try:
        result = {"token": _token(), "result": perform(plan)}
    except (AuthorityError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        result = {"token": _token(), "error": type(exc).__name__,
                  "winerror": getattr(exc, "winerror", None), "detail": str(exc), "result": {"passed": False}}
        if isinstance(exc, FakeEndpointSetupError):
            result["fixture_evidence"] = exc.evidence
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    raise SystemExit(0 if result["result"]["passed"] else 1)


if __name__ == "__main__":
    main()
