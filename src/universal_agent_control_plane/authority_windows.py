from __future__ import annotations

import argparse
import importlib
import json
import logging
import ntpath
import os
import sqlite3
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
from queue import Empty, Full, Queue
from typing import Any

from pydantic import ValidationError

from .authority import AuthorityApplication, AuthorityError, AuthorityStore, Channel
from .authority_models import AuthorityConfig, CandidateBundle, MAX_FRAME_BYTES, REQUEST_ADAPTER
from .component_validation import validate_static_inventory, validator_toolchain_digest

CONFIG_PATH = Path(r"C:\ProgramData\UACP\authority.json")
INSTALL_ROOT = Path(r"C:\Program Files\UACP")
PIPE_NAMES: dict[Channel, str] = {
    "submission": r"\\.\pipe\UACP.Authority.Submission.v1",
    "reviewer": r"\\.\pipe\UACP.Authority.Reviewer.v1",
    "validator": r"\\.\pipe\UACP.Authority.Validator.v1",
}
SYSTEM_SID = "S-1-5-18"
ADMIN_SID = "S-1-5-32-544"
TRUSTED_INSTALLER_SID = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
WRITE_RIGHTS = 0x40000000 | 0x10000000 | 0x10000 | 0x40000 | 0x80000 | 0x2 | 0x4 | 0x10 | 0x40 | 0x100
READ_RIGHTS = 0x80000000 | 0x10000000 | 0x1
ANCESTOR_RIGHTS = 0x10000000 | 0x10000 | 0x40000 | 0x80000 | 0x40
FILE_ALL_ACCESS = 0x1F01FF
FILE_READ_ATTRIBUTES = 0x80
CLIENT_PIPE_RIGHTS = 0x1 | 0x2 | 0x100000
CLIENT_PIPE_ALLOW_RIGHTS = CLIENT_PIPE_RIGHTS | FILE_READ_ATTRIBUTES
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_QUERY_SETUP = 0x61000
TOKEN_QUERY = 0x8
TOKEN_QUERY_SETUP = 0x60008
OWNER_SECURITY_INFORMATION = 0x1
GROUP_SECURITY_INFORMATION = 0x2
DACL_SECURITY_INFORMATION = 0x4
LABEL_SECURITY_INFORMATION = 0x10
SE_KERNEL_OBJECT = 6
SYSTEM_MANDATORY_LABEL_ACE = 0x11
PIPE_DACL_SECURITY_INFORMATION = (
    OWNER_SECURITY_INFORMATION | GROUP_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
)
PEER_DISCONNECT_ERRORS = {109, 232, 233}
PENDING_IO_CLEANUP_SECONDS = 5.0
DIAGNOSTIC_EVENT_LIMIT = 16384
DIAGNOSTIC_FORCED_EVENT_RESERVE = 32
STORAGE_REFUSAL_RETRY_LIMIT = 3
STORAGE_REFUSAL_RETRY_SECONDS = 0.5
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _FixedWindowsAncestorPolicy:
    owner_sids: frozenset[str]
    controller_sids: frozenset[str]
    controller_aces: frozenset[tuple[str, int, str, int, int]] = frozenset()


def _windows_path_key(path: Path | str) -> str:
    value = ntpath.normcase(os.fspath(path))
    drive, tail = ntpath.splitdrive(value)
    if drive and tail and not tail.strip("\\"):
        return drive + "\\"
    return value.rstrip("\\")


_FIXED_WINDOWS_ANCESTOR_POLICIES = {
    _windows_path_key("C:\\"): _FixedWindowsAncestorPolicy(
        frozenset({SYSTEM_SID, ADMIN_SID, TRUSTED_INSTALLER_SID}),
        frozenset({SYSTEM_SID, ADMIN_SID}),
    ),
    _windows_path_key("C:\\Program Files"): _FixedWindowsAncestorPolicy(
        frozenset({SYSTEM_SID, ADMIN_SID, TRUSTED_INSTALLER_SID}),
        frozenset({SYSTEM_SID, ADMIN_SID}),
        # This exact direct ACE is the only TrustedInstaller DACL allowance.
        frozenset({
            (TRUSTED_INSTALLER_SID, 0, TRUSTED_INSTALLER_SID, FILE_ALL_ACCESS, 0),
        }),
    ),
    _windows_path_key("C:\\ProgramData"): _FixedWindowsAncestorPolicy(
        frozenset({SYSTEM_SID, ADMIN_SID}),
        frozenset({SYSTEM_SID, ADMIN_SID}),
    ),
}


def _path_refusal(path: Path, context: str, reason: str, details: str = "") -> AuthorityError:
    path_text = os.fspath(path)
    if len(path_text) > 512:
        path_text = path_text[:509] + "..."
    return AuthorityError(f"{context[:80]}: {reason} (path={path_text!r}{details})")


class IdentityCleanupError(RuntimeError):
    """A failed revert must stop the listener, not continue handling requests."""


class _FrameSizeError(AuthorityError):
    """An encoded frame is too large; no bytes have been written."""


class _ConnectionFailure(AuthorityError):
    """The peer disconnected or its connection deadline expired."""


class _AuthorityStorageUnavailable(AuthorityError):
    """The Authority explicitly refused an operation after storage rollback."""


@dataclass
class _PendingIo:
    handle: Any
    overlapped: Any
    retained: tuple[Any, ...]
    event_released: bool = False
    handle_released: bool = False
    completed: bool = False
    worker_started: bool = False
    handle_closed: bool = False
    event_closed: bool = False
    failed: bool = False
    last_error_log: float = 0.0
    retired: threading.Event = field(default_factory=threading.Event)


_PROCESS_PENDING_IO: list[_PendingIo] = []
_PROCESS_PENDING_IO_LOCK = threading.Lock()


def _release_io_event(
    native: WindowsSecurity, handle: Any, overlapped: Any,
) -> None:
    if "_pending_io" in getattr(native, "__dict__", {}):
        native.release_io_event(handle, overlapped)
    else:
        overlapped.hEvent.Close()


def _release_io_handle(
    native: WindowsSecurity, handle: Any,
) -> threading.Event | None:
    if "_pending_io" in getattr(native, "__dict__", {}):
        return native.release_io_handle(handle)
    handle.Close()
    return None


class _InitialSubmissionDiagnostic:
    """Bounded, opt-in progress evidence; never records request contents."""

    def __init__(self) -> None:
        self.events: Queue[dict[str, Any]] = Queue(maxsize=256)
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.capturing = threading.Event()
        self.capturing.set()
        self.count = 0
        self.dropped = 0
        self.worker: threading.Thread | None = None

    def start(self, root: Path) -> None:
        path = root / "authority-initial-submission-diagnostic.jsonl"
        stream = path.open("x", encoding="utf-8")
        marker = root / "authority-initial-submission-diagnostic-stop"

        def write() -> None:
            marker_failed = False
            try:
                with stream:
                    while True:
                        if self.capturing.is_set() and not marker_failed:
                            try:
                                if marker.exists():
                                    self.capturing.clear()
                                    self.record("capture_stopped", force=True)
                            except OSError as exc:
                                marker_failed = True
                                self.record("marker_error", force=True, error=type(exc).__name__)
                        try:
                            entry = self.events.get(timeout=0.1)
                        except Empty:
                            if self.stopping.is_set() and self.events.empty():
                                break
                            continue
                        stream.write(json.dumps(entry, ensure_ascii=True) + "\n")
                        stream.flush()
                    with self.lock:
                        dropped = self.dropped
                    stream.write(json.dumps({"event": "diagnostic_closed", "dropped": dropped}) + "\n")
                    stream.flush()
            except OSError as exc:
                logger.error("Initial submission diagnostic writer failed: %s", type(exc).__name__)

        self.worker = threading.Thread(target=write, name="uacp-initial-diagnostic", daemon=True)
        self.worker.start()
        self.record("diagnostic_started", force=True, pid=os.getpid())

    def record(self, event: str, *, force: bool = False, **fields: Any) -> None:
        if not force and not self.capturing.is_set():
            return
        with self.lock:
            limit = DIAGNOSTIC_EVENT_LIMIT
            if not force:
                limit -= DIAGNOSTIC_FORCED_EVENT_RESERVE
            if self.count >= limit:
                self.dropped += 1
                return
            self.count += 1
            entry = {"event": event, "time": time.monotonic(),
                     "thread": threading.get_ident(), **fields}
            try:
                self.events.put_nowait(entry)
            except Full:
                self.dropped += 1

    def exception(
        self, stage: str, exc: BaseException, connection: int, *,
        channel: Channel | None = None,
    ) -> None:
        winerror = None
        cause: BaseException | None = exc
        for _ in range(8):
            if cause is None:
                break
            code = getattr(cause, "winerror", None)
            if isinstance(code, int):
                winerror = code
                break
            cause = cause.__cause__
        fields = {
            "stage": stage, "connection": connection, "error": type(exc).__name__,
            "winerror": winerror,
        }
        if channel is not None:
            fields["channel"] = channel
        self.record("exception", **fields)

    def shutdown(self) -> None:
        names = {
            "_listen_native", "_listen", "read_frame", "_read_exact", "read",
            "write_frame", "write", "finish_io", "_cancel_io", "_reap_pending_io",
            "handle", "submit", "SvcDoRun", "SvcStop", "run_authority", "join",
            "listen", "authenticated_client_sid",
        }
        threads = []
        frames = sys._current_frames()
        for ident, frame in frames.items():
            if len(threads) >= 64:
                break
            stack = []
            depth = 0
            while frame is not None and depth < 256 and len(stack) < 16:
                if frame.f_code.co_name in names:
                    stack.append({"function": frame.f_code.co_name, "line": frame.f_lineno})
                frame = frame.f_back
                depth += 1
            threads.append({"thread": ident, "stack": stack, "stack_truncated": frame is not None})
        self.record("shutdown_requested", force=True, threads=threads,
                    threads_truncated=len(frames) > len(threads))

    def finish(self) -> None:
        self.stopping.set()
        if self.worker is not None:
            self.worker.join(0.25)


class WindowsSecurity:
    def __init__(self) -> None:
        if os.name != "nt":
            raise AuthorityError("Native authority requires Windows")
        try:
            self.security = importlib.import_module("win32security")
            self.api = importlib.import_module("win32api")
            self.file = importlib.import_module("win32file")
            self.pipe = importlib.import_module("win32pipe")
            self.event = importlib.import_module("win32event")
            self.types = importlib.import_module("pywintypes")
        except ImportError as exc:
            raise AuthorityError("Install the optional windows-service extra in the project environment") from exc
        self._pending_io: dict[int, _PendingIo] = {}
        self._pending_io_lock = threading.Lock()
        self._pending_io_queue: Queue[tuple[int, _PendingIo] | int] = Queue()
        self._pending_io_worker: threading.Thread | None = None
        self._active_io = 0
        self._worker_stop_requested = False
        self._worker_stop_generation = 0

    @contextmanager
    def errors(self) -> Iterator[None]:
        try:
            yield
        except self.types.error as exc:
            raise AuthorityError(f"Windows security/IPC operation failed ({exc.winerror})") from exc

    @contextmanager
    def _connection_errors(self) -> Iterator[None]:
        try:
            yield
        except self.types.error as exc:
            if exc.winerror not in PEER_DISCONNECT_ERRORS:
                raise
            raise _ConnectionFailure(f"Named-pipe peer disconnected ({exc.winerror})") from exc

    def current_sid(self) -> str:
        token = self.security.OpenProcessToken(self.api.GetCurrentProcess(), 0x8)
        try:
            return self.security.ConvertSidToStringSid(
                self.security.GetTokenInformation(token, self.security.TokenUser)[0],
            )
        finally:
            token.Close()

    def service_sid(self, name: str) -> str:
        sid, _, _ = self.security.LookupAccountName(None, "NT SERVICE\\" + name)
        return self.security.ConvertSidToStringSid(sid)

    def protected_path(
        self, path: Path, writers: set[str], *, ancestor: bool = False, descendant: bool = False,
        readers: set[str] | None = None, context: str = "protected_path",
    ) -> None:
        if not path.exists() or path.is_symlink():
            raise _path_refusal(path, context, "Protected path is missing or is a link")
        if path.lstat().st_file_attributes & 0x400:
            raise _path_refusal(path, context, "Protected paths cannot be reparse points")
        fixed_policy = _FIXED_WINDOWS_ANCESTOR_POLICIES.get(_windows_path_key(path))
        descriptor = self.security.GetFileSecurity(str(path), 0x1 | 0x4)
        owner = self.security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())
        owner_sids = fixed_policy.owner_sids if fixed_policy else writers
        controller_sids = fixed_policy.controller_sids if fixed_policy else writers
        if owner not in owner_sids:
            raise _path_refusal(
                path, context, "Protected path has an unauthorized owner",
                f", owner_sid={owner[:184]}",
            )
        control, _ = descriptor.GetSecurityDescriptorControl()
        if not ancestor and not descendant and fixed_policy is None and not control & 0x1000:
            raise _path_refusal(
                path, context, "Protected path must have inheritance disabled",
                f", owner_sid={owner[:184]}",
            )
        dacl = descriptor.GetSecurityDescriptorDacl()
        if dacl is None:
            raise _path_refusal(
                path, context, "Protected path has a NULL DACL",
                f", owner_sid={owner[:184]}",
            )
        for index in range(dacl.GetAceCount()):
            header, mask, sid = dacl.GetAce(index)
            ace_type, flags = header
            if flags & 0x8 and ancestor:
                continue
            ace_sid = self.security.ConvertSidToStringSid(sid)
            if ace_type not in {0, 1}:
                raise _path_refusal(
                    path, context, "Unsupported ACL entry; protection cannot be verified",
                    f", owner_sid={owner[:184]}, ace_sid={ace_sid[:184]}, "
                    f"ace_type={ace_type}, mask=0x{mask:08X}, flags=0x{flags:02X}",
                )
            mutation_rights = ANCESTOR_RIGHTS if ancestor or fixed_policy else WRITE_RIGHTS
            allowed_controller_ace = bool(
                fixed_policy
                and (owner, ace_type, ace_sid, mask, flags) in fixed_policy.controller_aces
            )
            if ace_type == 0 and mask & mutation_rights:
                if ace_sid not in controller_sids and not allowed_controller_ace:
                    raise _path_refusal(
                        path, context, "Protected path grants write/control rights to another identity",
                        f", owner_sid={owner[:184]}, ace_sid={ace_sid[:184]}, "
                        f"mask=0x{mask:08X}, flags=0x{flags:02X}",
                    )
            if ace_type == 0 and readers is not None and mask & READ_RIGHTS:
                if ace_sid not in readers:
                    raise _path_refusal(
                        path, context, "Protected records grant direct read rights to another identity",
                        f", owner_sid={owner[:184]}, ace_sid={ace_sid[:184]}, "
                        f"mask=0x{mask:08X}, flags=0x{flags:02X}",
                    )

    def authenticated_client_sid(self, handle: Any) -> str:
        with self.errors():
            return self._client_sid(handle)

    def _client_sid(self, handle: Any) -> str:
        try:
            self.security.ImpersonateNamedPipeClient(handle)
        except self.types.error as exc:
            raise AuthorityError("Windows client impersonation failed") from exc
        try:
            token = self.security.OpenThreadToken(self.api.GetCurrentThread(), 0x8, True)
            try:
                level = self.security.GetTokenInformation(token, self.security.TokenImpersonationLevel)
                if level < self.security.SecurityIdentification:
                    raise AuthorityError("Anonymous client token is not accepted")
                groups = self.security.GetTokenInformation(token, self.security.TokenGroups)
                if any(self.security.ConvertSidToStringSid(sid) == ADMIN_SID for sid, _ in groups):
                    raise AuthorityError("Application clients must not use an administrator account")
                return self.security.ConvertSidToStringSid(
                    self.security.GetTokenInformation(token, self.security.TokenUser)[0],
                )
            finally:
                token.Close()
        finally:
            try:
                self.security.RevertToSelf()
            except self.types.error as exc:
                raise IdentityCleanupError("Cannot revert client identity; listener must stop") from exc

    def verify_server(self, handle: Any, expected_sid: str) -> None:
        pid = self.pipe.GetNamedPipeServerProcessId(handle)
        process = self.api.OpenProcess(0x1000, False, pid)
        try:
            token = self.security.OpenProcessToken(process, 0x8)
            try:
                actual_sid = self.security.ConvertSidToStringSid(
                    self.security.GetTokenInformation(token, self.security.TokenUser)[0],
                )
                if actual_sid != expected_sid:
                    raise AuthorityError("Named-pipe server has an unexpected Windows identity")
            finally:
                token.Close()
        finally:
            process.Close()

    def pipe_descriptor(self, service_sid: str, client_sids: list[str]) -> Any:
        dacl = self.security.ACL()
        dacl.AddAccessAllowedAce(
            2, 0x1F01FF, self.security.ConvertStringSidToSid(service_sid),
        )
        for sid in client_sids:
            dacl.AddAccessAllowedAce(
                2, CLIENT_PIPE_ALLOW_RIGHTS, self.security.ConvertStringSidToSid(sid),
            )
        descriptor = self.security.SECURITY_DESCRIPTOR()
        descriptor.SetSecurityDescriptorDacl(True, dacl, False)
        attributes = self.types.SECURITY_ATTRIBUTES()
        attributes.SECURITY_DESCRIPTOR = descriptor
        attributes.bInheritHandle = False
        return attributes

    def _acl_snapshot(self, acl: Any) -> list[dict[str, Any]]:
        if acl is None:
            return []
        aces: list[dict[str, Any]] = []
        for index in range(acl.GetAceCount()):
            header, mask, sid = acl.GetAce(index)
            ace_type, ace_flags = header
            aces.append({
                "type": ace_type,
                "flags": ace_flags,
                "mask": mask,
                "sid": self.security.ConvertSidToStringSid(sid),
            })
        return aces

    def _dacl_descriptor_snapshot(self, descriptor: Any) -> dict[str, Any]:
        owner = descriptor.GetSecurityDescriptorOwner()
        group = descriptor.GetSecurityDescriptorGroup()
        return {
            "owner_sid": self.security.ConvertSidToStringSid(owner) if owner is not None else None,
            "group_sid": self.security.ConvertSidToStringSid(group) if group is not None else None,
            "aces": self._acl_snapshot(descriptor.GetSecurityDescriptorDacl()),
        }

    def _mandatory_label_snapshot(self, descriptor: Any) -> dict[str, Any]:
        sacl = descriptor.GetSecurityDescriptorSacl()
        labels = [
            ace for ace in self._acl_snapshot(sacl)
            if ace["type"] == SYSTEM_MANDATORY_LABEL_ACE
        ]
        return {
            "status": "observed" if labels else "unavailable",
            "labels": labels,
        }

    @staticmethod
    def _observation_failure(error: Exception) -> dict[str, Any]:
        return {
            "status": "failed",
            "error": str(error),
            "error_type": type(error).__name__,
            "winerror": getattr(error, "winerror", None),
        }

    def capture_pipe_security_evidence(
        self,
        config: AuthorityConfig,
        channel: Channel,
        handle: Any,
        attributes: Any,
    ) -> dict[str, Any]:
        """Observe the live pipe DACL and label without changing security."""
        evidence: dict[str, Any] = {
            "phase": "authority_pipe_security_observation",
            "status": "blocked",
            "channel": channel,
            "pipe_name": PIPE_NAMES[channel],
            "stage": "after_create_before_accept",
            "requested_security_information": {
                "dacl": {
                    "value": hex(PIPE_DACL_SECURITY_INFORMATION),
                    "names": [
                        "OWNER_SECURITY_INFORMATION",
                        "GROUP_SECURITY_INFORMATION",
                        "DACL_SECURITY_INFORMATION",
                    ],
                },
                "mandatory_label": {
                    "value": hex(LABEL_SECURITY_INFORMATION),
                    "names": ["LABEL_SECURITY_INFORMATION"],
                },
            },
            "full_sacl_requested": False,
            "existing_handle_rights": {
                "required": "READ_CONTROL",
                "source": "existing CreateNamedPipe server handle",
                "status": "not_confirmed",
            },
            "intended": {},
            "observed": {},
        }
        descriptor = attributes.SECURITY_DESCRIPTOR
        try:
            evidence["intended"]["dacl"] = {
                "status": "observed",
                **self._dacl_descriptor_snapshot(descriptor),
            }
        except (self.types.error, OSError, AttributeError, TypeError, ValueError) as exc:
            evidence["intended"]["dacl"] = self._observation_failure(exc)
        try:
            evidence["intended"]["mandatory_label"] = self._mandatory_label_snapshot(
                descriptor,
            )
        except (self.types.error, OSError, AttributeError, TypeError, ValueError) as exc:
            evidence["intended"]["mandatory_label"] = self._observation_failure(exc)

        try:
            observed = self.security.GetSecurityInfo(
                handle, SE_KERNEL_OBJECT, PIPE_DACL_SECURITY_INFORMATION,
            )
            evidence["observed"]["dacl"] = {
                "status": "observed",
                **self._dacl_descriptor_snapshot(observed),
            }
            evidence["existing_handle_rights"]["status"] = "confirmed"
        except (self.types.error, OSError, AttributeError, TypeError, ValueError) as exc:
            evidence["observed"]["dacl"] = self._observation_failure(exc)

        try:
            label_descriptor = self.security.GetSecurityInfo(
                handle, SE_KERNEL_OBJECT, LABEL_SECURITY_INFORMATION,
            )
            evidence["observed"]["mandatory_label"] = self._mandatory_label_snapshot(
                label_descriptor,
            )
        except (self.types.error, OSError, AttributeError, TypeError, ValueError) as exc:
            evidence["observed"]["mandatory_label"] = self._observation_failure(exc)

        observed_outcomes = [
            evidence["observed"]["dacl"].get("status"),
            evidence["observed"]["mandatory_label"].get("status"),
        ]
        intended_outcomes = [
            evidence["intended"]["dacl"].get("status"),
            evidence["intended"]["mandatory_label"].get("status"),
        ]
        evidence["status"] = (
            "complete" if all(status != "failed" for status in observed_outcomes + intended_outcomes)
            else "partial"
        )
        evidence["evidence_retention"] = {"status": "passed"}
        try:
            self._retain_pipe_security_evidence(config, channel, evidence)
        except (OSError, TypeError, ValueError) as exc:
            evidence["evidence_retention"] = self._observation_failure(exc)
            evidence["status"] = "partial"
            logger.warning(
                "Authority pipe security evidence retention failed for %s: %s",
                channel,
                exc,
            )
        return evidence

    def _retain_pipe_security_evidence(
        self,
        config: AuthorityConfig,
        channel: Channel,
        evidence: dict[str, Any],
    ) -> None:
        evidence_path = (
            Path(config.state_root) / f"authority-pipe-{channel}-security.json"
        )
        temporary = evidence_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(evidence, sort_keys=True, ensure_ascii=True, allow_nan=False),
            encoding="utf-8",
        )
        temporary.replace(evidence_path)

    def _authority_query_recipients(self, config: AuthorityConfig) -> list[str]:
        recipients = list(dict.fromkeys([
            config.validator_sid,
            *config.submitter_sids,
            *config.reviewer_sids,
        ]))
        forbidden = {config.authority_sid, SYSTEM_SID, ADMIN_SID}
        recipients = [sid for sid in recipients if sid not in forbidden]
        if not recipients:
            raise AuthorityError("Authority query setup has no protected client recipients")
        return recipients

    def _kernel_descriptor_snapshot(self, handle: Any) -> tuple[dict[str, Any], Any]:
        descriptor = self.security.GetSecurityInfo(
            handle, SE_KERNEL_OBJECT, PIPE_DACL_SECURITY_INFORMATION,
        )
        dacl = descriptor.GetSecurityDescriptorDacl()
        return self._dacl_descriptor_snapshot(descriptor), dacl

    def _validate_query_dacl(
        self,
        snapshot: dict[str, Any],
        recipients: list[str],
        rights: int,
        object_name: str,
    ) -> None:
        direct_allowed: dict[str, int] = {}
        for ace in snapshot["aces"]:
            sid = ace["sid"]
            if sid not in recipients:
                continue
            if ace["type"] != 0:
                raise AuthorityError(
                    f"{object_name} DACL contains unsupported non-allowed ACE for protected client {sid}"
                )
            if ace["flags"] != 0:
                raise AuthorityError(
                    f"{object_name} DACL contains unsupported inherited or flagged ACE for protected client {sid}"
                )
            if ace["mask"] != rights:
                raise AuthorityError(
                    f"{object_name} DACL grants broader or different rights to protected client {sid}"
                )
            direct_allowed[sid] = direct_allowed.get(sid, 0) + 1
        missing = [sid for sid in recipients if direct_allowed.get(sid, 0) == 0]
        duplicates = [sid for sid, count in direct_allowed.items() if count > 1]
        if missing:
            raise AuthorityError(f"{object_name} DACL readback missing exact query ACE for {missing}")
        if duplicates:
            raise AuthorityError(f"{object_name} DACL readback contains duplicate query ACE for {duplicates}")

    def _validate_descriptor_preservation(
        self,
        before: dict[str, Any],
        after: dict[str, Any],
        recipients: list[str],
        rights: int,
        added: list[str],
        object_name: str,
    ) -> None:
        if before["owner_sid"] != after["owner_sid"]:
            raise AuthorityError(f"{object_name} owner changed during query setup")
        if before["group_sid"] != after["group_sid"]:
            raise AuthorityError(f"{object_name} group changed during query setup")

        def ace_key(ace: dict[str, Any]) -> tuple[int, int, int, str]:
            return (ace["type"], ace["flags"], ace["mask"], ace["sid"])

        expected = [ace_key(ace) for ace in before["aces"]]
        expected.extend((0, 0, rights, sid) for sid in added)
        observed = [ace_key(ace) for ace in after["aces"]]

        expected_remaining = list(expected)
        observed_remaining = list(observed)
        for key in list(expected_remaining):
            if key in observed_remaining:
                expected_remaining.remove(key)
                observed_remaining.remove(key)
        if observed_remaining or expected_remaining:
            raise AuthorityError(
                f"{object_name} DACL changed beyond exact query ACE additions "
                f"(missing={expected_remaining}, unexpected={observed_remaining})"
            )

    def _ensure_query_dacl(
        self,
        dacl: Any,
        recipients: list[str],
        rights: int,
        object_name: str,
    ) -> list[str]:
        if dacl is None:
            raise AuthorityError(f"{object_name} DACL is NULL")
        present: set[str] = set()
        for index in range(dacl.GetAceCount()):
            header, mask, sid = dacl.GetAce(index)
            ace_type, ace_flags = header
            sid_text = self.security.ConvertSidToStringSid(sid)
            if sid_text not in recipients:
                continue
            if ace_type != 0:
                raise AuthorityError(
                    f"{object_name} DACL contains unsupported non-allowed ACE for protected client {sid_text}"
                )
            if ace_flags != 0:
                raise AuthorityError(
                    f"{object_name} DACL contains unsupported inherited or flagged ACE for protected client {sid_text}"
                )
            if mask != rights:
                raise AuthorityError(
                    f"{object_name} DACL grants broader or different rights to protected client {sid_text}"
                )
            present.add(sid_text)
        added: list[str] = []
        for sid in recipients:
            if sid in present:
                continue
            dacl.AddAccessAllowedAce(2, rights, self.security.ConvertStringSidToSid(sid))
            added.append(sid)
        return added

    def configure_authority_query_access(self, config: AuthorityConfig) -> dict[str, Any]:
        """Establish only the fixed process/token query grants under the Authority identity."""
        recipients = self._authority_query_recipients(config)
        pid = self.api.GetCurrentProcessId()
        actual_sid = self.current_sid()
        evidence: dict[str, Any] = {
            "phase": "authority_service_startup_query_setup",
            "status": "blocked",
            "authority_pid": pid,
            "authority_sid": actual_sid,
            "recipient_sids": recipients,
            "process": {
                "requested_access": hex(PROCESS_QUERY_SETUP),
                "granted_access": hex(PROCESS_QUERY_LIMITED_INFORMATION),
            },
            "token": {
                "requested_access": hex(TOKEN_QUERY_SETUP),
                "granted_access": hex(TOKEN_QUERY),
            },
        }
        if actual_sid != config.authority_sid:
            evidence["status"] = "failed"
            evidence["error"] = "Authority startup process has an unexpected SID"
            try:
                self._retain_authority_query_evidence(config, evidence)
            except Exception as retention_error:
                evidence["evidence_retention_error"] = str(retention_error)
            raise AuthorityError(str(evidence["error"]))

        process = None
        token = None
        try:
            process = self.api.OpenProcess(PROCESS_QUERY_SETUP, False, pid)
            evidence["process"]["handle_acquired"] = True
            before, process_dacl = self._kernel_descriptor_snapshot(process)
            evidence["process"]["dacl_before"] = before
            added = self._ensure_query_dacl(
                process_dacl, recipients, PROCESS_QUERY_LIMITED_INFORMATION, "Authority process",
            )
            evidence["process"]["aces_added"] = added
            if added:
                self.security.SetSecurityInfo(
                    process,
                    SE_KERNEL_OBJECT,
                    DACL_SECURITY_INFORMATION,
                    None,
                    None,
                    process_dacl,
                    None,
                )
                evidence["process"]["update_completed"] = True
            else:
                evidence["process"]["update_completed"] = True
                evidence["process"]["idempotent"] = True
            process_after, _ = self._kernel_descriptor_snapshot(process)
            evidence["process"]["dacl_after"] = process_after
            self._validate_descriptor_preservation(
                before,
                process_after,
                recipients,
                PROCESS_QUERY_LIMITED_INFORMATION,
                added,
                "Authority process",
            )
            self._validate_query_dacl(
                process_after,
                recipients,
                PROCESS_QUERY_LIMITED_INFORMATION,
                "Authority process",
            )

            token = self.security.OpenProcessToken(process, TOKEN_QUERY_SETUP)
            evidence["token"]["handle_acquired"] = True
            before, token_dacl = self._kernel_descriptor_snapshot(token)
            evidence["token"]["dacl_before"] = before
            added = self._ensure_query_dacl(token_dacl, recipients, TOKEN_QUERY, "Authority token")
            evidence["token"]["aces_added"] = added
            if added:
                self.security.SetSecurityInfo(
                    token,
                    SE_KERNEL_OBJECT,
                    DACL_SECURITY_INFORMATION,
                    None,
                    None,
                    token_dacl,
                    None,
                )
                evidence["token"]["update_completed"] = True
            else:
                evidence["token"]["update_completed"] = True
                evidence["token"]["idempotent"] = True
            token_after, _ = self._kernel_descriptor_snapshot(token)
            evidence["token"]["dacl_after"] = token_after
            self._validate_descriptor_preservation(
                before,
                token_after,
                recipients,
                TOKEN_QUERY,
                added,
                "Authority token",
            )
            self._validate_query_dacl(
                token_after,
                recipients,
                TOKEN_QUERY,
                "Authority token",
            )
            evidence["status"] = "passed"
            return evidence
        except Exception as exc:
            evidence["error"] = str(exc)
            evidence["status"] = "failed"
            if getattr(exc, "winerror", None) is not None:
                evidence["winerror"] = exc.winerror
            if not isinstance(exc, AuthorityError):
                raise AuthorityError(
                    f"Authority process/token query setup failed ({getattr(exc, 'winerror', 'unknown')})"
                ) from exc
            raise
        finally:
            close_error = None
            if token is not None:
                evidence["token"]["handle_close_attempted"] = True
                try:
                    token.Close()
                    evidence["token"]["handle_close_succeeded"] = True
                except Exception as exc:
                    evidence["token"]["handle_close_succeeded"] = False
                    evidence["token"]["handle_close_error"] = str(exc)
                    close_error = "Authority token handle close failed"
            if process is not None:
                evidence["process"]["handle_close_attempted"] = True
                try:
                    process.Close()
                    evidence["process"]["handle_close_succeeded"] = True
                except Exception as exc:
                    evidence["process"]["handle_close_succeeded"] = False
                    evidence["process"]["handle_close_error"] = str(exc)
                    close_error = close_error or "Authority process handle close failed"
            setup_failed = evidence["status"] == "failed"
            if close_error is not None and not setup_failed:
                evidence["status"] = "failed"
                evidence["error"] = close_error
            try:
                self._retain_authority_query_evidence(config, evidence)
            except Exception as retention_error:
                evidence["evidence_retention_error"] = str(retention_error)
                if evidence["status"] == "passed":
                    evidence["status"] = "failed"
                    evidence["error"] = "Authority query setup evidence retention failed"
                    raise AuthorityError(str(evidence["error"])) from retention_error
            if close_error is not None and not setup_failed:
                raise AuthorityError(close_error)

    def _retain_authority_query_evidence(
        self,
        config: AuthorityConfig,
        evidence: dict[str, Any],
    ) -> None:
        state_root = Path(config.state_root)
        state_root.mkdir(parents=True, exist_ok=True)
        evidence_path = state_root / "authority-query-setup.json"
        temporary = evidence_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(evidence, sort_keys=True, ensure_ascii=True, allow_nan=False),
            encoding="utf-8",
        )
        temporary.replace(evidence_path)

    def _pending_io_state(self) -> tuple[dict[int, _PendingIo], threading.Lock]:
        if not hasattr(self, "_pending_io"):
            self._pending_io = {}
            self._pending_io_lock = threading.Lock()
            self._pending_io_queue = Queue()
            self._pending_io_worker = None
            self._active_io = 0
            self._worker_stop_requested = False
            self._worker_stop_generation = 0
        return self._pending_io, self._pending_io_lock

    def _begin_io(self) -> None:
        _, pending_lock = self._pending_io_state()
        with pending_lock:
            self._active_io += 1
            worker = self._pending_io_worker
            if worker is not None and worker.is_alive():
                if self._worker_stop_requested:
                    self._worker_stop_generation += 1
                    self._worker_stop_requested = False
                return
            worker = threading.Thread(
                target=self._pending_io_worker_loop,
                name="uacp-pending-pipe-io",
                daemon=False,
            )
            self._pending_io_worker = worker
        try:
            worker.start()
        except Exception as exc:
            with pending_lock:
                self._active_io -= 1
                if self._pending_io_worker is worker:
                    self._pending_io_worker = None
            raise AuthorityError("Cannot establish pending named-pipe I/O owner") from exc

    def _end_io(self) -> None:
        pending_io, pending_lock = self._pending_io_state()
        with pending_lock:
            if self._active_io <= 0:
                raise AuthorityError("Named-pipe I/O lease accounting is invalid")
            self._active_io -= 1
            worker = self._pending_io_worker
            if (
                self._active_io or pending_io or self._worker_stop_requested
                or worker is None or not worker.is_alive()
            ):
                return
            self._worker_stop_requested = True
            self._worker_stop_generation += 1
            self._pending_io_queue.put(self._worker_stop_generation)

    def _defer_pending_io(
        self, handle: Any, overlapped: Any, *retained: Any,
    ) -> None:
        pending_io, pending_lock = self._pending_io_state()
        with pending_lock:
            key = id(handle)
            existing = pending_io.get(key)
            if existing is not None and existing.overlapped is not overlapped:
                raise AuthorityError("Named-pipe handle has multiple pending operations")
            if existing is None:
                pending = _PendingIo(
                    handle=handle, overlapped=overlapped, retained=retained,
                )
                pending_io[key] = pending
                with _PROCESS_PENDING_IO_LOCK:
                    _PROCESS_PENDING_IO.append(pending)

    def _close_pending_io(
        self, key: int, pending: _PendingIo,
    ) -> bool:
        pending_io, pending_lock = self._pending_io_state()
        with pending_lock:
            if (
                pending.completed and pending.event_released and pending.handle_released
                and pending_io.get(key) is pending
            ):
                close = True
            else:
                close = False
        if not close:
            return False
        errors = []
        if not pending.handle_closed:
            try:
                pending.handle.Close()
                pending.handle_closed = True
            except Exception as exc:
                errors.append(type(exc).__name__)
        if not pending.event_closed:
            try:
                pending.overlapped.hEvent.Close()
                pending.event_closed = True
            except Exception as exc:
                errors.append(type(exc).__name__)
        if pending.handle_closed and pending.event_closed:
            with pending_lock:
                if pending_io.get(key) is pending:
                    del pending_io[key]
            with _PROCESS_PENDING_IO_LOCK:
                if pending in _PROCESS_PENDING_IO:
                    _PROCESS_PENDING_IO.remove(pending)
            if not pending.failed:
                pending.retired.set()
        if errors:
            self._log_pending_io_error(
                pending,
                "Deferred named-pipe cleanup failed after pending I/O completed: %s",
                ", ".join(errors),
            )
        return pending.handle_closed and pending.event_closed

    def _queue_pending_io(self, key: int, pending: _PendingIo) -> None:
        with self._pending_io_state()[1]:
            if pending.worker_started or not (
                pending.event_released and pending.handle_released
            ):
                return
            pending.worker_started = True
        self._pending_io_queue.put((key, pending))

    def _log_pending_io_error(
        self, pending: _PendingIo, message: str, *values: Any,
    ) -> None:
        now = time.monotonic()
        if now - pending.last_error_log < 5.0:
            return
        pending.last_error_log = now
        logger.error(message, *values)

    def _log_pending_io_warning(
        self, pending: _PendingIo, message: str, *values: Any,
    ) -> None:
        now = time.monotonic()
        if now - pending.last_error_log < 5.0:
            return
        pending.last_error_log = now
        logger.warning(message, *values)

    def _reap_pending_io(self, key: int, pending: _PendingIo) -> None:
        while not pending.completed:
            try:
                wait = self.event.WaitForSingleObject(pending.overlapped.hEvent, 100)
            except Exception as exc:
                self._log_pending_io_error(
                    pending,
                    "Deferred named-pipe completion wait failed: %s", type(exc).__name__,
                )
                time.sleep(0.1)
                continue
            if wait == 258:
                continue
            if wait != 0:
                self._log_pending_io_error(
                    pending, "Deferred named-pipe completion wait returned %s", wait,
                )
                time.sleep(0.1)
                continue
            try:
                self.file.GetOverlappedResult(
                    pending.handle, pending.overlapped, False,
                )
            except self.types.error as exc:
                if exc.winerror == 996:
                    continue
                if exc.winerror not in ({995} | PEER_DISCONNECT_ERRORS):
                    pending.failed = True
                    self._log_pending_io_warning(
                        pending,
                        "Deferred named-pipe I/O completed with Windows error %s",
                        exc.winerror,
                    )
            with self._pending_io_state()[1]:
                pending.completed = True
        while not self._close_pending_io(key, pending):
            time.sleep(0.1)

    def _pending_io_worker_loop(self) -> None:
        while True:
            item = self._pending_io_queue.get()
            if isinstance(item, int):
                self._pending_io_queue.task_done()
                with self._pending_io_state()[1]:
                    if (
                        item != self._worker_stop_generation
                        or self._active_io
                        or self._pending_io_queue.qsize()
                        or not self._worker_stop_requested
                    ):
                        continue
                    if self._pending_io_worker is threading.current_thread():
                        self._worker_stop_requested = False
                        self._pending_io_worker = None
                return
            key, pending = item
            try:
                self._reap_pending_io(key, pending)
            finally:
                self._pending_io_queue.task_done()
            with self._pending_io_state()[1]:
                if (
                    not self._active_io and not self._pending_io
                    and not self._worker_stop_requested
                    and self._pending_io_queue.empty()
                ):
                    self._worker_stop_requested = True
                    self._worker_stop_generation += 1
                    self._pending_io_queue.put(self._worker_stop_generation)

    def release_io_event(self, handle: Any, overlapped: Any) -> None:
        pending_io, pending_lock = self._pending_io_state()
        key = id(handle)
        with pending_lock:
            pending = pending_io.get(key)
            if pending is not None and pending.overlapped is overlapped:
                pending.event_released = True
            else:
                pending = None
        if pending is None:
            overlapped.hEvent.Close()
            return
        self._queue_pending_io(key, pending)

    def release_io_handle(self, handle: Any) -> threading.Event | None:
        pending_io, pending_lock = self._pending_io_state()
        key = id(handle)
        with pending_lock:
            pending = pending_io.get(key)
            if pending is not None:
                pending.handle_released = True
        if pending is None:
            handle.Close()
            return None
        self._queue_pending_io(key, pending)
        return pending.retired

    def _cancel_io(
        self, handle: Any, overlapped: Any, *retained: Any,
    ) -> BaseException | None:
        cancellation_error: BaseException | None = None
        try:
            self.file.CancelIo(handle)
        except self.types.error as exc:
            cancellation_error = exc
        try:
            self.file.GetOverlappedResult(handle, overlapped, False)
        except self.types.error as exc:
            if exc.winerror == 995:
                if cancellation_error is not None:
                    raise cancellation_error
                return exc
            if exc.winerror == 996:
                self._defer_pending_io(handle, overlapped, *retained)
                if cancellation_error is not None:
                    raise cancellation_error
                return exc
            if cancellation_error is not None:
                raise cancellation_error from exc
            else:
                raise
        if cancellation_error is not None:
            raise cancellation_error
        return None

    def finish_io(
        self, handle: Any, overlapped: Any, timeout: float, *retained: Any,
    ) -> int:
        with self._connection_errors():
            try:
                wait = self.event.WaitForSingleObject(
                    overlapped.hEvent, max(1, int(timeout * 1000)),
                )
            except self.types.error as failure:
                try:
                    self._cancel_io(handle, overlapped, *retained)
                except BaseException as cleanup:
                    raise failure from cleanup
                raise
            if wait == 258:
                cancellation_error = self._cancel_io(handle, overlapped, *retained)
                raise _ConnectionFailure(
                    "Named-pipe operation exceeded its deadline",
                ) from cancellation_error
            if wait != 0:
                failure = AuthorityError("Named-pipe operation wait failed")
                try:
                    self._cancel_io(handle, overlapped, *retained)
                except BaseException as cleanup:
                    raise failure from cleanup
                raise failure
            return self.file.GetOverlappedResult(handle, overlapped, False)

    def read(self, handle: Any, size: int, timeout: float) -> bytes:
        overlapped = self.types.OVERLAPPED()
        overlapped.hEvent = self.event.CreateEvent(None, True, False, None)
        io_started = False
        try:
            self._begin_io()
            io_started = True
            with self._connection_errors():
                _, buffer = self.file.ReadFile(handle, size, overlapped)
                count = self.finish_io(handle, overlapped, timeout, buffer)
                if not count:
                    raise _ConnectionFailure("Named-pipe peer closed before completing a frame")
                return bytes(buffer[:count])
        finally:
            try:
                _release_io_event(self, handle, overlapped)
            finally:
                if io_started:
                    self._end_io()

    def write(self, handle: Any, data: bytes, timeout: float) -> None:
        overlapped = self.types.OVERLAPPED()
        overlapped.hEvent = self.event.CreateEvent(None, True, False, None)
        io_started = False
        try:
            self._begin_io()
            io_started = True
            with self._connection_errors():
                self.file.WriteFile(handle, data, overlapped)
                if self.finish_io(handle, overlapped, timeout, data) != len(data):
                    raise _ConnectionFailure("Named-pipe write did not complete the frame")
        finally:
            try:
                _release_io_event(self, handle, overlapped)
            finally:
                if io_started:
                    self._end_io()


def load_config(path: Path = CONFIG_PATH) -> AuthorityConfig:
    native = WindowsSecurity()
    with native.errors():
        native.protected_path(path, {SYSTEM_SID, ADMIN_SID}, context="load_config.configuration")
        for parent in path.parents:
            native.protected_path(
                parent, {SYSTEM_SID, ADMIN_SID}, ancestor=True, context="load_config.ancestor",
            )
        if path.stat().st_size > MAX_FRAME_BYTES:
            raise AuthorityError("Authority configuration exceeds its size limit")
        return AuthorityConfig.model_validate_json(path.read_bytes())


def verify_deployment(
    config: AuthorityConfig, native: WindowsSecurity, role: str, *, require_identity: bool,
) -> None:
    if role not in {"authority", "validator"}:
        raise AuthorityError("Unsupported service role")
    if Path(config.state_root) != CONFIG_PATH.parent or Path(config.install_root) != INSTALL_ROOT:
        raise AuthorityError("Deployment roots must match the fixed machine installation")
    if native.service_sid("UACPAuthority") != config.authority_sid:
        raise AuthorityError("Configured authority SID is not the installed service identity")
    if native.service_sid("UACPValidator") != config.validator_sid:
        raise AuthorityError("Configured validator SID is not the installed service identity")
    expected = config.authority_sid if role == "authority" else config.validator_sid
    if require_identity and native.current_sid() != expected:
        raise AuthorityError("Service process is not running as its dedicated identity")
    state_root = Path(config.state_root)
    roots = [Path(config.install_root)]
    if role == "authority":
        roots.insert(0, state_root)
    writers = {SYSTEM_SID, ADMIN_SID, config.authority_sid}
    for root in roots:
        native.protected_path(
            root, writers if root == state_root else {SYSTEM_SID, ADMIN_SID},
            readers=writers if root == state_root else None,
            context=f"verify_deployment.{role}.root",
        )
        for parent in root.parents:
            native.protected_path(
                parent, {SYSTEM_SID, ADMIN_SID}, ancestor=True,
                context=f"verify_deployment.{role}.ancestor",
            )
        pending = [root]
        while pending:
            for child in pending.pop().iterdir():
                native.protected_path(
                    child, writers if root == state_root and child != CONFIG_PATH
                    else {SYSTEM_SID, ADMIN_SID}, descendant=True,
                    readers=writers if root == state_root and child != CONFIG_PATH else None,
                    context=f"verify_deployment.{role}.descendant",
                )
                if child.is_dir():
                    pending.append(child)
    if role == "authority" and not (state_root / "inventories").is_dir():
        raise AuthorityError("Protected inventory root has not been provisioned")
    code = Path(__file__).resolve()
    interpreter = Path(sys.executable).resolve()
    if INSTALL_ROOT not in code.parents or INSTALL_ROOT not in interpreter.parents:
        raise AuthorityError("Service code/interpreter must be installed outside user-writable paths")
    if not sys.flags.isolated:
        raise AuthorityError("The dedicated service interpreter must use Python isolated mode")
    for entry in sys.path:
        dependency_path = Path(entry).resolve()
        if dependency_path != INSTALL_ROOT and INSTALL_ROOT not in dependency_path.parents:
            raise AuthorityError("Service import paths must remain inside the protected installation")
    if validator_toolchain_digest() != config.validator_toolchain_digest:
        raise AuthorityError("Installed validator toolchain does not match protected configuration")


def preflight(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Inspect only: never create services/accounts or repair permissions."""
    try:
        config = load_config(path)
        native = WindowsSecurity()
        with native.errors():
            verify_deployment(config, native, "authority", require_identity=False)
    except (AuthorityError, OSError, ValidationError, ValueError) as exc:
        return {"ready": False, "deployment_accepted": False, "error": str(exc)}
    return {
        "ready": True, "deployment_accepted": False,
        "note": "Read-only configuration checks passed; separate-account IPC acceptance is still required",
    }


def _read_exact(native: WindowsSecurity, handle: Any, size: int, deadline: float) -> bytes:
    result = bytearray()
    while len(result) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _ConnectionFailure("Named-pipe frame deadline exceeded")
        result.extend(native.read(handle, min(65536, size - len(result)), remaining))
    return bytes(result)


def read_frame(native: WindowsSecurity, handle: Any) -> bytes:
    deadline = time.monotonic() + 5
    size = struct.unpack("<I", _read_exact(native, handle, 4, deadline))[0]
    if size == 0 or size > MAX_FRAME_BYTES:
        raise AuthorityError("Named-pipe frame exceeds the supported size")
    return _read_exact(native, handle, size, deadline)


def write_frame(native: WindowsSecurity, handle: Any, result: dict[str, Any]) -> None:
    raw = json.dumps(result, ensure_ascii=True, allow_nan=False).encode("utf-8")
    if not raw or len(raw) > MAX_FRAME_BYTES:
        raise _FrameSizeError("Named-pipe response exceeds the supported size")
    deadline = time.monotonic() + 5
    data = struct.pack("<I", len(raw)) + raw
    for offset in range(0, len(data), 65536):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _ConnectionFailure("Named-pipe frame deadline exceeded")
        native.write(handle, data[offset:offset + 65536], remaining)


def request_service(config: AuthorityConfig, channel: Channel, request: dict[str, Any]) -> dict[str, Any]:
    native = WindowsSecurity()
    with native.errors():
        return _request_service(native, config, channel, request)


def submission_request(request: dict[str, Any]) -> dict[str, Any]:
    """Ordinary consumers use only the fixed installed submission endpoint."""
    return request_service(load_config(), "submission", request)


def _request_service(
    native: WindowsSecurity, config: AuthorityConfig, channel: Channel, request: dict[str, Any],
) -> dict[str, Any]:
    REQUEST_ADAPTER.validate_python(request)
    # The single listener recreates the pipe between exchanges. Never replay a write.
    deadline = time.monotonic() + 2.0
    while True:
        try:
            handle = native.file.CreateFile(
                PIPE_NAMES[channel], CLIENT_PIPE_RIGHTS, 0, None, 3, 0x40000000, None,
            )
            break
        except native.types.error as exc:
            remaining = deadline - time.monotonic()
            if exc.winerror not in (2, 231) or remaining <= 0:
                raise
            time.sleep(min(0.025, remaining))
    try:
        native.verify_server(handle, config.authority_sid)
        write_frame(native, handle, request)
        response = json.loads(read_frame(native, handle))
        if not isinstance(response, dict) or response.get("protocol_version") != 1:
            raise AuthorityError("Authority response has an unsupported schema")
        if not isinstance(response.get("ok"), bool):
            raise AuthorityError("Authority response has an unsupported schema")
        if response["ok"] is False:
            detail = str(response.get("error") or "Authority refused the operation")
            if response.get("code") == "AUTHORITY_UNAVAILABLE":
                raise _AuthorityStorageUnavailable(detail)
            raise AuthorityError(detail)
        result = response.get("result")
        if not isinstance(result, dict):
            raise AuthorityError("Authority response result is not an object")
        return result
    finally:
        _release_io_handle(native, handle)


def _listen(
    config: AuthorityConfig, application: AuthorityApplication, channel: Channel,
    stop: threading.Event, diagnostic: _InitialSubmissionDiagnostic | None = None,
) -> None:
    native = WindowsSecurity()
    with native.errors():
        _listen_native(native, config, application, channel, stop, diagnostic)


def _listen_native(
    native: WindowsSecurity, config: AuthorityConfig, application: AuthorityApplication,
    channel: Channel, stop: threading.Event, diagnostic: _InitialSubmissionDiagnostic | None = None,
) -> None:
    clients = {
        "submission": config.submitter_sids, "reviewer": config.reviewer_sids,
        "validator": [config.validator_sid],
    }[channel]
    trace = diagnostic
    sequence = 0
    while not stop.is_set():
        sequence += 1
        stage = "accept"
        attributes = native.pipe_descriptor(config.authority_sid, clients)
        handle = native.pipe.CreateNamedPipe(
            PIPE_NAMES[channel], 0x3 | 0x40000000 | 0x80000, 0x8, 1,
            65536, 65536, 5000, attributes,
        )
        if channel == "submission":
            try:
                observation = native.capture_pipe_security_evidence(
                    config, channel, handle, attributes,
                )
                if observation.get("status") != "complete":
                    logger.warning(
                        "Authority pipe security observation incomplete for %s: %s",
                        channel,
                        observation,
                    )
            except Exception as exc:
                logger.warning(
                    "Authority pipe security diagnostic failed before accept for %s: %s",
                    channel,
                    exc,
                )
        connection = native.types.OVERLAPPED()
        connection.hEvent = native.event.CreateEvent(None, True, False, None)
        io_started = False
        try:
            native._begin_io()
            io_started = True
            try:
                native.pipe.ConnectNamedPipe(handle, connection)
            except native.types.error as exc:
                if exc.winerror != 535:
                    if exc.winerror in PEER_DISCONNECT_ERRORS:
                        raise _ConnectionFailure(
                            f"Named-pipe peer disconnected ({exc.winerror})",
                        ) from exc
                    raise
                native.event.SetEvent(connection.hEvent)
            while True:
                try:
                    wait = native.event.WaitForSingleObject(connection.hEvent, 250)
                except native.types.error as failure:
                    try:
                        native._cancel_io(handle, connection)
                    except BaseException as cleanup:
                        raise failure from cleanup
                    raise
                if wait == 0:
                    break
                if wait != 258:
                    failure = AuthorityError("Named-pipe connection wait failed")
                    try:
                        native._cancel_io(handle, connection)
                    except BaseException as cleanup:
                        raise failure from cleanup
                    raise failure
                if stop.is_set():
                    native._cancel_io(handle, connection)
                    return
            if trace:
                trace.record("connected", channel=channel, connection=sequence)
            try:
                stage = "frame_read"
                if trace:
                    trace.record(
                        "frame_read_started", channel=channel, connection=sequence,
                    )
                raw = read_frame(native, handle)
                stage = "authentication"
                if trace:
                    trace.record("frame_received", channel=channel, connection=sequence)
                    trace.record(
                        "authentication_started", channel=channel, connection=sequence,
                    )
                sid = native.authenticated_client_sid(handle)
                stage = "validation"
                if trace:
                    trace.record("authenticated", channel=channel, connection=sequence)
                    trace.record(
                        "validation_started", channel=channel, connection=sequence,
                    )
                request = REQUEST_ADAPTER.validate_json(raw)
                stage = "application"
                if trace:
                    trace.record(
                        "application_started", channel=channel, connection=sequence,
                    )
                result = application.handle(channel, sid, request)
                if trace:
                    trace.record(
                        "application_returned", channel=channel, connection=sequence,
                    )
                response = {"protocol_version": 1, "ok": True, "result": result}
            except _ConnectionFailure as exc:
                if trace:
                    trace.exception(stage, exc, sequence, channel=channel)
                raise
            except sqlite3.Error as exc:
                if trace:
                    trace.exception(stage, exc, sequence, channel=channel)
                if stage != "application":
                    raise
                logger.warning("Authority storage request refused: %s", type(exc).__name__)
                response = {
                    "protocol_version": 1,
                    "ok": False,
                    "code": "AUTHORITY_UNAVAILABLE",
                    "error": "Authority storage operation failed",
                }
            except (AuthorityError, ValidationError, ValueError, OSError, RecursionError) as exc:
                if trace:
                    trace.exception(stage, exc, sequence, channel=channel)
                logger.warning("Authority request refused: %s", type(exc).__name__)
                response = {"protocol_version": 1, "ok": False,
                            "code": "AUTHORITY_REFUSED", "error": str(exc)[:4096]}
            try:
                try:
                    stage = "response_write"
                    if trace:
                        trace.record(
                            "response_write_started",
                            channel=channel, connection=sequence,
                        )
                    write_frame(native, handle, response)
                    if trace:
                        trace.record(
                            "response_write_completed",
                            channel=channel, connection=sequence,
                        )
                except _FrameSizeError as exc:
                    if trace:
                        trace.exception(stage, exc, sequence, channel=channel)
                    stage = "fallback_write"
                    if trace:
                        trace.record(
                            "fallback_write_started",
                            channel=channel, connection=sequence,
                        )
                    logger.warning("Authority response exceeds the supported size")
                    write_frame(native, handle, {
                        "protocol_version": 1, "ok": False, "code": "RESPONSE_TOO_LARGE",
                        "error": "Authority response exceeds the supported size",
                    })
                    if trace:
                        trace.record(
                            "fallback_write_completed",
                            channel=channel, connection=sequence,
                        )
            except native.types.error as exc:
                if trace:
                    trace.exception(stage, exc, sequence, channel=channel)
                if exc.winerror not in PEER_DISCONNECT_ERRORS:
                    raise
                raise _ConnectionFailure(f"Named-pipe peer disconnected ({exc.winerror})") from exc
        except _ConnectionFailure as exc:
            if trace:
                trace.exception(stage, exc, sequence, channel=channel)
            logger.warning("Authority connection closed: %s", exc)
        except BaseException as exc:
            if trace:
                trace.exception(stage, exc, sequence, channel=channel)
            raise
        finally:
            active_exception = sys.exc_info()[0] is not None
            cleanup_error: BaseException | None = None
            retired = None
            try:
                _release_io_event(native, handle, connection)
            except BaseException as exc:
                cleanup_error = exc
            try:
                retired = _release_io_handle(native, handle)
            except BaseException as exc:
                if cleanup_error is None:
                    cleanup_error = exc
            if io_started:
                native._end_io()
            if cleanup_error is not None and trace:
                trace.exception("close", cleanup_error, sequence, channel=channel)
            if cleanup_error is not None and not active_exception:
                raise cleanup_error
            if (
                retired is not None and not active_exception and not stop.is_set()
                and not retired.wait(PENDING_IO_CLEANUP_SECONDS + 0.25)
            ):
                timeout = AuthorityError(
                    "Named-pipe pending I/O did not retire before listener recreation",
                )
                if trace:
                    trace.exception("close", timeout, sequence, channel=channel)
                raise timeout
            if trace:
                if cleanup_error is None and (
                    retired is None or retired.is_set()
                ):
                    trace.record("connection_closed", channel=channel, connection=sequence)
                else:
                    trace.record(
                        "connection_close_deferred",
                        channel=channel, connection=sequence,
                    )


def run_authority(
    stop: threading.Event, diagnostic: _InitialSubmissionDiagnostic | None = None,
) -> None:
    config = load_config()
    native = WindowsSecurity()
    with native.errors():
        verify_deployment(config, native, "authority", require_identity=True)
        native.configure_authority_query_access(config)
    if diagnostic:
        diagnostic.start(Path(config.state_root))
    try:
        application = AuthorityApplication(AuthorityStore(config))
    except BaseException as exc:
        if diagnostic:
            diagnostic.exception("startup", exc, 0)
            diagnostic.finish()
        raise
    errors: list[BaseException] = []

    def listen(channel: Channel) -> None:
        try:
            if diagnostic is None:
                _listen(config, application, channel, stop)
            else:
                _listen(config, application, channel, stop, diagnostic)
        except (AuthorityError, IdentityCleanupError, OSError, ValueError, RecursionError, sqlite3.Error) as exc:
            logger.exception("Authority pipe listener stopped")
            errors.append(exc)
            stop.set()

    threads = [
        threading.Thread(target=listen, args=(channel,), daemon=False)
        for channel in PIPE_NAMES
    ]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        if diagnostic:
            diagnostic.finish()
    if errors:
        raise AuthorityError("Authority listener failed; service stopped") from errors[0]


def run_validator(stop: threading.Event) -> None:
    config = load_config()
    native = WindowsSecurity()
    with native.errors():
        verify_deployment(config, native, "validator", require_identity=True)
    def storage_request(request: dict[str, Any]) -> dict[str, Any] | None:
        for attempt in range(STORAGE_REFUSAL_RETRY_LIMIT):
            try:
                return request_service(config, "validator", request)
            except _AuthorityStorageUnavailable:
                if attempt + 1 == STORAGE_REFUSAL_RETRY_LIMIT:
                    logger.warning(
                        "Authority storage refusal persisted after %s attempts",
                        STORAGE_REFUSAL_RETRY_LIMIT,
                    )
                    raise
                if stop.wait(STORAGE_REFUSAL_RETRY_SECONDS):
                    return None
        raise AssertionError("Validator storage retry loop exhausted without a result")

    while not stop.is_set():
        result = storage_request({"operation": "claim"})
        if result is None:
            break
        job = result.get("job")
        if job is None:
            stop.wait(0.5)
            continue
        bundle = CandidateBundle.model_validate(job["candidate"])
        evidence = validate_static_inventory(job["job_id"], bundle, job["policy_digest"])
        accepted = storage_request({
            "operation": "evidence", "evidence": evidence.model_dump(mode="json"),
        })
        if accepted is None:
            break


def _service_host(role: str, *, diagnose_initial_submission: bool = False) -> None:
    import servicemanager
    import win32serviceutil

    class NativeAuthorityService(win32serviceutil.ServiceFramework):
        _svc_name_ = "UACPAuthority" if role == "authority" else "UACPValidator"
        _svc_display_name_ = _svc_name_

        def __init__(self, args: list[str]) -> None:
            super().__init__(args)
            self.stop = threading.Event()
            self.diagnostic = _InitialSubmissionDiagnostic() if diagnose_initial_submission else None

        def SvcStop(self) -> None:
            self.ReportServiceStatus(3)
            try:
                if self.diagnostic:
                    self.diagnostic.shutdown()
            except Exception:
                logger.exception("Initial submission shutdown diagnostic failed")
            finally:
                self.stop.set()

        def SvcDoRun(self) -> None:
            if role == "authority":
                if self.diagnostic:
                    run_authority(self.stop, self.diagnostic)
                else:
                    run_authority(self.stop)
            else:
                run_validator(self.stop)

    servicemanager.Initialize()
    servicemanager.PrepareToHostSingle(NativeAuthorityService)
    servicemanager.StartServiceCtrlDispatcher()


def main() -> None:
    parser = argparse.ArgumentParser(description="Native UACP authority; no automatic provisioning")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("preflight", help="Read-only deployment checks")
    check.add_argument("--config", type=Path, default=CONFIG_PATH)
    commands.add_parser("toolchain-digest", help="Read-only validator/interpreter digest")
    request = commands.add_parser("request", help="Call the installed authority with Windows identity")
    request.add_argument("channel", choices=list(PIPE_NAMES))
    request.add_argument("request_json")
    host = commands.add_parser("service-host", help="SCM entry point; does not install a service")
    host.add_argument("role", choices=["authority", "validator"])
    host.add_argument("--diagnose-initial-submission", action="store_true")
    arguments = parser.parse_args()
    try:
        if arguments.command == "preflight":
            result = preflight(arguments.config)
            print(json.dumps(result, ensure_ascii=True))
            if not result["ready"]:
                raise SystemExit(1)
            return
        if arguments.command == "toolchain-digest":
            print(validator_toolchain_digest())
            return
        if arguments.command == "service-host":
            if arguments.diagnose_initial_submission and arguments.role != "authority":
                raise AuthorityError("Initial submission diagnostics require the Authority service")
            with WindowsSecurity().errors():
                _service_host(arguments.role, diagnose_initial_submission=arguments.diagnose_initial_submission)
            return
        config = load_config()
        result = request_service(config, arguments.channel, json.loads(arguments.request_json))
    except (AuthorityError, OSError, ValidationError, ValueError, ImportError, RecursionError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        raise SystemExit(1) from exc
    print(json.dumps(result, ensure_ascii=True))


def reviewer_main() -> None:
    parser = argparse.ArgumentParser(description="Protected UACP reviewer client; Windows identity required")
    parser.add_argument("request_json", help="review_report or explicit review decision JSON")
    arguments = parser.parse_args()
    try:
        request = REQUEST_ADAPTER.validate_json(arguments.request_json)
        if request.operation not in {"review_report", "review"}:
            raise AuthorityError("Reviewer client supports only report preparation and review decisions")
        result = request_service(load_config(), "reviewer", request.model_dump(mode="json"))
    except (AuthorityError, OSError, ValidationError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        raise SystemExit(1) from exc
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
