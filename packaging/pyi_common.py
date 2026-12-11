"""Shared helpers for the FAMSEC PyInstaller spec files (build-time only).

``dedupe_msvc_runtime`` collapses every copy of the Microsoft Visual C++ runtime
(``VCRUNTIME140*.dll`` / ``MSVCP140*.dll`` / ``CONCRT140.dll``) that PyInstaller
collects from Python, PySide6, shiboken6, etc. into ONE copy per DLL, the highest
file version found, placed at the top of ``_internal/``.

Why: v0.1.4 shipped ``_internal/VCRUNTIME140.dll`` 14.42 (from Python) next to
``PySide6/VCRUNTIME140.dll`` + ``MSVCP140.dll`` 14.44 (Qt 6.12, built with MSVC 14.44),
and no top-level ``MSVCP140.dll``. Whichever copy the Windows loader binds first
wins process-wide, so Qt could run against an older VCRUNTIME than it was built
with, or bind an outdated ``C:\\Windows\\System32\\MSVCP140.dll``; both are known
causes of ``0xC0000005`` access violations. Name-mangled private copies such as
``numpy.libs/msvcp140-<hash>.dll`` are untouched: they cannot collide.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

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

# Native libraries that FAMSEC Lite must never contain.
QT_MARKERS = ("qt6", "qt5", "shiboken", "pyside", "opengl32sw", "d3dcompiler", "qwindows")


def pe_file_version(path: str | os.PathLike[str]) -> tuple[int, int, int, int]:
    """Return the PE ``FileVersion`` as a 4-tuple (``(0, 0, 0, 0)`` if unavailable)."""
    try:
        import pefile

        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        )
        info = pe.VS_FIXEDFILEINFO[0]
        ms, ls = info.FileVersionMS, info.FileVersionLS
        return (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:  # noqa: BLE001 - non-PE or missing resources
        return (0, 0, 0, 0)


def _basename(dest: str) -> str:
    return dest.replace("\\", "/").rsplit("/", 1)[-1]


def dedupe_msvc_runtime(binaries: list, *, version_of=pe_file_version) -> list:
    """Return ``binaries`` with exactly one top-level copy of each MSVC runtime DLL."""
    groups: dict[str, list[tuple]] = {}
    kept: list[tuple] = []
    for entry in binaries:
        dest, src = entry[0], entry[1]
        base = _basename(dest).lower()
        if base in MSVC_RUNTIME_DLLS and src:
            groups.setdefault(base, []).append(tuple(entry))
        else:
            kept.append(entry)
    for base, entries in sorted(groups.items()):
        best = max(entries, key=lambda e: (version_of(e[1]), os.path.getsize(e[1])))
        top_name = _basename(best[0])
        kept.append((top_name, best[1], best[2]))
        ver = ".".join(map(str, version_of(best[1])))
        dropped = [e[0] for e in entries if e is not best or e[0] != top_name]
        print(f"[famsec] MSVC runtime {top_name}: keep v{ver} from {best[1]}")
        for d in dropped:
            print(f"[famsec]     drop duplicate {d}")
    return kept


def qt_binaries(binaries: list) -> list[str]:
    """Return destination names of any Qt/shiboken/OpenGL binaries in a TOC."""
    return [
        e[0] for e in binaries if any(m in _basename(e[0]).lower() for m in QT_MARKERS)
    ]
