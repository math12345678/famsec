# PyInstaller spec for the native-Qt FAMSEC desktop app (Windows / macOS / Linux).
#
#   pyinstaller --noconfirm --clean packaging/famsec.spec                  # one-dir (Portable)
#   set FAMSEC_ONEFILE=1 && pyinstaller --noconfirm --clean packaging/famsec.spec   # one-file
#
# Hardening for Windows 11 (HVCI / WDAC / legacy Intel GPU drivers):
#   * upx=False everywhere: no self-modifying UPX-compressed images.
#   * Exactly ONE copy of each MSVC runtime DLL (highest version) at _internal/.
#   * Custom early run-time hook writes FAMSEC_startup.log and pins the runtime
#     BEFORE pyi_rth_pyside6 imports PySide6.QtCore.
#   * One-dir Windows builds also contain FAMSEC_console.exe (console subsystem,
#     same bundle) which prints Python/Qt diagnostics straight to the terminal.
import os
import sys

sys.path.insert(0, SPECPATH)  # noqa: F821 - provided by PyInstaller
from pyi_common import ROOT, dedupe_msvc_runtime  # noqa: E402

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules  # noqa: E402

ONEFILE = os.environ.get("FAMSEC_ONEFILE") == "1"
IS_WIN = sys.platform == "win32"

hiddenimports = [
    m for m in collect_submodules("famsec") if m != "famsec.gui.lite"
] + ["matplotlib.backends.backend_qtagg", "openpyxl"]
datas = collect_data_files("matplotlib")
pc_datas, pc_binaries, pc_hidden = collect_all("pydantic_core")

a = Analysis(  # noqa: F821
    [str(ROOT / "src" / "famsec" / "gui" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=pc_binaries,
    datas=datas + pc_datas,
    hiddenimports=hiddenimports + pc_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[os.path.join(SPECPATH, "rthooks", "pyi_rth_famsec_early.py")],  # noqa: F821
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "famsec.gui.lite"],
    noarchive=False,
)
a.binaries = dedupe_msvc_runtime(a.binaries)

pyz = PYZ(a.pure)  # noqa: F821

if ONEFILE:
    exe = EXE(  # noqa: F821
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="FAMSEC",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
    )
else:
    exe = EXE(  # noqa: F821
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="FAMSEC",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
    )
    targets = [exe]
    if IS_WIN:
        targets.append(
            EXE(  # noqa: F821
                pyz,
                a.scripts,
                [],
                exclude_binaries=True,
                name="FAMSEC_console",
                debug=False,
                bootloader_ignore_signals=False,
                strip=False,
                upx=False,
                console=True,
            )
        )
    coll = COLLECT(  # noqa: F821
        *targets,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="FAMSEC",
    )
    if sys.platform == "darwin":
        app = BUNDLE(  # noqa: F821
            coll,
            name="FAMSEC.app",
            bundle_identifier="za.ac.up.famsec",
            info_plist={"NSHighResolutionCapable": True},
        )
