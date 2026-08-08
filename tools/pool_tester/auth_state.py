"""本地 / 服务端授权状态检测（与主程序共用同一套存储）。"""
from __future__ import annotations

import json
import os

from api.client import CONFIG_DIR, USER_FILE


def activated_flag_path() -> str:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    return os.path.join(CONFIG_DIR, 'activated_flag.json')


def load_local_activated_flag() -> bool:
    try:
        with open(activated_flag_path(), 'r', encoding='utf-8') as f:
            return bool(json.load(f).get('activated'))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return False


def save_local_activated_flag(activated: bool) -> None:
    try:
        with open(activated_flag_path(), 'w', encoding='utf-8') as f:
            json.dump({'activated': bool(activated)}, f)
    except OSError:
        pass


def has_saved_user_session() -> bool:
    if not os.path.isfile(USER_FILE):
        return False
    try:
        with open(USER_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return bool(data.get('token'))
    except (json.JSONDecodeError, OSError):
        return False

