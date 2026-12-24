"""Transport fixtures are not separate-account Windows service acceptance."""

import json
import os
import sqlite3
import struct
import threading
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from universal_agent_control_plane.authority import AuthorityError
from universal_agent_control_plane.authority_models import MAX_FRAME_BYTES
from universal_agent_control_plane.authority_windows import (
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
    assert deadline_native.file.GetOverlappedResult.call_args.args[2] is True
    for handle in handles:
        handle.Close.assert_called_once()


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
    native.file.CancelIo.assert_not_called()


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
    native.write.assert_not_called()
    native.read.assert_not_called()
    native.file.CreateFile.return_value.Close.assert_called_once()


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
