"""Cursor 号池助手入口 — 与根目录 run.py 相同，便于在 tools/pool_tester 内双击启动。"""
from __future__ import annotations

import os
import runpy
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_RUN = os.path.join(_ROOT, 'run.py')
if not os.path.isfile(_RUN):
    raise SystemExit(f'未找到启动脚本: {_RUN}')
sys.argv[0] = _RUN
runpy.run_path(_RUN, run_name='__main__')
