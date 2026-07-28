# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'ui\\pages\\cursor_page.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Cursor 管理页面 — 基于登录助手逻辑"""
from __future__ import annotations
import os
import platform
import sys
import threading
import time
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QMessageBox, QScrollArea, QCheckBox, QGraphicsDropShadowEffect, QProgressBar, QStackedWidget, QDialog, QPlainTextEdit, QFileDialog, QApplication, QLineEdit, QSizePolicy
from PySide6.QtCore import Qt, QUrl, Signal, Slot, QMetaObject, Q_ARG, QTimer
from PySide6.QtGui import QColor, QDesktopServices, QShowEvent, QFont
from ui.widgets import Card, CardHeader, StatusBadge, SectionPanel
from ui.platform_icons import platform_icon_label
def _shadow(w, blur=20, y=4, alpha=18):
    s = QGraphicsDropShadowEffect(w)
    s.setBlurRadius(blur)
    s.setOffset(0, y)
    s.setColor(QColor(0, 0, 0, alpha))
    w.setGraphicsEffect(s)
class CursorPage(QWidget):
    _show_msg = Signal(str, str, str)
    _auto_switch_sig = Signal(str)
    _install_progress_sig = Signal(int, str)
    _install_done_sig = Signal(bool, str)
    _show_app_mgmt_sig = Signal(str)
    navigate_to = Signal(str)
    _FORCE_LOCAL_SEAMLESS = False
    def __init__(self, api_client, parent=None):
        super().__init__(parent)
        self.api = api_client
        self._current_email = ''
        self._current_token = ''
        self._current_pwd = ''
        self._working = False
        self._from_float = False
        self._show_msg.connect(self._do_show_msg)
        self._auto_switch_sig.connect(self._on_auto_switched)
        self._install_progress_sig.connect(self._on_install_progress)
        self._install_done_sig.connect(self._on_install_done)
        self._show_app_mgmt_sig.connect(self._do_show_app_mgmt_dialog)
        self._mini_float = None
        self._last_refresh_ts = 0.0
        self._refresh_cooldown_target = 0.0
        self._refresh_cooldown_timer = QTimer(self)
        self._refresh_cooldown_timer.setInterval(1000)
        self._refresh_cooldown_timer.timeout.connect(self._tick_refresh_cooldown)
        self._seamless_enabled = True
        self._heartbeat_timer = None
        self._heartbeat_stop = threading.Event()
        from core.seamless_server import set_api_client, set_on_switch_callback
        set_api_client(api_client)
        set_on_switch_callback(lambda email: self._auto_switch_sig.emit(email))
        self._build()
        self._start_heartbeat()
    def _build_empty_state(self):
        empty = QWidget()
        empty.setStyleSheet('background: #f4f6f9;')
        vbox = QVBoxLayout(empty)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)
        vbox.addStretch(2)
        center = QVBoxLayout()
        center.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.setSpacing(0)
        icon_bg = QFrame()
        icon_bg.setFixedSize(80, 80)
        icon_bg.setStyleSheet('background: #eef2ff; border: 2px solid rgba(79,70,229,0.12); border-radius: 40px;')
        icon_inner = QVBoxLayout(icon_bg)
        icon_inner.setContentsMargins(0, 0, 0, 0)
        icon_lbl = platform_icon_label('Cursor', 42)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_inner.addWidget(icon_lbl)
        icon_wrap = QHBoxLayout()
        icon_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_wrap.addWidget(icon_bg)
        center.addLayout(icon_wrap)
        center.addSpacing(20)
        title_lbl = QLabel('暂未开通 Cursor')
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet('font-size: 20px; font-weight: 800; color: #1e293b;background: transparent; border: none;')
        center.addWidget(title_lbl)
        center.addSpacing(8)
        desc_lbl = QLabel('激活包含 Cursor 权限的激活码后，即可使用账号管理和一键登录功能')
        desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet('font-size: 13px; color: #94a3b8; background: transparent;border: none; padding: 0 60px;')
        center.addWidget(desc_lbl)
        center.addSpacing(24)
        btn_row = QHBoxLayout()
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btn_row.setSpacing(14)
        activate_btn = QPushButton('前往首页激活')
        activate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        activate_btn.setFixedHeight(44)
        activate_btn.setStyleSheet('QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,  stop:0 #4f46e5, stop:1 #6366f1);  color: white; border: none; border-radius: 14px;  padding: 0 32px; font-size: 14px; font-weight: 700; }QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,  stop:0 #4338ca, stop:1 #4f46e5); }')
        activate_btn.clicked.connect(lambda _=None: self.navigate_to.emit('首页'))
        btn_row.addWidget(activate_btn)
        renew_btn = QPushButton('前往购买')
        renew_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        renew_btn.setFixedHeight(44)
        renew_btn.setStyleSheet('QPushButton { background: #ffffff;  color: #4f46e5;  border: 1.5px solid rgba(79,70,229,0.25); border-radius: 14px;  padding: 0 32px; font-size: 14px; font-weight: 700; }QPushButton:hover { background: #eef2ff; }')
        renew_btn.clicked.connect(self._go_renew)
        btn_row.addWidget(renew_btn)
        center.addLayout(btn_row)
        vbox.addLayout(center)
        vbox.addStretch(3)
        self._page_stack.addWidget(empty)
    def _go_renew(self):
        url = self.api.get_renew_url()
        if url:
            QDesktopServices.openUrl(QUrl(url))
        else:
            QMessageBox.information(self, '购买', '暂未配置购买链接，请联系客服。')
    def _start_heartbeat(self):
        self._heartbeat_stop.clear()
        def _loop():
            while not self._heartbeat_stop.wait(300):
                try:
                    self.api.cursor_heartbeat()
                except Exception:
                    pass
        t = threading.Thread(target=_loop, daemon=True)
        t.start()
        self._heartbeat_timer = t
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._page_stack = QStackedWidget()
        self._build_empty_state()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setStyleSheet('background: #f4f6f9;')
        vbox = QVBoxLayout(body)
        vbox.setContentsMargins(32, 24, 32, 36)
        vbox.setSpacing(20)
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(12)
        hdr_icon = platform_icon_label('Cursor', 32)
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(3)
        title = QLabel('Cursor')
        title.setStyleSheet('font-size: 24px; font-weight: 800; color: #0f172a; letter-spacing: -0.5px;')
        sub = QLabel('一键登录 · 账号管理')
        sub.setStyleSheet('font-size: 13px; color: #94a3b8; font-weight: 400;')
        hdr_col.addWidget(title)
        hdr_col.addWidget(sub)
        hdr_row.addWidget(hdr_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        hdr_row.addLayout(hdr_col, 1)
        self._mini_float_btn = QPushButton('⧉  浮窗模式')
        self._mini_float_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mini_float_btn.setToolTip('进入迷你浮窗：主窗口会隐藏，仅在浮窗点 × 关闭后恢复主界面')
        self._mini_float_btn.setStyleSheet('QPushButton { background: #eef2ff; color: #4f46e5;  border: 1.5px solid #c7d2fe; border-radius: 10px;  padding: 7px 16px; font-size: 12px; font-weight: 600; min-height: 32px; }QPushButton:hover { background: #e0e7ff; border-color: #a5b4fc; }QPushButton:pressed { background: #c7d2fe; }')
        self._mini_float_btn.clicked.connect(self._on_toggle_mini_float)
        self._faq_btn = QPushButton('❓  常见错误对照')
        self._faq_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._faq_btn.setToolTip('查看常见问题与解决方案')
        self._faq_btn.setStyleSheet('QPushButton { background: #fff7ed; color: #c2410c;  border: 1.5px solid #fed7aa; border-radius: 10px;  padding: 7px 16px; font-size: 12px; font-weight: 700; min-height: 32px; }QPushButton:hover { background: #ffedd5; border-color: #fdba74; }QPushButton:pressed { background: #fed7aa; }')
        self._faq_btn.clicked.connect(self._on_show_error_faq)
        hdr_row.addWidget(self._faq_btn, 0, Qt.AlignmentFlag.AlignTop)
        hdr_row.addWidget(self._mini_float_btn, 0, Qt.AlignmentFlag.AlignTop)
        vbox.addLayout(hdr_row)
        install_strip = QFrame()
        install_strip.setObjectName('cursorInstallStrip')
        install_strip.setStyleSheet('QFrame#cursorInstallStrip { background: #ffffff; border: 1px solid #e8ecf1;  border-left: 3px solid #4f46e5; border-radius: 12px; }')
        is_outer = QVBoxLayout(install_strip)
        is_outer.setContentsMargins(16, 12, 14, 12)
        is_outer.setSpacing(0)
        is_main = QHBoxLayout()
        is_main.setContentsMargins(0, 0, 0, 0)
        is_main.setSpacing(16)
        left_col = QVBoxLayout()
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(5)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(10)
        self._install_status_badge = StatusBadge('检测中', active=False)
        status_row.addWidget(self._install_status_badge)
        self._install_ver_label = QLabel('')
        self._install_ver_label.setStyleSheet('color: #64748b; font-size: 12px; background: transparent; border: none;')
        status_row.addWidget(self._install_ver_label)
        status_row.addStretch()
        left_col.addLayout(status_row)
        path_row = QHBoxLayout()
        path_row.setContentsMargins(0, 0, 0, 0)
        path_row.setSpacing(8)
        self._install_path_label = QLabel('搜索中...')
        self._install_path_label.setStyleSheet('color: #64748b; font-size: 11px; background: transparent;border: none; padding: 0;')
        self._install_path_label.setWordWrap(True)
        path_row.addWidget(self._install_path_label, 1)
        self._detect_path_btn = QPushButton('检测')
        self._detect_path_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._detect_path_btn.setFixedHeight(24)
        self._detect_path_btn.setStyleSheet('QPushButton { background: transparent; color: #4f46e5;  border: 1.2px solid #c7d2fe; border-radius: 6px;  font-size: 11px; font-weight: 600; padding: 0 12px; }QPushButton:hover { background: #eef2ff; border-color: #a5b4fc; }QPushButton:disabled { color: #cbd5e1; border-color: #e2e8f0; }')
        self._detect_path_btn.clicked.connect(self._on_detect_cursor_path)
        self._detect_path_btn.setVisible(False)
        path_row.addWidget(self._detect_path_btn, 0, Qt.AlignmentFlag.AlignRight)
        left_col.addLayout(path_row)
        is_main.addLayout(left_col, 1)
        actions_wrap = QWidget()
        actions_wrap.setStyleSheet('background: transparent;')
        actions_wrap.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        right_col = QVBoxLayout(actions_wrap)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(6)
        primary_row = QHBoxLayout()
        primary_row.setContentsMargins(0, 0, 0, 0)
        primary_row.setSpacing(8)
        self._install_progress = QProgressBar()
        self._install_progress.setFixedSize(100, 4)
        self._install_progress.setRange(0, 100)
        self._install_progress.setValue(0)
        self._install_progress.setTextVisible(False)
        self._install_progress.setVisible(False)
        self._install_progress.setStyleSheet('QProgressBar { background: #e2e8f0; border: none; border-radius: 2px; }QProgressBar::chunk { background: #4f46e5; border-radius: 2px; }')
        primary_row.addWidget(self._install_progress)
        self._install_progress_label = QLabel()
        self._install_progress_label.setStyleSheet('color: #64748b; font-size: 11px; background: transparent; border: none;')
        self._install_progress_label.setVisible(False)
        primary_row.addWidget(self._install_progress_label)
        self._launch_cursor_btn = QPushButton('▶ 启动')
        self._launch_cursor_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._launch_cursor_btn.setFixedHeight(30)
        self._launch_cursor_btn.setEnabled(False)
        self._launch_cursor_btn.setStyleSheet('QPushButton { background: #4f46e5; color: #fff; border: none;  border-radius: 8px; font-size: 12px; font-weight: 700; padding: 0 18px; }QPushButton:hover { background: #4338ca; }QPushButton:disabled { background: #94a3b8; color: #e2e8f0; }')
        self._launch_cursor_btn.clicked.connect(self._on_launch_cursor)
        primary_row.addWidget(self._launch_cursor_btn)
        self._install_btn = QPushButton('安装 Cursor')
        self._install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._install_btn.setFixedHeight(30)
        self._install_btn.setStyleSheet('QPushButton { background: transparent; color: #475569;  border: 1.5px solid #cbd5e1; border-radius: 8px;  font-size: 12px; font-weight: 600; padding: 0 14px; }QPushButton:hover { background: #f1f5f9; border-color: #94a3b8; }QPushButton:disabled { background: #f8fafc; color: #cbd5e1; border-color: #e2e8f0; }')
        self._install_btn.clicked.connect(self._on_install_cursor)
        primary_row.addWidget(self._install_btn)
        self._uninstall_btn = QPushButton('卸载 Cursor')
        self._uninstall_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._uninstall_btn.setFixedHeight(30)
        self._uninstall_btn.setStyleSheet('QPushButton { background: transparent; color: #ef4444;  border: 1.5px solid #fecaca; border-radius: 8px;  font-size: 12px; font-weight: 600; padding: 0 14px; }QPushButton:hover { background: #fef2f2; border-color: #f87171; }QPushButton:disabled { color: #cbd5e1; border-color: #e2e8f0; }')
        self._uninstall_btn.clicked.connect(self._on_uninstall_cursor)
        primary_row.addWidget(self._uninstall_btn)
        right_col.addLayout(primary_row)
        chat_row = QHBoxLayout()
        chat_row.setContentsMargins(0, 0, 0, 0)
        chat_row.setSpacing(8)
        _chat_btn_style = 'QPushButton { background: transparent; color: #64748b;  border: 1px solid #e2e8f0; border-radius: 8px;  font-size: 11px; font-weight: 600; padding: 0 12px; outline: none; }QPushButton:hover { background: #f8fafc; border-color: #cbd5e1; color: #475569; }QPushButton:pressed { background: #f1f5f9; }QPushButton:focus { outline: none; border: 1px solid #e2e8f0; }QPushButton:disabled { color: #cbd5e1; border-color: #e2e8f0; background: transparent; }'
        self._chat_backup_btn = QPushButton('备份全部对话')
        self._chat_backup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chat_backup_btn.setFixedHeight(28)
        self._chat_backup_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._chat_backup_btn.setToolTip('备份 Cursor 全部 Agent 对话，仅保存在本机，不会上传到云端。')
        self._chat_backup_btn.setStyleSheet(_chat_btn_style)
        self._chat_backup_btn.clicked.connect(self._on_backup_all_chats)
        chat_row.addWidget(self._chat_backup_btn)
        self._chat_import_btn = QPushButton('导入历史对话')
        self._chat_import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chat_import_btn.setFixedHeight(28)
        self._chat_import_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._chat_import_btn.setToolTip('从本机历史备份恢复对话（需先退出 Cursor，恢复后建议再点「获取账号并登录」）')
        self._chat_import_btn.setStyleSheet(_chat_btn_style)
        self._chat_import_btn.clicked.connect(self._on_import_chat_history)
        chat_row.addWidget(self._chat_import_btn)
        right_col.addLayout(chat_row)
        is_main.addWidget(actions_wrap, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        is_outer.addLayout(is_main)
        vbox.addWidget(install_strip)
        self._update_chat_backup_buttons_state()
        threading.Thread(target=self._bg_detect_install, daemon=True).start()
        panel = Card()
        panel.add_widget(CardHeader('操作面板'))
        acct_row = QWidget()
        acct_l = QHBoxLayout(acct_row)
        acct_l.setContentsMargins(0, 6, 0, 6)
        acct_l.setSpacing(12)
        acct_lb = QLabel('当前账号')
        acct_lb.setObjectName('CardLabel')
        acct_lb.setMinimumWidth(72)
        self._email_label = QLabel('点击「获取账号并登录」获取')
        self._email_label.setStyleSheet('font-size: 13px; font-weight: 600; color: #1e293b;background: transparent; border: none;')
        self._status_badge = StatusBadge('未登录', active=False)
        acct_l.addWidget(acct_lb)
        acct_l.addWidget(self._email_label, 1)
        acct_l.addWidget(self._status_badge)
        panel.add_widget(acct_row)
        action_w = QWidget()
        action_l = QHBoxLayout(action_w)
        action_l.setContentsMargins(0, 6, 0, 4)
        action_l.setSpacing(12)
        self._total_label = self._quota_chip('总额度', '—', '#2563eb')
        self._remain_label = self._quota_chip('剩余', '—', '#059669')
        action_l.addWidget(self._total_label)
        action_l.addWidget(self._remain_label)
        action_l.addStretch()
        self._refresh_btn = self._action_button('获取账号并登录', 'qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #4f46e5, stop:1 #6366f1)', 'qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #4338ca, stop:1 #4f46e5)', '#3730a3', self._on_refresh_cursor)
        self._refresh_btn.setMinimumHeight(38)
        self._refresh_btn.setMaximumHeight(38)
        self._refresh_btn.setToolTip('获取一个新账号并登录，点一下就能解决 too many / 受限问题。')
        self._reset_btn = self._action_button('重置机器码', 'qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #dc2626, stop:1 #ef4444)', 'qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #b91c1c, stop:1 #dc2626)', '#991b1b', self._on_reset_machine_code)
        self._reset_btn.setMinimumHeight(38)
        self._reset_btn.setMaximumHeight(38)
        self._reset_btn.setToolTip('出现「Too many free trial accounts used on this machine」时点这里，重置设备指纹即可解决（必要时会自动重启 Cursor，请先保存代码）。')
        self._reset_btn.setParent(action_w)
        action_l.addWidget(self._refresh_btn)
        action_l.addWidget(self._reset_btn)
        panel.add_widget(action_w)
        self._too_many_hint_text = ''
        self._too_many_hint = QLabel('')
        self._too_many_hint.setWordWrap(True)
        self._too_many_hint.setStyleSheet('color:#b91c1c; font-size:12px; font-weight:600; background:#fef2f2; border:1px solid #fecaca; border-radius:10px; padding:9px 12px; margin:4px 0 0 0;')
        self._too_many_hint.setVisible(False)
        panel.add_widget(self._too_many_hint)
        diag_row = QWidget()
        diag_l = QHBoxLayout(diag_row)
        diag_l.setContentsMargins(0, 4, 0, 0)
        diag_l.setSpacing(8)
        diag_l.addStretch()
        self._diag_btn = QPushButton('复制诊断报告')
        self._diag_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._diag_btn.setFixedHeight(24)
        self._diag_btn.setToolTip('出问题时点这里 → 报告已自动复制到剪贴板，把内容粘贴发给客服。\n邮箱 / Token / 机器 ID 均已脱敏，可放心发送。')
        self._diag_btn.setStyleSheet('QPushButton { background: transparent; color: #64748b;  border: 1px solid #cbd5e1; border-radius: 6px;  font-size: 11px; padding: 0 10px; }QPushButton:hover { background: #f1f5f9; color: #334155;  border-color: #94a3b8; }')
        self._diag_btn.clicked.connect(self._on_copy_diagnostic_report)
        diag_l.addWidget(self._diag_btn)
        diag_row.setVisible(False)
        panel.add_widget(diag_row)
        vbox.addWidget(panel)
        self._inject_panel = inject_panel = Card()
        inject_panel.add_widget(CardHeader('无感换号'))
        inject_desc = QLabel('注入 Cursor 后，换号无需重启，自动热替换 Token。')
        inject_desc.setStyleSheet('color: #64748b; font-size: 12px; padding: 2px 0 4px 0; background: transparent; border: none;')
        inject_desc.setWordWrap(True)
        inject_panel.add_widget(inject_desc)
        inject_row1 = QWidget()
        ir1 = QHBoxLayout(inject_row1)
        ir1.setContentsMargins(0, 2, 0, 2)
        ir1.setSpacing(10)
        inject_lb = QLabel('注入状态')
        inject_lb.setObjectName('CardLabel')
        inject_lb.setMinimumWidth(64)
        self._inject_badge = StatusBadge('检测中', active=False)
        ir1.addWidget(inject_lb)
        ir1.addWidget(self._inject_badge)
        ir1.addStretch()
        self._inject_btn = self._action_button('开启无感换号', 'qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #7c3aed, stop:1 #8b5cf6)', 'qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #6d28d9, stop:1 #7c3aed)', '#5b21b6', self._on_inject_or_restore)
        self._inject_btn.setMinimumHeight(36)
        self._inject_btn.setMaximumHeight(36)
        ir1.addWidget(self._inject_btn)
        inject_panel.add_widget(inject_row1)
        self._inject_update_hint = QLabel('⚠ 无感换号已更新，请点「重新开启无感换号」并重启 Cursor 后生效。')
        self._inject_update_hint.setStyleSheet('color: #b45309; font-size: 12px; padding: 6px 10px; margin: 2px 0; background: #fffbeb; border: 1px solid #fcd34d; border-radius: 8px;')
        self._inject_update_hint.setWordWrap(True)
        self._inject_update_hint.setVisible(False)
        inject_panel.add_widget(self._inject_update_hint)
        self._seamless_limit_hint = QLabel('若换号成功但对话仍提示 limit：请先新开 Agent 对话；仍不行请点「关闭无感换号」，再点「获取账号并登录」。')
        self._seamless_limit_hint.setWordWrap(True)
        self._seamless_limit_hint.setStyleSheet('color: #475569; font-size: 11px; padding: 8px 10px; margin: 2px 0; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; line-height: 1.55;')
        self._seamless_limit_hint.setVisible(False)
        inject_panel.add_widget(self._seamless_limit_hint)
        auto_row = QWidget()
        ar = QHBoxLayout(auto_row)
        ar.setContentsMargins(0, 2, 0, 2)
        ar.setSpacing(10)
        self._auto_switch_cb = QCheckBox('额度用尽时自动换号')
        self._auto_switch_cb.setEnabled(False)
        self._auto_switch_cb.toggled.connect(self._on_toggle_auto_switch)
        ar.addWidget(self._auto_switch_cb, 1)
        self._auto_row = auto_row
        auto_row.setVisible(False)
        inject_panel.add_widget(auto_row)
        vbox.addWidget(inject_panel)
        threading.Thread(target=self._bg_init_inject_status, daemon=True).start()
        self._guide_panel = SectionPanel('使用说明')
        self._guide_label = QLabel('')
        self._guide_label.setStyleSheet('color: #64748b; font-size: 13px; padding: 4px 0 8px 0; background: transparent; border: none; line-height: 1.6;')
        self._guide_label.setWordWrap(True)
        self._guide_panel.add_body_widget(self._guide_label)
        self._guide_panel.setVisible(False)
        vbox.addWidget(self._guide_panel)
        vbox.addStretch()
        scroll.setWidget(body)
        self._page_stack.addWidget(scroll)
        self._page_stack.setCurrentIndex(0)
        outer.addWidget(self._page_stack)
    def showEvent(self, event: QShowEvent):
        super().showEvent(event)
        now = time.monotonic()
        if now - self._last_refresh_ts > 60:
            self._last_refresh_ts = now
            self._refresh_all()
        self._ensure_mini_float()
    def _refresh_all(self):
        """进入页面时拉取设备完整状态，刷新账号、额度、历史、注入状态。"""
        threading.Thread(target=self._bg_refresh_all, daemon=True).start()
    def _resolve_seamless_key(self) -> str:
        sys_name = platform.system()
        if sys_name == 'Windows':
            return 'windows'
        else:
            if sys_name == 'Darwin':
                arch = platform.machine().lower()
                return 'mac_arm' if 'arm' in arch else 'mac_intel'
            else:
                return 'linux'
    def _bg_check_seamless_config(self):
        if self._FORCE_LOCAL_SEAMLESS:
            self._seamless_enabled = True
            from core.seamless_server import set_seamless_disabled
            set_seamless_disabled(False)
            self._bg_check_auto_switch_config()
            return None
        else:
            try:
                cfg = self.api.get_seamless_switch_config()
                key = self._resolve_seamless_key()
                val = cfg.get(key, True)
                if isinstance(val, str):
                    self._seamless_enabled = val.lower() not in ['false', '0', '']
                else:
                    self._seamless_enabled = bool(val)
            except Exception:
                self._seamless_enabled = True
            from core.seamless_server import set_seamless_disabled
            set_seamless_disabled(not self._seamless_enabled)
            self._bg_check_auto_switch_config()
    def _bg_check_auto_switch_config(self):
        # irreducible cflow, using cdg fallback
        """拉取「自动换号」服务端总开关（per 平台）。缺省视为允许。\n\n        关闭后：注入端收不到 auto_switch、各端点兜底拒绝，客户端隐藏开关。\n        """
        # ***<module>.CursorPage._bg_check_auto_switch_config: Failure: Compilation Error
        allowed = True
        try:
            cfg = self.api.get_auto_switch_config()
            key = self._resolve_seamless_key()
            val = cfg.get(key, True)
            if isinstance(val, str):
                allowed = val.lower() not in ['false', '0', '']
            else:
                allowed = bool(val)
        except Exception:
            allowed = True
        self._auto_switch_allowed = allowed
        try:
            from core.seamless_server import set_auto_switch_server_allowed
            set_auto_switch_server_allowed(allowed)
        except Exception:
            pass
        try:
            pct = self.api.get_auto_switch_percent()
            if pct is not None:
                from core.seamless_server import set_usage_limit_pct
                set_usage_limit_pct(pct)
        except Exception:
            return None
    def _bg_load_seamless_and_apply(self):
        try:
            self._bg_check_seamless_config()
            QMetaObject.invokeMethod(self, '_apply_seamless_visibility', Qt.ConnectionType.QueuedConnection)
        except RuntimeError:
            return None
    @Slot()
    def _apply_seamless_visibility(self):
        self._inject_panel.setVisible(self._seamless_enabled)
        self._sync_auto_switch_cb(getattr(self, '_last_injected', False))
    def _bg_refresh_all(self):
        try:
            self._bg_check_seamless_config()
            try:
                self._too_many_hint_text = self.api.get_cursor_too_many_hint(timeout=8)
            except Exception:
                pass
            r = self.api.init_device()
            self._refresh_all_result = r
            QMetaObject.invokeMethod(self, '_apply_refresh_all', Qt.ConnectionType.QueuedConnection)
            self._bg_init_inject_status()
            self._bg_detect_install()
        except RuntimeError:
            return None
        try:
            from core.cursor_process import disable_cursor_auto_update
            disable_cursor_auto_update()
        except Exception:
            return None
    @Slot()
    def _apply_refresh_all(self):
        r = getattr(self, '_refresh_all_result', None)
        if r is None:
            return None
        else:
            if r.get('success'):
                data = r.get('data') or {}
                if data.get('banned') or not data.get('activated'):
                    self._show_not_activated()
                    return None
                else:
                    self._page_stack.setCurrentIndex(1)
                    self._refresh_btn.setEnabled(True)
                    self._reset_btn.setEnabled(True)
                    self._inject_panel.setVisible(self._seamless_enabled)
                    email = self._read_local_cursor_email() or self._qt_str(data.get('email', ''))
                    if email:
                        self._current_email = email
                        self._email_label.setText(email)
                        self._status_badge.update_status('已登录', True)
                    else:
                        self._current_email = ''
                        self._email_label.setText('点击「获取账号并登录」获取')
                        self._status_badge.update_status('未登录', False)
                    self._apply_quota_from_data(data)
    @staticmethod
    def _read_local_cursor_email() -> str:
        """从 Cursor 本地 SQLite（state.vscdb）读取真实登录邮箱。"""
        try:
            from core.cursor_auth import CursorAuthManager, sqlite_value_to_str
            return sqlite_value_to_str(CursorAuthManager().get_email())
        except Exception:
            return ''
    @staticmethod
    def _qt_str(value) -> str:
        """API / SQLite 字段统一转 str，避免 QLabel.setText(bytes) 崩溃。"""
        from core.cursor_auth import sqlite_value_to_str
        return sqlite_value_to_str(value)
    @Slot(str)
    def _on_auto_switched(self, email: str):
        """无感换号自动切换后更新 UI"""
        self._current_email = self._qt_str(email)
        self._email_label.setText(self._current_email)
        self._status_badge.update_status('已登录', True)
    @Slot()
    def _on_inject_account_applied(self):
        """注入后写完 Cursor 本地 DB，回到主线程刷新当前账号显示"""
        local = self._read_local_cursor_email()
        if local:
            self._current_email = local
        if self._current_email:
            self._email_label.setText(self._current_email)
            self._status_badge.update_status('已登录', True)
        self._refresh_inject_status()
        try:
            self._fetch_quota()
        except Exception:
            return None
    def _show_not_activated(self):
        """设备未激活/封禁/过期时显示空状态页面。"""
        self._current_email = ''
        self._current_token = ''
        self._current_pwd = ''
        self._page_stack.setCurrentIndex(0)
    def _ensure_mini_float(self):
        if self._mini_float is not None:
            return None
        else:
            from ui.cursor_mini_float import CursorMiniFloatWindow
            parent = self.window()
            self._mini_float = CursorMiniFloatWindow(parent)
            self._mini_float.swap_clicked.connect(lambda: self._on_refresh_cursor(from_float=True))
            self._mini_float.reset_clicked.connect(lambda: self._on_reset_machine_code(from_float=True))
            self._mini_float.closed_by_user.connect(self._on_mini_float_closed)
    def _sync_mini_float_buttons(self):
        if not self._mini_float:
            return None
        else:
            self._mini_float.set_actions_enabled(self._refresh_btn.isEnabled(), self._reset_btn.isEnabled())
    def _restore_main_window(self):
        mw = self.window()
        if mw:
            mw.show()
            mw.raise_()
            mw.activateWindow()
    def _on_mini_float_closed(self):
        """仅浮窗 × 关闭时恢复主界面。"""
        self._restore_main_window()
    def _hide_mini_float_for_modal(self):
        """换号/重置前收起浮窗；需先恢复主窗口以便确认框与流程可操作。"""
        if self._mini_float and self._mini_float.isVisible():
                self._mini_float.hide()
        self._restore_main_window()
    def _on_toggle_mini_float(self):
        self._ensure_mini_float()
        if self._mini_float.isVisible():
            return None
        else:
            self._sync_mini_float_buttons()
            self._mini_float.show_at_screen_top()
            mw = self.window()
            if mw:
                mw.hide()
    @staticmethod
    def _action_button(text, bg, hover, pressed, slot):
        # ***<module>.CursorPage._action_button: Failure: Different bytecode
        btn = QPushButton(text)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(46)
        btn.setStyleSheet(f'QPushButton {{ background: {bg}; color: #fff; border: none; border-radius: 14px; font-size: 14px; font-weight: 700; padding: 0 32px; letter-spacing: 0.3px; }} QPushButton:hover {{ background: {hover}; }} QPushButton:pressed {{ background: {pressed}; }} QPushButton:disabled {{ background: #94a3b8; }}')
        btn.clicked.connect(slot)
        return btn
    @staticmethod
    def _quota_chip(label: str, value: str, color: str) -> QFrame:
        # ***<module>.CursorPage._quota_chip: Failure: Different bytecode
        chip = QFrame()
        chip.setStyleSheet(f'QFrame {{ background: {color}0f; border: 1.5px solid {color}26; border-radius: 12px; }}')
        row = QHBoxLayout(chip)
        row.setContentsMargins(15, 9, 17, 9)
        row.setSpacing(9)
        lbl = QLabel(label)
        lbl.setStyleSheet(f'color: {color}; font-size: 12px; font-weight: 600; background: transparent; border: none;')
        val = QLabel(value)
        val.setObjectName('quota_value')
        val.setStyleSheet(f'color: {color}; font-size: 16px; font-weight: 800; background: transparent; border: none;')
        row.addWidget(lbl)
        row.addWidget(val)
        return chip
    def _update_quota_chip(self, chip: QFrame, value: str):
        val_label = chip.findChild(QLabel, 'quota_value')
        if val_label:
            val_label.setText(value)
    def _apply_quota_from_data(self, data: dict):
        """根据 data 中的 unlimited / sum_count / over_count 更新额度显示。"""
        if data.get('unlimited'):
            self._update_quota_chip(self._total_label, '∞')
            self._update_quota_chip(self._remain_label, '∞')
        else:
            total = data.get('sum_count')
            remain = data.get('over_count')
            if total is not None:
                self._update_quota_chip(self._total_label, str(total))
            if remain is not None:
                self._update_quota_chip(self._remain_label, str(remain))
    def set_guide(self, text: str | None):
        """Show or hide the usage guide section."""
        if text:
            self._guide_label.setText(text)
            self._guide_panel.setVisible(True)
        else:
            self._guide_panel.setVisible(False)
    def _do_show_msg(self, kind: str, title: str, msg: str):
        if self._from_float and self._mini_float and self._mini_float.isVisible():
            display = msg if msg and msg!= title else title
            self._mini_float.show_result(display, kind == 'info')
        else:
            if kind == 'info':
                QMessageBox.information(self, title, msg)
            else:
                QMessageBox.warning(self, title, msg)
    def _emit_info(self, title: str, msg: str):
        self._show_msg.emit('info', title, msg)
    def _emit_warn(self, title: str, msg: str):
        self._show_msg.emit('warn', title, msg)
    @Slot(str)
    def _do_show_app_mgmt_dialog(self, raw_msg: str):
        """macOS「App 管理」TCC 拦截时的专属引导弹窗。\n\n        与普通 ``_do_show_msg`` 的区别：\n          * 带「打开系统设置」按钮，点击后直接跳到 Privacy & Security 面板，\n            省去用户找路径\n          * 主/副文本拆开渲染，QMessageBox 在 macOS 上有 Title / Informative 两栏，\n            视觉层次更清晰\n          * mini-float 状态下退化成简短提示，避免遮挡\n\n        ``raw_msg`` 来自 :func:`core.cursor_patch._macos_app_mgmt_blocked_msg`，\n        约定格式：``[APP_MGMT_BLOCKED]\\n<main>\\n--\\n<info>``\n        """
        from core import cursor_patch
        prefix = cursor_patch.APP_MGMT_BLOCKED_PREFIX
        body = raw_msg[len(prefix):].lstrip('\n').strip() if raw_msg.startswith(prefix) else raw_msg
        parts = body.split('\n--\n', 1)
        main_text = parts[0].strip()
        info_text = parts[1].strip() if len(parts) > 1 else ''
        if self._from_float and self._mini_float and self._mini_float.isVisible():
            self._mini_float.show_result('需开启系统设置「App 管理」权限', False)
            return None
        else:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle('需要授权「App 管理」权限')
            box.setText(main_text)
            if info_text:
                box.setInformativeText(info_text)
            open_btn = box.addButton('打开系统设置', QMessageBox.AcceptRole)
            box.addButton('稍后处理', QMessageBox.RejectRole)
            box.setDefaultButton(open_btn)
            box.exec()
            if box.clickedButton() is open_btn:
                self._open_macos_app_management_pane()
    @staticmethod
    def _open_macos_app_management_pane():
        # irreducible cflow, using cdg fallback
        """打开 macOS「系统设置 → 隐私与安全性 → App 管理」面板。\n\n        URL scheme 各版本兼容性：\n          * macOS 13 (Ventura) 及之前：``com.apple.preference.security?Privacy_AppBundles``\n          * macOS 14+ (Sonoma/Sequoia)：上面这条 URL 也仍然可用（Apple 保留了兼容跳转）\n          * 万一两个都不灵 → 退而求其次只打开「隐私与安全性」一级页面，让用户自己点\n        """
        # ***<module>.CursorPage._open_macos_app_management_pane: Failure: Compilation Error
        import subprocess
        candidates = ['x-apple.systempreferences:com.apple.preference.security?Privacy_AppBundles', 'x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_AppBundles', 'x-apple.systempreferences:com.apple.preference.security']
        for url in candidates:
            try:
                r = subprocess.run(['open', url], capture_output=True, text=True, timeout=5)
                if r.returncode == 0:
                    return
            except Exception as e:
                print(f'[ResetMachine] 打开「{url}」失败: {e}')
        print('[ResetMachine] 全部 URL scheme 均失败，请手动打开「系统设置 → 隐私与安全性 → App 管理」')
    def _thread_exit_cursor_or_warn(self) -> bool:
        from core.cursor_process import exit_cursor
        if not exit_cursor(timeout=8):
            self._emit_warn('关闭 Cursor 失败', 'Cursor 进程未能正常退出，请手动关闭后重试。')
            return False
        else:
            return True
    def _thread_exit_cursor_soft(self) -> bool:
        """尝试关闭 Cursor，返回是否成功；**失败不弹窗**。\n\n        供「注入 / 重新注入 / 还原」路径降级使用：这些操作只是改写\n        workbench.desktop.main.js / main.js，本来就要重启 Cursor 才生效，\n        自动关闭只是顺手。关不掉时不该中止整个流程、弹\"关闭失败\"死胡同，\n        而应照常写入补丁，再提示用户手动重启 Cursor。\n        """
        from core.cursor_process import exit_cursor
        try:
            return exit_cursor(timeout=8)
        except Exception as e:
            print(f'[Inject] soft exit cursor failed: {e}')
            return False
    def _thread_reset_machine_or_warn(self) -> bool:
        from core.machine_reset import MachineIDResetter
        resetter = MachineIDResetter()
        ok = False
        try:
            ok = resetter.reset()
        except Exception as e:
            print(f'[CursorPage] reset() 异常: {e}')
        if not ok:
            print('[CursorPage] 机器标识重置失败，跳过此步骤继续登录')
        else:
            try:
                from core.seamless_server import publish_machine_ids
                publish_machine_ids(resetter.last_ids)
            except Exception as e:
                print(f'[CursorPage] publish machineIds failed (ignored): {e}')
        diag = dict(resetter.last_diagnostics or {})
        diag['reset_ok'] = bool(ok)
        self._maybe_warn_uac_skipped(diag)
        self._last_reset_ids = resetter.last_ids or {}
        self._maybe_warn_pollution_cleaned(diag)
        return True
    @staticmethod
    def _diag_warn_pref_path() -> str:
        d = os.path.join(os.path.expanduser('~'), '.wuxian-assistant')
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, 'diag_warn_throttle.json')
    @classmethod
    def _diag_warn_should_emit(cls, key: str, ttl_seconds: int=86400) -> bool:
        """key 形如 \'uac_skipped\' / \'pollution_cleaned\'。返回 True 时调用方应弹窗，\n        函数内部已记账。同一 key 在 ttl_seconds 内只会返回 True 一次。\n\n        节流目的：UAC 反复拒绝是用户主动选择，反复弹提示反而是噪音；污染清理\n        提示对同一台机器一次足够。\n        """
        import json as _json
        import time as _t
        path = cls._diag_warn_pref_path()
        try:
            with open(path, 'r', encoding='utf-8') as f:
                store = _json.load(f) or {}
        except (FileNotFoundError, _json.JSONDecodeError, OSError):
            store = {}
        last = store.get(key, 0)
        now = _t.time()
        if now - last < ttl_seconds:
            return False
        else:
            store[key] = now
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    _json.dump(store, f)
            except OSError:
                pass
            return True
    def _maybe_warn_uac_skipped(self, diag: dict):
        """HKLM 系统级 MachineGuid 写入失败 → 仅记日志，不再弹窗打扰用户。\n\n        Windows 限定。这一步是 best-effort，只对极少数「too many free trial\n        accounts」设备指纹场景有用；绝大多数用户碰到的是账号额度 limit，根本不\n        需要它。而且：标准用户账号无法写 HKLM，「以管理员身份运行」对没有管理员\n        凭据的机器也无效。因此失败时静默跳过，避免满屏技术术语（PowerShell 返回码\n        等）吓到普通用户。诊断信息仍保留在 diagnostics 中，需要时可在诊断报告查看。\n        """
        # ***<module>.CursorPage._maybe_warn_uac_skipped: Failure: Different control flow
        if sys.platform!= 'win32':
            return None
        else:
            sg = (diag or {}).get('system_guid') or {}
            if sg.get('attempted') and sg.get('ok'):
                return None
            else:
                detail = sg.get('detail', '') or '原因未知'
                print(f'[ResetMachine] 系统级 MachineGuid 未更新（已静默跳过）: {detail}')
    def _maybe_warn_pollution_cleaned(self, diag: dict):
        """检测到外部工具污染 storage.json（如 cursor-auto-icloud 把 authId 当 machineId）。\n\n        清掉之后弹一次提示让用户知道发生了什么，避免下次还是用那个工具又污染回来。\n        24h 内只弹一次。\n        """
        if not (diag or {}).get('polluted_before'):
            return None
        else:
            if not self._diag_warn_should_emit('pollution_cleaned', ttl_seconds=86400):
                return None
            else:
                tip = '检测到其他换号 / 解锁工具留下的冲突数据，已自动清理。\n\n建议：不要和其他同类工具同时使用，否则容易出问题。'
                self._emit_warn('已自动清理', tip)
    def _thread_update_auth_or_warn(self, email: str, token: str) -> bool:
        from core.cursor_auth import CursorAuthManager
        auth = CursorAuthManager()
        if not auth.db_exists():
            self._emit_warn('写入失败', '未检测到 Cursor 本地数据，请确认已安装并至少启动过一次 Cursor。')
            return False
        else:
            if not auth.update_auth(email, token, token):
                self._emit_warn('写入失败', '登录凭证写入失败，请确认 Cursor 已完全退出后重试。')
                return False
            else:
                return True
    def _thread_clear_cache(self) -> bool:
        from core.cursor_process import clear_cursor_cache
        clear_cursor_cache()
        return True
    def _thread_deep_clean_storage(self) -> bool:
        """深度清理 Cursor 网页存储（Local/Session Storage、IndexedDB 等）。\n\n        ⚠ 只能在 Cursor 已关闭后调用（完整模式路径）。清掉这些 LevelDB 残留能让\n        设备在服务端更像\"全新机器\"，降低 too-many / trial-limit 复发。best-effort，\n        失败不阻断换号主流程。\n        """
        try:
            from core.cursor_process import clear_cursor_trial_storage
            clear_cursor_trial_storage()
        except Exception as e:
            print(f'[DeepClean] 网页存储清理失败（已忽略）: {e}')
        return True
    def _thread_open_cursor_or_warn(self, after_inject: bool=False) -> bool:
        from core.cursor_process import open_cursor
        return open_cursor(after_inject=after_inject)
    @staticmethod
    def _is_seamless_ready() -> bool:
        try:
            from core.seamless_switch import is_seamless_ready
            return is_seamless_ready()
        except Exception:
            return False
    def _refresh_inject_status(self):
        """刷新注入状态指示"""
        injected = False
        stale = False
        try:
            from core.cursor_injector import CursorInjector
            injector = CursorInjector()
            if not injector.is_available():
                self._inject_badge.update_status('未检测到', False)
                self._inject_btn.setText('开启无感换号')
                self._inject_btn.setEnabled(True)
            else:
                if injector.is_injected():
                    injected = True
                    stale = injector.is_stale()
                    if stale:
                        self._inject_badge.update_status('需更新', False)
                        self._inject_btn.setText('重新开启无感换号')
                    else:
                        self._inject_badge.update_status('已注入', True)
                        self._inject_btn.setText('关闭无感换号')
                    self._inject_btn.setEnabled(True)
                else:
                    self._inject_badge.update_status('未开启', False)
                    self._inject_btn.setText('开启无感换号')
                    self._inject_btn.setEnabled(True)
        except Exception:
            self._inject_badge.update_status('检测失败', False)
            self._inject_btn.setEnabled(True)
        self._inject_stale = bool(injected and stale)
        if hasattr(self, '_inject_update_hint'):
            self._inject_update_hint.setVisible(self._inject_stale)
        if hasattr(self, '_seamless_limit_hint'):
            self._seamless_limit_hint.setVisible(bool(injected))
        self._update_too_many_hint(injected, stale)
        self._sync_auto_switch_cb(injected)
    def _sync_auto_switch_cb(self, injected: bool):
        """自动换号已默认开启、无手动开关：UI 行始终隐藏。\n\n        只要服务端允许，就把本地偏好强制为开启（幂等，覆盖历史关闭过的用户）；\n        服务端关闭时不动偏好——生效态 = 偏好 且 服务端允许，仍会被服务端拦下。\n        """
        self._last_injected = bool(injected)
        row = getattr(self, '_auto_row', None)
        if row is not None:
            row.setVisible(False)
        cb = getattr(self, '_auto_switch_cb', None)
        if cb is None:
            return None
        else:
            try:
                from core.seamless_server import is_auto_switch_server_allowed, set_auto_switch_enabled
                allowed = is_auto_switch_server_allowed()
                if allowed:
                    set_auto_switch_enabled(True)
            except Exception:
                allowed = True
            cb.blockSignals(True)
            cb.setChecked(bool(allowed))
            cb.setEnabled(False)
            cb.blockSignals(False)
    def _on_toggle_auto_switch(self, checked: bool):
        """用户切换「自动换号」开关 → 持久化并即时下发给注入端。"""
        try:
            from core.seamless_server import set_auto_switch_enabled
            set_auto_switch_enabled(checked)
        except Exception as e:
            QMessageBox.warning(self, '设置失败', f'无法保存自动换号开关：{e}')
    def _on_show_error_faq(self):
        """点击「常见错误对照」：后台拉取列表后弹窗展示（后台管理可配置）。"""
        self._faq_btn.setEnabled(False)
        self._faq_btn.setText('加载中...')
        threading.Thread(target=self._bg_load_error_faq, daemon=True).start()
    def _bg_load_error_faq(self):
        try:
            self._faq_items = self.api.get_error_faq(timeout=8)
        except Exception:
            self._faq_items = []
        QMetaObject.invokeMethod(self, '_show_error_faq_dialog', Qt.ConnectionType.QueuedConnection)
    @Slot()
    def _show_error_faq_dialog(self):
        self._faq_btn.setEnabled(True)
        self._faq_btn.setText('❓  常见错误对照')
        raw = getattr(self, '_faq_items', None) or []
        items = []
        for it in raw:
            if not isinstance(it, dict):
                continue
            else:
                q = str(it.get('q') or it.get('question') or '').strip()
                a = str(it.get('a') or it.get('answer') or '').strip()
                if not q and (not a):
                        continue
                items.append((q, a))
        dlg = QDialog(self)
        dlg.setWindowTitle('常见错误对照')
        dlg.resize(680, 600)
        dlg.setStyleSheet('QDialog{background:#f5f7fa;}')
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QWidget()
        header.setStyleSheet('background:#ffffff;border-bottom:1px solid #eef2f6;')
        hl = QVBoxLayout(header)
        hl.setContentsMargins(22, 18, 22, 16)
        hl.setSpacing(10)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        head = QLabel('常见错误对照')
        head.setStyleSheet('font-size:19px;font-weight:800;color:#0f172a;')
        title_row.addWidget(head)
        count = QLabel(f'{len(items)} 个常见问题')
        count.setStyleSheet('font-size:11px;font-weight:700;color:#4f46e5;background:#eef2ff;border-radius:9px;padding:2px 9px;')
        title_row.addWidget(count)
        title_row.addStretch(1)
        hl.addLayout(title_row)
        search = QLineEdit()
        search.setPlaceholderText('🔍 搜索问题或关键字…')
        search.setClearButtonEnabled(True)
        search.setStyleSheet('QLineEdit{background:#f1f5f9;border:1px solid #e2e8f0;border-radius:9px;padding:8px 12px;font-size:13px;color:#0f172a;}QLineEdit:focus{border:1px solid #4f46e5;background:#ffffff;}')
        if items:
            hl.addWidget(search)
        outer.addWidget(header)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet('QScrollArea{background:transparent;border:none;}')
        body = QWidget()
        body.setStyleSheet('background:transparent;')
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 14, 16, 16)
        bl.setSpacing(10)
        cards = []
        if not items:
            empty = QLabel('暂无常见错误内容。')
            empty.setStyleSheet('color:#94a3b8;font-size:13px;padding:40px 0;')
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            bl.addWidget(empty)
        else:
            for idx, (q, a) in enumerate(items, 1):
                card = QFrame()
                card.setObjectName('faqCard')
                card.setStyleSheet('QFrame#faqCard{background:#ffffff;border:1px solid #e8ecf1;border-radius:12px;}')
                _shadow(card, blur=14, y=3, alpha=10)
                cv = QVBoxLayout(card)
                cv.setContentsMargins(0, 0, 0, 0)
                cv.setSpacing(0)
                head_w = QWidget()
                head_w.setObjectName('faqHead')
                head_w.setCursor(Qt.CursorShape.PointingHandCursor)
                head_w.setStyleSheet('QWidget#faqHead{background:transparent;border:none;}QWidget#faqHead:hover{background:#f8fafc;}')
                hh = QHBoxLayout(head_w)
                hh.setContentsMargins(16, 13, 16, 13)
                hh.setSpacing(9)
                arrow_lbl = QLabel('▸')
                arrow_lbl.setStyleSheet('font-size:14px;font-weight:700;color:#64748b;background:transparent;border:none;')
                q_lbl = QLabel(f'{idx}.  {q}')
                q_lbl.setWordWrap(True)
                q_lbl.setStyleSheet('font-size:14px;font-weight:700;color:#1e293b;background:transparent;border:none;')
                hh.addWidget(arrow_lbl, 0, Qt.AlignmentFlag.AlignTop)
                hh.addWidget(q_lbl, 1)
                cv.addWidget(head_w)
                ans = QLabel(a or '（暂无解决方案）')
                ans.setWordWrap(True)
                ans.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                ans.setStyleSheet('QLabel{font-size:13px;color:#475569;line-height:1.7;padding:4px 18px 15px 32px;background:transparent;border:none;border-top:1px solid #f1f5f9;}')
                ans.setVisible(False)
                cv.addWidget(ans)
                def _toggle(a_lbl=arrow_lbl, qq_lbl=q_lbl, lbl=ans):
                    show = not lbl.isVisible()
                    lbl.setVisible(show)
                    a_lbl.setText('▾' if show else '▸')
                    a_lbl.setStyleSheet('font-size:14px;font-weight:700;background:transparent;border:none;' + ('color:#4f46e5;' if show else 'color:#64748b;'))
                    qq_lbl.setStyleSheet('font-size:14px;font-weight:700;background:transparent;border:none;' + ('color:#4f46e5;' if show else 'color:#1e293b;'))
                head_w.mousePressEvent = lambda _e, f=_toggle: f()
                if idx == 1:
                    _toggle()
                bl.addWidget(card)
                cards.append((card, (q + ' ' + a).lower()))
        bl.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        def _filter(text):
            kw = (text or '').strip().lower()
            for card, hay in cards:
                card.setVisible(kw in hay if kw else True)
        search.textChanged.connect(_filter)
        footer = QWidget()
        footer.setStyleSheet('background:#ffffff;border-top:1px solid #eef2f6;')
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(18, 10, 18, 10)
        tip = QLabel('仍未解决？请联系客服协助处理。')
        tip.setStyleSheet('font-size:12px;color:#94a3b8;')
        fl.addWidget(tip)
        fl.addStretch(1)
        btn = QPushButton('关闭')
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet('QPushButton{background:#4f46e5;color:#ffffff;border:none;border-radius:8px;padding:8px 22px;font-size:13px;font-weight:700;}QPushButton:hover{background:#4338ca;}')
        btn.clicked.connect(dlg.accept)
        fl.addWidget(btn)
        outer.addWidget(footer)
        dlg.exec()
    def _bg_init_inject_status(self):
        """后台预检测注入状态，结果传回 UI 线程刷新"""
        import time
        time.sleep(0.5)
        try:
            from core.cursor_injector import CursorInjector
            injector = CursorInjector()
            self._bg_inject_available = injector.is_available()
            self._bg_inject_injected = injector.is_injected() if self._bg_inject_available else False
            self._bg_inject_stale = injector.is_stale() if self._bg_inject_injected else False
            self._bg_inject_path = injector.js_path
        except Exception:
            self._bg_inject_available = False
            self._bg_inject_injected = False
            self._bg_inject_stale = False
            self._bg_inject_path = None
        try:
            from core import cursor_patch
            st = cursor_patch.collect_status()
            self._bg_patch_ok = bool(st.found and st.version_ok and st.patched)
            self._bg_cursor_stale = bool(cursor_patch.is_running_cursor_stale())
        except Exception:
            self._bg_patch_ok = True
            self._bg_cursor_stale = False
        QMetaObject.invokeMethod(self, '_apply_inject_status', Qt.ConnectionType.QueuedConnection)
    @Slot()
    def _apply_inject_status(self):
        available = getattr(self, '_bg_inject_available', False)
        injected = getattr(self, '_bg_inject_injected', False)
        stale = getattr(self, '_bg_inject_stale', False)
        if not available:
            self._inject_badge.update_status('未检测到', False)
            self._inject_btn.setText('开启无感换号')
            self._inject_btn.setEnabled(True)
        else:
            if injected and stale:
                self._inject_badge.update_status('需更新', False)
                self._inject_btn.setText('重新开启无感换号')
                self._inject_btn.setEnabled(True)
            else:
                if injected:
                    self._inject_badge.update_status('已注入', True)
                    self._inject_btn.setText('关闭无感换号')
                    self._inject_btn.setEnabled(True)
                else:
                    self._inject_badge.update_status('未开启', False)
                    self._inject_btn.setText('开启无感换号')
                    self._inject_btn.setEnabled(True)
        self._inject_stale = bool(available and injected and stale)
        if hasattr(self, '_inject_update_hint'):
            self._inject_update_hint.setVisible(self._inject_stale)
        if hasattr(self, '_seamless_limit_hint'):
            self._seamless_limit_hint.setVisible(bool(available and injected))
        self._patch_effective = getattr(self, '_bg_patch_ok', True)
        self._running_cursor_stale = getattr(self, '_bg_cursor_stale', False)
        self._update_too_many_hint(bool(available and injected), stale)
        self._sync_auto_switch_cb(bool(available and injected))
        self._update_chat_backup_buttons_state()
    def _start_stale_reinject(self) -> None:
        """已确认：关闭 Cursor → 重新注入最新脚本 → 重启。"""
        if self._working:
            QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            self._working = True
            self._inject_btn.setEnabled(False)
            self._inject_btn.setText('开启中...')
            threading.Thread(target=self._do_inject, daemon=True).start()
    def _update_chat_backup_buttons_state(self):
        """根据是否有历史备份，更新「导入历史对话」按钮状态。"""
        btn = getattr(self, '_chat_import_btn', None)
        if btn is None:
            return None
        else:
            try:
                from core.cursor_db_backup import latest_backup
                latest = latest_backup()
            except Exception:
                latest = None
            if latest:
                btn.setEnabled(True)
                btn.setToolTip('查看全部历史备份，选择一份一键恢复。\n需先完全退出 Cursor；恢复后建议再点「获取账号并登录」。')
            else:
                btn.setEnabled(False)
                btn.setToolTip('暂无历史备份，请先点「备份全部对话」。')
    def _on_backup_all_chats(self):
        if self._working:
            QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            self._working = True
            self._chat_backup_btn.setEnabled(False)
            self._chat_import_btn.setEnabled(False)
            threading.Thread(target=self._do_backup_all_chats, daemon=True).start()
    def _do_backup_all_chats(self):
        try:
            from core.cursor_db_backup import backup_all_conversations
            ok, msg = backup_all_conversations()
            if ok:
                QMetaObject.invokeMethod(self, '_on_chat_backup_finished', Qt.ConnectionType.QueuedConnection, Q_ARG(bool, True), Q_ARG(str, msg))
            else:
                QMetaObject.invokeMethod(self, '_on_chat_backup_finished', Qt.ConnectionType.QueuedConnection, Q_ARG(bool, False), Q_ARG(str, msg))
        except Exception as e:
            QMetaObject.invokeMethod(self, '_on_chat_backup_finished', Qt.ConnectionType.QueuedConnection, Q_ARG(bool, False), Q_ARG(str, f'备份异常：{e}'))
    @Slot(bool, str)
    def _on_chat_backup_finished(self, ok: bool, msg: str):
        self._working = False
        self._chat_backup_btn.setEnabled(True)
        self._update_chat_backup_buttons_state()
        if ok:
            self._emit_info('提示', '备份成功')
        else:
            self._emit_warn('备份失败', msg)
    def _on_import_chat_history(self):
        if self._working:
            QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            try:
                from core.cursor_db_backup import list_backups
                backups = list_backups()
            except Exception:
                backups = []
            if not backups:
                self._emit_warn('无法恢复', '没有找到历史备份，请先点「备份全部对话」。')
                return None
            else:
                dlg = _ChatBackupListDialog(backups, self)
                if dlg.exec()!= QDialog.DialogCode.Accepted or not dlg.chosen_filename:
                    return None
                else:
                    self._working = True
                    self._chat_backup_btn.setEnabled(False)
                    self._chat_import_btn.setEnabled(False)
                    filename = dlg.chosen_filename
                    threading.Thread(target=self._do_import_chat_history, args=(filename,), daemon=True).start()
    def _do_import_chat_history(self, filename: str):
        ok = False
        msg = ''
        try:
            from core.cursor_db_backup import import_conversation_backup
            from core.cursor_process import exit_cursor, open_cursor, _is_cursor_running
            if _is_cursor_running():
                if not exit_cursor(timeout=10):
                    msg = '无法关闭 Cursor，请手动完全退出后再试。'
                else:
                    ok, msg = import_conversation_backup(filename)
            else:
                ok, msg = import_conversation_backup(filename)
            if ok and (not open_cursor()):
                    msg = '恢复成功，但未能自动启动 Cursor，请手动打开。'
        except Exception as e:
            msg = f'恢复异常：{e}'
        QMetaObject.invokeMethod(self, '_on_chat_import_finished', Qt.ConnectionType.QueuedConnection, Q_ARG(bool, ok), Q_ARG(str, msg))
    @Slot(bool, str)
    def _on_chat_import_finished(self, ok: bool, msg: str):
        self._working = False
        self._chat_backup_btn.setEnabled(True)
        self._update_chat_backup_buttons_state()
        if ok:
            if '未能自动启动' in msg:
                self._emit_info('恢复成功', msg)
            else:
                self._emit_info('恢复成功', '对话已恢复，Cursor 已自动启动。')
        else:
            self._emit_warn('恢复失败', msg)
    def _update_too_many_hint(self, injected: bool, stale: bool):
        """too many / 受限引导。\n\n        原则（用户明确要求）：**绝不在此引导用户去「注入 / 重新注入」**——注入即进入\n        无感换号模式，而无感换号在\"补丁没在运行进程里生效\"等场景下并不可靠，且 Linux\n        上注入还需 sudo 权限容易失败。最稳的解法始终是点「获取账号并登录」（未注入 /\n        运行进程陈旧时会自动重启 Cursor 生成新指纹）。\n\n        * 无感换号完全正常（已注入、不需更新、补丁生效、运行进程不陈旧）→ 隐藏提示\n          （too many 会被自动处理，无需手动）；\n        * 其余任何情况 → 统一引导点「获取账号并登录」即可解决，不提注入。\n        """
        hint = getattr(self, '_too_many_hint', None)
        if hint is None:
            return None
        else:
            patch_ok = bool(getattr(self, '_patch_effective', True))
            cursor_stale = bool(getattr(self, '_running_cursor_stale', False))
            seamless_ok = bool(injected) and (not bool(stale)) and patch_ok and (not cursor_stale)
            if seamless_ok:
                hint.setVisible(False)
            else:
                text = (getattr(self, '_too_many_hint_text', '') or '').strip()
                if not text:
                    hint.setVisible(False)
                else:
                    hint.setText(text)
                    hint.setVisible(True)
    def _on_inject_or_restore(self):
        if self._working:
            QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            from core.cursor_injector import CursorInjector
            injector = CursorInjector()
            if not injector.is_available():
                QMessageBox.warning(self, '未找到 Cursor', '未检测到 Cursor 安装，请确认：\n\n1. Cursor 已正确安装\n2. Cursor 至少启动过一次')
                return None
            else:
                if injector.is_injected() and injector.is_stale():
                    reply = QMessageBox.question(self, '确认重新开启无感换号', '检测到无感换号已更新，将重新注入最新版本。\n\n需要先关闭 Cursor，注入后重新启动即可生效。\n请确保当前代码已保存！', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                    if reply!= QMessageBox.StandardButton.Yes:
                        return None
                    else:
                        self._start_stale_reinject()
                else:
                    if injector.is_injected():
                        reply = QMessageBox.question(self, '确认关闭无感换号', '将还原 Cursor 到未注入状态，无感换号功能将不可用。\n\n需要先关闭 Cursor，还原后重新启动。\n请确保当前代码已保存！', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                        if reply!= QMessageBox.StandardButton.Yes:
                            return None
                        else:
                            self._working = True
                            self._inject_btn.setEnabled(False)
                            self._inject_btn.setText('关闭中...')
                            threading.Thread(target=self._do_restore_inject, daemon=True).start()
                            return None
                    else:
                        reply = QMessageBox.question(self, '确认开启无感换号', '将注入 Cursor 以启用无感换号功能。\n\n需要先关闭 Cursor，注入后重新启动。\n注入后所有换号操作将不再需要重启 Cursor。\n\n⚠ 开启后本软件需在后台保持运行，\n关闭窗口会自动最小化到系统托盘。\n\n请确保当前代码已保存！', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                        if reply!= QMessageBox.StandardButton.Yes:
                            return None
                        else:
                            self._working = True
                            self._inject_btn.setEnabled(False)
                            self._inject_btn.setText('开启中...')
                            threading.Thread(target=self._do_inject, daemon=True).start()
    def _do_inject(self):
        # irreducible cflow, using cdg fallback
        # ***<module>.CursorPage._do_inject: Failure: Compilation Error
        try:
            cursor_closed = self._thread_exit_cursor_soft()
            from core.cursor_injector import CursorInjector
            injector = CursorInjector()
            if injector.is_injected():
                injector.restore()
                print('[Inject] Restored before re-inject for clean state')
            ok, msg = injector.inject()
            if not ok:
                self._emit_warn('注入失败', msg)
                return
            self._silent_patch_cursor_fingerprint()
            self._thread_clear_cache()
            login_tip = ''
            email = ''
            token = ''
            try:
                r = self.api.get_credentials()
                if r.get('success'):
                    data = r.get('data') or {}
                    email = data.get('email', '') or ''
                    token = data.get('token', '') or ''
                else:
                    login_tip = f"\n\n⚠ 获取账号失败：{r.get('message', '服务器未返回有效数据')}"
            except Exception as e:
                print(f'[Inject] get_credentials error: {e}')
                login_tip = f'\n\n⚠ 获取账号异常：{e}'
            if email and token:
                if not self._thread_reset_machine_or_warn():
                    return
                if not self._thread_update_auth_or_warn(email, token):
                    return
                try:
                    from core.seamless_switch import seamless_switch
                    seamless_switch(email, token, do_reset=False)
                except Exception as e:
                    print(f'[Inject] seamless_switch error: {e}')
                self._current_email = email
                login_tip = f'\n\n已自动登录账号: {email}'
                QMetaObject.invokeMethod(self, '_on_inject_account_applied', Qt.ConnectionType.QueuedConnection)
            if not login_tip:
                from core.seamless_server import write_state
                write_state({'config': {'enabled': True}, 'accessToken': '', 'refreshToken': '', 'email': '', 'is_new': False, 'machineIds': {}})
            if cursor_closed:
                self._thread_open_cursor_or_warn(after_inject=True)
                restart_tip = ''
            else:
                restart_tip = '请手动退出 Cursor 再重新打开，开启才会生效。\n\n'
            self._emit_info('开启成功', f'{login_tip}\n\n{restart_tip}无感换号需要本软件在后台运行，\n关闭窗口会最小化到托盘，请不要完全退出软件。')
        except Exception as e:
            self._emit_warn('注入失败', f'操作异常: {e}')
        finally:
            self._working = False
            QMetaObject.invokeMethod(self, '_on_inject_btn_restore', Qt.ConnectionType.QueuedConnection)
    def _do_restore_inject(self):
        try:
            cursor_closed = self._thread_exit_cursor_soft()
            from core.cursor_injector import CursorInjector
            injector = CursorInjector()
            ok, msg = injector.restore()
            if ok:
                ex_ok, ex_msg = injector.restore_exthost()
                if not ex_ok:
                    print(f'[Inject] restore_exthost: {ex_msg}')
                self._thread_clear_cache()
                if cursor_closed:
                    self._thread_open_cursor_or_warn()
                    self._emit_info('还原成功', msg)
                else:
                    self._emit_info('还原成功', f'{msg}\n\n⚠ 未能自动关闭 Cursor，请手动彻底退出 Cursor 再重新打开，还原才会生效。')
            else:
                self._emit_warn('还原失败', msg)
        except Exception as e:
            self._emit_warn('还原失败', f'操作异常: {e}')
        finally:
            self._working = False
            QMetaObject.invokeMethod(self, '_on_inject_btn_restore', Qt.ConnectionType.QueuedConnection)
    @Slot()
    def _on_inject_btn_restore(self):
        self._refresh_inject_status()
    def _check_quota_or_warn(self, from_float: bool) -> bool:
        """检查剩余额度，不足时提示并返回 False。无限额度直接放行。"""
        r = self.api.refresh_count()
        if not r.get('success'):
            return True
        else:
            data = r.get('data') or {}
            if data.get('unlimited'):
                return True
            else:
                remain = data.get('over_count', 0)
                try:
                    remain = int(remain)
                except (ValueError, TypeError):
                    remain = 0
                if remain <= 0:
                    if from_float and self._mini_float and self._mini_float.isVisible():
                        self._mini_float.show_result('当前额度已用完', False)
                    else:
                        QMessageBox.warning(self, '额度不足', '当前额度已用完，无法执行此操作。\n请联系客服充值后再试。')
                    return False
                else:
                    return True
    def _is_injected(self) -> bool:
        try:
            from core.cursor_injector import CursorInjector
            return CursorInjector().is_injected()
        except Exception:
            return False
    def _on_refresh_cursor(self, from_float=False):
        if self._working:
            if not from_float:
                QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            import time as _t
            remaining = int(self._refresh_cooldown_target - _t.monotonic())
            if remaining > 0:
                if from_float:
                    if self._mini_float:
                        self._mini_float.show_result(f'还需 {remaining}s', False)
                else:
                    QMessageBox.information(self, '冷却中', f'为防止频繁切号，请等待 {remaining} 秒后再试')
                return None
            else:
                injected = self._is_injected()
                if injected and getattr(self, '_running_cursor_stale', False):
                        print('[CursorPage] 运行中的 Cursor 未加载当前补丁，强制走完整重启模式')
                        injected = False
                self._from_float = from_float
                if not from_float:
                    self._hide_mini_float_for_modal()
                    if not self._check_quota_or_warn(False):
                        return None
                    else:
                        if injected:
                            confirm_text = '将为您获取新账号并自动登录。\n\n无需重启 Cursor，1-2 秒后即可生效。'
                        else:
                            confirm_text = '将为您获取新账号并自动登录，Cursor 会在过程中重启。\n\n请确保当前代码已保存！'
                        reply = QMessageBox.question(self, '确认换号', confirm_text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                        if reply!= QMessageBox.StandardButton.Yes:
                            return
                else:
                    if not self._check_quota_or_warn(True):
                        return None
                    else:
                        if self._mini_float:
                            self._mini_float.show_working('热替换中' if injected else '换号中')
                self._working = True
                self._refresh_btn.setEnabled(False)
                self._refresh_btn.setText('正在登录...')
                import time as _t
                self._refresh_cooldown_target = _t.monotonic() + 60
                if not self._refresh_cooldown_timer.isActive():
                    self._refresh_cooldown_timer.start()
                if not from_float:
                    self._sync_mini_float_buttons()
                target = self._do_refresh_cursor_seamless if injected else self._do_refresh_cursor
                t = threading.Thread(target=target, daemon=True)
                t.start()
    def _usage_gate_eval(self):
        # irreducible cflow, using cdg fallback
        """换号用量门槛检测（工作线程内调用，会发网络请求）。\n\n        返回 (是否拦截: bool, 当前账号email: str)。未开启 / 探测异常一律放行（fail-open）。\n        """
        # ***<module>.CursorPage._usage_gate_eval
        try:
            gate = self.api.get_switch_gate(timeout=8)
            if gate.get('enabled') and (not gate.get('allow', True)):
                return (True, gate.get('email') or '')
        except Exception:
            pass
        return (False, '')
    def _acquire_switch_data(self):
        # irreducible cflow, using cdg fallback
        """决定本次换号取哪个账号的凭证。\n\n        - 命中用量门槛且能定位当前账号 → 复用「当前账号」（不扣换号次数；\n          防止用户卸载重装 Cursor 后没登录被卡住，重新登录回当前账号即可）。\n        - 否则 → get_credentials 取新号。\n\n        返回 (data|None, reused_current: bool, errmsg|None)\n        """
        # ***<module>.CursorPage._acquire_switch_data
        blocked, cur_email = self._usage_gate_eval()
        if blocked and cur_email:
            try:
                rr = self.api.reuse_history_account(cur_email)
                if rr.get('success'):
                    data = rr.get('data') or {}
                    if data.get('email') and data.get('token'):
                        return (data, True, None)
            except Exception:
                pass
        r = self.api.get_credentials()
        if not r.get('success'):
            return (None, False, r.get('message', '服务器未返回有效数据'))
        else:
            data = r.get('data') or {}
            if not data.get('email') or not data.get('token'):
                return (None, False, data.get('message', '当前暂无可分配账号，请稍后再试'))
            else:
                return (data, False, None)
    def _do_refresh_cursor(self):
        # irreducible cflow, using cdg fallback
        # ***<module>.CursorPage._do_refresh_cursor
        data, reused, err = self._acquire_switch_data()
        try:
            if data is None:
                self._emit_warn('换号失败', err or '服务器未返回有效数据')
                return
            email = data.get('email', '')
            token = data.get('token', '')
            pwd = data.get('pwd', '')
            self._reused_current = reused
            self._current_email = email
            self._current_token = token
            self._current_pwd = pwd
            if not self._thread_exit_cursor_or_warn():
                return
            if not self._thread_reset_machine_or_warn():
                return
            self._silent_patch_cursor_fingerprint()
            if not self._thread_update_auth_or_warn(email, token):
                return
            self._thread_clear_cache()
            self._thread_deep_clean_storage()
            cursor_opened = self._thread_open_cursor_or_warn()
            self._cursor_opened = cursor_opened
            QMetaObject.invokeMethod(self, '_on_refresh_done', Qt.ConnectionType.QueuedConnection)
        except Exception as e:
            self._emit_warn('换号失败', f'操作异常: {e}')
        finally:
            self._working = False
            QMetaObject.invokeMethod(self, '_on_refresh_btn_restore', Qt.ConnectionType.QueuedConnection)
    @Slot()
    def _on_refresh_done(self):
        local = self._read_local_cursor_email()
        if local:
            self._current_email = local
        self._email_label.setText(self._current_email)
        self._status_badge.update_status('已登录', True)
        self._fetch_quota()
        self._refresh_inject_status()
        opened = getattr(self, '_cursor_opened', True)
        reused = getattr(self, '_reused_current', False)
        if reused:
            title = '已重新登录当前账号'
            tip = f'当前账号仍有额度（未达换号门槛），未消耗换号次数，已为你重新登录当前账号。\n\n当前账号: {self._current_email}'
            float_ok = '已重登当前账号'
        else:
            title = '换号成功'
            tip = f'新账号已自动登录 Cursor\n\n当前账号: {self._current_email}'
            float_ok = '换号成功'
        if not opened:
            tip += '\n\n⚠ 未找到 Cursor 安装路径，请手动打开 Cursor。'
        if self._from_float and self._mini_float:
            self._mini_float.show_result(float_ok if opened else float_ok + '（请手动打开 Cursor）', True)
        else:
            QMessageBox.information(self, title, tip)
    def _do_refresh_cursor_seamless(self):
        # irreducible cflow, using cdg fallback
        """已注入场景：获取新账号 → 写 seamless_state，由注入端轮询热替换 Token。\n\n        与 _do_refresh_cursor 的区别：\n        - 不退出 Cursor、不重启 Cursor\n        - 通过 seamless_state 热替换 + 同步写 state.vscdb / storage.json\n\n        v2.4.0 起 seamless_switch() 内部会调用 MachineIDResetter.reset() 完整\n        重置全部 5 处指纹源（含 HKLM 系统级 GUID）—— 之前只生成 4 个新 telemetry id\n        但不写 HKLM，导致 too-many 反复。Windows 上每次换号最多弹一次 UAC，\n        用户拒绝时通过 _maybe_warn_uac_skipped 给可见提示（24h 限频）。\n        """
        # ***<module>.CursorPage._do_refresh_cursor_seamless
        data, reused, err = self._acquire_switch_data()
        try:
            if data is None:
                self._emit_warn('换号失败', err or '服务器未返回有效数据')
                return
            email = data.get('email', '')
            token = data.get('token', '')
            pwd = data.get('pwd', '')
            self._reused_current = reused
            try:
                from core.seamless_switch import seamless_switch, get_last_reset_diagnostics
                ok = seamless_switch(email, token)
            except Exception as e:
                self._emit_warn('换号失败', f'无感换号写入失败: {e}')
                return
            if not ok:
                self._emit_warn('换号失败', '无感换号状态写入失败，请稍后重试')
                return
            self._maybe_warn_uac_skipped(get_last_reset_diagnostics())
            self._current_email = email
            self._current_token = token
            self._current_pwd = pwd
            QMetaObject.invokeMethod(self, '_on_refresh_done_seamless', Qt.ConnectionType.QueuedConnection)
        except Exception as e:
            self._emit_warn('换号失败', f'操作异常: {e}')
        finally:
            self._working = False
            QMetaObject.invokeMethod(self, '_on_refresh_btn_restore', Qt.ConnectionType.QueuedConnection)
    @Slot()
    def _on_refresh_done_seamless(self):
        """无感换号热替换成功后的 UI 反馈。\n\n        Cursor 本地凭证会通过注入端 window.store 热替换，并同步写入\n        state.vscdb / storage.json；当前 Agent 对话若仍绑旧会话，需新开对话。\n        """
        self._email_label.setText(self._current_email)
        self._status_badge.update_status('已登录', True)
        self._fetch_quota()
        reused = getattr(self, '_reused_current', False)
        if self._from_float and self._mini_float:
            self._mini_float.show_result('已重新登录' if reused else '换号成功', True)
            return None
        else:
            if reused:
                QMessageBox.information(self, '已重新登录', f'当前账号还有额度，已重新登录，没有消耗换号次数。\n\n当前账号: {self._current_email}\n\n无需重启 Cursor，1-2 秒后即可生效。')
            else:
                QMessageBox.information(self, '换号成功', f'已切换到新账号。\n\n当前账号: {self._current_email}\n\n无需重启 Cursor，1-2 秒后即可生效。')
    @Slot()
    def _on_refresh_btn_restore(self):
        import time as _t
        if self._refresh_cooldown_target - _t.monotonic() > 0 and (not self._refresh_cooldown_timer.isActive()):
                self._refresh_cooldown_timer.start()
        self._tick_refresh_cooldown()
    def _tick_refresh_cooldown(self):
        """每秒被 timer 调用一次，更新按钮 / mini_float 的冷却状态。\n\n        关键约束：**登录中绝不 stop timer**，否则登录结束时按钮可能卡住——\n        v2.1.5 反馈的\"卡在 Xs 后可获取\"就是因为旧逻辑在 working=True + left<=0\n        时 stop 了 timer，登录回来 _on_refresh_btn_restore 只能 tick 一次，\n        没有后续 tick 把按钮推到\"获取账号并登录\"。\n\n        三种状态：\n        - 登录中（_working=True）：什么都不做，按钮保持\"正在登录...\"；timer 继续\n        - 冷却已到 + 非登录中：恢复按钮 + 停 timer\n        - 冷却未到 + 非登录中：显示倒计时\n        """
        import time as _t
        if self._working:
            return None
        else:
            left = int(self._refresh_cooldown_target - _t.monotonic())
            if left <= 0:
                self._refresh_cooldown_timer.stop()
                self._refresh_btn.setEnabled(True)
                self._refresh_btn.setText('获取账号并登录')
                if self._mini_float:
                    self._mini_float.set_swap_label('换号')
                    self._mini_float.set_actions_enabled(True, self._reset_btn.isEnabled())
                return None
            else:
                self._refresh_btn.setEnabled(False)
                self._refresh_btn.setText(f'{left}s 后可获取')
                if self._mini_float:
                    self._mini_float.set_swap_label(f'{left}s')
                    self._mini_float.set_actions_enabled(False, self._reset_btn.isEnabled())
    def _decide_reset_mode(self):
        # irreducible cflow, using cdg fallback
        """决定走「快速」还是「完整」重置模式。\n\n        快速模式（fast）条件全满足才生效：\n            1. main.js 已打动态版指纹 patch\n            2. Cursor 进程正在运行（不在跑就没有\"无需重启\"一说）\n            3. 安装检测成功 + 版本兼容\n            4. **无感换号注入已生效** —— 关键：快速模式不重启 Cursor，只把新指纹\n               写进 storage.json。但运行中的 Cursor 把 telemetry.* 缓存在内存里，\n               会周期性把旧值刷回 storage.json，盖掉我们的新值（回读校验必失败）。\n               只有注入生效时，轮询端会通过 machineIdsRev 把新指纹 window.store.set\n               进 Cursor 内存，内存与磁盘一致 → 不被覆盖 → 快速模式才真正生效。\n               未注入时必须走完整模式（关 Cursor 再写），否则重置形同虚设，\n               too many 反复出现——这正是「重置了还报 too many」的根因。\n\n        其他任一条件不满足 → 走完整模式（关 Cursor → 写指纹 → 装/补 patch → 启 Cursor）。\n        完整模式不依赖管理员权限即可让设备指纹彻底刷新（patch 后 getMachineId 现读\n        storage.json，已不再读 HKLM\\MachineGuid）。\n\n        返回 (mode, reason)；reason 用于确认对话框文案。\n        """
        # ***<module>.CursorPage._decide_reset_mode
        try:
            from core import cursor_patch
            st = cursor_patch.collect_status()
            if not st.found or not st.version_ok or (not st.install):
                return ('full', '未找到 Cursor 安装或版本不兼容，需要完整模式')
            if not st.patched:
                return ('full', 'Cursor 主程序指纹补丁未安装，本次将完整重启以装上补丁')
            if not cursor_patch.is_cursor_running():
                return ('full', 'Cursor 未运行，按完整模式生成新指纹并启动')
            if not self._is_injected():
                return ('full', '无感换号未注入，快速写盘会被运行中的 Cursor 覆盖，需完整模式重启生效')
            return ('fast', 'Cursor 运行中、指纹补丁与无感换号注入均已生效，可走无重启快速模式')
        except Exception as e:
            return ('full', f'模式判定异常，回退完整模式: {e}')
    def _on_reset_machine_code(self, from_float=False):
        if self._working:
            if not from_float:
                QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            self._from_float = from_float
            injected = self._is_injected()
            mode, reason = self._decide_reset_mode()
            self._reset_mode = mode
            if not from_float:
                self._hide_mini_float_for_modal()
                if not self._check_quota_or_warn(False):
                    return None
                else:
                    if mode == 'fast':
                        title = '确认重置'
                        body = '无需重启 Cursor，几秒后生效。\n继续吗？'
                    else:
                        if injected:
                            title = '确认重置'
                            body = 'Cursor 会重启一下，不影响使用。\n⚠ 请先保存代码。'
                        else:
                            title = '确认重置'
                            body = '将重置并自动换一个新账号，Cursor 会重启一下。\n⚠ 请先保存代码。'
                    reply = QMessageBox.question(self, title, body, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                    if reply!= QMessageBox.StandardButton.Yes:
                        return
            else:
                if not self._check_quota_or_warn(True):
                    return None
                else:
                    if self._mini_float:
                        self._mini_float.show_working('重置中' if mode == 'full' else '快速重置')
            self._working = True
            self._reset_btn.setEnabled(False)
            self._reset_btn.setText('快速重置中...' if mode == 'fast' else '正在重置...')
            if not from_float:
                self._sync_mini_float_buttons()
            target = self._do_reset_machine_no_restart if mode == 'fast' else self._do_reset_machine
            t = threading.Thread(target=target, daemon=True)
            t.start()
    def _do_reset_machine(self):
        # irreducible cflow, using cdg fallback
        # ***<module>.CursorPage._do_reset_machine
        try:
            if not self._thread_exit_cursor_or_warn():
                return
            if not self._thread_reset_machine_or_warn():
                return
            self._silent_patch_cursor_fingerprint()
            self._thread_clear_cache()
            self._thread_deep_clean_storage()
            self._reset_switched_email = ''
            if not self._is_injected():
                try:
                    data, reused, err = self._acquire_switch_data()
                    if data and data.get('email') and data.get('token'):
                        if self._thread_update_auth_or_warn(data['email'], data['token']):
                            self._reset_switched_email = data['email']
                            self._current_email = data['email']
                            self._current_token = data['token']
                            self._current_pwd = data.get('pwd', '')
                    else:
                        print(f'[ResetMachine] 重置后取新账号失败（已忽略）: {err}')
                except Exception as e:
                    print(f'[ResetMachine] 重置后换号异常（已忽略）: {e}')
            try:
                if self._is_injected():
                    from core.seamless_server import read_state, write_state
                    ids = getattr(self, '_last_reset_ids', {})
                    if ids:
                        state = read_state() or {}
                        state['machineIds'] = {'devDeviceId': ids.get('telemetry.devDeviceId', ''), 'macMachineId': ids.get('telemetry.macMachineId', ''), 'machineId': ids.get('telemetry.machineId', ''), 'sqmId': ids.get('telemetry.sqmId', '')}
                        write_state(state)
            except Exception as e:
                print(f'[ResetMachine] 同步 seamless_state machineIds 失败（已忽略）: {e}')
            cursor_opened = self._thread_open_cursor_or_warn()
            self._cursor_opened = cursor_opened
            QMetaObject.invokeMethod(self, '_on_reset_done', Qt.ConnectionType.QueuedConnection)
        except Exception as e:
            self._emit_warn('重置失败', f'重置过程异常: {e}')
        finally:
            self._working = False
            QMetaObject.invokeMethod(self, '_on_reset_btn_restore', Qt.ConnectionType.QueuedConnection)
    def _do_reset_machine_no_restart(self):
        # irreducible cflow, using cdg fallback
        """快速路径：不杀 Cursor、不清缓存、不重启，只重写指纹文件。\n\n        前置条件已经在 :meth:`_decide_reset_mode` 中校验过：\n            * main.js 动态版指纹补丁在位（getMachineId 每次现读 storage.json）\n            * Cursor 进程在运行\n            * 这两点合起来 = 主进程下次调用 getMachineId 即可拿到新写入的值\n\n        流程：\n            1. ``MachineIDResetter.reset()`` 写新 storage.json / machineId 文件 / state.vscdb\n               - storage.json 用 write_with_retry 兜底 Windows 句柄占用\n               - state.vscdb 已用 WAL + busy_timeout=8s，与 Cursor 主进程并发写安全\n            2. **写盘校验**（v2.4.0）：reset() 内部回读 storage.json + machineId 文件\n               并对比期望值；任一未生效（如 Cursor 进程持有句柄写不进）→ UI 弹窗\n               建议升级到完整模式（关 Cursor 后再写）。\n            3. best-effort 再 patch 一次，纯粹防御性（理论上无操作，因为已在位）\n            4. UI 提示成功，给出\"1 秒内生效\"的预期管理\n\n        Cursor 不重启 → 编辑/对话/AI 会话全部保留。\n        """
        # ***<module>.CursorPage._do_reset_machine_no_restart
        try:
            from core.machine_reset import MachineIDResetter
            resetter = MachineIDResetter(allow_system_guid_uac=False)
            try:
                resetter.reset()
            except Exception as e:
                print(f'[CursorPage] fast reset() 异常: {e}')
            try:
                from core.seamless_server import publish_machine_ids
                if resetter.last_ids:
                    publish_machine_ids(resetter.last_ids)
            except Exception as e:
                print(f'[CursorPage] publish machineIds (fast) failed: {e}')
            diag = dict(resetter.last_diagnostics or {})
            diag['reset_ok'] = True
            self._maybe_warn_uac_skipped(diag)
            self._maybe_warn_pollution_cleaned(diag)
            verified_ok = diag.get('verified_override', False) or (diag.get('verified_storage', False) and diag.get('wrote_storage_json', False))
            if not verified_ok:
                self._cursor_opened = True
                self._fast_verify_failed = True
                self._fast_verify_diag = diag
                QMetaObject.invokeMethod(self, '_on_fast_reset_verify_failed', Qt.ConnectionType.QueuedConnection)
                return
            self._silent_patch_cursor_fingerprint()
            self._cursor_opened = True
            self._fast_verify_failed = False
            QMetaObject.invokeMethod(self, '_on_reset_done_no_restart', Qt.ConnectionType.QueuedConnection)
        except Exception as e:
            self._emit_warn('快速重置失败', f'快速重置异常: {e}')
        finally:
            self._working = False
            QMetaObject.invokeMethod(self, '_on_reset_btn_restore', Qt.ConnectionType.QueuedConnection)
    def _silent_patch_cursor_fingerprint(self):
        # irreducible cflow, using cdg fallback
        """静默修补 Cursor 主程序的设备指纹读取代码。\n\n        - 已修补过：直接跳过\n        - 找不到 Cursor 安装：弹 warn，提示用户 too many 会反复（D 盘自定义路径场景）\n        - 版本过旧：弹 warn 提示升级\n        - 写入失败：弹 warn，让用户能采取行动\n        - 成功：日志记录一行，UI 完全不感知\n        - macOS 上签名修复失败（罕见）：弹一条 warn 提示用户手工处理\n          —— 因为不修签名 Apple Silicon 可能拒绝启动，必须让用户知道\n        """
        # ***<module>.CursorPage._silent_patch_cursor_fingerprint
        try:
            from core import cursor_patch
            st = cursor_patch.collect_status()
            if not st.found:
                print(f'[ResetMachine] {st.detail}')
                self._emit_warn('没找到 Cursor', '没有找到 Cursor，重置可能不完全生效。\n\n建议：先打开 Cursor 再点重置；或把 Cursor 重装到默认位置后重试。')
                return
            if not st.version_ok:
                print(f'[ResetMachine] {st.detail}')
                self._emit_warn('Cursor 版本过低', '请把 Cursor 升级到新版本后再试。')
                return
            self._disable_cursor_update_best_effort()
            if st.patched:
                return
            if not st.install:
                return
            ok, msg = cursor_patch.apply_patch(st.install)
            if ok:
                print(f'[ResetMachine] Cursor 主程序指纹修补成功: {msg}')
                if '签名修复失败' in (msg or ''):
                    self._emit_warn('提示', '处理 Cursor 时遇到点问题，若启动异常请重装 Cursor。')
            else:
                print(f'[ResetMachine] Cursor 主程序指纹修补失败: {msg}')
                if (msg or '').startswith(cursor_patch.APP_MGMT_BLOCKED_PREFIX):
                    self._show_app_mgmt_sig.emit(msg)
                else:
                    self._emit_warn('提示', '本次重置后需要重启一下 Cursor 才能完全生效。')
        except Exception as e:
            print(f'[ResetMachine] Cursor 主程序指纹修补异常（已忽略）: {e}')
    @staticmethod
    def _disable_cursor_update_best_effort():
        # irreducible cflow, using cdg fallback
        """关闭 Cursor 自动更新（settings.json: update.mode=none），best-effort。\n\n        指纹补丁打在 main.js 上，Cursor 一旦自动升级会重写 main.js → 补丁失效 →\n        too many 复发。重置/修补时顺手关掉自动更新，让补丁长期有效。失败不影响主流程。\n        """
        # ***<module>.CursorPage._disable_cursor_update_best_effort
        try:
            from core.cursor_process import disable_cursor_auto_update
            if disable_cursor_auto_update():
                print('[ResetMachine] 已禁用 Cursor 自动更新（防止补丁被更新覆盖）')
        except Exception as e:
            print(f'[ResetMachine] 禁用自动更新失败（已忽略）: {e}')
    @Slot()
    def _on_reset_done(self):
        opened = getattr(self, '_cursor_opened', True)
        switched = self._qt_str(getattr(self, '_reset_switched_email', '') or '')
        if switched:
            self._current_email = switched
            self._email_label.setText(switched)
            self._status_badge.update_status('已登录', True)
            self._fetch_quota()
        if switched:
            msg = '重置完成，已切换到新账号，Cursor 已重新打开。'
        else:
            msg = '重置完成，Cursor 已重新打开。'
        if not opened:
            msg = '重置完成。\n\n请手动打开 Cursor。'
        if self._from_float and self._mini_float:
            self._mini_float.show_result('重置完成' if opened else '重置完成（请手动打开 Cursor）', True)
        else:
            QMessageBox.information(self, '完成', msg)
    @Slot()
    def _on_reset_done_no_restart(self):
        msg = '重置完成，几秒后生效。\n如果还提示限制，重启 Cursor 后再点一次即可。'
        if self._from_float and self._mini_float:
            self._mini_float.show_result('重置完成', True)
        else:
            QMessageBox.information(self, '完成', msg)
    @Slot()
    def _on_fast_reset_verify_failed(self):
        """快速重置回读校验失败（多为 Cursor 进程占住 storage.json 句柄）。\n\n        弹窗让用户决定：\n        - 「升级到完整模式」→ 关 Cursor → 重写 → 启 Cursor（耗时几十秒，但写盘必成功）\n        - 「忽略」→ 当作快速模式成功（用户可能后续再点一次）\n\n        升级到完整模式时复用 _do_reset_machine 路径，所有指纹源会被重写到位。\n        """
        text = '重置已完成。建议重启一下 Cursor 让它彻底生效。\n\n现在重启吗？\n（约 30 秒，代码和对话都会保留）'
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle('是否重启 Cursor')
        box.setText(text)
        yes_btn = box.addButton('重启 Cursor', QMessageBox.AcceptRole)
        box.addButton('暂不重启', QMessageBox.RejectRole)
        box.setDefaultButton(yes_btn)
        box.exec()
        if box.clickedButton() is not yes_btn:
            if self._from_float and self._mini_float:
                self._mini_float.show_result('重置完成', True)
            else:
                QMessageBox.information(self, '完成', '重置完成。\n如果还提示限制，重启 Cursor 后再点一次即可。')
            return None
        else:
            self._working = True
            self._reset_btn.setEnabled(False)
            self._reset_btn.setText('正在重置（完整模式）...')
            self._reset_mode = 'full'
            threading.Thread(target=self._do_reset_machine, daemon=True).start()
    @Slot()
    def _on_reset_btn_restore(self):
        self._reset_btn.setEnabled(True)
        self._reset_btn.setText('重置机器码')
        if not self._from_float:
            self._sync_mini_float_buttons()
    def _fetch_quota(self):
        r = self.api.refresh_count()
        if not r.get('success'):
            return None
        else:
            data = r.get('data', {})
            self._apply_quota_from_data(data)
    def _on_launch_cursor(self):
        try:
            from core.cursor_process import open_cursor
            if not open_cursor():
                QMessageBox.warning(self, '启动失败', '未找到 Cursor 安装路径，请确认已正确安装。')
        except Exception as e:
            QMessageBox.warning(self, '启动失败', str(e))
    def _bg_detect_install(self):
        """Background: detect whether Cursor is installed, its version and install path."""
        time.sleep(0.3)
        try:
            from core.cursor_process import is_cursor_installed, get_cursor_version, _find_cursor_executable
            self._bg_installed = is_cursor_installed()
            self._bg_version = get_cursor_version() if self._bg_installed else None
            self._bg_install_path = _find_cursor_executable() if self._bg_installed else None
        except Exception:
            self._bg_installed = False
            self._bg_version = None
            self._bg_install_path = None
        QMetaObject.invokeMethod(self, '_apply_install_status', Qt.ConnectionType.QueuedConnection)
    @staticmethod
    def _format_cursor_install_dir(exe_path: str) -> str:
        """把 Cursor 可执行文件路径反推为用户可识别的安装目录展示文本"""
        if not exe_path:
            return ''
        else:
            norm = exe_path.replace('\\', '/')
            idx = norm.lower().find('/cursor.app/')
            if idx!= (-1):
                return norm[:idx + len('/Cursor.app')]
            else:
                low = norm.lower()
                for marker in ['/programs/cursor/', '/cursor/']:
                    j = low.rfind(marker)
                    if j!= (-1):
                        return norm[:j + len(marker) - 1]
                return os.path.dirname(exe_path)
    @Slot()
    def _apply_install_status(self):
        installed = getattr(self, '_bg_installed', False)
        version = getattr(self, '_bg_version', None)
        install_path = getattr(self, '_bg_install_path', None)
        if installed:
            self._install_status_badge.update_status('已安装', True)
            self._install_ver_label.setText(f'v{version}' if version else '')
            self._install_btn.setText('安装 Cursor')
            self._uninstall_btn.setEnabled(True)
            self._launch_cursor_btn.setEnabled(True)
            display = self._format_cursor_install_dir(install_path) if install_path else ''
            if display:
                self._install_path_label.setText(f'✓ 已找到  {display}')
                self._install_path_label.setStyleSheet('color: #059669; font-size: 11px; background: transparent;border: none; padding: 0;')
                self._detect_path_btn.setVisible(False)
            else:
                self._install_path_label.setText('已检测到 Cursor，但未能解析安装路径')
                self._install_path_label.setStyleSheet('color: #d97706; font-size: 11px; background: transparent;border: none; padding: 0;')
                self._detect_path_btn.setVisible(True)
        else:
            self._install_status_badge.update_status('未安装', False)
            self._install_ver_label.setText('')
            self._install_btn.setText('安装 Cursor')
            self._uninstall_btn.setEnabled(False)
            self._launch_cursor_btn.setEnabled(False)
            self._install_path_label.setText('未找到 Cursor 安装目录，请点击右侧「检测」选择 Cursor 路径')
            self._install_path_label.setStyleSheet('color: #dc2626; font-size: 11px; background: transparent;border: none; padding: 0;')
            self._detect_path_btn.setVisible(True)
    def _on_detect_cursor_path(self):
        """先重扫一次；若仍未检测到，弹出文件选择器让用户手动指定 Cursor 安装目录。"""
        self._detect_path_btn.setEnabled(False)
        self._detect_path_btn.setText('检测中…')
        def _bg_rescan_then_prompt():
            try:
                from core.cursor_process import is_cursor_installed
                installed = is_cursor_installed()
            except Exception:
                installed = False
            QMetaObject.invokeMethod(self, '_after_rescan_for_detect', Qt.ConnectionType.QueuedConnection, Q_ARG(bool, installed))
        threading.Thread(target=_bg_rescan_then_prompt, daemon=True).start()
    @Slot(bool)
    def _after_rescan_for_detect(self, installed: bool):
        self._detect_path_btn.setEnabled(True)
        self._detect_path_btn.setText('检测')
        if installed:
            threading.Thread(target=self._bg_detect_install, daemon=True).start()
        else:
            self._prompt_pick_cursor_path()
    def _prompt_pick_cursor_path(self):
        """弹出文件选择器：mac 选 Cursor.app，其他平台选安装目录。"""
        from PySide6.QtWidgets import QFileDialog
        system = platform.system()
        if system == 'Darwin':
            picked, _ = QFileDialog.getOpenFileName(self, '选择 Cursor.app', '/Applications', 'Applications (*.app)')
            if not picked:
                return None
            else:
                chosen_root = picked
        else:
            picked = QFileDialog.getExistingDirectory(self, '选择 Cursor 安装目录（包含 Cursor.exe / cursor 可执行文件）', os.path.expanduser('~'))
            if not picked:
                return None
            else:
                chosen_root = picked
        try:
            from core.cursor_process import validate_user_cursor_path, save_user_cursor_path
        except Exception as e:
            QMessageBox.warning(self, '检测失败', f'无法加载检测模块: {e}')
            return None
        if not validate_user_cursor_path(chosen_root):
            QMessageBox.warning(self, '检测失败', f'该路径下未找到 Cursor 的 workbench 文件，请确认选对了 Cursor 安装位置。\n\n已选择：{chosen_root}')
            return None
        else:
            if not save_user_cursor_path(chosen_root):
                QMessageBox.warning(self, '保存失败', '写入用户配置失败，请检查磁盘权限。')
                return None
            else:
                threading.Thread(target=self._bg_detect_install, daemon=True).start()
                threading.Thread(target=self._bg_init_inject_status, daemon=True).start()
                QMessageBox.information(self, '检测成功', f'已记住该 Cursor 安装位置：\n{chosen_root}')
    def _on_install_cursor(self):
        if self._working:
            QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            installed = getattr(self, '_bg_installed', False)
            if installed:
                reply = QMessageBox.question(self, '确认重新安装', '检测到 Cursor 已安装，重新安装将覆盖当前版本。\n\n安装过程中会自动关闭 Cursor，请确保代码已保存！', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if reply!= QMessageBox.StandardButton.Yes:
                    return
            else:
                reply = QMessageBox.question(self, '确认安装', '将从官方源下载并安装最新版 Cursor。\n\n安装包约 150~200 MB，请确保网络通畅。', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if reply!= QMessageBox.StandardButton.Yes:
                    return None
            self._working = True
            self._install_btn.setEnabled(False)
            self._uninstall_btn.setEnabled(False)
            self._launch_cursor_btn.setEnabled(False)
            self._install_btn.setText('安装中…')
            self._install_progress.setVisible(True)
            self._install_progress.setValue(0)
            self._install_progress_label.setVisible(True)
            self._install_progress_label.setText('准备下载...')
            threading.Thread(target=self._do_install, daemon=True).start()
    def _do_install(self):
        try:
            from core.cursor_process import install_cursor, exit_cursor, set_cursor_download_urls
            try:
                urls = self.api.get_cursor_download_urls()
                if urls:
                    set_cursor_download_urls(urls)
            except Exception:
                pass
            exit_cursor(timeout=8)
            def progress_cb(pct, text):
                self._install_progress_sig.emit(pct, text)
            ok, msg = install_cursor(progress_cb=progress_cb)
            self._install_done_sig.emit(ok, msg)
        except Exception as e:
            self._install_done_sig.emit(False, f'安装异常: {e}')
        finally:
            self._working = False
    @Slot(int, str)
    def _on_install_progress(self, pct: int, text: str):
        self._install_progress.setValue(pct)
        self._install_progress_label.setText(text)
    @Slot(bool, str)
    def _on_install_done(self, ok: bool, msg: str):
        self._install_progress.setVisible(False)
        self._install_progress_label.setVisible(False)
        self._install_btn.setEnabled(True)
        self._uninstall_btn.setEnabled(True)
        if ok:
            try:
                from core.cursor_process import clear_user_cursor_path
                clear_user_cursor_path()
            except Exception:
                pass
            QMessageBox.information(self, '安装成功', msg)
        else:
            QMessageBox.warning(self, '安装失败', msg)
        threading.Thread(target=self._bg_detect_install, daemon=True).start()
        threading.Thread(target=self._bg_init_inject_status, daemon=True).start()
    def _on_uninstall_cursor(self):
        if self._working:
            QMessageBox.information(self, '提示', '操作进行中，请耐心等待...')
            return None
        else:
            box = QMessageBox(self)
            box.setWindowTitle('确认卸载 Cursor')
            box.setText('确定要彻底卸载 Cursor 吗？\n\n将执行以下操作：\n• 运行官方卸载程序\n• 删除安装目录和缓存\n• 清理快捷方式和注册表\n\n卸载前会自动关闭 Cursor，请确保代码已保存！')
            box.setIcon(QMessageBox.Icon.Warning)
            clean_cb = QCheckBox('同时清除所有用户数据和配置（登录、设置、扩展等）')
            clean_cb.setChecked(True)
            clean_cb.setToolTip('勾选后将删除 Cursor 的所有本地数据，实现 100% 彻底卸载')
            box.setCheckBox(clean_cb)
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.setDefaultButton(QMessageBox.StandardButton.No)
            if box.exec()!= QMessageBox.StandardButton.Yes:
                return None
            else:
                clean_data = clean_cb.isChecked()
                self._working = True
                self._install_btn.setEnabled(False)
                self._uninstall_btn.setEnabled(False)
                self._launch_cursor_btn.setEnabled(False)
                self._uninstall_btn.setText('卸载中…')
                threading.Thread(target=self._do_uninstall, args=(clean_data,), daemon=True).start()
    def _do_uninstall(self, clean_data: bool):
        try:
            from core.cursor_process import uninstall_cursor
            ok, msg = uninstall_cursor(clean_data=clean_data)
            if ok:
                self._emit_info('卸载成功', msg)
            else:
                self._emit_warn('卸载结果', msg)
        except Exception as e:
            self._emit_warn('卸载失败', f'卸载异常: {e}')
        finally:
            self._working = False
            QMetaObject.invokeMethod(self, '_on_uninstall_done', Qt.ConnectionType.QueuedConnection)
    @Slot()
    def _on_uninstall_done(self):
        try:
            from core.cursor_process import clear_user_cursor_path
            clear_user_cursor_path()
        except Exception:
            pass
        self._install_btn.setEnabled(True)
        self._uninstall_btn.setEnabled(True)
        self._uninstall_btn.setText('卸载 Cursor')
        threading.Thread(target=self._bg_detect_install, daemon=True).start()
        threading.Thread(target=self._bg_init_inject_status, daemon=True).start()
    def load_init_data(self, data: dict):
        if not data:
            return None
        else:
            if data.get('banned') or not data.get('activated'):
                self._show_not_activated()
                return None
            else:
                self._page_stack.setCurrentIndex(1)
                email = self._read_local_cursor_email() or self._qt_str(data.get('email', ''))
                if email:
                    self._current_email = email
                    self._email_label.setText(email)
                    self._status_badge.update_status('已登录', True)
                else:
                    self._current_email = ''
                    self._email_label.setText('点击「获取账号并登录」获取')
                    self._status_badge.update_status('未登录', False)
                self._apply_quota_from_data(data)
                threading.Thread(target=self._bg_load_seamless_and_apply, daemon=True).start()
    def _collect_ui_state_for_diag(self) -> dict:
        """收集与 UI 相关的诊断字段（按钮 cooldown、当前是否工作中等）"""
        ui = {'working': bool(getattr(self, '_working', False)), 'current_email': '(see seamless_state)'}
        try:
            target = float(getattr(self, '_refresh_cooldown_target', 0.0) or 0.0)
            now = time.time()
            if target > now:
                ui['refresh_cooldown_remaining_sec'] = int(round(target - now))
                ui['refresh_btn_locked'] = True
            else:
                ui['refresh_btn_locked'] = False
        except Exception:
            pass
        try:
            ui['refresh_btn_text'] = self._refresh_btn.text()
        except Exception:
            pass
        try:
            ui['page_index'] = self._page_stack.currentIndex()
        except Exception:
            pass
        return ui
    def _on_copy_diagnostic_report(self):
        """点击「复制诊断报告」：生成报告 → 弹窗展示 → 复制到剪贴板"""
        try:
            from core.diagnostic_report import generate_report_text
            text = generate_report_text(api_client=self.api, extra_ui_state=self._collect_ui_state_for_diag())
        except Exception as e:
            self._emit_warn('生成诊断报告失败', f'无法生成报告：{e}')
            return None
        try:
            QApplication.clipboard().setText(text)
        except Exception:
            pass
        dlg = _DiagReportDialog(text, self)
        dlg.exec()
def _format_backup_display_time(raw: str) -> str:
    s = (raw or '').strip()
    if len(s) == 15 and s[8] == '_' and s[:8].isdigit() and s[9:].isdigit():
        return f'{s[:4]}-{s[4:6]}-{s[6:8]} {s[9:11]}:{s[11:13]}:{s[13:15]}'
    else:
        if 'T' in s and len(s) >= 19:
            return s[:19].replace('T', ' ')
        else:
            return s
class _ChatBackupListDialog(QDialog):
    """历史对话备份列表 — 选择一份一键恢复。"""
    def __init__(self, backups: list[dict], parent: QWidget | None=None):
        super().__init__(parent)
        self.chosen_filename = None
        self.setWindowTitle('导入历史对话')
        self.resize(620, 480)
        self.setStyleSheet('QDialog { background: #f5f7fa; }')
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QWidget()
        header.setStyleSheet('background: #ffffff; border-bottom: 1px solid #eef2f6;')
        hl = QVBoxLayout(header)
        hl.setContentsMargins(22, 18, 22, 16)
        hl.setSpacing(8)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title = QLabel('历史对话备份')
        title.setStyleSheet('font-size: 19px; font-weight: 800; color: #0f172a;')
        title_row.addWidget(title)
        count = QLabel(f'{len(backups)} 份')
        count.setStyleSheet('font-size: 11px; font-weight: 700; color: #4f46e5; background: #eef2ff;border-radius: 9px; padding: 2px 9px;')
        title_row.addWidget(count)
        title_row.addStretch(1)
        hl.addLayout(title_row)
        tip = QLabel('选择要恢复的备份。会先尝试关闭 Cursor，并备份当前数据库后再恢复；恢复后会自动启动 Cursor，建议再点「获取账号并登录」。')
        tip.setWordWrap(True)
        tip.setStyleSheet('color: #64748b; font-size: 12px; line-height: 1.5;')
        hl.addWidget(tip)
        outer.addWidget(header)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        body = QWidget()
        body.setStyleSheet('background: transparent;')
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 14, 16, 16)
        bl.setSpacing(10)
        restore_btn_style = 'QPushButton { background: #4f46e5; color: #fff; border: none;  border-radius: 8px; font-size: 12px; font-weight: 700; padding: 0 14px; }QPushButton:hover { background: #4338ca; }QPushButton:pressed { background: #3730a3; }QPushButton:disabled { background: #94a3b8; }'
        for item in backups:
            fn = str(item.get('filename') or '')
            if not fn:
                continue
            else:
                created_raw = item.get('created_at') or item.get('timestamp') or ''
                time_text = _format_backup_display_time(str(created_raw))
                size = str(item.get('size_human') or '')
                ver = str(item.get('cursor_version') or '').strip()
                card = QFrame()
                card.setObjectName('chatBackupCard')
                card.setStyleSheet('QFrame#chatBackupCard { background: #ffffff; border: 1px solid #e8ecf1;  border-radius: 12px; }')
                row = QHBoxLayout(card)
                row.setContentsMargins(16, 12, 14, 12)
                row.setSpacing(12)
                info_col = QVBoxLayout()
                info_col.setSpacing(4)
                main_lbl = QLabel(time_text or fn)
                main_lbl.setStyleSheet('font-size: 14px; font-weight: 700; color: #1e293b; background: transparent;')
                sub_parts = [p for p in [size, f'Cursor {ver}' if ver else ''] if p]
                sub_lbl = QLabel('  ·  '.join(sub_parts) if sub_parts else fn)
                sub_lbl.setStyleSheet('font-size: 12px; color: #64748b; background: transparent;')
                sub_lbl.setWordWrap(True)
                info_col.addWidget(main_lbl)
                info_col.addWidget(sub_lbl)
                row.addLayout(info_col, 1)
                restore_btn = QPushButton('一键恢复')
                restore_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                restore_btn.setFixedHeight(32)
                restore_btn.setStyleSheet(restore_btn_style)
                restore_btn.clicked.connect(lambda _=False, f=fn, t=time_text, s=size, v=ver: self._on_restore(f, t, s, v))
                row.addWidget(restore_btn, 0, Qt.AlignmentFlag.AlignRight)
                bl.addWidget(card)
        bl.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        footer = QWidget()
        footer.setStyleSheet('background: #ffffff; border-top: 1px solid #eef2f6;')
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(22, 12, 22, 12)
        fl.addStretch()
        close_btn = QPushButton('关闭')
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedHeight(32)
        close_btn.setStyleSheet('QPushButton { background: transparent; color: #64748b;  border: 1px solid #e2e8f0; border-radius: 8px;  font-size: 12px; font-weight: 600; padding: 0 20px; }QPushButton:hover { background: #f8fafc; border-color: #cbd5e1; }')
        close_btn.clicked.connect(self.reject)
        fl.addWidget(close_btn)
        outer.addWidget(footer)
    def _on_restore(self, filename: str, time_text: str, size: str, ver: str) -> None:
        detail_lines = [time_text or filename]
        if size:
            detail_lines.append(size)
        if ver:
            detail_lines.append(f'Cursor {ver}')
        detail = '\n'.join(detail_lines)
        reply = QMessageBox.question(self, '确认恢复', f'将用此备份覆盖 Cursor 的全部对话数据：\n\n{detail}\n\n继续吗？', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply!= QMessageBox.StandardButton.Yes:
            return None
        else:
            self.chosen_filename = filename
            self.accept()
class _DiagReportDialog(QDialog):
    """诊断报告查看 / 复制 / 保存对话框"""
    def __init__(self, text: str, parent: QWidget | None=None):
        super().__init__(parent)
        self.setWindowTitle('客户端诊断报告')
        self.resize(720, 520)
        self._text = text
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)
        tip = QLabel('报告已自动复制到剪贴板，可直接粘贴发给客服。\n邮箱 / Token / 机器 ID 已全部脱敏，可放心发送。')
        tip.setStyleSheet('color: #475569; font-size: 12px;')
        tip.setWordWrap(True)
        layout.addWidget(tip)
        editor = QPlainTextEdit()
        editor.setPlainText(text)
        editor.setReadOnly(True)
        mono = QFont('Menlo')
        if not mono.exactMatch():
            mono = QFont('Consolas')
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(11)
        editor.setFont(mono)
        editor.setStyleSheet('QPlainTextEdit { background: #0f172a; color: #e2e8f0; border: 1px solid #334155; border-radius: 6px; padding: 8px; }')
        layout.addWidget(editor, 1)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()
        copy_btn = QPushButton('再次复制')
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setFixedHeight(30)
        copy_btn.setStyleSheet('QPushButton { background: #4f46e5; color: #fff; border: none;  border-radius: 6px; font-size: 12px; font-weight: 600; padding: 0 16px; }QPushButton:hover { background: #4338ca; }')
        copy_btn.clicked.connect(self._on_copy)
        btn_row.addWidget(copy_btn)
        save_btn = QPushButton('保存为文件')
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setFixedHeight(30)
        save_btn.setStyleSheet('QPushButton { background: transparent; color: #475569;  border: 1.2px solid #cbd5e1; border-radius: 6px;  font-size: 12px; font-weight: 600; padding: 0 16px; }QPushButton:hover { background: #f1f5f9; border-color: #94a3b8; }')
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(save_btn)
        close_btn = QPushButton('关闭')
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedHeight(30)
        close_btn.setStyleSheet('QPushButton { background: transparent; color: #64748b;  border: 1.2px solid #e2e8f0; border-radius: 6px;  font-size: 12px; padding: 0 16px; }QPushButton:hover { background: #f8fafc; }')
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)
    def _on_copy(self):
        try:
            QApplication.clipboard().setText(self._text)
        except Exception:
            pass
        QMessageBox.information(self, '已复制', '诊断报告已复制到剪贴板。')
    def _on_save(self):
        default_name = time.strftime('diag-report-%Y%m%d-%H%M%S.txt')
        path, _ = QFileDialog.getSaveFileName(self, '保存诊断报告', os.path.join(os.path.expanduser('~'), default_name), 'Text Files (*.txt);;All Files (*)')
        if not path:
            return None
        else:
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(self._text)
                QMessageBox.information(self, '保存成功', f'诊断报告已保存到:\n{path}')
            except Exception as e:
                QMessageBox.warning(self, '保存失败', f'无法保存文件：{e}')