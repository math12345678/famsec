# Custom PyInstaller run-time hook: executes BEFORE PyInstaller's own hooks
# (notably pyi_rth_pyside6, which imports PySide6.QtCore and therefore loads
# shiboken6.dll, Qt6Core.dll and MSVCP140.dll before the launcher script runs).
#
# 1. (stdlib only, cannot fail silently into a crash) register _internal/ as a DLL
#    directory and load the single deduplicated MSVC runtime by ABSOLUTE path, so
#    Qt/shiboken6 bind to it and never to an older C:\Windows\System32\MSVCP140.dll.
#    PyInstaller does not add _internal/ to the AddDllDirectory search list itself.
# 2. open FAMSEC_startup.log (flush + fsync per line), enable faulthandler into it,
#    and force safe Qt rendering defaults, so even a native 0xC0000005 inside the
#    PySide6 hook is recorded with the exact DLL being loaded.
def _famsec_early_rthook() -> None:
    import os
    import sys

    if sys.platform == "win32":
        import ctypes

        base = getattr(sys, "_MEIPASS", "")
        try:
            os.add_dll_directory(base)
        except (OSError, AttributeError):
            pass
        for name in (
            "vcruntime140.dll",
            "vcruntime140_1.dll",
            "msvcp140.dll",
            "msvcp140_1.dll",
            "msvcp140_2.dll",
            "msvcp140_atomic_wait.dll",
            "msvcp140_codecvt_ids.dll",
            "concrt140.dll",
        ):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                try:
                    ctypes.WinDLL(path)
                except OSError:
                    pass
    try:
        from famsec.gui.startup import early_frozen_bootstrap

        early_frozen_bootstrap()
    except Exception:  # noqa: BLE001 - diagnostics must never block start-up
        pass


_famsec_early_rthook()
del _famsec_early_rthook
