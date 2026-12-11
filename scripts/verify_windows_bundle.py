"""Audit a frozen FAMSEC PyInstaller bundle for Windows 11 HVCI/WDAC start-up hazards.

Usage::

    python scripts/verify_windows_bundle.py dist/FAMSEC [--expect-exe FAMSEC_console.exe]
    python scripts/verify_windows_bundle.py dist/FAMSEC --forbid-qt   # FAMSEC Lite folders

Fails (exit 1) if:
* any MSVC runtime DLL (``VCRUNTIME140*.dll``, ``MSVCP140*.dll``, ``CONCRT140.dll``)
  exists more than once, or anywhere other than the bundle's top-level ``_internal/``;
* any PE image carries UPX-packed sections (``UPX0``/``UPX1``/``UPX!``);
* ``--forbid-qt`` is given and any Qt6/shiboken6/OpenGL binary is present;
* an ``--expect-exe`` file is missing.

Name-mangled private runtimes (e.g. ``numpy.libs/msvcp140-<hash>.dll``) are allowed.
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

MSVC_RUNTIME_DLLS = frozenset(
    {
        "vcruntime140.dll",
        "vcruntime140_1.dll",
        "msvcp140.dll",
        "msvcp140_1.dll",
        "msvcp140_2.dll",
        "msvcp140_atomic_wait.dll",
        "msvcp140_codecvt_ids.dll",
        "concrt140.dll",
    }
)
QT_MARKERS = ("qt6", "qt5", "shiboken", "pyside", "opengl32sw", "qwindows")
PE_SUFFIXES = {".dll", ".pyd", ".exe"}


def find_runtime_problems(root: Path) -> tuple[dict[str, list[Path]], list[str]]:
    """Return ``({dll_name: [paths]}, [problems])`` for MSVC runtime copies under ``root``."""
    internal = root / "_internal" if (root / "_internal").is_dir() else root
    copies: dict[str, list[Path]] = defaultdict(list)
    for path in root.rglob("*"):
        if path.is_file() and path.name.lower() in MSVC_RUNTIME_DLLS:
            copies[path.name.lower()].append(path)
    problems: list[str] = []
    for name, paths in sorted(copies.items()):
        if len(paths) > 1:
            listing = ", ".join(str(p.relative_to(root)) for p in paths)
            problems.append(f"{name} present {len(paths)}x: {listing}")
        for p in paths:
            if p.parent != internal:
                problems.append(f"{name} not at top-level {internal.name}/: {p.relative_to(root)}")
    return copies, problems


def has_upx_sections(path: Path) -> bool:
    try:
        head = path.read_bytes()[:4096]
    except OSError:
        return False
    return b"UPX0" in head or b"UPX1" in head or b"UPX!" in head


def pe_version(path: Path) -> str:
    try:
        import pefile

        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        )
        info = pe.VS_FIXEDFILEINFO[0]
        ms, ls = info.FileVersionMS, info.FileVersionLS
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:  # noqa: BLE001
        return "?"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--forbid-qt", action="store_true")
    parser.add_argument("--expect-exe", action="append", default=[])
    args = parser.parse_args(argv)
    root: Path = args.bundle
    if not root.is_dir():
        print(f"ERROR: {root} is not a directory")
        return 1

    copies, problems = find_runtime_problems(root)
    print(f"MSVC runtime DLLs in {root}:")
    for _name, paths in sorted(copies.items()):
        for p in paths:
            print(f"  {p.relative_to(root)}  v{pe_version(p)}  {p.stat().st_size} B")

    pe_files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in PE_SUFFIXES]
    upx = [p for p in pe_files if has_upx_sections(p)]
    problems += [f"UPX-packed image: {p.relative_to(root)}" for p in upx]
    print(f"Scanned {len(pe_files)} PE images for UPX sections: {len(upx)} packed")

    if args.forbid_qt:
        qt = [p for p in pe_files if any(m in p.name.lower() for m in QT_MARKERS)]
        problems += [f"Qt/OpenGL binary in zero-Qt bundle: {p.relative_to(root)}" for p in qt]
    for exe in args.expect_exe:
        if not (root / exe).is_file():
            problems.append(f"missing expected executable {exe}")

    if problems:
        print("\nFAILED:")
        for prob in problems:
            print(f"  - {prob}")
        return 1
    print("\nOK: one consistent MSVC runtime, no UPX, bundle layout as expected.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
