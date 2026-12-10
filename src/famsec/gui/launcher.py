"""Stdlib-only startup wrapper for frozen FAMSEC desktop executables.

Guarantees that:
1. Matplotlib writes its cache to a guaranteed-writable per-user directory
   (preventing crashes on restricted university Windows profiles).
2. Any import or startup exception is never swallowed silently in ``--windowed``
   mode: it writes ``FAMSEC_crash.log`` and displays a native OS error dialog.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path


def _prepare_writable_cache_dir() -> None:
    """Point Matplotlib's config/font cache at a safe writable directory."""
    if os.environ.get("MPLCONFIGDIR"):
        return
    candidates = [
        Path.home() / ".famsec" / "mplconfig",
        Path(tempfile.gettempdir()) / "famsec_mplconfig",
    ]
    for cand in candidates:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            os.environ["MPLCONFIGDIR"] = str(cand)
            return
        except OSError:
            continue


def _write_crash_log(tb_text: str) -> Path | None:
    """Write crash traceback + disk-space info to ``FAMSEC_crash.log``."""
    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path.cwd()
    disk_info = ""
    try:
        usage = shutil.disk_usage(tempfile.gettempdir())
        free_mb = usage.free / (1024 * 1024)
        disk_info = f"Temp dir: {tempfile.gettempdir()} ({free_mb:.1f} MB free)\n"
    except OSError:
        pass

    header = (
        f"FAMSEC Startup Error\n"
        f"Platform: {sys.platform} | Python: {sys.version}\n"
        f"Executable: {sys.executable}\n"
        f"Frozen: {getattr(sys, 'frozen', False)}\n"
        f"{disk_info}\n"
    )
    for target in (
        exe_dir / "FAMSEC_crash.log",
        Path.home() / "Desktop" / "FAMSEC_crash.log",
        Path(tempfile.gettempdir()) / "FAMSEC_crash.log",
    ):
        try:
            target.write_text(header + tb_text, encoding="utf-8")
            return target
        except OSError:
            continue
    return None


def _show_native_error(title: str, message: str) -> None:
    """Display a native error dialog without requiring PySide6."""
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
            return
        except Exception:  # noqa: BLE001
            pass
    sys.stderr.write(f"{title}\n{message}\n")


def main() -> None:
    _prepare_writable_cache_dir()
    try:
        from famsec.gui.app import launch_gui

        launch_gui()
    except SystemExit as exc:
        if exc.code not in (None, 0):
            raise
    except BaseException:
        tb_text = traceback.format_exc()
        log_path = _write_crash_log(tb_text)
        loc = f"\n\nFull crash log saved to:\n{log_path}" if log_path else ""
        msg = (
            "FAMSEC encountered an error while starting:\n\n"
            f"{tb_text.splitlines()[-1] if tb_text.splitlines() else 'Unknown error'}"
            f"{loc}\n\n"
            "If you are on Windows and ran the single-file FAMSEC.exe on a low-space or "
            "restricted C: drive, try FAMSEC-Windows-Portable.zip instead."
        )
        _show_native_error("FAMSEC Startup Error", msg)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
