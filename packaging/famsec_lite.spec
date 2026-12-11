# PyInstaller spec for FAMSEC Lite: single-file, ZERO-Qt (tkinter) Excel generator.
#
#   pyinstaller --noconfirm --clean packaging/famsec_lite.spec
#
# The build FAILS if any Qt6 / shiboken6 / OpenGL / Direct3D binary is collected.
import os
import sys

sys.path.insert(0, SPECPATH)  # noqa: F821 - provided by PyInstaller
from pyi_common import ROOT, dedupe_msvc_runtime, qt_binaries  # noqa: E402

from PyInstaller.utils.hooks import collect_all, collect_submodules  # noqa: E402

pc_datas, pc_binaries, pc_hidden = collect_all("pydantic_core")
hiddenimports = [
    *collect_submodules("famsec.core"),
    *collect_submodules("famsec.io"),
    "famsec.models",
    "famsec.units",
    "famsec.demo",
    "famsec.export.formula_workbook",
    "famsec.gui.startup",
    "openpyxl",
    *pc_hidden,
]

a = Analysis(  # noqa: F821
    [str(ROOT / "src" / "famsec" / "gui" / "lite.py")],
    pathex=[str(ROOT / "src")],
    binaries=pc_binaries,
    datas=pc_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[os.path.join(SPECPATH, "rthooks", "pyi_rth_famsec_early.py")],  # noqa: F821
    excludes=[
        "PySide6",
        "shiboken6",
        "PySide2",
        "PyQt5",
        "PyQt6",
        "matplotlib",
        "PIL",
        "IPython",
        "famsec.gui.app",
        "famsec.gui.launcher",
        "famsec.viz",
        "famsec.cli",
        "famsec.updater",
    ],
    noarchive=False,
)
a.binaries = dedupe_msvc_runtime(a.binaries)

leaked = qt_binaries(a.binaries)
if leaked:
    raise SystemExit(f"FAMSEC Lite must not bundle Qt/OpenGL binaries, found: {leaked}")

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="FAMSEC_Lite",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
