"""设备配置包导出/导入 — 用于克隆设备身份、风控测试。"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from api.client import CONFIG_DIR, CONFIG_FILE, USER_FILE

from auth_state import activated_flag_path, load_local_activated_flag, save_local_activated_flag

BUNDLE_VERSION = 1


def _read_json(path: str) -> dict | None:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, OSError):
        return None


def _write_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def current_device_code() -> str:
    data = _read_json(CONFIG_FILE)
    return str((data or {}).get('device_code', ''))


def config_paths() -> dict[str, str]:
    return {
        'config_dir': CONFIG_DIR,
        'device_json': CONFIG_FILE,
        'user_json': USER_FILE,
        'activated_flag': activated_flag_path(),
    }


def export_bundle(path: str) -> dict:
    """导出 device + user + activated 到单个 JSON 文件。"""
    device = _read_json(CONFIG_FILE) or {}
    user = _read_json(USER_FILE)
    bundle = {
        'bundle_version': BUNDLE_VERSION,
        'exported_at': datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds'),
        'source_config_dir': CONFIG_DIR,
        'device': device,
        'user': user,
        'activated_flag': load_local_activated_flag(),
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(bundle, f, ensure_ascii=False, indent=2)
    return {
        'path': path,
        'device_code': device.get('device_code', ''),
        'has_user': bool(user and user.get('token')),
        'activated': bundle['activated_flag'],
    }


def import_bundle(path: str) -> dict:
    """从配置包恢复身份。返回摘要供 UI 展示。"""
    with open(path, 'r', encoding='utf-8') as f:
        bundle = json.load(f)
    if not isinstance(bundle, dict):
        raise ValueError('无效的配置包格式')

    ver = bundle.get('bundle_version', 0)
    if ver != BUNDLE_VERSION:
        raise ValueError(f'不支持的配置包版本: {ver}')

    device = bundle.get('device') or {}
    if not device.get('device_code'):
        raise ValueError('配置包缺少 device_code')

    _write_json(CONFIG_FILE, {'device_code': device['device_code']})
    user = bundle.get('user')
    if user and user.get('token'):
        _write_json(USER_FILE, user)
    elif os.path.isfile(USER_FILE):
        try:
            os.remove(USER_FILE)
        except OSError:
            pass

    save_local_activated_flag(bool(bundle.get('activated_flag', False)))

    return {
        'device_code': device['device_code'],
        'has_user': bool(user and user.get('token')),
        'user_email': (user or {}).get('user', {}).get('email', ''),
        'activated_flag': bool(bundle.get('activated_flag', False)),
        'exported_at': bundle.get('exported_at', ''),
        'source_config_dir': bundle.get('source_config_dir', ''),
    }


def reset_device_code() -> tuple[str, str]:
    """生成新 device_code，模拟「新设备」。返回 (旧码, 新码)。"""
    old = current_device_code()
    new_code = uuid.uuid4().hex
    _write_json(CONFIG_FILE, {'device_code': new_code})
    save_local_activated_flag(False)
    return old, new_code
