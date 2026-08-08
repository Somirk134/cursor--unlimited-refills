"""Cursor 号池助手 — 一键启动"""
from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
_TOOL_DIR = os.path.join(_ROOT, 'tools', 'pool_tester')
_SRC_DIR = os.path.join(_ROOT, 'src')


def _bootstrap_paths() -> None:
    os.chdir(_TOOL_DIR)
    for path in (_TOOL_DIR, _SRC_DIR):
        if path not in sys.path:
            sys.path.insert(0, path)


def _center_on_screen(widget) -> None:
    try:
        screen = widget.screen()
        if screen is None:
            return
        geo = widget.frameGeometry()
        geo.moveCenter(screen.availableGeometry().center())
        widget.move(geo.topLeft())
    except Exception:
        pass


def _write_startup_error(exc: BaseException) -> None:
    import traceback

    _bootstrap_paths()
    try:
        from version import APP_NAME
    except Exception:
        APP_NAME = 'Cursor 号池助手'

    log_dir = os.path.join(_TOOL_DIR, 'data')
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, 'startup_error.log')
    with open(log_path, 'w', encoding='utf-8') as f:
        f.write(traceback.format_exc())
    if sys.platform == 'win32':
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                0,
                f'启动失败，详情已写入:\n{log_path}\n\n{exc}',
                APP_NAME,
                0x10,
            )
        except Exception:
            pass


def main() -> int:
    _bootstrap_paths()

    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication

    from startup_splash import create_qt_splash

    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor('#6b7280'))
    app.setPalette(palette)

    splash = create_qt_splash()
    _center_on_screen(splash)
    splash.show()
    splash.set_message('正在加载组件…')
    app.processEvents()

    from app import run_application

    return run_application(app, splash)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException as exc:
        _write_startup_error(exc)
        raise SystemExit(1)
