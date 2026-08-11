"""切号逻辑桥接 — 封装 core 模块的换号与注入流程。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from api.client import ApiClient

LogFn = Callable[[str], None]


@dataclass
class SwitchOutcome:
    ok: bool
    message: str
    email: str = ''
    reused_current: bool = False
    mode: str = ''
    steps: list[str] = field(default_factory=list)
    account_data: dict | None = None


class SwitchBridge:
    def __init__(self, api: ApiClient, log: LogFn | None = None):
        self.api = api
        self._log = log or (lambda m: None)
        self._injector = None
        self._inject_cache: bool | None = None
        self._inject_cache_at = 0.0

    def _step(self, msg: str) -> None:
        self._log(f'【切号】{msg}')

    def _get_injector(self):
        if self._injector is None:
            from core.cursor_injector import CursorInjector
            self._injector = CursorInjector()
        return self._injector

    def is_cursor_path_ready(self) -> bool:
        """是否已能定位到 Cursor workbench（用户配置或标准安装路径）。"""
        try:
            return bool(self._get_injector().is_available())
        except Exception:
            return False

    def is_injected(self, *, use_cache: bool = True, cache_ttl: float = 30.0) -> bool:
        """检测无感注入是否已打入 workbench。结果短时缓存，避免反复读大文件。"""
        import time

        now = time.time()
        if use_cache and self._inject_cache is not None and (now - self._inject_cache_at) < cache_ttl:
            return self._inject_cache
        try:
            injected = bool(self._get_injector().is_injected())
        except Exception:
            injected = False
        self._inject_cache = injected
        self._inject_cache_at = now
        return injected

    def invalidate_inject_cache(self) -> None:
        self._inject_cache = None
        self._inject_cache_at = 0.0
        self._injector = None

    def usage_gate_eval(self) -> tuple[bool, str]:
        try:
            gate = self.api.get_switch_gate(timeout=8)
            if gate.get('enabled') and (not gate.get('allow', True)):
                return True, gate.get('email') or ''
        except Exception:
            pass
        return False, ''

    def acquire_switch_data(self, force_new: bool = False) -> tuple[dict | None, bool, str | None]:
        blocked, cur_email = self.usage_gate_eval()
        if blocked and cur_email:
            self._step(f'额度门控: 复用当前账号 {cur_email}')
            try:
                rr = self.api.reuse_history_account(cur_email)
                if rr.get('success'):
                    data = rr.get('data') or {}
                    if data.get('email') and data.get('token'):
                        return data, True, None
            except Exception:
                pass
        self._step(f'请求号池 get_credentials(force_new={force_new})')
        r = self.api.get_credentials(force_new=force_new)
        if not r.get('success'):
            return None, False, r.get('message', '服务器未返回有效数据')
        data = r.get('data') or {}
        if not data.get('email') or not data.get('token'):
            return None, False, data.get('message', '当前暂无可分配账号，请稍后再试')
        self._step(f'已获取账号: {data.get("email", "")}')
        return data, False, None

    def _running_cursor_stale(self) -> bool:
        try:
            from core import cursor_patch
            return bool(cursor_patch.is_running_cursor_stale())
        except Exception:
            return False

    def pick_switch_mode(self, force_full: bool = False) -> str:
        if force_full:
            return 'full'
        injected = self.is_injected()
        if injected and self._running_cursor_stale():
            self._step('运行中 Cursor 未加载当前补丁 → 走完整重启模式')
            injected = False
        return 'seamless' if injected else 'full'

    def _refresh_token_from_server(self, email: str, token: str, refresh_token: str) -> tuple[str, str]:
        """本地库 token 可能过期，尝试从服务端 reuse 接口刷新。

        未登录或请求失败时回退本地 token，保证账号库切号不依赖激活状态。
        """
        if not getattr(self.api, 'is_logged_in', False):
            self._step('未登录，跳过服务端刷新，使用本地 token')
            return token, refresh_token or token
        try:
            rr = self.api.reuse_history_account(email)
            if rr.get('success'):
                data = rr.get('data') or {}
                new_token = data.get('token') or ''
                if new_token:
                    self._step(f'已从服务端刷新凭证: {email}')
                    return new_token, data.get('refresh_token') or new_token
            else:
                self._step(f'服务端刷新不可用（使用本地 token）: {rr.get("message") or "未成功"}')
        except Exception as e:
            self._step(f'服务端刷新凭证失败（使用本地 token）: {e}')
        return token, refresh_token or token

    def switch_from_pool(self, force_new: bool = False, force_full: bool = False) -> SwitchOutcome:
        data, reused, err = self.acquire_switch_data(force_new=force_new)
        if data is None:
            self._step(f'获取账号失败: {err or "未知错误"}')
            return SwitchOutcome(False, err or '服务器未返回有效数据')
        email = data.get('email', '')
        token = data.get('token', '')
        refresh = data.get('refresh_token') or token
        mode = self.pick_switch_mode(force_full=force_full)
        self._step(f'切号模式: {"完整重启" if mode == "full" else "无感热替换"}')
        if mode == 'seamless':
            outcome = self.apply_seamless(email, token, refresh_token=refresh, reused=reused)
        else:
            outcome = self.apply_full(email, token, refresh_token=refresh, reused=reused)
        if outcome.ok:
            outcome.account_data = dict(data)
        return outcome

    def switch_local_account(self, email: str, token: str, refresh_token: str = '') -> SwitchOutcome:
        """本地账号登录：强制完整重启 + 尝试刷新 token（避免用过期本地 token）。"""
        if not email or not token:
            return SwitchOutcome(False, '邮箱或 Token 为空')
        self._step(f'本地账号登录: {email}')
        token, refresh = self._refresh_token_from_server(email, token, refresh_token or token)
        self._step('切号模式: 完整重启')
        return self.apply_full(email, token, refresh_token=refresh, reused=False)

    def apply_seamless(
        self,
        email: str,
        token: str,
        *,
        refresh_token: str = '',
        reused: bool = False,
    ) -> SwitchOutcome:
        steps: list[str] = []
        try:
            from core.seamless_switch import seamless_switch, get_last_reset_diagnostics
            self._step('执行无感换号 seamless_switch()')
            steps.append('无感换号: seamless_switch()')
            ok = seamless_switch(email, token, refresh_token or token)
            if not ok:
                self._step('无感换号状态写入失败')
                return SwitchOutcome(False, '无感换号状态写入失败', email=email, mode='seamless', steps=steps)
            diag = get_last_reset_diagnostics()
            if not diag.get('reset_ok'):
                self._step('提示: 系统级指纹可能未完全更新')
                steps.append('提示: 系统级指纹可能未完全更新')
            self._step(f'无感换号完成: {email}')
            msg = (
                '已重新登录当前账号（无感）。请新开 Agent 对话；若仍 limit 请勾选「强制完整重启」再试。'
                if reused else
                '换号成功（无感）。请新开 Agent 对话；若仍不可用请勾选「强制完整重启」再试。'
            )
            return SwitchOutcome(True, msg, email=email, reused_current=reused, mode='seamless', steps=steps)
        except Exception as e:
            self._step(f'无感换号异常: {e}')
            return SwitchOutcome(False, f'无感换号异常: {e}', email=email, mode='seamless', steps=steps)

    def apply_full(
        self,
        email: str,
        token: str,
        *,
        refresh_token: str = '',
        reused: bool = False,
    ) -> SwitchOutcome:
        steps: list[str] = []
        rt = refresh_token or token
        try:
            from core.cursor_process import (
                exit_cursor, clear_cursor_cache, clear_cursor_trial_storage,
                open_cursor, disable_cursor_auto_update,
            )
            from core.machine_reset import MachineIDResetter
            from core.cursor_auth import CursorAuthManager
            from core import cursor_patch

            self._step('关闭 Cursor 进程')
            steps.append('关闭 Cursor')
            if not exit_cursor(timeout=8):
                self._step('Cursor 未能正常退出')
                return SwitchOutcome(False, 'Cursor 未能正常退出，请手动关闭后重试', email=email, mode='full', steps=steps)

            self._step('重置机器标识')
            steps.append('重置机器标识')
            resetter = MachineIDResetter()
            try:
                resetter.reset()
            except Exception as e:
                self._step(f'机器标识重置异常（继续）: {e}')
            try:
                from core.seamless_server import publish_machine_ids
                if resetter.last_ids:
                    publish_machine_ids(resetter.last_ids)
            except Exception:
                pass

            self._step('修补 Cursor 指纹')
            steps.append('修补 Cursor 指纹')
            try:
                st = cursor_patch.collect_status()
                if st.found and st.version_ok and st.install and not st.patched:
                    cursor_patch.apply_patch(st.install)
                disable_cursor_auto_update()
            except Exception as e:
                self._step(f'指纹补丁异常（继续）: {e}')

            self._step('写入登录凭证 (vscdb + storage.json)')
            steps.append('写入登录凭证 (vscdb + storage.json)')
            auth = CursorAuthManager()
            if not auth.db_exists():
                self._step('未检测到 Cursor 本地数据')
                return SwitchOutcome(
                    False, '未检测到 Cursor 本地数据，请先安装并启动过一次 Cursor',
                    email=email, mode='full', steps=steps,
                )
            if not auth.update_auth_disk(email, token, rt):
                self._step('登录凭证写入失败')
                return SwitchOutcome(False, '登录凭证写入失败', email=email, mode='full', steps=steps)

            try:
                from core.machine_reset import write_token_file
                write_token_file(token)
            except Exception:
                pass

            self._step('清理 Cursor 缓存')
            steps.append('清理缓存')
            clear_cursor_cache()
            try:
                clear_cursor_trial_storage()
            except Exception:
                pass

            self._step('启动 Cursor')
            steps.append('启动 Cursor')
            opened = open_cursor(after_inject=False)
            msg = '已重新登录当前账号（完整重启）' if reused else '换号成功（已完整重启 Cursor）'
            if not opened:
                self._step('未找到 Cursor 可执行文件，请手动打开')
                msg += '；未找到 Cursor，请手动打开'
            else:
                self._step(f'完整重启切号完成: {email}')
            return SwitchOutcome(True, msg, email=email, reused_current=reused, mode='full', steps=steps)
        except Exception as e:
            self._step(f'完整换号异常: {e}')
            return SwitchOutcome(False, f'完整换号异常: {e}', email=email, mode='full', steps=steps)
