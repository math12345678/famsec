# PyInstaller spec for bundling FAMSEC into a standalone desktop executable.
# Build with:
#   pyinstaller packaging/famsec.spec

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = [
    *collect_submodules("famsec"),
    "matplotlib.backends.backend_qtagg",
    "openpyxl",
]

a = Analysis(
    ["../src/famsec/gui/launcher.py"],
    pathex=["../src"],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FAMSEC",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="FAMSEC",
)
