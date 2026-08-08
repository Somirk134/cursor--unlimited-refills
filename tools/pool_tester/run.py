"""号池拉取测试工具 — 入口（无控制台窗口）"""
from __future__ import annotations

import os
import sys


def _relaunch_with_pythonw() -> bool:
    """若用 python.exe 启动，自动用 pythonw.exe 重启以隐藏 CMD 窗口。"""
    if sys.platform != 'win32':
        return False
    exe = os.path.normcase(sys.executable)
    if not exe.endswith('python.exe'):
        return False
    pythonw = sys.executable[:-10] + 'pythonw.exe'
    if not os.path.isfile(pythonw):
        return False
    import subprocess
    subprocess.Popen(
        [pythonw, os.path.abspath(__file__), *sys.argv[1:]],
        cwd=os.path.dirname(os.path.abspath(__file__)),
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    return True


_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
_TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_ROOT, 'src')
for p in (_TOOL_DIR, _SRC):
    if p not in sys.path:
        sys.path.insert(0, p)

if __name__ == '__main__':
    if _relaunch_with_pythonw():
        sys.exit(0)

from app import main

if __name__ == '__main__':
    main()
