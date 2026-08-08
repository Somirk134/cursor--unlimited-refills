"""号池拉取测试 — PySide6 可视化界面"""
from __future__ import annotations

import json
import random
import sys
import threading
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QColor, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from account_store import (
    add_account,
    clear_accounts,
    delete_account,
    export_csv,
    load_accounts,
    load_auth_state,
    load_config,
    save_config,
    update_auth_state_from_init,
    update_status,
    accounts_file_path,
)
from auth_state import (
    format_init_summary,
    has_saved_user_session,
    load_local_activated_flag,
    save_local_activated_flag,
)
from config_bundle import (
    config_paths,
    current_device_code,
    export_bundle,
    import_bundle,
    reset_device_code,
)
from switch_bridge import SwitchBridge, SwitchOutcome
from seamless_bootstrap import sync_seamless_config, wire_seamless_server
from ui_styles import APP_STYLESHEET

from api.client import ApiClient

SWITCH_COOLDOWN_SECONDS = 60


def _truncate_text(text: str, max_len: int = 24) -> str:
    s = str(text or '')
    if len(s) <= max_len:
        return s
    return s[:max_len] + '…'


def _format_expire_time(raw: str, unlimited: bool = False) -> str:
    s = str(raw or '').strip()
    if not s:
        return '长期有效' if unlimited else '—'
    if 'T' in s:
        s = s.replace('T', ' ', 1)
    return s[:19]


def _format_fetched_at(raw: str) -> str:
    s = str(raw or '').strip()
    if not s:
        return '—'
    if 'T' in s:
        s = s.replace('T', ' ', 1)
    return s[:19]


def _status_label(status: str) -> tuple[str, str]:
    mapping = {
        'available': ('可用', 'StatusBadgeAvailable'),
        'used': ('已用', 'StatusBadgeUsed'),
        'expired': ('过期', 'StatusBadgeExpired'),
        'error': ('异常', 'StatusBadgeError'),
    }
    key = str(status or 'available').lower()
    if key in mapping:
        return mapping[key]
    return (status or '—', 'StatusBadgeDefault')


class AccountDetailDialog(QDialog):
    """账号完整信息弹窗。"""

    def __init__(self, acc: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._acc = acc
        self.setObjectName('AccountDetailDialog')
        self.setWindowTitle('账号详情')
        self.setMinimumWidth(560)
        self.setMaximumWidth(720)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        title = QLabel(acc.get('email', '未知账号'))
        title.setObjectName('DetailTitle')
        root.addWidget(title)

        grid_wrap = QFrame()
        grid_wrap.setObjectName('DetailPanel')
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(16, 14, 16, 14)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)

        fields: list[tuple[str, str, bool]] = [
            ('邮箱', acc.get('email', ''), False),
            ('密码', acc.get('pwd', '') or '—', True),
            ('Token', acc.get('token', '') or '—', True),
            ('Refresh Token', acc.get('refresh_token', '') or '—', True),
            ('状态', _status_label(acc.get('status', ''))[0], False),
            ('拉取时间', _format_fetched_at(acc.get('fetched_at', '')), False),
            ('消息', acc.get('api_message', '') or '—', False),
            ('账号 ID', acc.get('id', '') or '—', False),
        ]
        for row, (key, value, copyable) in enumerate(fields):
            key_lbl = QLabel(key)
            key_lbl.setObjectName('DetailKey')
            key_lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
            val_lbl = QLabel(str(value))
            val_lbl.setObjectName('DetailValue')
            val_lbl.setWordWrap(True)
            val_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(key_lbl, row, 0, Qt.AlignmentFlag.AlignTop)
            val_cell = QWidget()
            val_layout = QHBoxLayout(val_cell)
            val_layout.setContentsMargins(0, 0, 0, 0)
            val_layout.setSpacing(8)
            val_layout.addWidget(val_lbl, 1)
            if copyable and value and value != '—':
                copy_btn = QPushButton('复制')
                copy_btn.setObjectName('DetailCopyBtn')
                copy_btn.setFixedSize(52, 28)
                copy_btn.clicked.connect(lambda _=False, v=str(value): self._copy(v))
                val_layout.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(val_cell, row, 1)

        root.addWidget(grid_wrap)

        raw = acc.get('raw') or {}
        if raw:
            raw_title = QLabel('原始响应')
            raw_title.setObjectName('FieldLabel')
            root.addWidget(raw_title)
            raw_view = QTextEdit()
            raw_view.setObjectName('DetailRawView')
            raw_view.setReadOnly(True)
            raw_view.setMaximumHeight(140)
            raw_view.setPlainText(json.dumps(raw, ensure_ascii=False, indent=2))
            root.addWidget(raw_view)

        footer = QHBoxLayout()
        footer.addStretch()
        close_btn = QPushButton('关闭')
        close_btn.setObjectName('PrimaryBtn')
        close_btn.setFixedWidth(96)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _copy(self, text: str) -> None:
        QApplication.clipboard().setText(text)


class ApiWorker(QObject):
    log = Signal(str)
    login_done = Signal(bool, str, dict)
    redeem_done = Signal(bool, str, dict)
    init_done = Signal(bool, str, dict)
    quota_done = Signal(bool, str, dict)
    fetch_done = Signal(bool, str, dict)
    switch_done = Signal(object)  # SwitchOutcome

    def __init__(self, api: ApiClient, switcher: SwitchBridge | None = None):
        super().__init__()
        self.api = api
        self.switcher = switcher

    def do_login(self, email: str, password: str) -> None:
        try:
            r = self.api.login(email, password)
            ok = bool(r.get('success'))
            msg = r.get('message', '') or ('登录成功' if ok else '登录失败')
            self.login_done.emit(ok, msg, r)
        except Exception as e:
            self.login_done.emit(False, str(e), {})

    def do_redeem(self, code: str) -> None:
        try:
            r = self.api.unified_redeem(code)
            ok = bool(r.get('success'))
            msg = r.get('message', '') or ('激活成功' if ok else '激活失败')
            self.redeem_done.emit(ok, msg, r)
        except Exception as e:
            self.redeem_done.emit(False, str(e), {})

    def do_init(self) -> None:
        try:
            r = self.api.init_device()
            ok = bool(r.get('success'))
            msg = r.get('message', '') or ('初始化成功' if ok else '初始化失败')
            self.init_done.emit(ok, msg, r)
        except Exception as e:
            self.init_done.emit(False, str(e), {})

    def do_quota(self) -> None:
        try:
            r = self.api.refresh_count()
            ok = bool(r.get('success'))
            msg = r.get('message', '') or ''
            self.quota_done.emit(ok, msg, r)
        except Exception as e:
            self.quota_done.emit(False, str(e), {})

    def do_fetch(self, force_new: bool) -> None:
        try:
            r = self.api.get_credentials(timeout=20, force_new=force_new)
            ok = bool(r.get('success'))
            msg = r.get('message', '') or ('领取成功' if ok else '领取失败')
            self.fetch_done.emit(ok, msg, r)
        except Exception as e:
            self.fetch_done.emit(False, str(e), {})

    def do_switch_pool(self, force_new: bool, force_full: bool) -> None:
        try:
            outcome = self.switcher.switch_from_pool(force_new=force_new, force_full=force_full)
            self.switch_done.emit(outcome)
        except Exception as e:
            self.switch_done.emit(SwitchOutcome(False, str(e)))

    def do_switch_local(self, email: str, token: str, refresh_token: str = '') -> None:
        try:
            outcome = self.switcher.switch_local_account(email, token, refresh_token)
            self.switch_done.emit(outcome)
        except Exception as e:
            self.switch_done.emit(SwitchOutcome(False, str(e)))


class MainWindow(QMainWindow):
    auto_switch_sig = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle('号池拉取 & 切号测试工具')
        self.resize(1100, 720)
        self.setMinimumSize(960, 640)

        self.api = ApiClient()
        self.worker = ApiWorker(self.api)
        self.switcher = SwitchBridge(self.api, log=self.worker.log.emit)
        self.worker.switcher = self.switcher

        self._poll_timer = QTimer(self)
        self._poll_timer.setSingleShot(True)
        self._poll_timer.timeout.connect(self._on_poll_tick)
        self._switch_cooldown_timer = QTimer(self)
        self._switch_cooldown_timer.timeout.connect(self._on_switch_cooldown_tick)
        self._fetching = False
        self._switching = False
        self._switch_from_pool = False
        self._switch_cooldown_remaining = 0
        self._poll_running = False
        self._device_activated = load_local_activated_flag()
        self._activation_code = ''
        self._end_time = ''
        self._unlimited = False
        self._over_count = 0
        self._sum_count = 0
        self._auth_stat_labels: dict[str, QLabel] = {}
        self._load_persisted_auth_state()

        self._start_seamless_server()
        self._build_ui()
        self._wire_worker()
        self._load_settings()
        self._refresh_table()
        self._update_auth_ui()
        self._bootstrap_session()

    def _start_seamless_server(self) -> None:
        try:
            err = wire_seamless_server(self.api, on_switch=self._emit_auto_switched)
            if err:
                print(f'[pool_tester] seamless_server: {err}')
        except Exception as e:
            print(f'[pool_tester] seamless_server start failed: {e}')

    def _emit_auto_switched(self, email: str) -> None:
        self.auto_switch_sig.emit(email)

    @Slot(str)
    def _on_auto_switched(self, email: str) -> None:
        self._append_log(f'【自动换号】已切换至 {email}')
        self.switch_status.setText(f'自动换号成功: {email}')
        self._refresh_inject_status()

    def _sync_seamless_auto_switch(self) -> None:
        if not self.api.is_logged_in:
            return
        try:
            sync_seamless_config(self.api, log=self._append_log)
        except Exception as e:
            self._append_log(f'【自动换号】同步配置失败: {e}')

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName('AppRoot')
        self.setCentralWidget(root)
        main = QHBoxLayout(root)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)

        main.addWidget(self._build_sidebar())

        content = QFrame()
        content.setObjectName('ContentArea')
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 24, 28, 20)
        content_layout.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_page_auth())
        self.stack.addWidget(self._build_page_device())
        self.stack.addWidget(self._build_page_pool())
        self.stack.addWidget(self._build_page_accounts())
        self.stack.addWidget(self._build_page_logs())
        content_layout.addWidget(self.stack, 1)

        main.addWidget(content, 1)
        self.nav_list.currentRowChanged.connect(self.stack.setCurrentIndex)
        self._refresh_device_display()

    def _goto_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.nav_list.setCurrentRow(index)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName('Sidebar')
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 20, 0, 0)
        layout.setSpacing(0)

        brand = QWidget()
        brand_layout = QVBoxLayout(brand)
        brand_layout.setContentsMargins(20, 0, 20, 16)
        brand_layout.setSpacing(4)
        title = QLabel('号池测试工具')
        title.setObjectName('SidebarTitle')
        sub = QLabel('拉取 · 切号 · 风控')
        sub.setObjectName('SidebarSub')
        brand_layout.addWidget(title)
        brand_layout.addWidget(sub)
        layout.addWidget(brand)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName('NavList')
        for text in ('授权登录', '设备克隆', '号池切号', '账号库', '日志'):
            item = QListWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter)
            self.nav_list.addItem(item)
        self.nav_list.setCurrentRow(0)
        layout.addWidget(self.nav_list, 1)

        status_box = QFrame()
        status_box.setObjectName('SidebarStatus')
        status_layout = QVBoxLayout(status_box)
        status_layout.setContentsMargins(12, 10, 12, 10)
        status_layout.setSpacing(6)

        self.chip_login = QLabel('未登录')
        self.chip_login.setObjectName('SidebarStatValueLong')
        self.chip_activated = QLabel('未激活')
        self.chip_activated.setObjectName('SidebarStatValue')
        self.chip_quota = QLabel('额度 —')
        self.chip_quota.setObjectName('SidebarStatValue')
        self.chip_expire = QLabel('—')
        self.chip_expire.setObjectName('SidebarStatValueLong')
        self.chip_inject = QLabel('注入 —')
        self.chip_inject.setObjectName('SidebarStatValue')

        status_grid = QGridLayout()
        status_grid.setHorizontalSpacing(8)
        status_grid.setVerticalSpacing(6)
        status_grid.setColumnStretch(1, 1)
        for row, (label_text, widget) in enumerate((
            ('登录', self.chip_login),
            ('激活', self.chip_activated),
            ('额度', self.chip_quota),
            ('到期', self.chip_expire),
            ('注入', self.chip_inject),
        )):
            key = QLabel(label_text)
            key.setObjectName('SidebarStatLabel')
            key.setAlignment(Qt.AlignmentFlag.AlignTop)
            widget.setWordWrap(True)
            widget.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            status_grid.addWidget(key, row, 0, Qt.AlignmentFlag.AlignTop)
            status_grid.addWidget(widget, row, 1)
        status_layout.addLayout(status_grid)

        layout.addWidget(status_box)
        return sidebar

    def _page_header(self, title: str, desc: str = '') -> QWidget:
        wrap = QWidget()
        layout = QVBoxLayout(wrap)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(4)
        t = QLabel(title)
        t.setObjectName('PageTitle')
        layout.addWidget(t)
        if desc:
            d = QLabel(desc)
            d.setObjectName('PageDesc')
            d.setWordWrap(True)
            layout.addWidget(d)
        return wrap

    def _panel(self) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName('Panel')
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        return frame, layout

    def _vfield(self, label: str, widget: QWidget) -> QWidget:
        wrap = QWidget()
        layout = QVBoxLayout(wrap)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        lbl = QLabel(label)
        lbl.setObjectName('FieldLabel')
        layout.addWidget(lbl)
        layout.addWidget(widget)
        return wrap

    def _scroll_page(self, inner: QWidget) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        return scroll

    def _set_auth_stat(self, key: str, value: str, tooltip: str = '') -> None:
        lbl = self._auth_stat_labels.get(key)
        if not lbl:
            return
        lbl.setText(value)
        lbl.setToolTip(tooltip or value)

    def _load_persisted_auth_state(self) -> None:
        state = load_auth_state()
        if not state:
            return
        self._activation_code = state.get('activation_code') or self._activation_code
        self._end_time = state.get('end_time') or ''
        self._unlimited = bool(state.get('unlimited'))
        if state.get('over_count') is not None:
            self._over_count = state.get('over_count', 0) or 0
        if state.get('sum_count') is not None:
            self._sum_count = state.get('sum_count', 0) or 0

    def _quota_display_text(self) -> str:
        if self._unlimited:
            return '无限'
        if self._sum_count:
            return f'{self._over_count} / {self._sum_count}'
        return '—'

    def _build_page_auth(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._page_header('授权登录', '登录账号、激活设备，查看当前绑定状态。'))

        panel, layout = self._panel()
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(20)

        # —— 左栏：登录 ——
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        login_title = QLabel('账号登录')
        login_title.setObjectName('AuthSectionTitle')
        left_layout.addWidget(login_title)

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText('请输入邮箱')
        self.email_input.setFixedHeight(36)
        left_layout.addWidget(self._vfield('邮箱', self.email_input))

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText('请输入密码')
        self.password_input.setFixedHeight(36)
        left_layout.addWidget(self._vfield('密码', self.password_input))

        login_actions = QHBoxLayout()
        login_actions.setSpacing(10)
        self.remember_cb = QCheckBox('记住邮箱')
        login_actions.addWidget(self.remember_cb)
        login_actions.addStretch()
        self.login_btn = QPushButton('登录')
        self.login_btn.setObjectName('PrimaryBtn')
        self.login_btn.setFixedHeight(36)
        self.login_btn.setMinimumWidth(96)
        self.login_btn.clicked.connect(self._on_login)
        login_actions.addWidget(self.login_btn)
        left_layout.addLayout(login_actions)
        left_layout.addStretch()
        body.addWidget(left, 1)

        # —— 右栏：设备状态 ——
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        status_header = QHBoxLayout()
        status_header.setSpacing(8)
        status_title = QLabel('设备状态')
        status_title.setObjectName('AuthSectionTitle')
        status_header.addWidget(status_title)
        self.auth_status_badge = QLabel('未激活')
        self.auth_status_badge.setObjectName('StatusBadgeExpired')
        status_header.addWidget(self.auth_status_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        status_header.addStretch()
        self.init_btn = QPushButton('刷新')
        self.init_btn.setFixedHeight(32)
        self.init_btn.clicked.connect(self._on_init)
        status_header.addWidget(self.init_btn)
        self.copy_auth_device_btn = QPushButton('复制 ID')
        self.copy_auth_device_btn.setFixedHeight(32)
        self.copy_auth_device_btn.clicked.connect(self._on_copy_device_code)
        status_header.addWidget(self.copy_auth_device_btn)
        right_layout.addLayout(status_header)

        status_card = QFrame()
        status_card.setObjectName('StatusCard')
        card_layout = QVBoxLayout(status_card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(0)

        self.auth_status_layout = QGridLayout()
        self.auth_status_layout.setHorizontalSpacing(12)
        self.auth_status_layout.setVerticalSpacing(8)
        self.auth_status_layout.setColumnMinimumWidth(0, 72)
        self.auth_status_layout.setColumnMinimumWidth(2, 72)
        self.auth_status_layout.setColumnStretch(1, 1)
        self.auth_status_layout.setColumnStretch(3, 1)

        self._auth_stat_labels = {}

        def _stat_pair(row: int, col: int, label: str, key: str, style: str) -> None:
            key_lbl = QLabel(label)
            key_lbl.setObjectName('KvKey')
            key_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            val_lbl = QLabel('—')
            if style == 'expire':
                val_lbl.setObjectName('AuthExpireValue')
            elif style == 'mono':
                val_lbl.setObjectName('KvValueMono')
            else:
                val_lbl.setObjectName('KvValue')
            val_lbl.setWordWrap(True)
            val_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.auth_status_layout.addWidget(key_lbl, row, col, Qt.AlignmentFlag.AlignTop)
            self.auth_status_layout.addWidget(val_lbl, row, col + 1)
            self._auth_stat_labels[key] = val_lbl

        _stat_pair(0, 0, '到期时间', 'expire', 'expire')
        _stat_pair(0, 2, '剩余额度', 'quota', 'text')
        _stat_pair(1, 0, '绑定账号', 'account', 'text')
        _stat_pair(1, 2, '激活码', 'code', 'mono')

        device_key = QLabel('设备 ID')
        device_key.setObjectName('KvKey')
        device_key.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        device_val = QLabel('—')
        device_val.setObjectName('KvValueMono')
        device_val.setWordWrap(True)
        device_val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.auth_status_layout.addWidget(device_key, 2, 0, Qt.AlignmentFlag.AlignTop)
        self.auth_status_layout.addWidget(device_val, 2, 1, 1, 3)
        self._auth_stat_labels['device'] = device_val

        card_layout.addLayout(self.auth_status_layout)
        right_layout.addWidget(status_card)
        right_layout.addStretch()
        body.addWidget(right, 1)

        layout.addLayout(body)

        self.activate_section = QWidget()
        activate_layout = QVBoxLayout(self.activate_section)
        activate_layout.setContentsMargins(0, 4, 0, 0)
        activate_layout.setSpacing(8)

        divider = QFrame()
        divider.setObjectName('AuthDivider')
        divider.setFixedHeight(1)
        activate_layout.addWidget(divider)

        activate_row = QHBoxLayout()
        activate_row.setSpacing(10)
        self.redeem_input = QLineEdit()
        self.redeem_input.setPlaceholderText('填写授权码以激活本机')
        self.redeem_input.setFixedHeight(36)
        self.redeem_field = self._vfield('授权码', self.redeem_input)
        activate_row.addWidget(self.redeem_field, 1)
        self.redeem_btn = QPushButton('激活')
        self.redeem_btn.setObjectName('PrimaryBtn')
        self.redeem_btn.setFixedHeight(36)
        self.redeem_btn.setMinimumWidth(88)
        self.redeem_btn.clicked.connect(self._on_redeem)
        activate_row.addWidget(self.redeem_btn, 0, Qt.AlignmentFlag.AlignBottom)
        activate_layout.addLayout(activate_row)

        self.activation_info = QLabel('一码一机，请勿重复绑定。')
        self.activation_info.setObjectName('HintLabel')
        activate_layout.addWidget(self.activation_info)
        layout.addWidget(self.activate_section)

        outer.addWidget(panel)
        return page

    def _build_page_device(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._page_header('设备克隆', '导出或导入设备配置，用于虚拟机风控测试。'))

        panel, layout = self._panel()
        panel.setMaximumWidth(640)

        dev_row = QHBoxLayout()
        self.device_code_label = QLineEdit()
        self.device_code_label.setReadOnly(True)
        self.device_code_label.setFont(QFont('Consolas', 11))
        self.copy_device_btn = QPushButton('复制')
        self.copy_device_btn.setFixedWidth(72)
        self.copy_device_btn.clicked.connect(self._on_copy_device_code)
        dev_row.addWidget(self.device_code_label, 1)
        dev_row.addWidget(self.copy_device_btn)
        dev_wrap = QWidget()
        dev_wrap.setLayout(dev_row)
        layout.addWidget(self._vfield('Device Code', dev_wrap))

        self.config_dir_label = QLabel('')
        self.config_dir_label.setWordWrap(True)
        self.config_dir_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._vfield('配置目录', self.config_dir_label))

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.export_bundle_btn = QPushButton('导出克隆包')
        self.export_bundle_btn.clicked.connect(self._on_export_bundle)
        self.import_bundle_btn = QPushButton('导入克隆包')
        self.import_bundle_btn.clicked.connect(self._on_import_bundle)
        self.reset_device_btn = QPushButton('重置 Device Code')
        self.reset_device_btn.setObjectName('DangerBtn')
        self.reset_device_btn.clicked.connect(self._on_reset_device_code)
        btn_row.addWidget(self.export_bundle_btn)
        btn_row.addWidget(self.import_bundle_btn)
        btn_row.addWidget(self.reset_device_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        hint = QLabel(
            '克隆流程：物理机导出 → 复制到虚拟机 → 导入 → 检查设备状态 → 拉号，观察风控。'
        )
        hint.setWordWrap(True)
        hint.setObjectName('InfoBanner')
        layout.addWidget(hint)

        outer.addWidget(panel)
        outer.addStretch()
        return self._scroll_page(page)

    def _build_page_pool(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._page_header('号池切号', '从号池拉取账号保存，或直接切号登录 Cursor。'))

        panel, layout = self._panel()

        switch_title = QLabel('Cursor 切号')
        switch_title.setObjectName('FieldLabel')
        layout.addWidget(switch_title)
        self.inject_label = QLabel('检测注入状态中…')
        self.inject_label.setObjectName('HintLabel')
        layout.addWidget(self.inject_label)
        self.force_full_cb = QCheckBox('强制完整重启（无感失败或账号不可用时勾选）')
        layout.addWidget(self.force_full_cb)
        self.switch_pool_btn = QPushButton('从号池获取并登录 Cursor')
        self.switch_pool_btn.setObjectName('PrimaryBtn')
        self.switch_pool_btn.setFixedHeight(42)
        self.switch_pool_btn.clicked.connect(self._on_switch_from_pool)
        layout.addWidget(self.switch_pool_btn)

        self.switch_cooldown_bar = QProgressBar()
        self.switch_cooldown_bar.setRange(0, SWITCH_COOLDOWN_SECONDS)
        self.switch_cooldown_bar.setValue(0)
        self.switch_cooldown_bar.setTextVisible(True)
        self.switch_cooldown_bar.setFormat('风控冷却 %v / %m 秒')
        self.switch_cooldown_bar.setVisible(False)
        layout.addWidget(self.switch_cooldown_bar)

        self.switch_status = QLabel('')
        self.switch_status.setObjectName('HintLabel')
        self.switch_status.setWordWrap(True)
        layout.addWidget(self.switch_status)

        cooldown_hint = QLabel(
            f'切号成功后强制冷却 {SWITCH_COOLDOWN_SECONDS} 秒。'
            '已注入 Cursor 时，429/限流由主程序 seamless 自动换号（与助手一致）。'
        )
        cooldown_hint.setObjectName('InfoBanner')
        cooldown_hint.setWordWrap(True)
        layout.addWidget(cooldown_hint)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet('color: #e2e8f0;')
        layout.addWidget(sep)

        poll_title = QLabel('号池拉取')
        poll_title.setObjectName('FieldLabel')
        layout.addWidget(poll_title)

        row1 = QHBoxLayout()
        row1.setSpacing(12)
        row1.addWidget(QLabel('间隔'))
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(10, 3600)
        self.interval_spin.setValue(60)
        self.interval_spin.setSuffix(' 秒')
        self.interval_spin.setFixedWidth(110)
        row1.addWidget(self.interval_spin)
        row1.addWidget(QLabel('+随机'))
        self.interval_jitter_spin = QSpinBox()
        self.interval_jitter_spin.setRange(0, 300)
        self.interval_jitter_spin.setValue(15)
        self.interval_jitter_spin.setSuffix(' 秒')
        self.interval_jitter_spin.setFixedWidth(100)
        self.interval_jitter_spin.setToolTip('在基础间隔上额外随机等待 0~N 秒，避免固定节奏被判定频繁')
        row1.addWidget(self.interval_jitter_spin)
        self.force_new_cb = QCheckBox('force_new（强制新号）')
        row1.addWidget(self.force_new_cb)
        row1.addStretch()
        self.quota_label = QLabel('剩余额度: —')
        self.quota_label.setObjectName('QuotaLabel')
        row1.addWidget(self.quota_label)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.fetch_once_btn = QPushButton('拉取一次')
        self.fetch_once_btn.clicked.connect(self._on_fetch_once)
        self.poll_btn = QPushButton('开始定时拉取')
        self.poll_btn.clicked.connect(self._toggle_poll)
        self.quota_btn = QPushButton('刷新额度')
        self.quota_btn.clicked.connect(self._on_quota)
        row2.addWidget(self.fetch_once_btn)
        row2.addWidget(self.poll_btn)
        row2.addWidget(self.quota_btn)
        row2.addStretch()
        layout.addLayout(row2)

        self.fetch_progress = QProgressBar()
        self.fetch_progress.setRange(0, 0)
        self.fetch_progress.setTextVisible(False)
        self.fetch_progress.setVisible(False)
        layout.addWidget(self.fetch_progress)

        self.fetch_status = QLabel('')
        self.fetch_status.setObjectName('HintLabel')
        layout.addWidget(self.fetch_status)

        tip = QLabel(
            '定时拉取仅保存到账号库，不登录 Cursor。'
            'Cursor 内 429 自动换号走 seamless_server（需已注入）。'
        )
        tip.setObjectName('HintLabel')
        layout.addWidget(tip)

        outer.addWidget(panel)
        outer.addStretch()
        return self._scroll_page(page)

    def _build_page_accounts(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        hdr = QHBoxLayout()
        hdr.addWidget(self._page_header('账号库', '本地保存的拉取账号，可一键登录 Cursor。'))
        hdr.addStretch()
        self.export_btn = QPushButton('导出 CSV')
        self.export_btn.clicked.connect(self._on_export)
        self.clear_btn = QPushButton('清空')
        self.clear_btn.setObjectName('DangerBtn')
        self.clear_btn.clicked.connect(self._on_clear_accounts)
        hdr.addWidget(self.export_btn, 0, Qt.AlignmentFlag.AlignTop)
        hdr.addWidget(self.clear_btn, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(hdr)

        panel, panel_layout = self._panel()
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)

        self.accounts_empty_wrap = QWidget()
        empty_layout = QVBoxLayout(self.accounts_empty_wrap)
        empty_layout.setContentsMargins(24, 0, 24, 0)
        empty_layout.addStretch()
        self.accounts_empty_label = QLabel('暂无账号，请先在「号池切号」页面拉取账号。')
        self.accounts_empty_label.setObjectName('HintLabel')
        self.accounts_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.accounts_empty_label)
        empty_layout.addStretch()
        panel_layout.addWidget(self.accounts_empty_wrap, 1)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName('AccountTable')
        self.table.setHorizontalHeaderLabels(['邮箱', '状态', '拉取时间', '消息', '操作'])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setShowGrid(False)
        th = self.table.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        th.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        th.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        th.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        th.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 88)
        self.table.setColumnWidth(2, 148)
        self.table.setColumnWidth(4, 268)
        panel_layout.addWidget(self.table, 1)
        layout.addWidget(panel, 1)

        self.path_hint_label = QLabel()
        self.path_hint_label.setObjectName('HintLabel')
        layout.addWidget(self.path_hint_label)
        return page

    def _build_page_logs(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        hdr = QHBoxLayout()
        hdr.addWidget(self._page_header('日志', 'API 请求与操作记录。'))
        hdr.addStretch()
        self.verbose_log_cb = QCheckBox('完整 JSON')
        hdr.addWidget(self.verbose_log_cb, 0, Qt.AlignmentFlag.AlignTop)
        self.clear_log_btn = QPushButton('清空')
        self.clear_log_btn.clicked.connect(self._on_clear_log)
        hdr.addWidget(self.clear_log_btn, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(hdr)

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont('Consolas', 11))
        layout.addWidget(self.log_view, 1)
        return page

    def _update_header_chips(self) -> None:
        logged = self.api.is_logged_in
        nick = (self.api.user_info or {}).get('email', '')
        if logged:
            self.chip_login.setText(nick or '已登录')
            self.chip_login.setToolTip(nick)
        else:
            self.chip_login.setText('未登录')
            self.chip_login.setToolTip('')
        self.chip_activated.setText('已激活' if self._device_activated else '未激活')
        injected = self.switcher.is_injected()
        self.chip_inject.setText('开启' if injected else '关闭')
        expire_text = _format_expire_time(self._end_time, self._unlimited)
        self.chip_expire.setText(expire_text)
        self.chip_expire.setToolTip(expire_text)

    def _wire_worker(self) -> None:
        self.worker.log.connect(self._append_log)
        self.worker.login_done.connect(self._on_login_done)
        self.worker.redeem_done.connect(self._on_redeem_done)
        self.worker.init_done.connect(self._on_init_done)
        self.worker.quota_done.connect(self._on_quota_done)
        self.worker.fetch_done.connect(self._on_fetch_done)
        self.worker.switch_done.connect(self._on_switch_done)
        self.auto_switch_sig.connect(self._on_auto_switched)

    def _run_bg(self, fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _append_log(self, text: str) -> None:
        ts = datetime.now().strftime('%H:%M:%S')
        self.log_view.append(f'[{ts}] {text}')
        self.log_view.ensureCursorVisible()

    def _log_json(self, raw: dict) -> None:
        if self.verbose_log_cb.isChecked() and raw:
            self._append_log(json.dumps(raw, ensure_ascii=False, indent=2))

    def _refresh_device_display(self) -> None:
        paths = config_paths()
        code = current_device_code() or self.api.device.code
        self.device_code_label.setText(code)
        self.config_dir_label.setText(paths['config_dir'])
        self.path_hint_label.setText(f'账号库: {accounts_file_path()}')

    def _reload_api_client(self) -> None:
        """导入/重置配置后重建 ApiClient，使内存中的 device_code / token 与磁盘一致。"""
        self.api = ApiClient()
        self.switcher = SwitchBridge(self.api, log=self.worker.log.emit)
        self.worker.api = self.api
        self.worker.switcher = self.switcher
        try:
            from core.seamless_server import set_api_client, set_on_switch_callback
            set_api_client(self.api)
            set_on_switch_callback(self._emit_auto_switched)
        except Exception:
            pass
        self._device_activated = load_local_activated_flag()
        self._activation_code = ''
        if self.api.is_logged_in:
            email = (self.api.user_info or {}).get('email', '')
            if email:
                self._set_email_field(email)
        self._refresh_device_display()
        self._update_auth_ui()
        self._refresh_inject_status()

    def _on_copy_device_code(self) -> None:
        code = self.device_code_label.text().strip()
        if code:
            QApplication.clipboard().setText(code)
            self._append_log(f'已复制 device_code: {code}')

    def _on_export_bundle(self) -> None:
        default_name = f'wuxian-clone-{current_device_code()[:8]}.json'
        path, _ = QFileDialog.getSaveFileName(
            self, '导出克隆包', default_name, 'JSON (*.json)'
        )
        if not path:
            return
        try:
            info = export_bundle(path)
            self._append_log(
                f'已导出克隆包: {path}\n'
                f'  device_code={info["device_code"]}\n'
                f'  含登录会话={info["has_user"]}  本地激活标记={info["activated"]}\n'
                f'  ⚠ 含 token，请勿泄露'
            )
            QMessageBox.information(
                self, '导出成功',
                f'已保存到:\n{path}\n\n'
                f'device_code: {info["device_code"]}\n'
                f'含登录 token: {"是" if info["has_user"] else "否"}\n\n'
                '将此文件复制到虚拟机后，点「导入克隆包」即可模拟同一设备。',
            )
        except Exception as e:
            QMessageBox.warning(self, '导出失败', str(e))

    def _on_import_bundle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, '导入克隆包', '', 'JSON (*.json)')
        if not path:
            return
        reply = QMessageBox.warning(
            self, '确认导入',
            '导入将覆盖本机 device.json / user.json / 激活标记，\n'
            '使本机与服务端视为「同一设备」。\n\n'
            '用于虚拟机克隆测试。继续？',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            info = import_bundle(path)
            self._reload_api_client()
            self._append_log(
                f'已导入克隆包\n'
                f'  device_code={info["device_code"]}\n'
                f'  用户={info.get("user_email") or "(无)"}\n'
                f'  导出时间={info.get("exported_at") or "未知"}\n'
                f'  来源={info.get("source_config_dir") or "未知"}'
            )
            QMessageBox.information(
                self, '导入成功',
                f'device_code: {info["device_code"]}\n'
                f'用户: {info.get("user_email") or "未包含登录会话"}\n\n'
                '建议点击「检查设备状态」验证服务端是否认可此设备。',
            )
            if self.api.is_logged_in:
                self._on_init()
                self._on_quota()
        except Exception as e:
            QMessageBox.warning(self, '导入失败', str(e))

    def _on_reset_device_code(self) -> None:
        reply = QMessageBox.warning(
            self, '确认重置',
            '将生成新的 device_code，服务端会视为「新设备」。\n'
            '当前激活绑定会失效，需重新激活授权码。\n\n继续？',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        old, new = reset_device_code()
        self._reload_api_client()
        self._append_log(f'已重置 device_code\n  旧: {old or "(无)"}\n  新: {new}')
        QMessageBox.information(
            self, '已重置',
            f'新 device_code:\n{new}\n\n请重新登录并激活授权码（若需测试新设备风控）。',
        )

    def _bootstrap_session(self) -> None:
        if self.api.is_logged_in:
            email = (self.api.user_info or {}).get('email', '')
            self._append_log(f'已从本地恢复登录会话: {email or "(未知邮箱)"}')
            if email and not self.email_input.text().strip():
                self._set_email_field(email)
        elif has_saved_user_session():
            self._append_log('检测到本地会话文件，但 token 可能已失效，请重新登录')
        if load_local_activated_flag():
            self._append_log('本地标记: 本机曾激活过，正在向服务端确认…')
        self._refresh_inject_status()
        self._sync_seamless_auto_switch()
        if self.api.is_logged_in:
            self._on_init()
            self._on_quota()
        else:
            self._update_auth_ui()

    def _update_auth_ui(self) -> None:
        logged = self.api.is_logged_in
        nick = (self.api.user_info or {}).get('email', '')
        device_code = self.api.device.code or '—'
        self._update_header_chips()

        if self._device_activated:
            self.activate_section.setVisible(False)
            self.redeem_btn.setEnabled(False)
            self.auth_status_badge.setText('已激活')
            self.auth_status_badge.setObjectName('StatusBadgeAvailable')
        else:
            self.activate_section.setVisible(True)
            self.redeem_btn.setEnabled(logged)
            self.auth_status_badge.setText('未激活')
            self.auth_status_badge.setObjectName('StatusBadgeExpired')

        self.auth_status_badge.style().unpolish(self.auth_status_badge)
        self.auth_status_badge.style().polish(self.auth_status_badge)

        self._set_auth_stat(
            'expire',
            _format_expire_time(self._end_time, self._unlimited),
            _format_expire_time(self._end_time, False),
        )
        self._set_auth_stat('quota', self._quota_display_text())
        code = self._activation_code or '—'
        self._set_auth_stat('code', code, code)
        self._set_auth_stat('account', nick or '—', nick or '')
        self._set_auth_stat('device', device_code, device_code)

    def _refresh_inject_status(self) -> None:
        injected = self.switcher.is_injected()
        mode = '无感热替换' if injected else '完整重启'
        self.inject_label.setText(f'无感注入: {"已开启" if injected else "未开启"}  ·  切号模式: {mode}')
        self._update_header_chips()

    def _apply_init_data(self, raw: dict) -> None:
        d = raw.get('data') or {}
        activated = bool(d.get('activated')) and not d.get('banned')
        self._device_activated = activated
        self._activation_code = d.get('activation_code') or d.get('card_key') or ''
        self._end_time = d.get('end_time') or ''
        self._unlimited = bool(d.get('unlimited'))
        self._over_count = d.get('over_count', 0) or 0
        self._sum_count = d.get('sum_count', 0) or 0
        update_auth_state_from_init(d)
        save_local_activated_flag(activated)
        self._update_auth_ui()
        self._sync_seamless_auto_switch()
        self._append_log(format_init_summary(raw))
        self._log_json(raw)

    def _set_email_field(self, email: str) -> None:
        self.email_input.setText(email)
        self.email_input.setCursorPosition(0)
        self.email_input.home(False)

    def _load_settings(self) -> None:
        cfg = load_config()
        if cfg.get('remember'):
            self.remember_cb.setChecked(True)
            self._set_email_field(cfg.get('email', ''))
        self.interval_spin.setValue(int(cfg.get('interval', 60) or 60))
        self.interval_jitter_spin.setValue(int(cfg.get('interval_jitter', 15) or 0))
        self.force_new_cb.setChecked(bool(cfg.get('force_new', False)))
        self.force_full_cb.setChecked(bool(cfg.get('force_full', False)))
        self.verbose_log_cb.setChecked(bool(cfg.get('verbose_log', False)))

    def _save_settings(self) -> None:
        save_config({
            'remember': self.remember_cb.isChecked(),
            'email': self.email_input.text().strip() if self.remember_cb.isChecked() else '',
            'interval': self.interval_spin.value(),
            'interval_jitter': self.interval_jitter_spin.value(),
            'force_new': self.force_new_cb.isChecked(),
            'force_full': self.force_full_cb.isChecked(),
            'verbose_log': self.verbose_log_cb.isChecked(),
        })

    def _make_status_badge(self, status: str) -> QWidget:
        text, obj_name = _status_label(status)
        wrap = QWidget()
        layout = QHBoxLayout(wrap)
        layout.setContentsMargins(8, 6, 8, 6)
        badge = QLabel(text)
        badge.setObjectName(obj_name)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(badge)
        layout.addStretch()
        return wrap

    def _make_table_action_buttons(self, acc: dict) -> QWidget:
        btn_widget = QWidget()
        btn_layout = QHBoxLayout(btn_widget)
        btn_layout.setContentsMargins(8, 6, 8, 6)
        btn_layout.setSpacing(6)

        detail_btn = QPushButton('详情')
        detail_btn.setObjectName('TableBtnDetail')
        detail_btn.setFixedSize(52, 30)
        detail_btn.clicked.connect(lambda _=False, a=acc: self._show_account_detail(a))

        login_btn = QPushButton('登录')
        login_btn.setObjectName('TableBtn')
        login_btn.setFixedSize(52, 30)
        login_btn.clicked.connect(lambda _=False, a=acc: self._on_switch_local(a))

        copy_btn = QPushButton('复制')
        copy_btn.setObjectName('TableBtnSecondary')
        copy_btn.setFixedSize(52, 30)
        copy_btn.clicked.connect(lambda _=False, a=acc: self._copy_token(a))

        del_btn = QPushButton('删除')
        del_btn.setObjectName('DangerTableBtn')
        del_btn.setFixedSize(52, 30)
        del_btn.clicked.connect(lambda _=False, aid=acc.get('id'): self._delete_row(aid))

        for btn in (detail_btn, login_btn, copy_btn, del_btn):
            btn_layout.addWidget(btn)
        btn_layout.addStretch()
        return btn_widget

    def _show_account_detail(self, acc: dict) -> None:
        dlg = AccountDetailDialog(acc, self)
        dlg.exec()

    def _refresh_table(self) -> None:
        accounts = load_accounts()
        has_rows = len(accounts) > 0
        self.table.setVisible(has_rows)
        self.accounts_empty_wrap.setVisible(not has_rows)

        self.table.setRowCount(len(accounts))
        for row, a in enumerate(accounts):
            self.table.setRowHeight(row, 48)
            email = a.get('email', '')
            email_item = QTableWidgetItem(_truncate_text(email, 28))
            email_item.setToolTip(email)
            email_item.setData(Qt.ItemDataRole.UserRole, email)
            self.table.setItem(row, 0, email_item)

            self.table.setCellWidget(row, 1, self._make_status_badge(a.get('status', 'available')))

            time_item = QTableWidgetItem(_format_fetched_at(a.get('fetched_at', '')))
            time_item.setToolTip(str(a.get('fetched_at', '') or ''))
            self.table.setItem(row, 2, time_item)

            msg = a.get('api_message', '') or '—'
            msg_item = QTableWidgetItem(_truncate_text(msg, 20))
            msg_item.setToolTip(msg)
            self.table.setItem(row, 3, msg_item)

            self.table.setCellWidget(row, 4, self._make_table_action_buttons(a))

    def _copy_token(self, acc: dict) -> None:
        token = acc.get('token', '')
        if token:
            QApplication.clipboard().setText(token)
            self._append_log(f'已复制 Token: {acc.get("email", "")}')
        else:
            QMessageBox.warning(self, '提示', '无 Token')

    def _delete_row(self, account_id: str) -> None:
        delete_account(account_id)
        self._refresh_table()

    def _require_ready(self) -> bool:
        if not self.api.is_logged_in:
            QMessageBox.warning(self, '提示', '请先登录')
            return False
        if not self._device_activated:
            QMessageBox.warning(self, '提示', '本机未激活，请先激活授权码后再操作')
            return False
        return True

    def _on_login(self) -> None:
        email = self.email_input.text().strip()
        password = self.password_input.text()
        if not email or not password:
            QMessageBox.warning(self, '提示', '请填写邮箱和密码')
            return
        self.login_btn.setEnabled(False)
        self._append_log(f'登录: {email}')
        self._run_bg(self.worker.do_login, email, password)

    @Slot(bool, str, dict)
    def _on_login_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.login_btn.setEnabled(True)
        self._append_log(f'登录 {"成功" if ok else "失败"}: {msg}')
        self._log_json(raw)
        self._update_auth_ui()
        self._save_settings()
        if ok:
            self._sync_seamless_auto_switch()
            self._on_init()
            self._on_quota()

    def _on_redeem(self) -> None:
        if self._device_activated:
            QMessageBox.information(
                self, '无需激活',
                f'本机已激活，请勿重复绑定授权码。\n当前码: {self._activation_code or "(未知)"}',
            )
            return
        code = self.redeem_input.text().strip()
        if not code:
            QMessageBox.warning(self, '提示', '请填写授权码')
            return
        if not self.api.is_logged_in:
            QMessageBox.warning(self, '提示', '请先登录')
            return
        reply = QMessageBox.warning(
            self, '确认激活',
            '每个授权码只能绑定一台机器。\n确认在本机激活？',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.redeem_btn.setEnabled(False)
        self._append_log(f'激活授权码: {code[:4]}***')
        self._run_bg(self.worker.do_redeem, code)

    @Slot(bool, str, dict)
    def _on_redeem_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.redeem_btn.setEnabled(True)
        self._append_log(f'激活 {"成功" if ok else "失败"}: {msg}')
        self._log_json(raw)
        if ok:
            self.redeem_input.clear()
            self._on_init()
            self._on_quota()
        self._update_auth_ui()

    def _on_init(self) -> None:
        self.init_btn.setEnabled(False)
        self._append_log('检查设备状态 (init_device)…')
        self._run_bg(self.worker.do_init)

    @Slot(bool, str, dict)
    def _on_init_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.init_btn.setEnabled(True)
        if ok:
            self._apply_init_data(raw)
        else:
            self._append_log(f'init_device 失败: {msg}')
            self._log_json(raw)

    def _on_quota(self) -> None:
        self._run_bg(self.worker.do_quota)

    @Slot(bool, str, dict)
    def _on_quota_done(self, ok: bool, msg: str, raw: dict) -> None:
        if not ok:
            self._append_log(f'额度查询失败: {msg}')
            return
        d = raw.get('data') or {}
        self._unlimited = bool(d.get('unlimited'))
        self._over_count = d.get('over_count', 0) or 0
        self._sum_count = d.get('sum_count', 0) or 0
        if d.get('unlimited'):
            self.quota_label.setText('剩余额度: 无限')
            self.chip_quota.setText('无限')
        else:
            remain, total = self._over_count, self._sum_count
            self.quota_label.setText(f'剩余额度: {remain} / {total}')
            self.chip_quota.setText(f'{remain}/{total}')
        self._update_auth_ui()

    def _poll_wait_seconds(self) -> tuple[int, int, int]:
        """返回 (总等待秒数, 基础间隔, 随机附加秒数)。"""
        base = self.interval_spin.value()
        jitter_max = self.interval_jitter_spin.value()
        extra = random.randint(0, jitter_max) if jitter_max > 0 else 0
        return base + extra, base, extra

    def _schedule_next_poll(self) -> None:
        if not self._poll_running:
            return
        total, base, extra = self._poll_wait_seconds()
        self._poll_timer.start(total * 1000)
        if extra:
            self._append_log(f'下次拉取: {total}s 后（基础 {base}s + 随机 {extra}s）')
        else:
            self._append_log(f'下次拉取: {total}s 后')

    def _on_fetch_once(self) -> None:
        if not self._require_ready():
            return
        self._do_fetch()

    def _toggle_poll(self) -> None:
        if self._poll_running:
            self._poll_timer.stop()
            self._poll_running = False
            self.poll_btn.setText('开始定时拉取')
            self._append_log('已停止定时拉取')
            return
        if not self._require_ready():
            return
        self._poll_running = True
        self.poll_btn.setText('停止拉取')
        base = self.interval_spin.value()
        jitter = self.interval_jitter_spin.value()
        jitter_hint = f'，随机 +0~{jitter}s' if jitter else ''
        self._append_log(f'开始定时拉取，基础间隔 {base}s{jitter_hint}（仅保存，不自动切号）')
        self._save_settings()
        self._do_fetch(notify=False)

    def _on_poll_tick(self) -> None:
        if not self._poll_running:
            return
        self._do_fetch(notify=False)

    def _do_fetch(self, *, notify: bool = True) -> None:
        if self._fetching:
            return
        self._fetching = True
        self._fetch_notify = notify
        self.fetch_once_btn.setEnabled(False)
        self.poll_btn.setEnabled(False)
        self.fetch_progress.setVisible(True)
        self.fetch_status.setText('正在从号池拉取账号，请稍候…')
        force = self.force_new_cb.isChecked()
        self._append_log(f'【拉取保存】get_credentials(force_new={force}) …')
        self._run_bg(self.worker.do_fetch, force)

    @Slot(bool, str, dict)
    def _on_fetch_done(self, ok: bool, msg: str, raw: dict) -> None:
        self._fetching = False
        self.fetch_once_btn.setEnabled(True)
        self.poll_btn.setEnabled(True)
        self.fetch_progress.setVisible(False)
        notify = getattr(self, '_fetch_notify', True)
        self._append_log(f'【拉取保存】{"成功" if ok else "失败"}: {msg}')
        if not ok:
            flags = [k for k in ('device_blocked', 'auth_expired', 'user_banned') if raw.get(k)]
            if flags:
                self._append_log(f'【拉取保存】风控: {", ".join(flags)}')
            self.fetch_status.setText(f'拉取失败: {msg}')
            if notify:
                QMessageBox.warning(self, '拉取失败', msg)
        self._log_json(raw)
        saved_email = ''
        if ok:
            data = raw.get('data') or {}
            email, token = data.get('email', ''), data.get('token', '')
            if email and token:
                add_account(
                    email=email, token=token,
                    pwd=data.get('pwd', '') or '',
                    refresh_token=data.get('refresh_token', '') or '',
                    api_message=msg, raw=data,
                )
                saved_email = email
                self._append_log(f'【拉取保存】已写入账号库: {email}（未登录 Cursor）')
                self._refresh_table()
            self.fetch_status.setText(f'拉取成功，已保存到账号库: {saved_email or email or "(未知)"}')
            if notify and saved_email:
                QMessageBox.information(
                    self, '拉取成功',
                    f'账号已保存到本地账号库。\n\n邮箱: {saved_email}',
                )
                self._goto_page(3)
        self._on_quota()
        if self._poll_running:
            self._schedule_next_poll()

    def _update_switch_pool_btn(self) -> None:
        base_text = '从号池获取并登录 Cursor'
        if self._switching and self._switch_from_pool:
            self.switch_pool_btn.setEnabled(False)
            self.switch_pool_btn.setText('切号进行中…')
        elif self._switch_cooldown_remaining > 0:
            self.switch_pool_btn.setEnabled(False)
            self.switch_pool_btn.setText(f'冷却中，请等待 {self._switch_cooldown_remaining} 秒')
            self.switch_cooldown_bar.setVisible(True)
            elapsed = SWITCH_COOLDOWN_SECONDS - self._switch_cooldown_remaining
            self.switch_cooldown_bar.setValue(elapsed)
        else:
            self.switch_pool_btn.setEnabled(not self._switching)
            self.switch_pool_btn.setText(base_text)
            self.switch_cooldown_bar.setVisible(False)
            self.switch_cooldown_bar.setValue(0)

    def _start_switch_cooldown(self, seconds: int = SWITCH_COOLDOWN_SECONDS) -> None:
        self._switch_cooldown_remaining = seconds
        self.switch_cooldown_bar.setRange(0, seconds)
        self.switch_cooldown_bar.setValue(0)
        self._switch_cooldown_timer.start(1000)
        self._update_switch_pool_btn()
        self.switch_status.setText(
            f'切号成功，已进入 {seconds} 秒风控冷却，冷却结束后可再次切号。'
        )
        self._append_log(f'切号冷却开始: {seconds}s')

    def _on_switch_cooldown_tick(self) -> None:
        self._switch_cooldown_remaining -= 1
        if self._switch_cooldown_remaining <= 0:
            self._switch_cooldown_timer.stop()
            self._switch_cooldown_remaining = 0
            self.switch_status.setText('冷却结束，可以再次从号池切号。')
            self._append_log('切号冷却结束')
        self._update_switch_pool_btn()

    def _on_switch_from_pool(self) -> None:
        if self._switch_cooldown_remaining > 0:
            QMessageBox.information(
                self, '冷却中',
                f'切号成功后需等待 {self._switch_cooldown_remaining} 秒才能再次操作，\n'
                f'用于降低风控触发风险。',
            )
            return
        if not self._require_ready() or self._switching:
            return
        force_full = self.force_full_cb.isChecked()
        mode = self.switcher.pick_switch_mode(force_full=force_full)
        tip = '将按主程序逻辑从号池取号并登录 Cursor。\n'
        tip += f'当前模式: {"完整重启" if mode == "full" else "无感热替换"}\n'
        if mode == 'seamless':
            tip += '\n无感模式需 Cursor 在运行且注入生效；若换号后不可用，请勾选「强制完整重启」再试。\n'
        tip += f'\n成功后将有 {SWITCH_COOLDOWN_SECONDS} 秒冷却时间。\n继续？'
        if QMessageBox.question(self, '确认切号', tip) != QMessageBox.StandardButton.Yes:
            return
        self._switching = True
        self._switch_from_pool = True
        self.switch_status.setText('正在从号池获取账号并登录 Cursor…')
        self._update_switch_pool_btn()
        self._append_log(
            f'【切号】开始从号池获取并登录 Cursor（模式: '
            f'{"完整重启" if mode == "full" else "无感热替换"}）…'
        )
        self._goto_page(4)
        self._run_bg(
            self.worker.do_switch_pool,
            self.force_new_cb.isChecked(),
            force_full,
        )

    def _on_switch_local(self, acc: dict) -> None:
        if not self._require_ready() or self._switching:
            return
        email = acc.get('email', '')
        token = acc.get('token', '')
        refresh = acc.get('refresh_token', '') or token
        self._switching = True
        self._switch_from_pool = False
        self._append_log(f'【切号】本地账号登录: {email}')
        self._goto_page(4)
        self._run_bg(self.worker.do_switch_local, email, token, refresh)

    @Slot(object)
    def _on_switch_done(self, outcome: SwitchOutcome) -> None:
        self._switching = False
        for s in outcome.steps:
            self._append_log(f'【切号】  → {s}')
        self._append_log(
            f'【切号】{"成功" if outcome.ok else "失败"} [{outcome.mode or "—"}]: {outcome.message}'
            + (f' ({outcome.email})' if outcome.email else '')
        )
        self._refresh_inject_status()
        if self._switch_from_pool:
            if outcome.ok and outcome.email:
                for a in load_accounts():
                    if a.get('email') == outcome.email:
                        update_status(a['id'], 'used')
                        break
                self._refresh_table()
                self._start_switch_cooldown()
                QMessageBox.information(
                    self, '切号完成',
                    f'{outcome.message}\n\n账号: {outcome.email}\n\n'
                    f'已启动 {SWITCH_COOLDOWN_SECONDS} 秒冷却，期间无法再次切号。',
                )
            else:
                self.switch_status.setText(f'切号失败: {outcome.message}')
                self._update_switch_pool_btn()
                QMessageBox.warning(self, '切号失败', outcome.message)
        elif outcome.ok and outcome.email:
            for a in load_accounts():
                if a.get('email') == outcome.email:
                    update_status(a['id'], 'used')
                    break
            self._refresh_table()
            QMessageBox.information(self, '切号完成', f'{outcome.message}\n\n账号: {outcome.email}')
        elif not outcome.ok:
            QMessageBox.warning(self, '切号失败', outcome.message)
        self._switch_from_pool = False
        if not self._switch_cooldown_remaining:
            self._update_switch_pool_btn()

    def _on_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, '导出 CSV', 'accounts.csv', 'CSV (*.csv)')
        if path:
            export_csv(path)
            self._append_log(f'已导出: {path}')

    def _on_clear_accounts(self) -> None:
        if QMessageBox.question(self, '确认', '清空本地账号列表？') == QMessageBox.StandardButton.Yes:
            clear_accounts()
            self._refresh_table()

    def _on_clear_log(self) -> None:
        self.log_view.clear()
        self._append_log('日志已清空')

    def closeEvent(self, event) -> None:
        self._save_settings()
        self._poll_timer.stop()
        self._switch_cooldown_timer.stop()
        try:
            from core.seamless_server import stop_server
            stop_server()
        except Exception:
            pass
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor('#6b7280'))
    app.setPalette(palette)
    app.setStyleSheet(APP_STYLESHEET)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
