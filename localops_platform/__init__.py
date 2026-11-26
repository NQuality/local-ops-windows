"""Narrow operating-system adapters for LocalOps.

The product and HTTP API remain in :mod:`server`; this package only owns the
small set of primitives whose security or process semantics differ by OS.
"""

from __future__ import annotations

import sys

if sys.platform == "win32":
    from . import windows as _impl
else:
    # LocalOps currently ships on macOS.  Keeping the POSIX implementation
    # selected for non-Windows test hosts preserves the established behaviour
    # without pretending those hosts are a supported distribution target.
    from . import macos as _impl


PLATFORM = _impl.PLATFORM
CAPABILITIES = dict(_impl.CAPABILITIES)
DEPENDENCY_ISSUES = list(getattr(_impl, "DEPENDENCY_ISSUES", ()))

default_runtime_dirs = _impl.default_runtime_dirs
current_user_id = _impl.current_user_id
process_user_id = _impl.process_user_id
ensure_private_dir = _impl.ensure_private_dir
secure_private_file = _impl.secure_private_file
storage_health = _impl.storage_health
acquire_instance_lock = _impl.acquire_instance_lock
release_instance_lock = _impl.release_instance_lock
scan_listeners = _impl.scan_listeners
ps_snapshot = _impl.ps_snapshot
process_cwds = _impl.process_cwds
origin_snapshot = _impl.origin_snapshot
pgid_members_map = _impl.pgid_members_map
pid_alive = _impl.pid_alive
controller_request = _impl.controller_request
controller_issue = _impl.controller_issue
native_picker_issue = _impl.native_picker_issue


def refresh_controller_capabilities(data_dir, logs_dir=None, base_dir=None,
                                    start=False):
    result = _impl.refresh_controller_capabilities(
        data_dir, logs_dir, base_dir, start=start)
    CAPABILITIES.clear()
    CAPABILITIES.update(_impl.CAPABILITIES)
    return result


def refresh_native_picker_capability():
    result = _impl.refresh_native_picker_capability()
    CAPABILITIES.clear()
    CAPABILITIES.update(_impl.CAPABILITIES)
    return result


def pick_native_path(what):
    try:
        return _impl.pick_native_path(what)
    finally:
        CAPABILITIES.clear()
        CAPABILITIES.update(_impl.CAPABILITIES)
