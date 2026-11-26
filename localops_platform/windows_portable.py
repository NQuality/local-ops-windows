"""Narrow PyInstaller entry points for the unsigned Windows portable package.

They intentionally contain no product API or business logic: ``server.py``
remains the sole HTTP backend and ``windows_controller.py`` remains the sole
owner of Windows Jobs.  PyInstaller builds this module twice, once as the
windowed console and once as the independently launched controller.
"""

from __future__ import annotations

import argparse
import os
import sys


def console_args(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--preferred-port", type=int)
    return parser.parse_args(argv)


def console_main(argv=None) -> int:
    if os.name != "nt":
        return 2
    args = console_args(argv)
    # Delay the import so frozen startup has already established its one-dir
    # resource root before server.py resolves static assets.
    import server

    result = server.main(
        preferred_port=args.preferred_port,
        open_browser=not args.no_browser,
        log_to_file=True,
    )
    # A second double click detects the existing data-dir lock, opens the
    # existing loopback server when it can find it, then exits successfully.
    return 0 if result is not False else 0


def controller_main(argv=None) -> int:
    if os.name != "nt":
        return 2
    # The controller invokes this executable as its bounded CTRL_BREAK helper
    # in a frozen build; all other arguments are its normal pipe-server entry.
    if list(sys.argv[1:] if argv is None else argv)[:1] == ["--send-ctrl-break"]:
        from . import windows_job
        return windows_job.main(argv)
    from . import windows_controller
    return windows_controller.main()


if __name__ == "__main__":
    raise SystemExit(console_main())
