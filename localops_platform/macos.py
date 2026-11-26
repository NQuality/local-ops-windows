"""Existing macOS primitives, isolated from the cross-platform server."""

from __future__ import annotations

import errno
import fcntl
import os
import re
import stat


PLATFORM = {
    "id": "macos",
    "name": "macOS",
    "preview": False,
    "label": "macOS",
    "shortcutModifier": "⌘",
}
CAPABILITIES = {
    "processMonitoring": True,
    "watchedProcesses": True,
    "managedProcessIdentity": True,
    "processKill": True,
    "appControl": True,
    "appAttach": True,
    "consoleControl": True,
    "consoleStop": True,
    "nativePicker": True,
    "faviconFetch": True,
    "configCrud": True,
    "iconCrud": True,
    "logs": True,
    "projectDetection": True,
}


def default_runtime_dirs():
    return (
        os.path.expanduser("~/Library/Application Support/总控台"),
        os.path.expanduser("~/Library/Logs/总控台"),
    )


def current_user_id():
    return os.getuid()


def process_user_id(pid, run_cmd):
    try:
        output = run_cmd(["ps", "-o", "uid=", "-p", str(int(pid))])
        return int(output.strip().splitlines()[0])
    except (IndexError, TypeError, ValueError, OSError):
        return None


def ensure_private_dir(path, log=None):
    if os.path.islink(path):
        raise OSError("私有运行目录不能是符号链接: %s" % path)
    os.makedirs(path, mode=0o700, exist_ok=True)
    if os.path.islink(path) or not os.path.isdir(path):
        raise OSError("私有运行路径不是安全目录: %s" % path)
    try:
        os.chmod(path, 0o700)
    except OSError:
        if log:
            log.warning("无法收紧目录权限: %s", path)


def secure_private_file(path, log=None):
    try:
        if stat.S_ISREG(os.lstat(path).st_mode):
            os.chmod(path, 0o600)
    except OSError:
        if log:
            log.warning("无法收紧文件权限: %s", path)


def storage_health(directories, files):
    issues = []
    for label, path in directories:
        if not os.path.isdir(path):
            issues.append("%s 目录不存在" % label)
        elif not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            issues.append("%s 目录不可读写" % label)
        else:
            try:
                mode = os.lstat(path).st_mode
                if stat.S_ISLNK(mode) or mode & 0o077:
                    issues.append("%s 目录权限不是 0700" % label)
            except OSError as exc:
                issues.append("无法检查 %s 目录: %s" % (label, exc))
    for label, path in files:
        try:
            mode = os.lstat(path).st_mode
        except FileNotFoundError:
            if label == "config":
                issues.append("主配置文件不存在")
            continue
        except OSError as exc:
            issues.append("无法检查 %s: %s" % (label, exc))
            continue
        if not stat.S_ISREG(mode) or mode & 0o077:
            issues.append("%s 文件权限不是 0600" % label)
    return issues


def acquire_instance_lock(path, pid, log=None):
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    lock_file = os.fdopen(fd, "r+", encoding="ascii")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        lock_file.close()
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            return None
        raise
    try:
        os.fchmod(lock_file.fileno(), 0o600)
        lock_file.seek(0)
        lock_file.truncate()
        lock_file.write("%d\n" % pid)
        lock_file.flush()
        os.fsync(lock_file.fileno())
    except OSError:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()
        raise
    return lock_file


def release_instance_lock(lock_file):
    if lock_file is None:
        return
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()


def _parse_etime(value):
    try:
        days = 0
        if "-" in value:
            day, value = value.split("-", 1)
            days = int(day)
        parts = [int(item) for item in value.split(":")]
        if len(parts) == 2:
            hours, minutes, seconds = 0, parts[0], parts[1]
        elif len(parts) == 3:
            hours, minutes, seconds = parts
        else:
            return 0
        return days * 86400 + hours * 3600 + minutes * 60 + seconds
    except (TypeError, ValueError):
        return 0


def scan_listeners(run_cmd):
    output = run_cmd(["lsof", "-iTCP", "-sTCP:LISTEN", "-P", "-n"])
    found = {}
    for line in output.splitlines():
        if not line or line.startswith("COMMAND"):
            continue
        parts = line.split()
        if len(parts) < 9:
            continue
        try:
            pid = int(parts[1])
        except ValueError:
            continue
        port = None
        bind_host = None
        for token in reversed(parts):
            match = re.search(r":(\d+)$", token)
            if match:
                port = int(match.group(1))
                bind_host = token[:match.start()]
                if bind_host.startswith("[") and bind_host.endswith("]"):
                    bind_host = bind_host[1:-1]
                break
        if port is not None:
            found.setdefault((pid, port), set()).add(bind_host or "")
    return found


def ps_snapshot(run_cmd, pids=None, with_uid=True):
    base = ["ps"]
    if pids is None:
        base.append("-ax")
    else:
        pids = [int(item) for item in pids]
        if not pids:
            return {}
        base += ["-p", ",".join(str(item) for item in pids)]
    fields = ["pid"] + (["uid"] if with_uid else []) + [
        "etime", "%cpu", "%mem", "comm"]
    output = run_cmd(base + ["-o", ",".join(fields)])
    args_output = run_cmd(base + ["-o", "pid,args"])
    snapshot = {}
    fixed = 5 if with_uid else 4
    for line in output.splitlines():
        tokens = line.split()
        if len(tokens) < fixed + 1:
            continue
        try:
            pid = int(tokens[0])
        except ValueError:
            continue
        index = 1
        entry = {"args": ""}
        if with_uid:
            try:
                entry["uid"] = int(tokens[1])
            except ValueError:
                entry["uid"] = -1
            index = 2
        entry["etime"] = _parse_etime(tokens[index])
        try:
            entry["cpu"] = float(tokens[index + 1])
            entry["mem"] = float(tokens[index + 2])
        except ValueError:
            entry["cpu"], entry["mem"] = 0.0, 0.0
        entry["comm"] = " ".join(tokens[index + 3:])
        snapshot[pid] = entry
    for line in args_output.splitlines():
        tokens = line.split(None, 1)
        try:
            pid = int(tokens[0])
        except (IndexError, ValueError):
            continue
        if pid in snapshot:
            snapshot[pid]["args"] = tokens[1] if len(tokens) > 1 else ""
    return snapshot


def process_cwds(run_cmd, pids):
    pids = [int(item) for item in pids]
    if not pids:
        return {}
    output = run_cmd(["lsof", "-a", "-p", ",".join(str(item) for item in pids),
                      "-d", "cwd", "-Fn"])
    result, current = {}, None
    for line in output.splitlines():
        if line.startswith("p"):
            try:
                current = int(line[1:])
            except ValueError:
                current = None
        elif line.startswith("n") and current is not None:
            result[current] = line[1:]
    return result


def origin_snapshot(run_cmd):
    table = {}
    for line in run_cmd(["ps", "-axo", "pid=,ppid=,args"]).splitlines():
        tokens = line.split(None, 2)
        if len(tokens) < 2:
            continue
        try:
            pid, ppid = int(tokens[0]), int(tokens[1])
        except ValueError:
            continue
        table[pid] = (ppid, tokens[2] if len(tokens) > 2 else "")
    return table


def pgid_members_map(run_cmd):
    groups = {}
    for line in run_cmd(["ps", "-axo", "pid=,pgid="]).splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        try:
            pid, pgid = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        groups.setdefault(pgid, []).append(pid)
    return groups


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False


def refresh_controller_capabilities(data_dir, logs_dir=None, base_dir=None,
                                    start=False):
    return True, None


def controller_request(data_dir, message_type, payload=None, timeout_ms=8000):
    raise RuntimeError("macOS 不使用 Windows 应用控制器")


def controller_issue():
    return None


def refresh_native_picker_capability():
    return True, None


def pick_native_path(what):
    raise RuntimeError("macOS 选择器由产品层的既有 osascript 实现提供")


def native_picker_issue():
    return None
