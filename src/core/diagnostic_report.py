# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'core\\diagnostic_report.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""客户端诊断报告生成 — 用于售后客服快速定位用户问题\n\n报告包含：\n  - 客户端版本、平台、Python、时间戳\n  - 当前账号（脱敏）、登录状态\n  - 无感换号状态、监听端口\n  - main.js 补丁状态、Cursor 路径与版本\n  - 机器指纹文件存在性 + 内容指纹 hash（不暴露原值）\n  - 最近 N 条换号触发记录（脱敏后，含触发原因 / 文案片段 / 结果）\n  - 后端连通性、自动换号冷却剩余\n\n⚠️ 所有敏感信息脱敏：\n    邮箱       :  pujingjing1982@outlook.fr  →  pu***82@o***.fr\n    token      :  eyJhbGciO...AbCdEf        →  eyJhbG…AbCdEf\n    machine_id :  长串 hex                   →  hex 首 6 + … + 末 6\n    snippet    :  保留前 160 字符（用于复述触发文案）\n"""
from __future__ import annotations
import hashlib
import json
import os
import platform
import re
import socket
import sys
import time
from typing import Any, Dict, List, Optional
from version import APP_VERSION
def mask_email(email: str) -> str:
    """邮箱脱敏：local 首2末2 中间 ***，domain 首字符 + .*** + TLD\n\n    举例：\n        pujingjing1982@outlook.fr  →  pu***82@o***.fr\n        abc@x.com                  →  abc@x***.com\n        ab@x.com                   →  ab@x***.com\n        a@x.com                    →  a***@x***.com\n    """
    if not email or '@' not in email:
        return '(empty)' if not email else '***'
    else:
        local, _, domain = email.partition('@')
        if len(local) <= 2:
            local_m = (local or '?') + '***'
        else:
            if len(local) <= 4:
                local_m = local[0] + '***' + local[(-1)]
            else:
                local_m = local[:2] + '***' + local[(-2):]
        if '.' in domain:
            first, _, rest = domain.partition('.')
            tld = rest.split('.')[(-1)] if rest else ''
            domain_m = (first[:1] or '?') + '***' + ('.' + tld if tld else '')
        else:
            domain_m = (domain[:1] or '?') + '***'
        return f'{local_m}@{domain_m}'
def mask_token(token: str, keep: int=6) -> str:
    if not token:
        return '(empty)'
    else:
        if len(token) <= keep * 2 + 1:
            return '***'
        else:
            return f'{token[:keep]}…{token[-keep:]}'
def mask_long_hex(s: str, keep: int=6) -> str:
    return mask_token(s, keep=keep)
_EMAIL_RE = re.compile('[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}')
def mask_text(text: str) -> str:
    """对任意文本里嵌入的邮箱做脱敏（如 audit log 的 snippet/url）"""
    if not text:
        return ''
    else:
        return _EMAIL_RE.sub(lambda m: mask_email(m.group(0)), text)
def _file_fingerprint(path: str) -> Dict[str, Any]:
    """返回 {exists, size, sha256_short}（只取 hash 前 12 位）"""
    try:
        if not os.path.exists(path):
            return {'exists': False}
        else:
            size = os.path.getsize(path)
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    h.update(chunk)
            return {'exists': True, 'size': size, 'sha256_short': h.hexdigest()[:12]}
    except Exception as e:
        return {'exists': '?', 'error': str(e)}
def _cursor_storage_dir() -> str:
    if sys.platform == 'win32':
        return os.path.join(os.environ.get('APPDATA', ''), 'Cursor')
    else:
        if sys.platform == 'darwin':
            return os.path.expanduser('~/Library/Application Support/Cursor')
        else:
            return os.path.expanduser('~/.config/Cursor')
_CLEAN_MID_RE = re.compile('^[0-9a-f]{64}$')
def _check_telemetry_health(storage_json_path: str) -> Dict[str, Any]:
    """校验 storage.json 里的 telemetry 字段是否符合预期格式。\n\n    返回脱敏摘要 + 健康标记。重点是 telemetry.machineId 必须是 64 位小写 hex\n    （SHA256 形态），不符合即认为被外部工具污染（如 cursor-auto-icloud / ccs\n    把 hex(authId) 当 machineId 写进来）。\n    """
    out = {'healthy': False, 'fields': {}, 'issue': ''}
    if not os.path.exists(storage_json_path):
        out['issue'] = 'storage.json 不存在'
        return out
    else:
        try:
            with open(storage_json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            out['issue'] = f'storage.json 读取失败: {type(e).__name__}'
            return out
        mid = data.get('telemetry.machineId') or ''
        mac = data.get('telemetry.macMachineId') or ''
        dev = data.get('telemetry.devDeviceId') or ''
        sqm = data.get('telemetry.sqmId') or ''
        out['fields'] = {'machineId': mask_long_hex(mid) if mid else '(empty)', 'macMachineId': mask_long_hex(mac) if mac else '(empty)', 'devDeviceId': dev[:8] + '…' + dev[(-4):] if len(dev) > 12 else dev or '(empty)', 'sqmId': sqm if len(sqm) <= 40 else mask_long_hex(sqm)}
        issues = []
        if not _CLEAN_MID_RE.match(mid):
            if mid.startswith('61757468307c757365725f') or 'auth0|user_' in mid:
                issues.append('machineId 含 \'auth0|user_\' 污染（外部工具写入）')
            else:
                issues.append(f'machineId 格式异常 (长度 {len(mid)})')
        if mac and len(mac)!= 128:
                issues.append(f'macMachineId 格式异常 (长度 {len(mac)}，期望 128)')
        out['healthy'] = not issues
        out['issue'] = '; '.join(issues)
        return out
def _collect_machine_fingerprint_files() -> Dict[str, Any]:
    """收集 Cursor 机器指纹相关文件的存在/hash + 内容健康度 —— 不暴露原值"""
    root = _cursor_storage_dir()
    machine_id_path = os.path.join(root, 'machineId')
    storage_json_path = os.path.join(root, 'User', 'globalStorage', 'storage.json')
    state_vscdb_path = os.path.join(root, 'User', 'globalStorage', 'state.vscdb')
    return {'storage_root': root, 'machineId': _file_fingerprint(machine_id_path), 'storage.json': _file_fingerprint(storage_json_path), 'state.vscdb': _file_fingerprint(state_vscdb_path), 'telemetry_health': _check_telemetry_health(storage_json_path)}
def _collect_system_machine_guid() -> Dict[str, Any]:
    """读取 Windows 系统级 MachineGuid（HKLM）—— 治本 too-many 的核心。\n\n    macOS / Linux 平台返回 unsupported。\n    """
    if sys.platform!= 'win32':
        return {'supported': False}
    else:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\Microsoft\\Cryptography', 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                mg, _ = winreg.QueryValueEx(k, 'MachineGuid')
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\Microsoft\\SQMClient', 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                    sqm, _ = winreg.QueryValueEx(k, 'MachineId')
            except OSError:
                sqm = ''
            return {'supported': True, 'machine_guid': mg[:8] + '…' + mg[(-4):] if mg else '', 'sqm_id': sqm[:10] + '…' + sqm[(-4):] if sqm else ''}
        except Exception as e:
            return {'supported': True, 'error': f'{type(e).__name__}: {e}'}
def _collect_patch_status() -> Dict[str, Any]:
    try:
        from core import cursor_patch
        s = cursor_patch.collect_status()
        inst = s.install
        return {'found': s.found, 'patched': s.patched, 'version_ok': s.version_ok, 'writable': s.writable, 'backup_exists': s.backup_exists, 'needs_patch': s.needs_patch, 'detail': s.detail, 'cursor_version': inst.version if inst else None, 'cursor_main_path': inst.main_path if inst else None}
    except Exception as e:
        return {'error': str(e)}
def _collect_seamless_state() -> Dict[str, Any]:
    try:
        from core import seamless_server
        st = seamless_server.read_state()
        cfg = st.get('config') or {}
        return {'enabled': bool(cfg.get('enabled')), 'email': mask_email(st.get('email') or ''), 'access_token': mask_token(st.get('accessToken') or ''), 'refresh_token': mask_token(st.get('refreshToken') or ''), 'is_new': bool(st.get('is_new')), 'state_file_exists': os.path.exists(seamless_server.STATE_FILE)}
    except Exception as e:
        return {'error': str(e)}
def _collect_seamless_runtime() -> Dict[str, Any]:
    # irreducible cflow, using cdg fallback
    """探测本地 14520~14524 哪个端口在监听 + ping 结果"""
    # ***<module>._collect_seamless_runtime: Failure: Compilation Error
    out = {'listening_port': None, 'ping_ok': False}
    for port in [14520, 14521, 14522, 14523, 14524]:
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.3):
                pass
            out['listening_port'] = port
            try:
                import urllib.request
                req = urllib.request.Request(f'http://127.0.0.1:{port}/api/ping')
                with urllib.request.urlopen(req, timeout=1.0) as resp:
                    body = json.loads(resp.read().decode('utf-8') or '{}')
                    if body.get('service') == 'wuxian-assistant':
                        out['ping_ok'] = True
            except Exception:
                pass
            break
        except OSError:
            continue
    return out
def _collect_audit_log(limit: int=15) -> List[Dict[str, Any]]:
    """读取 ~/.wuxian-assistant/auto_switch_audit.jsonl 最后 N 条，全部脱敏"""
    path = os.path.join(os.path.expanduser('~'), '.wuxian-assistant', 'auto_switch_audit.jsonl')
    if not os.path.exists(path):
        return []
    else:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
        except Exception:
            return []
        tail = lines[-limit:] if len(lines) > limit else lines
        out = []
        for line in tail:
            line = line.strip()
            if not line:
                continue
            else:
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                masked = {'ts': ev.get('ts'), 'reason': ev.get('reason'), 'result': ev.get('result')}
                if ev.get('status') is not None:
                    masked['status'] = ev.get('status')
                if ev.get('url'):
                    masked['url'] = mask_text(str(ev.get('url')))[:120]
                if ev.get('email'):
                    masked['email'] = mask_email(str(ev.get('email')))
                if ev.get('snippet'):
                    snippet = mask_text(str(ev.get('snippet')))
                    masked['snippet'] = snippet[:160]
                if ev.get('message'):
                    masked['message'] = mask_text(str(ev.get('message')))[:200]
                if ev.get('force_reused'):
                    masked['force_reused'] = True
                if ev.get('remaining') is not None:
                    masked['remaining'] = ev.get('remaining')
                out.append(masked)
        return out
def _audit_summary(events: List[Dict[str, Any]]) -> Dict[str, int]:
    """对最近事件做计数汇总，便于一眼看趋势"""
    by_result = {}
    for ev in events:
        r = ev.get('result') or 'unknown'
        by_result[r] = by_result.get(r, 0) + 1
    return by_result
def _collect_backend_health(api_client) -> Dict[str, Any]:
    out = {'reachable': False}
    if api_client is None:
        out['error'] = 'no_api_client'
        return out
    else:
        try:
            r = api_client.init_device(timeout=4)
            out['reachable'] = bool(r.get('success') or r.get('data') is not None)
            d = r.get('data') or {}
            out['activated'] = bool(d.get('activated'))
            out['banned'] = bool(d.get('banned'))
            if d.get('expireTime'):
                out['expire_time'] = str(d.get('expireTime'))
        except Exception as e:
            out['error'] = type(e).__name__
        return out
def generate_report(api_client=None, extra_ui_state: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
    """返回结构化诊断报告（字典）"""
    machine = platform.machine() or ''
    is_apple_silicon = sys.platform == 'darwin' and machine in ['arm64', 'aarch64']
    return {'meta': {'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'app_version': APP_VERSION, 'platform': sys.platform, 'arch': machine, 'apple_silicon': is_apple_silicon, 'python': sys.version.split()[0], 'os_release': platform.platform()}, 'seamless_state': _collect_seamless_state(), 'seamless_runtime': _collect_seamless_runtime(), 'patch': _collect_patch_status(), 'fingerprint_files': _collect_machine_fingerprint_files(), 'system_machine_guid': _collect_system_machine_guid(), 'backend': _collect_backend_health(api_client), 'ui_state': extra_ui_state or {}, 'audit': {'summary': _audit_summary(_collect_audit_log(limit=50)), 'recent': _collect_audit_log(limit=15)}}
def format_report_markdown(report: Dict[str, Any]) -> str:
    """把字典报告格式化成易复制的纯文本（Markdown 风格，但兼容文本粘贴）"""
    meta = report.get('meta', {})
    s = report.get('seamless_state', {})
    sr = report.get('seamless_runtime', {})
    p = report.get('patch', {})
    f = report.get('fingerprint_files', {})
    b = report.get('backend', {})
    ui = report.get('ui_state', {})
    audit = report.get('audit', {})
    def fmt_kv(d: Dict[str, Any], indent: str='  ') -> str:
        out = []
        for k, v in d.items():
            if isinstance(v, dict):
                out.append(f'{indent}{k}:')
                out.append(fmt_kv(v, indent + '  '))
            else:
                out.append(f'{indent}{k}: {v}')
        return '\n'.join(out)
    lines = []
    lines.append('==== 客户端诊断报告 ====')
    lines.append(f"时间: {meta.get('ts')}")
    lines.append(f"版本: v{meta.get('app_version')} | 平台: {meta.get('platform')} ({meta.get('arch')}) | Python: {meta.get('python')}")
    if meta.get('apple_silicon'):
        lines.append('⚠️ Apple Silicon (M 系列芯片) — 设备 UUID 软件无法修改')
    lines.append(f"OS: {meta.get('os_release')}")
    lines.append('\n[无感换号状态]')
    lines.append(fmt_kv(s))
    lines.append('\n[运行时端口]')
    lines.append(fmt_kv(sr))
    lines.append('\n[main.js 补丁]')
    lines.append(fmt_kv(p))
    lines.append('\n[指纹文件指纹]')
    lines.append(fmt_kv(f))
    sm = report.get('system_machine_guid', {})
    if sm:
        lines.append('\n[系统级 MachineGuid (HKLM)]')
        lines.append(fmt_kv(sm))
    lines.append('\n[后端连通性]')
    lines.append(fmt_kv(b))
    if ui:
        lines.append('\n[UI 状态]')
        lines.append(fmt_kv(ui))
    lines.append('\n[换号事件汇总（最近 50 条）]')
    lines.append(fmt_kv(audit.get('summary', {}) or {'(no events)': ''}))
    recent = audit.get('recent', []) or []
    lines.append(f'\n[最近 {len(recent)} 条换号事件（脱敏）]')
    if not recent:
        lines.append('  (无)')
    else:
        for i, ev in enumerate(recent, 1):
            head = f"  {i:>2}. [{ev.get('ts')}] {ev.get('reason')} → {ev.get('result')}"
            extras = []
            for k in ['status', 'email', 'url', 'remaining', 'force_reused', 'snippet', 'message']:
                if ev.get(k) not in (None, '', False):
                    extras.append(f'{k}={ev.get(k)}')
            if extras:
                head += '  ' + ' | '.join(extras)
            lines.append(head)
    lines.append('\n==== 报告结束 ====')
    return '\n'.join(lines)
def generate_report_text(api_client=None, extra_ui_state: Optional[Dict[str, Any]]=None) -> str:
    """便捷入口：直接拿到可复制的文本报告"""
    return format_report_markdown(generate_report(api_client, extra_ui_state))