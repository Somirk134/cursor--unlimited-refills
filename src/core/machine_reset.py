# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'core\\machine_reset.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""重置 Cursor 机器标识 — 复用登录助手(totally_reset_cursor1.py)逻辑"""
from __future__ import annotations
import json
import os
import re
import sys
import tempfile
import time
import uuid
import hashlib
import sqlite3
def _cursor_data_root() -> str:
    if sys.platform == 'win32':
        appdata = os.getenv('APPDATA')
        if not appdata:
            raise EnvironmentError('APPDATA 环境变量未设置')
        else:
            return os.path.join(appdata, 'Cursor')
    else:
        if sys.platform == 'darwin':
            return os.path.abspath(os.path.expanduser('~/Library/Application Support/Cursor'))
        else:
            if sys.platform.startswith('linux'):
                return os.path.abspath(os.path.expanduser('~/.config/Cursor'))
            else:
                raise NotImplementedError(f'不支持的操作系统: {sys.platform}')
def _storage_json_path() -> str:
    return os.path.join(_cursor_data_root(), 'User', 'globalStorage', 'storage.json')
def _machine_id_file_path() -> str:
    return os.path.join(_cursor_data_root(), 'machineId')
def _override_mid_path() -> str:
    """我们自建的指纹覆盖文件 wx_mid.json（位于 Cursor userData 根目录）。\n\n    main.js 的 v2 override patch 会优先读这个文件的 ``machineId`` / ``macMachineId``。\n    关键：Cursor 主进程**绝不会读写它**，所以不会像 storage.json 那样被运行中的\n    Cursor 用内存里的旧指纹刷回（clobber）——这是\"运行中即时换号、无需重启\"的根本保证。\n    """
    return os.path.join(_cursor_data_root(), 'wx_mid.json')
def _eh_map_path() -> str:
    """ExtHost 指纹 hook 用的 old→new 映射表（与 wx_mid.json 同目录）。\n\n    extensionHostProcess.js 补丁每 500ms 读此文件，在发往 Cursor API 的请求\n    header/body 里把旧 machineId/macMachineId 替换成新值——补 renderer/store\n    不同步时 ExtHost 路径仍带旧指纹的漏网。\n    """
    return os.path.join(_cursor_data_root(), 'wx_eh_map.json')
def _token_file_path() -> str:
    """ExtHost token 覆盖文件 wx_token.txt（与 wx_mid.json 同目录）。\n\n    extensionHostProcess.js 补丁每 500ms 读此文件，在发往 Cursor API 的每个\n    请求上强制写 ``authorization: Bearer <token>``。这是\"换号后仍 limit\"的根治：\n    Cursor 登录/启动时会把 accessToken 缓存进内存，换号只改 window.store /\n    磁盘时，正在跑的会话仍用旧号 token 发请求。改在网络层覆盖后，不论 Cursor\n    内部缓存哪个 token，出网请求一律用本文件里的最新 token（参考续杯助手做法）。\n\n    文件不存在 / 为空时 hook 不覆盖，回退到 Cursor 自身 token（安全兜底）。\n    """
    return os.path.join(_cursor_data_root(), 'wx_token.txt')
def write_token_file(token: str | None) -> bool:
    """把当前账号 accessToken 写进 wx_token.txt（供 ExtHost hook 覆盖 Authorization）。\n\n    token 为空时删除文件（等价于\"不覆盖、用 Cursor 自身 token\"）。\n    """
    path = _token_file_path()
    try:
        if not token or not str(token).strip():
            if os.path.exists(path):
                os.remove(path)
            return True
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(str(token).strip())
            os.replace(tmp, path)
    except OSError as e:
        print(f'[Reset] wx_token.txt 写入失败: {e}')
        return False
    else:
        return True
def clear_token_file() -> bool:
    """删除 wx_token.txt（还原 Cursor / 关闭无感换号时调用，恢复 Cursor 自身 token）。"""
    path = _token_file_path()
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError as e:
        print(f'[Reset] wx_token.txt 删除失败: {e}')
        return False
    else:
        return True
def _ratelimit_flag_path() -> str:
    """ExtHost 限流标记文件 wx_ratelimit.flag（与 wx_token.txt 同目录）。\n\n    extensionHostProcess.js hook 监听发往 Cursor 的请求响应，遇到 429（真实限流，\n    即用户看到「You\'ve hit your usage limit」的信号）就把当前毫秒时间戳写入本文件。\n    本地检测逻辑读到近期时间戳即判定「用完」→ 触发换号——补足「usage-summary 百分比\n    还没到阈值、但实际请求已被限流」这种新版限额检测不到的漏网。\n    """
    return os.path.join(_cursor_data_root(), 'wx_ratelimit.flag')
def read_ratelimit_flag_age() -> float | None:
    """返回限流标记写入距今的秒数；无标记 / 读取失败返回 None。"""
    try:
        with open(_ratelimit_flag_path(), 'r', encoding='utf-8') as f:
            ts_ms = float((f.read() or '').strip())
        return max(0.0, time.time() - ts_ms / 1000.0)
    except Exception:
        return None
def clear_ratelimit_flag() -> None:
    """消费掉限流标记（换号触发后调用，避免重复触发）。"""
    try:
        os.remove(_ratelimit_flag_path())
    except OSError:
        return None
_EH_MAP_MAX = 60
def _vscdb_path() -> str:
    return os.path.join(_cursor_data_root(), 'User', 'globalStorage', 'state.vscdb')
class MachineIDResetter:
    """复用登录助手 totally_reset_cursor1.py 的 MachineIDResetter"""
    _CLEAN_MID_RE = re.compile('^[0-9a-f]{64}$')
    _EH_MAP_MAX = _EH_MAP_MAX
    _POLLUTION_KEYS = ('telemetry.devDeviceId', 'telemetry.macMachineId', 'telemetry.machineId', 'telemetry.sqmId', 'storage.serviceMachineId')
    def __init__(self, allow_system_guid_uac: bool=True):
        self.storage_path = _storage_json_path()
        self._machine_id_path = _machine_id_file_path()
        self._sqlite_path = _vscdb_path()
        self._override_path = _override_mid_path()
        self._allow_system_guid_uac = bool(allow_system_guid_uac)
        self.last_ids = None
        self.last_diagnostics = {}
    def _read_old_fingerprint_ids(self) -> dict[str, str | None]:
        """读取重置前的全部设备指纹 id（供 ExtHost 出网替换映射表用）。\n\n        覆盖 5 类 id，与 ``_generate_ids`` 一一对应，避免出网替换漏掉某一维度：\n          machineId / macMachineId / devDeviceId / sqmId / serviceMachineId\n\n        来源优先级：wx_mid.json（machineId/macMachineId/devDeviceId）→ storage.json\n        （补齐 sqmId / serviceMachineId 及前面缺的项）。任何一项读不到就留 None，\n        写映射时按 None 跳过。\n        """
        old = {'machineId': None, 'macMachineId': None, 'devDeviceId': None, 'sqmId': None, 'serviceMachineId': None}
        def _s(v):
            return v if isinstance(v, str) and v else None
        if os.path.exists(self._override_path):
            try:
                with open(self._override_path, 'r', encoding='utf-8') as f:
                    ov = json.load(f)
                if isinstance(ov, dict):
                    old['machineId'] = _s(ov.get('machineId'))
                    old['macMachineId'] = _s(ov.get('macMachineId'))
                    old['devDeviceId'] = _s(ov.get('devDeviceId'))
            except Exception:
                pass
        if os.path.exists(self.storage_path):
            for enc in ['utf-8', 'utf-8-sig']:
                try:
                    with open(self.storage_path, 'r', encoding=enc) as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        old['machineId'] = old['machineId'] or _s(data.get('telemetry.machineId'))
                        old['macMachineId'] = old['macMachineId'] or _s(data.get('telemetry.macMachineId'))
                        old['devDeviceId'] = old['devDeviceId'] or _s(data.get('telemetry.devDeviceId'))
                        old['sqmId'] = old['sqmId'] or _s(data.get('telemetry.sqmId'))
                        old['serviceMachineId'] = old['serviceMachineId'] or _s(data.get('storage.serviceMachineId'))
                except Exception:
                    continue
                else:
                    break
        return old
    def _update_eh_fingerprint_map(self, old_ids: dict, new_ids: dict) -> bool:
        """把 old→new 指纹对追加进 wx_eh_map.json，供 ExtHost hook 替换请求里的 id。"""
        map_path = _eh_map_path()
        mappings = []
        if os.path.exists(map_path):
            try:
                with open(map_path, 'r', encoding='utf-8') as f:
                    existing = json.load(f)
                if isinstance(existing, dict) and isinstance(existing.get('mappings'), list):
                        mappings = list(existing['mappings'])
            except Exception:
                mappings = []
        pairs = ((old_ids.get('machineId'), new_ids['telemetry.machineId']), (old_ids.get('macMachineId'), new_ids['telemetry.macMachineId']), (old_ids.get('devDeviceId'), new_ids['telemetry.devDeviceId']), (old_ids.get('sqmId'), new_ids['telemetry.sqmId']), (old_ids.get('serviceMachineId'), new_ids['storage.serviceMachineId']))
        changed = False
        for old_val, new_val in pairs:
            if not isinstance(old_val, str) or not isinstance(new_val, str) or old_val == new_val or (len(old_val) < 8) or (len(new_val) < 8):
                continue
            else:
                mappings = [m for m in mappings if not (isinstance(m, dict) and m.get('old') == old_val)]
                mappings.append({'old': old_val, 'new': new_val})
                changed = True
        if len(mappings) > self._EH_MAP_MAX:
            mappings = mappings[-self._EH_MAP_MAX:]
        payload = {'machineId': new_ids['telemetry.machineId'], 'macMachineId': new_ids['telemetry.macMachineId'], 'mappings': mappings}
        try:
            self._atomic_write(map_path, json.dumps(payload, indent=2))
            if changed:
                print('wx_eh_map.json ExtHost 指纹映射已更新')
        except Exception as e:
            print(f'[Reset] wx_eh_map.json 写入失败: {e}')
            return False
        else:
            return True
    @staticmethod
    def _generate_ids() -> dict:
        return {'telemetry.devDeviceId': str(uuid.uuid4()), 'telemetry.macMachineId': hashlib.sha512(os.urandom(64)).hexdigest(), 'telemetry.machineId': hashlib.sha256(os.urandom(32)).hexdigest(), 'telemetry.sqmId': '{' + str(uuid.uuid4()).upper() + '}', 'storage.serviceMachineId': str(uuid.uuid4())}
    @classmethod
    def _detect_pollution(cls, data: dict) -> tuple[bool, str]:
        """检查 storage.json 里的 telemetry.machineId 是否被外部工具污染。\n\n        返回 (polluted, reason)。命中任一即视为污染：\n        - 字段不存在（理论上 Cursor 启动后一定会写）\n        - 字段存在但不是 64 位小写 hex（被 ccs 等工具写成 hex(authId) 形态）\n\n        注：除 telemetry.machineId 外，还会顺带检查 telemetry.macMachineId\n        必须是 128 位 hex（SHA512）。其它字段格式 Cursor 自身可能会变，不强校验。\n        """
        mid = data.get('telemetry.machineId')
        if not isinstance(mid, str):
            return (True, 'telemetry.machineId 字段缺失')
        else:
            if not cls._CLEAN_MID_RE.match(mid):
                sample = mid[:64]
                if sample.startswith('61757468307c757365725f'):
                    return (True, f'telemetry.machineId 含 \'auth0|user_\' 污染前缀 (前 32 字符: {mid[:32]})')
                else:
                    return (True, f'telemetry.machineId 不是 64 位小写 hex (长度 {len(mid)}, 前 16 字符: {mid[:16]!r})')
            else:
                return (False, '')
    def _update_sqlite_db(self, new_ids: dict) -> bool:
        # irreducible cflow, using cdg fallback
        """将 telemetry ID 同步写入 state.vscdb（与登录助手 totally_reset 一致）"""
        # ***<module>.MachineIDResetter._update_sqlite_db: Failure: Compilation Error
        if not os.path.exists(self._sqlite_path):
            return True
        else:
            conn = None
            for attempt in range(5):
                try:
                    conn = sqlite3.connect(self._sqlite_path, timeout=10)
                    conn.execute('PRAGMA journal_mode=WAL')
                    conn.execute('PRAGMA busy_timeout=8000')
                    cursor = conn.cursor()
                    cursor.execute('CREATE TABLE IF NOT EXISTS itemTable (key TEXT PRIMARY KEY, value TEXT)')
                    for key, value in new_ids.items():
                        cursor.execute('INSERT OR REPLACE INTO itemTable VALUES (?, ?)', (key, value))
                    cursor.execute('DELETE FROM itemTable WHERE key LIKE \'%SessionDate%\'')
                    conn.commit()
                    print('SQLite数据库更新成功')
                    return True
                except sqlite3.OperationalError as e:
                    print(f'SQLite操作错误 (尝试 {attempt + 1}/5): {e}')
                    if attempt < 4:
                        time.sleep(1.0)
                except Exception as e:
                    print(f'SQLite数据库更新失败: {e}')
                    return False
                finally:
                    if conn:
                        try:
                            conn.close()
                        except Exception:
                            pass
                        conn = None
            print('SQLite数据库更新最终失败')
            return False
    @staticmethod
    def _write_with_retry(path: str, writer, retries: int=6, delay: float=1.0):
        # irreducible cflow, using cdg fallback
        """对文件写操作加重试，缓解 Windows 进程退出后文件句柄短暂未释放的问题。\n        默认 6 次重试、每次 1s，总等待最长 6 秒，覆盖大多数 Windows 慢释放场景。"""
        # ***<module>.MachineIDResetter._write_with_retry: Failure: Compilation Error
        last_exc = None
        for attempt in range(retries):
            try:
                writer(path)
                return True
            except (PermissionError, OSError) as e:
                last_exc = e
                print(f'写入失败 (尝试 {attempt + 1}/{retries}): {e}')
                if attempt < retries - 1:
                    time.sleep(delay)
            except Exception as e:
                last_exc = e
                print(f'写入异常 (尝试 {attempt + 1}/{retries}): {type(e).__name__}: {e}')
        print(f'写入最终失败: {last_exc}')
        return False
    @staticmethod
    def _atomic_write(path: str, data: str, encoding: str='utf-8') -> None:
        """原子写文件：临时文件 → fsync → os.replace。\n\n        关键点：\n        * 临时文件必须跟目标文件**同目录**，否则 os.replace 跨设备会失败\n        * fsync 保证数据先落盘再 rename，崩溃时不会出现\"半截文件\"\n        * os.replace 跨平台原子替换（Linux: rename(2)，Windows: MoveFileEx）\n\n        这一改动直接解决 P0-3：Cursor 主进程动态 patch 后每秒可能现读 storage.json，\n        旧的 open(w) 写法存在\"截断后未写完\"的窗口，主进程读到半文件会 JSON.parse 抛\n        异常 → 走 catch 返回旧 machineId → 偶发\"快速重置无效\"。\n        改成原子写后，主进程要么读到旧版本要么读到新版本，永远不会读到中间状态。\n        """
        # ***<module>.MachineIDResetter._atomic_write: Failure: Different control flow
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        tmp_fd, tmp_path = tempfile.mkstemp(prefix=os.path.basename(path) + '.', suffix='.tmp', dir=os.path.dirname(path) or '.')
        try:
            with os.fdopen(tmp_fd, 'w', encoding=encoding) as f:
                f.write(data)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except (OSError, AttributeError):
                    pass
            os.replace(tmp_path, path)
            tmp_path = None
        finally:
            if tmp_path is None or os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        return
    def reset(self) -> bool:
        """重置机器标识：machineId 文件 + storage.json + state.vscdb + 系统级 GUID。\n\n        v2.1.8 起新增了\"**系统级 MachineGuid 修改**\"步骤——这是 cursor-free-vip\n        等开源项目治理 too many 的核心增量。Cursor 通过 Win32 CryptoAPI 等系统\n        接口探测 ``HKLM\\SOFTWARE\\Microsoft\\Cryptography\\MachineGuid`` 与\n        ``HKLM\\SOFTWARE\\Microsoft\\SQMClient\\MachineId``；只改 Cursor 自己的\n        telemetry 字段，这两个系统级值若不动，Cursor 服务端仍会识别同一台机器。\n\n        系统级修改需要管理员权限，会弹 UAC；用户拒绝时该步骤会被记入\n        ``last_diagnostics[\"system_guid\"]`` 供 UI 提示，不阻断其余步骤。\n        macOS / Linux 平台没有等价稳定的可写硬件 UUID，不做此步。\n\n        v2.4.0 新增：\n        * 写 storage.json 前检测 ``telemetry.machineId`` 是否被外部工具污染\n          （例如 cursor-auto-icloud 把 ``hex(\"auth0|user_xxx...\")`` 写进来），\n          命中即清空 telemetry/storage 命名空间下的所有 key 再写新值；不清的话\n          下次合并 update 会保留污染值，新指纹永远不真正生效。\n        * 写盘后**回读校验**：再读一次 storage.json / machineId 文件，对比新值；\n          若旧值仍然在位（如被 Cursor 进程后续覆盖、写到了缓存层未刷盘），\n          标记为\"半成功\"放入 ``last_diagnostics``。客户端可据此引导用户走完整模式。\n        """
        diag = {'polluted_before': False, 'pollution_reason': '', 'wrote_machine_id_file': False, 'wrote_storage_json': False, 'wrote_state_vscdb': False, 'wrote_override': False, 'verified_storage': False, 'verified_machine_id': False, 'verified_override': False, 'system_guid': {'attempted': False, 'ok': False, 'detail': ''}}
        self.last_diagnostics = diag
        try:
            old_fp = self._read_old_fingerprint_ids()
            new_ids = self._generate_ids()
            self.last_ids = dict(new_ids)
            try:
                self._update_eh_fingerprint_map(old_fp, new_ids)
            except Exception as e:
                print(f'[Reset] wx_eh_map.json 更新异常（已忽略）: {e}')
            override_payload = json.dumps({'machineId': new_ids['telemetry.machineId'], 'macMachineId': new_ids['telemetry.macMachineId'], 'devDeviceId': new_ids['telemetry.devDeviceId']}, indent=2)
            def _write_override(path):
                self._atomic_write(path, override_payload)
            wrote_override = self._write_with_retry(self._override_path, _write_override)
            diag['wrote_override'] = wrote_override
            if wrote_override:
                print('wx_mid.json 指纹覆盖文件已更新')
            else:
                print('wx_mid.json 写入失败（异常），继续写其余指纹源')
            new_machine_id_value = str(uuid.uuid4())
            def _write_machine_id(path):
                self._atomic_write(path, new_machine_id_value)
            wrote_machine = self._write_with_retry(self._machine_id_path, _write_machine_id)
            diag['wrote_machine_id_file'] = wrote_machine
            if wrote_machine:
                print('machineId 文件已更新')
            else:
                print('machineId 文件写入失败（多为 Cursor 运行中占用），继续写其余指纹')
            def _write_storage_json(path):
                if os.path.exists(path):
                    data = None
                    for _enc in ['utf-8', 'utf-8-sig']:
                        try:
                            with open(path, 'r', encoding=_enc) as f:
                                data = json.load(f)
                        except (ValueError, UnicodeDecodeError):
                            data = None
                        else:
                            break
                    if not isinstance(data, dict):
                        print('[Reset] storage.json 解析失败/非对象，按空文件重写')
                        data = {}
                    polluted, reason = self._detect_pollution(data)
                    if polluted:
                        diag['polluted_before'] = True
                        diag['pollution_reason'] = reason
                        print(f'[Reset] 检测到 storage.json 污染: {reason}')
                        for key in self._POLLUTION_KEYS:
                            data.pop(key, None)
                else:
                    data = {}
                data.update(new_ids)
                for k in list(data.keys()):
                    if 'SessionDate' in k:
                        data.pop(k, None)
                self._atomic_write(path, json.dumps(data, indent=4))
            wrote_storage = self._write_with_retry(self.storage_path, _write_storage_json)
            diag['wrote_storage_json'] = wrote_storage
            if wrote_storage:
                print('storage.json 已更新')
            else:
                print('storage.json 写入失败，继续尝试其余步骤')
            wrote_db = self._update_sqlite_db(new_ids)
            diag['wrote_state_vscdb'] = wrote_db
            if sys.platform == 'win32':
                diag['system_guid']['attempted'] = True
                ok_sys, detail_sys = self._reset_windows_system_guid(allow_uac=self._allow_system_guid_uac)
                diag['system_guid']['ok'] = ok_sys
                diag['system_guid']['detail'] = detail_sys
                if ok_sys:
                    print(f'系统级 MachineGuid 已更新：{detail_sys}')
                else:
                    print(f'系统级 MachineGuid 跳过：{detail_sys}')
            try:
                if wrote_storage and os.path.exists(self.storage_path):
                        with open(self.storage_path, 'r', encoding='utf-8') as f:
                            verify = json.load(f)
                        diag['verified_storage'] = verify.get('telemetry.machineId') == new_ids['telemetry.machineId']
                        if not diag['verified_storage']:
                            print('[Reset] storage.json 回读校验失败：写入未生效')
                if wrote_machine and os.path.exists(self._machine_id_path):
                        with open(self._machine_id_path, 'r', encoding='utf-8') as f:
                            diag['verified_machine_id'] = f.read().strip() == new_machine_id_value
                        if not diag['verified_machine_id']:
                            print('[Reset] machineId 文件回读校验失败')
                if wrote_override and os.path.exists(self._override_path):
                        with open(self._override_path, 'r', encoding='utf-8') as f:
                            ov = json.load(f)
                        diag['verified_override'] = ov.get('machineId') == new_ids['telemetry.machineId']
                        if not diag['verified_override']:
                            print('[Reset] wx_mid.json 回读校验失败')
            except Exception as e:
                print(f'[Reset] 写盘校验异常（已忽略）: {e}')
            ok = wrote_override or wrote_machine or wrote_storage or wrote_db
            if ok:
                print('机器标识重置成功' + ('' if wrote_override or (wrote_machine and wrote_storage) else '（部分指纹源写入失败，已尽力）'))
            else:
                print('机器标识重置失败：所有指纹源均写入失败')
            return ok
        except Exception as e:
            print(f'重置机器标识失败: {e}')
            return False
    @staticmethod
    def _reset_windows_system_guid(allow_uac: bool=True) -> tuple:
        # irreducible cflow, using cdg fallback
        """改 ``HKLM\\SOFTWARE\\Microsoft\\Cryptography\\MachineGuid`` 与\n        ``HKLM\\SOFTWARE\\Microsoft\\SQMClient\\MachineId``。\n\n        返回 (success, detail)。需要管理员权限：\n        - 客户端是以 admin 启动的 → 直接 winreg 写入（无 UAC）\n        - 普通用户启动 + ``allow_uac=True`` → 通过 PowerShell ``Start-Process -Verb RunAs``\n          弹一次 UAC 提权写入\n        - 普通用户启动 + ``allow_uac=False`` → 跳过（无感热重置/自动换号路径，避免反复弹窗）\n\n        为什么要改 HKLM（治本关键，实测验证）：\n        Cursor 原生 ``getMachineId`` 在 Windows 上读的就是 HKLM\\MachineGuid。main.js\n        动态补丁本意是把它改读 wx_mid.json 从而免提权，但补丁并非在所有机器上都能生效\n        （Cursor 装在 Program Files 无权限写、自动更新把 main.js 刷回、客户端版本错位等）。\n        一旦补丁没覆盖到，唯一可靠的治本手段就是直接改 HKLM\\MachineGuid —— 这也是\n        \"普通权限点获取账号并登录治不了 too-many、以管理员运行就立刻好\"的根因。\n        故用户主动发起的完整路径恢复弹一次 UAC 改 HKLM，确保治本不依赖补丁是否成功。\n\n        重要副作用：这会修改 Windows **系统级** GUID，极个别基于 MachineGuid 的应用\n        （少量 SaaS / DRM）可能要求重新激活。这是 cursor-free 系列的标准操作。\n\n        失败场景（不影响 reset() 整体成功）：\n        - 用户取消 UAC → \"用户取消授权\"\n        - 找不到 PowerShell → \"powershell 不可用\"\n        - 超时（弹窗无响应）→ \"授权超时\"\n        """
        # ***<module>.MachineIDResetter._reset_windows_system_guid: Failure: Compilation Error
        if sys.platform!= 'win32':
            return (False, '非 Windows 平台')
        else:
            new_guid = str(uuid.uuid4())
            new_sqm = '{' + str(uuid.uuid4()).upper() + '}'
            try:
                import winreg
            except ImportError:
                return (False, 'winreg 不可用')
            def _direct_write() -> bool:
                # ***<module>.MachineIDResetter._reset_windows_system_guid._direct_write: Failure: Different bytecode
                try:
                    key1 = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\Microsoft\\Cryptography', 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY)
                    try:
                        winreg.SetValueEx(key1, 'MachineGuid', 0, winreg.REG_SZ, new_guid)
                    finally:
                        winreg.CloseKey(key1)
                    key2 = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\Microsoft\\SQMClient', 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY)
                    try:
                        winreg.SetValueEx(key2, 'MachineId', 0, winreg.REG_SZ, new_sqm)
                    finally:
                        winreg.CloseKey(key2)
                except PermissionError:
                    return False
                except OSError as e:
                    print(f'winreg 直接写入失败：{e}')
                    return False
                else:
                    return True
            if _direct_write():
                return (True, f'MachineGuid={new_guid}')
            else:
                if not allow_uac:
                    return (False, '非管理员且本路径不弹 UAC，已跳过系统级 MachineGuid（依赖 main.js 补丁）')
                else:
                    import subprocess
                    ps_inner = f'reg.exe add \'HKLM\\SOFTWARE\\Microsoft\\Cryptography\' /v MachineGuid /t REG_SZ /d {new_guid} /f; reg.exe add \'HKLM\\SOFTWARE\\Microsoft\\SQMClient\' /v MachineId /t REG_SZ /d {new_sqm} /f'
                    ps_outer = f'$p = Start-Process powershell -Verb RunAs -ArgumentList \'-NoProfile\',\'-WindowStyle\',\'Hidden\',\'-Command\',\"{ps_inner}\" -Wait -PassThru; exit $p.ExitCode'
                    CREATE_NO_WINDOW = 134217728
                    try:
                        r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps_outer], capture_output=True, text=True, timeout=120, creationflags=CREATE_NO_WINDOW)
                        if r.returncode == 0:
                            return (True, f'MachineGuid={new_guid}')
                        stderr = (r.stderr or '').strip()
                        stdout = (r.stdout or '').strip()
                        combined = (stderr + ' ' + stdout).lower()
                        if '1223' in combined or 'operation was cancel' in combined or '拒绝' in combined or ('denied' in combined):
                            return (False, '用户取消授权（已跳过此步骤）')
                        return (False, stderr or stdout or f'PowerShell 返回 {r.returncode}')
                    except subprocess.TimeoutExpired:
                        return (False, '授权超时（用户未点 UAC 弹窗）')
                    except FileNotFoundError:
                        return (False, 'powershell 不可用')
                    except Exception as e:
                        return (False, str(e))
    def file_exists(self) -> bool:
        root = _cursor_data_root()
        return os.path.exists(self.storage_path) or os.path.isdir(root)