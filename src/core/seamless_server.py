# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'core\\seamless_server.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

# ***<module>: Failure: Compilation Error
"""本地 Token HTTP 服务 — 供 Cursor 注入 JS 轮询获取最新凭证 + 自动换号"""
from __future__ import annotations
import concurrent.futures
import json
import os
import socket
import time
import threading
import urllib.request
import urllib.error
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Optional
_PORT = 14520
_HOST = '127.0.0.1'
_CANDIDATE_PORTS = (14520, 14521, 14522, 14523, 14524)
_SERVICE_ID = 'wuxian-assistant'
_api_client = None
_auto_switch_lock = threading.Lock()
_last_auto_switch: float = 0.0
_AUTO_SWITCH_COOLDOWN = 10
_on_switch_callback = None
_seamless_disabled_for_platform = False
_reset_machine_lock = threading.Lock()
_last_reset_machine: float = 0.0
_RESET_MACHINE_COOLDOWN = 8
_cursor_stale_cache: tuple[float, bool] = (0.0, False)
_CURSOR_STALE_TTL = 30.0
def _running_cursor_stale_cached() -> bool:
    global _cursor_stale_cache
    # ***<module>._running_cursor_stale_cached: Failure detected at line number 8 and instruction offset 2: Different bytecode
    now = time.time()
    ts, val = _cursor_stale_cache
    if now - ts < _CURSOR_STALE_TTL:
        return val
    else:
        try:
            from core import cursor_patch
            val = bool(cursor_patch.is_running_cursor_stale())
        except Exception:
            val = False
        _cursor_stale_cache = (now, val)
        return val
_machine_ids_lock = threading.Lock()
_pending_machine_ids: Optional[dict] = None
_machine_ids_rev: int = 0
def publish_machine_ids(ids: Optional[dict]):
    """登记一组新指纹供注入端同步到 window.store，并自增 rev。\n\n    Args:\n        ids: MachineIDResetter.last_ids 形态（telemetry.* 键）或 None。\n             None 时忽略（不自增 rev）。\n    """
    global _machine_ids_rev
    global _pending_machine_ids
    if not ids:
        return None
    else:
        short = {'machineId': ids.get('telemetry.machineId'), 'macMachineId': ids.get('telemetry.macMachineId'), 'devDeviceId': ids.get('telemetry.devDeviceId'), 'sqmId': ids.get('telemetry.sqmId')}
        if not short.get('machineId'):
            return None
        else:
            with _machine_ids_lock:
                _pending_machine_ids = short
                _machine_ids_rev += 1
                rev = _machine_ids_rev
            print(f'[SeamlessServer] published new machineIds rev={rev}')
def _seed_machine_ids_from_disk() -> None:
    # irreducible cflow, using cdg fallback
    """首次需要时，用磁盘上的「当前指纹」预置 _pending_machine_ids。\n\n    背景（治本一开注入就 too-many）：\n        渲染进程发 AI 请求的 x-cursor-checksum 现读 ``window.store.telemetry.machineId``，\n        而 window.store 是启动时从 storage.json 加载的。若 storage.json 里仍是被服务端\n        拉黑的旧指纹（例如重装也没清掉的老 machineId / 被运行中 Cursor clobber 回去的值），\n        那么**一开注入、checksum 就用上这个旧指纹 → too many**，哪怕主进程 getMachineId\n        早已改读 wx_mid.json 的新值。\n\n    解决：服务端启动后，第一次 /api/get-token 就把「主进程实际使用的指纹」\n    （wx_mid.json 优先，storage.json 兜底补字段）下发，注入端据此把 window.store\n    对齐到同一组新指纹，渲染进程与主进程指纹从此一致。\n\n    幂等：仅当 _pending_machine_ids still None 时执行；真正重置/换号后由\n    publish_machine_ids 覆盖为更新的一组。\n    """
    # ***<module>._seed_machine_ids_from_disk: Failure: Compilation Error
    with _machine_ids_lock:
        if _pending_machine_ids:
            return
    try:
        from core.machine_reset import _override_mid_path, _storage_json_path
    except Exception:
        try:
            from machine_reset import _override_mid_path, _storage_json_path
        except Exception:
            return None
    ids = {}
    try:
        with open(_override_mid_path(), 'r', encoding='utf-8') as f:
            ov = json.load(f)
        if ov.get('machineId'):
            ids['telemetry.machineId'] = ov['machineId']
        if ov.get('macMachineId'):
            ids['telemetry.macMachineId'] = ov['macMachineId']
        if ov.get('devDeviceId'):
            ids['telemetry.devDeviceId'] = ov['devDeviceId']
    except Exception:
        pass
    try:
        with open(_storage_json_path(), 'r', encoding='utf-8') as f:
            st = json.load(f)
        for k in ['telemetry.machineId', 'telemetry.macMachineId', 'telemetry.devDeviceId', 'telemetry.sqmId']:
            if st.get(k):
                ids.setdefault(k, st.get(k))
    except Exception:
        pass
    if ids.get('telemetry.machineId'):
        publish_machine_ids(ids)
        print('[SeamlessServer] seeded machineIds from disk (wx_mid.json/storage.json)')
def _read_eh_mappings() -> list:
    # irreducible cflow, using cdg fallback
    """读取 wx_eh_map.json 的 old→new 指纹映射，下发给渲染进程注入端做字符串替换。\n\n    治本 too-many 的关键补强（对齐续杯助手渲染层做法）：渲染进程发 AI 请求时\n    x-cursor-checksum 里明文含旧 machineId。原先只靠 _CSUM_PATTERN 正则 patch 让\n    渲染进程现读 window.store，Cursor 一升级正则失配就彻底失效。改为把 ExtHost\n    同款 old→new 映射也下发给渲染进程，注入端在 window.fetch 出网前直接把 header/body\n    里的旧指纹替换成新值——不依赖任何代码形态，Cursor 升级也不失效。\n\n    映射源与 ExtHost hook 共用 wx_eh_map.json（由 MachineIDResetter 每次重置追加）。\n    """
    # ***<module>._read_eh_mappings: Failure: Compilation Error
    try:
        from core.machine_reset import _eh_map_path
    except Exception:
        from machine_reset import _eh_map_path
    try:
        with open(_eh_map_path(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        maps = data.get('mappings') if isinstance(data, dict) else None
        if not isinstance(maps, list):
            return []
        out = []
        for m in maps:
            if isinstance(m, dict) and isinstance(m.get('old'), str) and isinstance(m.get('new'), str) and (len(m['old']) >= 8) and (m['old']!= m['new']):
                out.append({'old': m['old'], 'new': m['new']})
        return out
    except Exception:
        return []
_auto_switch_enabled: bool = True
_auto_switch_server_allowed: bool = True
def set_api_client(client):
    """绑定 API 客户端，供自动换号使用"""
    global _api_client
    _api_client = client
def set_on_switch_callback(callback):
    """注册自动换号成功后的回调，callback(email: str)"""
    global _on_switch_callback
    _on_switch_callback = callback
def set_seamless_disabled(disabled: bool):
    global _seamless_disabled_for_platform
    _seamless_disabled_for_platform = disabled
def _auto_switch_pref_path() -> str:
    # ***<module>._auto_switch_pref_path: Failure detected at line number 54 and instruction offset 28: Different bytecode
    home = os.path.expanduser('~')
    d = os.path.join(home, '.wuxian-assistant')
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, 'auto_switch_pref.json')
def load_auto_switch_pref() -> bool:
    """从偏好文件加载「自动换号」开关，回写模块状态。\n\n    v2.4.0 起：偏好文件不存在时默认 True（自动开启），并立即写盘记录这个默认值。\n    这样新用户和升级后从未点过开关的老用户都直接享受 DOM too-many 自动重置；\n    主动关过的老用户偏好仍被尊重（文件存在 enabled=False）。\n    """
    global _auto_switch_enabled
    # ***<module>.load_auto_switch_pref: Failure detected at line number 62 and instruction offset 24: Different bytecode
    pref_path = _auto_switch_pref_path()
    try:
        with open(pref_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        _auto_switch_enabled = bool(data.get('enabled', True))
    except FileNotFoundError:
        _auto_switch_enabled = True
        try:
            with open(pref_path, 'w', encoding='utf-8') as f:
                json.dump({'enabled': True, 'default_seeded': True}, f)
        except OSError as e:
            print(f'[SeamlessServer] seed default auto-switch pref failed: {e}')
    except (json.JSONDecodeError, OSError):
        _auto_switch_enabled = True
    return _auto_switch_enabled
def set_auto_switch_enabled(enabled: bool):
    """设置并持久化「自动换号」开关。"""
    global _auto_switch_enabled
    # ***<module>.set_auto_switch_enabled: Failure detected at line number 81 and instruction offset 36: Different bytecode
    _auto_switch_enabled = bool(enabled)
    try:
        tmp = _auto_switch_pref_path() + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'enabled': _auto_switch_enabled}, f)
        os.replace(tmp, _auto_switch_pref_path())
    except OSError as e:
        print(f'[SeamlessServer] persist auto-switch pref failed: {e}')
    print(f"[SeamlessServer] auto-switch {('enabled' if _auto_switch_enabled else 'disabled')}")
def is_auto_switch_user_enabled() -> bool:
    """用户本地「自动换号」勾选偏好（不含服务端总开关），仅用于 UI 回显勾选态。"""
    return _auto_switch_enabled
def set_auto_switch_server_allowed(allowed: bool):
    """设置服务端「自动换号」总开关。关闭后即时禁用（注入端下次 1s 轮询即收到 false）。"""
    global _auto_switch_server_allowed
    _auto_switch_server_allowed = bool(allowed)
def is_auto_switch_server_allowed() -> bool:
    return _auto_switch_server_allowed
def is_auto_switch_enabled() -> bool:
    """生效态 = 用户勾选 且 服务端允许。下发给注入端、以及各端点门控都用它。"""
    return _auto_switch_enabled and _auto_switch_server_allowed
_USAGE_LIMIT_PCT = 90.0
_USAGE_EVENT_LIMIT = 45
_RATELIMIT_FLAG_TTL = 180.0
def set_usage_limit_pct(pct) -> None:
    """设置换号用量百分比阈值（后台可配）。非法值忽略，保持原值。"""
    global _USAGE_LIMIT_PCT
    try:
        val = float(pct)
    except (TypeError, ValueError):
        return None
    if 0 < val <= 100:
        _USAGE_LIMIT_PCT = val
        print(f'[SeamlessServer] usage limit threshold set to {val:.0f}%')
def get_usage_limit_pct() -> float:
    return _USAGE_LIMIT_PCT
_usage_cache_lock = threading.Lock()
_usage_cache: tuple[float, dict] = (0.0, {})
_CURSOR_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Cursor/0.48.6 Chrome/132.0.6834.210 Electron/34.3.4 Safari/537.36'
def _derive_web_token(token: str) -> Optional[str]:
    # irreducible cflow, using cdg fallback
    """从 accessToken(JWT) 本地派生 web_token（``uid::jwt``），不访问网络。\n\n    与后端 ``CursorAuthService.deriveWebToken`` 同实现：解 JWT payload 取 ``sub``\n    （形如 ``auth0|user_xxx``），取 ``|`` 后的 uid 拼成 ``uid::token``。\n    ``usage-summary`` 用它作 ``WorkosCursorSessionToken`` cookie（后端标注此口径更准）。\n    """
    # ***<module>._derive_web_token: Failure: Compilation Error
    import base64
    if not token:
        return None
    else:
        if '::' in token:
            return token
    parts = token.split('.')
    if len(parts) < 2:
        return None
    try:
        padded = parts[1]
        padded += '=' * (-len(padded) % 4)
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
def _probe_via_usage_summary(web_token: str) -> tuple[str, Optional[float], Optional[float]]:
    # irreducible cflow, using cdg fallback
    """usage-summary（cookie 鉴权，后端标注更准的主口径）→ (status, percent, wall_percent)。"""
    # ***<module>._probe_via_usage_summary: Failure: Compilation Error
    cookie_val = web_token.replace('::', '%3A%3A') if '::' in web_token else web_token
    req = urllib.request.Request('https://cursor.com/api/usage-summary', method='GET', headers={'Cookie': 'WorkosCursorSessionToken=' + cookie_val, 'Accept': 'application/json', 'User-Agent': _CURSOR_UA})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = json.loads(r.read().decode('utf-8'))
            ind = body.get('individualUsage') if isinstance(body, dict) else None
            plan = ind.get('plan') if isinstance(ind, dict) else None
            if not isinstance(plan, dict):
                return ('parse_error', None, None)
            return ('valid', _plan_percent(plan), _plan_percent_wall(plan))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return ('expired', None, None)
        if e.code == 429:
            return ('throttled', None, None)
        return ('network_error', None, None)
    except Exception:
        return ('network_error', None, None)
def _probe_via_current_period(token: str) -> tuple[str, Optional[float], Optional[float]]:
    # irreducible cflow, using cdg fallback
    """GetCurrentPeriodUsage（Bearer 鉴权）→ (status, percent, wall_percent)。usage-summary 网络失败时兜底。"""
    # ***<module>._probe_via_current_period: Failure: Compilation Error
    req = urllib.request.Request('https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage', data=b'{}', method='POST', headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json', 'Connect-Protocol-Version': '1', 'User-Agent': _CURSOR_UA})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = json.loads(r.read().decode('utf-8'))
            plan = body.get('planUsage') if isinstance(body, dict) else None
            if not isinstance(plan, dict):
                return ('parse_error', None, None)
            return ('valid', _plan_percent(plan), _plan_percent_wall(plan))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return ('expired', None, None)
        if e.code == 429:
            return ('throttled', None, None)
        return ('network_error', None, None)
    except Exception:
        return ('network_error', None, None)
def _plan_percent(plan: dict) -> Optional[float]:
    """proactive 换号口径：**只认 totalPercentUsed**（整体额度），不取 auto/api 的 max。\n\n    实测真实 Free 号 GetCurrentPeriodUsage：``limit/used/remaining`` 恒为 0 不可用；\n    而 ``autoPercentUsed`` 常在 total 远未满时就到 100（真实样本：auto=100 但 total=79）。\n    旧实现取 auto/api/total 的最大值 → 账号总额度还剩两成就被判\"用满\"换号，正是账号\n    \"不耐用\"的主因。改为只认 total：真正撞墙（auto 用满导致请求被拦）交由 ExtHost 的\n    真实 429 flag 兜底换号（见 _verify_can_switch 的 wall_percent 口径）。\n    total 缺失时才退回 auto/api，再退回 limit 推导。\n    """
    total = plan.get('totalPercentUsed')
    if isinstance(total, (int, float)):
        return min(100.0, float(total))
    else:
        cands = []
        for k in ['autoPercentUsed', 'apiPercentUsed']:
            v = plan.get(k)
            if isinstance(v, (int, float)):
                cands.append(min(100.0, float(v)))
        if cands:
            return max(cands)
        else:
            limit = plan.get('limit')
            remaining = plan.get('remaining')
            used = plan.get('used')
            spend = plan.get('totalSpend')
            if isinstance(limit, (int, float)) and limit > 0:
                if isinstance(remaining, (int, float)):
                    return min(100.0, (float(limit) - float(remaining)) * 100.0 / float(limit))
                else:
                    if isinstance(used, (int, float)):
                        return min(100.0, float(used) * 100.0 / float(limit))
                    else:
                        if isinstance(spend, (int, float)):
                            return min(100.0, float(spend) * 100.0 / float(limit))
            return 0.0
def _plan_percent_wall(plan: dict) -> Optional[float]:
    """真实撞墙(429)核实口径：取 auto/api/total 三者**最大值**。\n\n    auto 子额度用满(=100)时用户实际已被 Cursor 拦下（发不出 auto 请求）；此口径**仅**\n    用于「ExtHost 抓到真实 429」后核实是否真撞墙——auto=100 即视为用尽、放行换号，\n    避免用户卡在发不出请求的号上。proactive 轮询**不**用此口径（用保守的 total-only\n    _plan_percent），从而 total 还剩两成时不会误换。\n    """
    cands = []
    for k in ['totalPercentUsed', 'autoPercentUsed', 'apiPercentUsed']:
        v = plan.get(k)
        if isinstance(v, (int, float)):
            cands.append(min(100.0, float(v)))
    if cands:
        return max(cands)
    else:
        return _plan_percent(plan)
def _probe_event_count(web_token: str) -> Optional[int]:
    """查最近 30 天 premium 事件数（Free 号唯一可信的\"用没用完\"指标）。\n\n    只取 totalUsageEventsCount（一次请求即可，无需翻页），对齐后端 fetchEventStats。\n    """
    # ***<module>._probe_event_count: Failure detected at line number 158 and instruction offset 28: Different bytecode
    cookie_val = web_token.replace('::', '%3A%3A') if '::' in web_token else web_token
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - 2592000000
    payload = json.dumps({'startDate': str(start_ms), 'endDate': str(end_ms), 'page': 1, 'pageSize': 1}).encode('utf-8')
    req = urllib.request.Request('https://cursor.com/api/dashboard/get-filtered-usage-events', data=payload, method='POST', headers={'Cookie': 'WorkosCursorSessionToken=' + cookie_val, 'Content-Type': 'application/json', 'Accept': 'application/json', 'Origin': 'https://cursor.com', 'Referer': 'https://cursor.com/dashboard/usage', 'User-Agent': _CURSOR_UA})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            body = json.loads(r.read().decode('utf-8'))
    except Exception:
        return None
    tot = body.get('totalUsageEventsCount') if isinstance(body, dict) else None
    return int(tot) if isinstance(tot, (int, float)) else None
def _probe_usage(token: str) -> dict:
    """本地用当前账号 token 查用量（对齐后端 probeCursorUsage 口径）。\n\n    Returns dict: {status, percent, wall_percent, event_count}。\n      status ∈ {valid, expired, rate_limited, network_error, parse_error, error}\n      percent      = total-only（proactive 轮询换号口径）\n      wall_percent = max(total,auto,api)（真实 429 撞墙核实口径）\n    """
    if not token or not str(token).strip():
        return {'status': 'error', 'percent': None, 'event_count': None}
    else:
        token = str(token).strip()
        web_token = _derive_web_token(token)
        b_status, b_pct, b_wall = _probe_via_current_period(token)
        u_status, u_pct, u_wall = ('', None, None)
        if web_token:
            u_status, u_pct, u_wall = _probe_via_usage_summary(web_token)
        if b_status == 'valid' or u_status == 'valid':
            status = 'valid'
            cands = [p for s, p in [(b_status, b_pct), (u_status, u_pct)] if s == 'valid' and isinstance(p, (int, float))]
            pct = max(cands) if cands else None
            wall_cands = [p for s, p in [(b_status, b_wall), (u_status, u_wall)] if s == 'valid' and isinstance(p, (int, float))]
            wall_pct = max(wall_cands) if wall_cands else None
        else:
            if 'expired' in (b_status, u_status):
                status, pct, wall_pct = ('expired', None, None)
            else:
                status, pct, wall_pct = (b_status or u_status or 'error', None, None)
        event_count = None
        if status == 'valid' and web_token:
                try:
                    event_count = _probe_event_count(web_token)
                except Exception:
                    event_count = None
        return {'status': status, 'percent': pct, 'wall_percent': wall_pct, 'event_count': event_count}
def _classify_usage(probe: dict) -> dict:
    """把探测结果判定成是否该换号。\n\n    只认「当前计费周期」的真实可用性：valid 且 percent≥阈值 才换号。\n    - 不再据 event_count 换号：它是近 30 天滚动统计，回收老号历史值可能≥45，\n      但当前周期已归零（满血可用），据此换号会导致\"没提问也自动换号\"的误报。\n    - 不再据探测接口 429 换号：那是探测被节流(throttled)，非账号用完。\n    真正的\"撞墙即换\"由 ExtHost 抓真实请求 429 的 flag 触发（见 _check_ratelimit_flag）。\n    """
    status = probe.get('status')
    pct = probe.get('percent')
    events = probe.get('event_count')
    should = status == 'valid' and isinstance(pct, (int, float)) and (pct >= _USAGE_LIMIT_PCT)
    return {'should_switch': should, 'percent': pct, 'wall_percent': probe.get('wall_percent'), 'event_count': events, 'status': status, 'threshold': _USAGE_LIMIT_PCT}
_USAGE_REFRESH_OK = 20.0
_USAGE_REFRESH_MAX = 300.0
_usage_refresh_started = False
_usage_refresh_lock = threading.Lock()
_usage_refresh_stop = threading.Event()
def _refresh_usage_once() -> Optional[dict]:
    """探测一次并写入缓存；auto-switch 关闭或无 token 时跳过（返回 None）。"""
    global _usage_cache
    # ***<module>._refresh_usage_once: Failure detected at line number 220 and instruction offset 88: Different bytecode
    if _seamless_disabled_for_platform or not is_auto_switch_enabled():
        return None
    else:
        try:
            token = read_state().get('accessToken', '') or ''
        except Exception:
            token = ''
        if not token:
            return None
        else:
            result = _classify_usage(_probe_usage(token))
            with _usage_cache_lock:
                _usage_cache = (time.time(), result)
            return result
def _usage_refresh_loop() -> None:
    net_fails = 0
    while not _usage_refresh_stop.is_set():
        delay = _USAGE_REFRESH_OK
        try:
            result = _refresh_usage_once()
            if result is not None:
                if result.get('status') in ['network_error', 'error', 'throttled']:
                    net_fails += 1
                    delay = min(_USAGE_REFRESH_MAX, _USAGE_REFRESH_OK * 2 ** net_fails)
                else:
                    net_fails = 0
        except Exception:
            pass
        if _usage_refresh_stop.wait(delay):
            break
def _start_usage_refresher() -> None:
    """幂等启动后台刷新线程。首次被注入端调用 check-usage 时触发。"""
    global _usage_refresh_started
    # ***<module>._start_usage_refresher: Failure detected at line number 247 and instruction offset 72: Different bytecode
    with _usage_refresh_lock:
        if _usage_refresh_started:
            return
        else:
            _usage_refresh_started = True
    _usage_refresh_stop.clear()
    threading.Thread(target=_usage_refresh_loop, daemon=True, name='UsageRefresher').start()
def _check_ratelimit_flag() -> Optional[dict]:
    # irreducible cflow, using cdg fallback
    """读取 ExtHost 写的真实限流 flag：新鲜(≤TTL)则消费掉并返回换号判定，否则 None。\n\n    ExtHost 抓到 429 / 体内 RESOURCE_EXHAUSTED 等真实限流会写 wx_ratelimit.flag，\n    这是 Free 号唯一可靠的\"用完\"信号（百分比恒 0、事件数不准）。纯本地读文件，\n    不打网络，供高频快轮询实现\"撞墙即换\"。\n    """
    # ***<module>._check_ratelimit_flag: Failure: Compilation Error
    try:
        from core import machine_reset
        age = machine_reset.read_ratelimit_flag_age()
        if age is not None and age <= _RATELIMIT_FLAG_TTL:
            machine_reset.clear_ratelimit_flag()
            return {'should_switch': True, 'status': 'rate_limited', 'reason': 'exthost-429', 'threshold': _USAGE_LIMIT_PCT}
    except Exception:
        pass
    return None
def _handle_ratelimit_check() -> dict:
    """轻量快轮询端点：只查 ExtHost 真实限流 flag（本地读文件、不打网络、不阻塞）。\n\n    供注入端每 ~2s 轮询，实现\"Cursor 真拦那一刻即换号\"——不必等 60s 用量轮询。\n    """
    if _seamless_disabled_for_platform or not is_auto_switch_enabled():
        return {'should_switch': False, 'reason': 'disabled'}
    else:
        hit = _check_ratelimit_flag()
        return hit if hit else {'should_switch': False}
def _handle_check_usage() -> dict:
    """注入端主动轮询用量：只回读后台线程刷新的缓存，**绝不阻塞**。\n\n    判定口径：当前计费周期 percent≥90 → 用完（真实撞墙由 exthost flag 单独兜底）。\n    连不上 Cursor 时后台探测返回 network_error → should_switch=False，不换号；\n    单线程 HTTP server 也不会被网络超时卡住（探测都在后台线程里做）。\n    """
    if _seamless_disabled_for_platform or not is_auto_switch_enabled():
        return {'should_switch': False, 'reason': 'disabled', 'threshold': _USAGE_LIMIT_PCT}
    else:
        hit = _check_ratelimit_flag()
        if hit:
            return hit
        else:
            _start_usage_refresher()
            with _usage_cache_lock:
                _, cached = _usage_cache
            if cached:
                return cached
            else:
                return {'should_switch': False, 'status': 'pending', 'threshold': _USAGE_LIMIT_PCT}
def _state_file_path() -> str:
    # ***<module>._state_file_path: Failure detected at line number 276 and instruction offset 28: Different bytecode
    home = os.path.expanduser('~')
    d = os.path.join(home, '.wuxian-assistant')
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, 'seamless_state.json')
STATE_FILE = _state_file_path()
load_auto_switch_pref()
def read_state() -> dict:
    # irreducible cflow, using cdg fallback
    # ***<module>.read_state: Failure: Compilation Error
    try:
        with open(STATE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {'config': {'enabled': False}, 'accessToken': '', 'refreshToken': '', 'email': '', 'is_new': False, 'machineIds': {}}
def write_state(state: dict):
    # ***<module>.write_state: Failure detected at line number 283 and instruction offset 26: Different bytecode
    tmp = STATE_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)
def _audit_log(payload: dict):
    # irreducible cflow, using cdg fallback
    """追加一行 JSONL 到 ~/.wuxian-assistant/auto_switch_audit.jsonl\n\n    用来诊断\"为什么换号\"。每条带 ts/reason/url/status/result，可用 tail -f 实时观察。\n    异常一律吞掉——日志不能阻塞主流程。\n    """
    # ***<module>._audit_log: Failure: Compilation Error
    try:
        home = os.path.expanduser('~')
        d = os.path.join(home, '.wuxian-assistant')
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, 'auto_switch_audit.jsonl')
        payload = dict(payload)
        payload.setdefault('ts', time.strftime('%Y-%m-%d %H:%M:%S'))
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(payload, ensure_ascii=False) + '\n')
    except Exception:
        return None
def _verify_can_switch(token: str) -> dict:
    """VerifyService（对齐续杯助手）：限流 / 429 触发换号前，用当前账号实测用量\n    核实是否**真的**额度用尽，避免\"一直换号却没用完额度\"。\n\n    Cursor 的 429 / \"You\'ve hit your usage limit\" 横幅分两类：\n      * model_exhausted   —— 当前计费周期额度真用完（实测 percent ≥ 阈值）→ 该换号；\n      * model_limit_reached —— auto 模型**临时限流**（percent 未达阈值，通常几分钟内\n        自动恢复）→ **不该换号**：换了只会把还有大量额度的号一路烧穿号池\n        （正是用户反馈的\"换号没问题了但一直换号\"）。\n\n    Returns dict: {can_switch, percent, status, reason}\n      reason ∈ {model_exhausted, model_limit_reached, expired, verify_failed}\n    """
    # ***<module>._verify_can_switch: Failure detected at line number 297 and instruction offset 88: Different bytecode
    try:
        _start_usage_refresher()
    except Exception:
        pass
    result = None
    try:
        with _usage_cache_lock:
            ts, cached = _usage_cache
        if cached and time.time() - ts <= 30.0:
                result = cached
    except Exception:
        result = None
    if result is None:
        try:
            result = _classify_usage(_probe_usage(token))
        except Exception:
            result = None
    if not result:
        return {'can_switch': False, 'percent': None, 'status': 'unverified', 'reason': 'verify_failed'}
    else:
        status = result.get('status')
        pct = result.get('percent')
        wall = result.get('wall_percent')
        thr = result.get('threshold', _USAGE_LIMIT_PCT)
        if status == 'expired':
            return {'can_switch': True, 'percent': pct, 'status': status, 'reason': 'expired'}
        else:
            metric = wall if isinstance(wall, (int, float)) else pct
            exhausted = isinstance(metric, (int, float)) and isinstance(thr, (int, float)) and (metric >= thr)
            return {'can_switch': bool(exhausted), 'percent': pct, 'status': status, 'reason': 'model_exhausted' if exhausted else 'model_limit_reached'}
def _handle_auto_switch(trigger: dict | None=None) -> dict:
    # irreducible cflow, using cdg fallback
    """处理自动换号请求，返回 JSON 响应体\n\n    Args:\n        trigger: JS 上报的触发原因，形如 {reason, url?, status?, snippet?}\n                 仅用于日志，不影响业务逻辑。\n    """
    global _last_auto_switch
    # ***<module>._handle_auto_switch: Failure: Compilation Error
    trigger = trigger or {}
    reason = trigger.get('reason', 'unknown')
    print(f"[SeamlessServer] auto-switch trigger: reason={reason!r} url={trigger.get('url', '')!r} status={trigger.get('status', '')!r}")
    if _seamless_disabled_for_platform:
        _audit_log({**trigger, 'result': 'disabled'})
        return {'success': False, 'message': '当前系统已关闭无感换号功能'}
    else:
        if not is_auto_switch_enabled():
            _audit_log({**trigger, 'result': 'auto_disabled'})
            return {'success': False, 'message': '自动换号未开启，请手动换号'}
        else:
            if _api_client is None:
                _audit_log({**trigger, 'result': 'no_client'})
                return {'success': False, 'message': '客户端未就绪，请稍后重试'}
            else:
                now = time.time()
                if not _auto_switch_lock.acquire(blocking=False):
                    _audit_log({**trigger, 'result': 'in_progress'})
                    return {'success': False, 'message': '换号进行中，请稍候'}
    if now - _last_auto_switch < _AUTO_SWITCH_COOLDOWN:
        remaining = int(_AUTO_SWITCH_COOLDOWN - (now - _last_auto_switch))
        _audit_log({**trigger, 'result': 'cooldown', 'remaining': remaining})
        _auto_switch_lock.release()
        return {'success': False, 'message': f'冷却中，{remaining}秒后可再次切换'}
    try:
        def _safe_call(fn, **kw):
            try:
                return fn(**kw)
            except Exception:
                return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as _ex:
            f_device = _ex.submit(_safe_call, _api_client.init_device, timeout=6)
            f_quota = _ex.submit(_safe_call, _api_client.refresh_count, timeout=6)
            f_gate = _ex.submit(_safe_call, _api_client.get_switch_gate, timeout=6)
            device_r = f_device.result()
            quota_r = f_quota.result()
            gate = f_gate.result()
        if device_r and device_r.get('success'):
            d = device_r.get('data') or {}
            if d.get('banned'):
                _last_auto_switch = time.time() + 50
                return {'success': False, 'expired': True, 'message': '设备已被封禁，请联系客服处理'}
            if not d.get('activated'):
                _last_auto_switch = time.time() + 50
                return {'success': False, 'expired': True, 'message': '激活码已到期，请联系客服续费'}
        if quota_r and quota_r.get('success'):
            qd = quota_r.get('data') or {}
            if not qd.get('unlimited'):
                try:
                    remain = int(qd.get('over_count', 0))
                except (TypeError, ValueError):
                    remain = 0
                if remain <= 0:
                    _last_auto_switch = time.time() + 120
                    return {'success': False, 'expired': True, 'message': '换号额度已用完，请联系客服充值'}
        _reason_l = str(reason).lower()
        _real_limit = 'rate_limited' in _reason_l or 'exthost-429' in _reason_l or '429' in _reason_l or (str(trigger.get('status', '')).lower() == 'rate_limited')
        if _real_limit:
            verify = _verify_can_switch(read_state().get('accessToken', '') or '')
            print(f"[SeamlessServer] [VerifyService] canSwitch={verify['can_switch']} {verify.get('percent')}% | reason={verify.get('reason')}")
            if not verify['can_switch']:
                pct = verify.get('percent')
                pct_s = f'{pct:.0f}%' if isinstance(pct, (int, float)) else '未知'
                thr_s = f'{_USAGE_LIMIT_PCT:.0f}%'
                _last_auto_switch = time.time()
                _audit_log({**trigger, 'result': 'verify_block', 'percent': pct, 'reason': verify.get('reason')})
                return {'success': False, 'usage_gate': True, 'message': f'当前账号仍有额度（用量 {pct_s}，未达 {thr_s}），疑似临时限流、稍后自动恢复，暂不换号'}
            print('[SeamlessServer] VerifyService confirms exhausted -> switch')
        if not _real_limit and gate and gate.get('enabled') and (not gate.get('allow', True)):
            pct = gate.get('percent')
            thr = gate.get('threshold')
            pct_s = f'{pct:.0f}%' if isinstance(pct, (int, float)) else '未知'
            thr_s = f'{thr:.0f}%' if isinstance(thr, (int, float)) else '阈值'
            _last_auto_switch = time.time()
            _audit_log({**trigger, 'result': 'usage_gate_block', 'percent': pct, 'threshold': thr})
            return {'success': False, 'usage_gate': True, 'message': f'当前账号仍有额度（用量 {pct_s}，未达 {thr_s}），暂不换号'}
        r = _api_client.get_credentials(timeout=15, force_new=_real_limit)
        if not r.get('success'):
            return {'success': False, 'message': r.get('message', '服务器未返回有效数据')}
        data = r.get('data') or {}
        email = data.get('email', '')
        token = data.get('token', '')
        if not email or not token:
            return {'success': False, 'message': data.get('message', '当前暂无可分配账号')}
        from core.seamless_switch import seamless_switch
        if not seamless_switch(email, token):
            return {'success': False, 'message': '写入状态失败'}
        _last_auto_switch = time.time()
        force_reused = bool(data.get('force_reused'))
        print(f'[SeamlessServer] Auto-switched to: {email}' + (' [force_reused]' if force_reused else ''))
        _audit_log({**trigger, 'result': 'switched', 'email': email, 'force_reused': force_reused})
        if _on_switch_callback:
            try:
                _on_switch_callback(email)
            except Exception as e:
                print(f'[SeamlessServer] Callback error: {e}')
        return {'success': True, 'email': email, 'message': '自动换号成功'}
    except Exception as e:
        print(f'[SeamlessServer] Auto-switch error: {e}')
        _audit_log({**trigger, 'result': 'error', 'message': str(e)})
        return {'success': False, 'message': f'换号异常: {e}'}
    finally:
        _auto_switch_lock.release()
def _handle_reset_machine(trigger: dict | None=None) -> dict:
    # irreducible cflow, using cdg fallback
    """处理自动重置机器标识请求（应对设备指纹维度的 too-many limit）。\n\n    与换号不同：不取新账号、不扣额度，只重写机器码。配合 inject 时打的\n    动态指纹补丁（getMachineId 现读 storage.json），运行中的 Cursor 约 1 秒内\n    即可读到新指纹，无需重启。\n\n    Args:\n        trigger: JS 上报的触发原因，形如 {reason, snippet?}，仅用于日志。\n    """
    global _last_reset_machine
    # ***<module>._handle_reset_machine: Failure: Compilation Error
    trigger = dict(trigger or {})
    trigger['action'] = 'reset_machine'
    reason = trigger.get('reason', 'unknown')
    print(f"[SeamlessServer] reset-machine trigger: reason={reason!r} snippet={trigger.get('snippet', '')!r}")
    if not is_auto_switch_enabled():
        _audit_log({**trigger, 'result': 'auto_disabled'})
        return {'success': False, 'message': '自动换号未开启，请手动点「获取账号并登录」'}
    else:
        now = time.time()
        if not _reset_machine_lock.acquire(blocking=False):
            _audit_log({**trigger, 'result': 'in_progress'})
            return {'success': False, 'message': '重置进行中，请稍候'}
        if now - _last_reset_machine < _RESET_MACHINE_COOLDOWN:
            remaining = int(_RESET_MACHINE_COOLDOWN - (now - _last_reset_machine))
            _audit_log({**trigger, 'result': 'cooldown', 'remaining': remaining})
            _reset_machine_lock.release()
            return {'success': False, 'message': f'冷却中，{remaining}秒后可再次重置'}
        try:
            if _running_cursor_stale_cached():
                _audit_log({**trigger, 'result': 'stale_need_full_restart'})
                return {'success': False, 'need_full_restart': True, 'message': '自动重置无效：当前 Cursor 未加载指纹补丁（多为打补丁后没重启）。请点「获取账号并登录」，会自动重启 Cursor 彻底解决 too many。'}
            new_ids = None
            diag = {}
            from core.machine_reset import MachineIDResetter
            resetter = MachineIDResetter(allow_system_guid_uac=False)
            if not resetter.reset():
                diag = dict(resetter.last_diagnostics or {})
                _audit_log({**trigger, 'result': 'reset_failed', 'diag': diag})
                return {'success': False, 'message': '自动处理失败，请手动点「获取账号并登录」重试'}
            new_ids = resetter.last_ids
            diag = dict(resetter.last_diagnostics or {})
            publish_machine_ids(new_ids)
            try:
                from core import cursor_patch
                st = cursor_patch.collect_status()
                if st.found and st.version_ok and st.install and (not st.patched):
                    cursor_patch.apply_patch(st.install)
                    print('[SeamlessServer] dynamic fingerprint patch applied during reset')
            except Exception as e:
                print(f'[SeamlessServer] patch during reset failed (ignored): {e}')
            _last_reset_machine = time.time()
            _audit_log({**trigger, 'result': 'reset_ok', 'diag': diag})
            print(f'[SeamlessServer] Machine id reset done (diag={diag})')
            resp = {'success': True, 'message': '设备标识已重置'}
            if new_ids:
                resp['machineIds'] = {'machineId': new_ids.get('telemetry.machineId'), 'macMachineId': new_ids.get('telemetry.macMachineId'), 'devDeviceId': new_ids.get('telemetry.devDeviceId'), 'sqmId': new_ids.get('telemetry.sqmId')}
            return resp
        except Exception as e:
            print(f'[SeamlessServer] reset-machine error: {e}')
            _audit_log({**trigger, 'result': 'error', 'message': str(e)})
            return {'success': False, 'message': f'重置异常: {e}'}
        finally:
            _reset_machine_lock.release()
class _Handler(BaseHTTPRequestHandler):
    # ***<module>._Handler: Failure: Different bytecode
    def do_GET(self):
        if self.path == '/api/ping':
            self._json_response(200, {'ok': True, 'service': _SERVICE_ID, 'port': self.server.server_port})
        else:
            if self.path == '/api/get-token':
                data = read_state()
                try:
                    cfg = data.get('config')
                    if not isinstance(cfg, dict):
                        cfg = {}
                        data['config'] = cfg
                    cfg['auto_switch'] = is_auto_switch_enabled()
                except Exception:
                    pass
                try:
                    _seed_machine_ids_from_disk()
                except Exception:
                    pass
                try:
                    with _machine_ids_lock:
                        data['machineIdsRev'] = _machine_ids_rev
                        if _pending_machine_ids:
                            data['machineIds'] = _pending_machine_ids
                except Exception:
                    pass
                try:
                    data['mappings'] = _read_eh_mappings()
                except Exception:
                    pass
                self._json_response(200, data)
            else:
                self.send_error(404)
    def _read_json_body(self) -> dict:
        # irreducible cflow, using cdg fallback
        """读取并解析 POST 的 JSON body；异常/超限一律返回空 dict。"""
        # ***<module>._Handler._read_json_body: Failure: Compilation Error
        length = int(self.headers.get('Content-Length') or 0)
        if 0 < length < 4096:
            try:
                raw = self.rfile.read(length)
                if raw:
                    parsed = json.loads(raw.decode('utf-8') or '{}')
                    if isinstance(parsed, dict):
                        return parsed
            except Exception:
                pass
        return {}
    def do_POST(self):
        if self.path == '/api/auto-switch':
            result = _handle_auto_switch(self._read_json_body())
            self._json_response(200, result)
        else:
            if self.path == '/api/reset-machine':
                result = _handle_reset_machine(self._read_json_body())
                self._json_response(200, result)
            else:
                if self.path == '/api/check-usage':
                    result = _handle_check_usage()
                    self._json_response(200, result)
                else:
                    if self.path == '/api/ratelimit-check':
                        result = _handle_ratelimit_check()
                        self._json_response(200, result)
                    else:
                        if self.path == '/api/ack-new':
                            try:
                                state = read_state()
                                if state.get('is_new'):
                                    state['is_new'] = False
                                    write_state(state)
                            except Exception:
                                pass
                            self._json_response(200, {'ok': True})
                        else:
                            self.send_error(404)
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
    def _json_response(self, status: int, data: dict):
        # ***<module>._Handler._json_response: Failure detected at line number 397 and instruction offset 2: Different bytecode
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            return None
    def log_message(self, format, *args):
        return None
class _QuietHTTPServer(HTTPServer):
    """静默客户端断连类异常，避免污染日志（业务本身已完成）。"""
    def handle_error(self, request, client_address):
        import sys as _sys
        exc = _sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError)):
            return None
        else:
            super().handle_error(request, client_address)
def _is_port_in_use(host: str, port: int, timeout: float=0.5) -> bool:
    # irreducible cflow, using cdg fallback
    """检测 host:port 是否已经有人在监听。"""
    # ***<module>._is_port_in_use: Failure: Compilation Error
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
def _is_our_server_alive(host: str, port: int, timeout: float=1.0) -> bool:
    # irreducible cflow, using cdg fallback
    """探测占用 port 的进程是不是另一个本助手实例（能响应 /api/ping 且 service 匹配）。"""
    # ***<module>._is_our_server_alive: Failure: Compilation Error
    req = urllib.request.Request(f'http://{host}:{port}/api/ping', headers={'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status != 200:
                return False
            body = json.loads(r.read().decode('utf-8'))
            return isinstance(body, dict) and body.get('service') == _SERVICE_ID
    except Exception:
        return False
def _wait_until_listening(host: str, port: int, timeout: float=2.0) -> bool:
    # ***<module>._wait_until_listening: Failure detected at line number 423 and instruction offset 2: Different bytecode
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _is_port_in_use(host, port, timeout=0.3):
            return True
        time.sleep(0.05)
    return False
class SeamlessTokenServer:
    # ***<module>.SeamlessTokenServer: Failure: Different bytecode
    """可在 daemon 线程中运行的本地 Token 服务"""
    def __init__(self, host: str=_HOST, port: int=_PORT):
        self._host = host
        self._port = port
        self._server = None
        self._thread = None
    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
    def start(self) -> Optional[str]:
        """启动本地服务。成功返回 None；失败返回面向用户的错误描述字符串。\n\n        在 _CANDIDATE_PORTS 中按序尝试绑定，跳过：\n          1) 已被另一个本助手实例占用的端口（避免抢同伴的连接）\n          2) 已被其他无关程序占用的端口\n        所有候选端口都不可用时返回汇总错误。\n        """
        # ***<module>.SeamlessTokenServer.start: Failure: Compilation Error
        if self.is_running:
            return None
        else:
            last_bind_err = None
            occupied_by_other = []
            occupied_by_us = []
            fallback_server = None
            fallback_port = None
            fallback_thread = None
            for port in _CANDIDATE_PORTS:
                if _is_port_in_use(self._host, port):
                    if _is_our_server_alive(self._host, port):
                        occupied_by_us.append(port)
                    else:
                        occupied_by_other.append(port)
                    continue
                try:
                    server = _QuietHTTPServer((self._host, port), _Handler)
                except OSError as e:
                    last_bind_err = f'{port}: {e}'
                    print(f'[SeamlessServer] bind {self._host}:{port} failed: {e}')
                else:
                    thread = threading.Thread(target=server.serve_forever, daemon=True, name=f'SeamlessTokenServer-{port}')
                    thread.start()
                    if _wait_until_listening(self._host, port, timeout=2.0):
                        self._server = server
                        self._port = port
                        self._thread = thread
                        print(f'[SeamlessServer] Listening on {self._host}:{port}')
                        if fallback_server is not None and fallback_server is not server:
                            try:
                                fallback_server.shutdown()
                            except Exception:
                                pass
                        return None
                    else:
                        last_bind_err = f'{port}: 绑定成功但本进程自连不通（多为杀软/防火墙拦截 AIAssistant 本进程回环连接；服务仍在监听，Cursor 注入端通常可正常连接）'
                        print(f'[SeamlessServer] {last_bind_err}')
                        if fallback_server is None:
                            fallback_server = server
                            fallback_port = port
                            fallback_thread = thread
                        else:
                            try:
                                server.shutdown()
                            except Exception:
                                pass
        if fallback_server is not None:
            self._server = fallback_server
            self._port = fallback_port
            self._thread = fallback_thread
            print(f'[SeamlessServer] Listening on {self._host}:{fallback_port} (自连校验未通过，已忽略；若无感换号仍不可用，请在杀软/防火墙中放行 AIAssistant)')
            return None
        else:
            details = []
            if occupied_by_us:
                details.append(f'被另一个本助手实例占用: {occupied_by_us}（请在任务管理器结束多余 AIAssistant.exe）')
            if occupied_by_other:
                details.append(f'被其他程序占用: {occupied_by_other}（杀软/调试工具/其他应用）')
            if last_bind_err:
                details.append(f'最后一次绑定错误: {last_bind_err}')
            msg = f'本地服务无法启动，候选端口 {list(_CANDIDATE_PORTS)} 全部不可用。\n' + '\n'.join(details)
            print(f'[SeamlessServer] {msg}')
            return msg
    def stop(self):
        global _usage_refresh_started
        _usage_refresh_stop.set()
        with _usage_refresh_lock:
            _usage_refresh_started = False
        if self._server:
            self._server.shutdown()
            self._server = None
        self._thread = None
        print('[SeamlessServer] Stopped')
_global_server: SeamlessTokenServer | None = None
def start_server() -> Optional[str]:
    """启动全局本地服务。成功返回 None，失败返回错误描述字符串。"""
    global _global_server
    if _global_server is None:
        _global_server = SeamlessTokenServer()
    if _global_server.is_running:
        return None
    else:
        return _global_server.start()
def stop_server():
    if _global_server:
        _global_server.stop()
def is_server_running() -> bool:
    return _global_server is not None and _global_server.is_running