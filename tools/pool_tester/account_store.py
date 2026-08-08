"""本地账号库存储 — JSON 持久化，供手动管理与切换。"""
from __future__ import annotations

import json
import os
import threading
import uuid
import csv
from datetime import datetime, timezone
from typing import Any

from app_paths import data_dir as _app_data_dir

_DATA_DIR = _app_data_dir()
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


def _read_accounts_file() -> list[dict]:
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


def _write_accounts_file(accounts: list[dict]) -> None:
    _ensure_data_dir()
    with open(_ACCOUNTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(accounts, f, ensure_ascii=False, indent=2)


def load_accounts() -> list[dict]:
    return _read_accounts_file()


def save_accounts(accounts: list[dict]) -> None:
    with _save_lock:
        _write_accounts_file(accounts)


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
            entry['status'] = 'available'
            entry.pop('used_at', None)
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


def _apply_probe_fields(entry: dict, probe: dict) -> None:
    status = str(probe.get('probe_status') or '').lower()
    entry['probe_status'] = status or 'unknown'
    pct = probe.get('probe_percent')
    wall = probe.get('probe_wall_percent')
    entry['probe_percent'] = pct if isinstance(pct, (int, float)) else None
    entry['probe_wall_percent'] = wall if isinstance(wall, (int, float)) else None
    entry['probe_message'] = str(probe.get('probe_message') or '')
    entry['probed_at'] = _now_iso()


def update_probe_result(account_id: str, probe: dict) -> bool:
    """只更新指定账号的 probe_* 字段。throttled/network_error 不覆盖已有有效探测结果。"""
    if not account_id:
        return False
    status = str(probe.get('probe_status') or '').lower()
    if status in ('throttled', 'network_error'):
        return False
    with _save_lock:
        accounts = _read_accounts_file()
        for a in accounts:
            if a.get('id') != account_id:
                continue
            _apply_probe_fields(a, probe)
            _write_accounts_file(accounts)
            return True
    return False


def update_probe_results_batch(items: list[tuple[str, dict]]) -> int:
    """批量写入探测结果（单次读-改-写，避免并发探测互相覆盖）。"""
    if not items:
        return 0
    with _save_lock:
        accounts = _read_accounts_file()
        by_id = {a.get('id'): a for a in accounts}
        updated = 0
        for account_id, probe in items:
            if not account_id:
                continue
            status = str(probe.get('probe_status') or '').lower()
            if status in ('throttled', 'network_error'):
                continue
            entry = by_id.get(account_id)
            if not entry:
                continue
            _apply_probe_fields(entry, probe)
            updated += 1
        if updated:
            _write_accounts_file(accounts)
        return updated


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


def _local_bucket(account: dict) -> str:
    status = str(account.get('status') or 'available').lower()
    if status in ('available', 'ok', 'ready'):
        return 'available'
    if status in ('used', 'disabled', 'bad'):
        return 'used'
    return 'other'


def _probe_bucket(account: dict) -> str:
    status = str(account.get('probe_status') or '').lower()
    pct = account.get('probe_percent')
    if status == 'limited':
        return 'limited'
    if status == 'valid':
        if isinstance(pct, (int, float)) and pct >= 80:
            return 'warn'
        return 'ok'
    if status == 'expired':
        return 'expired'
    if status in ('throttled', 'network_error'):
        return 'unknown'
    if not status or status == 'unknown':
        return 'unprobed'
    return 'other'


def summarize_accounts(accounts: list[dict] | None = None) -> dict:
    """汇总账号库本地状态、探测状态与可切换数量。"""
    rows = list(accounts if accounts is not None else load_accounts())
    local = {'available': 0, 'used': 0, 'other': 0}
    probe = {'ok': 0, 'warn': 0, 'limited': 0, 'expired': 0, 'unprobed': 0, 'unknown': 0, 'other': 0}
    combo = {
        'ready': 0,
        'warn': 0,
        'full_but_available': 0,
        'expired_but_available': 0,
        'unprobed_available': 0,
    }
    last_probed_at = ''
    for account in rows:
        lb = _local_bucket(account)
        local[lb] = local.get(lb, 0) + 1
        pb = _probe_bucket(account)
        probe[pb] = probe.get(pb, 0) + 1
        if lb == 'available':
            if pb == 'ok':
                combo['ready'] += 1
            elif pb == 'warn':
                combo['warn'] += 1
            elif pb == 'limited':
                combo['full_but_available'] += 1
            elif pb == 'expired':
                combo['expired_but_available'] += 1
            elif pb == 'unprobed':
                combo['unprobed_available'] += 1
        probed_at = str(account.get('probed_at') or '')
        if probed_at and probed_at > last_probed_at:
            last_probed_at = probed_at
    return {
        'total': len(rows),
        'local': local,
        'probe': probe,
        'combo': combo,
        'last_probed_at': last_probed_at,
    }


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


def _probe_label_for_export(probe_status: str, probe_percent: float | None) -> str:
    s = str(probe_status or '').lower()
    if s == 'limited':
        return '已满'
    if s == 'valid':
        if isinstance(probe_percent, (int, float)) and probe_percent >= 80:
            return '将满'
        return '可用'
    if s == 'expired':
        return '过期'
    if s in ('throttled', 'network_error'):
        return '未确定'
    if not s or s == 'unknown':
        return '未探测'
    return probe_status or '未知'


def _account_web_token(account: dict) -> str:
    raw = account.get('raw')
    if isinstance(raw, dict):
        return str(raw.get('web_token') or '')
    return ''


def _account_to_csv_row(account: dict) -> dict[str, str]:
    probe_status = str(account.get('probe_status') or '')
    probe_percent = account.get('probe_percent')
    pct_text = ''
    if isinstance(probe_percent, (int, float)):
        pct_text = f'{probe_percent:g}'
    return {
        'email': str(account.get('email') or ''),
        'password': str(account.get('pwd') or ''),
        'token': str(account.get('token') or ''),
        'web_token': _account_web_token(account),
        'refresh_token': str(account.get('refresh_token') or ''),
        'status': str(account.get('status') or ''),
        'probe_status': probe_status,
        'probe_percent': pct_text,
        'probe_label': _probe_label_for_export(probe_status, probe_percent),
        'probe_message': str(account.get('probe_message') or ''),
        'probed_at': str(account.get('probed_at') or ''),
        'fetched_at': str(account.get('fetched_at') or ''),
        'used_at': str(account.get('used_at') or ''),
        'api_message': str(account.get('api_message') or ''),
        'id': str(account.get('id') or ''),
    }


_CSV_FIELDNAMES = [
    'email',
    'password',
    'token',
    'web_token',
    'refresh_token',
    'status',
    'probe_status',
    'probe_percent',
    'probe_label',
    'probe_message',
    'probed_at',
    'fetched_at',
    'used_at',
    'api_message',
    'id',
]


def export_csv(path: str, accounts: list[dict] | None = None) -> int:
    """导出账号库为 CSV（UTF-8 BOM，Excel 可直接打开）。返回导出行数。"""
    rows = accounts if accounts is not None else load_accounts()
    if not rows:
        return 0
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=_CSV_FIELDNAMES)
        writer.writeheader()
        for account in rows:
            writer.writerow(_account_to_csv_row(account))
    return len(rows)


def export_json(path: str, accounts: list[dict] | None = None) -> int:
    """导出账号库完整 JSON 备份（含 raw 与探测字段）。返回导出行数。"""
    rows = accounts if accounts is not None else load_accounts()
    if not rows:
        return 0
    payload = {
        'version': 1,
        'exported_at': _now_iso(),
        'count': len(rows),
        'accounts': rows,
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return len(rows)


def export_accounts(path: str, accounts: list[dict] | None = None) -> tuple[str, int]:
    """按扩展名导出账号库。返回 (格式, 行数)。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.json':
        return 'json', export_json(path, accounts)
    if ext and ext != '.csv':
        path = f'{path}.csv'
    return 'csv', export_csv(path, accounts)
