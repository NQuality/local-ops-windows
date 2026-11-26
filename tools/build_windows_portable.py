#!/usr/bin/env python3
"""Build a local-only, reproducible-layout Windows PyInstaller staging ZIP.

This is deliberately separate from ``build_release.py``.  It never creates a
formal release artefact, refuses an existing staging directory, and packages
only two one-dir executables plus immutable program resources.  Runtime state
is always created by the executables below ``%LOCALAPPDATA%\\LocalOps`` (or the
explicit test override), never beside the portable installation.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import zipfile


ROOT = Path(__file__).resolve().parent.parent
CONSOLE_NAME = "总控台.exe"
CONTROLLER_NAME = "LocalOpsController.exe"
PACKAGE_NAME = "总控台-Portable-Test"
MANIFEST_NAME = "portable-manifest.json"
CHECKSUM_NAME = "portable-test.zip.sha256"
BUILD_REQUIREMENTS = "requirements-windows-build.txt"
SOURCE_DATE_EPOCH = 1_704_067_200
ZIP_MIN_EPOCH = 315532800
ZIP_MAX_EPOCH = 4354819198

REQUIRED_SOURCES = (
    "VERSION", "LICENSE", "THIRD_PARTY_NOTICES.md", BUILD_REQUIREMENTS,
    "server.py", "localops_platform/windows_portable.py", "localops_platform/compose.py",
    "localops_platform/windows_picker.py",
    "localops_platform/windows_controller.py",
    "localops_platform/windows_job.py",
    "tools/windows_portable_console.py",
    "tools/windows_portable_controller.py",
    "static/index.html", "static/themes/ops.css", "static/themes/ops.json",
    "static/fonts/GeistMono-Variable.woff2",
    "static/assets/brand-mark.png", "static/assets/favicon.ico",
    "licenses/Geist-OFL-1.1.txt", "licenses/Lucide-LICENSE.txt",
)
SENSITIVE_NAME_RE = re.compile(
    r"(?i)(?:^|[-_.])(secret|credential|token|config|cache|log)(?:[-_.]|$)"
)
SENSITIVE_EXACT = {
    "controller.secret", "controller.json", "controller-state.json",
    "config.json", "config.json.bak", "console.lock", "controller.lock",
}
PATH_MARKERS = (
    re.compile(rb"(?i)[a-z]:[\\/]+users[\\/]+[^\\/\x00\r\n]{1,128}"),
    re.compile(rb"/(?:users|home)/[^/\x00\r\n]{1,128}", re.I),
)
NATIVE_RUNTIME_SUFFIXES = {".dll", ".pyd", ".zip"}


class PortableBuildError(RuntimeError):
    """A fail-closed portable staging validation failure."""


@dataclass(frozen=True)
class PayloadEntry:
    relative: str
    size: int
    sha256: str


def fail(message: str) -> None:
    raise PortableBuildError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def archive_timestamp() -> tuple[int, int, int, int, int, int]:
    raw = os.environ.get("SOURCE_DATE_EPOCH")
    try:
        epoch = int(raw, 10) if raw is not None else SOURCE_DATE_EPOCH
    except ValueError as exc:
        raise PortableBuildError("SOURCE_DATE_EPOCH 必须是整数秒") from exc
    epoch = min(max(epoch, ZIP_MIN_EPOCH), ZIP_MAX_EPOCH)
    value = list(time.gmtime(epoch)[:6])
    value[5] -= value[5] % 2
    return tuple(value)  # type: ignore[return-value]


def build_requirement_pins(path: Path = ROOT / BUILD_REQUIREMENTS) -> dict[str, str]:
    if not path.is_file():
        fail(f"缺少 Windows build requirements：{path}")
    result = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.!+-]+)", line)
        if not match:
            fail("Windows build requirements 必须只含精确 == 锁定")
        result[match.group(1).casefold()] = match.group(2)
    required = {"psutil", "pywin32", "pyinstaller", "pyinstaller-hooks-contrib",
                "altgraph", "packaging", "pefile", "pywin32-ctypes", "setuptools"}
    if set(result) != required:
        fail("Windows build requirements 锁定集合不完整或含未审计依赖")
    return result


def require_windows_python(python: Path) -> None:
    if os.name != "nt":
        fail("Windows portable staging 只能在 Windows 构建")
    if not python.is_file():
        fail(f"构建 Python 不存在：{python}")
    probe = subprocess.run(
        [str(python), "-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15,
    )
    if probe.returncode != 0 or probe.stdout.strip() != "3.12":
        fail("Windows portable build 必须使用实际 CPython 3.12")


def validate_build_environment(python: Path) -> None:
    require_windows_python(python)
    pins = build_requirement_pins()
    program = "import importlib.metadata as m; print(m.version('PyInstaller'))"
    result = subprocess.run([str(python), "-c", program], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=15)
    if result.returncode != 0 or result.stdout.strip() != pins["pyinstaller"]:
        fail("构建 Python 未安装 requirements-windows-build.txt 的 PyInstaller 锁定版本")


def is_safe_staging_dir(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if resolved == ROOT.resolve() or ROOT.resolve() in resolved.parents and not {
            "build", "tmp", "dist", "release"}.intersection(
                part.casefold() for part in resolved.relative_to(ROOT.resolve()).parts):
        fail("staging 目录不得是源码或其未排除子目录")
    if resolved.exists():
        fail(f"staging 目录必须尚不存在，拒绝覆盖：{resolved}")
    return resolved


def validate_source() -> None:
    missing = [name for name in REQUIRED_SOURCES if not (ROOT / name).is_file()]
    if missing:
        fail("portable 构建来源缺失：" + "、".join(missing))
    for forbidden in (ROOT / "data", ROOT / "build", ROOT / "dist", ROOT / "release"):
        # These trees are never input.  Their presence is allowed because they
        # are protected local artifacts, but a required source may not point in.
        if forbidden.is_symlink():
            fail(f"portable 构建拒绝符号链接目录：{forbidden}")
    if not (ROOT / "static").is_dir() or not (ROOT / "licenses").is_dir():
        fail("portable 构建缺少静态资源或许可证目录")


def run_checked(args: list[str], cwd: Path) -> None:
    environment = os.environ.copy()
    # PyInstaller documents both inputs as necessary for reproducible builds:
    # hash randomization changes archive ordering, while SOURCE_DATE_EPOCH
    # controls the Windows PE build timestamp.
    environment["PYTHONHASHSEED"] = "0"
    environment["SOURCE_DATE_EPOCH"] = str(SOURCE_DATE_EPOCH)
    completed = subprocess.run(args, cwd=str(cwd), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace",
                               env=environment)
    if completed.returncode:
        tail = (completed.stdout or "")[-6000:]
        fail("PyInstaller 构建失败：\n" + tail)


def pyinstaller_args(python: Path, name: str, entry: Path, dist: Path,
                     work: Path, spec: Path, contents: str, *, console: bool) -> list[str]:
    data_sep = os.pathsep
    args = [str(python), "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
            "--name", name, "--distpath", str(dist), "--workpath", str(work),
            "--specpath", str(spec), "--contents-directory", contents,
            "--paths", str(ROOT), "--hidden-import", "pywintypes",
            "--hidden-import", "win32api", "--hidden-import", "win32con",
            "--hidden-import", "win32event", "--hidden-import", "win32file",
            "--hidden-import", "win32pipe", "--hidden-import", "win32security",
            "--hidden-import", "win32timezone",
            "--hidden-import", "localops_platform.windows_picker"]
    args.append("--console" if console else "--windowed")
    if name == "总控台":
        for source, target in ((ROOT / "static", "static"), (ROOT / "VERSION", "."),
                               (ROOT / "LICENSE", "."),
                               (ROOT / "THIRD_PARTY_NOTICES.md", "."),
                               (ROOT / "licenses", "licenses")):
            args.extend(["--add-data", f"{source}{data_sep}{target}"])
    args.append(str(entry))
    return args


def copy_tree_without_links(source: Path, destination: Path) -> None:
    if not source.is_dir():
        fail(f"PyInstaller 输出缺失：{source}")
    for member in source.rglob("*"):
        if member.is_symlink():
            fail(f"PyInstaller 输出包含符号链接：{member}")
        if not member.is_file() and not member.is_dir():
            fail(f"PyInstaller 输出包含非普通文件：{member}")
    shutil.copytree(source, destination)


def assemble_one_dir(stage: Path, python: Path) -> Path:
    raw_dist = stage / "pyinstaller-dist"
    raw_work = stage / "pyinstaller-work"
    raw_spec = stage / "pyinstaller-spec"
    raw_dist.mkdir(parents=True)
    raw_work.mkdir()
    raw_spec.mkdir()
    run_checked(pyinstaller_args(
        python, "总控台", ROOT / "tools" / "windows_portable_console.py",
        raw_dist, raw_work / "console", raw_spec, "_console", console=False), ROOT)
    run_checked(pyinstaller_args(
        python, "LocalOpsController", ROOT / "tools" / "windows_portable_controller.py",
        # The controller is always launched detached/CREATE_NO_WINDOW by the
        # HTTP EXE, so this never leaves a user-visible console.  It must keep
        # the console subsystem, however: its fixed-purpose child helper has
        # to AttachConsole and emit CTRL_BREAK to a verified service group.
        raw_dist, raw_work / "controller", raw_spec, "_controller", console=True), ROOT)
    package = stage / PACKAGE_NAME
    copy_tree_without_links(raw_dist / "总控台", package)
    controller_source = raw_dist / "LocalOpsController"
    controller_exe = controller_source / CONTROLLER_NAME
    controller_contents = controller_source / "_controller"
    if not controller_exe.is_file() or not controller_contents.is_dir():
        fail("PyInstaller controller one-dir 输出不完整")
    shutil.copy2(controller_exe, package / CONTROLLER_NAME)
    copy_tree_without_links(controller_contents, package / "_controller")
    # Preserve the named user-facing entry regardless of the build host codepage.
    if not (package / CONSOLE_NAME).is_file():
        fail("PyInstaller console one-dir 输出不完整")
    return package


def relative_files(root: Path, *, include_manifest: bool = True) -> list[Path]:
    if not root.is_dir():
        fail(f"portable 目录不存在：{root}")
    files = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if path.is_symlink():
            fail(f"portable 包含符号链接：{relative.as_posix()}")
        if path.is_dir():
            continue
        if not path.is_file():
            fail(f"portable 包含非普通文件：{relative.as_posix()}")
        if not include_manifest and relative.as_posix() == MANIFEST_NAME:
            continue
        files.append(path)
    return sorted(files, key=lambda value: value.relative_to(root).as_posix())


def validate_installation_tree(package: Path) -> None:
    expected = (
        package / CONSOLE_NAME, package / CONTROLLER_NAME,
        package / "_console" / "static" / "index.html",
        package / "_console" / "static" / "themes" / "ops.css",
        package / "_console" / "static" / "themes" / "ops.json",
        package / "_console" / "static" / "fonts" / "GeistMono-Variable.woff2",
        package / "_console" / "static" / "assets" / "brand-mark.png",
        package / "_console" / "static" / "assets" / "favicon.ico",
        package / "_console" / "LICENSE",
        package / "_console" / "THIRD_PARTY_NOTICES.md",
        package / "_console" / "licenses" / "Geist-OFL-1.1.txt",
        package / "_controller" / "base_library.zip",
    )
    missing = [str(value.relative_to(package)) for value in expected if not value.is_file()]
    if missing:
        fail("portable one-dir 包缺少必须资源：" + "、".join(missing))
    forbidden = []
    root_bytes = os.fsencode(str(ROOT.resolve()))
    home_bytes = os.fsencode(str(Path.home().resolve()))
    staging_bytes = os.fsencode(str(package.parent.resolve()))
    for file in relative_files(package):
        relative = file.relative_to(package)
        lowered = relative.name.casefold()
        if lowered in SENSITIVE_EXACT or SENSITIVE_NAME_RE.search(lowered):
            forbidden.append(relative.as_posix())
            continue
        if lowered.endswith((".log", ".pyc", ".pyo", ".pdb", ".tmp")):
            forbidden.append(relative.as_posix())
            continue
        data = file.read_bytes()
        if root_bytes in data or home_bytes in data or staging_bytes in data:
            forbidden.append(relative.as_posix() + " (absolute build path)")
            continue
        for marker in PATH_MARKERS:
            if marker.search(data):
                # Official CPython/PyInstaller runtime DLLs and the standard
                # library archive preserve historic compiler/doc strings such
                # as historic compiler or documentation home-directory labels. They are
                # immutable third-party bytes, never this build host's path,
                # and cannot carry LocalOps state.  All product resources and
                # every current-machine checkout, account, or output path still fails
                # closed above; a generic path anywhere else also fails.
                native_runtime = (relative.parts[:1] in (("_console",), ("_controller",))
                                  and file.suffix.casefold() in NATIVE_RUNTIME_SUFFIXES)
                if not native_runtime:
                    forbidden.append(relative.as_posix() + " (user absolute path)")
                break
    if forbidden:
        fail("portable 包含敏感/调试/绝对路径内容：" + "、".join(forbidden))


def payload_entries(package: Path) -> list[PayloadEntry]:
    return [PayloadEntry(
        path.relative_to(package).as_posix(), path.stat().st_size, sha256(path))
        for path in relative_files(package, include_manifest=False)
    ]


def write_manifest(package: Path) -> list[PayloadEntry]:
    entries = payload_entries(package)
    document = {
        "format": 1,
        "package": PACKAGE_NAME,
        "entries": [entry.__dict__ for entry in entries],
    }
    (package / MANIFEST_NAME).write_text(
        json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    return entries


def verify_manifest(package: Path) -> list[PayloadEntry]:
    try:
        value = json.loads((package / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PortableBuildError("portable manifest 不可读取") from exc
    if value.get("format") != 1 or value.get("package") != PACKAGE_NAME:
        fail("portable manifest 格式或包名无效")
    expected = [entry.__dict__ for entry in payload_entries(package)]
    if value.get("entries") != expected:
        fail("portable manifest 与实际 one-dir 内容不一致")
    return [PayloadEntry(**entry) for entry in expected]


def zip_info(relative: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(f"{PACKAGE_NAME}/{relative}", archive_timestamp())
    info.create_system = 3
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    info.extra = b""
    info.comment = b""
    return info


def write_archive(package: Path, output: Path) -> str:
    files = relative_files(package)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in files:
            archive.writestr(zip_info(path.relative_to(package).as_posix()),
                             path.read_bytes())
    checksum = sha256(output)
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{checksum}  {output.name}\n", encoding="utf-8", newline="\n")
    return checksum


def verify_archive(package: Path, output: Path) -> str:
    expected = [f"{PACKAGE_NAME}/{path.relative_to(package).as_posix()}"
                for path in relative_files(package)]
    try:
        with zipfile.ZipFile(output, "r") as archive:
            infos = archive.infolist()
            if archive.comment or [info.filename for info in infos] != expected:
                fail("portable ZIP 成员、顺序或注释不符合规范")
            if archive.testzip():
                fail("portable ZIP CRC 校验失败")
            for info in infos:
                if (info.date_time != archive_timestamp() or info.create_system != 3
                        or info.compress_type != zipfile.ZIP_STORED or info.extra
                        or info.comment):
                    fail("portable ZIP 元数据未规范化")
    except (OSError, zipfile.BadZipFile) as exc:
        raise PortableBuildError("无法读取 portable ZIP") from exc
    checksum = sha256(output)
    expected_checksum = f"{checksum}  {output.name}\n"
    actual_checksum = output.with_suffix(output.suffix + ".sha256").read_text(
        encoding="utf-8")
    if actual_checksum != expected_checksum:
        fail("portable ZIP SHA-256 文件不匹配")
    return checksum


def verify_repeatable_archive(package: Path, output: Path) -> None:
    repeat = output.with_name(".portable-repeat.zip")
    try:
        write_archive(package, repeat)
        if output.read_bytes() != repeat.read_bytes():
            fail("相同 staging 内容的两次 portable ZIP 结果不一致")
    finally:
        repeat.unlink(missing_ok=True)
        repeat.with_suffix(repeat.suffix + ".sha256").unlink(missing_ok=True)


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构建本地验证用 Windows portable staging 包")
    parser.add_argument("--staging-dir", type=Path, required=True,
                        help="尚不存在的明确临时/build staging 目录")
    parser.add_argument("--python", type=Path, default=Path(sys.executable),
                        help="安装 build requirements 的 Windows CPython 3.12")
    parser.add_argument("--verify-only", action="store_true",
                        help="不运行 PyInstaller，只检查已有 staging 包与 ZIP")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    stage = args.staging_dir.expanduser().resolve()
    package = stage / PACKAGE_NAME
    archive = stage / "portable-test.zip"
    if args.verify_only:
        validate_installation_tree(package)
        verify_manifest(package)
        checksum = verify_archive(package, archive)
        verify_repeatable_archive(package, archive)
        print(f"Windows portable staging 校验通过：{package}")
        print(f"SHA-256 {checksum}")
        return 0
    stage = is_safe_staging_dir(args.staging_dir)
    validate_build_environment(args.python)
    validate_source()
    stage.mkdir(parents=True)
    package = assemble_one_dir(stage, args.python)
    validate_installation_tree(package)
    write_manifest(package)
    verify_manifest(package)
    checksum = write_archive(package, archive)
    verify_archive(package, archive)
    verify_repeatable_archive(package, archive)
    print(f"Windows portable test staging 已生成：{package}")
    print(f"ZIP：{archive}")
    print(f"SHA-256 {checksum}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PortableBuildError as exc:
        print(f"portable staging 已拒绝：{exc}", file=sys.stderr)
        raise SystemExit(2)
