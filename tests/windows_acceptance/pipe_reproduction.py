"""Test-only named-pipe access comparison; not an acceptance assertion."""

from __future__ import annotations

import time
from typing import Any, Callable

SE_KERNEL_OBJECT = 6


def error_record(error: BaseException) -> dict[str, Any]:
    return {
        "type": type(error).__name__,
        "detail": str(error),
        "winerror": getattr(error, "winerror", None),
    }


def run_client(
    native: Any, cases: list[dict[str, Any]], expected_sid: str,
    wait: Callable[[Any, str], dict[str, Any]],
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Make at most one open per case, retaining both failures and successes."""
    observed_sid = native.current_sid()
    result: dict[str, Any] = {
        "expected_sid": expected_sid,
        "observed_sid": observed_sid,
        "identity_matches": observed_sid == expected_sid,
        "attempts": [],
    }
    for case in cases:
        name, mask = case["pipe_name"], case["request_mask"]
        row: dict[str, Any] = {
            "case": case["case"],
            "createfile_arguments": {
                "name": name, "desired_access": mask, "share_mode": 0,
                "security_attributes": None, "creation_disposition": 3,
                "flags": 0x40000000, "template_handle": None,
            },
            "readiness": {"status": "not_attempted"},
            "open": {"status": "not_attempted"},
            "close": {"status": "not_applicable"},
            "bytes_sent": 0,
        }
        result["attempts"].append(row)
        try:
            if result["identity_matches"]:
                row["readiness"] = wait(native, name)
                if row["readiness"]["status"] == "ready":
                    try:
                        handle = native.file.CreateFile(name, mask, 0, None, 3, 0x40000000, None)
                    except (native.types.error, OSError, RuntimeError) as error:
                        row["open"] = {"status": "failed", **error_record(error)}
                    else:
                        row["open"] = {"status": "opened"}
                        try:
                            handle.Close()
                            row["close"] = {"status": "closed"}
                        except (native.types.error, OSError, RuntimeError) as error:
                            row["close"] = {"status": "failed", **error_record(error)}
        except Exception as error:
            row["unexpected_error"] = error_record(error)
            if progress is not None:
                try:
                    progress(result)
                except (OSError, TypeError, ValueError) as progress_error:
                    raise RuntimeError(
                        f"Original client error: {error!r}; progress retention error: {progress_error!r}",
                    ) from error
            raise
        if progress is not None:
            progress(result)
    return result


def start_server_case(
    native: Any, case: dict[str, Any], service_sid: str, consumer_sid: str,
) -> tuple[dict[str, Any], list[tuple[str, Any]]]:
    """Create one first-instance pipe and observe its actual file security."""
    name, mask = case["pipe_name"], case["allow_mask"]
    row: dict[str, Any] = {
        "case": case["case"],
        "create_named_pipe_arguments": {
            "name": name, "open_mode": 0x3 | 0x40000000 | 0x80000,
            "pipe_mode": 0x8, "max_instances": 1, "out_buffer_size": 65536,
            "in_buffer_size": 65536, "default_timeout": 5000,
            "inherit_handle": False,
            "allow_aces": [
                {"sid": service_sid, "mask": 0x1F01FF},
                {"sid": consumer_sid, "mask": mask},
            ],
        },
        "security_object_type": SE_KERNEL_OBJECT,
        "security_queries": {"dacl": 0x7, "label": 0x10},
        "event_arguments": {"security_attributes": None, "manual_reset": True,
                            "initial_state": False, "name": None},
        "connect_arguments": {"overlapped": True},
        "create": {"status": "not_attempted"},
        "dacl": {"status": "not_attempted"},
        "label": {"status": "not_attempted"},
        "connect": {"status": "not_attempted"},
        "close": [],
    }
    handles: list[tuple[str, Any]] = []
    try:
        acl = native.security.ACL()
        for ace in row["create_named_pipe_arguments"]["allow_aces"]:
            acl.AddAccessAllowedAce(
                2, ace["mask"], native.security.ConvertStringSidToSid(ace["sid"]),
            )
        descriptor = native.security.SECURITY_DESCRIPTOR()
        descriptor.SetSecurityDescriptorDacl(True, acl, False)
        attributes = native.types.SECURITY_ATTRIBUTES()
        attributes.SECURITY_DESCRIPTOR = descriptor
        attributes.bInheritHandle = False
        handle = native.pipe.CreateNamedPipe(
            name, 0x3 | 0x40000000 | 0x80000, 0x8, 1, 65536, 65536, 5000,
            attributes,
        )
        handles.append(("pipe", handle))
        row["create"] = {"status": "created"}
        for field, info, snapshot in (
            ("dacl", 0x7, native._dacl_descriptor_snapshot),
            ("label", 0x10, native._mandatory_label_snapshot),
        ):
            try:
                actual = native.security.GetSecurityInfo(handle, SE_KERNEL_OBJECT, info)
                row[field] = {"status": "observed", **snapshot(actual)}
            except (native.types.error, OSError, AttributeError, TypeError, ValueError) as error:
                row[field] = {"status": "failed", **error_record(error)}
        overlap = native.types.OVERLAPPED()
        overlap.hEvent = native.event.CreateEvent(None, True, False, None)
        handles.append(("event", overlap.hEvent))
        handles.append(("overlapped", overlap))
        try:
            connect_result = native.pipe.ConnectNamedPipe(handle, overlap)
            row["connect"] = {
                "status": "pending_or_connected" if connect_result in (None, 0, 997) else "failed",
                "return_value": connect_result,
            }
        except native.types.error as error:
            if getattr(error, "winerror", None) in (535, 997):
                if error.winerror == 535:
                    native.event.SetEvent(overlap.hEvent)
                row["connect"] = {"status": "pending_or_connected", **error_record(error)}
            else:
                row["connect"] = {"status": "failed", **error_record(error)}
    except (native.types.error, OSError, AttributeError, TypeError, ValueError) as error:
        if row["create"]["status"] == "not_attempted":
            row["create"] = {"status": "failed", **error_record(error)}
        else:
            row["setup_error"] = error_record(error)
    return row, handles


def _collect_completion(native: Any, pipe: Any, overlap: Any) -> dict[str, Any]:
    try:
        result = native.file.GetOverlappedResult(pipe, overlap, False)
        return {"status": "completed", "result": result}
    except Exception as error:
        status = "cancelled" if getattr(error, "winerror", None) == 995 else "unconfirmed"
        return {"status": status, **error_record(error)}


def _close_handles(row: dict[str, Any], handles: list[tuple[str, Any]]) -> None:
    for kind, handle in handles:
        if kind == "overlapped":
            continue
        try:
            handle.Close()
            row["close"].append({"handle": kind, "status": "closed"})
        except Exception as error:
            row["close"].append({"handle": kind, "status": "failed", **error_record(error)})


def close_server_case(native: Any, row: dict[str, Any], handles: list[tuple[str, Any]]) -> bool:
    """Record each server-owned handle close without suppressing failures."""
    pipe = next((value for kind, value in handles if kind == "pipe"), None)
    overlap = next((value for kind, value in handles if kind == "overlapped"), None)
    connection = row["connect"]
    pending = connection.get("status") == "pending_or_connected" and (
        connection.get("winerror") == 997 or
        ("return_value" in connection and connection["return_value"] in (None, 997))
    )
    if pipe is not None and overlap is not None and pending:
        try:
            native.file.CancelIo(pipe)
            wait = native.event.WaitForSingleObject(overlap.hEvent, 2000)
            row["cancel"] = {
                "status": "completed" if wait == 0 else "wait_failed",
                "wait_timeout_milliseconds": 2000, "wait": wait,
            }
            if wait != 0:
                row["close"].append({"handle": "pipe_and_event", "status": "deferred_to_process_exit"})
                return False
            row["io_completion"] = _collect_completion(native, pipe, overlap)
            if row["io_completion"]["status"] == "unconfirmed":
                row["close"].append({"handle": "pipe_and_event", "status": "deferred_to_process_exit"})
                return False
        except Exception as error:
            row["cancel"] = {"status": "failed", **error_record(error)}
            row["close"].append({"handle": "pipe_and_event", "status": "deferred_to_process_exit"})
            return False
    _close_handles(row, handles)
    return True


def keep_deferred_io(
    native: Any, deferred: list[tuple[dict[str, Any], list[tuple[str, Any]]]],
    publish: Callable[[], None],
) -> None:
    """Keep the service callback and its I/O objects alive until completion."""
    for row, handles in deferred:
        pipe = next(value for kind, value in handles if kind == "pipe")
        overlap = next(value for kind, value in handles if kind == "overlapped")
        while True:
            try:
                wait = native.event.WaitForSingleObject(overlap.hEvent, 2000)
                if wait == 0:
                    completion = _collect_completion(native, pipe, overlap)
                    if completion["status"] != "unconfirmed":
                        row["deferred_completion"] = completion
                        _close_handles(row, handles)
                        try:
                            publish()
                        except Exception as error:
                            row["deferred_publish_error"] = error_record(error)
                        break
                    row["deferred_completion"] = completion
                elif wait != 258:
                    row["deferred_wait"] = {"status": "failed", "wait": wait}
                else:
                    continue
            except Exception as error:
                row["deferred_wait"] = {"status": "failed", **error_record(error)}
            try:
                publish()
            except Exception as error:
                row["deferred_publish_error"] = error_record(error)
            time.sleep(2)
