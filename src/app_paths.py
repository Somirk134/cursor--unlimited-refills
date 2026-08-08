"""Application path helpers — source tree and PyInstaller frozen exe."""
from __future__ import annotations

import os
import sys

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))


def is_frozen() -> bool:
    return bool(getattr(sys, 'frozen', False))


def _bundle_base() -> str:
    return getattr(sys, '_MEIPASS', _PKG_DIR)


def app_root() -> str:
    if is_frozen():
        return os.path.dirname(sys.executable)
    return os.path.dirname(_PKG_DIR)


def src_dir() -> str:
    bundled = os.path.join(_bundle_base(), 'src')
    if os.path.isdir(bundled):
        return bundled
    return _PKG_DIR


def tool_dir() -> str:
    bundled = os.path.join(_bundle_base(), 'tools', 'pool_tester')
    if os.path.isdir(bundled):
        return bundled
    return os.path.join(app_root(), 'tools', 'pool_tester')


def data_dir() -> str:
    if is_frozen():
        path = os.path.join(app_root(), 'data')
    else:
        path = os.path.join(tool_dir(), 'data')
    os.makedirs(path, exist_ok=True)
    return path


def assets_dir() -> str:
    bundled = os.path.join(_bundle_base(), 'assets')
    if os.path.isdir(bundled):
        return bundled
    return os.path.join(app_root(), 'assets')


def app_icon_path() -> str | None:
    for name in ('app.ico', 'app.png'):
        path = os.path.join(assets_dir(), name)
        if os.path.isfile(path):
            return path
    return None


def bootstrap_paths() -> None:
    """Insert import roots; chdir only in dev (legacy relative paths)."""
    for path in (tool_dir(), src_dir()):
        if path not in sys.path:
            sys.path.insert(0, path)
    if not is_frozen():
        os.chdir(tool_dir())
