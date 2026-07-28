# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'ui\\main_window.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""主窗口 — 登录门控 + 侧边栏导航 + 内容区域"""
from __future__ import annotations
import logging
import os
import re
import sys
from PySide6.QtWidgets import QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QFrame, QGraphicsDropShadowEffect, QMessageBox, QSystemTrayIcon, QMenu, QApplication, QToolTip, QDialog, QProgressBar
from PySide6.QtCore import Qt, QUrl, QTimer, Slot, QMetaObject, QThread, Signal, QObject
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QAction, QPixmap, QPainter, QBrush, QPen, QFont, QFontMetrics, QCursor
from ui.styles import MAIN_STYLESHEET
from ui.pages.login_page import LoginPage
from ui.pages.overview_page import OverviewPage
from ui.pages.cursor_page import CursorPage
from ui.dialogs.announcement_dialog import AnnouncementDialog
from ui.dialogs.profile_dialog import ProfileDialog
from ui.platform_icons import platform_pixmap
from api.client import ApiClient, CONFIG_DIR
from version import APP_VERSION
_AVATAR_GRADIENTS = ['qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #6366f1, stop:1 #8b5cf6)', 'qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #0ea5e9, stop:1 #6366f1)', 'qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #10b981, stop:1 #059669)', 'qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #f59e0b, stop:1 #ef4444)', 'qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #ec4899, stop:1 #8b5cf6)', 'qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #14b8a6, stop:1 #0ea5e9)']
def _avatar_gradient(name: str) -> str:
    h = sum((ord(c) for c in name)) if name else 0
    return _AVATAR_GRADIENTS[h % len(_AVATAR_GRADIENTS)]
def _user_initials(name: str) -> str:
    if not name:
        return 'U'
    else:
        parts = name.strip().split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[(-1)][0]).upper()
        else:
            s = name.strip()
            if len(s) >= 2 and all((ord(c) < 128 for c in s[:2])):
                return s[:2].upper()
            else:
                return s[0].upper()
class _CopyableNoticeLabel(QLabel):
    """\n    侧栏底部「加入我们 / 联系方式」通知标签。\n\n    - 鼠标悬停：轻微高亮 + 虚线边框，暗示「可点击」\n    - 左键点击：智能提取文本里的联系方式（微信号/QQ/TG），失败则原样复制整段\n    - 复制后在鼠标位置弹 2s tooltip 提示「已复制：xxx」\n    """
    _PATTERNS = (re.compile('(?:加[微Vv]信?|wechat|wx|微信号?)\\s*[：:]?\\s*([A-Za-z0-9_.\\-]{3,})', re.I), re.compile('\\bV\\s*[：:]\\s*([A-Za-z0-9_.\\-]{3,})'), re.compile('(?:QQ|qq)\\s*[：:]?\\s*([0-9]{5,})'), re.compile('(?:电报|telegram|tg)\\s*[：:]?\\s*([A-Za-z0-9_]{3,})', re.I))
    _BASE_STYLE = 'color: rgba(255,255,255,0.55); font-size: 11px; background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px 8px; line-height: 1.5;'
    _HOVER_STYLE = 'color: rgba(255,255,255,0.92); font-size: 11px; background: rgba(255,255,255,0.06); border: 1px dashed rgba(255,255,255,0.22); border-radius: 6px; padding: 4px 8px; line-height: 1.5;'
    def __init__(self, text: str='', parent=None):
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip('点击复制联系方式')
        self.setStyleSheet(self._BASE_STYLE)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    def enterEvent(self, event):
        if self.text().strip():
            self.setStyleSheet(self._HOVER_STYLE)
        super().enterEvent(event)
    def leaveEvent(self, event):
        self.setStyleSheet(self._BASE_STYLE)
        super().leaveEvent(event)
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            txt = (self.text() or '').strip()
            if txt:
                value = self._extract(txt)
                try:
                    QApplication.clipboard().setText(value)
                    QToolTip.showText(QCursor.pos(), f'已复制：{value}', self, self.rect(), 2000)
                except Exception:
                    pass
        super().mousePressEvent(event)
    @classmethod
    def _extract(cls, text: str) -> str:
        # ***<module>._CopyableNoticeLabel._extract: Failure: Different control flow
        for pat in cls._PATTERNS:
            m = pat.search(text)
            return m.group(1).strip() if m else None
        return text
_SIDEBAR_TEXT_ICONS: dict[str, tuple[str, str]] = {'首页': ('🏠', '#6366f1'), '充值续费': ('💳', '#0ea5e9'), '使用教程': ('📖', '#10b981')}
def _make_text_icon(char: str, color: str, size: int=18) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor(color)))
    p.drawRoundedRect(0, 0, size, size, 5, 5)
    p.setPen(QColor('#ffffff'))
    f = QFont()
    f.setPixelSize(11)
    f.setBold(True)
    p.setFont(f)
    p.drawText(0, 0, size, size, Qt.AlignmentFlag.AlignCenter, char)
    p.end()
    return pm
class SidebarButton(QPushButton):
    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setText(f'    {text}')
        self.setObjectName('SidebarBtn')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(40)
        pm = platform_pixmap(text, 18)
        if not pm.isNull():
            self.setIcon(QIcon(pm))
            self.setIconSize(pm.size())
        else:
            if text in _SIDEBAR_TEXT_ICONS:
                char, color = _SIDEBAR_TEXT_ICONS[text]
                self.setIcon(QIcon(_make_text_icon(char, color, 18)))
                self.setIconSize(QPixmap(18, 18).size())
    def set_active(self, active: bool):
        self.setObjectName('SidebarBtnActive' if active else 'SidebarBtn')
        self.style().unpolish(self)
        self.style().polish(self)
TUTORIAL_URL_FALLBACK = 'https://www.feishu.cn/'
_MENU_KEY_MAP = {'Cursor': 'cursor'}
_KEY_LABEL_MAP = {v: k for k, v in _MENU_KEY_MAP.items()}
_PLATFORM_MENUS = ['Cursor']
_DEFAULT_ALL_MENUS = ['首页', 'Cursor', '充值续费', '使用教程']
def _ordered_menus(order: list) -> list:
    """Build menu list: 首页 first, platforms in custom order, 续费/使用教程 last."""
    if not order:
        return list(_DEFAULT_ALL_MENUS)
    else:
        ordered_platforms = []
        for key in order:
            label = _KEY_LABEL_MAP.get(key)
            if label:
                ordered_platforms.append(label)
        seen = set(ordered_platforms)
        for label in _PLATFORM_MENUS:
            if label not in seen:
                ordered_platforms.append(label)
        return ['首页'] + ordered_platforms + ['充值续费', '使用教程']
class _UpdateDownloader(QThread):
    """后台线程：流式下载新版本安装包并做 SHA256 校验。"""
    progressed = Signal(int, int)
    completed = Signal(bool, str, str)
    def __init__(self, url: str, dest: str, sha256: str, parent: QObject | None=None):
        super().__init__(parent)
        self._url = url
        self._dest = dest
        self._sha = sha256 or ''
        self._cancel = False
    def cancel(self):
        self._cancel = True
    def run(self):
        try:
            from core import app_updater
            app_updater.download_update(self._url, self._dest, progress_cb=lambda d, t: self.progressed.emit(d, t), cancel_flag=lambda: self._cancel)
            if not app_updater.verify_sha256(self._dest, self._sha):
                self.completed.emit(False, '', '文件校验失败（SHA256 不匹配），已阻止安装')
            else:
                self.completed.emit(True, self._dest, '')
        except Exception as e:
            msg = str(e)
            ok_cancel = 'cancel' in msg.lower()
            self.completed.emit(False, '', 'cancelled' if ok_cancel else msg)
class _UpdateProgressDialog(QDialog):
    """自绘的下载进度弹窗，避免 QProgressDialog 在全局样式下文字被裁剪。"""
    canceled = Signal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('软件更新')
        self.setModal(True)
        self.setMinimumWidth(440)
        flags = self.windowFlags()
        flags &= ~Qt.WindowType.WindowContextHelpButtonHint
        flags &= ~Qt.WindowType.WindowCloseButtonHint
        self.setWindowFlags(flags)
        self.setStyleSheet('QDialog { background: #ffffff; }')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(16)
        self._label = QLabel('正在下载新版本…')
        self._label.setWordWrap(True)
        self._label.setStyleSheet('font-size:14px;color:#1e293b;background:transparent;border:none;')
        self._label.setMinimumHeight(22)
        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setTextVisible(True)
        self._bar.setFixedHeight(20)
        self._bar.setStyleSheet('QProgressBar { border:1px solid #e2e8f0; border-radius:6px; background:#f1f5f9; text-align:center; color:#0f172a; font-size:12px; } QProgressBar::chunk { background:#6366f1; border-radius:5px; }')
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self._cancel_btn = QPushButton('取消')
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.setFixedHeight(32)
        self._cancel_btn.setStyleSheet('QPushButton { padding:6px 20px; border:1px solid #cbd5e1; border-radius:6px; background:#ffffff; color:#334155; font-size:13px; } QPushButton:hover { background:#f1f5f9; }')
        self._cancel_btn.clicked.connect(self._on_cancel)
        btn_row.addWidget(self._cancel_btn)
        lay.addWidget(self._label)
        lay.addWidget(self._bar)
        lay.addLayout(btn_row)
    def _on_cancel(self):
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.setText('正在取消…')
        self.canceled.emit()
    def set_label(self, text: str):
        self._label.setText(text)
    def set_maximum(self, m: int):
        self._bar.setMaximum(m)
    def set_value(self, v: int):
        self._bar.setValue(v)
    def to_installing(self):
        """下载完成、进入安装阶段的忙碌态展示。"""
        self._bar.setRange(0, 0)
        self._label.setText('下载完成，正在准备安装…')
        self._cancel_btn.setEnabled(False)
    def closeEvent(self, event):
        event.accept()
class MainWindow(QMainWindow):
    def __init__(self):
        logging.info('MainWindow.__init__: super().__init__()')
        super().__init__()
        logging.info('MainWindow.__init__: 创建 ApiClient')
        _api_base = os.environ.get('AIZS_API_BASE')
        self.api = ApiClient(base_url=_api_base) if _api_base else ApiClient()
        logging.info('MainWindow.__init__: api_bases=%s', getattr(self.api, '_base_urls', []))
        self._current_index = 0
        self._menu_config = {}
        self._menu_order = []
        self._show_renew = True
        self._show_tutorial = True
        self._bottom_notice = ''
        self._after_sales_enabled = False
        self._after_sales_qr_url = ''
        self._after_sales_title = '加入售后群'
        self._after_sales_tip = ''
        self._really_quit = False
        self._tray = None
        logging.info('MainWindow.__init__: 设置窗口基础属性')
        self.setWindowTitle('AI助手')
        self.setMinimumSize(980, 660)
        self.resize(1080, 720)
        self.setStyleSheet(MAIN_STYLESHEET)
        logging.info('MainWindow.__init__: 构建 QStackedWidget')
        self._root_stack = QStackedWidget()
        self.setCentralWidget(self._root_stack)
        logging.info('MainWindow.__init__: 构建 LoginPage')
        self._login_page = LoginPage(self.api)
        self._login_page.login_success.connect(self._on_login_success)
        self._root_stack.addWidget(self._login_page)
        self._main_widget = None
        if self.api.is_logged_in:
            logging.info('MainWindow.__init__: 已登录，进入主界面')
            self._enter_main_app()
        else:
            logging.info('MainWindow.__init__: 未登录，停留在登录页')
            self._root_stack.setCurrentWidget(self._login_page)
        logging.info('MainWindow.__init__: 安排异步初始化系统托盘')
        QTimer.singleShot(0, self._init_tray_safe)
        self._update_dismissed_version = ''
        self._latest_update_data = {}
        self._update_downloader = None
        self._update_progress = None
        self._update_url = ''
        self._update_force = False
        if os.environ.get('WUXIAN_SAFE_MODE'):
            logging.info('MainWindow.__init__: 安全模式启用，跳过自动检查更新')
            self._update_timer = None
        else:
            QTimer.singleShot(1000, self._check_update)
            self._update_timer = QTimer(self)
            self._update_timer.timeout.connect(self._check_update)
            self._update_timer.start(1800000)
        logging.info('MainWindow.__init__: 完成')
    def _on_login_success(self):
        self._enter_main_app()
    def _enter_main_app(self):
        if self._main_widget is None:
            self._build_main_app()
        self._root_stack.setCurrentWidget(self._main_widget)
        QTimer.singleShot(500, self._show_announcements)
    def _is_menu_enabled(self, label: str) -> bool:
        if label == '充值续费':
            return self._show_renew
        else:
            if label == '使用教程':
                return self._show_tutorial
            else:
                key = _MENU_KEY_MAP.get(label)
                if key is None:
                    return True
                else:
                    if not self._menu_config:
                        return True
                    else:
                        val = self._menu_config.get(key, False)
                        if isinstance(val, str):
                            return val.lower() not in ['false', '0', '']
                        else:
                            return bool(val)
    def _build_main_app(self):
        cache = self.api.load_menu_cache()
        self._menu_config = cache.get('menu_config', {})
        self._menu_order = cache.get('menu_order', [])
        self._show_renew = cache.get('show_renew', True)
        self._show_tutorial = cache.get('show_tutorial', True)
        self._env_config = cache.get('env_config', {})
        self._platform_guides = cache.get('platform_guides', {})
        self._bottom_notice = cache.get('bottom_notice', '')
        self._main_widget = QWidget()
        root = QHBoxLayout(self._main_widget)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName('Sidebar')
        sidebar.setFixedWidth(210)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(0)
        logo_area = QWidget()
        logo_area.setStyleSheet('background: transparent;')
        la = QHBoxLayout(logo_area)
        la.setContentsMargins(22, 26, 18, 22)
        la.setSpacing(10)
        logo_lbl = QLabel()
        logo_lbl.setFixedSize(30, 30)
        logo_lbl.setStyleSheet('background: transparent; border: none;')
        _logo_path = os.path.join(sys._MEIPASS if getattr(sys, 'frozen', False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'ai-icon-neon.png')
        if os.path.exists(_logo_path):
            _pm = QPixmap(_logo_path).scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            logo_lbl.setPixmap(_pm)
        name = QLabel('AI助手')
        name.setStyleSheet('color: #ffffff; font-size: 17px; font-weight: 800; letter-spacing: -0.2px; background: transparent;')
        la.addWidget(logo_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        la.addWidget(name)
        la.addStretch()
        sb.addWidget(logo_area)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet('background: rgba(255,255,255,0.06); border: none;')
        sb.addWidget(line)
        sb.addSpacing(12)
        self._nav_buttons = []
        self._nav_index = {}
        self._overview_page = OverviewPage(self.api, menu_config=self._menu_config)
        self._overview_page.navigate_to.connect(self._on_page_navigate)
        self._overview_page.auth_expired.connect(self._on_auth_expired)
        self._overview_page.user_banned.connect(self._on_user_banned)
        self._overview_page.device_blocked.connect(self._on_device_blocked)
        self._overview_page.refresh_requested.connect(self._on_overview_refresh)
        self._overview_page.init_data_loaded.connect(self._on_init_data_loaded)
        self._cursor_page = CursorPage(self.api)
        self._overview_page.init_data_loaded.connect(self._cursor_page.load_init_data)
        self._cursor_page.navigate_to.connect(self._on_page_navigate)
        page_map = {'首页': self._overview_page, 'Cursor': self._cursor_page}
        self._page_map = page_map
        self._distribute_guides()
        self._stack = QStackedWidget()
        stack_idx = 0
        nav_container = QWidget()
        nav_container.setStyleSheet('background: transparent;')
        self._nav_layout = QVBoxLayout(nav_container)
        self._nav_layout.setContentsMargins(0, 0, 0, 0)
        self._nav_layout.setSpacing(0)
        for label in _ordered_menus(self._menu_order):
            btn = SidebarButton(label)
            btn.clicked.connect(lambda *_, t=label: self._on_nav_click(t))
            btn.setVisible(self._is_menu_enabled(label))
            self._nav_layout.addWidget(btn)
            self._nav_buttons.append((label, btn))
            if label in page_map:
                self._stack.addWidget(page_map[label])
                self._nav_index[label] = stack_idx
                stack_idx += 1
        sb.addWidget(nav_container)
        sb.addStretch()
        user_area = QWidget()
        user_area.setStyleSheet('background: transparent;')
        ua = QVBoxLayout(user_area)
        ua.setContentsMargins(14, 10, 14, 16)
        ua.setSpacing(8)
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet('background: rgba(255,255,255,0.06); border: none;')
        ua.addWidget(sep)
        info = self.api.user_info
        email_str = info.get('email', '')
        nick_str = info.get('nickname', email_str.split('@')[0] if email_str else '')
        user_card = QPushButton()
        user_card.setFixedHeight(54)
        user_card.setCursor(Qt.CursorShape.PointingHandCursor)
        user_card.setStyleSheet('QPushButton { background: rgba(255,255,255,0.06); border-radius: 10px; border: none;  text-align: left; padding: 0; }QPushButton:hover { background: rgba(255,255,255,0.10); }QPushButton:pressed { background: rgba(255,255,255,0.14); }')
        user_card.clicked.connect(self._show_profile_popup)
        ucl = QHBoxLayout(user_card)
        ucl.setContentsMargins(10, 8, 10, 8)
        ucl.setSpacing(10)
        initials = _user_initials(nick_str)
        avatar_color = _avatar_gradient(nick_str)
        avatar = QLabel(initials)
        avatar.setFixedSize(34, 34)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet(f'background: {avatar_color}; color: #ffffff; font-size: 13px; font-weight: 700; border-radius: 17px; border: none; letter-spacing: 0.5px;')
        user_col = QVBoxLayout()
        user_col.setSpacing(1)
        self._sidebar_nick_lbl = QLabel(nick_str)
        self._sidebar_nick_lbl.setStyleSheet('color: rgba(255,255,255,0.9); font-size: 12px; font-weight: 700; background: transparent; border: none;')
        self._sidebar_nick_lbl.setToolTip(email_str)
        email_short = email_str[:22] + '...' if len(email_str) > 22 else email_str
        email_lbl = QLabel(email_short)
        email_lbl.setStyleSheet('color: rgba(255,255,255,0.35); font-size: 10px; background: transparent; border: none;')
        user_col.addWidget(self._sidebar_nick_lbl)
        user_col.addWidget(email_lbl)
        gear_icon = QLabel('⚙')
        gear_icon.setStyleSheet('color: rgba(255,255,255,0.4); font-size: 20px; background: transparent; border: none;')
        gear_icon.setFixedWidth(24)
        ucl.addWidget(avatar)
        ucl.addLayout(user_col, 1)
        ucl.addWidget(gear_icon)
        ua.addWidget(user_card)
        self._avatar_label = avatar
        self._bottom_notice_lbl = _CopyableNoticeLabel(self._bottom_notice)
        self._bottom_notice_lbl.setVisible(bool(self._bottom_notice))
        ua.addWidget(self._bottom_notice_lbl)
        self._after_sales_btn = QPushButton('售后群')
        self._after_sales_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._after_sales_btn.setStyleSheet('QPushButton{background:rgba(255,255,255,0.06);color:#cbd5e1;border:1px solid rgba(255,255,255,0.12);border-radius:6px;padding:6px 10px;font-size:12px;margin:6px 8px 0 8px;}QPushButton:hover{background:rgba(255,255,255,0.14);color:#fff;}')
        self._after_sales_btn.clicked.connect(self._show_after_sales_dialog)
        self._after_sales_btn.setVisible(self._after_sales_enabled and bool(self._after_sales_qr_url))
        ua.addWidget(self._after_sales_btn)
        ver_row = QWidget()
        ver_row.setStyleSheet('background: transparent;')
        ver_l = QHBoxLayout(ver_row)
        ver_l.setContentsMargins(0, 0, 0, 0)
        ver_l.setSpacing(6)
        ver = QLabel(f'v{APP_VERSION}')
        ver.setStyleSheet('color: rgba(255,255,255,0.25); font-size: 10px; background: transparent; border: none; padding: 0 8px;')
        ver_l.addWidget(ver)
        self._update_badge = QPushButton('⬆ 有新版本')
        self._update_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_badge.setVisible(False)
        self._update_badge.setToolTip('当前不是最新版本，点击查看并更新')
        self._update_badge.setStyleSheet('QPushButton{background:#f59e0b;color:#fff;border:none;border-radius:7px;font-size:10px;font-weight:700;padding:1px 8px;}QPushButton:hover{background:#d97706;}')
        self._update_badge.clicked.connect(self._on_update_badge_clicked)
        ver_l.addWidget(self._update_badge)
        ver_l.addStretch()
        ua.addWidget(ver_row)
        sb.addWidget(user_area)
        root.addWidget(sidebar)
        content = QFrame()
        content.setObjectName('ContentArea')
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self._stack)
        root.addWidget(content, 1)
        self._root_stack.addWidget(self._main_widget)
        self._set_active_nav('首页')
    def _on_init_data_loaded(self, data: dict):
        """Extract config from init response and update sidebar + overview visibility."""
        import json as _json
        embedded = data.get('_config') or {}
        if not embedded:
            return None
        else:
            try:
                mc = embedded.get('client_menus', '{}')
                self._pending_menu_config = _json.loads(mc) if isinstance(mc, str) else mc if isinstance(mc, dict) else {}
                mo = embedded.get('client_menu_order', '[]')
                self._pending_menu_order = _json.loads(mo) if isinstance(mo, str) else mo if isinstance(mo, list) else []
                self._pending_show_renew = str(embedded.get('show_renew', 'true')).lower()!= 'false'
                self._pending_show_tutorial = str(embedded.get('show_tutorial', 'true')).lower()!= 'false'
                ec = embedded.get('env_config', '{}')
                self._pending_env_config = _json.loads(ec) if isinstance(ec, str) else ec if isinstance(ec, dict) else {}
                pg = embedded.get('platform_guides', '{}')
                self._pending_platform_guides = _json.loads(pg) if isinstance(pg, str) else pg if isinstance(pg, dict) else {}
                self._pending_bottom_notice = str(embedded.get('bottom_notice', ''))
                self._pending_after_sales_enabled = str(embedded.get('after_sales_enabled', 'false')).lower() == 'true'
                self._pending_after_sales_qr_url = str(embedded.get('after_sales_qr_url', '') or '')
                self._pending_after_sales_title = str(embedded.get('after_sales_title', '加入售后群') or '加入售后群')
                self._pending_after_sales_tip = str(embedded.get('after_sales_tip', '') or '')
            except Exception:
                self._pending_menu_config = None
                return None
            self._apply_menu_refresh()
    @Slot()
    def _apply_menu_refresh(self):
        new_config = getattr(self, '_pending_menu_config', None)
        new_order = getattr(self, '_pending_menu_order', None)
        if new_config is None:
            return None
        else:
            self._menu_config = new_config
            if new_order is not None:
                self._menu_order = new_order
            if getattr(self, '_pending_show_renew', None) is not None:
                self._show_renew = self._pending_show_renew
            if getattr(self, '_pending_show_tutorial', None) is not None:
                self._show_tutorial = self._pending_show_tutorial
            desired = _ordered_menus(self._menu_order)
            btn_map = {label: btn for label, btn in self._nav_buttons}
            if self._nav_layout:
                for label in desired:
                    btn = btn_map.get(label)
                    if btn:
                        self._nav_layout.removeWidget(btn)
                        self._nav_layout.addWidget(btn)
            for label, btn in self._nav_buttons:
                btn.setVisible(self._is_menu_enabled(label))
            self._overview_page.update_menu_config(self._menu_config)
            pending_guides = getattr(self, '_pending_platform_guides', None)
            if isinstance(pending_guides, dict):
                self._platform_guides = pending_guides
            pending_env = getattr(self, '_pending_env_config', None)
            if isinstance(pending_env, dict):
                self._env_config = pending_env
            pending_notice = getattr(self, '_pending_bottom_notice', None)
            if pending_notice is not None:
                self._bottom_notice = pending_notice
                if hasattr(self, '_bottom_notice_lbl'):
                    self._bottom_notice_lbl.setText(self._bottom_notice)
                    self._bottom_notice_lbl.setVisible(bool(self._bottom_notice))
            if getattr(self, '_pending_after_sales_enabled', None) is not None:
                self._after_sales_enabled = self._pending_after_sales_enabled
                self._after_sales_qr_url = getattr(self, '_pending_after_sales_qr_url', '') or ''
                self._after_sales_title = getattr(self, '_pending_after_sales_title', '加入售后群') or '加入售后群'
                self._after_sales_tip = getattr(self, '_pending_after_sales_tip', '') or ''
                if hasattr(self, '_after_sales_btn'):
                    self._after_sales_btn.setVisible(self._after_sales_enabled and bool(self._after_sales_qr_url))
            self.api.save_menu_cache(self._menu_config, self._menu_order, self._show_renew, self._show_tutorial, self._env_config, self._platform_guides, bottom_notice=self._bottom_notice)
            self._distribute_guides()
    def _distribute_guides(self):
        _GUIDE_PAGE_MAP = {'cursor': getattr(self, '_cursor_page', None)}
        guides = self._platform_guides or {}
        for key, page in _GUIDE_PAGE_MAP.items():
            if page is None or not hasattr(page, 'set_guide'):
                continue
            else:
                entry = guides.get(key, {})
                if isinstance(entry, dict) and entry.get('enabled'):
                    page.set_guide(entry.get('content', ''))
                else:
                    page.set_guide(None)
    def _on_auth_expired(self):
        self.api.logout()
        if self._main_widget:
            self._root_stack.removeWidget(self._main_widget)
            self._main_widget.deleteLater()
            self._main_widget = None
        self._root_stack.setCurrentWidget(self._login_page)
        QMessageBox.warning(self, '登录已过期', '您的登录已过期，请重新登录。')
    def _on_user_banned(self, message: str):
        """账号被后台拉黑：清登录态、回到登录页、给出明确提示。\n\n        不复用 _on_auth_expired 是因为弹窗文案不同，避免误导用户去尝试重新登录。\n        登录页本身也会拒绝被封用户（ClientUserService.login 已有 banned 校验）。\n        """
        self.api.logout()
        if self._main_widget:
            self._root_stack.removeWidget(self._main_widget)
            self._main_widget.deleteLater()
            self._main_widget = None
        self._root_stack.setCurrentWidget(self._login_page)
        QMessageBox.critical(self, '账号已被封禁', (message or '账号已被封禁，请联系管理员').strip())
    def _on_device_blocked(self, message: str):
        """设备被后台拉黑：该设备调不通任何后端接口，直接给出阻断提示并退出程序。\n\n        与封号不同，这是设备级封禁，重新登录也无意义，所以提示后直接关闭客户端。\n        """
        try:
            self.api.logout()
        except Exception:
            pass
        QMessageBox.critical(self, '网络设备异常', (message or '网络设备异常，请联系客服处理').strip())
        QApplication.quit()
    def _show_profile_popup(self):
        dlg = ProfileDialog(self.api, self)
        dlg.nickname_changed.connect(self._on_nickname_changed)
        dlg.exec()
        if getattr(dlg, '_logout_requested', False):
            self._do_logout_action()
    def _on_nickname_changed(self, new_nick: str):
        if hasattr(self, '_sidebar_nick_lbl'):
            self._sidebar_nick_lbl.setText(new_nick)
        if hasattr(self, '_avatar_label'):
            initials = _user_initials(new_nick)
            self._avatar_label.setText(initials)
            avatar_color = _avatar_gradient(new_nick)
            self._avatar_label.setStyleSheet(f'background: {avatar_color}; color: #ffffff; font-size: 13px; font-weight: 700; border-radius: 17px; border: none; letter-spacing: 0.5px;')
    def _on_logout(self):
        reply = QMessageBox.question(self, '退出登录', '确认退出当前账号？', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self._do_logout_action()
    def _do_logout_action(self):
        self.api.logout()
        if self._main_widget:
            self._root_stack.removeWidget(self._main_widget)
            self._main_widget.deleteLater()
            self._main_widget = None
        self._root_stack.setCurrentWidget(self._login_page)
    def _on_nav_click(self, name: str):
        if name == '使用教程':
            url = self.api.get_tutorial_url() or TUTORIAL_URL_FALLBACK
            QDesktopServices.openUrl(QUrl(url))
            return None
        else:
            if name == '充值续费':
                url = self.api.get_renew_url()
                if url:
                    QDesktopServices.openUrl(QUrl(url))
                else:
                    QMessageBox.information(self, '充值续费', '暂未配置充值续费链接，请联系客服。')
                return None
            else:
                self._set_active_nav(name)
    def _on_page_navigate(self, target: str):
        self._on_nav_click(target)
    def _set_active_nav(self, name: str):
        idx = self._nav_index.get(name, 0)
        self._current_index = idx
        self._stack.setCurrentIndex(idx)
        for label, btn in self._nav_buttons:
            btn.set_active(self._nav_index.get(label, (-1)) == idx)
    def _show_announcements(self):
        import threading
        def _bg():
            try:
                r = self.api.get_type_msg()
                self._ann_data = r.get('data', []) if r.get('success') else []
            except Exception:
                self._ann_data = []
            QMetaObject.invokeMethod(self, '_apply_announcements', Qt.ConnectionType.QueuedConnection)
        threading.Thread(target=_bg, daemon=True).start()
    @Slot()
    def _apply_announcements(self):
        data = getattr(self, '_ann_data', [])
        if data:
            AnnouncementDialog.show_announcements(data, self)
    def _show_after_sales_dialog(self):
        from ui.dialogs.after_sales_dialog import AfterSalesDialog
        url = self._after_sales_qr_url
        if not url:
            return None
        else:
            if url.startswith('/'):
                url = self.api.base_url.rstrip('/') + url
            AfterSalesDialog.show_qr(title=self._after_sales_title or '加入售后群', qr_url=url, tip=self._after_sales_tip or '', parent=self)
    def _init_tray_safe(self):
        """事件循环里执行的托盘初始化兜底入口。\n        即使托盘抛异常或某个调用失败，也不会影响主窗口。\n        """
        try:
            self._init_tray()
            logging.info('系统托盘初始化完成')
        except Exception:
            logging.exception('系统托盘初始化失败，已跳过托盘功能')
            self._tray = None
    def _init_tray(self):
        # irreducible cflow, using cdg fallback
        # ***<module>.MainWindow._init_tray: Failure: Compilation Error
        try:
            flag_path = os.path.join(CONFIG_DIR, 'disable_tray.flag')
            if os.path.exists(flag_path) or os.environ.get('WUXIAN_NO_TRAY'):
                logging.info('检测到 disable_tray.flag 或 WUXIAN_NO_TRAY，跳过托盘初始化')
                self._tray = None
                return
            if not QSystemTrayIcon.isSystemTrayAvailable():
                logging.info('系统托盘不可用，跳过托盘初始化')
                self._tray = None
                return None
            else:
                if getattr(sys, 'frozen', False):
                    base = sys._MEIPASS
                else:
                    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                icon_path = os.path.join(base, 'assets', 'ai-icon-neon.png')
                icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()
                self._tray = QSystemTrayIcon(icon, self)
                self._tray.setToolTip('AI助手 — 后台运行中')
                menu = QMenu()
                show_action = QAction('显示主窗口', self)
                show_action.triggered.connect(self._tray_show_window)
                menu.addAction(show_action)
                menu.addSeparator()
                quit_action = QAction('退出', self)
                quit_action.triggered.connect(self._tray_quit)
                menu.addAction(quit_action)
                self._tray.setContextMenu(menu)
                self._tray.activated.connect(self._on_tray_activated)
                self._tray.show()
        except Exception:
            pass
    def _tray_show_window(self):
        self.show()
        self.raise_()
        self.activateWindow()
    def _tray_quit(self):
        self._really_quit = True
        if self._tray:
            self._tray.hide()
        self.close()
    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._tray_show_window()
    def closeEvent(self, event):
        if self._tray and self._tray.isVisible() and (not self._really_quit):
            self.hide()
            self._tray.showMessage('AI助手', '已最小化到系统托盘，无感换号服务持续运行中。', QSystemTrayIcon.MessageIcon.Information, 2000)
            event.ignore()
            return None
        else:
            event.accept()
    def _on_overview_refresh(self):
        """首页点「刷新」时触发：在刷新余额的同时检查新版本与公告。\n\n        手动刷新属于明确的用户动作，因此清掉本次会话的\"稍后提醒\"标记，\n        若服务端有新版本则重新弹出更新窗。\n        """
        self._update_dismissed_version = ''
        self._check_update()
        self._show_announcements()
    def _check_update(self):
        """在后台线程检查更新，避免阻塞主线程 UI。"""
        import threading
        def _bg():
            try:
                resp = self.api.check_update(APP_VERSION)
                self._update_resp = resp
            except Exception:
                self._update_resp = {}
            QMetaObject.invokeMethod(self, '_apply_update_check', Qt.ConnectionType.QueuedConnection)
        threading.Thread(target=_bg, daemon=True).start()
    @Slot()
    def _apply_update_check(self):
        # irreducible cflow, using cdg fallback
        # ***<module>.MainWindow._apply_update_check: Failure: Compilation Error
        try:
            resp = getattr(self, '_update_resp', {})
            if not resp.get('success'):
                return
            data = resp.get('data') or {}
            if not data.get('needUpdate'):
                self._update_dismissed_version = ''
                self._latest_update_data = {}
                if getattr(self, '_update_badge', None):
                    self._update_badge.setVisible(False)
                return
            self._latest_update_data = dict(data)
            if getattr(self, '_update_badge', None):
                self._update_badge.setVisible(True)
            latest = data.get('latest', '')
            force = data.get('forceUpdate', False)
            if not force and latest == self._update_dismissed_version:
                return
            if not self.isVisible() and self._tray and self._tray.isVisible():
                self._tray.showMessage('发现新版本', f'v{latest} 已发布（当前 v{APP_VERSION}），请打开 AI助手 进行更新。', QSystemTrayIcon.MessageIcon.Information, 5000)
                if not force:
                    return
            self._present_update_dialog(data)
        except Exception:
            return None
    def _on_update_badge_clicked(self):
        """点击版本号旁的\"有新版本\"图标 → 重新弹出更新窗（忽略本次会话的\"稍后提醒\"）。"""
        data = getattr(self, '_latest_update_data', {})
        if data:
            self._present_update_dialog(data)
    def _present_update_dialog(self, data: dict):
        try:
            from core import app_updater
            latest = data.get('latest', '')
            url = data.get('downloadUrl', '')
            browser_url = data.get('browserDownloadUrl', '') or url
            msg = data.get('updateMessage', '')
            force = data.get('forceUpdate', False)
            can_inapp = bool(url) and app_updater.is_frozen()
            text = f'发现新版本 v{latest}（当前 v{APP_VERSION}）'
            if msg:
                text += f'\n\n更新内容：\n{msg}'
            if force:
                text += '\n\n⚠ 此版本为必须更新版本，请更新后再使用。'
            if can_inapp:
                text += '\n\n点击「立即更新」将自动下载并安装，完成后自动重启。'
            else:
                if browser_url:
                    text += '\n\n点击「前往下载」跳转到下载页面。'
            box = QMessageBox(self)
            box.setWindowTitle('版本更新')
            box.setText(text)
            box.setIcon(QMessageBox.Icon.Warning if force else QMessageBox.Icon.Information)
            update_btn = None
            browser_btn = None
            if can_inapp:
                update_btn = box.addButton('立即更新', QMessageBox.ButtonRole.AcceptRole)
                browser_btn = box.addButton('用浏览器下载', QMessageBox.ButtonRole.ActionRole)
            else:
                if browser_url:
                    browser_btn = box.addButton('前往下载', QMessageBox.ButtonRole.AcceptRole)
            if force:
                if not browser_url:
                    box.addButton('我知道了（退出）', QMessageBox.ButtonRole.AcceptRole)
                else:
                    box.addButton('退出程序', QMessageBox.ButtonRole.RejectRole)
            else:
                box.addButton('稍后提醒', QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if update_btn is not None and clicked == update_btn:
                self._start_in_app_update(data)
                return
            else:
                if browser_btn is not None and clicked == browser_btn:
                    QDesktopServices.openUrl(QUrl(browser_url))
                    if force:
                        self._really_quit = True
                        self.close()
                    return None
                else:
                    if force:
                        self._really_quit = True
                        self.close()
                        return
                    else:
                        self._update_dismissed_version = latest
        except Exception:
            return None
    def _start_in_app_update(self, data: dict):
        # irreducible cflow, using cdg fallback
        # ***<module>.MainWindow._start_in_app_update: Failure: Compilation Error
        from core import app_updater
        url = data.get('downloadUrl', '')
        sha = data.get('sha256', '')
        browser_url = data.get('browserDownloadUrl', '') or url
        if not url:
            return None
        if not app_updater.is_frozen():
            QDesktopServices.openUrl(QUrl(browser_url))
            return None
        if getattr(self, '_update_downloader', None) is not None:
            if self._update_downloader.isRunning():
                return
        self._update_force = bool(data.get('forceUpdate', False))
        self._update_url = url
        self._update_browser_url = browser_url
        dest = os.path.join(app_updater.update_dir(), app_updater.suggested_filename(url))
        dlg = _UpdateProgressDialog(self)
        self._update_progress = dlg
        worker = _UpdateDownloader(url, dest, sha, self)
        worker.progressed.connect(self._on_update_progress)
        worker.completed.connect(self._on_update_downloaded)
        dlg.canceled.connect(worker.cancel)
        self._update_downloader = worker
        dlg.show()
        worker.start()
    @Slot(int, int)
    def _on_update_progress(self, done: int, total: int):
        dlg = getattr(self, '_update_progress', None)
        if dlg is None:
            return None
        else:
            mb = 1048576
            if total > 0:
                dlg.set_maximum(100)
                dlg.set_value(int(done * 100 / total))
                dlg.set_label(f'正在下载新版本… {done // mb} / {total // mb} MB')
            else:
                dlg.set_maximum(0)
                dlg.set_label(f'正在下载新版本… {done // mb} MB')
    @Slot(bool, str, str)
    def _on_update_downloaded(self, ok: bool, path: str, err: str):
        from core import app_updater
        dlg = getattr(self, '_update_progress', None)
        if dlg is not None:
            dlg.close()
            self._update_progress = None
        self._update_downloader = None
        url = getattr(self, '_update_browser_url', '') or getattr(self, '_update_url', '')
        force = getattr(self, '_update_force', False)
        if not ok:
            if err == 'cancelled':
                return None
            else:
                box = QMessageBox(self)
                box.setWindowTitle('更新失败')
                box.setIcon(QMessageBox.Icon.Warning)
                box.setText(f'自动更新失败：{err}\n\n可改用浏览器手动下载安装。')
                gb = box.addButton('浏览器下载', QMessageBox.ButtonRole.AcceptRole)
                box.addButton('取消', QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() == gb and url:
                        QDesktopServices.openUrl(QUrl(url))
                return None
        else:
            applied, stage = app_updater.apply_update(path)
            if not applied:
                box = QMessageBox(self)
                box.setWindowTitle('更新')
                box.setIcon(QMessageBox.Icon.Warning)
                box.setText(f'无法自动安装：{stage}\n\n可改用浏览器手动下载安装。')
                gb = box.addButton('浏览器下载', QMessageBox.ButtonRole.AcceptRole)
                box.addButton('取消', QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() == gb and url:
                        QDesktopServices.openUrl(QUrl(url))
                return None
            else:
                QMessageBox.information(self, '更新', '新版本已下载完成，程序将关闭并自动完成安装，随后自动重启。')
                self._really_quit = True
                QApplication.quit()
                os._exit(0)