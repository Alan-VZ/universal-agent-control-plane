from __future__ import annotations

import argparse
import ast
import inspect
import json
import os
import sys
import threading
import time
from pathlib import Path
from types import FrameType
from typing import Any, Callable, TextIO

from universal_agent_control_plane import authority_windows as production

CONTROL_READ_ACCESS = 0x80000000
CONTROL_READ_SHARE = 0x7
CONTROL_READ_LIMIT = 65536
CONTROL_READ_TIMEOUT = 0.25


def read_control_json(
    native: production.WindowsSecurity,
    path: Path,
    *,
    timeout: float = CONTROL_READ_TIMEOUT,
    limit: int = CONTROL_READ_LIMIT,
) -> dict[str, Any]:
    """Read one complete, replacement-compatible JSON control snapshot."""
    if timeout <= 0 or limit <= 0:
        raise ValueError("Control read timeout and limit must be positive")
    deadline = time.monotonic() + timeout
    handle = native.file.CreateFile(
        str(path), CONTROL_READ_ACCESS, CONTROL_READ_SHARE, None, 3, 0, None,
    )
    original_error: Exception | None = None
    try:
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Control read deadline expired before reading {path}")
        size = native.file.GetFileSize(handle)
        if size > limit:
            raise ValueError(f"Control snapshot exceeds {limit} bytes: {path}")
        result = 0
        payload = b""
        if size:
            result, data = native.file.ReadFile(handle, size, None)
            payload = bytes(data)
        if result != 0:
            raise OSError(f"Control read returned native status {result}: {path}")
        if len(payload) != size:
            raise OSError(f"Control read was incomplete: {len(payload)}/{size} bytes")
        value = json.loads(payload.decode("utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError(f"Control snapshot must be a JSON object: {path}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Control read deadline expired while reading {path}")
        return value
    except Exception as exc:
        original_error = exc
        raise
    finally:
        try:
            handle.Close()
        except Exception as close_error:
            if original_error is None:
                raise
            original_error.__dict__.setdefault("cleanup_errors", []).append(str(close_error))


def remaining_line(function: Callable[..., Any]) -> int:
    source, first = inspect.getsourcelines(function)
    tree = ast.parse("".join(source))
    lines = [node.lineno for node in ast.walk(tree)
             if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id == "remaining" for target in node.targets)]
    if len(lines) != 1:
        raise ValueError("Unchanged write_frame remaining assignment must be identifiable")
    return first + lines[0] - 1


def wait_budget(deadline: float | None, now: float) -> float:
    return 2.0 if deadline is None else max(0.0, min(2.0, deadline - now - 0.250))


class Observer:
    def __init__(self, control: Path, output: Path) -> None:
        self.control = control
        self.output = output
        self.write_code = production.write_frame.__code__
        self.references = [
            (production.write_frame, production.write_frame.__code__),
            (production._listen_native, production._listen_native.__code__),
            (production.WindowsSecurity.verify_server, production.WindowsSecurity.verify_server.__code__),
            (production.WindowsSecurity.finish_io, production.WindowsSecurity.finish_io.__code__),
            (production.WindowsSecurity.read, production.WindowsSecurity.read.__code__),
            (production.WindowsSecurity.write, production.WindowsSecurity.write.__code__),
            (production.WindowsSecurity.release_io_handle,
             production.WindowsSecurity.release_io_handle.__code__),
            (production.WindowsSecurity._close_pending_io,
             production.WindowsSecurity._close_pending_io.__code__),
        ]
        self.line = remaining_line(production.write_frame)
        self.lock = threading.Lock()
        self.fired: set[str] = set()
        self.native = production.WindowsSecurity()
        self.stream: TextIO | None = None
        self.errors: dict[str, Any] = {}
        self.plan_lock = threading.Lock()
        self.plan_signature: tuple[int, int, int, int, int] | None = None
        self.plan_snapshot: dict[str, Any] | None = None

    def _failure(self, stage: str, exc: Exception) -> None:
        self.errors.setdefault(stage, {"type": type(exc).__name__, "errno": getattr(exc, "errno", None),
                                       "winerror": getattr(exc, "winerror", None)})

    def record(self, event: str, **fields: Any) -> None:
        case_id = fields.pop("case_id", "")
        line = json.dumps({"event": event, "case_id": case_id, "time": time.monotonic(), "pid": os.getpid(),
                           "thread": threading.get_ident(), **fields}) + "\n"
        with self.lock:
            if self.stream is None or self.errors:
                return
            stage = "write"
            try:
                if self.stream.write(line) != len(line):
                    raise OSError("Short controlled trace write")
                stage = "flush"
                self.stream.flush()
            except Exception as exc:
                # Never replace a listener exception with a trace callback failure.
                self._failure(stage, exc)

    def plan(self) -> dict[str, Any]:
        with self.plan_lock:
            stat = self.control.stat()
            signature = (
                stat.st_dev,
                stat.st_ino,
                stat.st_size,
                stat.st_mtime_ns,
                stat.st_ctime_ns,
            )
            if signature == self.plan_signature and self.plan_snapshot is not None:
                return self.plan_snapshot
            snapshot = read_control_json(self.native, self.control)
            self.plan_signature = signature
            self.plan_snapshot = snapshot
            return snapshot

    def trace(self, frame: FrameType, event: str, argument: Any) -> Any:
        if frame.f_code.co_filename != production.__file__:
            return None
        plan = self.plan()
        case = plan.get("case_id", "")
        if event == "exception":
            exc = argument[1]
            self.record("python_exception", case_id=case, function=frame.f_code.co_name,
                        error=type(exc).__name__, winerror=getattr(exc, "winerror", None))
        if frame.f_code.co_name == "finish_io" and event == "line" and frame.f_locals.get("wait") == 258:
            self.record("deadline_wait", case_id=case, wait=258)
        if frame.f_code is self.write_code and case and case not in self.fired:
            parent = frame.f_back
            request = parent.f_locals.get("request") if parent else None
            candidate = getattr(request, "candidate_id", None)
            mode = plan.get("mode")
            response = frame.f_locals.get("result", {})
            matched = candidate == plan.get("candidate_id")
            first = mode == "normal" and event == "call"
            fallback = mode == "fallback" and event == "call" and response.get("code") == "RESPONSE_TOO_LARGE"
            partial = mode == "partial" and event == "line" and frame.f_lineno == self.line and frame.f_locals.get("offset") == 65536
            if matched and (first or fallback or partial):
                self.fired.add(case)
                deadline = frame.f_locals.get("deadline") if partial else None
                budget = wait_budget(deadline, time.monotonic())
                self.record("gate_enter", case_id=case, mode=mode, deadline=deadline, budget=budget)
                if budget <= 0:
                    self.record("harness_blocked", case_id=case, reason="No safe remaining production deadline budget")
                    return self.trace
                arrival = self.native.event.OpenEvent(2, False, plan["arrival"])
                release = self.native.event.OpenEvent(0x100000, False, plan["release"])
                try:
                    self.native.event.SetEvent(arrival)
                    wait = self.native.event.WaitForSingleObject(release, max(1, int(budget * 1000)))
                    self.record("gate_exit", case_id=case, wait=wait, deadline=deadline)
                    if wait != 0:
                        self.record("harness_blocked", case_id=case, reason="Gate release timeout")
                finally:
                    arrival.Close()
                    release.Close()
        return self.trace

    def profile(self, frame: FrameType, event: str, argument: Any) -> None:
        if frame.f_code.co_filename == production.__file__ and event in {"c_call", "c_return", "c_exception"}:
            name = getattr(argument, "__name__", "")
            if name in {"WriteFile", "ReadFile", "WaitForSingleObject", "CancelIo", "GetOverlappedResult", "Close"}:
                self.record(event, case_id=self.plan().get("case_id", ""), api=name,
                            function=frame.f_code.co_name)
                pending = frame.f_locals.get("pending")
                closed_handle = (
                    frame.f_locals.get("handle")
                    if frame.f_code.co_name == "release_io_handle"
                    else getattr(pending, "handle", None)
                    if frame.f_code.co_name == "_close_pending_io"
                    else None
                )
                if (
                    event == "c_return" and name == "Close"
                    and getattr(argument, "__self__", None) is closed_handle
                ):
                    current = [
                        production.write_frame, production._listen_native,
                        production.WindowsSecurity.verify_server,
                        production.WindowsSecurity.finish_io,
                        production.WindowsSecurity.read,
                        production.WindowsSecurity.write,
                        production.WindowsSecurity.release_io_handle,
                        production.WindowsSecurity._close_pending_io,
                    ]
                    unchanged = all(actual is function and actual.__code__ is code
                                    for actual, (function, code) in zip(current, self.references))
                    self.record("connection_closed", case_id=self.plan().get("case_id", ""),
                                code_references_unchanged=unchanged)

    def run(self) -> None:
        previous = (threading.gettrace(), threading.getprofile(), sys.gettrace(), sys.getprofile())
        try:
            # Acquire the file under the service identity, never in a listener callback.
            try:
                self.stream = self.output.open("x", encoding="utf-8")
            except Exception as exc:
                self._failure("open", exc)
                raise
            self.record("observer_installed", unchanged_code=production.write_frame.__code__ is self.write_code,
                        remaining_line=self.line)
            if self.errors:
                raise OSError("Initial controlled trace write failed")
            threading.settrace(self.trace)
            threading.setprofile(self.profile)
            sys.settrace(self.trace)
            sys.setprofile(self.profile)
            production._service_host("authority")
        finally:
            sys.setprofile(previous[3])
            sys.settrace(previous[2])
            threading.setprofile(previous[1])
            threading.settrace(previous[0])
            with self.lock:
                stream, self.stream = self.stream, None
                if stream is not None:
                    try:
                        stream.close()
                    except Exception as exc:
                        self._failure("close", exc)
            # Missing receipts also fail coordinator finalization.
            try:
                self.output.with_suffix(".status.json").write_text(json.dumps({
                    "pid": os.getpid(), "errors": self.errors, "complete": not self.errors,
                }), encoding="utf-8")
            except OSError:
                print("Controlled trace receipt unavailable", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="Test-only native SCM hosts, never a production replacement")
    parser.add_argument("role", choices=("authority", "authority_sidecar", "validator", "pipe_reproduction"))
    parser.add_argument("--control", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if os.name != "nt" or production.INSTALL_ROOT not in Path(__file__).resolve().parents:
        parser.error("Test hosts require the protected disposable Windows deployment")
    if args.role == "authority":
        Observer(args.control, args.output).run()
        return
    if args.role == "authority_sidecar":
        sys.path.insert(0, str(Path(__file__).parent))
        from native_probe import _token, perform

        def run_sidecar() -> None:
            report: dict[str, Any] = {"phase": "starting"}

            def publish() -> None:
                temporary = args.output.with_suffix(".tmp")
                temporary.write_text(json.dumps(report), encoding="utf-8")
                temporary.replace(args.output)

            try:
                native = production.WindowsSecurity()
                plan = read_control_json(native, args.control)
                report["token"] = _token()
                if report["token"]["sid"] != plan["service_sid"]:
                    raise ValueError("Sidecar identity does not match Authority SID")
                report["phase"] = "armed"
                publish()
                start = native.event.OpenEvent(0x100000, False, plan["start"])
                try:
                    if native.event.WaitForSingleObject(start, 30000) != 0:
                        raise TimeoutError("Sidecar start deadline exceeded")
                finally:
                    start.Close()
                report["phase"] = "running"
                publish()
                report["result"] = perform(plan)
                report["phase"] = "completed"
            except Exception as error:
                report["phase"] = "failed"
                report["error"] = {"type": type(error).__name__, "message": str(error),
                                   "winerror": getattr(error, "winerror", None)}
            finally:
                publish()

        worker = threading.Thread(target=run_sidecar)
        worker.start()
        try:
            production._service_host("authority")
        finally:
            worker.join()
        return
    import servicemanager
    import win32serviceutil
    sys.path.insert(0, str(Path(__file__).parent))
    from native_probe import _token, perform

    if args.role == "pipe_reproduction":
        import pipe_reproduction

        class PipeReproductionService(win32serviceutil.ServiceFramework):
            _svc_name_ = "UACPAuthority"
            _svc_display_name_ = "UACPAuthority test-only pipe reproduction"

            def __init__(self, arguments: list[str]) -> None:
                super().__init__(arguments)
                self.stop = threading.Event()

            def SvcStop(self) -> None:
                self.ReportServiceStatus(3)
                self.stop.set()

            def SvcDoRun(self) -> None:
                native = None
                report: dict[str, Any] = {
                    "phase": "starting", "token": None, "cases": [], "errors": [],
                }
                resources: list[tuple[dict[str, Any], list[tuple[str, Any]]]] = []

                def publish() -> None:
                    temporary = args.output.with_suffix(".tmp")
                    temporary.write_text(json.dumps(report, indent=2), encoding="utf-8")
                    temporary.replace(args.output)

                try:
                    native = production.WindowsSecurity()
                    plan = read_control_json(native, args.control)
                    report["token"] = _token()
                    if report["token"]["sid"] != plan["service_sid"]:
                        raise ValueError("Service identity does not match discovered Authority SID")
                    for case in plan["cases"]:
                        row, handles = pipe_reproduction.start_server_case(
                            native, case, plan["service_sid"], plan["consumer_sid"],
                        )
                        report["cases"].append(row)
                        resources.append((row, handles))
                    report["phase"] = "ready"
                    publish()
                    deadline = time.monotonic() + 90
                    while not self.stop.wait(0.1):
                        control = read_control_json(native, args.control)
                        if control.get("action") == "release":
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Coordinator release deadline exceeded")
                except Exception as error:
                    report["errors"].append(pipe_reproduction.error_record(error))
                finally:
                    deferred = []
                    if native is not None:
                        for row, handles in resources:
                            if not pipe_reproduction.close_server_case(native, row, handles):
                                deferred.append((row, handles))
                    report["phase"] = "closed"
                    try:
                        publish()
                    finally:
                        if deferred:
                            pipe_reproduction.keep_deferred_io(native, deferred, publish)

        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(PipeReproductionService)
        servicemanager.StartServiceCtrlDispatcher()
        return

    class ControlledValidator(win32serviceutil.ServiceFramework):
        _svc_name_ = "UACPValidator"
        _svc_display_name_ = "UACPValidator controlled acceptance host"

        def __init__(self, arguments: list[str]) -> None:
            super().__init__(arguments)
            self.stop = threading.Event()

        def SvcStop(self) -> None:
            self.ReportServiceStatus(3)
            self.stop.set()

        def SvcDoRun(self) -> None:
            native = production.WindowsSecurity()
            production.verify_deployment(production.load_config(), native, "validator", require_identity=True)
            seen: set[str] = set()
            while not self.stop.wait(0.1):
                plan = read_control_json(native, args.control)
                if plan.get("action") and plan.get("case_id") not in seen:
                    seen.add(plan["case_id"])
                    result = {"case_id": plan["case_id"], "token": _token()}
                    try:
                        result["result"] = perform(plan)
                    except Exception as error:
                        result["error"] = {"type": type(error).__name__, "message": str(error),
                                           "winerror": getattr(error, "winerror", None)}
                    temporary = args.output.with_suffix(".tmp")
                    temporary.write_text(json.dumps(result, indent=2), encoding="utf-8")
                    temporary.replace(args.output)

    servicemanager.Initialize()
    servicemanager.PrepareToHostSingle(ControlledValidator)
    servicemanager.StartServiceCtrlDispatcher()


if __name__ == "__main__":
    main()
