"""Windows W2 application controller and authenticated named-pipe client.

This helper is deliberately smaller than the product HTTP server. It owns Job
Object handles and exposes only a versioned, length-bounded local IPC protocol.
The HTTP process may exit and reconnect without changing a run's ownership.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import struct
import subprocess
import sys
import threading
import time


if os.name != "nt":  # pragma: no cover - Windows-only helper
    raise ImportError("windows_controller is Windows-only")

import msvcrt
import ntsecuritycon
import pywintypes
import win32api
import win32con
import win32event
import win32file
import win32pipe
import win32security

from .windows import (
    acquire_instance_lock, current_user_id, ensure_private_dir,
    process_user_id, release_instance_lock, secure_private_file,
)
from .windows_job import (
    active_process_count, close_handle, create_kill_on_close_job,
    create_process_in_job, job_process_ids, process_exit_code,
    terminate_job,
)


PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 256 * 1024
MAX_COMMAND_CHARS = 32 * 1024
MAX_ENV_ENTRIES = 512
MAX_CLOCK_SKEW_MS = 30_000
REQUEST_TIMEOUT_MS = 8_000
PIPE_BUFFER_BYTES = MAX_MESSAGE_BYTES + 4
PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
APP_ID_RE = re.compile(r"^[0-9a-f]{8}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
PORTABLE_CONTROLLER_NAME = "LocalOpsController.exe"


class ControllerError(RuntimeError):
    """Stable client/protocol error without secret-bearing context."""


def controller_paths(data_dir: str) -> dict[str, str]:
    data_dir = os.path.abspath(data_dir)
    digest = hashlib.sha256(
        (os.path.normcase(data_dir) + "\0" + current_user_id()).encode("utf-8")
    ).hexdigest()[:32]
    return {
        "lock": os.path.join(data_dir, "controller.lock"),
        "secret": os.path.join(data_dir, "controller.secret"),
        "metadata": os.path.join(data_dir, "controller.json"),
        "state": os.path.join(data_dir, "controller-state.json"),
        "pipe": r"\\.\pipe\LocalOpsController-" + digest,
    }


def _read_secret(path: str) -> bytes:
    secure_private_file(path)
    with open(path, "rb") as handle:
        value = handle.read(65)
    if len(value) != 32:
        raise ControllerError("控制器认证秘密无效")
    return value


def ensure_controller_secret(path: str) -> bytes:
    if os.path.exists(path):
        return _read_secret(path)
    value = secrets.token_bytes(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        return _read_secret(path)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    secure_private_file(path)
    return value


def _canonical(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _signature(secret: bytes, value: dict) -> str:
    unsigned = {key: item for key, item in value.items() if key != "auth"}
    return hmac.new(secret, _canonical(unsigned), hashlib.sha256).hexdigest()


def signed_request(secret: bytes, message_type: str,
                   payload: dict | None = None) -> dict:
    value = {
        "version": PROTOCOL_VERSION,
        "type": message_type,
        "requestId": secrets.token_urlsafe(32),
        "sentAtMs": int(time.time() * 1000),
        "payload": payload or {},
    }
    value["auth"] = _signature(secret, value)
    return value


def _signed_response(secret: bytes, request_id: str, ok: bool,
                     result=None, error: str | None = None) -> dict:
    value = {
        "version": PROTOCOL_VERSION,
        "requestId": request_id,
        "ok": bool(ok),
        "result": result if ok else None,
        "error": None if ok else (error or "控制器请求失败"),
    }
    value["auth"] = _signature(secret, value)
    return value


def _encode_message(value: dict) -> bytes:
    payload = _canonical(value)
    if not payload or len(payload) > MAX_MESSAGE_BYTES:
        raise ControllerError("控制器消息长度无效")
    return struct.pack("<I", len(payload)) + payload


def _read_exact(pipe, length: int) -> bytes:
    if length < 0 or length > MAX_MESSAGE_BYTES:
        raise ControllerError("控制器消息长度超限")
    chunks = []
    remaining = length
    while remaining:
        _error, data = win32file.ReadFile(pipe, min(remaining, 64 * 1024))
        if not data:
            raise ControllerError("控制器连接提前关闭")
        chunks.append(bytes(data))
        remaining -= len(data)
    return b"".join(chunks)


def _read_message(pipe) -> dict:
    header = _read_exact(pipe, 4)
    length = struct.unpack("<I", header)[0]
    if length <= 1 or length > MAX_MESSAGE_BYTES:
        raise ControllerError("控制器消息长度无效")
    payload = _read_exact(pipe, length)
    try:
        value = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ControllerError("控制器消息不是有效 JSON") from exc
    if not isinstance(value, dict):
        raise ControllerError("控制器消息根节点必须是对象")
    return value


def _write_message(pipe, value: dict, *, flush: bool = False) -> None:
    data = _encode_message(value)
    offset = 0
    while offset < len(data):
        _error, written = win32file.WriteFile(pipe, data[offset:])
        count = len(written) if isinstance(written, (bytes, bytearray)) else int(written)
        if count <= 0:
            raise ControllerError("控制器连接写入失败")
        offset += count
    if flush:
        win32file.FlushFileBuffers(pipe)


def _pipe_security_attributes():
    sid = current_user_id()
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        "D:P(A;;GA;;;SY)(A;;GA;;;%s)" % sid,
        win32security.SDDL_REVISION_1,
    )
    attributes = pywintypes.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = descriptor
    return attributes


def _verify_pipe_client_process_sid(pipe) -> bool:
    try:
        client_pid = int(win32pipe.GetNamedPipeClientProcessId(pipe))
    except (TypeError, ValueError, pywintypes.error):
        return False
    return process_user_id(client_pid) == current_user_id()


def _verify_pipe_client_impersonated_sid(pipe) -> bool:
    """Validate the Token SID after a request has been read from the pipe."""
    token = None
    try:
        win32security.ImpersonateNamedPipeClient(pipe)
        token = win32security.OpenThreadToken(
            win32api.GetCurrentThread(), win32con.TOKEN_QUERY, True)
        sid = win32security.GetTokenInformation(
            token, win32security.TokenUser)[0]
        return win32security.ConvertSidToStringSid(sid) == current_user_id()
    except pywintypes.error:
        return False
    finally:
        if token is not None:
            token.Close()
        win32security.RevertToSelf()


def _atomic_private_json(path: str, value: dict) -> None:
    parent = os.path.dirname(path) or "."
    name = ".%s.%s.tmp" % (os.path.basename(path), secrets.token_hex(8))
    temporary = os.path.join(parent, name)
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        secure_private_file(temporary)
        os.replace(temporary, path)
        secure_private_file(path)
    finally:
        try:
            os.remove(temporary)
        except OSError:
            pass


class Run:
    def __init__(self, app_id: str, run_id: str, kind: str, job,
                 process_handle, pid: int, started_at: float):
        self.app_id = app_id
        self.run_id = run_id
        self.kind = kind
        self.job = job
        self.process_handle = process_handle
        self.pid = int(pid)
        self.started_at = float(started_at)
        self.completed_at = None
        self.exit_code = None
        self.outcome = None
        self.manual_stop = False
        self.force_stop = False

    def running(self) -> bool:
        return bool(self.job) and active_process_count(self.job) > 0

    def public(self) -> dict:
        running = self.running()
        pids = job_process_ids(self.job) if running else []
        return {
            "appId": self.app_id,
            "runId": self.run_id,
            "kind": self.kind,
            "running": running,
            "pid": self.pid if running else None,
            "pids": pids,
            "startedAt": int(self.started_at * 1000),
            "uptimeSec": (round(max(0.0, time.time() - self.started_at), 3)
                          if running else None),
            "exitCode": self.exit_code,
            "outcome": self.outcome,
            "completedAt": (int(self.completed_at * 1000)
                            if self.completed_at is not None else None),
            "durationSec": (round(max(0.0, self.completed_at - self.started_at), 3)
                            if self.completed_at is not None else None),
        }

    def close(self) -> None:
        close_handle(self.process_handle)
        self.process_handle = None
        close_handle(self.job)
        self.job = None


class Controller:
    def __init__(self, data_dir: str, logs_dir: str):
        self.data_dir = os.path.abspath(data_dir)
        self.logs_dir = os.path.abspath(logs_dir)
        ensure_private_dir(self.data_dir)
        ensure_private_dir(self.logs_dir)
        self.paths = controller_paths(self.data_dir)
        self.secret = ensure_controller_secret(self.paths["secret"])
        self.controller_id = secrets.token_urlsafe(32)
        self.current_sid = current_user_id()
        self.started_at = time.time()
        self.runs: dict[str, Run] = {}
        self.completed: dict[str, dict] = {}
        self.replays: dict[str, int] = {}
        self.lock = threading.RLock()
        self.console_lock = threading.Lock()
        self.shutdown_event = threading.Event()
        self.pipe = None

    def _metadata(self) -> dict:
        return {
            "version": PROTOCOL_VERSION,
            "controllerId": self.controller_id,
            "pid": os.getpid(),
            "pipe": self.paths["pipe"],
            "sid": self.current_sid,
            "startedAt": int(self.started_at * 1000),
        }

    def persist(self) -> None:
        with self.lock:
            values = []
            for run in list(self.runs.values()):
                try:
                    values.append(run.public())
                except OSError:
                    values.append({"appId": run.app_id, "runId": run.run_id,
                                   "running": False, "outcome": "query_failed"})
            values.extend(self.completed.values())
            _atomic_private_json(self.paths["state"], {
                "version": PROTOCOL_VERSION,
                "controllerId": self.controller_id,
                "updatedAt": int(time.time() * 1000),
                "runs": values,
            })

    def _watch(self, run: Run) -> None:
        while not self.shutdown_event.wait(0.05):
            try:
                if run.running():
                    continue
            except OSError:
                continue
            with self.lock:
                if self.runs.get(run.run_id) is not run:
                    return
                self._complete_run_locked(run)
                return

    def _complete_run_locked(self, run: Run) -> dict:
        """Publish one terminal record before any caller can observe it."""
        existing = self.completed.get(run.run_id)
        if existing is not None:
            return existing
        code = process_exit_code(run.process_handle)
        run.exit_code = code
        run.completed_at = time.time()
        if run.manual_stop:
            run.outcome = "stopped"
            run.exit_code = None
        elif run.kind == "task":
            run.outcome = ("succeeded" if code == 0 else
                           "canceled" if code == 130 else "failed")
        else:
            run.outcome = "exited" if code == 0 else "failed"
        try:
            public = run.public()
        except OSError:
            public = {
                "appId": run.app_id, "runId": run.run_id,
                "kind": run.kind, "running": False,
                "pid": None, "pids": [],
                "startedAt": int(run.started_at * 1000),
                "exitCode": run.exit_code, "outcome": run.outcome,
                "completedAt": int(run.completed_at * 1000),
                "durationSec": round(run.completed_at-run.started_at, 3),
            }
        self.completed[run.run_id] = public
        if self.runs.get(run.run_id) is run:
            del self.runs[run.run_id]
        run.close()
        self.persist()
        return public

    def _public_run_locked(self, run: Run) -> dict:
        """Return a running snapshot or atomically finalize a terminal run."""
        public = run.public()
        if public.get("running"):
            return public
        return self._complete_run_locked(run)

    def _run_for_payload(self, payload: dict, require_running=True) -> Run:
        run_id = payload.get("runId")
        controller_id = payload.get("controllerId")
        if controller_id != self.controller_id:
            raise ControllerError("控制器身份不匹配")
        if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
            raise ControllerError("run identity 无效")
        run = self.runs.get(run_id)
        if run is None:
            raise ControllerError("受控运行不存在")
        if payload.get("appId") != run.app_id:
            raise ControllerError("应用身份不匹配")
        if require_running and not run.running():
            raise ControllerError("受控运行已结束")
        for pid in job_process_ids(run.job):
            if process_user_id(pid) != self.current_sid:
                raise ControllerError("Job 成员 SID 无法确认")
        return run

    def start(self, payload: dict) -> dict:
        app_id = payload.get("appId")
        command = payload.get("command")
        cwd = payload.get("cwd")
        kind = payload.get("kind") or "service"
        env = payload.get("env")
        if not isinstance(app_id, str) or not APP_ID_RE.fullmatch(app_id):
            raise ControllerError("应用 id 无效")
        if not isinstance(command, str) or not command.strip() or \
                len(command) > MAX_COMMAND_CHARS or "\0" in command:
            raise ControllerError("Windows command 无效或过长")
        if kind not in ("service", "task"):
            raise ControllerError("应用 kind 无效")
        if (not isinstance(cwd, str) or not os.path.isabs(cwd)
                or not os.path.isdir(cwd)):
            raise ControllerError("Windows cwd 必须是存在的绝对目录")
        if not isinstance(env, dict) or len(env) > MAX_ENV_ENTRIES:
            raise ControllerError("Windows 环境变量无效")
        clean_env = {}
        for key, value in env.items():
            if (not isinstance(key, str) or not key or "=" in key or "\0" in key
                    or not isinstance(value, str) or "\0" in value):
                raise ControllerError("Windows 环境变量包含非法项")
            clean_env[key] = value

        with self.lock:
            for existing in self.runs.values():
                if existing.app_id == app_id and existing.running():
                    raise ControllerError("应用已有受控运行")
        run_id = secrets.token_urlsafe(32)
        job_name = "LocalOps.%s.%s" % (self.controller_id, run_id)
        job = create_kill_on_close_job(job_name)
        process_handle = None
        log_fd = None
        null_fd = None
        try:
            log_path = os.path.join(self.logs_dir, "%s.log" % app_id)
            log_fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                             0o600)
            secure_private_file(log_path)
            null_fd = os.open(os.devnull, os.O_RDONLY)
            os.set_handle_inheritable(msvcrt.get_osfhandle(log_fd), True)
            os.set_handle_inheritable(msvcrt.get_osfhandle(null_fd), True)
            os.write(log_fd, ("\r\n===== Windows 启动于 %s =====\r\n" %
                              time.strftime("%Y-%m-%d %H:%M:%S")).encode("utf-8"))
            process_handle, pid = create_process_in_job(
                job, command, cwd, clean_env,
                msvcrt.get_osfhandle(log_fd), msvcrt.get_osfhandle(null_fd))
            if process_user_id(pid) != self.current_sid:
                terminate_job(job, 1)
                raise ControllerError("新进程 Token SID 无法确认")
            run = Run(app_id, run_id, kind, job, process_handle, pid, time.time())
            job = process_handle = None
            with self.lock:
                self.runs[run_id] = run
                self.persist()
            result = run.public()
            # A task may complete between CreateProcessW and this response.
            # The start acknowledgement still identifies the exact process
            # created, while later terminal status uses pid=None.
            result["pid"] = run.pid
            result["controllerId"] = self.controller_id
            threading.Thread(target=self._watch, args=(run,), daemon=True).start()
            return result
        finally:
            if log_fd is not None:
                os.close(log_fd)
            if null_fd is not None:
                os.close(null_fd)
            close_handle(process_handle)
            close_handle(job)

    def status(self, payload: dict) -> dict:
        run_id = payload.get("runId")
        if run_id is None:
            with self.lock:
                runs_by_id = dict(self.completed)
                for run in list(self.runs.values()):
                    runs_by_id[run.run_id] = self._public_run_locked(run)
                runs = list(runs_by_id.values())
            return {"controller": self._metadata(), "runs": runs}
        if payload.get("controllerId") != self.controller_id:
            return {"found": False, "reason": "controller_mismatch",
                    "controller": self._metadata()}
        with self.lock:
            run = self.runs.get(run_id)
            if run is not None:
                if payload.get("appId") != run.app_id:
                    return {"found": False, "reason": "app_mismatch",
                            "controller": self._metadata()}
                result = self._public_run_locked(run)
                result.update({"found": True, "controllerId": self.controller_id})
                return result
            completed = self.completed.get(run_id)
            if completed is not None:
                if payload.get("appId") != completed.get("appId"):
                    return {"found": False, "reason": "app_mismatch",
                            "controller": self._metadata()}
                return {**completed, "found": True,
                        "controllerId": self.controller_id}
        return {"found": False, "reason": "run_not_found",
                "controller": self._metadata()}

    def stop(self, payload: dict) -> dict:
        timeout_ms = payload.get("timeoutMs", 5000)
        force = payload.get("force", False)
        if type(timeout_ms) is not int or not 0 <= timeout_ms <= 30_000:
            raise ControllerError("停止超时参数无效")
        if type(force) is not bool:
            raise ControllerError("force 参数无效")
        with self.lock:
            run = self._run_for_payload(payload)
            run.manual_stop = True
            run.force_stop = force
        if force:
            try:
                terminate_job(run.job, 1)
            except Exception:
                run.manual_stop = False
                run.force_stop = False
                raise
        else:
            try:
                with self.console_lock:
                    members = job_process_ids(run.job)
                    attach_pid = run.pid if run.pid in members else (
                        members[0] if members else run.pid)
                    self._send_ctrl_break(run.pid, attach_pid)
            except Exception:
                run.manual_stop = False
                raise
        deadline = time.monotonic() + timeout_ms / 1000.0
        while time.monotonic() < deadline:
            if not run.running():
                break
            time.sleep(0.05)
        if run.running():
            # Normal timeout never escalates and the exact identity stays live.
            run.manual_stop = False
            return {"stopped": False, "running": True,
                    "error": "应用未在 %.1f 秒内正常退出，仍保留受控身份" %
                             (timeout_ms / 1000.0)}
        # The watcher publishes the final record asynchronously; return a
        # deterministic stop acknowledgment without clearing server identity.
        return {"stopped": True, "running": False, "forced": force}

    @staticmethod
    def _send_ctrl_break(process_group_id: int, attach_pid: int) -> None:
        """Use a short hidden console helper to signal one verified group.

        The long-lived controller is deliberately detached from the HTTP
        server console so it survives that lifecycle. Windows processes born
        with DETACHED_PROCESS/CREATE_NO_WINDOW cannot later AttachConsole;
        this fixed-purpose helper receives only controller-validated numeric
        identities, creates one hidden console, attaches the target console,
        emits CTRL_BREAK, and exits before the stop wait begins.
        """
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        if getattr(sys, "frozen", False):
            # The portable controller EXE also exposes the tiny, fixed-purpose
            # CTRL_BREAK helper entry.  A frozen process cannot execute a
            # bundled .py module with sys.executable.
            helper_command = [sys.executable]
        else:
            helper_command = [sys.executable,
                              str(Path(__file__).with_name("windows_job.py"))]
        completed = subprocess.run(
            [*helper_command, "--send-ctrl-break",
             str(int(process_group_id)), str(int(attach_pid))],
            cwd=str(Path(__file__).resolve().parents[1]),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=2,
            creationflags=(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
                           | getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10)),
            startupinfo=startup,
        )
        if completed.returncode != 0:
            raise ControllerError("无法向受控 Job 发送 CTRL_BREAK")

    def _validate_request(self, value: dict) -> tuple[str, dict]:
        required = {"version", "type", "requestId", "sentAtMs", "payload", "auth"}
        if set(value) != required:
            raise ControllerError("控制器请求字段无效")
        if value.get("version") != PROTOCOL_VERSION:
            raise ControllerError("控制器协议版本不支持")
        message_type = value.get("type")
        if message_type not in {"ping", "status", "start", "stop", "shutdown"}:
            raise ControllerError("控制器请求类型不支持")
        request_id = value.get("requestId")
        if not isinstance(request_id, str) or not RUN_ID_RE.fullmatch(request_id):
            raise ControllerError("控制器 request id 无效")
        sent_at = value.get("sentAtMs")
        if type(sent_at) is not int or abs(int(time.time() * 1000) - sent_at) > MAX_CLOCK_SKEW_MS:
            raise ControllerError("控制器请求已过期")
        payload = value.get("payload")
        if not isinstance(payload, dict):
            raise ControllerError("控制器 payload 必须是对象")
        auth = value.get("auth")
        if not isinstance(auth, str) or not hmac.compare_digest(
                auth, _signature(self.secret, value)):
            raise ControllerError("控制器认证失败")
        now = int(time.time() * 1000)
        with self.lock:
            self.replays = {key: expiry for key, expiry in self.replays.items()
                            if expiry >= now}
            if request_id in self.replays:
                raise ControllerError("控制器请求重放已拒绝")
            self.replays[request_id] = now + MAX_CLOCK_SKEW_MS
        self._validate_payload_fields(message_type, payload)
        return message_type, payload

    @staticmethod
    def _validate_payload_fields(message_type: str, payload: dict) -> None:
        """Reject ambiguous protocol shapes before dispatching an operation."""
        if message_type in {"ping", "shutdown"}:
            expected = set()
        elif message_type == "start":
            expected = {"appId", "command", "cwd", "kind", "env"}
        elif message_type == "stop":
            expected = {"appId", "controllerId", "runId",
                        "timeoutMs", "force"}
        else:  # status: all-runs query or one exact run identity
            expected = (set() if not payload else
                        {"appId", "controllerId", "runId"})
        if set(payload) != expected:
            raise ControllerError("控制器 payload 字段无效")

    def dispatch(self, value: dict) -> dict:
        request_id = value.get("requestId") if isinstance(value, dict) else ""
        try:
            message_type, payload = self._validate_request(value)
            if message_type == "ping":
                result = {"controller": self._metadata(), "healthy": True}
            elif message_type == "status":
                result = self.status(payload)
            elif message_type == "start":
                result = self.start(payload)
            elif message_type == "stop":
                result = self.stop(payload)
            else:
                result = {"shuttingDown": True}
                self.shutdown_event.set()
            return _signed_response(self.secret, request_id, True, result)
        except (ControllerError, OSError, ValueError) as exc:
            return _signed_response(self.secret, request_id, False, error=str(exc))
        except Exception:
            return _signed_response(self.secret, request_id, False,
                                    error="控制器内部错误")

    def serve(self) -> int:
        lock = acquire_instance_lock(self.paths["lock"], os.getpid())
        if lock is None:
            return 3
        try:
            _atomic_private_json(self.paths["metadata"], self._metadata())
            self.persist()
            attributes = _pipe_security_attributes()
            first_instance = True
            while not self.shutdown_event.is_set():
                open_mode = win32pipe.PIPE_ACCESS_DUPLEX
                if first_instance:
                    open_mode |= FILE_FLAG_FIRST_PIPE_INSTANCE
                pipe = win32pipe.CreateNamedPipe(
                    self.paths["pipe"], open_mode,
                    win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE |
                    win32pipe.PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
                    8, PIPE_BUFFER_BYTES, PIPE_BUFFER_BYTES, REQUEST_TIMEOUT_MS,
                    attributes,
                )
                first_instance = False
                self.pipe = pipe
                connected = False
                expired = threading.Event()
                watchdog = None
                try:
                    try:
                        win32pipe.ConnectNamedPipe(pipe, None)
                    except pywintypes.error as exc:
                        if exc.winerror != 535:  # ERROR_PIPE_CONNECTED
                            raise
                    connected = True
                    def expire_connection():
                        expired.set()
                        try:
                            win32file.CloseHandle(pipe)
                        except pywintypes.error:
                            pass
                    watchdog = threading.Timer(
                        REQUEST_TIMEOUT_MS / 1000.0, expire_connection)
                    watchdog.daemon = True
                    watchdog.start()
                    if not _verify_pipe_client_process_sid(pipe):
                        continue
                    request = _read_message(pipe)
                    if not _verify_pipe_client_impersonated_sid(pipe):
                        continue
                    response = self.dispatch(request)
                    _write_message(pipe, response, flush=True)
                except (pywintypes.error, ControllerError, OSError):
                    pass
                finally:
                    if watchdog is not None:
                        watchdog.cancel()
                    if connected and not expired.is_set():
                        try:
                            win32pipe.DisconnectNamedPipe(pipe)
                        except pywintypes.error:
                            pass
                    if not expired.is_set():
                        try:
                            win32file.CloseHandle(pipe)
                        except pywintypes.error:
                            pass
                    self.pipe = None
            return 0
        finally:
            if self.pipe is not None:
                try:
                    win32file.CloseHandle(self.pipe)
                except pywintypes.error:
                    pass
                self.pipe = None
            with self.lock:
                for run in list(self.runs.values()):
                    run.close()  # KILL_ON_JOB_CLOSE is the orphan boundary.
                self.runs.clear()
            release_instance_lock(lock)


def request(data_dir: str, message_type: str, payload: dict | None = None,
            timeout_ms: int = REQUEST_TIMEOUT_MS) -> dict:
    paths = controller_paths(data_dir)
    secret = _read_secret(paths["secret"])
    message = signed_request(secret, message_type, payload)
    result_box = {}
    handle_box = {"handle": None}

    def worker():
        try:
            deadline = time.monotonic() + max(0.05, timeout_ms / 1000.0)
            handle = None
            while handle is None:
                remaining = int(max(1, (deadline - time.monotonic()) * 1000))
                if remaining <= 1 and time.monotonic() >= deadline:
                    raise ControllerError("控制器连接超时")
                try:
                    win32pipe.WaitNamedPipe(paths["pipe"], remaining)
                    handle = win32file.CreateFile(
                        paths["pipe"],
                        win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                        0, None, win32con.OPEN_EXISTING, 0, None)
                except pywintypes.error as exc:
                    if exc.winerror not in (2, 231):  # absent rebuild window / busy
                        raise
                    if time.monotonic() >= deadline:
                        raise ControllerError("控制器连接超时") from exc
                    time.sleep(0.01)
            handle_box["handle"] = handle
            try:
                try:
                    server_pid = int(win32pipe.GetNamedPipeServerProcessId(handle))
                except (TypeError, ValueError, pywintypes.error) as exc:
                    raise ControllerError("无法确认控制器进程身份") from exc
                if process_user_id(server_pid) != current_user_id():
                    raise ControllerError("控制器 Token SID 不匹配")
                _write_message(handle, message)
                result_box["value"] = _read_message(handle)
            finally:
                win32file.CloseHandle(handle)
                handle_box["handle"] = None
        except Exception as exc:
            result_box["error"] = exc

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(max(0.05, timeout_ms / 1000.0))
    if thread.is_alive():
        handle = handle_box.get("handle")
        if handle is not None:
            try:
                win32file.CloseHandle(handle)
            except pywintypes.error:
                pass
        thread.join(1.0)
        raise ControllerError("控制器请求超时")
    if "error" in result_box:
        raise ControllerError("控制器不可用") from result_box["error"]
    value = result_box.get("value")
    if (not isinstance(value, dict) or value.get("version") != PROTOCOL_VERSION
            or value.get("requestId") != message["requestId"]
            or not isinstance(value.get("auth"), str)
            or not hmac.compare_digest(value["auth"], _signature(secret, value))):
        raise ControllerError("控制器响应认证失败")
    if not value.get("ok"):
        raise ControllerError(str(value.get("error") or "控制器请求失败"))
    return value.get("result") or {}


def controller_command(data_dir: str, logs_dir: str,
                       python_executable: str | None = None) -> list[str]:
    """Return the explicit controller entry for source and one-dir builds.

    The packaged HTTP executable never relies on ``-m``.  Its controller is a
    sibling executable that has its own PyInstaller entry point, so it remains
    independently alive after the HTTP process exits.
    """
    args = ["--serve", "--data-dir", os.path.abspath(data_dir),
            "--logs-dir", os.path.abspath(logs_dir)]
    if getattr(sys, "frozen", False):
        try:
            controller_exe = Path(sys.executable).resolve().with_name(
                PORTABLE_CONTROLLER_NAME)
        except OSError as exc:
            raise ControllerError("无法解析 portable controller 入口") from exc
        if (not controller_exe.is_file() or controller_exe.is_symlink()
                or controller_exe.name != PORTABLE_CONTROLLER_NAME):
            raise ControllerError("portable controller 入口缺失或不安全")
        return [str(controller_exe), *args]
    return [python_executable or sys.executable, "-m",
            "localops_platform.windows_controller", *args]


def launch(data_dir: str, logs_dir: str, base_dir: str,
           python_executable: str | None = None) -> int:
    ensure_private_dir(data_dir)
    ensure_private_dir(logs_dir)
    paths = controller_paths(data_dir)
    ensure_controller_secret(paths["secret"])
    log_path = os.path.join(logs_dir, "controller.log")
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    secure_private_file(log_path)
    handle = os.fdopen(fd, "ab", buffering=0)
    try:
        # The controller must survive the HTTP process and its console. It does
        # not AttachConsole itself; ordinary stop uses the bounded hidden
        # fixed-purpose helper above.
        creationflags = (getattr(subprocess, "DETACHED_PROCESS", 0x8) |
                         getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) |
                         getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        proc = subprocess.Popen(
            controller_command(data_dir, logs_dir, python_executable),
            cwd=base_dir, stdin=subprocess.DEVNULL, stdout=handle,
            stderr=subprocess.STDOUT, close_fds=True,
            creationflags=creationflags,
        )
        # Keep the Popen object alive and reap its process handle when the
        # independent helper eventually exits. The daemon thread belongs only
        # to this HTTP process; controller lifetime does not depend on it.
        threading.Thread(target=proc.wait, daemon=True).start()
        return int(proc.pid)
    finally:
        handle.close()


def ensure_available(data_dir: str, logs_dir: str, base_dir: str,
                     timeout_ms: int = 5000) -> dict:
    paths = controller_paths(data_dir)
    if os.path.exists(paths["secret"]):
        try:
            return request(data_dir, "ping", timeout_ms=min(timeout_ms, 1000))
        except (ControllerError, OSError):
            pass
    ensure_controller_secret(paths["secret"])
    launch(data_dir, logs_dir, base_dir)
    deadline = time.monotonic() + timeout_ms / 1000.0
    last_error = None
    while time.monotonic() < deadline:
        try:
            return request(data_dir, "ping", timeout_ms=500)
        except ControllerError as exc:
            last_error = exc
            time.sleep(0.05)
    raise ControllerError("Windows 应用控制器启动失败") from last_error


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--logs-dir", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.serve:
        return 2
    return Controller(args.data_dir, args.logs_dir).serve()


if __name__ == "__main__":
    raise SystemExit(main())
