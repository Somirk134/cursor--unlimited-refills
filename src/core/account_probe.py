"""Cursor 账号用量探测 — 供 seamless_server 与 pool_tester 账号库共用。

HTTP 请求仅携带账号 Token（Cookie / Bearer），不含本机 device_code 或 machineId。
"""
from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
from typing import Optional

_CURSOR_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Cursor/0.48.6 Chrome/132.0.6834.210 '
    'Electron/34.3.4 Safari/537.36'
)


def jwt_expiry(token: str) -> int | None:
    """解析 JWT exp 字段（Unix 秒），失败返回 None。"""
    if not token or not str(token).strip():
        return None
    raw = str(token).strip()
    if '::' in raw:
        raw = raw.split('::', 1)[1]
    parts = raw.split('.')
    if len(parts) < 2:
        return None
    try:
        padded = parts[1] + '=' * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode('utf-8'))
        exp = payload.get('exp')
        return int(exp) if exp is not None else None
    except Exception:
        return None


def is_jwt_expired(token: str, *, skew_seconds: int = 60) -> bool:
    exp = jwt_expiry(token)
    if exp is None:
        return False
    return time.time() >= (exp - skew_seconds)


def derive_web_token(token: str) -> Optional[str]:
    """从 accessToken(JWT) 本地派生 web_token（uid::jwt）。"""
    if not token:
        return None
    if '::' in token:
        return token
    parts = token.split('.')
    if len(parts) < 2:
        return None
    try:
        padded = parts[1] + '=' * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode('utf-8'))
        sub = payload.get('sub')
        if not sub:
            return None
        sub = str(sub)
        uid = sub.split('|', 1)[1] if '|' in sub else sub
        if not uid:
            return None
        return uid + '::' + token
    except Exception:
        return None


def plan_percent(plan: dict) -> Optional[float]:
    """proactive 换号口径：只认 totalPercentUsed（total-only）。"""
    total = plan.get('totalPercentUsed')
    if isinstance(total, (int, float)):
        return min(100.0, float(total))
    cands = []
    for k in ('autoPercentUsed', 'apiPercentUsed'):
        v = plan.get(k)
        if isinstance(v, (int, float)):
            cands.append(min(100.0, float(v)))
    if cands:
        return max(cands)
    limit = plan.get('limit')
    remaining = plan.get('remaining')
    used = plan.get('used')
    spend = plan.get('totalSpend')
    if isinstance(limit, (int, float)) and limit > 0:
        if isinstance(remaining, (int, float)):
            return min(100.0, (float(limit) - float(remaining)) * 100.0 / float(limit))
        if isinstance(used, (int, float)):
            return min(100.0, float(used) * 100.0 / float(limit))
        if isinstance(spend, (int, float)):
            return min(100.0, float(spend) * 100.0 / float(limit))
    return 0.0


def plan_percent_wall(plan: dict) -> Optional[float]:
    """真实撞墙核实口径：取 total/auto/api 最大值。"""
    cands = []
    for k in ('totalPercentUsed', 'autoPercentUsed', 'apiPercentUsed'):
        v = plan.get(k)
        if isinstance(v, (int, float)):
            cands.append(min(100.0, float(v)))
    if cands:
        return max(cands)
    return plan_percent(plan)


def _probe_via_usage_summary(web_token: str) -> tuple[str, Optional[float], Optional[float]]:
    cookie_val = web_token.replace('::', '%3A%3A') if '::' in web_token else web_token
    req = urllib.request.Request(
        'https://cursor.com/api/usage-summary',
        method='GET',
        headers={
            'Cookie': 'WorkosCursorSessionToken=' + cookie_val,
            'Accept': 'application/json',
            'User-Agent': _CURSOR_UA,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = json.loads(r.read().decode('utf-8'))
            ind = body.get('individualUsage') if isinstance(body, dict) else None
            plan = ind.get('plan') if isinstance(ind, dict) else None
            if not isinstance(plan, dict):
                return ('parse_error', None, None)
            return ('valid', plan_percent(plan), plan_percent_wall(plan))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return ('expired', None, None)
        if e.code == 429:
            return ('throttled', None, None)
        return ('network_error', None, None)
    except Exception:
        return ('network_error', None, None)


def _probe_via_current_period(token: str) -> tuple[str, Optional[float], Optional[float]]:
    req = urllib.request.Request(
        'https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage',
        data=b'{}',
        method='POST',
        headers={
            'Authorization': 'Bearer ' + token,
            'Content-Type': 'application/json',
            'Connect-Protocol-Version': '1',
            'User-Agent': _CURSOR_UA,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = json.loads(r.read().decode('utf-8'))
            plan = body.get('planUsage') if isinstance(body, dict) else None
            if not isinstance(plan, dict):
                return ('parse_error', None, None)
            return ('valid', plan_percent(plan), plan_percent_wall(plan))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return ('expired', None, None)
        if e.code == 429:
            return ('throttled', None, None)
        return ('network_error', None, None)
    except Exception:
        return ('network_error', None, None)


def probe_event_count(web_token: str) -> Optional[int]:
    cookie_val = web_token.replace('::', '%3A%3A') if '::' in web_token else web_token
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - 2592000000
    payload = json.dumps({
        'startDate': str(start_ms),
        'endDate': str(end_ms),
        'page': 1,
        'pageSize': 1,
    }).encode('utf-8')
    req = urllib.request.Request(
        'https://cursor.com/api/dashboard/get-filtered-usage-events',
        data=payload,
        method='POST',
        headers={
            'Cookie': 'WorkosCursorSessionToken=' + cookie_val,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'Origin': 'https://cursor.com',
            'Referer': 'https://cursor.com/dashboard/usage',
            'User-Agent': _CURSOR_UA,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            body = json.loads(r.read().decode('utf-8'))
    except Exception:
        return None
    tot = body.get('totalUsageEventsCount') if isinstance(body, dict) else None
    return int(tot) if isinstance(tot, (int, float)) else None


def probe_account_usage(token: str, *, include_event_count: bool = False) -> dict:
    """用指定 token 查 Cursor 用量（不写全局缓存、不读本地登录态）。

    Returns: {status, percent, wall_percent, event_count?}
      status ∈ {valid, expired, throttled, network_error, parse_error, error}
    """
    if not token or not str(token).strip():
        return {'status': 'error', 'percent': None, 'wall_percent': None, 'event_count': None}
    token = str(token).strip()
    bearer = token.split('::', 1)[1] if '::' in token else token
    web_token = derive_web_token(bearer)
    b_status, b_pct, b_wall = _probe_via_current_period(bearer)
    u_status, u_pct, u_wall = ('', None, None)
    if web_token:
        u_status, u_pct, u_wall = _probe_via_usage_summary(web_token)
    if b_status == 'valid' or u_status == 'valid':
        status = 'valid'
        cands = [p for s, p in [(b_status, b_pct), (u_status, u_pct)] if s == 'valid' and isinstance(p, (int, float))]
        pct = max(cands) if cands else None
        wall_cands = [p for s, p in [(b_status, b_wall), (u_status, u_wall)] if s == 'valid' and isinstance(p, (int, float))]
        wall_pct = max(wall_cands) if wall_cands else None
    elif 'expired' in (b_status, u_status):
        status, pct, wall_pct = ('expired', None, None)
    else:
        status, pct, wall_pct = (b_status or u_status or 'error', None, None)
    event_count = None
    if include_event_count and status == 'valid' and web_token:
        try:
            event_count = probe_event_count(web_token)
        except Exception:
            event_count = None
    return {
        'status': status,
        'percent': pct,
        'wall_percent': wall_pct,
        'event_count': event_count,
    }
