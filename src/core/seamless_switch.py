# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'core\\seamless_switch.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

# ***<module>: Failure: Compilation Error
"""无感换号核心逻辑 — 写状态文件 + 写完整指纹源（含 HKLM 系统级 GUID）"""
from __future__ import annotations
import hashlib
import os
import sys
import uuid
def _cursor_data_root() -> str:
    # ***<module>._cursor_data_root: Failure detected at line number 8 and instruction offset 12: Different bytecode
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
def generate_machine_ids() -> dict:
    """生成一组新的机器标识（与 machine_reset.py 一致的格式）。\n\n    备用入口：当 ``MachineIDResetter.reset()`` 整体失败、必须给注入端\n    回传**某种**新指纹时使用。正常路径下不应该走到这里。\n    """
    # ***<module>.generate_machine_ids: Failure detected at line number 23 and instruction offset 4: Different bytecode
    return {'devDeviceId': str(uuid.uuid4()), 'macMachineId': hashlib.sha512(os.urandom(64)).hexdigest(), 'machineId': hashlib.sha256(os.urandom(32)).hexdigest(), 'sqmId': '{' + str(uuid.uuid4()).upper() + '}'}
_last_reset_diagnostics: dict = {}
def get_last_reset_diagnostics() -> dict:
    """读取上次 seamless_switch 内部 reset() 的诊断结果。\n\n    形态见 ``MachineIDResetter.last_diagnostics``，外加 ``reset_ok: bool``。\n    供 UI 在 seamless 路径换号后决定是否要弹\"系统级指纹未更新\"等提示。\n    """
    return dict(_last_reset_diagnostics)
def seamless_switch(email: str, token: str, refresh_token: str | None=None, *, do_reset: bool=True) -> bool:
    """无感换号：触发完整 MachineIDResetter.reset() + 写 seamless_state.json.\n\n    v2.4.0 起改造：之前这个函数只写 storage.json / state.vscdb / machineId 文件，\n    不写 Windows 系统级 HKLM\\…\\MachineGuid。结果用户开了无感换号 + 关了\n    自动换号开关时，每次换号其实跳过了系统级指纹更新 → Cursor 服务端始终看到\n    同一个 MachineGuid → too-many 反复出现且用户不自知（误以为\"已注入\"等于\n    \"彻底治好了\"）。\n\n    现在改为统一调用 MachineIDResetter.reset()，与\"重置机器标识\"按钮、\n    DOM 自动检测重置走完全相同的代码路径，确保每次换号都覆盖全部 5 处指纹源\n    （含 HKLM）。代价：Windows 上每次换号会最多弹一次 UAC——这是治本的\n    必要成本，体验差一点但 too-many 真正消停。\n\n    Args:\n        email/token/refresh_token: 新账号凭证。\n        do_reset: True 时本函数内部完整 reset() 一次。当调用方（如注入流程）\n                  已经显式调过 reset() 时传 False，避免重复弹 UAC。\n                  传 False 时仅生成 4 个新 telemetry id 写进 seamless_state，\n                  不动盘 / 不动 HKLM / 不 publish。\n\n    Returns:\n        True  — seamless_state.json 写入成功（注入端能拾取新 token）。\n                即便 reset() 部分指纹源失败（如 UAC 取消），仍返回 True，\n                因为 token 热替换本身已经成功；diagnostics 通过模块层缓存\n                暴露给 UI 决定是否要弹\"系统级指纹未更新\"提示。\n        False — seamless_state.json 写入失败，本次换号未生效。\n    """
    global _last_reset_diagnostics
    from core.seamless_server import write_state, publish_machine_ids
    _last_reset_diagnostics = {}
    if do_reset:
        from core.machine_reset import MachineIDResetter
        resetter = MachineIDResetter(allow_system_guid_uac=False)
        reset_ok = False
        try:
            reset_ok = resetter.reset()
        except Exception as e:
            print(f'[SeamlessSwitch] MachineIDResetter.reset() 异常（已忽略，继续写 token）: {e}')
        if reset_ok and resetter.last_ids:
            ids = resetter.last_ids
            machine_ids = {'devDeviceId': ids.get('telemetry.devDeviceId'), 'macMachineId': ids.get('telemetry.macMachineId'), 'machineId': ids.get('telemetry.machineId'), 'sqmId': ids.get('telemetry.sqmId')}
            try:
                publish_machine_ids(ids)
            except Exception as e:
                print(f'[SeamlessSwitch] publish_machine_ids 异常（已忽略）: {e}')
        else:
            machine_ids = generate_machine_ids()
            print('[SeamlessSwitch] 警告：reset() 失败，仅做 token 热替换，维度 B（设备指纹）too-many 可能仍存在')
        _last_reset_diagnostics = dict(resetter.last_diagnostics or {})
        _last_reset_diagnostics['reset_ok'] = bool(reset_ok)
    else:
        machine_ids = generate_machine_ids()
        _last_reset_diagnostics['reset_ok'] = True
        _last_reset_diagnostics['skipped'] = True
    state = {'config': {'enabled': True}, 'accessToken': token, 'refreshToken': refresh_token or token, 'email': email, 'is_new': True, 'machineIds': machine_ids}
    try:
        write_state(state)
    except Exception as e:
        print(f'[SeamlessSwitch] Failed to write state: {e}')
        return False
    try:
        from core.cursor_auth import CursorAuthManager
        CursorAuthManager().update_auth_disk(email, token, refresh_token or token)
    except Exception as e:
        print(f'[SeamlessSwitch] persist auth to disk failed (ignored): {e}')
    try:
        from core.machine_reset import write_token_file
        write_token_file(token)
    except Exception as e:
        print(f'[SeamlessSwitch] write token file failed (ignored): {e}')
    print(f"[SeamlessSwitch] Token queued for: {email} (do_reset={do_reset}, reset_ok={_last_reset_diagnostics.get('reset_ok')})")
    return True
def is_seamless_ready() -> bool:
    """检查无感换号是否就绪（注入已生效 + 本地服务运行中）"""
    try:
        from core.cursor_injector import CursorInjector
        from core.seamless_server import is_server_running
        injector = CursorInjector()
        return injector.is_injected() and is_server_running()
    except Exception:
        return False