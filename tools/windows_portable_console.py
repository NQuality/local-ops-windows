"""PyInstaller script entry for the windowed Windows portable console."""

from localops_platform.windows_portable import console_main


if __name__ == "__main__":
    raise SystemExit(console_main())
