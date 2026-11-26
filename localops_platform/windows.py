"""Windows W2 primitives: private storage, SID identity and read-only scans."""

from __future__ import annotations

import os
import subprocess
import time


PLATFORM = {
    "id": "windows",
    "name": "Windows",
    "preview": True,
    "label": "Windows 基础预览",
    "shortcutModifier": "Ctrl",
}
CAPABILITIES = {
    "processMonitoring": True,
    "watchedProcesses": True,
    "managedProcessIdentity": False,
    "processKill": False,
    "appControl": False,
    "appAttach": False,
    "consoleControl": False,
    # The loopback page may shut down only its own HTTP process.  Restarting
    # the console and controlling any caller-selected process remain disabled.
    "consoleStop": True,
    "nativePicker": False,
    "faviconFetch": False,
    "configCrud": True,
    "iconCrud": True,
    "logs": True,
    "projectDetection": True,
}

CONTROLLER_ISSUE = "Windows 应用控制器尚未初始化"
NATIVE_PICKER_ISSUE = "Windows 原生选择器尚未自检"

DEPENDENCY_ISSUES = []
try:
    import psutil
except ImportError as exc:  # pragma: no cover - requires a dependency-free interpreter
    psutil = None
    DEPENDENCY_ISSUES.append("缺少 Windows 监控依赖 psutil: %s" % exc)
try:
    import ntsecuritycon
    import pywintypes
    import win32api
    import win32con
    import win32file
    import win32security
except ImportError as exc:  # pragma: no cover - requires a dependency-free interpreter
    ntsecuritycon = pywintypes = win32api = win32con = win32file = win32security = None
    DEPENDENCY_ISSUES.append("缺少 Windows 安全依赖 pywin32: %s" % exc)

if psutil is None:
    CAPABILITIES["processMonitoring"] = False
    CAPABILITIES["watchedProcesses"] = False


def _require_pywin32():
    if win32security is None:
        raise RuntimeError("Windows 安全组件不可用，请安装 requirements-windows.txt")


def _require_psutil():
    if psutil is None:
        raise RuntimeError("Windows 监控组件不可用，请安装 requirements-windows.txt")


def default_runtime_dirs():
    root = (os.environ.get("LOCALAPPDATA") or
            os.path.join(os.path.expanduser("~"), "AppData", "Local"))
    data = os.path.abspath(os.path.join(root, "LocalOps"))
    return data, os.path.join(data, "Logs")


def _sid_string(sid):
    return win32security.ConvertSidToStringSid(sid) if sid is not None else None


def current_user_id():
    _require_pywin32()
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(
            token, win32security.TokenUser)[0]
        return _sid_string(sid)
    finally:
        token.Close()


def process_user_id(pid, run_cmd=None):
    """Return a process Token SID, failing closed on every access error."""
    _require_pywin32()
    process = None
    token = None
    try:
        process = win32api.OpenProcess(
            win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        token = win32security.OpenProcessToken(process, win32con.TOKEN_QUERY)
        sid = win32security.GetTokenInformation(
            token, win32security.TokenUser)[0]
        return _sid_string(sid)
    except (OSError, TypeError, ValueError, pywintypes.error):
        return None
    finally:
        if token is not None:
            token.Close()
        if process is not None:
            process.Close()


def _is_reparse(path):
    try:
        attrs = os.lstat(path).st_file_attributes
    except AttributeError:
        attrs = win32file.GetFileAttributes(path)
    return bool(attrs & win32con.FILE_ATTRIBUTE_REPARSE_POINT)


def _system_sid():
    return win32security.CreateWellKnownSid(
        win32security.WinLocalSystemSid, None)


def _current_sid():
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        return win32security.GetTokenInformation(
            token, win32security.TokenUser)[0]
    finally:
        token.Close()


def _protect_path(path, is_directory):
    """Install a protected current-user + SYSTEM DACL and current-user owner."""
    _require_pywin32()
    user_sid = _current_sid()
    acl = win32security.ACL()
    inheritance = (win32con.CONTAINER_INHERIT_ACE |
                   win32con.OBJECT_INHERIT_ACE) if is_directory else 0
    acl.AddAccessAllowedAceEx(
        win32security.ACL_REVISION_DS, inheritance,
        ntsecuritycon.FILE_ALL_ACCESS, user_sid)
    acl.AddAccessAllowedAceEx(
        win32security.ACL_REVISION_DS, inheritance,
        ntsecuritycon.FILE_ALL_ACCESS, _system_sid())
    info = (win32security.OWNER_SECURITY_INFORMATION |
            win32security.DACL_SECURITY_INFORMATION |
            win32security.PROTECTED_DACL_SECURITY_INFORMATION)
    win32security.SetNamedSecurityInfo(
        path, win32security.SE_FILE_OBJECT, info, user_sid, None, acl, None)


def _validate_acl(path):
    user = current_user_id()
    system = _sid_string(_system_sid())
    sd = win32security.GetNamedSecurityInfo(
        path, win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION |
        win32security.DACL_SECURITY_INFORMATION)
    owner = _sid_string(sd.GetSecurityDescriptorOwner())
    if owner != user:
        return False, "所有者不是当前用户"
    control, _revision = sd.GetSecurityDescriptorControl()
    if not control & win32security.SE_DACL_PROTECTED:
        return False, "DACL 未禁止继承"
    dacl = sd.GetSecurityDescriptorDacl()
    if dacl is None:
        return False, "DACL 缺失"
    if dacl.GetAceCount() != 2:
        return False, "DACL 条目数量不是当前用户和 SYSTEM 两项"
    allowed = {user, system}
    full_access = set()
    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)
        header, mask, sid = ace[0], ace[1], ace[-1]
        if header[0] != win32security.ACCESS_ALLOWED_ACE_TYPE:
            return False, "DACL 包含非标准允许条目"
        sid_text = _sid_string(sid)
        if sid_text not in allowed:
            return False, "DACL 向其他主体授予访问: %s" % sid_text
        if mask & ntsecuritycon.FILE_ALL_ACCESS == ntsecuritycon.FILE_ALL_ACCESS:
            full_access.add(sid_text)
    missing = allowed - full_access
    if missing:
        return False, "DACL 缺少完整访问主体: %s" % ", ".join(sorted(missing))
    return True, None


def ensure_private_dir(path, log=None):
    _require_pywin32()
    if os.path.lexists(path) and _is_reparse(path):
        raise OSError("私有运行目录不能是 reparse point: %s" % path)
    os.makedirs(path, exist_ok=True)
    if _is_reparse(path) or not os.path.isdir(path):
        raise OSError("私有运行路径不是安全目录: %s" % path)
    _protect_path(path, True)
    ok, error = _validate_acl(path)
    if not ok:
        raise OSError("Windows 私有目录边界无效: %s (%s)" % (path, error))


def secure_private_file(path, log=None):
    _require_pywin32()
    if not os.path.lexists(path):
        return
    if _is_reparse(path) or not os.path.isfile(path):
        raise OSError("私有文件不是普通非 reparse 文件: %s" % path)
    _protect_path(path, False)
    ok, error = _validate_acl(path)
    if not ok:
        raise OSError("Windows 私有文件边界无效: %s (%s)" % (path, error))


def storage_health(directories, files):
    issues = list(DEPENDENCY_ISSUES)
    for label, path in directories:
        if not os.path.isdir(path):
            issues.append("%s 目录不存在" % label)
            continue
        try:
            if _is_reparse(path):
                issues.append("%s 目录是 reparse point" % label)
                continue
            ok, error = _validate_acl(path)
            if not ok:
                issues.append("%s 目录未受当前用户边界保护: %s" % (label, error))
        except (OSError, RuntimeError, pywintypes.error) as exc:
            issues.append("无法检查 %s 目录安全性: %s" % (label, exc))
    for label, path in files:
        if not os.path.exists(path):
            if label == "config":
                issues.append("主配置文件不存在")
            continue
        try:
            if _is_reparse(path) or not os.path.isfile(path):
                issues.append("%s 不是普通非 reparse 文件" % label)
                continue
            ok, error = _validate_acl(path)
            if not ok:
                issues.append("%s 文件未受当前用户边界保护: %s" % (label, error))
        except (OSError, RuntimeError, pywintypes.error) as exc:
            issues.append("无法检查 %s 文件安全性: %s" % (label, exc))
    return issues


class _WindowsLock:
    def __init__(self, handle, overlapped):
        self.handle = handle
        self.overlapped = overlapped


def acquire_instance_lock(path, pid, log=None):
    _require_pywin32()
    if os.path.lexists(path) and _is_reparse(path):
        raise OSError("实例锁不能是 reparse point: %s" % path)
    handle = win32file.CreateFile(
        path,
        win32con.GENERIC_READ | win32con.GENERIC_WRITE,
        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
        None, win32con.OPEN_ALWAYS,
        win32con.FILE_ATTRIBUTE_NORMAL, None)
    overlapped = pywintypes.OVERLAPPED()
    flags = (win32con.LOCKFILE_EXCLUSIVE_LOCK |
             win32con.LOCKFILE_FAIL_IMMEDIATELY)
    try:
        win32file.LockFileEx(handle, flags, 0, 1, overlapped)
    except pywintypes.error as exc:
        handle.Close()
        if exc.winerror in (32, 33):  # sharing / lock violation
            return None
        raise
    try:
        secure_private_file(path, log)
        win32file.SetFilePointer(handle, 0, win32file.FILE_BEGIN)
        win32file.SetEndOfFile(handle)
        win32file.WriteFile(handle, ("%d\n" % pid).encode("ascii"))
        win32file.FlushFileBuffers(handle)
    except Exception:
        win32file.UnlockFileEx(handle, 0, 1, overlapped)
        handle.Close()
        raise
    return _WindowsLock(handle, overlapped)


def release_instance_lock(lock):
    if lock is None:
        return
    try:
        win32file.UnlockFileEx(lock.handle, 0, 1, lock.overlapped)
    finally:
        lock.handle.Close()


def scan_listeners(run_cmd=None):
    _require_psutil()
    found = {}
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status != psutil.CONN_LISTEN or not conn.pid or not conn.laddr:
            continue
        host, port = conn.laddr[0], int(conn.laddr[1])
        found.setdefault((int(conn.pid), port), set()).add(host or "")
    return found


def _command_line(parts):
    if not parts:
        return ""
    try:
        return subprocess.list2cmdline([str(item) for item in parts])
    except (TypeError, ValueError):
        return " ".join(str(item) for item in parts)


def ps_snapshot(run_cmd=None, pids=None, with_uid=True):
    """Read process facts with psutil and admit only confirmed current SID."""
    _require_psutil()
    wanted = None if pids is None else {int(item) for item in pids}
    if wanted == set():
        return {}
    current_sid = current_user_id()
    snapshot = {}
    if wanted is None:
        processes = psutil.process_iter()
    else:
        processes = []
        for pid in wanted:
            try:
                processes.append(psutil.Process(pid))
            except (psutil.NoSuchProcess, psutil.AccessDenied,
                    psutil.ZombieProcess, OSError, ValueError):
                continue
    for process in processes:
        try:
            pid = int(process.pid)
            sid = process_user_id(pid)
            if sid is None or sid != current_sid:
                continue
            name = process.name() or ""
            try:
                executable = process.exe() or ""
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError):
                executable = ""
            try:
                cmdline = process.cmdline()
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError):
                cmdline = []
            try:
                created = float(process.create_time())
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError, ValueError):
                created = time.time()
            try:
                cpu = float(process.cpu_percent(interval=None))
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError, ValueError):
                cpu = 0.0
            try:
                memory = float(process.memory_percent())
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError, ValueError):
                memory = 0.0
            try:
                ppid = int(process.ppid())
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError, ValueError):
                ppid = 0
            snapshot[pid] = {
                "uid": sid if with_uid else None,
                "comm": executable or name,
                "args": _command_line(cmdline) or executable or name,
                "cpu": cpu,
                "mem": memory,
                "etime": max(0, int(time.time() - created)),
                "ppid": ppid,
            }
        except (psutil.NoSuchProcess, psutil.AccessDenied,
                psutil.ZombieProcess, OSError, ValueError):
            continue
    return snapshot


def process_cwds(run_cmd, pids):
    _require_psutil()
    result = {}
    current_sid = current_user_id()
    for pid in {int(item) for item in pids}:
        if process_user_id(pid) != current_sid:
            continue
        try:
            result[pid] = psutil.Process(pid).cwd()
        except (psutil.NoSuchProcess, psutil.AccessDenied,
                psutil.ZombieProcess, OSError):
            # cwd is explicitly best effort; inaccessible processes remain in
            # the monitor with a missing local field.
            continue
    return result


def origin_snapshot(run_cmd=None):
    snapshot = ps_snapshot(None, with_uid=True)
    return {pid: (info.get("ppid", 0), info.get("args", ""))
            for pid, info in snapshot.items()}


def pgid_members_map(run_cmd=None):
    # The platform layer does not create or interpret a Windows PGID analogue.
    return {}


def pid_alive(pid):
    _require_psutil()
    try:
        return psutil.pid_exists(int(pid))
    except (TypeError, ValueError):
        return False


def refresh_controller_capabilities(data_dir, logs_dir=None, base_dir=None,
                                    start=False):
    """Bounded controller self-check; mutate only the two W2 capabilities."""
    global CONTROLLER_ISSUE
    if DEPENDENCY_ISSUES:
        CAPABILITIES["appControl"] = False
        CAPABILITIES["managedProcessIdentity"] = False
        CONTROLLER_ISSUE = DEPENDENCY_ISSUES[0]
        return False, CONTROLLER_ISSUE
    try:
        from .windows_controller import ensure_available, request
        if start:
            result = ensure_available(data_dir, logs_dir, base_dir)
        else:
            result = request(data_dir, "ping", timeout_ms=800)
        controller = result.get("controller") if isinstance(result, dict) else None
        if (not isinstance(controller, dict)
                or controller.get("sid") != current_user_id()
                or not controller.get("controllerId")):
            raise RuntimeError("控制器身份自检失败")
    except Exception as exc:
        CAPABILITIES["appControl"] = False
        CAPABILITIES["managedProcessIdentity"] = False
        CONTROLLER_ISSUE = "Windows 应用控制器不可用: %s" % exc
        return False, CONTROLLER_ISSUE
    CAPABILITIES["appControl"] = True
    CAPABILITIES["managedProcessIdentity"] = True
    CONTROLLER_ISSUE = None
    return True, None


def refresh_native_picker_capability():
    """Probe ``IFileOpenDialog`` without showing UI and update one capability."""
    global NATIVE_PICKER_ISSUE
    try:
        from .windows_picker import probe_native_picker
        probe_native_picker()
    except Exception as exc:
        CAPABILITIES["nativePicker"] = False
        NATIVE_PICKER_ISSUE = "Windows 原生选择器不可用: %s" % exc
        return False, NATIVE_PICKER_ISSUE
    CAPABILITIES["nativePicker"] = True
    NATIVE_PICKER_ISSUE = None
    return True, None


def pick_native_path(what):
    """Open the fixed native picker; fatal COM failures disable it fail-closed."""
    global NATIVE_PICKER_ISSUE
    if what not in ("dir", "script"):
        raise ValueError("what 必须是 dir/script")
    if not CAPABILITIES["nativePicker"]:
        raise RuntimeError(
            NATIVE_PICKER_ISSUE or "Windows 原生选择器不可用")
    from .windows_picker import (
        NativePickerBusyError, NativePickerError, pick_path,
    )
    try:
        return pick_path(what)
    except NativePickerBusyError:
        raise
    except NativePickerError as exc:
        CAPABILITIES["nativePicker"] = False
        NATIVE_PICKER_ISSUE = "Windows 原生选择器不可用: %s" % exc
        raise RuntimeError(NATIVE_PICKER_ISSUE) from exc


def controller_request(data_dir, message_type, payload=None, timeout_ms=8000):
    from .windows_controller import request
    return request(data_dir, message_type, payload, timeout_ms)


def controller_issue():
    return CONTROLLER_ISSUE


def native_picker_issue():
    return NATIVE_PICKER_ISSUE


# Import-time self-check never opens a window.  The copied public capability
# map therefore starts truthful for both source and frozen runtimes.
refresh_native_picker_capability()
