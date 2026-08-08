"""本地账号库存储 — JSON 持久化，供手动管理与切换。"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
_ACCOUNTS_FILE = os.path.join(_DATA_DIR, 'accounts.json')
_CONFIG_FILE = os.path.join(_DATA_DIR, 'config.json')
_AUTH_STATE_FILE = os.path.join(_DATA_DIR, 'auth_state.json')
_save_lock = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')


def _ensure_data_dir() -> None:
    os.makedirs(_DATA_DIR, exist_ok=True)


def load_config() -> dict:
    _ensure_data_dir()
    if not os.path.isfile(_CONFIG_FILE):
        return {}
    try:
        with open(_CONFIG_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_config(cfg: dict) -> None:
    _ensure_data_dir()
    with open(_CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def load_accounts() -> list[dict]:
    _ensure_data_dir()
    if not os.path.isfile(_ACCOUNTS_FILE):
        return []
    try:
        with open(_ACCOUNTS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return []


def save_accounts(accounts: list[dict]) -> None:
    _ensure_data_dir()
    with _save_lock:
        with open(_ACCOUNTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(accounts, f, ensure_ascii=False, indent=2)


def add_account(
    email: str,
    token: str,
    pwd: str = '',
    refresh_token: str = '',
    api_message: str = '',
    raw: dict | None = None,
) -> dict:
    accounts = load_accounts()
    entry = {
        'id': uuid.uuid4().hex[:12],
        'email': email,
        'token': token,
        'pwd': pwd or '',
        'refresh_token': refresh_token or '',
        'status': 'available',
        'fetched_at': _now_iso(),
        'api_message': api_message or '',
        'raw': raw or {},
    }
    # 同邮箱再次拉取：更新凭证与时间，保留原 id
    for i, old in enumerate(accounts):
        if old.get('email') == email:
            entry['id'] = old.get('id', entry['id'])
            entry['status'] = old.get('status', 'available')
            _clear_probe_fields(entry)
            accounts[i] = entry
            save_accounts(accounts)
            return entry
    accounts.insert(0, entry)
    save_accounts(accounts)
    return entry


def update_status(account_id: str, status: str) -> bool:
    accounts = load_accounts()
    for a in accounts:
        if a.get('id') == account_id:
            a['status'] = status
            if status == 'used':
                a['used_at'] = _now_iso()
            save_accounts(accounts)
            return True
    return False


def mark_account_used(email: str) -> bool:
    """切号成功后把本地账号库中对应邮箱标记为已用。"""
    if not email:
        return False
    accounts = load_accounts()
    changed = False
    for a in accounts:
        if a.get('email') == email:
            if a.get('status') != 'used':
                a['status'] = 'used'
                a['used_at'] = _now_iso()
                changed = True
    if changed:
        save_accounts(accounts)
    return changed


def _clear_probe_fields(entry: dict) -> None:
    for key in ('probe_status', 'probe_percent', 'probe_wall_percent', 'probe_message', 'probed_at'):
        entry.pop(key, None)


def update_probe_result(account_id: str, probe: dict) -> bool:
    """只更新指定账号的 probe_* 字段。throttled/network_error 不覆盖已有有效探测结果。"""
    if not account_id:
        return False
    status = str(probe.get('probe_status') or '').lower()
    if status in ('throttled', 'network_error'):
        return False
    accounts = load_accounts()
    for a in accounts:
        if a.get('id') != account_id:
            continue
        a['probe_status'] = status or 'unknown'
        pct = probe.get('probe_percent')
        wall = probe.get('probe_wall_percent')
        a['probe_percent'] = pct if isinstance(pct, (int, float)) else None
        a['probe_wall_percent'] = wall if isinstance(wall, (int, float)) else None
        a['probe_message'] = str(probe.get('probe_message') or '')
        a['probed_at'] = _now_iso()
        save_accounts(accounts)
        return True
    return False


def get_account_by_id(account_id: str) -> dict | None:
    for a in load_accounts():
        if a.get('id') == account_id:
            return a
    return None


def get_accounts_needing_probe(max_age_seconds: int) -> list[dict]:
    """返回从未探测或 probed_at 超过 max_age_seconds 的账号。"""
    accounts = load_accounts()
    if max_age_seconds <= 0:
        return [a for a in accounts if not a.get('probed_at')]
    now = datetime.now(timezone.utc).astimezone()
    out: list[dict] = []
    for a in accounts:
        probed_at = a.get('probed_at')
        if not probed_at:
            out.append(a)
            continue
        try:
            dt = datetime.fromisoformat(str(probed_at))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=now.tzinfo)
            age = (now - dt.astimezone(now.tzinfo)).total_seconds()
            if age >= max_age_seconds:
                out.append(a)
        except (TypeError, ValueError):
            out.append(a)
    return out


def delete_account(account_id: str) -> bool:
    accounts = load_accounts()
    new_list = [a for a in accounts if a.get('id') != account_id]
    if len(new_list) == len(accounts):
        return False
    save_accounts(new_list)
    return True


def clear_accounts() -> None:
    save_accounts([])


def accounts_file_path() -> str:
    _ensure_data_dir()
    return _ACCOUNTS_FILE


def load_auth_state() -> dict:
    _ensure_data_dir()
    if not os.path.isfile(_AUTH_STATE_FILE):
        return {}
    try:
        with open(_AUTH_STATE_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_auth_state(state: dict) -> None:
    _ensure_data_dir()
    with open(_AUTH_STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def update_auth_state_from_init(data: dict) -> dict:
    """从 init_device 的 data 提取关键字段持久化，避免重复激活。"""
    if not isinstance(data, dict):
        return load_auth_state()
    state = {
        'activated': bool(data.get('activated')),
        'banned': bool(data.get('banned')),
        'unlimited': bool(data.get('unlimited')),
        'over_count': data.get('over_count'),
        'sum_count': data.get('sum_count'),
        'end_time': data.get('end_time'),
        'activation_code': data.get('activation_code') or data.get('card_key') or '',
        'bound_email': data.get('email') or '',
        'device_code': data.get('card_pool_machine_id') or '',
        'platform_permissions': data.get('platform_permissions'),
        'checked_at': _now_iso(),
    }
    save_auth_state(state)
    return state


def export_csv(path: str) -> None:
    accounts = load_accounts()
    lines = ['email,password,token,refresh_token,status,fetched_at,api_message']
    for a in accounts:
        def esc(s: str) -> str:
            s = str(s or '')
            if ',' in s or '"' in s or '\n' in s:
                return '"' + s.replace('"', '""') + '"'
            return s
        lines.append(
            ','.join(
                esc(a.get('email', '')),
                esc(a.get('pwd', '')),
                esc(a.get('token', '')),
                esc(a.get('refresh_token', '')),
                esc(a.get('status', '')),
                esc(a.get('fetched_at', '')),
                esc(a.get('api_message', '')),
            )
        )
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        f.write('\n'.join(lines))
