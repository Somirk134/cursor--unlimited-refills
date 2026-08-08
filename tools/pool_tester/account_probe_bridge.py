"""账号库探测 — 对接 core.account_probe。

探测请求只携带该账号自己的 Token（Cookie/Bearer），
不发送 device_code、machineId，也不读写 seamless_state / wx_token.txt，
因此不会因本机设备指纹把多个账号「连坐」。
"""
from __future__ import annotations

import threading
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any, Callable

from core.account_probe import is_jwt_expired, probe_account_usage

# 并发探测线程数（仅 HTTP 请求并行，每条账号独立 token）
PROBE_MAX_WORKERS = 8

def _account_token(account: dict) -> str:
    raw = account.get('raw') or {}
    web = raw.get('web_token') or ''
    if web:
        return str(web)
    return str(account.get('token') or '')


def _bearer_token(account: dict) -> str:
    tok = _account_token(account)
    if '::' in tok:
        return tok.split('::', 1)[1]
    return tok


def probe_one(account: dict) -> dict:
    """探测单条账号，只使用该条记录的 token（不读全局状态）。"""
    email = account.get('email') or ''
    bearer = _bearer_token(account)
    if not bearer:
        return {
            'probe_status': 'error',
            'probe_percent': None,
            'probe_wall_percent': None,
            'probe_message': '无 Token',
            'email': email,
        }
    if is_jwt_expired(bearer):
        return {
            'probe_status': 'expired',
            'probe_percent': None,
            'probe_wall_percent': None,
            'probe_message': 'Token 已过期',
            'email': email,
        }
    raw_probe = probe_account_usage(_account_token(account), include_event_count=False)
    status = str(raw_probe.get('status') or 'error')
    pct = raw_probe.get('percent')
    wall = raw_probe.get('wall_percent')
    if status == 'valid':
        if isinstance(pct, (int, float)) and pct >= 100:
            probe_status = 'limited'
            msg = f'用量已满 {pct:.0f}%'
        elif isinstance(wall, (int, float)) and wall >= 100:
            probe_status = 'limited'
            msg = f'撞墙口径 {wall:.0f}%'
        elif isinstance(pct, (int, float)) and pct >= 80:
            probe_status = 'valid'
            msg = f'用量 {pct:.0f}%（将满）'
        elif isinstance(pct, (int, float)):
            probe_status = 'valid'
            msg = f'用量 {pct:.0f}%'
        else:
            probe_status = 'valid'
            msg = '可用'
    elif status == 'expired':
        probe_status = 'expired'
        msg = 'Token 已过期'
    elif status == 'throttled':
        probe_status = 'throttled'
        msg = '探测限流（非账号用尽）'
    elif status == 'network_error':
        probe_status = 'network_error'
        msg = '网络失败'
    else:
        probe_status = status or 'error'
        msg = f'探测失败: {status}'
    return {
        'probe_status': probe_status,
        'probe_percent': pct if isinstance(pct, (int, float)) else None,
        'probe_wall_percent': wall if isinstance(wall, (int, float)) else None,
        'probe_message': msg,
        'email': email,
    }


def classify_for_ui(
    probe_status: str,
    probe_percent: float | None = None,
    probe_wall_percent: float | None = None,
) -> tuple[str, str]:
    """返回 (展示文案, QSS objectName)。"""
    s = str(probe_status or '').lower()
    if s == 'limited':
        pct = probe_percent if isinstance(probe_percent, (int, float)) else None
        wall = probe_wall_percent if isinstance(probe_wall_percent, (int, float)) else None
        if isinstance(pct, (int, float)) and pct >= 100:
            return '已满', 'StatusBadgeProbeBad'
        if isinstance(wall, (int, float)) and wall >= 100:
            return '撞墙', 'StatusBadgeProbeBad'
        return '已满', 'StatusBadgeProbeBad'
    if s == 'valid':
        if isinstance(probe_percent, (int, float)) and probe_percent >= 80:
            return '将满', 'StatusBadgeProbeWarn'
        return '可用', 'StatusBadgeProbeOk'
    if s == 'expired':
        return '过期', 'StatusBadgeProbeBad'
    if s in ('throttled', 'network_error'):
        return '未确定', 'StatusBadgeProbeMuted'
    if not s or s == 'unknown':
        return '未探测', 'StatusBadgeProbeMuted'
    return probe_status or '未知', 'StatusBadgeProbeMuted'


def probe_accounts_batch(
    accounts: list[dict],
    *,
    on_progress: Callable[..., Any] | None = None,
    on_each: Callable[..., Any] | None = None,
    should_stop: Callable[[], bool] | None = None,
    max_workers: int = PROBE_MAX_WORKERS,
) -> tuple[list[dict], bool]:
    """并发探测多条账号（每条独立 token，互不共享会话）。返回 (results, aborted)。"""
    if not accounts:
        return [], False

    workers = max(1, min(max_workers, len(accounts)))
    results: list[dict] = []
    results_lock = threading.Lock()
    done_count = 0
    aborted = False
    total = len(accounts)

    def _run_one(acc: dict) -> dict:
        result = probe_one(acc)
        return {**result, 'account_id': acc.get('id', '')}

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='acct-probe') as pool:
        pending: dict[Future, dict] = {
            pool.submit(_run_one, acc): acc for acc in accounts
        }
        while pending:
            if should_stop and should_stop():
                aborted = True
                for fut in pending:
                    fut.cancel()
                break
            finished, _ = wait(pending.keys(), timeout=0.2, return_when=FIRST_COMPLETED)
            if not finished:
                continue
            for fut in finished:
                acc = pending.pop(fut)
                if fut.cancelled():
                    continue
                try:
                    result = fut.result()
                except Exception as e:
                    result = {
                        'probe_status': 'error',
                        'probe_percent': None,
                        'probe_wall_percent': None,
                        'probe_message': str(e),
                        'email': acc.get('email') or '',
                        'account_id': acc.get('id', ''),
                    }
                with results_lock:
                    results.append(result)
                    done_count += 1
                    current = done_count
                if on_each:
                    on_each(result, acc)
                if on_progress:
                    on_progress(current, total, result)

    return results, aborted