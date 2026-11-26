"""Minimal Windows ``IFileOpenDialog`` binding for local path selection.

The picker accepts no caller-supplied executable, COM option or initial
content.  It only shows the fixed folder/file dialog configured below and
returns the filesystem path selected by the interactive user.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading


class NativePickerError(RuntimeError):
    """The native picker could not be created or completed safely."""


class NativePickerBusyError(NativePickerError):
    """A picker is already open; this does not invalidate the capability."""


CLSID_FILE_OPEN_DIALOG = "{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"
IID_I_FILE_OPEN_DIALOG = "{D57C7288-D4AD-4768-BE02-9D969532D960}"

CLSCTX_INPROC_SERVER = 0x1
COINIT_APARTMENTTHREADED = 0x2
RPC_E_CHANGED_MODE = 0x80010106
ERROR_CANCELLED_HRESULT = 0x800704C7

FOS_NOCHANGEDIR = 0x00000008
FOS_PICKFOLDERS = 0x00000020
FOS_FORCEFILESYSTEM = 0x00000040
FOS_PATHMUSTEXIST = 0x00000800
FOS_FILEMUSTEXIST = 0x00001000
FOS_DONTADDTORECENT = 0x02000000
SIGDN_FILESYSPATH = 0x80058000

_DIALOG_TITLES = {
    "dir": "选择工作区文件夹",
    "script": "选择启动脚本",
}
_PICKER_LOCK = threading.Lock()


class GUID(ctypes.Structure):
    _fields_ = (
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    )

    @classmethod
    def parse(cls, value: str) -> "GUID":
        result = cls()
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        parser = ole32.CLSIDFromString
        parser.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(cls))
        parser.restype = ctypes.c_long
        hr = parser(value, ctypes.byref(result))
        if _failed(hr):
            raise NativePickerError("Windows COM GUID 初始化失败")
        return result


def _hr_code(value: int) -> int:
    return int(value) & 0xFFFFFFFF


def _failed(value: int) -> bool:
    return bool(_hr_code(value) & 0x80000000)


def _com_method(pointer, index, result_type, *argument_types):
    if not pointer:
        raise NativePickerError("Windows 选择器返回了空 COM 对象")
    table = ctypes.cast(
        pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(
        result_type, ctypes.c_void_p, *argument_types)
    return prototype(table[index])


def _check_hresult(value: int, action: str) -> None:
    if _failed(value):
        raise NativePickerError(
            "%s失败（HRESULT 0x%08X）" % (action, _hr_code(value)))


def _release(pointer) -> None:
    if pointer:
        _com_method(pointer, 2, wintypes.ULONG)(pointer)


def _create_dialog(ole32):
    clsid = GUID.parse(CLSID_FILE_OPEN_DIALOG)
    iid = GUID.parse(IID_I_FILE_OPEN_DIALOG)
    pointer = ctypes.c_void_p()
    create = ole32.CoCreateInstance
    create.argtypes = (
        ctypes.POINTER(GUID), ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
    )
    create.restype = ctypes.c_long
    hr = create(
        ctypes.byref(clsid), None, CLSCTX_INPROC_SERVER,
        ctypes.byref(iid), ctypes.byref(pointer),
    )
    _check_hresult(hr, "创建 Windows 原生选择器")
    return pointer


def _run_in_sta(callback):
    result = {}

    def worker():
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        initialize = ole32.CoInitializeEx
        initialize.argtypes = (ctypes.c_void_p, wintypes.DWORD)
        initialize.restype = ctypes.c_long
        uninitialize = ole32.CoUninitialize
        uninitialize.argtypes = ()
        uninitialize.restype = None
        hr = initialize(None, COINIT_APARTMENTTHREADED)
        initialized = not _failed(hr)
        try:
            if _hr_code(hr) == RPC_E_CHANGED_MODE:
                raise NativePickerError("Windows 选择器线程无法进入 STA 模式")
            _check_hresult(hr, "初始化 Windows 选择器")
            result["value"] = callback(ole32)
        except Exception as exc:  # transported to the request thread
            result["error"] = exc
        finally:
            if initialized:
                uninitialize()

    thread = threading.Thread(
        target=worker, name="localops-native-picker", daemon=True)
    thread.start()
    thread.join()
    if "error" in result:
        error = result["error"]
        if isinstance(error, NativePickerError):
            raise error
        raise NativePickerError("Windows 原生选择器异常：%s" % error) from error
    if "value" not in result:
        raise NativePickerError("Windows 原生选择器未返回结果")
    return result["value"]


def probe_native_picker() -> None:
    """Create and release the COM dialog without showing any UI."""

    def probe(ole32):
        dialog = _create_dialog(ole32)
        _release(dialog)
        return None

    _run_in_sta(probe)


def pick_path(what: str) -> tuple[str | None, bool]:
    """Show the fixed native dialog and return ``(path, canceled)``."""
    if what not in _DIALOG_TITLES:
        raise ValueError("what 必须是 dir/script")
    if not _PICKER_LOCK.acquire(blocking=False):
        raise NativePickerBusyError("已有 Windows 选择窗口正在等待用户操作")
    try:
        return _run_in_sta(lambda ole32: _pick_path_sta(ole32, what))
    finally:
        _PICKER_LOCK.release()


def _pick_path_sta(ole32, what: str) -> tuple[str | None, bool]:
    dialog = _create_dialog(ole32)
    item = ctypes.c_void_p()
    display_name = ctypes.c_void_p()
    try:
        options = wintypes.DWORD()
        get_options = _com_method(
            dialog, 10, ctypes.c_long, ctypes.POINTER(wintypes.DWORD))
        _check_hresult(
            get_options(dialog, ctypes.byref(options)),
            "读取 Windows 选择器选项",
        )
        required = (
            FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST |
            FOS_NOCHANGEDIR | FOS_DONTADDTORECENT
        )
        if what == "dir":
            required |= FOS_PICKFOLDERS
        else:
            required |= FOS_FILEMUSTEXIST
        set_options = _com_method(
            dialog, 9, ctypes.c_long, wintypes.DWORD)
        _check_hresult(
            set_options(dialog, options.value | required),
            "设置 Windows 选择器选项",
        )
        set_title = _com_method(
            dialog, 17, ctypes.c_long, wintypes.LPCWSTR)
        _check_hresult(
            set_title(dialog, _DIALOG_TITLES[what]),
            "设置 Windows 选择器标题",
        )
        show = _com_method(dialog, 3, ctypes.c_long, wintypes.HWND)
        hr = show(dialog, None)
        if _hr_code(hr) == ERROR_CANCELLED_HRESULT:
            return None, True
        _check_hresult(hr, "打开 Windows 选择窗口")

        get_result = _com_method(
            dialog, 20, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
        _check_hresult(
            get_result(dialog, ctypes.byref(item)),
            "获取 Windows 选择结果",
        )
        get_display_name = _com_method(
            item, 5, ctypes.c_long, wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
        )
        _check_hresult(
            get_display_name(
                item, SIGDN_FILESYSPATH, ctypes.byref(display_name)),
            "读取 Windows 选择路径",
        )
        value = ctypes.cast(display_name, wintypes.LPWSTR).value
        if not value:
            raise NativePickerError("Windows 选择器返回了空路径")
        return value, False
    finally:
        if display_name:
            free = ole32.CoTaskMemFree
            free.argtypes = (ctypes.c_void_p,)
            free.restype = None
            free(display_name)
        _release(item)
        _release(dialog)
