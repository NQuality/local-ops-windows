"""PyInstaller script entry for the independent Windows controller."""

from localops_platform.windows_portable import controller_main


if __name__ == "__main__":
    raise SystemExit(controller_main())
