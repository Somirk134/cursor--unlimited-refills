"""号池拉取 & 切号测试工具 — 一键启动"""
from __future__ import annotations

import os
import sys


def _relaunch_with_pythonw() -> bool:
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


_ROOT = os.path.dirname(os.path.abspath(__file__))
_TOOL_DIR = os.path.join(_ROOT, 'tools', 'pool_tester')
_SRC_DIR = os.path.join(_ROOT, 'src')
os.chdir(_TOOL_DIR)
for p in (_TOOL_DIR, _SRC_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

if __name__ == '__main__':
    if _relaunch_with_pythonw():
        sys.exit(0)

    from app import main

    raise SystemExit(main())
