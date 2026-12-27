"""Transport fixtures are not separate-account Windows service acceptance."""

import json
import ntpath
import os
import sqlite3
import struct
import threading
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, Mock, call

import pytest

from universal_agent_control_plane.authority import AuthorityError
from universal_agent_control_plane.authority_models import MAX_FRAME_BYTES
from universal_agent_control_plane.authority_windows import (
    LABEL_SECURITY_INFORMATION, PIPE_DACL_SECURITY_INFORMATION,
    IdentityCleanupError, WindowsSecurity, _request_service, preflight, read_frame, write_frame,
)


def _listener_fixture() -> tuple[Mock, Mock, threading.Event, list[Mock]]:
    native = Mock(spec=WindowsSecurity)
    native.pipe = Mock()
    native.types = Mock()
    native.types.error = OSError
    native.event = Mock()
    native.event.WaitForSingleObject.return_value = 0
    handles = [Mock(), Mock()]
    native.pipe.CreateNamedPipe.side_effect = handles
    config = Mock()
    config.submitter_sids = ["S-1-5-21-101"]
    config.reviewer_sids = ["S-1-5-21-102"]
    config.validator_sid = "S-1-5-80-103"
    native.authenticated_client_sid.return_value = config.submitter_sids[0]
    return native, config, threading.Event(), handles


@pytest.mark.parametrize("channel", ["submission", "reviewer", "validator"])
@pytest.mark.parametrize("failure", [False, True])
def test_initial_submission_diagnostic_records_phases_without_payloads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failure: bool, channel: str,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, _ = _listener_fixture()
    request = b'{"operation":"status","candidate_id":"sensitive-candidate"}'
    monkeypatch.setattr(windows, "read_frame", Mock(return_value=request))
    application = Mock()
    if failure:
        application.handle.side_effect = ValueError("sensitive exception text")
    else:
        application.handle.return_value = {"value": "sensitive response"}
    native.write.side_effect = lambda *_args: stop.set()
    diagnostic = windows._InitialSubmissionDiagnostic()
    diagnostic.start(tmp_path)
    windows._listen_native(native, config, application, channel, stop, diagnostic)
    diagnostic.shutdown()
    diagnostic.finish()
    assert diagnostic.worker is not None
    diagnostic.worker.join(5)
    assert not diagnostic.worker.is_alive()
    text = (tmp_path / "authority-initial-submission-diagnostic.jsonl").read_text(encoding="utf-8")
    entries = [json.loads(line) for line in text.splitlines()]
    names = [entry["event"] for entry in entries]
    for event in ("connected", "frame_read_started", "frame_received", "authentication_started",
                  "authenticated", "application_started", "response_write_started",
                  "response_write_completed", "connection_closed", "shutdown_requested"):
        assert event in names
    assert any(entry.get("channel") == channel for entry in entries)
    assert ("application_returned" in names) is not failure
    if failure:
        exception = next(entry for entry in entries if entry["event"] == "exception")
        assert (exception["stage"], exception["error"], exception["connection"]) == (
            "application", "ValueError", 1,
        )
        assert exception["channel"] == channel
    assert entries[-1] == {"event": "diagnostic_closed", "dropped": 0}
    assert "sensitive" not in text


def test_initial_submission_diagnostic_reports_drops_and_stop_marker(tmp_path: Path) -> None:
    import time
    from queue import Queue
    import universal_agent_control_plane.authority_windows as windows

    diagnostic = windows._InitialSubmissionDiagnostic()
    diagnostic.events = Queue(maxsize=1)
    diagnostic.record("first")
    diagnostic.record("dropped")
    diagnostic.start(tmp_path)
    (tmp_path / "authority-initial-submission-diagnostic-stop").touch()
    deadline = time.monotonic() + 5
    while diagnostic.capturing.is_set() and time.monotonic() < deadline:
        threading.Event().wait(0.01)
    assert not diagnostic.capturing.is_set()
    diagnostic.record("after_capture")
    diagnostic.finish()
    assert diagnostic.worker is not None
    diagnostic.worker.join(5)
    entries = [json.loads(line) for line in (
        tmp_path / "authority-initial-submission-diagnostic.jsonl"
    ).read_text(encoding="utf-8").splitlines()]
    assert entries[-1]["event"] == "diagnostic_closed"
    assert entries[-1]["dropped"] >= 1
    assert all(entry["event"] != "after_capture" for entry in entries)


def test_initial_diagnostic_drains_records_after_stale_empty(tmp_path: Path) -> None:
    from queue import Empty, Queue
    import universal_agent_control_plane.authority_windows as windows

    waiting = threading.Event()
    release = threading.Event()

    class StaleEmptyQueue(Queue):
        def get(self, *args, **kwargs):
            if not waiting.is_set():
                waiting.set()
                assert release.wait(5)
                raise Empty
            return super().get(*args, **kwargs)

    diagnostic = windows._InitialSubmissionDiagnostic()
    diagnostic.events = StaleEmptyQueue(maxsize=256)
    diagnostic.start(tmp_path)
    try:
        assert waiting.wait(5)
        diagnostic.shutdown()
        diagnostic.finish()
    finally:
        release.set()
    assert diagnostic.worker is not None
    diagnostic.worker.join(5)
    assert not diagnostic.worker.is_alive()
    entries = [json.loads(line) for line in (
        tmp_path / "authority-initial-submission-diagnostic.jsonl"
    ).read_text(encoding="utf-8").splitlines()]
    assert "shutdown_requested" in [entry["event"] for entry in entries[:-1]]
    assert entries[-1] == {"event": "diagnostic_closed", "dropped": 0}


def test_initial_diagnostic_preserves_wrapped_windows_error() -> None:
    import universal_agent_control_plane.authority_windows as windows

    class WindowsError(OSError):
        winerror = 109

    diagnostic = windows._InitialSubmissionDiagnostic()
    underlying = WindowsError("private operating system detail")
    wrapped = AuthorityError("private wrapped detail")
    wrapped.__cause__ = underlying
    diagnostic.exception("authentication", wrapped, 1)
    record = diagnostic.events.get_nowait()
    assert record["error"] == "AuthorityError"
    assert record["winerror"] == 109
    assert "private" not in json.dumps(record)


def test_initial_diagnostic_reserves_capacity_for_forced_terminal_records() -> None:
    import universal_agent_control_plane.authority_windows as windows

    diagnostic = windows._InitialSubmissionDiagnostic()
    diagnostic.count = (
        windows.DIAGNOSTIC_EVENT_LIMIT - windows.DIAGNOSTIC_FORCED_EVENT_RESERVE
    )
    diagnostic.record("ordinary")
    diagnostic.record("shutdown_requested", force=True)

    assert diagnostic.dropped == 1
    assert diagnostic.events.get_nowait()["event"] == "shutdown_requested"


@pytest.mark.parametrize("role,enabled", [("authority", False), ("authority", True), ("validator", True)])
def test_initial_submission_diagnostic_is_explicit_and_authority_only(
    monkeypatch: pytest.MonkeyPatch, role: str, enabled: bool,
) -> None:
    import sys
    import universal_agent_control_plane.authority_windows as windows

    args = ["authority_windows", "service-host", role]
    if enabled:
        args.append("--diagnose-initial-submission")
    monkeypatch.setattr(sys, "argv", args)
    native = Mock()
    native.errors.return_value = nullcontext()
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    host = Mock()
    monkeypatch.setattr(windows, "_service_host", host)
    if role == "validator" and enabled:
        with pytest.raises(SystemExit) as failure:
            windows.main()
        assert failure.value.code == 1
        host.assert_not_called()
    else:
        windows.main()
        host.assert_called_once_with(role, diagnose_initial_submission=enabled)


_SYSTEM_ANCESTOR_SDDLS = {
    "C:\\": (
        "O:S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464G:SYD:AI"
        "(A;OICIIO;SDGXGWGR;;;AU)(A;;LC;;;AU)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
        "(A;OICI;0x1200a9;;;BU)(A;;0x1000a1;;;S-1-15-3-65536-1888954469-739942743-"
        "1668119174-2468466756-4239452838-1296943325-355587736-700089176)"
    ),
    "C:\\Program Files": (
        "O:S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
        "G:S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464D:PAI"
        "(A;OICIIO;GA;;;CO)(A;OICIIO;GA;;;SY)(A;;0x1301bf;;;SY)(A;OICIIO;GA;;;BA)"
        "(A;;0x1301bf;;;BA)(A;OICIIO;GXGR;;;BU)(A;;0x1200a9;;;BU)"
        "(A;CIIO;GA;;;S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464)"
        "(A;;FA;;;S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464)"
        "(A;;0x1200a9;;;AC)(A;OICIIO;GXGR;;;AC)"
        "(A;;0x1200a9;;;S-1-15-2-2)(A;OICIIO;GXGR;;;S-1-15-2-2)"
    ),
    "C:\\ProgramData": (
        "O:SYG:SYD:PAI(A;OICIIO;GA;;;CO)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
        "(A;OICI;0x1200a9;;;BU)(A;CI;DCLCRPCR;;;BU)"
    ),
}


def _test_windows_path_key(path: Path | str) -> str:
    value = ntpath.normcase(str(path))
    drive, tail = ntpath.splitdrive(value)
    if drive and tail and not tail.strip("\\"):
        return drive + "\\"
    return value.rstrip("\\")


def _mock_security_descriptor(
    owner_sid: str, aces: list[tuple[tuple[int, int], int, str]], control: int = 0x1000,
) -> Mock:
    descriptor = Mock()
    descriptor.GetSecurityDescriptorOwner.return_value = owner_sid
    descriptor.GetSecurityDescriptorControl.return_value = (control, 1)
    dacl = Mock()
    dacl.GetAceCount.return_value = len(aces)
    dacl.GetAce.side_effect = aces.__getitem__
    descriptor.GetSecurityDescriptorDacl.return_value = dacl
    return descriptor


def _descriptor_from_sddl(sddl: str) -> Mock:
    import win32security

    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        sddl, win32security.SDDL_REVISION_1,
    )
    owner_sid = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())
    dacl = descriptor.GetSecurityDescriptorDacl()
    aces = []
    for index in range(dacl.GetAceCount()):
        header, mask, sid = dacl.GetAce(index)
        aces.append((header, mask, win32security.ConvertSidToStringSid(sid)))
    control, _ = descriptor.GetSecurityDescriptorControl()
    return _mock_security_descriptor(owner_sid, aces, control)


def _mock_path_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "exists", lambda _path: True)
    monkeypatch.setattr(Path, "is_symlink", lambda _path: False)
    monkeypatch.setattr(Path, "lstat", lambda _path: SimpleNamespace(st_file_attributes=0))


def _native_for_descriptors(descriptors: dict[str, Mock]) -> WindowsSecurity:
    native = object.__new__(WindowsSecurity)
    native.security = Mock()
    native.types = SimpleNamespace(error=OSError)
    native.security.GetFileSecurity.side_effect = lambda path, _flags: descriptors[
        _test_windows_path_key(path)
    ]
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    return native


def _prepare_preflight(
    monkeypatch: pytest.MonkeyPatch,
    descriptor_overrides: dict[str, Mock] | None = None,
) -> tuple[Any, Path, WindowsSecurity, dict[str, Mock], list[tuple[str, str]], Any]:
    import universal_agent_control_plane.authority_windows as windows
    from universal_agent_control_plane.authority_models import AuthorityConfig, AuthorityPolicy

    config = AuthorityConfig(
        state_root=str(windows.CONFIG_PATH.parent), install_root=str(windows.INSTALL_ROOT),
        authority_sid="S-1-5-80-104", validator_sid="S-1-5-80-103",
        submitter_sids=["S-1-5-21-101"], reviewer_sids=["S-1-5-21-102"],
        validator_toolchain_digest="sha256:" + "0" * 64,
        policy=AuthorityPolicy(version="fixture"),
    )
    config_bytes = config.model_dump_json().encode("utf-8")
    config_path = windows.CONFIG_PATH
    state_root = config_path.parent
    inventory = state_root / "inventories"
    nested = inventory / "nested"
    install_root = windows.INSTALL_ROOT

    descriptors = {
        _test_windows_path_key(Path(path)): _descriptor_from_sddl(sddl)
        for path, sddl in _SYSTEM_ANCESTOR_SDDLS.items()
    }

    def ace(sid: str, mask: int) -> tuple[tuple[int, int], int, str]:
        return (0, 0), mask, sid

    system_admin = [
        ace("S-1-5-18", 0x1F01FF),
        ace("S-1-5-32-544", 0x1F01FF),
    ]
    app_read = [
        ace(config.authority_sid, 0x1200A9),
        ace(config.validator_sid, 0x1200A9),
        ace(config.submitter_sids[0], 0x1200A9),
        ace(config.reviewer_sids[0], 0x1200A9),
    ]
    app_state = ace(config.authority_sid, 0x1201BF)
    app_full = ace(config.authority_sid, 0x1F01FF)
    for path, owner, aces in [
        (config_path, "S-1-5-32-544", system_admin + app_read),
        (state_root, "S-1-5-32-544", system_admin + [app_state]),
        (install_root, "S-1-5-32-544", [
            ace("S-1-5-18", 0x1301BF), ace("S-1-5-32-544", 0x1301BF),
        ]),
        (inventory, config.authority_sid, system_admin + [app_full]),
        (nested, config.authority_sid, system_admin + [app_full]),
    ]:
        descriptors[_test_windows_path_key(path)] = _mock_security_descriptor(owner, aces)
    if descriptor_overrides:
        descriptors.update({
            _test_windows_path_key(path): descriptor
            for path, descriptor in descriptor_overrides.items()
        })

    native = _native_for_descriptors(descriptors)
    native.service_sid = Mock(side_effect=lambda name: {
        "UACPAuthority": config.authority_sid,
        "UACPValidator": config.validator_sid,
    }[name])
    calls: list[tuple[str, str]] = []
    protected_path = WindowsSecurity.protected_path

    def tracked_protected_path(path: Path, writers: set[str], **kwargs: Any) -> None:
        calls.append((str(path), kwargs.get("context", "")))
        protected_path(native, path, writers, **kwargs)

    native.protected_path = tracked_protected_path
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    _mock_path_metadata(monkeypatch)
    monkeypatch.setattr(Path, "stat", lambda _path: SimpleNamespace(st_size=len(config_bytes)))
    monkeypatch.setattr(Path, "read_bytes", lambda _path: config_bytes)
    contents = {
        _test_windows_path_key(state_root): [config_path, inventory],
        _test_windows_path_key(inventory): [nested],
        _test_windows_path_key(nested): [],
        _test_windows_path_key(install_root): [],
    }
    directories = set(contents)
    monkeypatch.setattr(
        Path, "iterdir",
        lambda path: iter(contents.get(_test_windows_path_key(path), [])),
    )
    monkeypatch.setattr(Path, "is_dir", lambda path: _test_windows_path_key(path) in directories)
    monkeypatch.setattr(Path, "resolve", lambda path, *args, **kwargs: path)
    monkeypatch.setattr(windows, "__file__", str(install_root / "authority_windows.py"))
    monkeypatch.setattr(windows.sys, "executable", str(install_root / "python.exe"))
    monkeypatch.setattr(windows.sys, "flags", SimpleNamespace(isolated=True))
    monkeypatch.setattr(windows.sys, "path", [str(install_root)])
    monkeypatch.setattr(
        windows, "validator_toolchain_digest", Mock(return_value=config.validator_toolchain_digest),
    )
    return windows, config_path, native, descriptors, calls, config


class _NativePipeError(Exception):
    def __init__(self, winerror: int) -> None:
        super().__init__(f"Fixture Windows error {winerror}")
        self.winerror = winerror


@pytest.mark.parametrize("oversized,partial,winerror", [
    (False, False, 109), (False, True, 109),
    (True, False, 109), (True, True, 109),
    (False, False, 232), (True, False, 233),
])
def test_peer_disconnect_during_response_does_not_replay_or_stop_listener(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    oversized: bool, partial: bool, winerror: int,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    native.types.error = _NativePipeError
    monkeypatch.setattr(windows, "read_frame", Mock(side_effect=[
        b'{"operation":"status","candidate_id":"first"}',
        b'{"operation":"status","candidate_id":"second"}',
    ]))
    application = Mock()
    completed = []

    def operation(channel: str, sid: str, request: Any) -> dict[str, Any]:
        completed.append(request.candidate_id)
        return {"metadata": "x" * (MAX_FRAME_BYTES if oversized else 70000)} if (
            request.candidate_id == "first"
        ) else {"available": True}

    application.handle.side_effect = operation
    first_writes = []
    first_delivered = bytearray()
    delivered = bytearray()

    def write(handle: Mock, data: bytes, timeout: float) -> None:
        if handle is handles[0]:
            first_writes.append(data)
            if partial and not oversized and len(first_writes) == 1:
                first_delivered.extend(data)
                return
            if partial and oversized:
                first_delivered.extend(data[:8])
            raise _NativePipeError(winerror)
        assert completed == ["first", "second"]
        assert not stop.is_set()
        delivered.extend(data)
        stop.set()

    native.write.side_effect = write
    windows._listen_native(native, config, application, "submission", stop)
    assert completed == ["first", "second"]
    assert len(first_writes) == (2 if partial and not oversized else 1)
    expected_first_bytes = (8 if oversized else 65536) if partial else 0
    assert len(first_delivered) == expected_first_bytes
    if oversized:
        assert json.loads(first_writes[0][4:])["code"] == "RESPONSE_TOO_LARGE"
    assert json.loads(delivered[4:]) == {
        "protocol_version": 1, "ok": True, "result": {"available": True},
    }
    assert "Authority connection closed" in caplog.text
    assert native.pipe.CreateNamedPipe.call_count == 2
    for handle in handles:
        handle.Close.assert_called_once()


@pytest.mark.parametrize("oversized", [False, True])
@pytest.mark.parametrize("cancelled", [False, True])
def test_connection_write_deadline_closes_only_that_connection(
    monkeypatch: pytest.MonkeyPatch, oversized: bool, cancelled: bool,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    deadline_native = object.__new__(WindowsSecurity)
    deadline_native.types = Mock()
    deadline_native.types.error = _NativePipeError
    deadline_native.event = Mock()
    deadline_native.event.WaitForSingleObject.return_value = 258
    deadline_native.file = Mock()
    if cancelled:
        deadline_native.file.GetOverlappedResult.side_effect = _NativePipeError(995)
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    application = Mock()
    application.handle.side_effect = [
        {"metadata": "x" * MAX_FRAME_BYTES} if oversized else {},
        {"available": True},
    ]
    delivered = bytearray()

    def write(handle: Mock, data: bytes, timeout: float) -> None:
        if handle is handles[0]:
            deadline_native.finish_io(handle, Mock(), timeout)
        else:
            delivered.extend(data)
            assert not stop.is_set()
            stop.set()

    native.write.side_effect = write
    windows._listen_native(native, config, application, "submission", stop)
    assert json.loads(delivered[4:])["result"] == {"available": True}
    assert application.handle.call_count == 2
    assert native.write.call_count == 2
    deadline_native.file.CancelIo.assert_called_once_with(handles[0])
    assert deadline_native.file.GetOverlappedResult.call_args.args[2] is False
    for handle in handles:
        handle.Close.assert_called_once()


def test_incomplete_io_retains_handle_event_and_buffer_until_completion(
) -> None:
    from queue import Queue
    import universal_agent_control_plane.authority_windows as windows

    native = object.__new__(WindowsSecurity)
    native.types = SimpleNamespace(error=_NativePipeError)
    native.event = Mock()
    native.file = Mock()
    native._pending_io = {}
    native._pending_io_lock = threading.Lock()
    native._pending_io_queue = Queue()
    native._pending_io_worker = Mock()
    native._pending_io_worker.is_alive.return_value = True
    handle = Mock()
    event = Mock()
    overlapped = SimpleNamespace(hEvent=event)
    retained = bytearray(b"owned buffer")
    native.event.WaitForSingleObject.side_effect = [258, 0]
    native.file.GetOverlappedResult.side_effect = [_NativePipeError(996), 0]
    with pytest.raises(windows._ConnectionFailure, match="deadline") as failure:
        native.finish_io(handle, overlapped, 0.25, retained)
    assert isinstance(failure.value.__cause__, _NativePipeError)
    assert failure.value.__cause__.winerror == 996
    pending = next(iter(native._pending_io.values()))
    assert pending.retained == (retained,)
    assert pending in windows._PROCESS_PENDING_IO

    native.release_io_event(handle, overlapped)
    native.release_io_handle(handle)
    event.Close.assert_not_called()
    handle.Close.assert_not_called()
    native.release_io_event(handle, overlapped)
    native.release_io_handle(handle)
    event.Close.assert_not_called()
    handle.Close.assert_not_called()

    key, queued = native._pending_io_queue.get_nowait()
    assert queued is pending
    native._reap_pending_io(key, queued)
    event.Close.assert_called_once_with()
    handle.Close.assert_called_once_with()
    assert native._pending_io == {}
    assert pending not in windows._PROCESS_PENDING_IO


def test_cancel_failure_is_preserved_while_pending_io_is_retained() -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = object.__new__(WindowsSecurity)
    native.types = SimpleNamespace(error=_NativePipeError)
    native.event = Mock()
    native.file = Mock()
    native._pending_io = {}
    native._pending_io_lock = threading.Lock()
    handle = Mock()
    overlapped = SimpleNamespace(hEvent=Mock())
    native.event.WaitForSingleObject.return_value = 258
    native.file.CancelIo.side_effect = _NativePipeError(5)
    native.file.GetOverlappedResult.side_effect = _NativePipeError(996)

    with pytest.raises(_NativePipeError) as failure:
        native.finish_io(handle, overlapped, 0.25, b"buffer")
    assert failure.value.winerror == 5
    assert id(handle) in native._pending_io
    pending = next(iter(native._pending_io.values()))
    assert pending in windows._PROCESS_PENDING_IO
    overlapped.hEvent.Close.assert_not_called()
    handle.Close.assert_not_called()
    native._pending_io.clear()
    with windows._PROCESS_PENDING_IO_LOCK:
        windows._PROCESS_PENDING_IO.remove(pending)


def test_pending_io_retires_only_after_handle_and_event_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = object.__new__(WindowsSecurity)
    native.types = SimpleNamespace(error=_NativePipeError)
    native.event = Mock()
    native.file = Mock()
    native._pending_io = {}
    native._pending_io_lock = threading.Lock()
    handle = Mock()
    event = Mock()
    overlapped = SimpleNamespace(hEvent=event)
    event.Close.side_effect = [_NativePipeError(5), None]
    native._defer_pending_io(handle, overlapped, b"buffer")
    pending = next(iter(native._pending_io.values()))
    pending.completed = True
    pending.event_released = True
    pending.handle_released = True

    assert native._close_pending_io(id(handle), pending) is False
    assert pending.retired.is_set() is False
    assert id(handle) in native._pending_io
    assert pending in windows._PROCESS_PENDING_IO
    assert native._close_pending_io(id(handle), pending) is True
    assert pending.retired.is_set() is True
    assert id(handle) not in native._pending_io
    assert pending not in windows._PROCESS_PENDING_IO
    handle.Close.assert_called_once_with()
    assert event.Close.call_count == 2


def test_pending_io_worker_start_failure_blocks_new_native_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from queue import Queue
    import universal_agent_control_plane.authority_windows as windows

    native = object.__new__(WindowsSecurity)
    native._pending_io = {}
    native._pending_io_lock = threading.Lock()
    native._pending_io_queue = Queue()
    native._pending_io_worker = None
    native._active_io = 0
    native._worker_stop_requested = False
    native._worker_stop_generation = 0

    class FailedWorker:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def start(self) -> None:
            raise RuntimeError("thread unavailable")

    monkeypatch.setattr(windows.threading, "Thread", FailedWorker)

    with pytest.raises(AuthorityError, match="I/O owner"):
        native._begin_io()
    assert native._pending_io_worker is None
    assert native._active_io == 0
    assert native._pending_io == {}


def test_stale_worker_stop_does_not_strand_later_io() -> None:
    import time

    native = object.__new__(WindowsSecurity)
    native._pending_io = {}
    native._pending_io_lock = threading.Lock()
    from queue import Queue
    native._pending_io_queue = Queue()
    native._pending_io_worker = None
    native._active_io = 0
    native._worker_stop_requested = False
    native._worker_stop_generation = 0

    native._begin_io()
    native._end_io()
    native._begin_io()
    first_worker = native._pending_io_worker
    native._end_io()
    first_worker.join(5)
    assert not first_worker.is_alive()

    deadline = time.monotonic() + 5
    while native._pending_io_worker is not None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert native._pending_io_worker is None
    assert native._active_io == 0
    assert not native._worker_stop_requested

    # Start a replacement only after the previous worker fully retired.
    native._begin_io()
    replacement = native._pending_io_worker
    native._end_io()
    replacement.join(5)
    assert not replacement.is_alive()
    assert native._pending_io_worker is None


def test_listener_attempts_handle_release_when_event_close_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, _handles = _listener_fixture()
    native.__dict__["_pending_io"] = {}
    native.release_io_event.side_effect = OSError("event close failed")
    native.release_io_handle.return_value = None
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    native.write.side_effect = lambda *_args: stop.set()
    application = Mock()
    application.handle.return_value = {}

    with pytest.raises(OSError, match="event close"):
        windows._listen_native(
            native, config, application, "submission", stop,
        )

    native.release_io_handle.assert_called_once()
    native._end_io.assert_called_once_with()


def test_deferred_io_unexpected_completion_error_fails_closed() -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = object.__new__(WindowsSecurity)
    native.types = SimpleNamespace(error=_NativePipeError)
    native.event = Mock()
    native.file = Mock()
    native._pending_io = {}
    native._pending_io_lock = threading.Lock()
    native.event.WaitForSingleObject.return_value = 0
    native.file.GetOverlappedResult.side_effect = _NativePipeError(5)
    handle = Mock()
    overlapped = SimpleNamespace(hEvent=Mock())
    native._defer_pending_io(handle, overlapped, b"buffer")
    pending = next(iter(native._pending_io.values()))
    pending.event_released = True
    pending.handle_released = True

    native._reap_pending_io(id(handle), pending)

    assert pending.failed is True
    assert pending.retired.is_set() is False
    assert pending not in windows._PROCESS_PENDING_IO
    native._pending_io.clear()


@pytest.mark.parametrize("retired", [False, True])
def test_listener_recreation_waits_for_deferred_pipe_retirement(
    monkeypatch: pytest.MonkeyPatch, retired: bool,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    native._pending_io = {}
    retirement = Mock()
    retirement.wait.return_value = retired
    native.release_io_handle.return_value = retirement
    monkeypatch.setattr(windows, "read_frame", Mock(side_effect=[
        b'{"operation":"status","candidate_id":"first"}',
        b'{"operation":"status","candidate_id":"second"}',
    ]))
    application = Mock()
    application.handle.return_value = {}

    def write(handle: Mock, _data: bytes, _timeout: float) -> None:
        if handle is handles[0]:
            raise windows._ConnectionFailure("incomplete cancellation")
        stop.set()

    native.write.side_effect = write
    if retired:
        windows._listen_native(native, config, application, "submission", stop)
        assert native.pipe.CreateNamedPipe.call_count == 2
    else:
        with pytest.raises(
            AuthorityError, match="did not retire",
        ):
            windows._listen_native(native, config, application, "submission", stop)
        assert native.pipe.CreateNamedPipe.call_count == 1
    assert native._end_io.call_count == native._begin_io.call_count == (2 if retired else 1)
    retirement.wait.assert_called_once_with(
        windows.PENDING_IO_CLEANUP_SECONDS + 0.25,
    )


def test_listener_preserves_fatal_error_without_waiting_for_deferred_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, _stop, handles = _listener_fixture()
    native.__dict__["_pending_io"] = {}
    retirement = Mock()
    retirement.is_set.return_value = False
    native.release_io_handle.return_value = retirement
    native.types.error = _NativePipeError
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    native.write.side_effect = _NativePipeError(5)
    application = Mock()
    application.handle.return_value = {}

    with pytest.raises(_NativePipeError) as failure:
        windows._listen_native(
            native, config, application, "submission", threading.Event(),
        )

    assert failure.value.winerror == 5
    retirement.wait.assert_not_called()
    handles[0].Close.assert_not_called()


def test_diagnostic_reports_unconfirmed_deferred_close(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, _handles = _listener_fixture()
    native.__dict__["_pending_io"] = {}
    retirement = Mock()
    retirement.is_set.return_value = False
    native.release_io_handle.return_value = retirement
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    native.write.side_effect = lambda *_args: stop.set()
    diagnostic = windows._InitialSubmissionDiagnostic()
    diagnostic.start(tmp_path)
    application = Mock()
    application.handle.return_value = {}

    windows._listen_native(
        native, config, application, "submission", stop, diagnostic,
    )
    diagnostic.finish()
    diagnostic.worker.join(5)
    records = [
        json.loads(line)
        for line in (
            tmp_path / "authority-initial-submission-diagnostic.jsonl"
        ).read_text(encoding="utf-8").splitlines()
    ]
    names = [record["event"] for record in records]
    assert "connection_close_deferred" in names
    assert "connection_closed" not in names
    retirement.wait.assert_not_called()


def test_expired_response_frame_deadline_does_not_start_another_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    monkeypatch.setattr(windows.time, "monotonic", Mock(side_effect=[0, 6]))
    native = Mock(spec=WindowsSecurity)
    with pytest.raises(AuthorityError, match="deadline"):
        write_frame(native, object(), {"result": "harmless"})
    native.write.assert_not_called()


def test_failed_native_wait_is_fatal_not_a_connection_deadline() -> None:
    native = object.__new__(WindowsSecurity)
    native.types = Mock()
    native.types.error = _NativePipeError
    native.event = Mock()
    native.event.WaitForSingleObject.return_value = 0xFFFFFFFF
    native.file = Mock()
    with pytest.raises(AuthorityError, match="wait failed"):
        native.finish_io(object(), Mock(), 1)
    native.file.CancelIo.assert_called_once()
    assert native.file.GetOverlappedResult.call_args.args[2] is False


def test_native_wait_exception_cancels_before_preserving_original_error() -> None:
    native = object.__new__(WindowsSecurity)
    native.types = SimpleNamespace(error=_NativePipeError)
    native.event = Mock()
    native.event.WaitForSingleObject.side_effect = _NativePipeError(5)
    native.file = Mock()

    with pytest.raises(_NativePipeError) as failure:
        native.finish_io(object(), Mock(), 1)

    assert failure.value.winerror == 5
    native.file.CancelIo.assert_called_once()


def test_failed_deadline_cleanup_is_not_downgraded_to_peer_disconnect() -> None:
    native = object.__new__(WindowsSecurity)
    native.types = Mock()
    native.types.error = _NativePipeError
    native.event = Mock()
    native.event.WaitForSingleObject.return_value = 258
    native.file = Mock()
    native.file.GetOverlappedResult.side_effect = _NativePipeError(5)
    with pytest.raises(_NativePipeError) as error:
        native.finish_io(object(), Mock(), 1)
    assert error.value.winerror == 5


def test_database_failure_returns_sanitized_response_and_listener_continues(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    monkeypatch.setattr(windows, "read_frame", Mock(side_effect=[
        b'{"operation":"status","candidate_id":"first"}',
        b'{"operation":"status","candidate_id":"second"}',
    ]))
    application = Mock()
    application.handle.side_effect = [
        sqlite3.OperationalError("database path and lock detail"),
        {"available": True},
    ]
    frames = {handle: bytearray() for handle in handles}

    def write(handle: Mock, data: bytes, _timeout: float) -> None:
        frames[handle].extend(data)
        if handle is handles[1]:
            stop.set()
        else:
            assert not stop.is_set()

    native.write.side_effect = write
    windows._listen_native(native, config, application, "submission", stop)

    first = json.loads(bytes(frames[handles[0]])[4:])
    second = json.loads(bytes(frames[handles[1]])[4:])
    assert first == {
        "protocol_version": 1,
        "ok": False,
        "code": "AUTHORITY_UNAVAILABLE",
        "error": "Authority storage operation failed",
    }
    assert "database" not in first["error"].lower()
    assert second == {
        "protocol_version": 1, "ok": True, "result": {"available": True},
    }
    assert not first["ok"] and second["ok"]
    assert application.handle.call_count == 2
    for handle in handles:
        handle.Close.assert_called_once()


@pytest.mark.parametrize("operation", ["read", "write"])
@pytest.mark.parametrize("winerror", [109, 5])
def test_native_io_classifies_only_expected_peer_failures(operation: str, winerror: int) -> None:
    native = object.__new__(WindowsSecurity)
    native.types = Mock()
    native.types.error = _NativePipeError
    native.event = Mock()
    native.file = Mock()
    native.file.ReadFile.side_effect = _NativePipeError(winerror)
    native.file.WriteFile.side_effect = _NativePipeError(winerror)
    expected = AuthorityError if winerror == 109 else _NativePipeError
    with pytest.raises(expected) as error:
        if operation == "read":
            native.read(object(), 4, 1)
        else:
            native.write(object(), b"data", 1)
    if winerror == 109:
        assert "peer disconnected (109)" in str(error.value)
    else:
        assert isinstance(error.value, _NativePipeError)
        assert error.value.winerror == 5
    native.types.OVERLAPPED.return_value.hEvent.Close.assert_called_once()


def test_read_frame_deadline_does_not_attempt_a_response_or_stop_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    monkeypatch.setattr(windows.time, "monotonic", Mock(side_effect=[0, 6, 10, 10, 10, 10, 10]))
    request = b'{"operation":"status","candidate_id":"second"}'
    native.read.side_effect = [struct.pack("<I", len(request)), request]
    application = Mock()
    application.handle.return_value = {"available": True}
    delivered = bytearray()

    def write(handle: Mock, data: bytes, timeout: float) -> None:
        assert handle is handles[1] and not stop.is_set()
        delivered.extend(data)
        stop.set()

    native.write.side_effect = write
    windows._listen_native(native, config, application, "submission", stop)
    assert json.loads(delivered[4:])["result"] == {"available": True}
    assert application.handle.call_count == native.write.call_count == 1
    assert native.pipe.CreateNamedPipe.call_count == 2
    for handle in handles:
        handle.Close.assert_called_once()


def test_failed_connection_wait_is_not_treated_as_a_peer_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    native.event.WaitForSingleObject.side_effect = [0xFFFFFFFF, 0]
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    application = Mock()
    with pytest.raises(AuthorityError, match="connection wait failed"):
        windows._listen_native(native, config, application, "submission", stop)
    application.handle.assert_not_called()
    native.write.assert_not_called()
    handles[0].Close.assert_called_once()


def test_failed_connection_wait_exception_cancels_before_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, _stop, handles = _listener_fixture()
    native.types.error = _NativePipeError
    failure = _NativePipeError(5)
    native.event.WaitForSingleObject.side_effect = failure
    application = Mock()

    with pytest.raises(_NativePipeError) as caught:
        windows._listen_native(
            native, config, application, "submission", threading.Event(),
        )

    assert caught.value is failure
    native._cancel_io.assert_called_once_with(handles[0], native.types.OVERLAPPED.return_value)
    application.handle.assert_not_called()


def test_oversized_unicode_response_is_recoverable_and_next_request_succeeds(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    application = Mock()
    oversized = {"metadata": "\u6e2c" * (MAX_FRAME_BYTES // 6)}
    application.handle.side_effect = [oversized, {"available": True}]
    frames = {handle: bytearray() for handle in handles}

    def write(handle: Mock, data: bytes, timeout: float) -> None:
        frames[handle].extend(data)
        if handle is handles[1]:
            stop.set()

    native.write.side_effect = write
    windows._listen_native(native, config, application, "submission", stop)
    responses = []
    for handle in handles:
        frame = bytes(frames[handle])
        size = struct.unpack("<I", frame[:4])[0]
        assert 0 < size <= MAX_FRAME_BYTES
        assert size == len(frame[4:])
        responses.append(json.loads(frame[4:]))
        handle.Close.assert_called_once()
    assert responses[0] == {
        "protocol_version": 1, "ok": False, "code": "RESPONSE_TOO_LARGE",
        "error": "Authority response exceeds the supported size",
    }
    assert responses[1] == {
        "protocol_version": 1, "ok": True, "result": {"available": True},
    }
    assert application.handle.call_count == 2
    assert "response exceeds" in caplog.text


@pytest.mark.parametrize("failure", [
    IdentityCleanupError("Cannot revert client identity"),
    sqlite3.OperationalError("Service integrity failure"),
])
def test_listener_integrity_failures_are_not_response_fallbacks(
    monkeypatch: pytest.MonkeyPatch, failure: Exception,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    native.authenticated_client_sid.side_effect = failure
    with pytest.raises(type(failure), match=str(failure)):
        windows._listen_native(native, config, Mock(), "submission", stop)
    native.write.assert_not_called()
    handles[0].Close.assert_called_once()


@pytest.mark.parametrize("failure", [
    AuthorityError("IPC integrity failure"), _NativePipeError(5), _NativePipeError(6),
])
def test_listener_write_failure_is_not_mistaken_for_an_oversized_response(
    monkeypatch: pytest.MonkeyPatch, failure: Exception,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    native.types.error = _NativePipeError
    monkeypatch.setattr(windows, "read_frame", Mock(
        return_value=b'{"operation":"status","candidate_id":"fixture"}',
    ))
    native.write.side_effect = failure
    application = Mock()
    application.handle.return_value = {}
    with pytest.raises(type(failure), match=str(failure)):
        windows._listen_native(native, config, application, "submission", stop)
    assert native.write.call_count == 1
    handles[0].Close.assert_called_once()


@pytest.mark.skipif(os.name != "nt", reason="Fixed deployment paths require Windows")
def test_validator_startup_never_inspects_authority_private_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows
    from universal_agent_control_plane.authority_models import AuthorityConfig, AuthorityPolicy

    config = AuthorityConfig(
        state_root=str(windows.CONFIG_PATH.parent), install_root=str(windows.INSTALL_ROOT),
        authority_sid="S-1-5-80-104", validator_sid="S-1-5-80-103",
        submitter_sids=["S-1-5-21-101"], reviewer_sids=["S-1-5-21-102"],
        validator_toolchain_digest="sha256:" + "0" * 64,
        policy=AuthorityPolicy(version="fixture"),
    )
    native = Mock(spec=WindowsSecurity)
    native.service_sid.side_effect = lambda name: {
        "UACPAuthority": config.authority_sid, "UACPValidator": config.validator_sid,
    }[name]
    native.current_sid.return_value = config.validator_sid
    native.errors.side_effect = nullcontext
    state = windows.CONFIG_PATH.parent
    inspected = []

    def iterdir(path: Path) -> Iterator[Path]:
        inspected.append(path)
        if path == state or state in path.parents:
            raise PermissionError("Validator cannot list authority-private storage")
        return iter([])

    def is_dir(path: Path) -> bool:
        if path == state or state in path.parents:
            raise PermissionError("Validator cannot inspect authority-private storage")
        return True

    monkeypatch.setattr(Path, "iterdir", iterdir)
    monkeypatch.setattr(Path, "is_dir", is_dir)
    monkeypatch.setattr(windows, "__file__", str(windows.INSTALL_ROOT / "authority_windows.py"))
    monkeypatch.setattr(windows.sys, "executable", str(windows.INSTALL_ROOT / "python.exe"))
    monkeypatch.setattr(windows.sys, "flags", SimpleNamespace(isolated=True))
    monkeypatch.setattr(windows.sys, "path", [str(windows.INSTALL_ROOT)])
    monkeypatch.setattr(windows, "validator_toolchain_digest", Mock(
        return_value=config.validator_toolchain_digest,
    ))
    monkeypatch.setattr(windows, "load_config", Mock(return_value=config))
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    stop = threading.Event()

    def request(actual_config: AuthorityConfig, channel: str, payload: dict[str, Any]) -> dict[str, Any]:
        assert actual_config is config and channel == "validator"
        assert payload == {"operation": "claim"}
        stop.set()
        return {"job": None}

    ipc = Mock(side_effect=request)
    monkeypatch.setattr(windows, "request_service", ipc)
    windows.run_validator(stop)
    ipc.assert_called_once()
    assert inspected == [windows.INSTALL_ROOT]
    assert all(call.args[0] != state for call in native.protected_path.call_args_list)
    with pytest.raises(PermissionError, match="cannot list"):
        windows.verify_deployment(config, native, "authority", require_identity=False)


def test_native_preflight_is_read_only_and_refuses_unprovisioned_paths(tmp_path: Path) -> None:
    missing = tmp_path / "not-provisioned.json"
    before = list(tmp_path.iterdir())
    result = preflight(missing)
    assert result["ready"] is False and result["deployment_accepted"] is False
    assert result["error"]
    assert list(tmp_path.iterdir()) == before


def test_native_preflight_refuses_user_owned_configuration(tmp_path: Path) -> None:
    path = tmp_path / "authority.json"
    raw = b'{"protocol_version":1}'
    path.write_bytes(raw)
    result = preflight(path)
    assert result["ready"] is False and result["deployment_accepted"] is False
    assert path.read_bytes() == raw


@pytest.mark.skipif(os.name != "nt", reason="Windows security descriptor fixtures require Windows")
def test_preflight_accepts_captured_fixed_windows_ancestor_descriptors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows, config_path, _native, _descriptors, calls, _config = _prepare_preflight(monkeypatch)

    result = windows.preflight(config_path)

    assert result["ready"] is True and result["deployment_accepted"] is False
    assert (str(config_path), "load_config.configuration") in calls
    assert (str(Path("C:\\")), "load_config.ancestor") in calls
    assert (str(Path("C:\\ProgramData")), "load_config.ancestor") in calls
    assert (str(Path("C:\\Program Files")), "verify_deployment.authority.ancestor") in calls
    assert any(context == "verify_deployment.authority.descendant" for _, context in calls)


@pytest.mark.skipif(os.name != "nt", reason="Windows security descriptor fixtures require Windows")
@pytest.mark.parametrize("similar_text", [
    "C:\\Program Files Backup",
    "C:\\Program Files\\..",
    "C:\\ProgramDataBackup",
])
def test_fixed_ancestor_policy_matches_case_and_trailing_separator_only(
    monkeypatch: pytest.MonkeyPatch, similar_text: str,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = _native_for_descriptors({
        _test_windows_path_key(Path("C:\\Program Files")):
            _descriptor_from_sddl(_SYSTEM_ANCESTOR_SDDLS["C:\\Program Files"]),
    })
    _mock_path_metadata(monkeypatch)

    native.protected_path(
        Path("c:/PROGRAM FILES/"), {"S-1-5-18", "S-1-5-32-544"},
        ancestor=True, context="load_config.ancestor",
    )

    similar = Path(similar_text)
    native.security.GetFileSecurity.side_effect = lambda _path, _flags: (
        _mock_security_descriptor(
            windows.TRUSTED_INSTALLER_SID,
            [((0, 0), 0x1F01FF, "S-1-5-18")],
        )
    )
    with pytest.raises(AuthorityError) as error:
        native.protected_path(
            similar, {"S-1-5-18", "S-1-5-32-544"},
            ancestor=True, context="verify_deployment.authority.ancestor",
        )
    assert "verify_deployment.authority.ancestor" in str(error.value)
    assert "owner_sid=" + windows.TRUSTED_INSTALLER_SID in str(error.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows security descriptor fixtures require Windows")
@pytest.mark.parametrize(("is_link", "attributes"), [(True, 0), (False, 0x400)])
def test_fixed_ancestor_policy_does_not_accept_links_or_reparse_points(
    monkeypatch: pytest.MonkeyPatch, is_link: bool, attributes: int,
) -> None:
    path = Path("C:\\Program Files")
    descriptor = _descriptor_from_sddl(_SYSTEM_ANCESTOR_SDDLS["C:\\Program Files"])
    native = _native_for_descriptors({_test_windows_path_key(path): descriptor})
    monkeypatch.setattr(Path, "exists", lambda _path: True)
    monkeypatch.setattr(Path, "is_symlink", lambda _path: is_link)
    monkeypatch.setattr(
        Path, "lstat", lambda _path: SimpleNamespace(st_file_attributes=attributes),
    )

    with pytest.raises(AuthorityError) as error:
        native.protected_path(
            path, {"S-1-5-18", "S-1-5-32-544"},
            ancestor=True, context="load_config.ancestor",
        )

    assert "load_config.ancestor" in str(error.value)
    assert "path=" in str(error.value)
    native.security.GetFileSecurity.assert_not_called()


@pytest.mark.skipif(os.name != "nt", reason="Windows security descriptor fixtures require Windows")
@pytest.mark.parametrize("unsupported", [False, True])
def test_fixed_ancestor_policy_preserves_null_and_unsupported_acl_refusals(
    monkeypatch: pytest.MonkeyPatch, unsupported: bool,
) -> None:
    path = Path("C:\\Program Files")
    if unsupported:
        descriptor = _mock_security_descriptor(
            "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464",
            [((2, 0), 0x1F01FF, "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464")],
        )
        refusal = "Unsupported ACL entry"
    else:
        descriptor = _mock_security_descriptor(
            "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464", [],
        )
        descriptor.GetSecurityDescriptorDacl.return_value = None
        refusal = "NULL DACL"
    native = _native_for_descriptors({_test_windows_path_key(path): descriptor})
    _mock_path_metadata(monkeypatch)

    with pytest.raises(AuthorityError) as error:
        native.protected_path(
            path, {"S-1-5-18", "S-1-5-32-544"},
            ancestor=True, context="verify_deployment.authority.ancestor",
        )

    assert "verify_deployment.authority.ancestor" in str(error.value)
    assert refusal in str(error.value)
    assert "owner_sid=" in str(error.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows security descriptor fixtures require Windows")
def test_load_config_reports_unexpected_fixed_ancestor_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _descriptor_from_sddl(_SYSTEM_ANCESTOR_SDDLS["C:\\"])
    dacl = root.GetSecurityDescriptorDacl()
    aces = [dacl.GetAce(index) for index in range(dacl.GetAceCount())]
    descriptors = {
        _test_windows_path_key(Path("C:\\")): _mock_security_descriptor(
            "S-1-5-21-999", aces,
        ),
    }
    windows, config_path, _native, _all_descriptors, _calls, _config = _prepare_preflight(
        monkeypatch, descriptors,
    )

    result = windows.preflight(config_path)

    assert result["ready"] is False
    assert "load_config.ancestor" in result["error"]
    assert "path='C:\\\\'" in result["error"]
    assert "owner_sid=S-1-5-21-999" in result["error"]


@pytest.mark.skipif(os.name != "nt", reason="Windows security descriptor fixtures require Windows")
def test_verify_deployment_rejects_unexpected_program_files_controller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    descriptor = _descriptor_from_sddl(_SYSTEM_ANCESTOR_SDDLS["C:\\Program Files"])
    dacl = descriptor.GetSecurityDescriptorDacl()
    aces = [dacl.GetAce(index) for index in range(dacl.GetAceCount())]
    aces.append(((0, 0), 0x1F01FF, "S-1-5-21-999"))
    descriptors = {
        _test_windows_path_key(Path("C:\\Program Files")): _mock_security_descriptor(
            "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464", aces,
        ),
    }
    windows, config_path, _native, _all_descriptors, _calls, _config = _prepare_preflight(
        monkeypatch, descriptors,
    )

    result = windows.preflight(config_path)

    assert result["ready"] is False
    assert "verify_deployment.authority.ancestor" in result["error"]
    assert "path='C:\\\\Program Files'" in result["error"]
    assert "ace_sid=S-1-5-21-999" in result["error"]
    assert "mask=0x001F01FF" in result["error"]
    assert "flags=0x00" in result["error"]


@pytest.mark.skipif(os.name != "nt", reason="Windows security descriptor fixtures require Windows")
@pytest.mark.parametrize(("path_text", "ancestor"), [
    ("C:\\ProgramData\\UACP\\authority.json", False),
    ("C:\\ProgramData\\UACP", True),
    ("C:\\Program Files\\UACP", False),
    ("C:\\ProgramData\\UACP\\inventories", True),
    ("C:\\ProgramData\\UACP\\inventories\\nested", True),
])
@pytest.mark.parametrize("mode", ["owner", "controller"])
def test_trustedinstaller_is_not_permitted_on_uacp_paths(
    monkeypatch: pytest.MonkeyPatch, path_text: str, ancestor: bool, mode: str,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    path = Path(path_text)
    if mode == "owner":
        descriptor = _mock_security_descriptor(
            windows.TRUSTED_INSTALLER_SID,
            [((0, 0), 0x1F01FF, "S-1-5-18"), ((0, 0), 0x1F01FF, "S-1-5-32-544")],
        )
        expected = "unauthorized owner"
    else:
        descriptor = _mock_security_descriptor(
            "S-1-5-32-544",
            [
                ((0, 0), 0x1F01FF, "S-1-5-18"),
                ((0, 0), 0x1F01FF, "S-1-5-32-544"),
                ((0, 0), 0x1F01FF, windows.TRUSTED_INSTALLER_SID),
            ],
        )
        expected = "grants write/control rights"
    native = _native_for_descriptors({_test_windows_path_key(path): descriptor})
    _mock_path_metadata(monkeypatch)

    with pytest.raises(AuthorityError) as error:
        native.protected_path(
            path, {"S-1-5-18", "S-1-5-32-544", "S-1-5-80-104"},
            ancestor=ancestor, context="verify_deployment.authority.descendant",
        )

    assert expected in str(error.value)
    assert "verify_deployment.authority.descendant" in str(error.value)
    assert f"path={str(path)!r}" in str(error.value)


@pytest.mark.parametrize("size", [0, MAX_FRAME_BYTES + 1])
def test_oversized_frame_is_refused_before_reading_payload(size: int) -> None:
    native = Mock(spec=WindowsSecurity)
    native.read.return_value = struct.pack("<I", size)
    with pytest.raises(AuthorityError, match="size"):
        read_frame(native, object())
    assert native.read.call_count == 1


def test_fragmented_frames_and_response_size_are_bounded() -> None:
    native = Mock(spec=WindowsSecurity)
    raw = b'{"operation":"claim"}'
    native.read.side_effect = [struct.pack("<I", len(raw)), raw[:4], raw[4:]]
    assert read_frame(native, object()) == raw
    write_frame(native, object(), {"result": "harmless"})
    written = b"".join(call.args[1] for call in native.write.call_args_list)
    assert struct.unpack("<I", written[:4])[0] == len(written) - 4
    assert json.loads(written[4:]) == {"result": "harmless"}
    with pytest.raises(AuthorityError, match="size"):
        write_frame(native, object(), {"result": "x" * MAX_FRAME_BYTES})


def test_client_refuses_forged_server_before_sending_candidate_bytes() -> None:
    native = Mock(spec=WindowsSecurity)
    native.file = Mock()
    native.verify_server.side_effect = AuthorityError("unexpected Windows identity")
    config = Mock()
    config.authority_sid = "S-1-5-80-104"
    with pytest.raises(AuthorityError, match="identity"):
        _request_service(native, config, "submission", {"operation": "status", "candidate_id": "fixture"})
    assert native.file.CreateFile.call_args.args[1] == 0x100003
    native.write.assert_not_called()
    native.read.assert_not_called()
    native.file.CreateFile.return_value.Close.assert_called_once()


@pytest.mark.parametrize("fields", [{}, {"ok": None}, {"ok": 0}, {"ok": "false"}])
def test_malformed_storage_response_is_never_retryable(
    monkeypatch: pytest.MonkeyPatch, fields: dict[str, object],
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = Mock(spec=WindowsSecurity)
    native.file = Mock()
    response = {"protocol_version": 1, "code": "AUTHORITY_UNAVAILABLE", **fields}
    monkeypatch.setattr(windows, "write_frame", Mock())
    monkeypatch.setattr(windows, "read_frame", Mock(return_value=json.dumps(response).encode()))
    with pytest.raises(AuthorityError) as caught:
        windows._request_service(native, Mock(), "validator", {"operation": "claim"})
    assert type(caught.value) is AuthorityError


@pytest.mark.parametrize("code,exception", [
    ("AUTHORITY_UNAVAILABLE", "_AuthorityStorageUnavailable"),
    ("AUTHORITY_REFUSED", "AuthorityError"),
])
def test_client_preserves_storage_unavailable_protocol_code(
    monkeypatch: pytest.MonkeyPatch, code: str, exception: str,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = Mock(spec=WindowsSecurity)
    native.file = Mock()
    config = Mock(authority_sid="S-1-5-80-104")
    monkeypatch.setattr(windows, "write_frame", Mock())
    monkeypatch.setattr(
        windows, "read_frame",
        Mock(return_value=json.dumps({
            "protocol_version": 1, "ok": False, "code": code,
            "error": "Authority storage operation failed",
        }).encode()),
    )

    expected = getattr(windows, exception)
    with pytest.raises(expected, match="storage operation") as caught:
        windows._request_service(
            native, config, "validator", {"operation": "claim"},
        )
    assert type(caught.value) is expected


def test_validator_retries_only_explicit_storage_refusals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = Mock(spec=WindowsSecurity)
    native.errors.return_value = nullcontext()
    monkeypatch.setattr(windows, "load_config", Mock(return_value=Mock()))
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    monkeypatch.setattr(windows, "verify_deployment", Mock())
    request = Mock(side_effect=[
        windows._AuthorityStorageUnavailable("rolled back"),
        {"job": None},
    ])
    monkeypatch.setattr(windows, "request_service", request)
    stop = Mock()
    stop.is_set.side_effect = [False, True]
    stop.wait.side_effect = [False, True]

    windows.run_validator(stop)

    assert request.call_count == 2
    assert all(item.args[1:] == (
        "validator", {"operation": "claim"},
    ) for item in request.call_args_list)
    assert stop.wait.call_args_list == [
        call(windows.STORAGE_REFUSAL_RETRY_SECONDS),
        call(0.5),
    ]


def test_validator_retries_inflight_evidence_only_after_explicit_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = Mock(spec=WindowsSecurity)
    native.errors.return_value = nullcontext()
    config = Mock()
    monkeypatch.setattr(windows, "load_config", Mock(return_value=config))
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    monkeypatch.setattr(windows, "verify_deployment", Mock())
    bundle = Mock()
    monkeypatch.setattr(windows.CandidateBundle, "model_validate", Mock(return_value=bundle))
    evidence = Mock()
    evidence.model_dump.return_value = {"job_id": "job"}
    monkeypatch.setattr(windows, "validate_static_inventory", Mock(return_value=evidence))
    request = Mock(side_effect=[
        {
            "job": {
                "job_id": "job", "candidate": {}, "policy_digest": "sha256:fixture",
            },
        },
        windows._AuthorityStorageUnavailable("rolled back"),
        {"evidence_id": "accepted"},
    ])
    monkeypatch.setattr(windows, "request_service", request)
    stop = Mock()
    stop.is_set.side_effect = [False, True]
    stop.wait.return_value = False

    windows.run_validator(stop)

    assert request.call_count == 3
    assert request.call_args_list[1].args[2] == {
        "operation": "evidence", "evidence": {"job_id": "job"},
    }
    assert request.call_args_list[2] == request.call_args_list[1]
    stop.wait.assert_called_once_with(windows.STORAGE_REFUSAL_RETRY_SECONDS)


def test_validator_does_not_replay_transport_or_generic_refusals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native = Mock(spec=WindowsSecurity)
    native.errors.return_value = nullcontext()
    monkeypatch.setattr(windows, "load_config", Mock(return_value=Mock()))
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    monkeypatch.setattr(windows, "verify_deployment", Mock())
    failure = AuthorityError("ambiguous or unrelated failure")
    monkeypatch.setattr(windows, "request_service", Mock(side_effect=failure))

    with pytest.raises(AuthorityError) as caught:
        windows.run_validator(Mock(is_set=Mock(return_value=False)))

    assert caught.value is failure


def test_pipe_descriptor_grants_only_service_and_configured_clients() -> None:
    native = object.__new__(WindowsSecurity)
    native.security = Mock()
    native.security.ConvertStringSidToSid.side_effect = lambda sid: sid
    native.types = SimpleNamespace(SECURITY_ATTRIBUTES=Mock(return_value=SimpleNamespace()))

    attributes = native.pipe_descriptor("service", ["consumer", "reviewer"])

    assert native.security.ACL().AddAccessAllowedAce.call_args_list == [
        call(2, 0x1F01FF, "service"),
        call(2, 0x100083, "consumer"),
        call(2, 0x100083, "reviewer"),
    ]
    native.security.SECURITY_DESCRIPTOR().SetSecurityDescriptorDacl.assert_called_once_with(
        True, native.security.ACL(), False,
    )
    assert attributes.bInheritHandle is False


@pytest.mark.parametrize(
    ("channel", "expected_clients"),
    [
        ("submission", ["S-1-5-21-101"]),
        ("reviewer", ["S-1-5-21-102"]),
        ("validator", ["S-1-5-80-103"]),
    ],
)
def test_pipe_listener_uses_only_the_configured_channel_identities(
    channel: str, expected_clients: list[str],
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, _handles = _listener_fixture()
    native.pipe.CreateNamedPipe.side_effect = RuntimeError("fixture stop")
    with pytest.raises(RuntimeError, match="fixture stop"):
        windows._listen_native(native, config, Mock(), channel, stop)
    native.pipe_descriptor.assert_called_once_with(config.authority_sid, expected_clients)


def test_mcp_and_rest_adapters_use_service_submission_only(monkeypatch: pytest.MonkeyPatch) -> None:
    import universal_agent_control_plane.api as api
    import universal_agent_control_plane.server as server

    expected = {"report": {"activation_eligible": False}}
    ipc = Mock(return_value=expected)
    monkeypatch.setattr(api, "submission_request", ipc)
    monkeypatch.setattr(server, "submission_request", ipc)
    assert server.authority_status("fixture") == expected
    assert server.authority_request_validation("fixture") == expected
    assert api.authority_status("fixture") == expected
    assert api.authority_validate(api.AuthorityCandidateActionRequest(candidate_id="fixture")) == expected
    assert [call.args[0]["operation"] for call in ipc.call_args_list] == [
        "status", "validate", "status", "validate",
    ]


@pytest.mark.skipif(os.name != "nt", reason="Native token API requires Windows")
def test_failed_native_impersonation_cannot_be_replaced_by_server_identity() -> None:
    import pywintypes

    native = object.__new__(WindowsSecurity)
    native.security = Mock()
    native.types = pywintypes
    native.security.ImpersonateNamedPipeClient.side_effect = pywintypes.error(5, "fixture", "denied")
    with pytest.raises(AuthorityError, match="impersonation failed"):
        native.authenticated_client_sid(object())
    native.security.OpenThreadToken.assert_not_called()


@pytest.mark.skipif(os.name != "nt", reason="Native token API requires Windows")
def test_failed_identity_cleanup_is_fatal_not_a_request_level_fallback() -> None:
    import pywintypes

    native = object.__new__(WindowsSecurity)
    native.security = Mock()
    native.api = Mock()
    native.types = pywintypes
    native.security.OpenThreadToken.side_effect = pywintypes.error(5, "fixture", "denied")
    native.security.RevertToSelf.side_effect = pywintypes.error(5, "fixture", "denied")
    with pytest.raises(IdentityCleanupError, match="listener must stop"):
        native.authenticated_client_sid(object())


@pytest.mark.skipif(os.name != "nt", reason="Windows file security metadata required")
def test_preflight_rejects_direct_record_reads_even_without_write_permission(tmp_path: Path) -> None:
    path = tmp_path / "fixture-record"
    path.write_bytes(b"harmless")
    native = object.__new__(WindowsSecurity)
    native.security = Mock()
    descriptor = native.security.GetFileSecurity.return_value
    descriptor.GetSecurityDescriptorOwner.return_value = "S-1-5-18"
    descriptor.GetSecurityDescriptorControl.return_value = (0x1000, 1)
    dacl = descriptor.GetSecurityDescriptorDacl.return_value
    dacl.GetAceCount.return_value = 1
    dacl.GetAce.return_value = ((0, 0), 0x1, "S-1-5-21-101")
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    with pytest.raises(AuthorityError, match="direct read rights"):
        native.protected_path(path, {"S-1-5-18"}, readers={"S-1-5-18"})
    assert path.read_bytes() == b"harmless"


def _kernel_descriptor(owner: str, group: str, aces: list[tuple[tuple[int, int], int, str]]) -> tuple[Mock, Mock]:
    descriptor = Mock()
    descriptor.GetSecurityDescriptorOwner.return_value = owner
    descriptor.GetSecurityDescriptorGroup.return_value = group
    dacl = Mock()
    dacl.GetAceCount.return_value = len(aces)
    dacl.GetAce.side_effect = aces.__getitem__
    descriptor.GetSecurityDescriptorDacl.return_value = dacl
    return descriptor, dacl


def _pipe_security_descriptor(
    dacl_aces: list[tuple[tuple[int, int], int, str]],
    label_aces: list[tuple[tuple[int, int], int, str]] | None = None,
) -> Mock:
    descriptor, _ = _kernel_descriptor(
        "S-1-5-80-104", "S-1-5-80-104", dacl_aces,
    )
    label_aces = label_aces or []
    sacl = Mock()
    sacl.GetAceCount.return_value = len(label_aces)
    sacl.GetAce.side_effect = label_aces.__getitem__
    descriptor.GetSecurityDescriptorSacl.return_value = sacl if label_aces else None
    return descriptor


def _pipe_security_native(
    dacl_result: Any,
    label_result: Any,
) -> WindowsSecurity:
    native = object.__new__(WindowsSecurity)
    native.types = SimpleNamespace(error=_NativePipeError)
    native.security = Mock()
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    native.security.GetSecurityInfo.side_effect = [dacl_result, label_result]
    return native


def test_pipe_security_evidence_observes_dacl_and_label_separately(tmp_path: Path) -> None:
    intended = _pipe_security_descriptor([
        ((0, 0), 0x1F01FF, "S-1-5-80-104"),
        ((0, 0), 0x100083, "S-1-5-21-101"),
    ])
    dacl_observed = _pipe_security_descriptor([
        ((0, 0), 0x1F01FF, "S-1-5-80-104"),
        ((0, 0), 0x100083, "S-1-5-21-101"),
    ])
    label_observed = _pipe_security_descriptor(
        [], [((0x11, 0), 0x1, "S-1-16-8192")],
    )
    native = _pipe_security_native(dacl_observed, label_observed)
    attributes = SimpleNamespace(SECURITY_DESCRIPTOR=intended)
    config = SimpleNamespace(state_root=str(tmp_path))
    handle = object()

    evidence = native.capture_pipe_security_evidence(
        config, "submission", handle, attributes,
    )

    assert evidence["channel"] == "submission"
    assert evidence["pipe_name"] == r"\\.\pipe\UACP.Authority.Submission.v1"
    assert evidence["stage"] == "after_create_before_accept"
    assert evidence["full_sacl_requested"] is False
    assert evidence["existing_handle_rights"] == {
        "required": "READ_CONTROL",
        "source": "existing CreateNamedPipe server handle",
        "status": "confirmed",
    }
    assert evidence["status"] == "complete"
    assert evidence["intended"]["dacl"]["status"] == "observed"
    assert evidence["observed"]["dacl"]["status"] == "observed"
    assert evidence["observed"]["dacl"]["aces"][-1]["mask"] == 0x100083
    assert evidence["observed"]["mandatory_label"]["status"] == "observed"
    assert evidence["observed"]["mandatory_label"]["labels"] == [{
        "type": 0x11, "flags": 0, "mask": 0x1, "sid": "S-1-16-8192",
    }]
    assert [entry.args for entry in native.security.GetSecurityInfo.call_args_list] == [
        (handle, 6, PIPE_DACL_SECURITY_INFORMATION),
        (handle, 6, LABEL_SECURITY_INFORMATION),
    ]
    assert all(
        call.args[2] != 0x8
        for call in native.security.GetSecurityInfo.call_args_list
    )
    retained = json.loads(
        (tmp_path / "authority-pipe-submission-security.json").read_text(encoding="utf-8")
    )
    assert evidence["evidence_retention"] == {"status": "passed"}
    assert retained == evidence


def test_pipe_security_evidence_records_unavailable_label_as_unknown(tmp_path: Path) -> None:
    intended = _pipe_security_descriptor(
        [((0, 0), 0x100003, "S-1-5-21-101")],
    )
    dacl_observed = _pipe_security_descriptor(
        [((0, 0), 0x100003, "S-1-5-21-101")],
    )
    label_observed = _pipe_security_descriptor([])
    native = _pipe_security_native(dacl_observed, label_observed)

    evidence = native.capture_pipe_security_evidence(
        SimpleNamespace(state_root=str(tmp_path)),
        "submission",
        object(),
        SimpleNamespace(SECURITY_DESCRIPTOR=intended),
    )

    assert evidence["status"] == "complete"
    assert evidence["observed"]["dacl"]["status"] == "observed"
    assert evidence["observed"]["mandatory_label"] == {
        "status": "unavailable", "labels": [],
    }
    assert "restrictive" not in json.dumps(evidence)


@pytest.mark.parametrize("failed_query", ["dacl", "label"])
def test_pipe_security_evidence_preserves_other_query_on_failure(
    tmp_path: Path, failed_query: str,
) -> None:
    intended = _pipe_security_descriptor(
        [((0, 0), 0x100003, "S-1-5-21-101")],
    )
    dacl_observed = _pipe_security_descriptor(
        [((0, 0), 0x100003, "S-1-5-21-101")],
    )
    label_observed = _pipe_security_descriptor(
        [], [((0x11, 0), 0x1, "S-1-16-8192")],
    )
    failure = _NativePipeError(5)
    results: list[Any] = [dacl_observed, label_observed]
    results[0 if failed_query == "dacl" else 1] = failure
    native = _pipe_security_native(results[0], results[1])

    evidence = native.capture_pipe_security_evidence(
        SimpleNamespace(state_root=str(tmp_path)),
        "submission",
        object(),
        SimpleNamespace(SECURITY_DESCRIPTOR=intended),
    )

    assert evidence["status"] == "partial"
    assert evidence["existing_handle_rights"]["status"] == (
        "not_confirmed" if failed_query == "dacl" else "confirmed"
    )
    assert evidence["observed"][failed_query if failed_query == "dacl" else "mandatory_label"][
        "winerror"
    ] == 5
    other = "mandatory_label" if failed_query == "dacl" else "dacl"
    assert evidence["observed"][other]["status"] in {"observed"}
    assert native.security.GetSecurityInfo.call_count == 2


def test_pipe_security_evidence_retention_failure_is_separate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    intended = _pipe_security_descriptor(
        [((0, 0), 0x100003, "S-1-5-21-101")],
    )
    native = _pipe_security_native(
        _pipe_security_descriptor([((0, 0), 0x100003, "S-1-5-21-101")]),
        _pipe_security_descriptor([], [((0x11, 0), 0x1, "S-1-16-8192")]),
    )
    monkeypatch.setattr(Path, "replace", Mock(side_effect=OSError("fixture retention failed")))

    evidence = native.capture_pipe_security_evidence(
        SimpleNamespace(state_root=str(tmp_path)),
        "submission",
        object(),
        SimpleNamespace(SECURITY_DESCRIPTOR=intended),
    )

    assert evidence["status"] == "partial"
    assert evidence["observed"]["dacl"]["status"] == "observed"
    assert evidence["observed"]["mandatory_label"]["status"] == "observed"
    assert evidence["evidence_retention"]["status"] == "failed"
    assert evidence["evidence_retention"]["error"] == "fixture retention failed"
    assert not (tmp_path / "authority-pipe-submission-security.json").exists()


def test_pipe_security_diagnostic_failure_does_not_mask_listener_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    native.capture_pipe_security_evidence.side_effect = RuntimeError(
        "fixture observer crashed",
    )
    native.pipe.ConnectNamedPipe.side_effect = AuthorityError("original listener failure")

    with pytest.raises(AuthorityError, match="original listener failure"):
        windows._listen_native(native, config, Mock(), "submission", stop)

    assert "pipe security diagnostic failed" in caplog.text
    native.capture_pipe_security_evidence.assert_called_once_with(
        config, "submission", handles[0], native.pipe_descriptor.return_value,
    )
    handles[0].Close.assert_called_once()


def test_pipe_security_diagnostic_is_bounded_to_submission_listener() -> None:
    import universal_agent_control_plane.authority_windows as windows

    native, config, stop, handles = _listener_fixture()
    native.pipe.ConnectNamedPipe.side_effect = AuthorityError("reviewer listener stopped")

    with pytest.raises(AuthorityError, match="reviewer listener stopped"):
        windows._listen_native(native, config, Mock(), "reviewer", stop)

    native.capture_pipe_security_evidence.assert_not_called()
    handles[0].Close.assert_called_once()


def test_authority_startup_query_setup_is_exact_and_idempotent(tmp_path: Path) -> None:
    import universal_agent_control_plane.authority_windows as windows
    from universal_agent_control_plane.authority_models import AuthorityConfig, AuthorityPolicy

    config = AuthorityConfig(
        state_root=str(tmp_path),
        install_root=str(tmp_path / "install"),
        authority_sid="S-1-5-80-104",
        validator_sid="S-1-5-80-103",
        submitter_sids=["S-1-5-21-101"],
        reviewer_sids=["S-1-5-21-102"],
        validator_toolchain_digest="sha256:" + "0" * 64,
        policy=AuthorityPolicy(version="fixture"),
    )
    native = object.__new__(WindowsSecurity)
    native.api = Mock()
    native.security = Mock()
    native.types = SimpleNamespace(error=OSError)
    native.api.GetCurrentProcessId.return_value = 4242
    native.current_sid = Mock(return_value=config.authority_sid)
    process = Mock()
    token = Mock()
    native.api.OpenProcess.return_value = process
    native.security.OpenProcessToken.return_value = token
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    native.security.ConvertStringSidToSid.side_effect = lambda sid: sid

    recipients = [
        config.validator_sid,
        config.submitter_sids[0],
        config.reviewer_sids[0],
    ]
    process_before, process_before_dacl = _kernel_descriptor(
        "S-1-5-18",
        "S-1-5-18",
        [],
    )
    process_after, _ = _kernel_descriptor(
        "S-1-5-18",
        "S-1-5-18",
        [((0, 0), 0x1000, sid) for sid in recipients],
    )
    token_before, token_before_dacl = _kernel_descriptor(
        "S-1-5-18",
        "S-1-5-18",
        [],
    )
    token_after, _ = _kernel_descriptor(
        "S-1-5-18",
        "S-1-5-18",
        [((0, 0), 0x8, sid) for sid in recipients],
    )
    native.security.GetSecurityInfo.side_effect = [
        process_before,
        process_after,
        token_before,
        token_after,
    ]

    evidence = native.configure_authority_query_access(config)

    assert evidence["status"] == "passed"
    assert evidence["authority_pid"] == 4242
    assert evidence["recipient_sids"] == recipients
    assert process_before_dacl.AddAccessAllowedAce.call_count == len(recipients)
    assert token_before_dacl.AddAccessAllowedAce.call_count == len(recipients)
    assert native.security.SetSecurityInfo.call_count == 2
    process.Close.assert_called_once_with()
    token.Close.assert_called_once_with()
    retained = json.loads((tmp_path / "authority-query-setup.json").read_text(encoding="utf-8"))
    assert retained["status"] == "passed"
    assert retained["process"]["granted_access"] == hex(windows.PROCESS_QUERY_LIMITED_INFORMATION)
    assert retained["token"]["granted_access"] == hex(windows.TOKEN_QUERY)


def test_authority_startup_query_setup_is_idempotent_for_exact_existing_aces() -> None:
    native = object.__new__(WindowsSecurity)
    native.security = Mock()
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    native.security.ConvertStringSidToSid.side_effect = lambda sid: sid
    recipients = ["S-1-5-80-103", "S-1-5-21-101", "S-1-5-21-102"]
    dacl = Mock()
    dacl.GetAceCount.return_value = len(recipients)
    dacl.GetAce.side_effect = [
        ((0, 0), 0x1000, sid) for sid in recipients
    ].__getitem__

    added = native._ensure_query_dacl(dacl, recipients, 0x1000, "Authority process")

    assert added == []
    dacl.AddAccessAllowedAce.assert_not_called()


def test_authority_startup_query_setup_rejects_broad_existing_ace(tmp_path: Path) -> None:
    from universal_agent_control_plane.authority_models import AuthorityConfig, AuthorityPolicy

    config = AuthorityConfig(
        state_root=str(tmp_path),
        install_root=str(tmp_path / "install"),
        authority_sid="S-1-5-80-104",
        validator_sid="S-1-5-80-103",
        submitter_sids=["S-1-5-21-101"],
        reviewer_sids=["S-1-5-21-102"],
        validator_toolchain_digest="sha256:" + "0" * 64,
        policy=AuthorityPolicy(version="fixture"),
    )
    native = object.__new__(WindowsSecurity)
    native.api = Mock()
    native.security = Mock()
    native.types = SimpleNamespace(error=OSError)
    native.api.GetCurrentProcessId.return_value = 4242
    native.current_sid = Mock(return_value=config.authority_sid)
    process = Mock()
    native.api.OpenProcess.return_value = process
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    native.security.ConvertStringSidToSid.side_effect = lambda sid: sid
    process_before, process_dacl = _kernel_descriptor(
        "S-1-5-18",
        "S-1-5-18",
        [((0, 0), 0x1F0FFF, config.submitter_sids[0])],
    )
    native.security.GetSecurityInfo.return_value = process_before

    with pytest.raises(AuthorityError, match="broader or different rights"):
        native.configure_authority_query_access(config)

    process.Close.assert_called_once_with()
    native.security.SetSecurityInfo.assert_not_called()
    retained = json.loads((tmp_path / "authority-query-setup.json").read_text(encoding="utf-8"))
    assert retained["status"] == "failed"
    assert "broader or different rights" in retained["error"]


def test_authority_startup_query_setup_rejects_broad_inherited_allowed_ace(tmp_path: Path) -> None:
    from universal_agent_control_plane.authority_models import AuthorityConfig, AuthorityPolicy

    config = AuthorityConfig(
        state_root=str(tmp_path),
        install_root=str(tmp_path / "install"),
        authority_sid="S-1-5-80-104",
        validator_sid="S-1-5-80-103",
        submitter_sids=["S-1-5-21-101"],
        reviewer_sids=["S-1-5-21-102"],
        validator_toolchain_digest="sha256:" + "0" * 64,
        policy=AuthorityPolicy(version="fixture"),
    )
    native = object.__new__(WindowsSecurity)
    native.api = Mock()
    native.security = Mock()
    native.types = SimpleNamespace(error=OSError)
    native.api.GetCurrentProcessId.return_value = 4242
    native.current_sid = Mock(return_value=config.authority_sid)
    process = Mock()
    native.api.OpenProcess.return_value = process
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    native.security.ConvertStringSidToSid.side_effect = lambda sid: sid
    process_before, _ = _kernel_descriptor(
        "S-1-5-18",
        "S-1-5-18",
        [((0, 19), 0x1F0FFF, config.submitter_sids[0])],
    )
    native.security.GetSecurityInfo.return_value = process_before

    with pytest.raises(AuthorityError, match="inherited or flagged ACE"):
        native.configure_authority_query_access(config)

    process.Close.assert_called_once_with()
    native.security.SetSecurityInfo.assert_not_called()
    retained = json.loads((tmp_path / "authority-query-setup.json").read_text(encoding="utf-8"))
    assert retained["status"] == "failed"
    assert "inherited or flagged ACE" in retained["error"]


def test_authority_startup_query_setup_rejects_lost_unrelated_ace_and_owner_change() -> None:
    native = object.__new__(WindowsSecurity)
    before = {
        "owner_sid": "S-1-5-18",
        "group_sid": "S-1-5-18",
        "aces": [
            {"type": 0, "flags": 0, "mask": 0x1F01FF, "sid": "S-1-5-18"},
            {"type": 0, "flags": 0, "mask": 0x1000, "sid": "S-1-5-21-101"},
        ],
    }
    lost_ace = {
        "owner_sid": "S-1-5-18",
        "group_sid": "S-1-5-18",
        "aces": [
            {"type": 0, "flags": 0, "mask": 0x1000, "sid": "S-1-5-21-101"},
        ],
    }
    with pytest.raises(AuthorityError, match="changed beyond exact query ACE additions"):
        native._validate_descriptor_preservation(
            before,
            lost_ace,
            ["S-1-5-21-101"],
            0x1000,
            [],
            "Authority process",
        )

    changed_owner = {
        "owner_sid": "S-1-5-21-101",
        "group_sid": "S-1-5-18",
        "aces": list(before["aces"]),
    }
    with pytest.raises(AuthorityError, match="owner changed"):
        native._validate_descriptor_preservation(
            before,
            changed_owner,
            ["S-1-5-21-101"],
            0x1000,
            [],
            "Authority process",
        )

    changed_group = {
        "owner_sid": "S-1-5-18",
        "group_sid": "S-1-5-21-101",
        "aces": list(before["aces"]),
    }
    with pytest.raises(AuthorityError, match="group changed"):
        native._validate_descriptor_preservation(
            before,
            changed_group,
            ["S-1-5-21-101"],
            0x1000,
            [],
            "Authority process",
        )


def test_authority_startup_query_setup_preserves_unrelated_aces() -> None:
    native = object.__new__(WindowsSecurity)
    before = {
        "owner_sid": "S-1-5-18",
        "group_sid": "S-1-5-18",
        "aces": [
            {"type": 0, "flags": 0, "mask": 0x1F01FF, "sid": "S-1-5-18"},
            {"type": 0, "flags": 0, "mask": 0x1F01FF, "sid": "S-1-5-32-544"},
        ],
    }
    after = {
        "owner_sid": "S-1-5-18",
        "group_sid": "S-1-5-18",
        "aces": [
            {"type": 0, "flags": 0, "mask": 0x1F01FF, "sid": "S-1-5-18"},
            {"type": 0, "flags": 0, "mask": 0x1F01FF, "sid": "S-1-5-32-544"},
            {"type": 0, "flags": 0, "mask": 0x1000, "sid": "S-1-5-21-101"},
        ],
    }
    native._validate_descriptor_preservation(
        before,
        after,
        ["S-1-5-21-101"],
        0x1000,
        ["S-1-5-21-101"],
        "Authority process",
    )


def test_authority_startup_query_setup_records_readback_failure(tmp_path: Path) -> None:
    from universal_agent_control_plane.authority_models import AuthorityConfig, AuthorityPolicy

    config = AuthorityConfig(
        state_root=str(tmp_path),
        install_root=str(tmp_path / "install"),
        authority_sid="S-1-5-80-104",
        validator_sid="S-1-5-80-103",
        submitter_sids=["S-1-5-21-101"],
        reviewer_sids=["S-1-5-21-102"],
        validator_toolchain_digest="sha256:" + "0" * 64,
        policy=AuthorityPolicy(version="fixture"),
    )
    native = object.__new__(WindowsSecurity)
    native.api = Mock()
    native.security = Mock()
    native.types = SimpleNamespace(error=OSError)
    native.api.GetCurrentProcessId.return_value = 4242
    native.current_sid = Mock(return_value=config.authority_sid)
    process = Mock()
    token = Mock()
    native.api.OpenProcess.return_value = process
    native.security.OpenProcessToken.return_value = token
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    native.security.ConvertStringSidToSid.side_effect = lambda sid: sid

    process_before, process_dacl = _kernel_descriptor("S-1-5-18", "S-1-5-18", [])
    process_after, _ = _kernel_descriptor(
        "S-1-5-18",
        "S-1-5-18",
        [((0, 0), 0x1000, config.submitter_sids[0])],
    )
    token_before, token_dacl = _kernel_descriptor("S-1-5-18", "S-1-5-18", [])
    native.security.GetSecurityInfo.side_effect = [
        process_before,
        OSError("fixture readback unavailable"),
    ]

    with pytest.raises(AuthorityError, match="process/token query setup failed"):
        native.configure_authority_query_access(config)

    process.Close.assert_called_once_with()
    retained = json.loads((tmp_path / "authority-query-setup.json").read_text(encoding="utf-8"))
    assert retained["status"] == "failed"
    assert "readback unavailable" in retained["error"]


def test_authority_diagnostic_is_attached_to_every_listener(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    config = Mock(state_root=str(tmp_path))
    native = Mock(spec=WindowsSecurity)
    native.errors.return_value = nullcontext()
    diagnostic = Mock()
    captured = []

    monkeypatch.setattr(windows, "load_config", lambda: config)
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    monkeypatch.setattr(windows, "verify_deployment", Mock())
    monkeypatch.setattr(windows, "AuthorityStore", Mock(return_value=Mock()))
    monkeypatch.setattr(windows, "AuthorityApplication", Mock(return_value=Mock()))
    monkeypatch.setattr(
        windows,
        "_listen",
        lambda _config, _application, channel, _stop, active_diagnostic: (
            captured.append((channel, active_diagnostic))
        ),
    )

    windows.run_authority(threading.Event(), diagnostic)

    assert len(captured) == 3
    assert {channel for channel, _active in captured} == {
        "submission", "reviewer", "validator",
    }
    assert all(active is diagnostic for _channel, active in captured)
    diagnostic.start.assert_called_once_with(tmp_path)
    diagnostic.finish.assert_called_once_with()


def test_authority_startup_runs_query_setup_before_listener_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority_windows as windows

    sequence: list[str] = []
    config = Mock()
    native = Mock(spec=WindowsSecurity)
    native.errors.return_value = nullcontext()
    native.configure_authority_query_access.side_effect = lambda _config: sequence.append("setup")

    monkeypatch.setattr(windows, "load_config", lambda: config)
    monkeypatch.setattr(windows, "WindowsSecurity", Mock(return_value=native))
    monkeypatch.setattr(
        windows,
        "verify_deployment",
        lambda _config, _native, _role, require_identity: sequence.append("verify"),
    )
    monkeypatch.setattr(windows, "AuthorityStore", Mock(return_value=Mock()))
    monkeypatch.setattr(windows, "AuthorityApplication", Mock(return_value=Mock()))

    def listen(_config: Any, _application: Any, _channel: str, _stop: threading.Event) -> None:
        sequence.append("listen")

    monkeypatch.setattr(windows, "_listen", listen)

    stop = threading.Event()
    windows.run_authority(stop)

    assert sequence.index("setup") < sequence.index("listen")


def test_busy_open_expires_without_writing(monkeypatch):
    import universal_agent_control_plane.authority_windows as windows

    native = Mock()
    native.types.error = OSError
    error = OSError()
    error.winerror = 231
    native.file.CreateFile.side_effect = error
    clock = Mock()
    clock.monotonic.side_effect = [0.0, 0.01, 2.0]
    monkeypatch.setattr(windows, "time", clock)
    with pytest.raises(OSError) as caught:
        _request_service(native, Mock(), "submission", {"operation": "status", "candidate_id": "fixture"})
    assert caught.value is error
    assert native.file.CreateFile.call_count == 2
    native.write.assert_not_called()


@pytest.mark.parametrize("code", [2, 231, 5])
def test_only_transient_opens_retry_before_authentication(code):
    native = Mock()
    native.types.error = OSError
    error = OSError()
    error.winerror = code
    native.file.CreateFile.side_effect = [error, Mock()]
    native.verify_server.side_effect = AuthorityError("identity")
    with pytest.raises(OSError if code == 5 else AuthorityError):
        _request_service(native, Mock(), "submission", {"operation": "status", "candidate_id": "fixture"})
    assert native.file.CreateFile.call_count == (1 if code == 5 else 2)
    native.write.assert_not_called()


@pytest.mark.parametrize("flags,mask,descendant", [(11, 1, False), (11, 2, False), (0, 2, True), (0, 4, True)])
def test_protected_tree_checks_future_and_existing_writes(flags, mask, descendant):
    path = MagicMock(spec=Path)
    path.__fspath__.return_value = "fixture"
    path.is_symlink.return_value = False
    path.lstat.return_value.st_file_attributes = 0
    native = object.__new__(WindowsSecurity)
    native.security = Mock()
    descriptor = native.security.GetFileSecurity.return_value
    descriptor.GetSecurityDescriptorOwner.return_value = "owner"
    descriptor.GetSecurityDescriptorControl.return_value = (0 if descendant else 0x1000, 1)
    dacl = descriptor.GetSecurityDescriptorDacl.return_value
    dacl.GetAceCount.return_value = 1
    dacl.GetAce.return_value = ((0, flags), mask, "other")
    native.security.ConvertSidToStringSid.side_effect = lambda sid: sid
    with pytest.raises(AuthorityError, match="rights"):
        native.protected_path(path, {"owner"}, readers={"owner"}, descendant=descendant)
