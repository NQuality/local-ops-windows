"""Minimal Win32 Job Object process primitive used by the W2 controller.

The important invariant is that the application is admitted to its dedicated
Job Object by ``PROC_THREAD_ATTRIBUTE_JOB_LIST`` inside ``CreateProcessW``.
There is intentionally no suspended-create/AssignProcessToJobObject fallback:
that sequence has a child-escape window and must fail closed instead.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import subprocess
import sys


if os.name != "nt":  # pragma: no cover - imported only by Windows tests/runtime
    raise ImportError("windows_job is Windows-only")


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000
STARTF_USESHOWWINDOW = 0x00000001
STARTF_USESTDHANDLES = 0x00000100
SW_HIDE = 0
PROC_THREAD_ATTRIBUTE_JOB_LIST = 0x0002000D
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
JOB_OBJECT_BASIC_PROCESS_ID_LIST = 3
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
STILL_ACTIVE = 259
CTRL_BREAK_EVENT = 1
ATTACH_PARENT_PROCESS = wintypes.DWORD(-1).value
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
INFINITE = 0xFFFFFFFF


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
        ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW),
                ("lpAttributeList", wintypes.LPVOID)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE),
                ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD)]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION_STRUCT(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
kernel32.CreateJobObjectW.restype = wintypes.HANDLE
kernel32.SetInformationJobObject.argtypes = [
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
kernel32.SetInformationJobObject.restype = wintypes.BOOL
kernel32.QueryInformationJobObject.argtypes = [
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryInformationJobObject.restype = wintypes.BOOL
kernel32.InitializeProcThreadAttributeList.argtypes = [
    wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
    ctypes.POINTER(ctypes.c_size_t)]
kernel32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
kernel32.UpdateProcThreadAttribute.argtypes = [
    wintypes.LPVOID, wintypes.DWORD, ctypes.c_size_t, wintypes.LPVOID,
    ctypes.c_size_t, wintypes.LPVOID, wintypes.LPVOID]
kernel32.UpdateProcThreadAttribute.restype = wintypes.BOOL
kernel32.DeleteProcThreadAttributeList.argtypes = [wintypes.LPVOID]
kernel32.CreateProcessW.argtypes = [
    wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID,
    wintypes.BOOL, wintypes.DWORD, wintypes.LPVOID, wintypes.LPCWSTR,
    ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION)]
kernel32.CreateProcessW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE,
                                        ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.restype = wintypes.BOOL
kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.TerminateJobObject.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.FreeConsole.restype = wintypes.BOOL
kernel32.AttachConsole.argtypes = [wintypes.DWORD]
kernel32.AttachConsole.restype = wintypes.BOOL
kernel32.SetConsoleCtrlHandler.argtypes = [wintypes.LPVOID, wintypes.BOOL]
kernel32.SetConsoleCtrlHandler.restype = wintypes.BOOL
kernel32.GenerateConsoleCtrlEvent.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.GenerateConsoleCtrlEvent.restype = wintypes.BOOL


def _raise_last_error(label: str) -> None:
    code = ctypes.get_last_error()
    raise OSError(code, "%s: %s" % (label, ctypes.FormatError(code)))


def close_handle(handle) -> None:
    if handle and int(handle) not in (0, INVALID_HANDLE_VALUE):
        kernel32.CloseHandle(handle)


def create_kill_on_close_job(name: str):
    handle = kernel32.CreateJobObjectW(None, name)
    if not handle:
        _raise_last_error("CreateJobObjectW")
    limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel32.SetInformationJobObject(
            handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(limits), ctypes.sizeof(limits)):
        close_handle(handle)
        _raise_last_error("SetInformationJobObject")
    return handle


def _environment_block(env: dict[str, str]):
    entries = []
    for key, value in sorted(env.items(), key=lambda item: item[0].upper()):
        if not key or "=" in key or "\0" in key or "\0" in str(value):
            continue
        entries.append("%s=%s" % (key, value))
    return ctypes.create_unicode_buffer("\0".join(entries) + "\0\0")


def create_process_in_job(job, command: str, cwd: str, env: dict[str, str],
                          stdout_handle, stdin_handle=None):
    """Create hidden ``cmd.exe`` atomically inside ``job``.

    Returns ``(process_handle, pid)``. No code path calls
    ``AssignProcessToJobObject`` after process creation.
    """
    if not isinstance(command, str) or not command.strip():
        raise ValueError("command must be a non-empty string")
    comspec = env.get("COMSPEC") or os.environ.get("COMSPEC") or \
        os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                     "System32", "cmd.exe")
    # ``subprocess.list2cmdline([... command ...])`` applies C-runtime
    # backslash escaping to quotes inside ``command``. cmd.exe does not use
    # that escaping rule, so quoted commands such as ``python -c "..."`` are
    # corrupted. /S requires one raw outer quote pair around the command;
    # quotes that belong to the user command must remain untouched inside it.
    command_line = (subprocess.list2cmdline([comspec])
                    + ' /d /s /c "' + command + '"')
    mutable_command = ctypes.create_unicode_buffer(command_line)
    env_block = _environment_block(env)

    size = ctypes.c_size_t()
    kernel32.InitializeProcThreadAttributeList(None, 1, 0,
                                               ctypes.byref(size))
    if not size.value:
        _raise_last_error("InitializeProcThreadAttributeList(size)")
    attributes = ctypes.create_string_buffer(size.value)
    if not kernel32.InitializeProcThreadAttributeList(
            attributes, 1, 0, ctypes.byref(size)):
        _raise_last_error("InitializeProcThreadAttributeList")
    job_array = (wintypes.HANDLE * 1)(job)
    try:
        if not kernel32.UpdateProcThreadAttribute(
                attributes, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST,
                ctypes.cast(job_array, wintypes.LPVOID),
                ctypes.sizeof(job_array), None, None):
            _raise_last_error("UpdateProcThreadAttribute(JOB_LIST)")
        startup = STARTUPINFOEXW()
        startup.StartupInfo.cb = ctypes.sizeof(startup)
        startup.StartupInfo.dwFlags = STARTF_USESHOWWINDOW | STARTF_USESTDHANDLES
        startup.StartupInfo.wShowWindow = SW_HIDE
        startup.StartupInfo.hStdInput = stdin_handle or wintypes.HANDLE(0)
        startup.StartupInfo.hStdOutput = stdout_handle
        startup.StartupInfo.hStdError = stdout_handle
        startup.lpAttributeList = ctypes.cast(attributes, wintypes.LPVOID)
        info = PROCESS_INFORMATION()
        flags = (EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT |
                 CREATE_NEW_PROCESS_GROUP | CREATE_NEW_CONSOLE)
        if not kernel32.CreateProcessW(
                comspec, mutable_command, None, None, True, flags,
                ctypes.cast(env_block, wintypes.LPVOID), cwd,
                ctypes.byref(startup.StartupInfo), ctypes.byref(info)):
            _raise_last_error("CreateProcessW(JOB_LIST)")
        close_handle(info.hThread)
        return info.hProcess, int(info.dwProcessId)
    finally:
        kernel32.DeleteProcThreadAttributeList(attributes)


def process_exit_code(process_handle):
    code = wintypes.DWORD()
    if not kernel32.GetExitCodeProcess(process_handle, ctypes.byref(code)):
        _raise_last_error("GetExitCodeProcess")
    return None if code.value == STILL_ACTIVE else int(code.value)


def active_process_count(job) -> int:
    info = JOBOBJECT_BASIC_ACCOUNTING_INFORMATION_STRUCT()
    returned = wintypes.DWORD()
    if not kernel32.QueryInformationJobObject(
            job, JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(info), ctypes.sizeof(info), ctypes.byref(returned)):
        _raise_last_error("QueryInformationJobObject(accounting)")
    return int(info.ActiveProcesses)


def job_process_ids(job, maximum: int = 4096) -> list[int]:
    maximum = max(1, min(int(maximum), 4096))
    class PROCESS_ID_LIST(ctypes.Structure):
        _fields_ = [("NumberOfAssignedProcesses", wintypes.DWORD),
                    ("NumberOfProcessIdsInList", wintypes.DWORD),
                    ("ProcessIdList", ctypes.c_size_t * maximum)]
    info = PROCESS_ID_LIST()
    returned = wintypes.DWORD()
    if not kernel32.QueryInformationJobObject(
            job, JOB_OBJECT_BASIC_PROCESS_ID_LIST, ctypes.byref(info),
            ctypes.sizeof(info), ctypes.byref(returned)):
        code = ctypes.get_last_error()
        if code != 234:  # ERROR_MORE_DATA: return the bounded prefix.
            _raise_last_error("QueryInformationJobObject(processes)")
    count = min(int(info.NumberOfProcessIdsInList), maximum)
    return [int(info.ProcessIdList[index]) for index in range(count)]


def terminate_job(job, exit_code: int = 1) -> None:
    if not kernel32.TerminateJobObject(job, int(exit_code) & 0xFFFFFFFF):
        _raise_last_error("TerminateJobObject")


def send_ctrl_break(process_group_id: int, attach_pid: int | None = None) -> None:
    """Attach to the hidden child console and send CTRL_BREAK to its group."""
    # The controller normally has no console. FreeConsole is harmless when it
    # is already detached, and guarantees AttachConsole targets the app.
    kernel32.FreeConsole()
    if not kernel32.AttachConsole(int(attach_pid or process_group_id)):
        _raise_last_error("AttachConsole")
    try:
        if not kernel32.SetConsoleCtrlHandler(None, True):
            _raise_last_error("SetConsoleCtrlHandler(ignore)")
        if not kernel32.GenerateConsoleCtrlEvent(
                CTRL_BREAK_EVENT, int(process_group_id)):
            _raise_last_error("GenerateConsoleCtrlEvent")
    finally:
        kernel32.FreeConsole()
        kernel32.SetConsoleCtrlHandler(None, False)


def main(argv=None) -> int:
    """Fixed-purpose hidden helper for a controller-verified CTRL_BREAK."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3 or args[0] != "--send-ctrl-break":
        return 2
    try:
        group_id = int(args[1])
        attach_pid = int(args[2])
        if group_id <= 0 or attach_pid <= 0:
            return 2
        send_ctrl_break(group_id, attach_pid=attach_pid)
        return 0
    except (OSError, TypeError, ValueError):
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
