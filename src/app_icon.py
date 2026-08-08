"""Application icon helpers."""
from __future__ import annotations

from PySide6.QtGui import QIcon

from app_paths import app_icon_path


def load_app_icon() -> QIcon | None:
    path = app_icon_path()
    if not path:
        return None
    icon = QIcon(path)
    return icon if not icon.isNull() else None


def apply_app_icon(app) -> None:
    icon = load_app_icon()
    if icon is not None:
        app.setWindowIcon(icon)
