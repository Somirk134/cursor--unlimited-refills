"""复用主程序 seamless_server 的无感/429 自动换号配置。"""
from __future__ import annotations

import platform
from typing import Callable

from api.client import ApiClient

LogFn = Callable[[str], None]


def resolve_seamless_key() -> str:
    sys_name = platform.system()
    if sys_name == 'Windows':
        return 'windows'
    if sys_name == 'Darwin':
        arch = platform.machine().lower()
        return 'mac_arm' if 'arm' in arch else 'mac_intel'
    return 'linux'


def wire_seamless_server(api: ApiClient, on_switch: Callable[[str], None] | None = None) -> str | None:
    """启动本地 seamless 服务，并挂上与主程序一致的回调。"""
    from core.seamless_server import (
        load_auto_switch_pref,
        set_api_client,
        set_on_switch_callback,
        start_server,
    )

    set_api_client(api)
    if on_switch:
        set_on_switch_callback(on_switch)
    load_auto_switch_pref()
    return start_server()


def sync_seamless_config(api: ApiClient, log: LogFn | None = None) -> None:
    """对齐 Cursor 页：拉服务端开关、用量阈值，并默认开启自动换号。"""
    from core.seamless_server import (
        is_auto_switch_server_allowed,
        set_auto_switch_enabled,
        set_auto_switch_server_allowed,
        set_seamless_disabled,
        set_usage_limit_pct,
    )

    seamless_on = True
    try:
        cfg = api.get_seamless_switch_config()
        key = resolve_seamless_key()
        val = cfg.get(key, True)
        if isinstance(val, str):
            seamless_on = val.lower() not in ('false', '0', '')
        else:
            seamless_on = bool(val)
    except Exception:
        seamless_on = True
    set_seamless_disabled(not seamless_on)

    allowed = True
    try:
        cfg = api.get_auto_switch_config()
        key = resolve_seamless_key()
        val = cfg.get(key, True)
        if isinstance(val, str):
            allowed = val.lower() not in ('false', '0', '')
        else:
            allowed = bool(val)
    except Exception:
        allowed = True
    set_auto_switch_server_allowed(allowed)

    try:
        pct = api.get_auto_switch_percent()
        if pct is not None:
            set_usage_limit_pct(pct)
    except Exception:
        pass

    if allowed:
        set_auto_switch_enabled(True)

    if log:
        state = '开启' if allowed and seamless_on else '受限'
        log(f'【自动换号】已同步主程序配置（注入+服务端允许时，429/限流走 seamless 自动换号）: {state}')
