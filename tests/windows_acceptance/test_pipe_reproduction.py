from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, call

import pytest

import native_probe
import native_service_host
import pipe_reproduction as reproduction

CASES = (
    ("A", "consumer", 0x100003, 0x100003),
    ("B", "consumer", 0x100083, 0x100003),
    ("C", "consumer", 0x100083, 0x100083),
    ("D", "unconfigured", 0x100083, 0x100003),
)


class NativeError(Exception):
    def __init__(self, winerror: int) -> None:
        super().__init__(f"native error {winerror}")
        self.winerror = winerror


def client_native(opens: list[object]) -> SimpleNamespace:
    return SimpleNamespace(
        types=SimpleNamespace(error=NativeError),
        current_sid=Mock(return_value="consumer-sid"),
        file=SimpleNamespace(CreateFile=Mock(side_effect=opens)),
    )


def test_four_cases_use_distinct_grants_and_single_exact_client_opens() -> None:
    first, third = Mock(), Mock()
    native = client_native([first, NativeError(5), third])
    cases = [
        {"case": case, "pipe_name": f"pipe-{case}", "request_mask": request}
        for case, _, _, request in CASES[:3]
    ]
    result = reproduction.run_client(native, cases, "consumer-sid", lambda *_: {"status": "ready"})
    assert [row["open"]["status"] for row in result["attempts"]] == ["opened", "failed", "opened"]
    assert result["attempts"][1]["open"]["winerror"] == 5
    assert native.file.CreateFile.call_args_list == [
        call(f"pipe-{case}", request, 0, None, 3, 0x40000000, None)
        for case, _, _, request in CASES[:3]
    ]
    first.Close.assert_called_once_with()
    third.Close.assert_called_once_with()
    assert all(row["bytes_sent"] == 0 for row in result["attempts"])


def test_client_refuses_wrong_identity_and_does_not_retry_readiness_or_open_failure() -> None:
    native = client_native([NativeError(5)])
    cases = [{"case": "D", "pipe_name": "pipe-D", "request_mask": 0x100003}]
    denied = reproduction.run_client(native, cases, "unconfigured-sid", lambda *_: {"status": "ready"})
    assert not denied["identity_matches"]
    native.file.CreateFile.assert_not_called()
    native.current_sid.return_value = "unconfigured-sid"
    denied = reproduction.run_client(native, cases, "unconfigured-sid", lambda *_: {"status": "ready"})
    assert denied["attempts"][0]["open"]["winerror"] == 5
    native.file.CreateFile.assert_called_once()
    native.file.CreateFile.reset_mock()
    stopped = reproduction.run_client(native, cases, "unconfigured-sid", lambda *_: {"status": "timeout"})
    assert stopped["attempts"][0]["open"]["status"] == "not_attempted"
    native.file.CreateFile.assert_not_called()


def _control_reader_native(payload: bytes) -> tuple[SimpleNamespace, Mock]:
    handle = Mock(name="control-handle")
    native = SimpleNamespace(file=SimpleNamespace(
        CreateFile=Mock(return_value=handle),
        GetFileSize=Mock(return_value=len(payload)),
        ReadFile=Mock(return_value=(0, payload)),
    ))
    return native, handle


def test_control_reader_opens_once_reads_one_complete_object_and_closes() -> None:
    payload = b'{"case_id":"N02-read","mode":"deadline-read"}'
    native, handle = _control_reader_native(payload)

    value = native_service_host.read_control_json(native, Path("authority-control.json"))

    assert value == {"case_id": "N02-read", "mode": "deadline-read"}
    native.file.CreateFile.assert_called_once_with(
        "authority-control.json", 0x80000000, 0x7, None, 3, 0, None,
    )
    native.file.ReadFile.assert_called_once_with(handle, len(payload), None)
    handle.Close.assert_called_once_with()


@pytest.mark.parametrize("failure", ["oversized", "short", "malformed", "not-object", "status", "read"])
def test_control_reader_preserves_validation_and_native_errors_and_closes(failure: str) -> None:
    payload = b'{"case_id":"idle"}'
    native, handle = _control_reader_native(payload)
    expected: type[BaseException]
    message = ""
    if failure == "oversized":
        native.file.GetFileSize.return_value = 2
        expected, message = ValueError, "exceeds 1 bytes"
    elif failure == "short":
        native.file.ReadFile.return_value = (0, payload[:-1])
        expected, message = OSError, "Control read was incomplete"
    elif failure == "malformed":
        native.file.ReadFile.return_value = (0, b"{")
        native.file.GetFileSize.return_value = 1
        expected, message = json.JSONDecodeError, ""
    elif failure == "not-object":
        native.file.ReadFile.return_value = (0, b"[]")
        native.file.GetFileSize.return_value = 2
        expected, message = ValueError, "JSON object"
    elif failure == "status":
        native.file.ReadFile.return_value = (997, payload)
        expected, message = OSError, "native status 997"
    else:
        original = PermissionError(13, "control read denied")
        native.file.ReadFile.side_effect = original
        expected, message = PermissionError, "control read denied"

    with pytest.raises(expected, match=message or None) as caught:
        native_service_host.read_control_json(
            native, Path("authority-control.json"),
            limit=1 if failure == "oversized" else 65536,
        )

    if failure == "read":
        assert caught.value is original
    native.file.CreateFile.assert_called_once()
    assert native.file.ReadFile.call_count <= 1
    handle.Close.assert_called_once_with()


def test_control_reader_preserves_original_error_when_close_fails() -> None:
    native, handle = _control_reader_native(b'{"case_id":"idle"}')
    original = PermissionError(13, "control read denied")
    close_error = OSError(5, "control close denied")
    native.file.ReadFile.side_effect = original
    handle.Close.side_effect = close_error

    with pytest.raises(PermissionError, match="control read denied") as caught:
        native_service_host.read_control_json(native, Path("authority-control.json"))

    assert caught.value is original
    assert caught.value.cleanup_errors == [str(close_error)]
    handle.Close.assert_called_once_with()


def test_control_reader_preserves_close_error_after_successful_read() -> None:
    native, handle = _control_reader_native(b"{}")
    close_error = OSError(5, "control close denied")
    handle.Close.side_effect = close_error

    with pytest.raises(OSError, match="control close denied") as caught:
        native_service_host.read_control_json(native, Path("authority-control.json"))

    assert caught.value is close_error


def test_control_reader_deadline_closes_without_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    native, handle = _control_reader_native(b"{}")
    monkeypatch.setattr(native_service_host.time, "monotonic", Mock(side_effect=[1.0, 1.1]))

    with pytest.raises(TimeoutError, match="deadline expired before reading"):
        native_service_host.read_control_json(
            native, Path("authority-control.json"), timeout=0.05,
        )

    native.file.GetFileSize.assert_not_called()
    native.file.ReadFile.assert_not_called()
    handle.Close.assert_called_once_with()


@pytest.mark.parametrize(
    ("case_id", "mode"),
    [
        ("N01-normal", "normal"),
        ("N01-fallback", "fallback"),
        ("N02-read", "deadline-read"),
        ("N02-write", "deadline-write"),
    ],
)
def test_observer_plan_is_the_shared_control_reader_for_remaining_cases(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    case_id: str,
    mode: str,
) -> None:
    monkeypatch.setattr(native_service_host.production.WindowsSecurity, "__init__", lambda self: None)
    control = tmp_path / "authority-control.json"
    control.write_text("{}", encoding="utf-8")
    native = object()
    observer = native_service_host.Observer(control, Mock())
    observer.native = native
    plan = {"case_id": case_id, "mode": mode}
    reader = Mock(return_value=plan)
    monkeypatch.setattr(native_service_host, "read_control_json", reader)

    assert observer.plan() == plan
    assert observer.plan() == plan
    reader.assert_called_once_with(native, control)


def test_observer_refreshes_a_complete_stale_snapshot_without_retry(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    control = tmp_path / "authority-control.json"
    replacement = tmp_path / "authority-control.next.json"
    control.write_text('{"generation":0}', encoding="utf-8")
    replacement.write_text('{"generation":1}', encoding="utf-8")
    monkeypatch.setattr(native_service_host.production.WindowsSecurity, "__init__", lambda self: None)
    observer = native_service_host.Observer(control, Mock())
    calls = 0

    def reader(_native: object, _path: Path) -> dict[str, int]:
        nonlocal calls
        calls += 1
        if calls == 1:
            replacement.replace(control)
            return {"generation": 0}
        return {"generation": 1}

    monkeypatch.setattr(native_service_host, "read_control_json", reader)
    monkeypatch.setattr(observer, "native", object())

    assert observer.plan() == {"generation": 0}
    assert calls == 1
    assert observer.plan() == {"generation": 1}
    assert observer.plan() == {"generation": 1}
    assert calls == 2


@pytest.mark.parametrize("function", ["release_io_handle", "_close_pending_io"])
def test_observer_records_confirmed_immediate_and_deferred_handle_closure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, function: str,
) -> None:
    monkeypatch.setattr(native_service_host.production.WindowsSecurity, "__init__", lambda self: None)
    observer = native_service_host.Observer(tmp_path / "control.json", Mock())
    observer.plan = Mock(return_value={"case_id": "N02-write"})
    observer.record = Mock()
    handle = Mock()
    frame = SimpleNamespace(
        f_code=SimpleNamespace(
            co_filename=native_service_host.production.__file__,
            co_name=function,
        ),
        f_locals=(
            {"handle": handle}
            if function == "release_io_handle"
            else {"pending": SimpleNamespace(handle=handle)}
        ),
    )
    native_close = Mock()
    native_close.__name__ = "Close"
    native_close.__self__ = handle

    observer.profile(frame, "c_return", native_close)

    assert observer.record.call_args_list[-1].args == ("connection_closed",)
    assert observer.record.call_args_list[-1].kwargs == {
        "case_id": "N02-write", "code_references_unchanged": True,
    }


@pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and atomic replacement required")
def test_default_python_reader_blocks_atomic_replacement(
    tmp_path: Path,
) -> None:
    control = tmp_path / "authority-control.json"
    replacement = tmp_path / "authority-control.next.json"
    control.write_text('{"generation":0}', encoding="utf-8")
    replacement.write_text('{"generation":1}', encoding="utf-8")

    with control.open("r", encoding="utf-8") as held:
        held.read(1)
        with pytest.raises(PermissionError):
            replacement.replace(control)


@pytest.mark.skipif(os.name != "nt", reason="Windows atomic replacement required")
def test_observer_reads_complete_generations_between_atomic_replacements(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    control = tmp_path / "authority-control.json"
    control.write_text('{"generation":0}', encoding="utf-8")
    native = native_service_host.production.WindowsSecurity()
    observer = native_service_host.Observer(control, Mock())
    observer.native = native
    reader = native_service_host.read_control_json
    calls = 0

    def counted_reader(reader_native: object, path: Path) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return reader(reader_native, path)

    monkeypatch.setattr(native_service_host, "read_control_json", counted_reader)
    generations = [observer.plan()["generation"]]
    assert observer.plan()["generation"] == 0 and calls == 1
    for generation in range(1, 5):
        replacement = tmp_path / f"authority-control-{generation}.json"
        replacement.write_text(
            json.dumps({"generation": generation}), encoding="utf-8",
        )
        replacement.replace(control)
        generations.append(observer.plan()["generation"])
        assert observer.plan()["generation"] == generation

    assert generations == [0, 1, 2, 3, 4]
    assert calls == 5


@pytest.mark.parametrize("failure", ["none", "open", "initial", "write", "flush", "close", "receipt"])
def test_controlled_trace_single_open_and_shutdown(monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    monkeypatch.setattr(native_service_host.production.WindowsSecurity, "__init__", lambda self: None)
    output = Mock()
    stream = Mock()
    stream.write.side_effect = len
    denial = PermissionError(13, "denied")
    output.open.side_effect = [denial if failure == "open" else stream, denial]
    if failure == "initial":
        stream.write.side_effect = denial
    if failure == "receipt":
        output.with_suffix.return_value.write_text.side_effect = denial
    observer = native_service_host.Observer(Path("unused"), output)
    hooks = (threading.gettrace(), threading.getprofile(), sys.gettrace(), sys.getprofile())

    def host(role: str) -> None:
        assert role == "authority"
        if failure in {"write", "flush", "close"}:
            getattr(stream, failure).side_effect = denial
        observer.record("listener_event")
        if failure != "none":
            raise RuntimeError("original listener failure")

    dispatch = Mock(side_effect=host)
    monkeypatch.setattr(native_service_host.production, "_service_host", dispatch)
    if failure in {"open", "initial"}:
        with pytest.raises(OSError):
            observer.run()
        dispatch.assert_not_called()
    elif failure == "none":
        observer.run()
        assert [json.loads(c.args[0])["event"] for c in stream.write.call_args_list] == [
            "observer_installed", "listener_event"]
        assert stream.flush.call_count == 2
    else:
        with pytest.raises(RuntimeError, match="original listener failure"):
            observer.run()
    assert hooks == (threading.gettrace(), threading.getprofile(), sys.gettrace(), sys.getprofile())
    output.open.assert_called_once_with("x", encoding="utf-8")
    assert stream.close.call_count == int(failure != "open")
    status = json.loads(output.with_suffix.return_value.write_text.call_args.args[0])
    assert status["pid"] == os.getpid()
    if failure not in {"none", "receipt"}:
        assert status["complete"] is False
        assert status["errors"]["write" if failure == "initial" else failure]["errno"] == 13
    elif failure == "none":
        assert status["complete"] is True and status["errors"] == {}


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_controlled_trace_receipt(runtime: str) -> None:
    if not shutil.which(runtime):
        pytest.skip("PowerShell unavailable")
    script = Path(__file__).resolve().parents[2] / "scripts/windows_acceptance/Invoke-UacpWindowsAcceptance.ps1"
    command = r"""
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:TRACE_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw $errors[0] }
$fn = $ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Assert-UacpTraceReceipt'
}
. ([scriptblock]::Create($fn.Extent.Text))
Assert-UacpTraceReceipt ('{"pid":42,"complete":true,"errors":{}}' | ConvertFrom-Json) 42
foreach ($json in @('{}', '{"pid":43,"complete":true,"errors":{}}',
    '{"pid":42,"complete":false,"errors":{}}', '{"pid":42,"complete":true,"errors":{"close":{}}}',
    '{"pid":42,"complete":"true","errors":{}}')) {
    try { Assert-UacpTraceReceipt ($json | ConvertFrom-Json) 42 }
    catch { continue }
    throw "Accepted invalid receipt $json"
}
exit 0
"""
    subprocess.run([runtime, "-NoProfile", "-NonInteractive", "-Command", command],
                   env={**os.environ, "TRACE_SCRIPT": str(script)}, check=True, timeout=30)


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", ["complete", "trace", "acl", "receipt"])
def test_controlled_trace_artifacts_are_collected_independently(runtime: str, mode: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    script = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    command = r"""
$ErrorActionPreference = 'Stop'
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:TRACE_SCRIPT,[ref]$tokens,[ref]$errors)
foreach ($name in @('Assert-UacpTraceReceipt','Copy-UacpControlledTraceEvidence')) {
    $fn=@($ast.EndBlock.Statements | Where-Object {
        $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq $name
    })
    if ($fn.Count -ne 1) { throw "Function missing: $name" }
    . ([scriptblock]::Create($fn[0].Extent.Text))
}
$global:aclCalls=0
function Copy-Item {
    param($LiteralPath,$Destination,$ErrorAction)
    if (($env:TRACE_MODE -eq 'trace' -and $Destination -like '*controlled-trace.jsonl') -or
        ($env:TRACE_MODE -eq 'receipt' -and $Destination -like '*controlled-trace-status.json')) {
        throw "copy denied for $Destination"
    }
}
function Get-Acl {
    param($LiteralPath,$ErrorAction)
    $global:aclCalls++
    if ($env:TRACE_MODE -eq 'acl') { throw 'descriptor denied' }
    return [pscustomobject]@{Sddl='O:BAG:SYD:(A;;GA;;;SY)'}
}
function Write-UacpJson { param($Path,$Value) }
function Get-Content {
    param($LiteralPath,[switch]$Raw,$ErrorAction)
    return '{"pid":42,"complete":true,"errors":{}}'
}
$result=Copy-UacpControlledTraceEvidence -TracePath 'authority\trace.jsonl' `
    -EvidenceRoot 'evidence' -ExpectedPid 42
@{result=$result;aclCalls=$global:aclCalls} | ConvertTo-Json -Depth 8 -Compress
"""
    encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "TRACE_SCRIPT": str(script), "TRACE_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    evidence = receipt["result"]
    assert receipt["aclCalls"] == 1
    assert evidence["complete"] is (mode == "complete")
    assert evidence["trace_retained"] is (mode != "trace")
    assert evidence["acl_retained"] is (mode != "acl")
    assert evidence["status_retained"] is (mode != "receipt")
    if mode != "complete":
        assert evidence["errors"]


def test_readiness_trace_retains_each_exact_wait_and_original_error() -> None:
    native = SimpleNamespace(
        types=SimpleNamespace(error=NativeError),
        pipe=SimpleNamespace(WaitNamedPipe=Mock(side_effect=[NativeError(2), None])),
    )
    calls = []
    outcome = native_probe._wait_for_pipe(native, "pipe-A", calls)
    assert outcome["status"] == "ready"
    assert [item["status"] for item in calls] == ["failed", "ready"]
    assert calls[0]["winerror"] == 2
    assert all(item["name"] == "pipe-A" and 0 < item["timeout_milliseconds"] <= 250 for item in calls)
    assert [item["timeout_milliseconds"] for item in calls] == [
        item.args[1] for item in native.pipe.WaitNamedPipe.call_args_list
    ]


def test_client_publishes_completed_attempts_before_a_later_unexpected_failure() -> None:
    native = client_native([Mock()])
    cases = [
        {"case": "A", "pipe_name": "pipe-A", "request_mask": 0x100003},
        {"case": "B", "pipe_name": "pipe-B", "request_mask": 0x100003},
    ]
    snapshots = []
    wait = Mock(side_effect=[{"status": "ready"}, ValueError("unexpected failure")])
    with pytest.raises(ValueError, match="unexpected failure"):
        reproduction.run_client(
            native, cases, "consumer-sid", wait,
            lambda value: snapshots.append(copy.deepcopy(value)),
        )
    assert snapshots[0]["attempts"][0]["open"]["status"] == "opened"
    assert len(snapshots[-1]["attempts"]) == 2
    assert snapshots[-1]["attempts"][1]["open"]["status"] == "not_attempted"


def server_native(label_error: bool = False) -> SimpleNamespace:
    acl, descriptor, attributes = Mock(), Mock(), SimpleNamespace()
    pipe, event = Mock(), Mock()
    native = SimpleNamespace(
        security=SimpleNamespace(
            ACL=Mock(return_value=acl), SECURITY_DESCRIPTOR=Mock(return_value=descriptor),
            ConvertStringSidToSid=Mock(side_effect=lambda sid: sid),
            GetSecurityInfo=Mock(side_effect=["dacl", NativeError(5) if label_error else "label"]),
        ),
        types=SimpleNamespace(error=NativeError, SECURITY_ATTRIBUTES=Mock(return_value=attributes),
                              OVERLAPPED=lambda: SimpleNamespace(hEvent=None)),
        pipe=SimpleNamespace(CreateNamedPipe=Mock(return_value=pipe), ConnectNamedPipe=Mock(return_value=997)),
        event=SimpleNamespace(CreateEvent=Mock(return_value=event), WaitForSingleObject=Mock(return_value=0)),
        file=SimpleNamespace(CancelIo=Mock(), GetOverlappedResult=Mock(return_value=0)),
        _dacl_descriptor_snapshot=Mock(return_value={"aces": ["actual"]}),
        _mandatory_label_snapshot=Mock(return_value={"status": "unavailable", "labels": []}),
    )
    return native


@pytest.mark.parametrize("case,role,allow,request_mask", CASES)
def test_server_grants_only_discovered_service_and_consumer_and_queries_pipe_security(
    case: str, role: str, allow: int, request_mask: int,
) -> None:
    assert role == ("unconfigured" if case == "D" else "consumer")
    assert request_mask == (0x100083 if case == "C" else 0x100003)
    native = server_native()
    row, handles = reproduction.start_server_case(
        native, {"case": case, "pipe_name": "pipe-" + case, "allow_mask": allow},
        "service-sid", "consumer-sid",
    )
    assert native.security.ACL().AddAccessAllowedAce.call_args_list == [
        call(2, 0x1F01FF, "service-sid"), call(2, allow, "consumer-sid"),
    ]
    assert native.security.GetSecurityInfo.call_args_list == [
        call(native.pipe.CreateNamedPipe.return_value, 6, 0x7),
        call(native.pipe.CreateNamedPipe.return_value, 6, 0x10),
    ]
    assert row["security_object_type"] == 6
    assert native.pipe.CreateNamedPipe.call_args.args[:7] == (
        "pipe-" + case, 0x40080003, 0x8, 1, 65536, 65536, 5000,
    )
    assert row["label"]["status"] == "unavailable"
    assert row["connect"] == {"status": "pending_or_connected", "return_value": 997}
    reproduction.close_server_case(native, row, handles)
    assert [item["status"] for item in row["close"]] == ["closed", "closed"]
    native.pipe.CreateNamedPipe.return_value.Close.assert_called_once()
    native.event.CreateEvent.return_value.Close.assert_called_once()


def test_server_preserves_label_query_failure_and_closes_handles() -> None:
    native = server_native(label_error=True)
    row, handles = reproduction.start_server_case(
        native, {"case": "B", "pipe_name": "pipe-B", "allow_mask": 0x100083},
        "service-sid", "consumer-sid",
    )
    assert row["dacl"]["status"] == "observed"
    assert row["label"]["winerror"] == 5
    reproduction.close_server_case(native, row, handles)
    assert len(row["close"]) == 2


def test_server_preserves_dacl_query_error_and_still_queries_label() -> None:
    native = server_native()
    native.security.GetSecurityInfo.side_effect = [NativeError(87), "label"]
    row, handles = reproduction.start_server_case(
        native, {"case": "B", "pipe_name": "pipe-B", "allow_mask": 0x100083},
        "service-sid", "consumer-sid",
    )
    assert row["dacl"]["status"] == "failed"
    assert row["dacl"]["winerror"] == 87
    assert row["label"]["status"] == "unavailable"
    assert native.security.GetSecurityInfo.call_count == 2
    reproduction.close_server_case(native, row, handles)


def test_server_retains_created_handle_when_event_setup_fails() -> None:
    native = server_native()
    native.event.CreateEvent.side_effect = NativeError(87)
    row, handles = reproduction.start_server_case(
        native, {"case": "A", "pipe_name": "pipe-A", "allow_mask": 0x100003},
        "service-sid", "consumer-sid",
    )
    assert row["create"]["status"] == "created"
    assert row["setup_error"]["winerror"] == 87
    reproduction.close_server_case(native, row, handles)
    native.pipe.CreateNamedPipe.return_value.Close.assert_called_once()


def test_server_does_not_close_pending_overlapped_handles_after_bounded_wait() -> None:
    native = server_native()
    native.event.WaitForSingleObject.return_value = 258
    row, handles = reproduction.start_server_case(
        native, {"case": "A", "pipe_name": "pipe-A", "allow_mask": 0x100003},
        "service-sid", "consumer-sid",
    )
    reproduction.close_server_case(native, row, handles)
    assert row["cancel"] == {"status": "wait_failed", "wait_timeout_milliseconds": 2000, "wait": 258}
    assert row["close"] == [{"handle": "pipe_and_event", "status": "deferred_to_process_exit"}]
    native.pipe.CreateNamedPipe.return_value.Close.assert_not_called()


def test_deferred_io_is_retained_until_completion_and_preserves_cancellation_error() -> None:
    native = server_native()
    native.file.CancelIo.side_effect = NativeError(5)
    released = threading.Event()
    waiting = threading.Event()

    def wait(_event: object, timeout: int) -> int:
        assert timeout == 2000
        waiting.set()
        return 0 if released.wait(2) else 258

    native.event.WaitForSingleObject.side_effect = wait
    native.file.GetOverlappedResult.side_effect = NativeError(995)
    row, handles = reproduction.start_server_case(
        native, {"case": "A", "pipe_name": "pipe-A", "allow_mask": 0x100003},
        "service-sid", "consumer-sid",
    )
    assert reproduction.close_server_case(native, row, handles) is False
    snapshots = [copy.deepcopy(row)]
    worker = threading.Thread(
        target=reproduction.keep_deferred_io,
        args=(native, [(row, handles)], lambda: snapshots.append(copy.deepcopy(row))),
    )
    worker.start()
    try:
        assert waiting.wait(5)
        assert worker.is_alive()
        native.pipe.CreateNamedPipe.return_value.Close.assert_not_called()
        native.event.CreateEvent.return_value.Close.assert_not_called()
    finally:
        released.set()
        worker.join(timeout=5)
    assert not worker.is_alive()
    assert snapshots[0]["cancel"]["winerror"] == 5
    assert snapshots[-1]["close"][0]["status"] == "deferred_to_process_exit"
    assert snapshots[-1]["deferred_completion"]["winerror"] == 995
    native.pipe.CreateNamedPipe.return_value.Close.assert_called_once()
    native.event.CreateEvent.return_value.Close.assert_called_once()


def test_pending_io_is_not_closed_when_completion_cannot_be_collected() -> None:
    native = server_native()
    native.file.GetOverlappedResult.side_effect = NativeError(996)
    row, handles = reproduction.start_server_case(
        native, {"case": "A", "pipe_name": "pipe-A", "allow_mask": 0x100003},
        "service-sid", "consumer-sid",
    )
    assert reproduction.close_server_case(native, row, handles) is False
    assert row["io_completion"]["winerror"] == 996
    assert row["close"][0]["status"] == "deferred_to_process_exit"
    native.pipe.CreateNamedPipe.return_value.Close.assert_not_called()
    native.event.CreateEvent.return_value.Close.assert_not_called()


def test_unknown_connect_return_is_treated_as_pending_until_confirmed() -> None:
    native = server_native()
    native.pipe.ConnectNamedPipe.return_value = None
    native.event.WaitForSingleObject.return_value = 258
    row, handles = reproduction.start_server_case(
        native, {"case": "A", "pipe_name": "pipe-A", "allow_mask": 0x100003},
        "service-sid", "consumer-sid",
    )
    assert reproduction.close_server_case(native, row, handles) is False
    assert row["close"][0]["status"] == "deferred_to_process_exit"
    native.pipe.CreateNamedPipe.return_value.Close.assert_not_called()
    native.event.CreateEvent.return_value.Close.assert_not_called()


@pytest.mark.parametrize("filename", ["native_probe.py", "native_service_host.py"])
def test_helpers_import_from_protected_directory_in_isolated_python(filename: str) -> None:
    path = Path(__file__).with_name(filename)
    code = (
        "import pathlib,sys; p=pathlib.Path(sys.argv[1]); "
        "assert str(p.parent) not in sys.path; "
        "exec(compile(p.read_bytes(),str(p),'exec'),"
        "{'__name__':'isolated_fixture','__file__':str(p)})"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, str(path)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_probe_lazily_imports_reproduction_from_its_protected_directory() -> None:
    path = Path(__file__).with_name("native_probe.py")
    code = (
        "import pathlib,sys,types; p=pathlib.Path(sys.argv[1]); "
        "ns={'__name__':'isolated_fixture','__file__':str(p)}; "
        "exec(compile(p.read_bytes(),str(p),'exec'),ns); "
        "assert 'pipe_reproduction' not in sys.modules; "
        "ns['WindowsSecurity']=lambda: types.SimpleNamespace(current_sid=lambda:'consumer'); "
        "result=ns['perform']({'action':'four_case_reproduction','progress_path':'unused',"
        "'cases':[],'expected_sid':'consumer'}); "
        "assert result['diagnostic']['identity_matches']; "
        "assert pathlib.Path(sys.modules['pipe_reproduction'].__file__).resolve().parent == p.parent"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, str(path)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("fail", [False, True])
@pytest.mark.parametrize("deferred", [False, True])
@pytest.mark.parametrize("retention_failure", [False, True])
def test_service_host_preserves_cases_and_closes_created_handles(
    monkeypatch: pytest.MonkeyPatch, fail: bool, deferred: bool, retention_failure: bool,
) -> None:
    plan = {
        "service_sid": "service", "consumer_sid": "consumer",
        "cases": [{"case": case, "pipe_name": "pipe-" + case, "allow_mask": allow}
                  for case, _, allow, _ in CASES],
    }
    reads = iter([json.dumps(plan), json.dumps({"action": "release"})])
    reports = []
    monkeypatch.setattr(
        native_service_host, "read_control_json",
        lambda *_args, **_kwargs: json.loads(next(reads)),
    )
    def write_report(_path: Path, content: str, **_kwargs: Any) -> None:
        report = json.loads(content)
        reports.append(report)
        if retention_failure and report["phase"] == "closed":
            raise OSError("report retention failed")

    monkeypatch.setattr(Path, "write_text", write_report)
    monkeypatch.setattr(Path, "replace", lambda _path, target: target)
    monkeypatch.setattr(native_service_host, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(native_service_host.production, "INSTALL_ROOT", Path(__file__).resolve().parent)
    native = object()
    monkeypatch.setattr(native_service_host.production, "WindowsSecurity", lambda: native)
    monkeypatch.setattr(native_probe, "_token", lambda: {"sid": "service", "pid": 42})
    created = []
    closed = []

    def create(
        _native: object, case: dict[str, Any], _service: str, _consumer: str,
    ) -> tuple[dict[str, Any], list[tuple[str, Any]]]:
        if fail and case["case"] == "B":
            raise ValueError("server fixture failure")
        row = {"case": case["case"], "close": []}
        created.append(row)
        return row, [("pipe", object())]

    def close(_native: object, row: dict[str, Any], _handles: list[tuple[str, Any]]) -> bool:
        closed.append(row["case"])
        is_deferred = deferred and row["case"] == "A"
        row["close"].append({"status": "deferred_to_process_exit" if is_deferred else "closed"})
        return not is_deferred

    monkeypatch.setattr(reproduction, "start_server_case", create)
    monkeypatch.setattr(reproduction, "close_server_case", close)
    retained = []

    def keep(_native: object, resources: list[Any], _publish: object) -> None:
        assert reports[-1]["phase"] == "closed"
        retained.extend(resources)

    monkeypatch.setattr(reproduction, "keep_deferred_io", keep)
    framework = type("ServiceFramework", (), {"__init__": lambda self, args: None})
    manager = SimpleNamespace(Initialize=Mock(), PrepareToHostSingle=Mock())
    manager.StartServiceCtrlDispatcher = lambda: manager.PrepareToHostSingle.call_args.args[0]([]).SvcDoRun()
    monkeypatch.setitem(sys.modules, "servicemanager", manager)
    monkeypatch.setitem(sys.modules, "win32serviceutil", SimpleNamespace(ServiceFramework=framework))
    monkeypatch.setattr(
        sys, "argv",
        ["native_service_host.py", "pipe_reproduction", "--control", "control.json", "--output", "output.json"],
    )
    if retention_failure:
        with pytest.raises(OSError, match="report retention failed"):
            native_service_host.main()
    else:
        native_service_host.main()
    assert closed == [row["case"] for row in created]
    assert reports[-1]["phase"] == "closed"
    assert [row["case"] for row, _handles in retained] == (["A"] if deferred else [])
    if fail:
        assert reports[-1]["errors"][0]["detail"] == "server fixture failure"
        assert closed == ["A"]
    else:
        assert [row["phase"] for row in reports] == ["ready", "closed"]
        assert closed == ["A", "B", "C", "D"]


@pytest.mark.parametrize("fail", [False, True])
@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_powershell_mode_uses_existing_launchers_and_retains_failures(fail: bool, runtime: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
class UacpAcceptanceNative {
    static [void] Configure([string]$name, [string]$command) { }
    static [object] WatchProcessExit([int]$processId) { return @{ pid=$processId } }
    static [object] State([string]$name) { return @{ pid=42; state=4 } }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw $errors[0] }
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Invoke-UacpFourCaseReproduction' }
. ([scriptblock]::Create($fn.Extent.Text))
$Script:Nonce='fixture'; $Script:PlanRoot='P'; $Script:ScratchRoot='S'
$Script:Python='python'; $Script:HelperRoot='H'; $EvidenceRoot='E'
$Script:Identities=@{ authority='service'; consumer='consumer'; unconfigured='other' }
$Script:Calls=@(); $Script:Writes=@()
function Write-UacpJson { param($Path,$Value) $Script:Writes += $Value }
function Start-UacpService { param($Name) return @{ pid=42; state=4 } }
function Wait-UacpFourCaseReport {
    param($Path,$Phase)
    if ($Phase -eq 'ready') { return @{ phase='ready'; token=@{ sid='service'; pid=42 } } }
    return @{ phase='closed' }
}
function Invoke-UacpProbe {
    param($Role,$Plan)
    $Script:Calls += @{ role=$Role; cases=$Plan.cases; expected=$Plan.expected_sid }
    if ($env:REPRO_FAIL -eq 'true' -and $Role -eq 'unconfigured') { throw 'original failure' }
    return @{ token=@{ sid=$Plan.expected_sid }; data=@{ diagnostic=@{ attempts=@() } } }
}
$caught=$null
try { Invoke-UacpFourCaseReproduction } catch { $caught=$_.Exception.Message }
@{ calls=$Script:Calls; report=$Script:FourCaseReport; caught=$caught; writes=$Script:Writes.Count } | ConvertTo-Json -Depth 30 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    import os
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "REPRO_FAIL": str(fail).lower()},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    data = json.loads(result.stdout)
    assert [item["role"] for item in data["calls"]] == ["consumer", "unconfigured"]
    assert [[case["case"] for case in item["cases"]] for item in data["calls"]] == [["A", "B", "C"], ["D"]]
    assert [(case["allow_mask"], case["request_mask"]) for case in data["report"]["cases"]] == [
        (allow, request) for _, _, allow, request in CASES
    ]
    assert len({case["pipe_name"] for case in data["report"]["cases"]}) == 4
    assert data["report"]["server_final"]["phase"] == "closed"
    assert data["report"]["acceptance_verdict"] == "not evaluated"
    if fail:
        assert "original failure" in data["caught"]
        assert len(data["report"]["clients"]) == 1
        assert data["report"]["errors"]
    else:
        assert data["caught"] is None
        assert len(data["report"]["clients"]) == 2


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_powershell_mode_does_not_run_or_finalize_acceptance(runtime: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw $errors[0] }
$branches=@($ast.FindAll({
    param($node)
    $node -is [System.Management.Automation.Language.IfStatementAst] -and
    $node.Clauses.Count -eq 1 -and $node.Clauses[0].Item1.Extent.Text -eq '$FourCaseReproduction' -and
    $null -ne $node.ElseClause
},$true))
$runner=@($branches | Where-Object { $_.Clauses[0].Item2.Extent.Text -match 'Invoke-UacpFourCaseReproduction' })
$finalizer=@($branches | Where-Object { $_.ElseClause.Extent.Text -match 'Save-UacpFinalEvidence' })
if ($runner.Count -ne 1 -or $finalizer.Count -ne 1) { throw 'Diagnostic and acceptance branches are not isolated' }
if ($runner[0].Clauses[0].Item2.Extent.Text -match 'Invoke-UacpProbe|Add-UacpObservation' -or
    $runner[0].ElseClause.Extent.Text -notmatch 'P05-consumer' -or
    $finalizer[0].Clauses[0].Item2.Extent.Text -match 'Save-UacpFinalEvidence') {
    throw 'Acceptance logic is reachable through the diagnostic branch'
}
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    import os
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator)},
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", ["exited", "timeout", "wait_error", "mismatch", "close_failure", "missing"])
def test_powershell_exit_witness_reports_wait_and_handle_closure(runtime: str, mode: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
class FakeWitness {
    [int]$pid = 42
    [int] Wait([int]$milliseconds) {
        if ($milliseconds -ne 30000) { throw 'Incorrect deadline' }
        if ($env:WITNESS_MODE -eq 'timeout') { return 258 }
        if ($env:WITNESS_MODE -eq 'wait_error') { throw 'wait failed' }
        return 0
    }
    [void] Dispose() {
        if ($env:WITNESS_MODE -eq 'close_failure') { throw 'close failed' }
    }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Complete-UacpFourCaseExitWitness' }
. ([scriptblock]::Create($fn.Extent.Text))
$witness=if ($env:WITNESS_MODE -eq 'missing') { $null } else { [FakeWitness]::new() }
if ($env:WITNESS_MODE -eq 'mismatch') { $witness.pid=43 }
Complete-UacpFourCaseExitWitness -Witness $witness -ExpectedPid 42 | ConvertTo-Json -Depth 10 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    import os
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "WITNESS_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout)
    assert evidence["pid"] == 42
    assert evidence["access"] == 0x100000
    if mode == "exited":
        assert evidence["status"] == "exited"
        assert evidence["handle_close"] == "closed"
    elif mode == "close_failure":
        assert evidence["status"] == "exited"
        assert evidence["handle_close"] == "failed"
        assert evidence["errors"]
    else:
        assert evidence["status"] == "not_confirmed"
        assert evidence["handle_close"] == ("not_acquired" if mode == "missing" else "closed")
        if mode == "wait_error":
            assert "wait failed" in evidence["errors"][0]


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize(
    "state", ["confirmed", "unconfirmed", "child_alive", "missing_snapshot", "trace_incomplete"],
)
@pytest.mark.parametrize("diagnostic", [False, True])
def test_cleanup_retains_owned_resources_without_exit_confirmation(runtime: str, state: str, diagnostic: bool) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
class UacpAcceptanceNative {
    static [void] Remove([string]$name) { $global:deleted.Add("service:$name") }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$main=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.TryStatementAst] -and
    $_.Body.Extent.Text -like '*Test-UacpExecutionAdmission -ReviewedSha*'
})[0]
$statements=@($main.Finally.Statements)
$start=-1; $end=-1
for ($i=0; $i -lt $statements.Count; $i++) {
    if ($statements[$i].Extent.Text -eq '$retainOwnedResources = $false') { $start=$i }
    if ($start -ge 0 -and $statements[$i].Extent.Text -like 'if ($Script:AdmissionPassed -and $Script:EvidenceInitialized)*') { $end=$i-1; break }
}
if ($start -lt 0 -or $end -lt $start) { throw 'Cleanup statements missing' }
$code=($statements[$start..$end] | ForEach-Object { $_.Extent.Text }) -join "`n"
$global:deleted=[System.Collections.Generic.List[string]]::new()
$Script:Journal=@{services=@(@{name='UACPAuthority';created=$true});users=@(@{name='owned-user';role='consumer';sid='user-sid';created=$true});roots=@(@{path='owned-root';created=$true})}
$Script:Identities=@{authority='service-sid'}
$Script:Credentials=@{}
$InitialSubmissionDiagnostic=($env:CASE_STATE -eq 'missing_snapshot')
$Script:AdmissionPassed=$true; $Script:EvidenceInitialized=$true; $Script:StateRoot='owned-root'
$Script:ScratchRoot='owned-root'
$Script:TracePath=if ($env:CASE_STATE -eq 'trace_incomplete') { 'owned-root\authority\trace.jsonl' } else { $null }
$traceEvidence=@{complete=($env:CASE_STATE -ne 'trace_incomplete');status_path='owned-root\authority\trace.status.json'}
$initialDiagnostic=@{after_stop=@{retained=$null}}
$FourCaseReproduction=($env:DIAGNOSTIC -eq 'true'); $witnessPid=42
$cleanup=@{resources=@();errors=@();service_errors=@();resource_errors=@();processes=@();diagnostic_service_exit=@{pid=42;status='exited';handle_close='closed'}}
if ($env:CASE_STATE -eq 'unconfirmed') {
    $cleanup.diagnostic_service_exit.status='not_confirmed'
    $cleanup.service_errors=@('service exit not witnessed')
}
if ($env:CASE_STATE -eq 'child_alive') { $cleanup.processes=@(@{exited=$false}) }
$WarningPreference='SilentlyContinue'
function Get-Service { return $null }
function Get-LocalUser { param($Name,$ErrorAction) if ($global:deleted -notcontains 'user') { return @{ SID=@{Value='user-sid'} } } }
function Remove-LocalUser { $global:deleted.Add('user') }
function Get-Item { return @{Attributes=0} }
function Get-ChildItem { return @() }
function Remove-Item { $global:deleted.Add('root') }
function Test-Path { return $false }
function Invoke-CleanupFixture {
    [CmdletBinding(SupportsShouldProcess)]
    param()
    . ([scriptblock]::Create($code))
}
Invoke-CleanupFixture -Confirm:$false
@{resources=$cleanup.resources;errors=$cleanup.errors;deleted=@($global:deleted)} | ConvertTo-Json -Depth 10 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    import os
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "CASE_STATE": state,
             "DIAGNOSTIC": str(diagnostic).lower()},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout)
    if state == "confirmed":
        assert sorted(evidence["deleted"]) == ["root", "service:UACPAuthority", "user"]
        assert not evidence["errors"]
    elif state in {"missing_snapshot", "trace_incomplete"}:
        assert sorted(evidence["deleted"]) == ["service:UACPAuthority", "user"]
        retained = [item for item in evidence["resources"] if item.get("path") == "owned-root"]
        expected_reason = (
            "diagnostic_snapshot_not_retained"
            if state == "missing_snapshot"
            else "controlled_trace_evidence_incomplete"
        )
        assert retained[0]["reason"] == expected_reason
        assert evidence["errors"]
    else:
        assert evidence["deleted"] == []
        assert evidence["errors"]
        assert len(evidence["resources"]) == 3
        assert all(item["disposition"] == "retained" and item["created"] for item in evidence["resources"])
        assert any(item.get("sid") == "user-sid" and item.get("name") == "owned-user" for item in evidence["resources"])
        assert any(item.get("sid") == "service-sid" for item in evidence["resources"])
        assert any(item.get("path") == "owned-root" for item in evidence["resources"])


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_diagnostic_service_stop_uses_nonblocking_request(runtime: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
class UacpAcceptanceNative {
    static [object] State([string]$name) { return @{pid=0;state=1} }
}
class FakeService {
    [string]$Status='Running'
    [void] WaitForStatus([string]$status,[timespan]$timeout) {
        if ($status -ne 'Stopped' -or $timeout.TotalSeconds -le 0 -or $timeout.TotalSeconds -gt 30) { throw 'Incorrect stop deadline' }
    }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Stop-UacpService' }
. ([scriptblock]::Create($fn.Extent.Text))
$Script:ServiceWitnesses=@{}
function Get-Service { return [FakeService]::new() }
function Stop-Service {
    param([string]$Name,[switch]$NoWait)
    if (-not $NoWait) { throw 'Diagnostic stop blocked in Stop-Service' }
}
$result=Stop-UacpService -Name 'UACPAuthority' -Confirm:$false
if (-not $result.stopped) { throw 'Stop result missing' }
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    import os
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator)},
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", ["exited", "stop_timeout", "exit_timeout", "no_pid", "close_failure", "both_fail"])
def test_ordinary_service_stop_is_bounded_and_requires_process_exit_witness(runtime: str, mode: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
class FakeWitness {
    [int] Wait([int]$milliseconds) {
        if ($milliseconds -lt 0 -or $milliseconds -gt 30000) { throw 'Incorrect process deadline' }
        if ($env:STOP_MODE -eq 'exit_timeout') { return 258 }
        return 0
    }
    [void] Dispose() {
        if ($env:STOP_MODE -in @('close_failure','both_fail')) { throw 'close failed' }
        $global:witnessClosed=$true
    }
}
class UacpAcceptanceNative {
    static [object] State([string]$name) {
        $pidValue=if ($env:STOP_MODE -eq 'no_pid') { 0 } else { 42 }
        return @{pid=$pidValue;state=1}
    }
    static [object] WatchProcessExit([int]$pidValue) {
        if ($pidValue -ne 42) { throw 'Wrong witnessed process' }
        return [FakeWitness]::new()
    }
}
class FakeService {
    [string]$Status='Running'
    [void] WaitForStatus([string]$status,[timespan]$timeout) {
        if ($status -ne 'Stopped' -or $timeout.TotalSeconds -le 0 -or $timeout.TotalSeconds -gt 30) { throw 'Incorrect SCM deadline' }
        if ($env:STOP_MODE -in @('stop_timeout','both_fail')) { throw 'SCM stop timed out' }
    }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Stop-UacpService' }
. ([scriptblock]::Create($fn.Extent.Text))
$Script:ServiceWitnesses=@{}
$global:witnessClosed=$false
function Get-Service { return [FakeService]::new() }
function Stop-Service {
    param([string]$Name,[switch]$NoWait)
    if (-not $NoWait) { throw 'Stop-Service was blocking' }
}
$result=$null; $failure=$null
try { $result=Stop-UacpService -Name 'UACPAuthority' -Confirm:$false }
catch { $failure=$_.Exception.Message }
@{result=$result;failure=$failure;witness_closed=$global:witnessClosed} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "STOP_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout)
    assert evidence["witness_closed"] is (mode == "exited")
    if mode == "exited":
        assert evidence["result"]["process_exited"] is True
        assert evidence["failure"] is None
    elif mode == "no_pid":
        assert evidence["result"]["process_exited"] is False
        assert evidence["failure"] is None
    elif mode in {"stop_timeout", "exit_timeout", "both_fail"}:
        assert evidence["result"] is None
        assert "deadline" in evidence["failure"] or "timed out" in evidence["failure"]
    else:
        assert evidence["result"] is None
        assert "close failed" in evidence["failure"]


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("completed", [True, False])
def test_failure_attribution_preserves_completed_assertions(runtime: str, completed: bool) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
Set-StrictMode -Version Latest
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Resolve-UacpFailureAttribution' }
. ([scriptblock]::Create($fn.Extent.Text))
$rows=@{ prior=@{outcome='pass'}; later=@{outcome='not executed'}; dependent=@{outcome='not executed'} }
$active=if ($env:COMPLETED -eq 'true') { 'prior' } else { 'later' }
Resolve-UacpFailureAttribution -Rows $rows -ActiveAssertion $active -Message 'OpenProcessToken service duplicate; winerror=5' -Authorized $true
$rows | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "COMPLETED": str(completed).lower()},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    rows = json.loads(result.stdout)
    assert rows["prior"]["outcome"] == "pass"
    assert rows["later"]["outcome"] == ("blocked" if completed else "fail")
    assert rows["dependent"]["outcome"] == "blocked"


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_observation_is_not_completed_when_evidence_write_fails(runtime: str, tmp_path: Path) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
Set-StrictMode -Version Latest
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Add-UacpObservation' }
. ([scriptblock]::Create($fn.Extent.Text))
function Write-UacpJson { throw 'injected evidence write failure' }
$EvidenceRoot=$env:UACP_TEST_ROOT; $Script:Identities=@{consumer='sid'}
$Script:Rows=@{assertion=@{role='consumer';outcome='not executed';evidence=@()}}
$failure=''
try { Add-UacpObservation -Id assertion -Passed $true -Proof @{token=@{sid='sid'}} } catch { $failure=$_.Exception.Message }
@{failure=$failure;outcome=$Script:Rows.assertion.outcome} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "UACP_TEST_ROOT": str(tmp_path)},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    assert receipt == {"failure": "injected evidence write failure", "outcome": "not executed"}


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("count", [0, 1, 2])
@pytest.mark.parametrize("missing_system_environment", [False, True])
def test_launcher_retains_native_error_and_cleanup_collection(
    runtime: str, count: int, missing_system_environment: bool, tmp_path: Path,
) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    if runtime == "powershell" and missing_system_environment:
        pytest.skip("Windows PowerShell requires its real system environment")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
Set-StrictMode -Version Latest
Add-Type @'
using System;
using System.ComponentModel;
public class UacpAcceptanceNative {
    public class ChildLaunchException : Exception {
        public object child = null;
        public Exception original = new Win32Exception(5, "OpenProcessToken service duplicate");
        public string[] CleanupErrors {
            get {
                int count = Int32.Parse(Environment.GetEnvironmentVariable("CLEANUP_COUNT"));
                string[] result = new string[count];
                for (int i=0; i<count; i++) result[i] = "cleanup " + i;
                return result;
            }
        }
    }
    public static object Credential(string user, string sid, IntPtr password, string executable, string arguments, string directory, string[] environment) {
        throw new ChildLaunchException();
    }
}
'@
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Start-UacpProbe' }
. ([scriptblock]::Create($fn.Extent.Text))
function Write-UacpJson {}
function Save-UacpJournal {}
$Script:PlanRoot=$env:UACP_TEST_ROOT; $Script:ScratchRoot=$env:UACP_TEST_ROOT; $Script:HelperRoot=$env:UACP_TEST_ROOT
if ($env:UACP_MISSING_SYSTEM_ENV -eq 'true') { $env:SystemRoot=''; $env:SystemDrive='' }
if (-not $env:SystemRoot) { $env:SystemRoot=$env:UACP_TEST_ROOT }
if (-not $env:SystemDrive) { $env:SystemDrive=$env:UACP_TEST_ROOT }
$Script:Python=Join-Path $env:UACP_TEST_ROOT 'python'
$Script:Identities=@{consumer='sid'}; $FourCaseReproduction=$false
$password=[System.Security.SecureString]::new()
$password.AppendChar([char]'x')
$Script:Credentials=@{consumer=[pscredential]::new('fixture',$password)}
$Script:Launches=New-Object 'System.Collections.Generic.List[object]'
$Script:Journal=@{processes=@();errors=@()}
$caught=''
try { Start-UacpProbe -Role consumer -Plan @{action='access'} -Confirm:$false } catch { $caught=$_.Exception.Message }
if (-not $Script:Journal.processes[-1].ContainsKey('launch_error')) { throw ('Launch evidence missing: ' + $caught) }
$Script:Journal.processes[-1].launch_error | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "CLEANUP_COUNT": str(count),
             "UACP_TEST_ROOT": str(tmp_path), "UACP_MISSING_SYSTEM_ENV": str(missing_system_environment).lower()},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(result.stdout)
    assert record["message"] == "OpenProcessToken service duplicate"
    assert record["winerror"] == 5
    assert record["cleanup_errors"] == [f"cleanup {index}" for index in range(count)]


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", ["started", "early_exit", "restart"])
def test_service_exit_witness_survives_pid_zero_and_restarts(runtime: str, mode: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
Set-StrictMode -Version Latest
class FakeWitness {
    [int] Wait([int]$milliseconds) { return 0 }
    [void] Dispose() { $global:closed++ }
}
class UacpAcceptanceNative {
    static [object] State([string]$name) { return @{pid=$global:servicePid;state=$global:serviceState} }
    static [object] WatchProcessExit([int]$pidValue) {
        $global:watched += $pidValue
        return [FakeWitness]::new()
    }
}
class FakeService {
    [string]$Status='Stopped'
    [void] Start() {
        if ($env:WITNESS_MODE -ne 'early_exit') {
            $global:servicePid=$global:nextPid; $global:serviceState=4
        }
    }
    [void] WaitForStatus([string]$status,[timespan]$timeout) {}
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
foreach ($name in @('Start-UacpService','Stop-UacpService')) {
    $fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq $name }
    . ([scriptblock]::Create($fn.Extent.Text))
}
function Get-Service { return [FakeService]::new() }
$Script:ServiceWitnesses=@{}; $global:servicePid=0; $global:serviceState=1
$global:nextPid=42; $global:watched=@(); $global:closed=0; $startError=''
try { Start-UacpService -Name UACPValidator -Confirm:$false | Out-Null } catch { $startError=$_.Exception.Message }
$global:servicePid=0; $global:serviceState=1
$first=Stop-UacpService -Name UACPValidator -Confirm:$false
$second=$null
if ($env:WITNESS_MODE -eq 'restart') {
    $global:nextPid=43
    Start-UacpService -Name UACPValidator -Confirm:$false | Out-Null
    $global:servicePid=0; $global:serviceState=1
    $second=Stop-UacpService -Name UACPValidator -Confirm:$false
}
@{first=$first;second=$second;watched=$global:watched;closed=$global:closed;start_error=$startError} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "WITNESS_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    if mode == "early_exit":
        assert receipt["start_error"]
        assert receipt["first"]["process_exited"] is False
        assert receipt["watched"] == []
    else:
        assert receipt["first"]["process_exited"] is True
        assert receipt["first"]["pid"] == 42
        assert receipt["watched"] == ([42, 43] if mode == "restart" else [42])
        assert receipt["closed"] == (2 if mode == "restart" else 1)
        if mode == "restart":
            assert receipt["second"]["process_exited"] is True
            assert receipt["second"]["pid"] == 43


@pytest.mark.parametrize("sid_matches", [True, False])
def test_authority_sidecar_host_runs_fixture_only_under_expected_identity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sid_matches: bool,
) -> None:
    control = tmp_path / "control.json"
    output = tmp_path / "sidecar.json"
    control.write_text(json.dumps({"action": "sidecars", "service_sid": "authority", "start": "gate"}), encoding="utf-8")
    monkeypatch.setattr(native_service_host, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(native_service_host.production, "INSTALL_ROOT", Path(__file__).resolve().parent)
    service = Mock()
    monkeypatch.setattr(native_service_host.production, "_service_host", service)
    event = Mock()
    event.WaitForSingleObject.return_value = 0
    monkeypatch.setattr(native_service_host.production, "WindowsSecurity", lambda: SimpleNamespace(event=event))
    monkeypatch.setattr(
        native_service_host, "read_control_json",
        lambda *_args, **_kwargs: {
            "action": "sidecars", "service_sid": "authority", "start": "gate",
        },
    )
    monkeypatch.setattr(native_probe, "_token", lambda: {"sid": "authority" if sid_matches else "other", "pid": 42})
    perform = Mock(return_value={"classification": "auxiliary_native_transaction", "passed": True})
    monkeypatch.setattr(native_probe, "perform", perform)
    monkeypatch.setattr(sys, "argv", ["native_service_host.py", "authority_sidecar",
                                     "--control", str(control), "--output", str(output)])
    native_service_host.main()
    receipt = json.loads(output.read_text(encoding="utf-8"))
    service.assert_called_once_with("authority")
    if sid_matches:
        assert receipt["phase"] == "completed"
        assert receipt["result"]["classification"] == "auxiliary_native_transaction"
        perform.assert_called_once()
    else:
        assert receipt["phase"] == "failed"
        assert "identity" in receipt["error"]["message"]
        perform.assert_not_called()


def test_sidecar_fixture_holds_real_sqlite_transaction_until_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    database = tmp_path / "sidecar.sqlite3"
    ready, stop = Mock(), Mock()
    event = Mock()
    event.OpenEvent.side_effect = [ready, stop]

    def check_live(_handle: object) -> None:
        assert database.is_file()
        assert Path(str(database) + "-wal").is_file()
        assert Path(str(database) + "-shm").is_file()

    event.SetEvent.side_effect = check_live
    event.WaitForSingleObject.return_value = 0
    monkeypatch.setattr(native_probe, "WindowsSecurity", lambda: SimpleNamespace(event=event))
    monkeypatch.setattr(
        native_probe, "Path",
        lambda path: database if path == r"C:\ProgramData\UACP\acceptance-sidecar.sqlite3" else Path(path),
    )
    result = native_probe.sidecars({"ready": "ready", "stop": "stop"})
    assert result["classification"] == "auxiliary_native_transaction"
    assert result["passed"] is True
    event.SetEvent.assert_called_once_with(ready)
    event.WaitForSingleObject.assert_called_once_with(stop, 30000)
    ready.Close.assert_called_once()
    stop.Close.assert_called_once()


def _integrity_result(runtime: str, path: Path, mode: str = "helper") -> dict[str, Any]:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -eq 5) {
    Import-Module "$env:SystemRoot\System32\WindowsPowerShell\v1.0\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1"
}
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw $errors[0] }
$fn = @($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Get-UacpIntegrityHash'
})
if ($fn.Count -ne 1) { throw 'Integrity helper not found' }
$source = $fn[0].Extent.Text
if ($env:HASH_MODE -like 'mutate-*') {
    $marker = "if (`$stream.Length -ne `$length) { throw 'File length changed during integrity capture' }"
    if ($source.IndexOf($marker) -lt 0 -or $source.IndexOf($marker) -ne $source.LastIndexOf($marker)) {
        throw 'Integrity mutation injection point not unique'
    }
    $hook = @'
if ($pass -eq 0) {
    $writer = [IO.File]::Open($LiteralPath, [IO.FileMode]::Open,
        [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)
    try {
        if ($env:HASH_MODE -eq 'mutate-length') { $writer.SetLength($length + 1) }
        else { $writer.WriteByte(0x5A) }
        $writer.Flush()
    } finally { $writer.Dispose() }
}
'@
    $source = $source.Replace($marker, "$hook`n$marker")
}
. ([scriptblock]::Create($source))
$locked = $null
try {
    if ($env:HASH_MODE -eq 'exclusive') {
        $locked = [IO.File]::Open($env:HASH_PATH, [IO.FileMode]::Open,
            [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    }
    if ($env:HASH_MODE -eq 'original') {
        $value = Get-FileHash -LiteralPath $env:HASH_PATH -Algorithm SHA256 -ErrorAction Stop
    } elseif ($env:HASH_MODE -eq 'shared-stream') {
        $stream = [IO.File]::Open($env:HASH_PATH, [IO.FileMode]::Open,
            [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        try {
            $hasher = [Security.Cryptography.SHA256]::Create()
            try { $null = $hasher.ComputeHash($stream) }
            finally { $hasher.Dispose() }
        } finally { $stream.Dispose() }
        $value = @{ Hash = ''; Path = $env:HASH_PATH; Algorithm = 'SHA256' }
    } else {
        $value = Get-UacpIntegrityHash -LiteralPath $env:HASH_PATH
    }
    if ($env:HASH_MODE -eq 'check-disposal') {
        $check = [IO.File]::Open($env:HASH_PATH, [IO.FileMode]::Open,
            [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        $check.Dispose()
    }
    $result = @{ ok = $true; hash = $value.Hash; path = $value.Path; algorithm = $value.Algorithm }
} catch {
    $chain = @(); $errorValue = $_.Exception
    while ($null -ne $errorValue) {
        $chain += @{ type = $errorValue.GetType().FullName; message = $errorValue.Message;
                     hresult = ('{0:X8}' -f $errorValue.HResult) }
        $errorValue = $errorValue.InnerException
    }
    $result = @{ ok = $false; errors = $chain }
    if ($env:HASH_MODE -like 'mutate-*') {
        $check = [IO.File]::Open($env:HASH_PATH, [IO.FileMode]::Open,
            [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        try { $result.reopened = $true }
        finally { $check.Dispose() }
    }
} finally {
    if ($null -ne $locked) { $locked.Dispose() }
}
$result | ConvertTo-Json -Depth 8 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "HASH_PATH": str(path), "HASH_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


@pytest.mark.skipif(os.name != "nt", reason="Windows SQLite sharing and byte-range locks required")
@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_live_sqlite_integrity_reads_include_locked_wal_and_shm(tmp_path: Path, runtime: str) -> None:
    authority_path = tmp_path / "authority.sqlite3"
    sidecar_path = tmp_path / "acceptance-sidecar.sqlite3"
    candidate = tmp_path / "candidate.py"
    candidate.write_bytes(b"first\n")
    authority = sqlite3.connect(authority_path)
    sidecar = sqlite3.connect(sidecar_path)
    reader = None
    try:
        authority.execute("CREATE TABLE state (value INTEGER)")
        authority.commit()
        assert sidecar.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        sidecar.execute("CREATE TABLE fixture (value INTEGER)")
        sidecar.commit()
        sidecar.execute("BEGIN IMMEDIATE")
        sidecar.execute("INSERT INTO fixture VALUES (1)")
        wal = Path(str(sidecar_path) + "-wal")
        shm = Path(str(sidecar_path) + "-shm")
        assert wal.is_file() and shm.is_file()
        for path in (authority_path, wal, shm):
            original = _integrity_result(runtime, path, "original")
            assert not original["ok"]
            assert any("being used by another process" in error["message"] for error in original["errors"])
            if runtime == "pwsh":
                assert any(error["hresult"] == "80070020" for error in original["errors"])
        locked_shm = _integrity_result(runtime, shm, "shared-stream")
        assert not locked_shm["ok"]
        assert any(error["hresult"] == "80070021" for error in locked_shm["errors"])

        reader = sqlite3.connect(sidecar_path)
        reader.execute("BEGIN")
        assert reader.execute("SELECT COUNT(*) FROM fixture").fetchone()[0] == 0
        paths = (authority_path, candidate, wal, shm)
        before = [_integrity_result(runtime, path) for path in paths]
        assert all(result["ok"] and result["algorithm"] == "SHA256" for result in before)
        assert [result["path"] for result in before] == [str(path) for path in paths]
        assert before[1]["hash"].lower() == hashlib.sha256(candidate.read_bytes()).hexdigest()
        assert reader.execute("SELECT COUNT(*) FROM fixture").fetchone()[0] == 0
        after = [_integrity_result(runtime, path) for path in paths]
        assert [result["hash"] for result in before] == [result["hash"] for result in after]

        candidate.write_bytes(b"changed\n")
        assert _integrity_result(runtime, candidate)["hash"] != before[1]["hash"]
        authority.execute("INSERT INTO state VALUES (1)")
        authority.commit()
        assert _integrity_result(runtime, authority_path)["hash"] != before[0]["hash"]
    finally:
        if reader is not None:
            reader.close()
        sidecar.rollback()
        sidecar.close()
        authority.close()
    candidate.replace(tmp_path / "candidate-renamed.py")
    authority_path.replace(tmp_path / "authority-renamed.sqlite3")


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_integrity_capture_preserves_errors_and_closes_handles(tmp_path: Path, runtime: str) -> None:
    file = tmp_path / "fixture.bin"
    file.write_bytes(b"fixture")
    success = _integrity_result(runtime, file, "check-disposal")
    assert success["ok"]
    assert success["hash"].lower() == hashlib.sha256(b"fixture").hexdigest()
    if os.name == "nt":
        locked = _integrity_result(runtime, file, "exclusive")
        assert not locked["ok"]
        assert any(error["hresult"] == "80070020" for error in locked["errors"])
        assert str(file) in locked["errors"][0]["message"]
    missing = tmp_path / "missing.bin"
    for path, error_type in ((missing, "FileNotFoundException"), (tmp_path, "UnauthorizedAccessException")):
        failure = _integrity_result(runtime, path)
        assert not failure["ok"]
        assert str(path) in failure["errors"][0]["message"]
        assert any(error["type"].endswith(error_type) for error in failure["errors"])
    empty = tmp_path / "empty.bin"
    empty.touch()
    assert _integrity_result(runtime, empty)["hash"].lower() == hashlib.sha256(b"").hexdigest()
    file.replace(tmp_path / "renamed.bin")


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize(
    ("mode", "message", "expected"),
    [
        ("mutate-length", "File length changed during integrity capture", b"fixture\x00"),
        ("mutate-content", "File changed during integrity capture", b"Zixture"),
    ],
)
def test_integrity_capture_rejects_mid_capture_mutation_and_closes_handles(
    tmp_path: Path, runtime: str, mode: str, message: str, expected: bytes,
) -> None:
    file = tmp_path / "fixture.bin"
    file.write_bytes(b"fixture")
    result = _integrity_result(runtime, file, mode)
    assert not result["ok"] and "hash" not in result
    assert result["reopened"]
    assert str(file) in result["errors"][0]["message"]
    assert any(message in error["message"] for error in result["errors"])
    assert file.read_bytes() == expected


@pytest.mark.parametrize("fails", [True, False])
def test_controlled_validator_publishes_case_bound_probe_receipt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fails: bool,
) -> None:
    control = tmp_path / "control.json"
    output = tmp_path / "result.json"
    control.write_text(json.dumps({"action": "access", "case_id": "case-1"}), encoding="utf-8")
    monkeypatch.setattr(native_service_host, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(native_service_host.production, "INSTALL_ROOT", Path(__file__).resolve().parent)
    native = SimpleNamespace()
    monkeypatch.setattr(native_service_host.production, "WindowsSecurity", Mock(return_value=native))
    monkeypatch.setattr(
        native_service_host, "read_control_json",
        lambda reader_native, path: json.loads(control.read_text(encoding="utf-8")),
    )
    monkeypatch.setattr(native_service_host.production, "load_config", Mock())
    monkeypatch.setattr(native_service_host.production, "verify_deployment", Mock())
    monkeypatch.setattr(native_probe, "_token", lambda: {"sid": "validator", "pid": 42})
    perform = Mock(side_effect=ValueError("injected fixture failure") if fails else None,
                   return_value={"passed": True})
    monkeypatch.setattr(native_probe, "perform", perform)
    stop = SimpleNamespace(wait=Mock(side_effect=[False, True]), set=Mock())
    monkeypatch.setattr(native_service_host.threading, "Event", lambda: stop)
    framework = type("ServiceFramework", (), {"__init__": lambda self, args: None})
    manager = SimpleNamespace(Initialize=Mock(), PrepareToHostSingle=Mock())
    manager.StartServiceCtrlDispatcher = lambda: manager.PrepareToHostSingle.call_args.args[0]([]).SvcDoRun()
    monkeypatch.setitem(sys.modules, "servicemanager", manager)
    monkeypatch.setitem(sys.modules, "win32serviceutil", SimpleNamespace(ServiceFramework=framework))
    monkeypatch.setattr(sys, "argv", ["native_service_host.py", "validator",
                                     "--control", str(control), "--output", str(output)])
    native_service_host.main()
    receipt = json.loads(output.read_text(encoding="utf-8"))
    assert receipt["case_id"] == "case-1"
    assert receipt["token"] == {"sid": "validator", "pid": 42}
    if fails:
        assert receipt["error"]["message"] == "injected fixture failure"
    else:
        assert receipt["result"]["passed"] is True
    perform.assert_called_once()


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", ["valid", "sid", "pid", "privilege", "failed"])
def test_validator_service_probe_requires_independent_matching_identity(runtime: str, mode: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
Set-StrictMode -Version Latest
class UacpAcceptanceNative {
    static [object] State([string]$name) { return @{pid=42} }
    static [object] Observe([int]$pidValue) {
        $privilege=if ($env:VALIDATOR_MODE -eq 'privilege') { 'privilege=00000002' } else { 'privilege=00000000' }
        return @{sid='validator';pid=42;groups=@('group','S-1-5-5-4-5');groupAttributes=@(7,7);privilegeStates=@($privilege)}
    }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
foreach ($name in @('Get-UacpServiceTokenFingerprint','Assert-UacpServiceTokenEquivalent','Invoke-UacpValidatorHostProbe')) {
    $fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq $name }
    . ([scriptblock]::Create($fn.Extent.Text))
}
function Write-UacpJson { param($Path,$Value) $global:request=$Value }
function Test-Path { return $true }
function Get-Content {
    $sid=if ($env:VALIDATOR_MODE -eq 'sid') { 'other' } else { 'validator' }
    $pidValue=if ($env:VALIDATOR_MODE -eq 'pid') { 43 } else { 42 }
    @{case_id=$global:request.case_id;token=@{sid=$sid;pid=$pidValue};
      result=@{passed=($env:VALIDATOR_MODE -ne 'failed')}} | ConvertTo-Json -Compress
}
$Script:ValidatorControl='control'; $Script:ValidatorOutput='output'
$Script:Identities=@{validator='validator'}
$Script:ProductionValidatorToken=@{sid='validator';pid=10;groups=@('group','S-1-5-5-1-2');
    groupAttributes=@(7,7);privilegeStates=@('privilege=00000000')}
$failure=''; $result=$null
try { $result=Invoke-UacpValidatorHostProbe -Plan @{action='access'} } catch { $failure=$_.Exception.Message }
@{failure=$failure;result=$result} | ConvertTo-Json -Depth 8 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "VALIDATOR_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    if mode == "valid":
        assert receipt["failure"] == ""
        assert receipt["result"]["token"]["sid"] == "validator"
    else:
        assert receipt["failure"]
        assert receipt["result"] is None


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", ["stop_timeout", "no_pid"])
def test_ordinary_stop_failure_preserves_original_error_and_finalizes_evidence(runtime: str, mode: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$main=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.TryStatementAst] -and
    $_.Body.Extent.Text -like '*Test-UacpExecutionAdmission -ReviewedSha*'
})[0]
$stop=@($main.Finally.Statements | Where-Object { $_.Extent.Text -like '*$stopResult = Stop-UacpService*' })[0]
$save=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Save-UacpFinalEvidence'
})[0]
if ($null -eq $stop -or $null -eq $save) { throw 'Actual cleanup or finalization missing' }
. ([scriptblock]::Create($save.Extent.Text))
$FourCaseReproduction=$false
$Script:Journal=@{services=@(@{name='UACPAuthority';created=$true});errors=@('original response timeout')}
$Script:Rows=@{'C01-services'=@{};'C02-processes'=@{};'C03-resources'=@{}}
$Script:Identities=@{coordinator='coordinator-sid'}
$Script:ForcedTermination=$false; $Script:ProductionPassed=$false
$Script:HistoricalBaseline='baseline'; $Script:ApprovedSourceRevision='pin'
$Script:SourceContract=@{}; $Script:SetupDiagnostic=@{}; $FixtureResult='success'
$cleanup=@{services=@();processes=@();resources=@();errors=@();service_errors=@();process_errors=@();resource_errors=@()}
$global:written=@{}
function Stop-UacpService {
    if ($env:STOP_MODE -eq 'stop_timeout') { throw 'SCM stop timed out' }
    return @{name='UACPAuthority';stopped=$true;pid=0;process_exited=$false}
}
function Save-UacpJournal { }
function Write-UacpJson { param($Path,$Value) $global:written[(Split-Path -Leaf $Path)]=$Value }
function Get-FileHash { return @{Hash='ABC'} }
$WarningPreference='SilentlyContinue'
. ([scriptblock]::Create($stop.Extent.Text))
Save-UacpFinalEvidence -Cleanup $cleanup -EvidenceRoot 'evidence' -ReviewedSha ('1' * 40) -Confirm:$false
@{cleanup=$global:written['cleanup.json'];observations=$global:written['observations.json']} |
    ConvertTo-Json -Depth 20 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "STOP_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout)
    assert evidence["observations"]["journal_errors"] == ["original response timeout"]
    assert evidence["cleanup"]["service_errors"]
    assert evidence["cleanup"]["services"][0]["name"] == "UACPAuthority"
    assert evidence["cleanup"]["services"][0]["process_exited"] is False
    checks = {row["outcome"] for row in evidence["observations"]["assertions"]}
    assert "fail" in checks


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("mode", [
    "complete", "missing", "empty", "malformed", "partial", "dropped",
    "marker_error", "channel_missing", "truncated", "copy_failure",
])
def test_initial_submission_snapshot_reports_incomplete_evidence(
    runtime: str, mode: str, tmp_path: Path,
) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    state, evidence = tmp_path / "state", tmp_path / "evidence"
    state.mkdir()
    evidence.mkdir()
    records = [
        {"event": "diagnostic_started"},
        {"event": "frame_read_started", "channel": "submission", "connection": 1},
        {"event": "application_started", "channel": "reviewer", "connection": 1},
        {"event": "response_write_completed", "channel": "validator", "connection": 1},
        {"event": "capture_stopped"},
        {"event": "shutdown_requested", "threads_truncated": mode == "truncated", "threads": []},
        {"event": "diagnostic_closed", "dropped": 1 if mode == "dropped" else 0},
    ]
    if mode == "partial":
        records.pop()
    if mode == "marker_error":
        records.insert(-1, {"event": "marker_error", "error": "OSError"})
    if mode == "channel_missing":
        records = [item for item in records if item.get("channel") != "reviewer"]
    if mode != "missing":
        (state / "authority-initial-submission-diagnostic.jsonl").write_text(
            "" if mode == "empty" else
            '{"event":' if mode == "malformed" else
            "".join(json.dumps(item) + "\n" for item in records), encoding="utf-8",
        )
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
foreach ($name in @('Get-UacpObjectProperty','Copy-UacpInitialSubmissionDiagnostic')) {
    $fn=@($ast.EndBlock.Statements | Where-Object {
        $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq $name
    })[0]
    . ([scriptblock]::Create($fn.Extent.Text))
}
if ($env:CASE_MODE -eq 'copy_failure') { function Copy-Item { throw 'injected copy failure' } }
Copy-UacpInitialSubmissionDiagnostic -StateRoot $env:STATE_ROOT -EvidenceRoot $env:EVIDENCE_ROOT -Phase 'after-stop' -Confirm:$false |
    ConvertTo-Json -Depth 20 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "STATE_ROOT": str(state),
             "EVIDENCE_ROOT": str(evidence), "CASE_MODE": mode},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(result.stdout)
    assert record["status"] == ("complete" if mode == "complete" else "incomplete")
    assert bool(record["errors"]) is (mode != "complete")
    assert (evidence / "initial-submission-after-stop.jsonl").exists() is (mode not in {"missing", "copy_failure"})


def test_authority_request_diagnostic_stops_after_reviewer_not_after_consumer() -> None:
    coordinator = (
        Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance"
        / "Invoke-UacpWindowsAcceptance.ps1"
    )
    text = coordinator.read_text(encoding="utf-8")
    consumer = text.index("$submitted = Invoke-UacpProbe -Role consumer")
    reviewer = text.index("$review = Invoke-UacpProbe -Role reviewer")
    marker = text.index(
        "authority-initial-submission-diagnostic-stop",
        consumer,
    )
    assert consumer < reviewer < marker

    fallback = text.index(
        "authority-initial-submission-diagnostic-stop",
        text.index("$initialDiagnostic ="),
    )
    assert fallback > marker


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("service_count", [0, 2])
@pytest.mark.parametrize("state_owned", [False, True])
def test_initial_diagnostic_snapshots_surround_service_stops(
    runtime: str, service_count: int, state_owned: bool, tmp_path: Path,
) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$main=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.TryStatementAst] -and
    $_.Body.Extent.Text -like '*Test-UacpExecutionAdmission -ReviewedSha*'
})[0]
$before=@($main.Finally.Statements | Where-Object { $_.Extent.Text -like '*-Phase ''before-stop''*' })[0]
$stops=@($main.Finally.Statements | Where-Object { $_.Extent.Text -like '*$stopResult = Stop-UacpService*' })[0]
$after=@($main.Finally.Statements | Where-Object { $_.Extent.Text -like '*-Phase ''after-stop''*' })[0]
if ($null -eq $before -or $null -eq $stops -or $null -eq $after) { throw 'Diagnostic cleanup blocks missing' }
$InitialSubmissionDiagnostic=$true; $FourCaseReproduction=$false
$Script:AdmissionPassed=$true; $Script:EvidenceInitialized=$true; $Script:StateRoot=$env:STATE_ROOT; $EvidenceRoot='evidence'
$Script:Journal=@{services=@();errors=@('original response timeout')}
$Script:Journal.roots=@()
if ($env:STATE_OWNED -eq 'True') {
    $Script:Journal.roots=@(@{path=$Script:StateRoot;created=$true})
}
if ($env:SERVICE_COUNT -eq '2') {
    $Script:Journal.services=@(@{name='UACPAuthority';created=$true},@{name='UACPValidator';created=$true})
}
$cleanup=@{services=@();errors=@();service_errors=@()}
$initialDiagnostic=@{before_stop=$null;after_stop=$null}
$global:calls=@()
function Copy-UacpInitialSubmissionDiagnostic {
    param($StateRoot,$EvidenceRoot,$Phase)
    $global:calls += $Phase
    return @{status='complete';retained='snapshot';errors=@()}
}
function Stop-UacpService {
    param($Name)
    $global:calls += "stop-$Name"
    return @{name=$Name;process_exited=$true}
}
function Write-UacpJson { param($Path,$Value) $global:calls += 'status' }
. ([scriptblock]::Create($before.Extent.Text))
. ([scriptblock]::Create($stops.Extent.Text))
. ([scriptblock]::Create($after.Extent.Text))
@{calls=$global:calls;errors=$Script:Journal.errors;marker=Test-Path -LiteralPath (
    Join-Path $env:STATE_ROOT 'authority-initial-submission-diagnostic-stop'
)} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={
            **os.environ, "REPRO_SCRIPT": str(coordinator),
            "SERVICE_COUNT": str(service_count), "STATE_OWNED": str(state_owned),
            "STATE_ROOT": str(tmp_path),
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(result.stdout)
    assert record["calls"] == (["before-stop"] +
                               (["stop-UACPAuthority", "stop-UACPValidator"] if service_count else []) +
                               ["after-stop", "status"])
    assert record["errors"] == ["original response timeout"]
    assert record["marker"] is state_owned


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_initial_diagnostic_marker_failure_does_not_replace_probe_failure(runtime: str, tmp_path: Path) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$main=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.TryStatementAst] -and
    $_.Body.Extent.Text -like '*Test-UacpExecutionAdmission -ReviewedSha*'
})[0]
$probe=@($main.Body.FindAll({
    param($node)
    $node -is [System.Management.Automation.Language.TryStatementAst] -and
    $node.Body.Extent.Text -like '*Invoke-UacpProbe -Role reviewer*'
}, $true))[0]
if ($null -eq $probe) { throw 'Reviewer probe block missing' }
$InitialSubmissionDiagnostic=$true; $Script:StateRoot=$env:MISSING_ROOT
$Script:Journal=@{errors=@()}; $diagnosticStopError=$null
function Invoke-UacpProbe { throw 'original response timeout' }
$WarningPreference='SilentlyContinue'
try { . ([scriptblock]::Create($probe.Extent.Text)) } catch { $caught=$_.Exception.Message }
@{caught=$caught;marker_error=$diagnosticStopError;journal=$Script:Journal.errors} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "MISSING_ROOT": str(tmp_path / "missing")},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(result.stdout)
    assert record["caught"] == "original response timeout"
    assert "stop marker failed" in record["marker_error"]
    assert record["journal"] == [record["marker_error"]]


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_probe_failure_receipt_is_read_before_process_exit(
    runtime: str, tmp_path: Path,
) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = (
        Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance"
        / "Invoke-UacpWindowsAcceptance.ps1"
    )
    output = tmp_path / "probe.json"
    output.write_text(json.dumps({
        "token": {"sid": "fixture-sid", "pid": 42},
        "error": "AuthorityError",
        "detail": "response cleanup pending",
        "result": {"passed": False},
    }), encoding="utf-8")
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$receive=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $_.Name -eq 'Receive-UacpProbe'
})[0]
. ([scriptblock]::Create($receive.Extent.Text))
$global:waited=$false
$receipt=Get-Content -LiteralPath $env:OUTPUT -Raw | ConvertFrom-Json
$child=[pscustomobject]@{token=$receipt.token;pid=42}
$child | Add-Member ScriptMethod Wait {
    param($milliseconds)
    $global:waited=$true
    throw 'process-exit wait must not hide the receipt'
}
try {
    Receive-UacpProbe -Probe @{child=$child;output=$env:OUTPUT}
} catch {
    $caught=$_.Exception.Message
}
@{
    caught=$caught; waited=$global:waited;
    child_sid=[string]$child.token.sid; receipt_sid=[string]$receipt.token.sid;
    child_pid=[int]$child.token.pid; receipt_pid=[int]$receipt.token.pid
} | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "OUTPUT": str(output)},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(result.stdout)
    assert "Native probe failed" in record["caught"], record
    assert "response cleanup pending" in record["caught"]
    assert record["waited"] is False


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
@pytest.mark.parametrize("launch_failed", [False, True])
def test_diagnostic_child_failure_never_forces_termination(runtime: str, launch_failed: bool) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
class FakeChild {
    [int]$pid=42
    [int]$terminations=0
    [hashtable]$CleanupState=@{launchFailed=$false;aliveQuerySucceeded=$true;alive=$true;surviving=$true;survivalUnknown=$false;errors=@()}
    [bool] Alive() { return $true }
    [void] Wait([int]$timeout) { throw 'bounded child wait expired' }
    [void] Terminate() { $this.terminations++ }
    [void] Dispose() { }
}
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$main=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.TryStatementAst] -and
    $_.Body.Extent.Text -like '*Test-UacpExecutionAdmission -ReviewedSha*'
})[0]
$loop=@($main.Finally.Statements | Where-Object {
    $_.Extent.Text -like 'foreach ($child in $Script:Launches)*'
})[0]
if ($null -eq $loop) { throw 'Child cleanup loop missing' }
$child=[FakeChild]::new()
$child.CleanupState.launchFailed=($env:LAUNCH_FAILED -eq 'true')
$Script:Launches=@($child); $Script:ForcedTermination=$false; $FourCaseReproduction=$true
$cleanup=@{processes=@();errors=@();process_errors=@()}
$WarningPreference='SilentlyContinue'
. ([scriptblock]::Create($loop.Extent.Text))
@{terminations=$child.terminations;forced=$Script:ForcedTermination;cleanup=$cleanup} | ConvertTo-Json -Depth 10 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "LAUNCH_FAILED": str(launch_failed).lower()},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout)
    assert evidence["terminations"] == 0
    assert evidence["forced"] is False
    assert evidence["cleanup"]["processes"][0]["surviving"] is True
    assert evidence["cleanup"]["errors"]


@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_embedded_exit_witness_compiles_without_calling_native_apis(runtime: str, tmp_path: Path) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw $errors[0] }
$assignment=@($ast.EndBlock.Statements | Where-Object {
    $_ -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $_.Left.Extent.Text -eq '$Script:NativeCode'
})
if ($assignment.Count -ne 1) { throw 'Native source assignment missing' }
. ([scriptblock]::Create($assignment[0].Extent.Text))
Add-Type -TypeDefinition $Script:NativeCode -ErrorAction Stop
if ($null -eq [UacpAcceptanceNative].GetMethod('WatchProcessExit')) { throw 'Exit witness missing' }
$fixture=[UacpAcceptanceNative+ChildNativeOutcomes]::new()
$fixture.observationError='identity inspection failed'
$launch=[UacpAcceptanceNative]::ExerciseCredentialLaunch($fixture,'expected-sid',$false)
if ($null -eq $launch.error -or $fixture.terminateCalls -ne 0 -or
    -not $launch.child.CleanupState.surviving -or -not $launch.child.CleanupState.processHandleRetained) {
    throw 'Diagnostic launch failure did not retain the child without termination'
}
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    import os
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=60, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "TEMP": str(tmp_path), "TMP": str(tmp_path)},
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("alter", [
    "none", "acl", "dacl_failed", "wrong_object_type", "readiness", "exit_missing", "exit_unconfirmed",
    "exit_mismatch", "exit_unclosed", "deferred", "deferred_no_exit", "deferred_then_closed",
])
@pytest.mark.parametrize("runtime", ["powershell", "pwsh"])
def test_powershell_evidence_completeness_preserves_unexpected_outcomes(alter: str, runtime: str) -> None:
    executable = shutil.which(runtime)
    if not executable:
        pytest.skip("PowerShell unavailable")
    coordinator = Path(__file__).resolve().parents[2] / "scripts" / "windows_acceptance" / "Invoke-UacpWindowsAcceptance.ps1"
    cases = [
        {"case": case, "role": role, "allow_mask": allow, "request_mask": request,
         "pipe_name": "pipe-" + case}
        for case, role, allow, request in CASES
    ]
    server_cases = []
    clients = []
    for spec in cases:
        server_cases.append({
            "case": spec["case"], "create": {"status": "created"}, "security_object_type": 6,
            "create_named_pipe_arguments": {
                "name": spec["pipe_name"], "open_mode": 0x40080003, "pipe_mode": 8,
                "max_instances": 1, "in_buffer_size": 65536, "out_buffer_size": 65536,
                "default_timeout": 5000, "inherit_handle": False,
            },
            "connect": {"status": "pending_or_connected"},
            "dacl": {"status": "observed", "aces": [
                {"type": 0, "sid": "service", "mask": 0x1F01FF},
                {"type": 0, "sid": "consumer", "mask": spec["allow_mask"]},
            ]},
            "label": {"status": "unavailable"},
            "close": [{"status": "closed"}, {"status": "closed"}],
        })
    for role, sid in (("consumer", "consumer"), ("unconfigured", "other")):
        clients.append({
            "role": role, "token": {"sid": sid},
            "diagnostic": {"identity_matches": True, "attempts": [
                {"case": spec["case"], "readiness": {"status": "ready"},
                 "open": {"status": "opened"}, "close": {"status": "closed"},
                 "createfile_arguments": {
                     "name": spec["pipe_name"], "desired_access": spec["request_mask"],
                     "share_mode": 0, "security_attributes": None,
                     "creation_disposition": 3, "flags": 0x40000000, "template_handle": None,
                 },
                 "bytes_sent": 0}
                for spec in cases if spec["role"] == role
            ]},
        })
    if alter == "acl":
        server_cases[1]["dacl"]["aces"][1]["mask"] = 0x100003
    if alter == "dacl_failed":
        server_cases[1]["dacl"] = {"status": "failed", "winerror": 87}
    if alter == "wrong_object_type":
        server_cases[1]["security_object_type"] = 1
    if alter == "readiness":
        clients[0]["diagnostic"]["attempts"][1]["readiness"]["status"] = "timeout"
    witness = {"pid": 42, "status": "exited", "handle_close": "closed"}
    if alter == "exit_missing":
        witness = None
    elif alter == "exit_unconfirmed":
        witness["status"] = "not_confirmed"
    elif alter == "exit_mismatch":
        witness["pid"] = 43
    elif alter == "exit_unclosed":
        witness["handle_close"] = "failed"
    elif alter in ("deferred", "deferred_no_exit", "deferred_then_closed"):
        server_cases[1]["cancel"] = {"status": "failed", "winerror": 5}
        server_cases[1]["close"] = [{"handle": "pipe_and_event", "status": "deferred_to_process_exit"}]
        if alter == "deferred_then_closed":
            server_cases[1]["close"].extend([{"status": "closed"}, {"status": "closed"}])
        if alter == "deferred_no_exit":
            witness = None
    payload = {
        "server": {"phase": "closed", "token": {"sid": "service", "pid": 42},
                   "errors": [], "cases": server_cases},
        "cases": cases, "clients": clients, "witness": witness,
    }
    script = r"""
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:REPRO_SCRIPT,[ref]$tokens,[ref]$errors)
$fn=$ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Get-UacpFourCaseProblems' }
. ([scriptblock]::Create($fn.Extent.Text))
$value=$env:REPRO_PAYLOAD | ConvertFrom-Json
$Script:ForcedTermination=$false
$report=@{
 errors=@(); server_final=$value.server; server_ready=$value.server
 service_state=@{pid=42;state=4}; identities=@{authority='service';consumer='consumer';unconfigured='other'}
 clients=@($value.clients); cases=@($value.cases)
}
$cleanup=@{errors=@()}
if ($null -ne $value.witness) { $cleanup.diagnostic_service_exit=$value.witness }
$result=@(Get-UacpFourCaseProblems -Report $report -Cleanup $cleanup)
@{ problems=$result; server=$report.server_final } | ConvertTo-Json -Depth 20 -Compress
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    import os
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=30, check=False,
        env={**os.environ, "REPRO_SCRIPT": str(coordinator), "REPRO_PAYLOAD": json.dumps(payload)},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    result_data = json.loads(result.stdout)
    problems = result_data["problems"]
    if alter == "none":
        assert problems == []
    elif alter == "acl":
        assert any("observed DACL" in problem for problem in problems)
    elif alter in ("dacl_failed", "wrong_object_type"):
        assert any("incomplete server evidence" in problem for problem in problems)
    elif alter == "readiness":
        assert any("client evidence" in problem for problem in problems)
    elif alter in ("deferred", "deferred_no_exit", "deferred_then_closed"):
        assert any("server evidence" in problem for problem in problems)
        if alter == "deferred_no_exit":
            assert any("exit is not independently confirmed" in problem for problem in problems)
        row = result_data["server"]["cases"][1]
        assert row["cancel"]["winerror"] == 5
        assert row["close"][0]["status"] == "deferred_to_process_exit"
    else:
        assert any("exit is not independently confirmed" in problem for problem in problems)


@pytest.mark.parametrize("change", [
    {}, {"AUTHORIZED": "false"}, {"REVIEWED_SHA": "2" * 40},
    {"REVIEWED_SHA": "invalid"}, {"EVENT_REF": "refs/heads/main"},
    {"EVENT_REPOSITORY": "other/repository"}, {"STAGE": "unknown"},
])
def test_four_case_dispatch_validation_is_failure_closed(change: dict[str, str]) -> None:
    import os
    import yaml

    root = Path(__file__).resolve().parents[2]
    workflow = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    command = workflow["jobs"]["validate_dispatch"]["steps"][0]["run"]
    script = command.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    sha = "1" * 40
    environment = {
        **os.environ, "STAGE": "four-case-reproduction", "REVIEWED_SHA": sha,
        "AUTHORIZED": "true", "EVENT_SHA": sha,
        "EVENT_REF": "refs/heads/review/lifecycle-authority-containment",
        "EVENT_REPOSITORY": "Alan-VZ/universal-agent-control-plane",
        "INITIAL_DIAGNOSTIC": "false", **change,
    }
    result = subprocess.run(
        [sys.executable, "-c", script], env=environment,
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert (result.returncode == 0) is (not change)


def test_four_case_workflow_is_fixture_gated_and_separate_from_acceptance() -> None:
    import yaml

    root = Path(__file__).resolve().parents[2]
    ci = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    native = yaml.safe_load(
        (root / ".github" / "workflows" / "windows-deployment-acceptance.yml").read_text(encoding="utf-8"),
    )
    dispatch = ci.get("on", ci.get(True))["workflow_dispatch"]["inputs"]
    assert "four-case-reproduction" in dispatch["test_stage"]["options"]
    caller = ci["jobs"]["four_case_reproduction"]
    condition = caller["if"]
    for requirement in (
        "workflow_dispatch", "four-case-reproduction", "Alan-VZ/universal-agent-control-plane",
        "refs/heads/review/lifecycle-authority-containment",
        "inputs.authorize_runner_provisioning == true", "inputs.reviewed_sha == github.sha",
    ):
        assert requirement in condition
    assert caller["needs"] == "validate_dispatch"
    assert caller["with"]["four_case_reproduction"] is True
    inputs = native.get("on", native.get(True))["workflow_call"]["inputs"]
    assert inputs["four_case_reproduction"]["default"] is False
    assert "!inputs.four_case_reproduction" in native["jobs"]["native_acceptance"]["if"]
    fixtures = native["jobs"]["fixtures"]
    assert any("test_pipe_reproduction.py" in step.get("run", "") for step in fixtures["steps"])
    job = native["jobs"]["four_case_reproduction"]
    assert job["needs"] == "fixtures"
    assert job["timeout-minutes"] == 40
    assert "needs.fixtures.result == 'success'" in job["if"]
    assert "needs.fixtures.outputs.upload_outcome == 'success'" in job["if"]
    steps = job["steps"]
    execution = next(step for step in steps if step.get("name") == "Run separately authorized four-case reproduction")
    assert "-FourCaseReproduction" in execution["run"]
    assert "-FixtureResult $env:FIXTURE_RESULT" in execution["run"]
    assert all("acceptance_assertions.py" not in step.get("run", "") for step in steps)
    retention = next(step for step in steps if step.get("name") == "Upload four-case evidence")
    assert retention["if"] == "always()"
    for item in ("uacp-acceptance-evidence", "uacp-runtime-metadata.json", "four-case-collection-failure.json"):
        assert item in retention["with"]["path"]
    missing = next(step for step in steps if step.get("name") == "Record missing diagnostic evidence")
    assert missing["if"] == "always()"
    for item in ("four-case-report.json", "creation-journal.json", "cleanup.json"):
        assert item in missing["run"]
