"""Stdlib-only startup wrapper for frozen FAMSEC desktop executables.

Guarantees that:
1. On frozen Windows/macOS builds, Qt6 plugin environment variables are
   force-isolated to the bundled PySide6 plugins directory so system-wide Qt5
   variables (e.g. from AIMAll, GaussView, or Anaconda) can never hijack Qt6
   and trigger a silent C++ ``qFatal()`` abort.
2. Matplotlib writes its cache to a guaranteed-writable per-user directory.
3. C++ fatal crashes (``faulthandler``) and Python exceptions always write
   ``FAMSEC_crash.log`` and display a native Windows ``MessageBoxW`` dialog
   instead of exiting silently in ``--windowed`` mode.
"""

from __future__ import annotations

import contextlib
import ctypes
import faulthandler
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path


def _isolate_frozen_qt_environment() -> None:
    """Force Qt6 to use ONLY the bundled PySide6 plugins when frozen."""
    if not getattr(sys, "frozen", False):
        return
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return
    base = Path(meipass)
    # PyInstaller 6 places PySide6 plugins under _internal/PySide6/plugins (Windows)
    # or _internal/PySide6/Qt/plugins (macOS/Linux).
    for candidate in (
        base / "PySide6" / "plugins",
        base / "PySide6" / "Qt" / "plugins",
    ):
        if candidate.is_dir():
            os.environ["QT_PLUGIN_PATH"] = str(candidate)
            plat = candidate / "platforms"
            if plat.is_dir():
                os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plat)
            break

    # Remove any external Qt5 / conda env vars that commonly break Qt6 on Windows
    for bad_var in ("QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE", "QML2_IMPORT_PATH"):
        os.environ.pop(bad_var, None)

    # Ensure Qt6 DLL directory is explicitly registered on Windows Python 3.8+
    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
        for dll_dir in (base, base / "PySide6", base / "shiboken6"):
            if dll_dir.is_dir():
                with contextlib.suppress(OSError):
                    os.add_dll_directory(str(dll_dir))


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


def _crash_log_path() -> Path:
    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path.cwd()
    for target in (
        exe_dir / "FAMSEC_crash.log",
        Path.home() / "Desktop" / "FAMSEC_crash.log",
        Path(tempfile.gettempdir()) / "FAMSEC_crash.log",
    ):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8"):
                pass
            return target
        except OSError:
            continue
    return Path(tempfile.gettempdir()) / "FAMSEC_crash.log"


def _write_crash_log(tb_text: str) -> Path | None:
    """Write crash traceback + environment diagnostics to ``FAMSEC_crash.log``."""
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
        f"Frozen: {getattr(sys, 'frozen', False)} | _MEIPASS: {getattr(sys, '_MEIPASS', None)}\n"
        f"QT_PLUGIN_PATH: {os.environ.get('QT_PLUGIN_PATH')}\n"
        f"QT_QPA_PLATFORM_PLUGIN_PATH: {os.environ.get('QT_QPA_PLATFORM_PLUGIN_PATH')}\n"
        f"{disk_info}\n"
    )
    try:
        target = _crash_log_path()
        target.write_text(header + tb_text, encoding="utf-8")
        return target
    except OSError:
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
    _isolate_frozen_qt_environment()
    _prepare_writable_cache_dir()

    # Enable C-level faulthandler so even a native segfault/abort writes a trace
    fault_fh = None
    try:
        fault_path = _crash_log_path()
        fault_fh = fault_path.open("w", encoding="utf-8")
        faulthandler.enable(file=fault_fh, all_threads=True)
    except OSError:
        fault_fh = None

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
            f"{loc}"
        )
        _show_native_error("FAMSEC Startup Error", msg)
        raise SystemExit(1) from None
    finally:
        if fault_fh is not None:
            try:
                fault_fh.close()
                # Clean up empty log file on clean exit
                p = Path(fault_fh.name)
                if p.is_file() and p.stat().st_size == 0:
                    p.unlink(missing_ok=True)
            except OSError:
                pass


if __name__ == "__main__":
    main()
