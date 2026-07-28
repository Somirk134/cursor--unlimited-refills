# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'core\\cursor_patch.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

# ***<module>: Failure: Compilation Error
"""Cursor 主程序 main.js 指纹补丁 — 加强版（动态读 storage.json）。\n\n================================================================================\n背景\n================================================================================\nCursor 在启动时调用 ``getMachineId()`` / ``getMacMachineId()`` 算出真硬件 UUID 的\nsha256，**整个生命周期常驻主进程内存**。仅改 ``storage.json`` / ``state.vscdb``\n对正在运行的 Cursor 无效；服务端看到的 ``x-machine-id`` 永远是真硬件指纹，\n导致 \"Too Many Free Trial Accounts on This Machine\" 频繁触发。\n\n================================================================================\n本模块做了什么\n================================================================================\n重写 ``out/main.js`` 里 ``getMachineId`` / ``getMacMachineId`` 两个函数体，\n把 \"启动时一次性算硬件 UUID\" 改成 \"**每次调用现读 storage.json**\"，带 1 秒内存\n缓存（避免高频请求频繁 I/O）。\n\n这样：\n    1. 客户端无感换号时写入新 telemetry → 写 storage.json\n    2. Cursor 主进程下一次发 HTTP 请求 → 调 getMachineId → 现读新值\n    3. 服务端看到设备指纹跟着变 ← **不需要重启 Cursor**\n\n相比 cursor-auto-free 的静态 patch（直接读启动时缓存的 _telemetryService.machineId），\n此方案让 \"无感换号\" 也能真正绕过 too many。\n\n================================================================================\n兼容性 / 路径\n================================================================================\n* Windows: ``%LOCALAPPDATA%\\Programs\\cursor\\resources\\app``（每用户安装，无需 UAC）\n* macOS:   ``/Applications/Cursor.app/Contents/Resources/app``（需 sudo 才能写）\n* Linux:   ``/opt/Cursor/resources/app`` / ``/usr/share/cursor/resources/app``（需 sudo）\n\n* 用 ``require(\'electron\').app.getPath(\'userData\')`` 取 Cursor 数据目录，无需硬编码平台\n* 失败时回退到 ``this._telemetryService.machineId``，与原行为兼容\n* 自动备份到 ``main.js.bak``，支持还原\n* 仅支持 Cursor >= 0.45.0\n* 老版本客户端打过的 static patch 会被自动识别并升级到新版动态 patch\n"""
from __future__ import annotations
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
log = logging.getLogger(__name__)
MIN_VERSION = (0, 45, 0)
_OLD_DYN_MID_V1 = 'async getMachineId(){try{if(!global.__cs_mid||Date.now()-global.__cs_mid_ts>1000){const fs=require(\'fs\'),p=require(\'path\');const _ud=require(\'electron\').app.getPath(\'userData\');const _d=JSON.parse(fs.readFileSync(p.join(_ud,\'User\',\'globalStorage\',\'storage.json\'),\'utf8\'));global.__cs_mid=_d[\'telemetry.machineId\'];global.__cs_macmid=_d[\'telemetry.macMachineId\'];global.__cs_mid_ts=Date.now();}return global.__cs_mid;}catch(e){try{return this._telemetryService.machineId;}catch(_){return \'\';}}}'
_OLD_DYN_MAC_V1 = 'async getMacMachineId(){try{if(!global.__cs_macmid||Date.now()-global.__cs_mid_ts>1000){const fs=require(\'fs\'),p=require(\'path\');const _ud=require(\'electron\').app.getPath(\'userData\');const _d=JSON.parse(fs.readFileSync(p.join(_ud,\'User\',\'globalStorage\',\'storage.json\'),\'utf8\'));global.__cs_mid=_d[\'telemetry.machineId\'];global.__cs_macmid=_d[\'telemetry.macMachineId\'];global.__cs_mid_ts=Date.now();}return global.__cs_macmid;}catch(e){try{return this._telemetryService.macMachineId;}catch(_){return \'\';}}}'
_OVERRIDE_MARKER = 'wx_mid.json'
_NEW_GET_MACHINE_ID_JS = 'async getMachineId(){try{if(!global.__cs_mid||Date.now()-global.__cs_mid_ts>1000){const fs=require(\'fs\'),p=require(\'path\');const _ud=require(\'electron\').app.getPath(\'userData\');let _m,_mac;try{const _o=JSON.parse(fs.readFileSync(p.join(_ud,\'wx_mid.json\'),\'utf8\'));_m=_o.machineId;_mac=_o.macMachineId;}catch(_){}if(!_m){const _d=JSON.parse(fs.readFileSync(p.join(_ud,\'User\',\'globalStorage\',\'storage.json\'),\'utf8\'));_m=_d[\'telemetry.machineId\'];_mac=_d[\'telemetry.macMachineId\'];}global.__cs_mid=_m;global.__cs_macmid=_mac;global.__cs_mid_ts=Date.now();}return global.__cs_mid;}catch(e){try{return this._telemetryService.machineId;}catch(_){return \'\';}}}'
_NEW_GET_MAC_MACHINE_ID_JS = 'async getMacMachineId(){try{if(!global.__cs_macmid||Date.now()-global.__cs_mid_ts>1000){const fs=require(\'fs\'),p=require(\'path\');const _ud=require(\'electron\').app.getPath(\'userData\');let _m,_mac;try{const _o=JSON.parse(fs.readFileSync(p.join(_ud,\'wx_mid.json\'),\'utf8\'));_m=_o.machineId;_mac=_o.macMachineId;}catch(_){}if(!_mac){const _d=JSON.parse(fs.readFileSync(p.join(_ud,\'User\',\'globalStorage\',\'storage.json\'),\'utf8\'));_m=_d[\'telemetry.machineId\'];_mac=_d[\'telemetry.macMachineId\'];}global.__cs_mid=_m;global.__cs_macmid=_mac;global.__cs_mid_ts=Date.now();}return global.__cs_macmid;}catch(e){try{return this._telemetryService.macMachineId;}catch(_){return \'\';}}}'
_PATTERNS: Tuple[Tuple[str, str], ...] = (('async getMachineId\\(\\)\\{return [^?]+\\?\\?[^}]+\\}', _NEW_GET_MACHINE_ID_JS), ('async getMacMachineId\\(\\)\\{return [^?]+\\?\\?[^}]+\\}', _NEW_GET_MAC_MACHINE_ID_JS))
_LEGACY_UPGRADE_PATTERNS: Tuple[Tuple[str, str], ...] = (('async getMachineId\\(\\)\\{return [^?{}]+\\}', _NEW_GET_MACHINE_ID_JS), ('async getMacMachineId\\(\\)\\{return [^?{}]+\\}', _NEW_GET_MAC_MACHINE_ID_JS))
_PATCHED_MARKER_DYNAMIC = 'global.__cs_mid'
_PATCHED_HEADER_MID = 'async getMachineId(){try{'
_PATCHED_HEADER_MAC = 'async getMacMachineId(){try{'
@dataclass
class CursorInstall:
    # ***<module>.CursorInstall: Failure: Different bytecode
    """已检测到的 Cursor 安装信息。"""
    base_dir: str
    pkg_path: str
    main_path: str
    version: Optional[str] = None
    candidate_paths_tried: List[str] = field(default_factory=list)
    @property
    def backup_path(self) -> str:
        return self.main_path + '.bak'
def _candidate_bases() -> List[str]:
    """按平台返回所有可能的 Cursor 安装路径（resources/app 目录）。"""
    if sys.platform == 'win32':
        return _win_candidate_bases()
    else:
        if sys.platform == 'darwin':
            return ['/Applications/Cursor.app/Contents/Resources/app', os.path.expanduser('~/Applications/Cursor.app/Contents/Resources/app')]
        else:
            return ['/opt/Cursor/resources/app', '/opt/cursor/resources/app', '/usr/share/cursor/resources/app', os.path.expanduser('~/.local/share/cursor/resources/app')]
_WIN_DYNAMIC_BASES_CACHE: List[str] = []
_WIN_DYNAMIC_BASES_TS: float = 0.0
_WIN_DYNAMIC_BASES_TTL = 30.0
def _win_candidate_bases() -> List[str]:
    bases = []
    local = os.environ.get('LOCALAPPDATA', '')
    if local:
        bases.append(os.path.join(local, 'Programs', 'cursor', 'resources', 'app'))
        bases.append(os.path.join(local, 'Programs', 'Cursor', 'resources', 'app'))
    for prog in [os.environ.get('ProgramFiles', 'C:\\Program Files'), os.environ.get('ProgramFiles(x86)', 'C:\\Program Files (x86)')]:
        if prog:
            bases.append(os.path.join(prog, 'cursor', 'resources', 'app'))
            bases.append(os.path.join(prog, 'Cursor', 'resources', 'app'))
    bases.extend(_win_dynamic_bases_cached())
    bases.extend(_win_bases_scan_drives())
    seen = set()
    out = []
    for b in bases:
        nb = os.path.normpath(b)
        key = nb.lower()
        if key in seen:
            continue
        else:
            seen.add(key)
            out.append(nb)
    return out
def _win_dynamic_bases_cached() -> List[str]:
    """B + C 的合并结果加上 30s 缓存。失败的子方法各自吞异常。"""
    global _WIN_DYNAMIC_BASES_TS
    global _WIN_DYNAMIC_BASES_CACHE
    # ***<module>._win_dynamic_bases_cached: Failure detected at line number 52 and instruction offset 2: Different bytecode
    now = time.monotonic()
    if _WIN_DYNAMIC_BASES_CACHE and now - _WIN_DYNAMIC_BASES_TS < _WIN_DYNAMIC_BASES_TTL:
        return _WIN_DYNAMIC_BASES_CACHE
    else:
        bases = []
        try:
            bases.extend(_win_bases_from_registry())
        except Exception as e:
            log.debug('注册表读 Cursor 安装路径失败: %s', e)
        try:
            bases.extend(_win_bases_from_running_cursor())
        except Exception as e:
            log.debug('PowerShell 探测 Cursor 进程失败: %s', e)
        _WIN_DYNAMIC_BASES_CACHE = bases
        _WIN_DYNAMIC_BASES_TS = now
        return bases
def _win_bases_from_registry() -> List[str]:
    # irreducible cflow, using cdg fallback
    """从 Windows Uninstall 注册表项读 Cursor 安装目录。\n\n    Cursor 用 Squirrel 安装器，会在以下位置之一写入卸载信息：\n        - HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\<id>\n        - HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\<id>\n        - HKLM\\Software\\WOW6432Node\\...\\Uninstall\\<id>\n\n    我们枚举所有子键，DisplayName 含 \"Cursor\" 的就读 InstallLocation 或 DisplayIcon\n    （后者格式 \"D:\\Apps\\cursor\\Cursor.exe,0\"，取目录），然后推导 resources/app。\n\n    Squirrel 实际把内容放在 ``<install>\\app-<version>\\`` 子目录，所以同时也尝试\n    枚举子目录寻找 resources/app。\n    """
    # ***<module>._win_bases_from_registry: Failure: Compilation Error
    if sys.platform!= 'win32':
        return []
    try:
        import winreg
    except ImportError:
        return []
    bases = []
    roots = [(winreg.HKEY_CURRENT_USER, 'Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall'), (winreg.HKEY_LOCAL_MACHINE, 'Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall'), (winreg.HKEY_LOCAL_MACHINE, 'Software\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall')]
    for hkey, sub in roots:
        try:
            parent = winreg.OpenKey(hkey, sub)
        except OSError:
            continue
        i = 0
        while True:
            try:
                child_name = winreg.EnumKey(parent, i)
            except OSError:
                break
            i += 1
            try:
                ck = winreg.OpenKey(parent, child_name)
            except OSError:
                continue
            try:
                display, _ = winreg.QueryValueEx(ck, 'DisplayName')
                if not isinstance(display, str) or 'cursor' not in display.lower():
                    winreg.CloseKey(ck)
                    continue
            except FileNotFoundError:
                winreg.CloseKey(ck)
                continue
            install_dir = ''
            try:
                v, _ = winreg.QueryValueEx(ck, 'InstallLocation')
                if isinstance(v, str):
                    install_dir = v.strip().strip('\"')
            except FileNotFoundError:
                pass
            if not install_dir:
                try:
                    icon, _ = winreg.QueryValueEx(ck, 'DisplayIcon')
                    if isinstance(icon, str) and icon:
                        icon = icon.split(',', 1)[0].strip().strip('\"')
                        install_dir = os.path.dirname(icon)
                except FileNotFoundError:
                    pass
            if install_dir and os.path.isdir(install_dir):
                cand = os.path.join(install_dir, 'resources', 'app')
                if os.path.isdir(cand):
                    bases.append(cand)
                try:
                    for entry in os.listdir(install_dir):
                        full = os.path.join(install_dir, entry)
                        if not os.path.isdir(full):
                            continue
                        sub2 = os.path.join(full, 'resources', 'app')
                        if os.path.isdir(sub2):
                            bases.append(sub2)
                except OSError:
                    pass
            winreg.CloseKey(ck)
        winreg.CloseKey(parent)
    return bases
def _win_bases_from_running_cursor() -> List[str]:
    """从运行中的 Cursor.exe 进程提取 ExecutablePath，反推 resources/app 路径。\n\n    用户安装到任意盘符 / 路径时，这是最权威的来源——前提是 Cursor 正在运行。\n    优先用 PowerShell（新版 Windows 推荐），失败再回退 wmic（旧版兼容）。\n    """
    if sys.platform!= 'win32':
        return []
    else:
        import subprocess
        CREATE_NO_WINDOW = 134217728
        exe_paths = []
        try:
            ps_cmd = 'Get-CimInstance Win32_Process -Filter \"Name=\'Cursor.exe\'\" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty ExecutablePath | Sort-Object -Unique'
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps_cmd], capture_output=True, text=True, timeout=8, creationflags=CREATE_NO_WINDOW)
            for ln in (r.stdout or '').splitlines():
                p = ln.strip().strip('\"')
                if p and p.lower().endswith('cursor.exe') and os.path.isfile(p):
                            exe_paths.append(p)
        except Exception as e:
            log.debug('PowerShell 拉 Cursor 进程列表失败: %s', e)
        if not exe_paths:
            try:
                r = subprocess.run(['wmic', 'process', 'where', 'name=\'Cursor.exe\'', 'get', 'ExecutablePath', '/value'], capture_output=True, text=True, timeout=8, creationflags=CREATE_NO_WINDOW)
                for ln in (r.stdout or '').splitlines():
                    ln = ln.strip()
                    if not ln.lower().startswith('executablepath='):
                        continue
                    else:
                        p = ln.split('=', 1)[1].strip().strip('\"')
                        if p and os.path.isfile(p):
                                exe_paths.append(p)
            except Exception as e:
                log.debug('wmic 拉 Cursor 进程列表失败: %s', e)
        bases = []
        for exe in exe_paths:
            d = os.path.dirname(exe)
            for _ in range(3):
                cand = os.path.join(d, 'resources', 'app')
                if os.path.isdir(cand):
                    bases.append(cand)
                    break
                else:
                    new_d = os.path.dirname(d)
                    if new_d == d or not new_d:
                        break
                    else:
                        d = new_d
        return bases
def _win_bases_scan_drives() -> List[str]:
    """暴力扫描 D-Z 盘的常见 Cursor 子路径。\n\n    只产生候选路径列表，find_install 会用 ``os.path.isfile`` 过滤掉不存在的，\n    单次开销可忽略（约 100 次 isfile 调用）。\n    """
    if sys.platform!= 'win32':
        return []
    else:
        import string
        common_subs = ('cursor\\resources\\app', 'Cursor\\resources\\app', 'Program Files\\cursor\\resources\\app', 'Program Files\\Cursor\\resources\\app', 'Programs\\cursor\\resources\\app', 'Programs\\Cursor\\resources\\app', 'Apps\\cursor\\resources\\app', 'Apps\\Cursor\\resources\\app', '软件\\cursor\\resources\\app', '软件\\Cursor\\resources\\app', 'Tools\\cursor\\resources\\app', 'Tools\\Cursor\\resources\\app')
        bases = []
        for letter in string.ascii_uppercase:
            if letter in ['A', 'B', 'C']:
                continue
            else:
                root = f'{letter}:\\'
                try:
                    if not os.path.isdir(root):
                        continue
                except OSError:
                    continue
                for sub in common_subs:
                    bases.append(os.path.join(root, sub))
        return bases
def find_install() -> Optional[CursorInstall]:
    """扫描所有候选路径，返回第一个包含 main.js + package.json 的安装。"""
    tried = []
    for base in _candidate_bases():
        tried.append(base)
        pkg = os.path.join(base, 'package.json')
        main = os.path.join(base, 'out', 'main.js')
        if os.path.isfile(pkg) and os.path.isfile(main):
            ver = _read_version(pkg)
            return CursorInstall(base, pkg, main, ver, tried)
def _read_version(pkg_path: str) -> Optional[str]:
    # irreducible cflow, using cdg fallback
    # ***<module>._read_version: Failure: Compilation Error
    try:
        with open(pkg_path, 'r', encoding='utf-8') as f:
            return str(json.load(f).get('version') or '') or None
    except Exception as e:
        log.debug('读取 package.json 版本失败: %s', e)
        return None
@dataclass
class PatchStatus:
    # ***<module>.PatchStatus: Failure: Different bytecode
    """补丁状态报告。"""
    found: bool
    install: Optional[CursorInstall]
    version_ok: bool
    patched: bool
    writable: bool
    backup_exists: bool
    needs_patch: bool
    detail: str = ''
def version_ge(ver: str, minimum: Tuple[int, int, int]) -> bool:
    try:
        parts = tuple((int(p) for p in ver.split('.')[:3]))
    except Exception:
        return False
    while len(parts) < 3:
        parts = parts + (0,)
    return parts >= minimum
def _read_main(main_path: str) -> Optional[str]:
    # irreducible cflow, using cdg fallback
    # ***<module>._read_main: Failure: Compilation Error
    try:
        with open(main_path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read()
    except Exception as e:
        log.debug('读 main.js 失败: %s', e)
def is_patched(main_path: str) -> bool:
    """检查 main.js 是否包含 **v2 override 版** patch 的特征签名。\n\n    判定准则：动态 patch 后的函数头是 ``async getMachineId(){try{``，含独有变量名\n    ``global.__cs_mid``，且包含 override 文件名 ``wx_mid.json``。三者同时命中才算\n    \"已 patch（v2 override 版）\"。\n\n    注意：\n      * 老版静态 patch（``async getMachineId(){return r.xxx}``）→ False；\n      * v1 动态 patch（只读 storage.json、无 ``wx_mid.json``）→ 也返回 False，\n        触发 :func:`apply_patch` 走 *升级* 路径，把它替换成 v2 override 版。\n    """
    content = _read_main(main_path)
    if content is None:
        return False
    else:
        return _OVERRIDE_MARKER in content and _PATCHED_MARKER_DYNAMIC in content and (_PATCHED_HEADER_MID in content) and (_PATCHED_HEADER_MAC in content)
def _is_legacy_patched(content: str) -> bool:
    """识别 v2.1.2 以前客户端留下的静态 patch（无 ?? 且无 try）。"""
    # ***<module>._is_legacy_patched: Failure detected at line number 180 and instruction offset 16: Different bytecode
    if _PATCHED_MARKER_DYNAMIC in content:
        return False
    else:
        return bool(re.search('async getMachineId\\(\\)\\{return [^?{}]+\\}', content) and re.search('async getMacMachineId\\(\\)\\{return [^?{}]+\\}', content))
def collect_status() -> PatchStatus:
    """供 UI 调用：一次性返回完整状态报告。"""
    # ***<module>.collect_status: Failure detected at line number 198 and instruction offset 150: Different bytecode
    install = find_install()
    if install is None:
        tried_n = 0
        try:
            tried_n = len(_candidate_bases())
        except Exception:
            pass
        msg = f'未找到 Cursor 安装目录（已尝试 {tried_n} 个候选路径，含注册表/进程探测）。\n请确认已安装 Cursor，或将 Cursor 启动后再点本按钮重试。'
        return PatchStatus(False, None, False, False, False, False, False, msg)
    else:
        version_ok = bool(install.version) and version_ge(install.version, MIN_VERSION)
        if not version_ok:
            detail = f"Cursor 版本 {install.version or '未知'} 过旧，本功能需要 ≥ {'.'.join(map(str, MIN_VERSION))}"
        else:
            detail = ''
        writable = os.access(install.main_path, os.W_OK)
        patched = is_patched(install.main_path)
        backup_exists = os.path.exists(install.backup_path)
        if version_ok and (not patched) and (not writable):
                    detail = 'Cursor 主程序文件不可写，可能需要管理员权限或先关闭 Cursor'
        return PatchStatus(found=True, install=install, version_ok=version_ok, patched=patched, writable=writable, backup_exists=backup_exists, needs_patch=version_ok and (not patched), detail=detail)
def _parse_etime(s: str) -> Optional[int]:
    # irreducible cflow, using cdg fallback
    """解析 ps -o etime 的输出（``[[dd-]hh:]mm:ss``）为秒；与 locale 无关。"""
    # ***<module>._parse_etime: Failure: Compilation Error
    s = (s or '').strip()
    if not s:
        return None
    days = 0
    if '-' in s:
        d, s = s.split('-', 1)
        days = int(d)
    try:
        parts = [int(x) for x in s.split(':')]
        if len(parts) == 3:
            h, m, sec = parts
        elif len(parts) == 2:
            h, m, sec = (0, parts[0], parts[1])
        else:
            return None
        return days * 86400 + h * 3600 + m * 60 + sec
    except (ValueError, TypeError):
        return None
def cursor_process_start_epoch() -> Optional[float]:
    # irreducible cflow, using cdg fallback
    """返回运行中 Cursor 主进程的**最早启动时间**（epoch 秒）；取不到返回 None。\n\n    用于判断运行中的 Cursor 是否早于我们 patch main.js 之前就启动了（启动后\n    才打的补丁，运行进程不会加载 → 必须重启才生效）。\n    """
    # ***<module>.cursor_process_start_epoch: Failure: Compilation Error
    import subprocess
    try:
        if sys.platform == 'win32':
            ps = 'Get-CimInstance Win32_Process -Filter \"Name=\'Cursor.exe\'\" -ErrorAction SilentlyContinue | ForEach-Object { [int][Math]::Floor((Get-Date $_.CreationDate -UFormat %s)) } | Sort-Object | Select-Object -First 1'
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], capture_output=True, text=True, timeout=8, creationflags=134217728)
            for ln in (r.stdout or '').splitlines():
                v = ln.strip()
                if v.lstrip('-').isdigit():
                    return float(v)
            return None
        name = 'Cursor' if sys.platform == 'darwin' else 'cursor'
        r = subprocess.run(['pgrep', '-x', name], capture_output=True, text=True, timeout=5)
        pids = [p for p in (r.stdout or '').split() if p.isdigit()]
        if not pids:
            return None
        now = time.time()
        earliest = None
        for pid in pids:
            rr = subprocess.run(['ps', '-o', 'etime=', '-p', pid], capture_output=True, text=True, timeout=5)
            secs = _parse_etime(rr.stdout or '')
            if secs is None:
                continue
            start = now - secs
            if earliest is None or start < earliest:
                earliest = start
        return earliest
    except Exception as e:
        log.debug('取 Cursor 进程启动时间失败: %s', e)
        return None
def is_running_cursor_stale() -> bool:
    # irreducible cflow, using cdg fallback
    """运行中的 Cursor 是否\"没加载到当前 patch\"（启动早于 patch 文件修改时间）。\n\n    **只有能确定时才返回 True**；任何取不到/异常一律返回 False —— 宁可漏判\n    （继续走热替换，与现状一致），也不误判（避免给本来正常的用户强制重启 Cursor）。\n\n    场景：补丁是在 Cursor 运行中打上 / 自动更新刷回后补打的，但 Cursor 没重启过，\n    运行进程跑的还是旧代码 → 无感热重置写盘了也读不到 → too-many 治不掉，\n    必须重启 Cursor（完整模式）才生效。\n    """
    # ***<module>.is_running_cursor_stale: Failure: Compilation Error
    install = find_install()
    if install is None:
        return False
    if not is_patched(install.main_path):
        return False
    start = cursor_process_start_epoch()
    if start is None:
        return False
    try:
        mtime = os.path.getmtime(install.main_path)
        return mtime > start + 5
    except OSError:
        return False
    except Exception as e:
        log.debug('判定运行中 Cursor 是否陈旧失败: %s', e)
        return False
def is_cursor_running() -> bool:
    """轻量检测 Cursor **桌面端主进程** 是否在运行（不依赖 psutil）。\n\n    精确性要求：\n        * 必须排除 ``cursor-server``（VSCode Remote 的 Cursor 服务，常驻很多用户机器）\n        * 必须排除任何命令行恰好含 \"cursor\" 字眼的进程\n          （psql cursor / grep cursor / shell 别名 / 我们自己的 python 解释器 等）\n        * 误判为 \"正在运行\" 会让 cursor_page 错误地走\"快速重置模式\"——写盘后\n          以为主进程会自动加载新指纹，实际 Cursor 根本不在跑 → 用户看到 \"1 秒生效\"\n          但其实下次启动才生效（P0-2）。\n    """
    try:
        if sys.platform == 'win32':
            import subprocess
            r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq Cursor.exe', '/NH', '/FO', 'CSV'], capture_output=True, text=True, timeout=5, creationflags=134217728)
            return 'Cursor.exe' in (r.stdout or '')
        else:
            if sys.platform == 'darwin':
                import subprocess
                r = subprocess.run(['pgrep', '-x', 'Cursor'], capture_output=True, text=True, timeout=5)
                return bool((r.stdout or '').strip())
            else:
                return _linux_cursor_running()
    except Exception as e:
        log.debug('检测 Cursor 进程失败: %s', e)
        return False
def _linux_cursor_running() -> bool:
    # irreducible cflow, using cdg fallback
    """Linux 上的精确探测：综合三种方式，任一命中即认为 Cursor 桌面端在跑。\n\n    A. 可执行名精确匹配 ``cursor`` / ``Cursor``（覆盖大多数发行版的二进制名）\n    B. 命令行路径包含 ``/cursor/cursor`` 或 ``.appimage`` 之类的真实安装路径\n    C. 排除掉所有以 ``cursor-server`` / ``cursor-shell`` 开头的辅助进程\n\n    实现策略：先用 ``pgrep -af`` 列出 *所有* 候选 PID + cmdline，\n    然后用 Python 侧的白名单/黑名单过滤，避免把 grep cursor / vscode-server 之类误判。\n    """
    # ***<module>._linux_cursor_running: Failure: Compilation Error
    import subprocess
    try:
        r = subprocess.run(['pgrep', '-af', '[cC]ursor'], capture_output=True, text=True, timeout=5)
    except FileNotFoundError:
        try:
            r = subprocess.run(['ps', '-eo', 'pid,cmd'], capture_output=True, text=True, timeout=5)
        except Exception:
            return False
    except Exception:
        return False
    lines = (r.stdout or '').splitlines()
    for line in lines:
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        cmd = parts[1]
        cmd_lower = cmd.lower()
        if any((s in cmd_lower for s in ['cursor-server', 'cursor-shell', 'cursor.sh ', '/.cursor-server/', 'vscode-server', 'code-server'])):
            continue
        if 'python' in cmd_lower and ('cursor_patch' in cmd_lower or 'cursor_page' in cmd_lower):
            continue
        if cmd_lower.startswith(('pgrep ', 'grep ', 'ps ', '/bin/grep', '/usr/bin/grep')):
            continue
        argv0 = cmd.split()[0]
        argv0_lower = argv0.lower()
        if '/cursor/' in argv0_lower or '/cursor.app/' in argv0_lower:
            return True
        if argv0_lower.endswith('.appimage') and 'cursor' in argv0_lower:
            return True
        basename = argv0.rsplit('/', 1)[(-1)]
        if basename in ['cursor', 'Cursor']:
            return True
    return False
def kill_cursor() -> bool:
    """尝试强制退出所有 Cursor 进程；返回是否成功（已无进程）。"""
    # ***<module>.kill_cursor: Failure detected at line number 249 and instruction offset 188: Different bytecode
    try:
        if sys.platform == 'win32':
            import subprocess
            subprocess.run(['taskkill', '/F', '/IM', 'Cursor.exe', '/T'], capture_output=True, timeout=10, creationflags=134217728)
        else:
            if sys.platform == 'darwin':
                import subprocess
                subprocess.run(['pkill', '-x', 'Cursor'], capture_output=True, timeout=10)
            else:
                import subprocess
                subprocess.run(['pkill', '-f', 'cursor'], capture_output=True, timeout=10)
    except Exception as e:
        log.warning('kill Cursor 失败: %s', e)
        return False
    for _ in range(10):
        if not is_cursor_running():
            return True
        else:
            time.sleep(0.4)
    return not is_cursor_running()
def backup(install: CursorInstall) -> bool:
    """把 main.js 备份到 main.js.bak（若已存在则保留旧备份不覆盖）。"""
    # ***<module>.backup: Failure detected at line number 255 and instruction offset 16: Different bytecode
    try:
        if not os.path.exists(install.backup_path):
            shutil.copy2(install.main_path, install.backup_path)
            log.info('已备份 main.js -> %s', install.backup_path)
    except Exception as e:
        log.error('备份失败: %s', e)
        return False
    else:
        return True
def apply_patch(install: CursorInstall) -> Tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    """应用 patch；返回 (success, message)。\n\n    流程（按优先级尝试三条路径）：\n        路径 A：当前已是 *新版动态* patched → 直接返回成功\n        路径 B：原版 ``... ?? fakeId`` 形态 → 用 :data:`_PATTERNS` 替换为动态版\n        路径 C：老版 *静态* patched（无 ??）→ 用 :data:`_LEGACY_UPGRADE_PATTERNS` 升级为动态版\n\n    无论 B 还是 C 命中，都会备份原文件（若 .bak 已存在则保留），写临时文件后原子替换，\n    并尽量保留原 main.js 的权限位。\n\n    生效说明：动态版 patch 后 Cursor 主进程 ``getMachineId`` 每次现读 ``storage.json``，\n    所以 *首次安装 patch* 仍需重启 Cursor（让主进程加载我们注入的新函数体）；\n    但**之后的所有无感换号都无需再重启**，写完 storage.json 1 秒内主进程即可读到新指纹。\n    """
    # ***<module>.apply_patch: Failure: Compilation Error
    content = _read_main(install.main_path)
    if content is None:
        return (False, '读取 main.js 失败')
    else:
        if is_patched(install.main_path):
            return (True, '已是最新版 patch（override 文件版），无需重复修复')
        else:
            base = content
            if os.path.exists(install.backup_path):
                bak = _read_main(install.backup_path)
                if bak and _PATCHED_MARKER_DYNAMIC not in bak and (_OVERRIDE_MARKER not in bak):
                            base = bak
            legacy = _is_legacy_patched(base)
            patterns = _LEGACY_UPGRADE_PATTERNS if legacy else _PATTERNS
            if base is not content:
                mode_desc = '从原始备份重打 v2 override patch'
            else:
                if legacy:
                    mode_desc = '升级老版静态 patch 到 v2'
                else:
                    mode_desc = '首次 patch（v2 override）'
            new_content = base
            matched_any = False
            for pat, repl in patterns:
                new_content, n = re.subn(pat, lambda _m, r=repl: r, new_content)
                if n > 0:
                    matched_any = True
            if not matched_any and (_OLD_DYN_MID_V1 in base or _OLD_DYN_MAC_V1 in base):
                    new_content = base.replace(_OLD_DYN_MID_V1, _NEW_GET_MACHINE_ID_JS)
                    new_content = new_content.replace(_OLD_DYN_MAC_V1, _NEW_GET_MAC_MACHINE_ID_JS)
                    matched_any = new_content!= base
                    mode_desc = '升级 v1 动态 patch 到 v2 override'
            if not matched_any:
                return (False, '未匹配到 getMachineId/getMacMachineId 函数，Cursor 版本可能不兼容')
            else:
                if not backup(install):
                    if sys.platform == 'darwin':
                        return _apply_patch_macos_sudo(install, new_content)
                    else:
                        return (False, '备份原文件失败，已中止')
    try:
        original_mode = os.stat(install.main_path).st_mode
        tmp_dir = os.path.dirname(install.main_path) or tempfile.gettempdir()
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', delete=False, dir=tmp_dir, suffix='.js.tmp') as tmp:
            tmp.write(new_content)
            tmp_path = tmp.name
        os.replace(tmp_path, install.main_path)
        try:
            os.chmod(install.main_path, original_mode)
        except Exception as e:
            log.debug('恢复文件权限失败（已忽略）: %s', e)
        log.info('apply_patch 成功（%s）', mode_desc)
        codesign_msg = _macos_resign(install) if sys.platform == 'darwin' else ''
        ok_msg = '修复成功，请重启 Cursor 使新指纹注入逻辑生效；之后的无感换号无需再重启'
        if codesign_msg:
            ok_msg += '\n' + codesign_msg
        return (True, ok_msg)
    except PermissionError as e:
        if sys.platform == 'darwin':
            return _apply_patch_macos_sudo(install, new_content)
        return (False, '写入 main.js 时权限不足。请先完全退出 Cursor' + ('（Linux 上可能还需要管理员权限）' if sys.platform!= 'win32' else '') + f'后重试。\n详细错误：{e}')
    except Exception as e:
        return (False, f'写入 main.js 失败：{e}')
def _macos_locate_app_root(install: CursorInstall) -> str:
    """从 ``install.base_dir`` 向上找到 .app 根目录；找不到返回空串。"""
    app_root = install.base_dir
    while app_root and (not app_root.endswith('.app')):
            nd = os.path.dirname(app_root)
            if nd == app_root:
                return ''
            app_root = nd
    return app_root if app_root and os.path.isdir(app_root) else ''
APP_MGMT_BLOCKED_PREFIX = '[APP_MGMT_BLOCKED]'
def _macos_app_management_probe(app_root: str) -> Tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    """探测对 ``/Applications/*.app`` 的写权限是否被 App Management TCC 拦截。\n\n    macOS 14 (Sonoma) 起，对 ``/Applications/*.app`` 内的写操作做了**内核级 TCC 拦截**。\n    即便 .app 在 POSIX 层是当前用户拥有且 0755，App Management 仍会拒绝来自\n    未授权 App 的写请求；更关键的是 ``osascript with administrator privileges``\n    弹出的 root 子 shell 也**没有豁免**——TCC bookkeeping 仍按调用方 .app 归属，\n    所以 osascript 走到 ``cp`` 步会原样吃到 EPERM。\n\n    因此修补 / 还原 main.js 前应该先做这个探测：\n      * granted=True  → 可走 osascript（提权后能落盘）\n      * granted=False → 直接走友好引导文案，**不再弹密码框**\n\n    实现方式：在 ``<app>/Contents/`` 下尝试原子创建一个临时文件后立刻删除。\n        - 成功 → App Management 不拦截（或 macOS 版本无此机制）\n        - PermissionError / OSError(EPERM) → 被 App Management 拦截\n        - 其他异常 → 容错返回 granted=True，让原路径继续走（不阻断主流程）\n\n    选 ``Contents/`` 作为探测点的原因：\n      * 一定存在（每个 .app 都有）\n      * 在那里写一个隐藏小文件无副作用（同步删除）\n      * 写不进去说明整个 bundle 在 App Management 监管下，main.js 也必然写不进\n    """
    # ***<module>._macos_app_management_probe: Failure: Compilation Error
    if not app_root:
        return (True, '')
    probe_dir = os.path.join(app_root, 'Contents')
    if not os.path.isdir(probe_dir):
        return (True, '')
    probe_path = os.path.join(probe_dir, f'.wx-app-mgmt-probe.{os.getpid()}.tmp')
    try:
        fd = os.open(probe_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 384)
        os.close(fd)
        try:
            os.remove(probe_path)
        except OSError:
            log.debug('App Management 探测文件删除失败（已忽略）')
        return (True, '')
    except PermissionError as e:
        return (False, f"Operation not permitted（{e.strerror or 'EPERM'}）")
    except FileExistsError:
        return (True, '')
    except OSError as e:
        if e.errno == 30:
            return (False, '目标位于只读文件系统（EROFS）')
        if e.errno == 1:
            return (False, f'Operation not permitted（EPERM #{e.errno}）')
        return (True, f'探测异常已忽略：{e}')
    except Exception as e:
        log.debug('App Management 探测异常已忽略: %s', e)
        return (True, '')
def _macos_app_mgmt_blocked_msg(reason: str, action: str='修补') -> str:
    """构造带 :data:`APP_MGMT_BLOCKED_PREFIX` 前缀的友好提示文案。\n\n    UI 侧拿到这个前缀会切换成富弹窗：标题/正文/「打开系统设置」按钮分别从下面提取。\n    格式（用 ``\\n--\\n`` 分段，因为 QMessageBox 的 setText/setInformativeText 各占一段）：\n\n        [APP_MGMT_BLOCKED]\n        <主标题正文>\n        --\n        <副文本：步骤+探测细节>\n    """
    return f'{APP_MGMT_BLOCKED_PREFIX}\n无法{action} Cursor 主程序：macOS「App 管理」权限未授权本助手。\n--\n授权步骤：\n1. 点击下方「打开系统设置」\n2. 在「隐私与安全性 → App 管理」里找到「AI 助手」并打开开关\n3. 完全退出本助手后重新打开\n4. 再次点「重置机器标识」\n\n探测细节：{reason}'
def _apply_patch_macos_sudo(install: CursorInstall, new_content: str) -> Tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    """macOS 提权修补：用 osascript 弹一次原生密码框（支持 Touch ID），以管理员身份\n    完成 main.js 修补 + 备份 + 重签名 + 去隔离。\n\n    关键背景（macOS Sonoma / Sequoia / Tahoe）：\n        即便 osascript 已提权到 root，对 ``/Applications/*.app`` 内文件的**原地写**\n        仍会被 App Management TCC 拦截，错误形如：\n            ``cp: .../app/out/main.js: Operation not permitted``\n            ``cp: .../app/out/main.js: Read-only file system``\n        这是从 macOS 14 开始引入的强化保护，无法通过单文件 chmod / sudo 绕过。\n\n    解决策略：「整包副本 → 在副本里改 → 由内向外 ad-hoc 重签 → 原子 mv 替换」\n        1. ``cp -a /Applications/Cursor.app /Applications/Cursor.app.wxtmp``\n           （APFS 走 clonefile，秒级完成）\n        2. 在 .wxtmp 里改 main.js / 写 main.js.bak（副本不在 App Management 白名单内，可写）\n        3. 由内向外重签所有 Helper Bundle + 外层 bundle（Apple Silicon 必需）\n        4. ``rm -rf .app && mv .wxtmp .app``（同卷 mv 是原子操作）\n\n    与 ``cursor_injector._mac_replace_file_in_app`` 同款逻辑，只是这里多写一份 .bak。\n    """
    # ***<module>._apply_patch_macos_sudo: Failure: Compilation Error
    import subprocess
    try:
        fd, tmp_path = tempfile.mkstemp(suffix='.main.js.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(new_content)
    except Exception as e:
        return (False, f'写临时文件失败：{e}')
    app_root = _macos_locate_app_root(install)
    if not app_root:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return (False, '未定位到 Cursor.app 根目录，无法提权修补')
    else:
        granted, reason = _macos_app_management_probe(app_root)
        if not granted:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            return (False, _macos_app_mgmt_blocked_msg(reason, action='修补'))
        else:
            rel = os.path.relpath(install.main_path, app_root)
            bak_rel = os.path.relpath(install.backup_path, app_root)
            tmp_app = app_root + '.wxtmp'
            def esc(s: str) -> str:
                return s.replace('\'', '\'\\\'\'')
            e_app = esc(app_root)
            e_tmp_app = esc(tmp_app)
            e_src = esc(tmp_path)
            e_rel = esc(rel)
            e_bak_rel = esc(bak_rel)
            e_fw = esc(os.path.join(tmp_app, 'Contents', 'Frameworks'))
            parts = [f'rm -rf \'{e_tmp_app}\'', f'cp -a \'{e_app}\' \'{e_tmp_app}\'', f'chflags -R nouchg \'{e_tmp_app}\'', f'chmod -R u+w \'{e_tmp_app}\'', f'xattr -cr \'{e_tmp_app}\'', f'if [ ! -e \'{e_tmp_app}/{e_bak_rel}\' ]; then cp -p \'{e_tmp_app}/{e_rel}\' \'{e_tmp_app}/{e_bak_rel}\'; fi', f'cp -f \'{e_src}\' \'{e_tmp_app}\' || true)', f'if [ -d \'{e_fw}\' ]; then find \'{e_fw}\' -name \'*.app\' -type d -print0 | xargs -0 -I HELPER codesign --force --timestamp=none --sign - \'HELPER\'; fi', f'codesign --force --timestamp=none --sign - \'{e_tmp_app}\'', f'rm -rf \'{e_app}\'', f'mv \'{e_tmp_app}\' \'{e_app}\'']
            cmd = ' && '.join(parts)
            cmd_for_apple = cmd.replace('\\', '\\\\').replace('\"', '\\\"')
            applescript = f'do shell script \"{cmd_for_apple}\" with administrator privileges'
    try:
        r = subprocess.run(['osascript', '-e', applescript], capture_output=True, text=True, timeout=300)
    except FileNotFoundError:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return (False, '未找到 osascript（理论上 macOS 自带），无法提权修补')
    except subprocess.TimeoutExpired:
        return (False, '授权超时（未在弹窗中输入密码）')
    except Exception as e:
        return (False, f'提权修补异常：{e}')
    try:
        os.remove(tmp_path)
    except OSError:
        pass
    if r.returncode == 0:
        log.info('apply_patch 成功（macOS 提权 + 整包副本）')
        return (True, '已通过管理员权限修补 Cursor 主程序（备份 + 写入 + 重签名完成），请重启 Cursor 生效；之后的换号无需再重启。')
    else:
        stderr = (r.stderr or '').strip()
        if '-128' in stderr or 'user canceled' in stderr.lower():
            return (False, '修补需要管理员权限，但你取消了授权。请再点一次「重置机器标识」并在弹窗中输入开机密码。')
        else:
            if 'operation not permitted' in stderr.lower() or 'read-only file system' in stderr.lower():
                return (False, _macos_app_mgmt_blocked_msg(f'osascript 提权后 stderr 仍含 EPERM：{stderr}', action='修补'))
            else:
                return (False, f"提权修补失败：{stderr or 'osascript 返回 ' + str(r.returncode)}")
def _macos_resign(install: CursorInstall) -> str:
    """P0-1：macOS 上 patch 完后修复签名 + 去隔离。\n\n    macOS 对 .app 内文件做强制签名校验，我们改了 main.js 后官方签名失效，启动时\n    Gatekeeper / amfid 会弹 *\"应用已损坏，请丢入废纸篓\"* 或要求每次手动允许，\n    Apple Silicon 上几乎一定被拦。\n\n    两步处理：\n        1. ``xattr -dr com.apple.quarantine``：去掉隔离属性，避免\"未知来源\"弹窗\n        2. ``codesign --force --deep --sign -``：用 ad-hoc 签名重新签整个 .app\n\n    都是 macOS 自带工具，无额外依赖。两步都做 best-effort，失败仅打 warning，\n    不影响 patch 已落盘的事实——用户看到提示后可以手工跑这两条命令。\n\n    返回值：人类可读的状态说明，会拼到 apply_patch 的返回 msg 里给 UI 展示。\n    """
    if sys.platform!= 'darwin':
        return ''
    else:
        app_root = install.base_dir
        while app_root and (not app_root.endswith('.app')):
                new = os.path.dirname(app_root)
                if new == app_root:
                    app_root = ''
                    break
                app_root = new
        if not app_root or not os.path.isdir(app_root):
            log.warning('未能定位 .app 根目录，跳过签名修复（base_dir=%s）', install.base_dir)
            return '⚠ 未定位到 Cursor.app 根目录，签名修复已跳过；如果启动被 Gatekeeper 拦截，请手工执行：codesign --force --deep --sign - /Applications/Cursor.app'
        else:
            import subprocess
            notes = []
            try:
                r = subprocess.run(['xattr', '-dr', 'com.apple.quarantine', app_root], capture_output=True, text=True, timeout=30)
                if r.returncode == 0:
                    log.info('已去除 com.apple.quarantine: %s', app_root)
                    notes.append('已去隔离')
                else:
                    stderr = (r.stderr or '').strip()
                    if 'No such xattr' not in stderr:
                        log.warning('xattr 去隔离失败: %s', stderr or r.returncode)
            except FileNotFoundError:
                log.warning('xattr 命令不存在，跳过去隔离')
            except Exception as e:
                log.warning('xattr 去隔离异常: %s', e)
            try:
                r = subprocess.run(['codesign', '--force', '--deep', '--sign', '-', app_root], capture_output=True, text=True, timeout=120)
                if r.returncode == 0:
                    log.info('已重新 ad-hoc 签名: %s', app_root)
                    notes.append('已重新签名')
                else:
                    stderr = (r.stderr or '').strip()
                    log.warning('codesign 普通调用失败，尝试 osascript 提权: %s', stderr)
                    permission_keywords = ('permission denied', 'operation not permitted', 'not permitted', '权限', 'denied')
                    need_sudo = any((k in stderr.lower() for k in permission_keywords))
                    sudo_ok, sudo_detail = (False, '')
                    if need_sudo:
                        sudo_ok, sudo_detail = _macos_resign_with_sudo_via_osascript(app_root)
                    if sudo_ok:
                        log.info('已通过管理员权限重新签名: %s', app_root)
                        notes.append('已重新签名（管理员）')
                    else:
                        tail = f'\n（自动提权也失败：{sudo_detail}）' if need_sudo and sudo_detail else ''
                        return f"⚠ 签名修复失败：{stderr or 'codesign 返回非 0'}{tail}\n如启动被 Gatekeeper 拦截，请手工执行：\nsudo codesign --force --deep --sign - \"{app_root}\""
            except FileNotFoundError:
                return '⚠ 未找到 codesign 命令（理论上 macOS 自带），如启动失败请手工修复签名'
            except Exception as e:
                return f'⚠ 签名修复异常：{e}'
            if notes:
                return '已自动修复 macOS 签名（' + ' / '.join(notes) + '），可直接启动 Cursor。'
            else:
                return ''
def _macos_resign_with_sudo_via_osascript(app_root: str) -> Tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    """权限不足时用 osascript 弹原生密码框，以 sudo 跑 codesign。\n\n    macOS 原生 ``do shell script ... with administrator privileges`` 会弹 GUI\n    密码框（带 Touch ID 支持），用户输完密码后以 root 跑 codesign。\n    比让用户自己开终端复制命令体验好很多。\n\n    返回 (success, detail)。detail 仅在失败时有效，用于日志/UI 提示。\n    """
    # ***<module>._macos_resign_with_sudo_via_osascript: Failure: Compilation Error
    import subprocess
    import shlex
    inner_cmd = f'codesign --force --deep --sign - {shlex.quote(app_root)}'
    inner_for_apple = inner_cmd.replace('\\', '\\\\').replace('\"', '\\\"')
    applescript = f'do shell script \"{inner_for_apple}\" with administrator privileges'
    try:
        r = subprocess.run(['osascript', '-e', applescript], capture_output=True, text=True, timeout=180)
    except FileNotFoundError:
        return (False, '未找到 osascript')
    except subprocess.TimeoutExpired:
        return (False, '授权超时')
    except Exception as e:
        return (False, str(e))
    if r.returncode == 0:
        return (True, '')
    stderr = (r.stderr or '').strip()
    if '-128' in stderr or 'User canceled' in stderr:
        return (False, '用户取消了授权弹窗')
    return (False, stderr or f'osascript 返回 {r.returncode}')
def restore(install: CursorInstall) -> Tuple[bool, str]:
    # irreducible cflow, using cdg fallback
    """从 .bak 还原 main.js；找不到备份时返回 False。"""
    # ***<module>.restore: Failure: Compilation Error
    if not os.path.exists(install.backup_path):
        return (False, '未找到备份文件 main.js.bak，无法还原')
    try:
        shutil.copy2(install.backup_path, install.main_path)
        return (True, '已还原 main.js（请重启 Cursor 生效）')
    except PermissionError as e:
        if sys.platform == 'darwin':
            return _restore_macos_sudo(install)
        return (False, '还原 main.js 时权限不足，请先完全退出 Cursor 后重试。\n详细错误：' + str(e))
    except OSError as e:
        if sys.platform == 'darwin':
            return _restore_macos_sudo(install)
        return (False, f'还原失败：{e}')
    except Exception as e:
        return (False, f'还原失败：{e}')
def _restore_macos_sudo(install: CursorInstall) -> Tuple[bool, str]:
    """macOS 提权还原：用整包副本策略把 .bak 写回 main.js，绕过 App Management。"""
    # ***<module>._restore_macos_sudo: Failure: Different bytecode
    import subprocess
    if not os.path.exists(install.backup_path):
        return (False, '未找到备份文件 main.js.bak，无法还原')
    else:
        app_root = _macos_locate_app_root(install)
        if not app_root:
            return (False, '未定位到 Cursor.app 根目录，无法提权还原')
        else:
            granted, reason = _macos_app_management_probe(app_root)
            if not granted:
                return (False, _macos_app_mgmt_blocked_msg(reason, action='还原'))
            else:
                rel = os.path.relpath(install.main_path, app_root)
                bak_rel = os.path.relpath(install.backup_path, app_root)
                tmp_app = app_root + '.wxtmp'
                def esc(s: str) -> str:
                    return s.replace('\'', '\'\\\'\'')
                e_app = esc(app_root)
                e_tmp_app = esc(tmp_app)
                e_rel = esc(rel)
                e_bak_rel = esc(bak_rel)
                e_fw = esc(os.path.join(tmp_app, 'Contents', 'Frameworks'))
                parts = [f'rm -rf \'{e_tmp_app}\'', f'cp -a \'{e_app}\' \'{e_tmp_app}\'', f'chflags -R nouchg \'{e_tmp_app}\'', f'chmod -R u+w \'{e_tmp_app}\'', f'xattr -cr \'{e_tmp_app}\'', f'cp -p \'{e_tmp_app}/{e_bak_rel}\' \'{e_tmp_app}/{e_rel}\'', f'(codesign --remove-signature \'{e_tmp_app}\' || true)', f'if [ -d \'{e_fw}\' ]; then find \'{e_fw}\' -name \'*.app\' -type d -print0 | xargs -0 -I HELPER codesign --force --timestamp=none --sign - \'HELPER\'; fi', f'codesign --force --timestamp=none --sign - \'{e_tmp_app}\'', f'rm -rf \'{e_app}\'', f'mv \'{e_tmp_app}\' \'{e_app}\'']
                cmd = ' && '.join(parts)
                cmd_for_apple = cmd.replace('\\', '\\\\').replace('\"', '\\\"')
                applescript = f'do shell script \"{cmd_for_apple}\" with administrator privileges'
                try:
                    r = subprocess.run(['osascript', '-e', applescript], capture_output=True, text=True, timeout=300)
                except FileNotFoundError:
                    return (False, '未找到 osascript（理论上 macOS 自带），无法提权还原')
                except subprocess.TimeoutExpired:
                    return (False, '授权超时（未在弹窗中输入密码）')
                except Exception as e:
                    return (False, f'提权还原异常：{e}')
                if r.returncode == 0:
                    log.info('restore 成功（macOS 提权 + 整包副本）')
                    return (True, '已还原 main.js（请重启 Cursor 生效）')
                else:
                    stderr = (r.stderr or '').strip()
                    if '-128' in stderr or 'user canceled' in stderr.lower():
                        return (False, '还原需要管理员权限，但你取消了授权。')
                    else:
                        if 'operation not permitted' in stderr.lower() or 'read-only file system' in stderr.lower():
                            return (False, _macos_app_mgmt_blocked_msg(f'osascript 提权后 stderr 仍含 EPERM：{stderr}', action='还原'))
                        else:
                            return (False, f"提权还原失败：{stderr or 'osascript 返回 ' + str(r.returncode)}")
def _main_cli():
    """便于本地直接 python -m core.cursor_patch 验证。"""
    # ***<module>._main_cli: Failure detected at line number 393 and instruction offset 2: Different bytecode
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    s = collect_status()
    print(f'found={s.found} version_ok={s.version_ok} patched={s.patched} writable={s.writable} backup_exists={s.backup_exists}')
    if s.install:
        print(f'version={s.install.version}')
        print(f'main_path={s.install.main_path}')
        print(f'backup_path={s.install.backup_path}')
    if s.detail:
        print(f'detail={s.detail}')
if __name__ == '__main__':
    _main_cli()