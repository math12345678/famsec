"""Optional desktop GUIs for FAMSEC: native PySide6/Qt app and the zero-Qt FAMSEC Lite.

Attributes are resolved lazily so importing :mod:`famsec.gui.startup` or
:mod:`famsec.gui.lite` never loads Qt6/shiboken6 DLLs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

__all__ = ["FAMSECMainWindow", "launch_gui"]

if TYPE_CHECKING:  # pragma: no cover
    from famsec.gui.app import FAMSECMainWindow, launch_gui


def __getattr__(name: str) -> Any:
    if name in __all__:
        from famsec.gui import app

        return getattr(app, name)
    raise AttributeError(f"module 'famsec.gui' has no attribute {name!r}")
