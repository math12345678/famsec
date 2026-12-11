"""Stdlib-only, checkpointed startup wrapper for the frozen FAMSEC desktop executables.

Startup order (each step is written to ``FAMSEC_startup.log`` with ``flush()`` +
``os.fsync()`` *before* and *after* it runs, together with every DLL it loaded)::

    1:stdlib      Qt plugin isolation, MSVC runtime pinning, safe rendering env
    2:numpy       3:pandas      4:matplotlib      5:openpyxl
    6:PySide6     (6.1 shiboken6, 6.2 QtCore, 6.3 QtGui, 6.4 QtWidgets)
    6.9:famsec.gui.app
    7:QApplication      8:MainWindow      9:show      10:event-loop

If a native ``0xC0000005`` access violation ever kills the process, the last
``BEGIN`` line without a matching ``OK`` identifies the stage, the ``+ DLL`` lines
identify the exact library that was being mapped, and Python's ``faulthandler``
appends the native fault traceback to the same file.
"""

from __future__ import annotations

import os
import sys
import traceback

from famsec import __version__
from famsec.gui.startup import (
    STARTUP_LOG_NAME,
    StartupLog,
    adopt_or_open_log,
    apply_safe_qt_rendering_defaults,
    isolate_frozen_qt_environment,
    preload_bundled_msvc_runtime,
    prepare_writable_cache_dir,
    set_active_log,
    show_native_error,
    write_crash_log,
)

# Backwards-compatible aliases (used by earlier releases and external scripts).
_isolate_frozen_qt_environment = isolate_frozen_qt_environment
_prepare_writable_cache_dir = prepare_writable_cache_dir
_write_crash_log = write_crash_log
_show_native_error = show_native_error


def _import_stack(log: StartupLog) -> None:
    """Import each native dependency in a separately checkpointed stage."""
    with log.stage("2:numpy"):
        import numpy  # noqa: F401
    with log.stage("3:pandas"):
        import pandas  # noqa: F401
    with log.stage("4:matplotlib"):
        import matplotlib  # noqa: F401
    with log.stage("5:openpyxl"):
        import openpyxl  # noqa: F401
    with log.stage("6:PySide6"):
        with log.stage("6.1:shiboken6"):
            import shiboken6  # noqa: F401
        with log.stage("6.2:PySide6.QtCore"):
            from PySide6 import QtCore

            log.write(f"      Qt runtime {QtCore.qVersion()}")
        with log.stage("6.3:PySide6.QtGui"):
            from PySide6 import QtGui  # noqa: F401
        with log.stage("6.4:PySide6.QtWidgets"):
            from PySide6 import QtWidgets  # noqa: F401


def main() -> None:
    log = adopt_or_open_log(STARTUP_LOG_NAME, "FAMSEC", __version__)

    exit_code = 0
    try:
        with log.stage("1:stdlib"):
            isolate_frozen_qt_environment()
            prepare_writable_cache_dir()
            preload_bundled_msvc_runtime(log)
            if "--smoke-test" in sys.argv:
                os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            applied = apply_safe_qt_rendering_defaults()
            for key, value in applied.items():
                log.write(f"      set {key}={value}")

        _import_stack(log)

        with log.stage("6.9:famsec.gui.app"):
            from famsec.gui.app import launch_gui

        launch_gui(checkpoint=log)
        log.write("EXIT  clean")
    except SystemExit as exc:
        code = exc.code
        exit_code = code if isinstance(code, int) else (0 if code is None else 1)
        log.write(f"EXIT  SystemExit({code!r})")
    except BaseException:
        tb_text = traceback.format_exc()
        log.write("EXCEPTION\n" + tb_text)
        crash_path = write_crash_log(tb_text)
        last_line = tb_text.strip().splitlines()[-1] if tb_text.strip() else "Unknown error"
        where = f"\n\nCrash log:\n{crash_path}" if crash_path else ""
        where += f"\nStartup log:\n{log.path}" if log.path else ""
        show_native_error(
            "FAMSEC Startup Error",
            "FAMSEC encountered an error while starting:\n\n"
            f"{last_line}{where}\n\n"
            "Tip: FAMSEC_Lite.exe (no Qt) can still generate formula Excel workbooks.",
        )
        exit_code = 1
    finally:
        set_active_log(None)
        log.close()
    if exit_code:
        raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
