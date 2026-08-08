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


def format_init_summary(raw: dict) -> str:
    """把 init_device 响应整理成可读摘要，不刷屏 dump 配置。"""
    if not raw.get('success'):
        flags = []
        if raw.get('device_blocked'):
            flags.append('device_blocked')
        if raw.get('auth_expired'):
            flags.append('auth_expired')
        if raw.get('user_banned'):
            flags.append('user_banned')
        extra = f' ({", ".join(flags)})' if flags else ''
        return f'✗ 初始化失败: {raw.get("message", "未知错误")}{extra}'

    d = raw.get('data') or {}
    lines = ['✓ 设备状态正常' if d.get('activated') else '✗ 设备未激活']

    if d.get('banned'):
        lines.append('  ⚠ 设备已被封禁')

    code = d.get('activation_code') or d.get('card_key') or ''
    if code:
        lines.append(f'  激活码: {code}')

    end = d.get('end_time') or ''
    if end:
        lines.append(f'  到期: {end.replace("T", " ")[:16]}')

    if d.get('unlimited'):
        lines.append('  额度: 无限')
    else:
        remain = d.get('over_count', 0)
        total = d.get('sum_count', 0)
        lines.append(f'  额度: {remain} / {total}')

    perms = d.get('platform_permissions', '')
    if perms:
        lines.append(f'  权限: {perms}')

    bind_email = d.get('email') or ''
    if bind_email:
        lines.append(f'  绑定账号: {bind_email}')

    machine = d.get('card_pool_machine_id') or ''
    if machine:
        lines.append(f'  机器标识: {machine}')

    return '\n'.join(lines)
