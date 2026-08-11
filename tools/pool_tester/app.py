"""Cursor 号池助手桌面界面。

业务逻辑委托给 ApiClient、SwitchBridge、account_store、config_bundle 等模块。
"""
from __future__ import annotations

import json
import os
import random
import sys
import threading
from datetime import datetime
from typing import Callable

from app_paths import bootstrap_paths

bootstrap_paths()

from PySide6.QtCore import QObject, Qt, QRectF, QSize, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette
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
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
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
    export_accounts,
    get_account_by_id,
    get_accounts_needing_probe,
    load_accounts,
    load_auth_state,
    load_config,
    mark_account_used,
    save_config,
    summarize_accounts,
    update_status,
    update_auth_state_from_init,
    update_probe_results_batch,
)
from account_probe_bridge import PROBE_MAX_WORKERS, classify_for_ui, probe_accounts_batch
from auth_state import has_saved_user_session, save_local_activated_flag
from config_bundle import (
    config_paths,
    current_device_code,
    export_bundle,
    import_bundle,
    reset_device_code,
)
from app_icon import load_app_icon
from version import APP_NAME
from switch_bridge import SwitchBridge, SwitchOutcome
from seamless_bootstrap import sync_seamless_config, wire_seamless_server
from startup_splash import create_startup_overlay
from db_backup_bridge import db_path_display, list_backup_rows, run_backup, run_delete, run_restore
from ui_styles import APP_STYLESHEET
from api.client import ApiClient


SWITCH_COOLDOWN_SECONDS = 60
NAV_ITEMS = ["授权登录", "设备克隆", "对话备份", "号池切号", "账号库", "日志"]
PAGE_POOL = 3
_POOL_LOG_MARKERS = (
    "【拉取",
    "【切号",
    "【探测",
    "下次拉取",
    "定时拉取",
    "定时探测",
    "开始定时",
    "已停止定时",
    "号池",
    "自动换号",
    "seamless",
    "额度查询",
    "剩余额度",
)


def _truncate_text(text: str, max_len: int = 48) -> str:
    text = str(text or "")
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def _format_expire_time(raw: str) -> str:
    """到期时间仅依据 end_time 字段；unlimited 表示额度无限，与到期无关。"""
    raw = str(raw or "").strip()
    if not raw:
        return "—"
    return raw.replace("T", " ")[:19]


def _format_fetched_at(raw: str) -> str:
    raw = str(raw or "").strip()
    return raw.replace("T", " ")[:19] if raw else "—"


def _status_label(status: str) -> tuple[str, str]:
    s = str(status or "available").lower()
    if s in ("available", "ok", "ready"):
        return "可用", "StatusBadgeAvailable"
    if s in ("used", "disabled", "bad"):
        return "已用", "StatusBadgeUsed"
    return status or "—", "StatusBadgeDefault"


def _effective_usage_percent(account: dict) -> int | None:
    """用量条与探测判定统一口径：周期用量与撞墙口径取较高值。"""
    pct = account.get("probe_percent")
    wall = account.get("probe_wall_percent")
    values: list[float] = []
    if isinstance(pct, (int, float)):
        values.append(float(pct))
    if isinstance(wall, (int, float)):
        values.append(float(wall))
    if not values:
        return None
    return max(0, min(100, int(round(max(values)))))


def _usage_bar_info(account: dict) -> tuple[int | None, str, str]:
    """返回 (用量百分比 0-100 或 None, 进度条配色 ok/warn/full, tooltip)。"""
    probe_status = str(account.get("probe_status") or "").lower()
    pct = account.get("probe_percent")
    wall = account.get("probe_wall_percent")
    msg = str(account.get("probe_message") or "")
    value = _effective_usage_percent(account)
    if value is not None:
        parts: list[str] = []
        if isinstance(pct, (int, float)):
            parts.append(f"周期用量 {int(round(float(pct)))}%")
        if isinstance(wall, (int, float)):
            parts.append(f"撞墙口径 {int(round(float(wall)))}%")
        tip = msg or " · ".join(parts) or f"用量 {value}%"
        if probe_status == "limited" or value >= 100:
            return value, "full", tip
        if value >= 80:
            return value, "warn", tip
        return value, "ok", tip
    if probe_status == "expired":
        return None, "", msg or "Token 已过期"
    if probe_status in ("throttled", "network_error"):
        return None, "", msg or "探测未确定"
    api_msg = str(account.get("api_message") or "")
    return None, "", msg or api_msg or "尚未探测"


class UsageBarWidget(QWidget):
    """胶囊用量条 — 随列宽自适应，轨道与填充均为完整圆角。"""

    _PALETTES = {
        "ok": ("#22c55e", "#e8edf3", "#ffffff", "#475569"),
        "warn": ("#f97316", "#ffedd5", "#ffffff", "#9a3412"),
        "full": ("#ef4444", "#fee2e2", "#ffffff", "#991b1b"),
    }

    def __init__(self, value: int, variant: str = "ok", parent=None):
        super().__init__(parent)
        self._value = max(0, min(100, int(value)))
        self._variant = variant if variant in self._PALETTES else "ok"
        self.setMinimumHeight(22)
        self.setMaximumHeight(22)
        self.setMinimumWidth(72)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event) -> None:
        fill_c, track_c, text_on_fill, text_on_track = self._PALETTES[self._variant]
        inset_x, inset_y = 1.0, 1.0
        rect = QRectF(
            inset_x,
            inset_y,
            max(0.0, self.width() - inset_x * 2),
            max(0.0, self.height() - inset_y * 2),
        )
        if rect.width() < 4 or rect.height() < 4:
            return

        radius = rect.height() / 2.0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        pill = QPainterPath()
        pill.addRoundedRect(rect, radius, radius)

        painter.setBrush(QColor(track_c))
        painter.drawPath(pill)

        if self._value > 0:
            fill_w = rect.width() * self._value / 100.0
            if fill_w >= rect.width() - 0.5:
                painter.setBrush(QColor(fill_c))
                painter.drawPath(pill)
            elif fill_w > 0:
                fill_path = QPainterPath()
                fill_rect = QRectF(rect.x(), rect.y(), fill_w, rect.height())
                fill_r = min(radius, fill_w / 2.0)
                fill_path.addRoundedRect(fill_rect, fill_r, fill_r)
                painter.setBrush(QColor(fill_c))
                painter.drawPath(fill_path)

        painter.setPen(QColor(text_on_fill if self._value >= 52 else text_on_track))
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            rect,
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            f"{self._value}%",
        )


class DonutChartWidget(QWidget):
    """小尺寸环形图。"""

    def __init__(
        self,
        segments: list[tuple[int, str]] | None = None,
        *,
        hole_ratio: float = 0.58,
        parent=None,
    ):
        super().__init__(parent)
        self._segments: list[tuple[int, str]] = []
        self._hole_ratio = hole_ratio
        self.setMinimumSize(88, 88)
        if segments:
            self.set_segments(segments)

    def set_segments(self, segments: list[tuple[int, str]]) -> None:
        self._segments = [(max(0, int(value)), color) for value, color in segments if int(value) > 0]
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(120, 120)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        self._paint_donut(painter, rect, self._segments, self._hole_ratio)

    @staticmethod
    def _paint_donut(
        painter: QPainter,
        rect: QRectF,
        segments: list[tuple[int, str]],
        hole_ratio: float,
    ) -> None:
        total = sum(value for value, _ in segments)
        if total <= 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#e2e8f0"))
            painter.drawEllipse(rect)
            return
        outer = min(rect.width(), rect.height())
        cx, cy = rect.center().x(), rect.center().y()
        r_outer = outer / 2.0
        r_inner = r_outer * hole_ratio
        start = 90.0
        for value, color in segments:
            span = value / total * 360.0
            if span <= 0:
                continue
            path = QPainterPath()
            path.moveTo(cx, cy)
            path.arcTo(cx - r_outer, cy - r_outer, r_outer * 2, r_outer * 2, start, -span)
            path.closeSubpath()
            inner = QPainterPath()
            inner.addEllipse(cx - r_inner, cy - r_inner, r_inner * 2, r_inner * 2)
            path = path.subtracted(inner)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawPath(path)
            start -= span


class StackedBarChartWidget(QWidget):
    """横向堆叠条形图。"""

    def __init__(self, segments: list[tuple[int, str]] | None = None, parent=None):
        super().__init__(parent)
        self._segments: list[tuple[int, str]] = []
        self.setMinimumHeight(18)
        self.setMaximumHeight(18)
        if segments:
            self.set_segments(segments)

    def set_segments(self, segments: list[tuple[int, str]]) -> None:
        self._segments = [(max(0, int(value)), color) for value, color in segments if int(value) > 0]
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        total = sum(value for value, _ in self._segments)
        if total <= 0 or rect.width() <= 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#e2e8f0"))
            painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
            return
        radius = rect.height() / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e2e8f0"))
        painter.drawRoundedRect(rect, radius, radius)
        x = rect.x()
        for idx, (value, color) in enumerate(self._segments):
            width = rect.width() * value / total
            if width <= 0:
                continue
            segment = QRectF(x, rect.y(), width, rect.height())
            if idx == 0 and len(self._segments) == 1:
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(segment, radius, radius)
            elif idx == 0:
                path = QPainterPath()
                path.addRoundedRect(segment, radius, radius)
                clip = QPainterPath()
                clip.addRect(segment.x(), segment.y(), segment.width() + radius, segment.height())
                painter.setBrush(QColor(color))
                painter.drawPath(path.intersected(clip))
            elif idx == len(self._segments) - 1:
                path = QPainterPath()
                path.addRoundedRect(segment, radius, radius)
                clip = QPainterPath()
                clip.addRect(segment.x() - radius, segment.y(), segment.width() + radius, segment.height())
                painter.setBrush(QColor(color))
                painter.drawPath(path.intersected(clip))
            else:
                painter.setBrush(QColor(color))
                painter.drawRect(segment)
            x += width


class AccountStatsChipWidget(QWidget):
    """账号库统计摘要：迷你环形图 + 可切/已满/已用。"""

    clicked = Signal()

    _PROBE_COLORS = {
        "ok": "#22c55e",
        "warn": "#f97316",
        "limited": "#ef4444",
        "expired": "#a855f7",
        "unprobed": "#cbd5e1",
        "unknown": "#94a3b8",
        "other": "#64748b",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AccountStatsChip")
        self.setFixedHeight(40)
        self.setMinimumWidth(228)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stats: dict = {}
        self._summary = "暂无账号"
        self._enabled = False

    def set_stats(self, stats: dict) -> None:
        self._stats = stats
        total = int(stats.get("total") or 0)
        if total <= 0:
            self._enabled = False
            self._summary = "暂无账号"
        else:
            self._enabled = True
            combo = stats.get("combo") or {}
            probe = stats.get("probe") or {}
            local = stats.get("local") or {}
            ready = int(combo.get("ready") or 0)
            limited = int(probe.get("limited") or 0)
            used = int(local.get("used") or 0)
            self._summary = f"可切 {ready}  ·  已满 {limited}  ·  已用 {used}"
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._enabled and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        painter.setPen(QColor("#dbe3ee"))
        painter.setBrush(QColor("#f8fafc"))
        painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        if not self._enabled:
            painter.setPen(QColor("#94a3b8"))
            font = QFont(self.font())
            font.setPixelSize(12)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self._summary)
            return
        probe = self._stats.get("probe") or {}
        segments = [
            (int(probe.get(key) or 0), color)
            for key, color in self._PROBE_COLORS.items()
            if int(probe.get(key) or 0) > 0
        ]
        chart_size = 28.0
        chart_x = 8.0
        chart_y = (rect.height() - chart_size) / 2.0
        DonutChartWidget._paint_donut(
            painter,
            QRectF(chart_x, chart_y, chart_size, chart_size),
            segments,
            0.58,
        )
        painter.setPen(QColor("#334155"))
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setBold(True)
        painter.setFont(font)
        text_rect = QRectF(
            chart_x + chart_size + 8,
            0,
            rect.width() - chart_x - chart_size - 12,
            rect.height(),
        )
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self._summary,
        )


class AppDialog(QDialog):
    """统一信息/确认弹窗 — 替代系统 QMessageBox。"""

    def __init__(
        self,
        parent=None,
        *,
        title: str,
        message: str = "",
        lines: list[str] | None = None,
        note: str = "",
        kind: str = "info",
        ok_text: str = "好的",
        confirm_text: str = "确定",
        cancel_text: str = "取消",
        show_cancel: bool = False,
        danger: bool = False,
    ):
        super().__init__(parent)
        self.setObjectName("AppDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(400)
        self.setMaximumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        title_lbl = QLabel(title)
        title_lbl.setObjectName("AppDialogTitle")
        root.addWidget(title_lbl)

        if message:
            msg_lbl = QLabel(message)
            msg_lbl.setObjectName("AppDialogMessage")
            msg_lbl.setWordWrap(True)
            msg_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            root.addWidget(msg_lbl)

        if lines:
            tips_panel = QFrame()
            tips_panel.setObjectName("AppDialogTipsPanel")
            tips_lay = QVBoxLayout(tips_panel)
            tips_lay.setContentsMargins(14, 12, 14, 12)
            tips_lay.setSpacing(8)
            for tip in lines:
                row = QHBoxLayout()
                row.setSpacing(8)
                dot = QLabel("•")
                dot.setObjectName("AppDialogBullet")
                dot.setFixedWidth(12)
                line = QLabel(tip)
                line.setObjectName("AppDialogTip")
                line.setWordWrap(True)
                line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
                row.addWidget(line, 1)
                tips_lay.addLayout(row)
            root.addWidget(tips_panel)

        if note:
            note_lbl = QLabel(note)
            note_obj = "AppDialogNoteError" if kind == "error" else "AppDialogNote"
            note_lbl.setObjectName(note_obj)
            note_lbl.setWordWrap(True)
            root.addWidget(note_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        if show_cancel:
            cancel_btn = QPushButton(cancel_text)
            cancel_btn.setObjectName("SwitchConfirmCancelBtn")
            cancel_btn.setFixedHeight(36)
            cancel_btn.setMinimumWidth(88)
            cancel_btn.clicked.connect(self.reject)
            btn_row.addWidget(cancel_btn)
            action_btn = QPushButton(confirm_text)
            action_btn.setObjectName("DangerBtn" if danger else "PrimaryBtn")
            action_btn.setFixedHeight(36)
            action_btn.setMinimumWidth(96)
            action_btn.clicked.connect(self.accept)
            btn_row.addWidget(action_btn)
        else:
            ok_btn = QPushButton(ok_text)
            ok_btn.setObjectName("PrimaryBtn")
            ok_btn.setFixedHeight(36)
            ok_btn.setMinimumWidth(88)
            ok_btn.clicked.connect(self.accept)
            btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)


def app_alert(
    parent,
    title: str,
    message: str = "",
    *,
    kind: str = "info",
    lines: list[str] | None = None,
    note: str = "",
    ok_text: str = "好的",
) -> None:
    AppDialog(
        parent,
        title=title,
        message=message,
        lines=lines,
        note=note,
        kind=kind,
        ok_text=ok_text,
    ).exec()


def app_confirm(
    parent,
    title: str,
    message: str = "",
    *,
    kind: str = "warning",
    lines: list[str] | None = None,
    note: str = "",
    confirm_text: str = "确定",
    cancel_text: str = "取消",
    danger: bool = False,
) -> bool:
    dlg = AppDialog(
        parent,
        title=title,
        message=message,
        lines=lines,
        note=note,
        kind=kind,
        confirm_text=confirm_text,
        cancel_text=cancel_text,
        show_cancel=True,
        danger=danger,
    )
    return dlg.exec() == QDialog.DialogCode.Accepted


class SwitchDoneDialog(QDialog):
    """切号成功提示 — 替代系统 QMessageBox，布局更紧凑。"""

    def __init__(
        self,
        *,
        email: str,
        message: str,
        cooldown_seconds: int = 0,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("SwitchDoneDialog")
        self.setWindowTitle("切号完成")
        self.setModal(True)
        self.setFixedWidth(400)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        title = QLabel("换号成功")
        title.setObjectName("SwitchDoneTitle")
        root.addWidget(title)

        subtitle = QLabel(message or "Cursor 已完整重启。")
        subtitle.setObjectName("SwitchDoneSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        email_card = QFrame()
        email_card.setObjectName("SwitchDoneEmailCard")
        email_lay = QVBoxLayout(email_card)
        email_lay.setContentsMargins(14, 10, 14, 10)
        email_lay.setSpacing(4)
        email_lbl = QLabel("当前账号")
        email_lbl.setObjectName("SwitchDoneEmailLabel")
        email_val = QLabel(email or "—")
        email_val.setObjectName("SwitchDoneEmailValue")
        email_val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        email_lay.addWidget(email_lbl)
        email_lay.addWidget(email_val)
        root.addWidget(email_card)

        if cooldown_seconds > 0:
            note = QLabel(f"已启动 {cooldown_seconds} 秒冷却，期间无法再次切号。")
            note.setObjectName("SwitchDoneNote")
            note.setWordWrap(True)
            root.addWidget(note)

        close_btn = QPushButton("好的")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.setFixedHeight(36)
        close_btn.setMinimumWidth(88)
        close_btn.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)


class SwitchConfirmDialog(QDialog):
    """号池切号确认 — 替代系统 QMessageBox.question。"""

    def __init__(
        self,
        *,
        mode: str,
        cooldown_seconds: int = 60,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("SwitchConfirmDialog")
        self.setWindowTitle("确认切号")
        self.setModal(True)
        self.setFixedWidth(420)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        title = QLabel("确认切号")
        title.setObjectName("SwitchConfirmTitle")
        root.addWidget(title)

        desc = QLabel("将从号池分配账号，并自动登录 Cursor。")
        desc.setObjectName("SwitchConfirmDesc")
        desc.setWordWrap(True)
        root.addWidget(desc)

        mode_card = QFrame()
        mode_card.setObjectName("SwitchConfirmModeCard")
        mode_lay = QHBoxLayout(mode_card)
        mode_lay.setContentsMargins(14, 12, 14, 12)
        mode_lay.setSpacing(10)
        mode_key = QLabel("切号模式")
        mode_key.setObjectName("SwitchConfirmModeKey")
        mode_val = QLabel(mode or "—")
        seamless = "无感" in str(mode)
        mode_val.setObjectName(
            "SwitchConfirmModeValueSeamless" if seamless else "SwitchConfirmModeValueFull"
        )
        mode_lay.addWidget(mode_key)
        mode_lay.addStretch(1)
        mode_lay.addWidget(mode_val)
        root.addWidget(mode_card)

        tips_panel = QFrame()
        tips_panel.setObjectName("SwitchConfirmTipsPanel")
        tips_lay = QVBoxLayout(tips_panel)
        tips_lay.setContentsMargins(14, 12, 14, 12)
        tips_lay.setSpacing(8)
        for tip in (
            "无感模式需 Cursor 正在运行，且注入已生效",
            "若换号后仍不可用，请勾选「强制完整重启」后重试",
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QLabel("•")
            dot.setObjectName("SwitchConfirmBullet")
            dot.setFixedWidth(12)
            line = QLabel(tip)
            line.setObjectName("SwitchConfirmTip")
            line.setWordWrap(True)
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(line, 1)
            tips_lay.addLayout(row)
        root.addWidget(tips_panel)

        if cooldown_seconds > 0:
            note = QLabel(f"切号成功后将有 {cooldown_seconds} 秒冷却，期间无法再次切号。")
            note.setObjectName("SwitchConfirmNote")
            note.setWordWrap(True)
            root.addWidget(note)

        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("SwitchConfirmCancelBtn")
        cancel_btn.setFixedHeight(36)
        cancel_btn.setMinimumWidth(88)
        cancel_btn.clicked.connect(self.reject)
        confirm_btn = QPushButton("开始切号")
        confirm_btn.setObjectName("PrimaryBtn")
        confirm_btn.setFixedHeight(36)
        confirm_btn.setMinimumWidth(104)
        confirm_btn.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(confirm_btn)
        root.addLayout(btn_row)


_BANNER_STYLES = {
    "info": "InfoBanner",
    "success": "SuccessBanner",
    "error": "ErrorBanner",
    "progress": "ProgressBanner",
}


def _apply_banner_style(label: QLabel, variant: str, text: str) -> None:
    label.setObjectName(_BANNER_STYLES.get(variant, "InfoBanner"))
    label.setText(text)
    label.style().unpolish(label)
    label.style().polish(label)


class AccountDetailDialog(QDialog):
    """账号完整信息弹窗。"""

    def __init__(self, acc: dict, parent=None):
        super().__init__(parent)
        self._acc = acc
        self.setObjectName("AccountDetailDialog")
        self.setWindowTitle("账号详情")
        self.setMinimumWidth(620)
        self.setMaximumWidth(760)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        title = QLabel(acc.get("email") or "未知账号")
        title.setObjectName("DetailTitle")
        root.addWidget(title)

        panel = QFrame()
        panel.setObjectName("DetailPanel")
        grid = QGridLayout(panel)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        rows = [
            ("邮箱", acc.get("email", "")),
            ("密码", acc.get("pwd") or "—"),
            ("Token", acc.get("token", "")),
            ("Refresh Token", acc.get("refresh_token", "")),
            ("状态", acc.get("status", "")),
            ("拉取时间", _format_fetched_at(acc.get("fetched_at", ""))),
            ("消息", acc.get("api_message", "")),
            ("账号 ID", acc.get("id", "")),
        ]
        for row, (key, value) in enumerate(rows):
            key_lbl = QLabel(key)
            key_lbl.setObjectName("DetailKey")
            val_lbl = QLabel(str(value or "—"))
            val_lbl.setObjectName("DetailValue")
            val_lbl.setWordWrap(True)
            copy_btn = QPushButton("复制")
            copy_btn.setObjectName("DetailCopyBtn")
            copy_btn.clicked.connect(lambda _=None, v=str(value or ""): self._copy(v))
            grid.addWidget(key_lbl, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(val_lbl, row, 1)
            grid.addWidget(copy_btn, row, 2, Qt.AlignmentFlag.AlignTop)

        root.addWidget(panel)

        raw_lbl = QLabel("原始响应")
        raw_lbl.setObjectName("FieldLabel")
        root.addWidget(raw_lbl)
        raw_view = QTextEdit()
        raw_view.setObjectName("DetailRawView")
        raw_view.setReadOnly(True)
        raw_view.setMinimumHeight(150)
        raw_view.setText(json.dumps(acc.get("raw") or {}, ensure_ascii=False, indent=2))
        root.addWidget(raw_view)

        close_btn = QPushButton("关闭")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close_btn)
        root.addLayout(row)

    def _copy(self, text: str) -> None:
        QApplication.clipboard().setText(text or "")


def _stats_metric_card(
    value: str,
    label: str,
    hint: str = "",
    *,
    value_object: str = "StatsMetricValue",
) -> QFrame:
    card = QFrame()
    card.setObjectName("StatsMetricCard")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(4)
    val = QLabel(str(value))
    val.setObjectName(value_object)
    val.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    lbl = QLabel(label)
    lbl.setObjectName("StatsMetricLabel")
    lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    lay.addWidget(val)
    lay.addWidget(lbl)
    if hint:
        tip = QLabel(hint)
        tip.setObjectName("StatsMetricHint")
        tip.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        tip.setWordWrap(True)
        lay.addWidget(tip)
    return card


class AccountStatsDialog(QDialog):
    """账号库统计详情弹窗。"""

    def __init__(self, stats: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("AccountStatsDialog")
        self.setWindowTitle("账号库统计")
        self.setMinimumWidth(560)
        self.setMaximumWidth(640)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        title = QLabel("账号库统计")
        title.setObjectName("StatsDialogTitle")
        root.addWidget(title)

        total = int(stats.get("total") or 0)
        last_probed = _format_fetched_at(stats.get("last_probed_at") or "")
        probe_hint = f"最近探测: {last_probed}" if last_probed != "—" else "尚无探测记录"
        subtitle = QLabel(f"共 {total} 条账号 · {probe_hint}")
        subtitle.setObjectName("StatsDialogSubtitle")
        root.addWidget(subtitle)

        local = stats.get("local") or {}
        probe = stats.get("probe") or {}
        combo = stats.get("combo") or {}

        chart_panel = QFrame()
        chart_panel.setObjectName("StatsChartPanel")
        chart_lay = QHBoxLayout(chart_panel)
        chart_lay.setContentsMargins(16, 14, 16, 14)
        chart_lay.setSpacing(18)

        local_segments = [
            (int(local.get("available") or 0), "#22c55e"),
            (int(local.get("used") or 0), "#f97316"),
            (int(local.get("other") or 0), "#94a3b8"),
        ]
        local_chart_wrap = QVBoxLayout()
        local_chart_wrap.setSpacing(6)
        local_chart = DonutChartWidget(local_segments)
        local_chart.setFixedSize(108, 108)
        local_chart_wrap.addWidget(local_chart, 0, Qt.AlignmentFlag.AlignHCenter)
        local_chart_wrap.addWidget(self._chart_caption("本地状态"), 0, Qt.AlignmentFlag.AlignHCenter)
        chart_lay.addLayout(local_chart_wrap, 1)

        probe_segments = [
            (int(probe.get("ok") or 0), "#22c55e"),
            (int(probe.get("warn") or 0), "#f97316"),
            (int(probe.get("limited") or 0), "#ef4444"),
            (int(probe.get("expired") or 0), "#a855f7"),
            (int(probe.get("unprobed") or 0), "#cbd5e1"),
            (int(probe.get("unknown") or 0), "#94a3b8"),
            (int(probe.get("other") or 0), "#64748b"),
        ]
        probe_chart_wrap = QVBoxLayout()
        probe_chart_wrap.setSpacing(6)
        probe_chart = DonutChartWidget(probe_segments)
        probe_chart.setFixedSize(108, 108)
        probe_chart_wrap.addWidget(probe_chart, 0, Qt.AlignmentFlag.AlignHCenter)
        probe_chart_wrap.addWidget(self._chart_caption("探测状态"), 0, Qt.AlignmentFlag.AlignHCenter)
        chart_lay.addLayout(probe_chart_wrap, 1)
        root.addWidget(chart_panel)

        probe_bar = StackedBarChartWidget(probe_segments)
        probe_bar.setMinimumHeight(20)
        probe_bar.setMaximumHeight(20)
        root.addWidget(probe_bar)

        root.addWidget(self._section_title("本地状态"))
        local_row = QHBoxLayout()
        local_row.setSpacing(10)
        for value, label in (
            (local.get("available", 0), "可用"),
            (local.get("used", 0), "已用"),
            (total, "合计"),
        ):
            local_row.addWidget(_stats_metric_card(value, label), 1)
        root.addLayout(local_row)

        root.addWidget(self._section_title("探测状态"))
        probe_grid = QGridLayout()
        probe_grid.setHorizontalSpacing(10)
        probe_grid.setVerticalSpacing(10)
        probe_items = [
            (probe.get("ok", 0), "可用", "StatsMetricValueOk", "用量正常"),
            (probe.get("warn", 0), "将满", "StatsMetricValueWarn", "用量 ≥ 80%"),
            (probe.get("limited", 0), "已满/撞墙", "StatsMetricValueWarn", "额度用尽或撞墙"),
            (probe.get("expired", 0), "过期", "StatsMetricValueWarn", "Token 失效"),
            (probe.get("unprobed", 0), "未探测", "StatsMetricValueMuted", "尚未探测"),
            (probe.get("unknown", 0), "未确定", "StatsMetricValueMuted", "限流或网络"),
        ]
        for idx, (value, label, obj, hint) in enumerate(probe_items):
            probe_grid.addWidget(
                _stats_metric_card(str(value), label, hint, value_object=obj),
                idx // 3,
                idx % 3,
            )
        root.addLayout(probe_grid)

        root.addWidget(self._section_title("综合研判"))
        combo_row = QHBoxLayout()
        combo_row.setSpacing(10)
        combo_row.addWidget(
            _stats_metric_card(
                combo.get("ready", 0),
                "推荐切换",
                "本地可用且探测正常",
                value_object="StatsMetricValueOk",
            ),
            1,
        )
        combo_row.addWidget(
            _stats_metric_card(
                combo.get("warn", 0),
                "将满预警",
                "本地可用但用量偏高",
                value_object="StatsMetricValueWarn",
            ),
            1,
        )
        root.addLayout(combo_row)

        combo_row2 = QHBoxLayout()
        combo_row2.setSpacing(10)
        combo_row2.addWidget(
            _stats_metric_card(
                combo.get("full_but_available", 0),
                "可用但已满",
                "本地未标已用，探测已满",
            ),
            1,
        )
        combo_row2.addWidget(
            _stats_metric_card(
                combo.get("unprobed_available", 0),
                "待探测",
                "本地可用，尚未探测",
                value_object="StatsMetricValueMuted",
            ),
            1,
        )
        root.addLayout(combo_row2)

        close_btn = QPushButton("关闭")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

    @staticmethod
    def _section_title(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("StatsSectionTitle")
        return lbl

    @staticmethod
    def _chart_caption(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("StatsChartCaption")
        lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        return lbl


class ApiWorker(QObject):
    log = Signal(str)
    login_done = Signal(bool, str, dict)
    redeem_done = Signal(bool, str, dict)
    init_done = Signal(bool, str, dict)
    quota_done = Signal(bool, str, dict)
    fetch_done = Signal(bool, str, dict)
    switch_done = Signal(object)
    backup_done = Signal(bool, str)
    restore_done = Signal(bool, str)
    backup_delete_done = Signal(bool, str)
    backup_list_done = Signal(list)
    probe_progress = Signal(int, int, str)
    probe_item_done = Signal(str, dict)
    probe_batch_done = Signal(bool, str)

    def __init__(self, api: ApiClient, switcher: SwitchBridge):
        super().__init__()
        self.api = api
        self.switcher = switcher
        self._probe_stop = False
        self._probe_lock = threading.Lock()

    def do_login(self, email: str, password: str) -> None:
        try:
            raw = self.api.login(email, password)
            self.login_done.emit(bool(raw.get("success")), raw.get("message") or ("登录成功" if raw.get("success") else "登录失败"), raw)
        except Exception as e:
            self.login_done.emit(False, str(e), {})

    def do_redeem(self, code: str) -> None:
        try:
            raw = self.api.unified_redeem(code)
            self.redeem_done.emit(bool(raw.get("success")), raw.get("message") or ("激活成功" if raw.get("success") else "激活失败"), raw)
        except Exception as e:
            self.redeem_done.emit(False, str(e), {})

    def do_init(self) -> None:
        try:
            raw = self.api.init_device()
            self.init_done.emit(bool(raw.get("success")), raw.get("message") or ("初始化成功" if raw.get("success") else "初始化失败"), raw)
        except Exception as e:
            self.init_done.emit(False, str(e), {})

    def do_quota(self) -> None:
        try:
            raw = self.api.refresh_count()
            self.quota_done.emit(bool(raw.get("success")), raw.get("message", ""), raw)
        except Exception as e:
            self.quota_done.emit(False, str(e), {})

    def do_fetch(self, force_new: bool) -> None:
        try:
            raw = self.api.get_credentials(force_new=force_new)
            self.fetch_done.emit(bool(raw.get("success")), raw.get("message") or ("领取成功" if raw.get("success") else "领取失败"), raw)
        except Exception as e:
            self.fetch_done.emit(False, str(e), {})

    def do_switch_pool(self, force_new: bool, force_full: bool) -> None:
        try:
            self.switch_done.emit(self.switcher.switch_from_pool(force_new=force_new, force_full=force_full))
        except Exception as e:
            self.switch_done.emit(SwitchOutcome(False, str(e)))

    def do_switch_local(self, email: str, token: str, refresh_token: str = "") -> None:
        try:
            self.switch_done.emit(self.switcher.switch_local_account(email, token, refresh_token))
        except Exception as e:
            self.switch_done.emit(SwitchOutcome(False, str(e), email=email))

    def do_backup(self) -> None:
        try:
            ok, msg = run_backup()
            self.backup_done.emit(ok, msg)
        except Exception as e:
            self.backup_done.emit(False, str(e))

    def do_restore(self, filename: str) -> None:
        try:
            ok, msg = run_restore(filename or None)
            self.restore_done.emit(ok, msg)
        except Exception as e:
            self.restore_done.emit(False, str(e))

    def do_delete_backup(self, filename: str) -> None:
        try:
            ok, msg = run_delete(filename)
            self.backup_delete_done.emit(ok, msg)
        except Exception as e:
            self.backup_delete_done.emit(False, str(e))

    def do_list_backups(self) -> None:
        try:
            self.backup_list_done.emit(list_backup_rows())
        except Exception as e:
            self.backup_list_done.emit([])
            self.log.emit(f"加载备份列表失败: {e}")

    def request_probe_stop(self) -> None:
        self._probe_stop = True

    def do_probe_accounts(self, account_ids: list[str]) -> None:
        if not self._probe_lock.acquire(blocking=False):
            self.log.emit("【探测】另有探测任务进行中，已跳过")
            self.probe_batch_done.emit(False, "另有探测任务进行中")
            return
        self._probe_stop = False
        try:
            accounts = []
            for aid in account_ids:
                acc = get_account_by_id(aid)
                if acc:
                    accounts.append(acc)
            if not accounts:
                self.probe_batch_done.emit(False, "没有可探测的账号")
                return

            def on_progress(done: int, total: int, result: dict) -> None:
                email = result.get("email") or ""
                self.probe_progress.emit(done, total, email)

            pending_updates: list[tuple[str, dict]] = []

            def on_each(result: dict, acc: dict) -> None:
                aid = acc.get("id", "")
                pending_updates.append((aid, result))
                self.probe_item_done.emit(aid, result)
                email = result.get("email") or acc.get("email") or ""
                status = result.get("probe_status") or ""
                msg = result.get("probe_message") or status
                self.log.emit(f"【探测】{email} → {msg}")

            results, aborted = probe_accounts_batch(
                accounts,
                on_progress=on_progress,
                on_each=on_each,
                should_stop=lambda: self._probe_stop,
            )
            saved = update_probe_results_batch(pending_updates)
            if saved and saved < len(pending_updates):
                skipped = len(pending_updates) - saved
                self.log.emit(f"【探测】{skipped} 条因限流/网络未写入（保留上次结果）")
            if aborted:
                self.probe_batch_done.emit(True, "探测已中止")
            elif self._probe_stop:
                self.probe_batch_done.emit(True, "探测已中止")
            else:
                throttled = sum(1 for r in results if r.get("probe_status") == "throttled")
                extra = f"，{throttled} 条探测限流" if throttled else ""
                self.probe_batch_done.emit(True, f"探测完成，共 {len(results)} 条{extra}")
        except Exception as e:
            self.probe_batch_done.emit(False, str(e))
        finally:
            self._probe_lock.release()


class MainWindow(QMainWindow):
    auto_switch_sig = Signal(str)
    ui_log_sig = Signal(str)
    inject_status_sig = Signal(bool, bool)  # injected, path_ready

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        icon = load_app_icon()
        if icon is not None:
            self.setWindowIcon(icon)
        self.resize(1180, 760)
        self.setMinimumSize(1040, 680)
        self.setStyleSheet(APP_STYLESHEET)

        self.api = ApiClient()
        self.switcher = SwitchBridge(self.api, self._thread_log)
        self.worker = ApiWorker(self.api, self.switcher)

        self._device_activated = False
        self._activation_code = ""
        self._end_time = ""
        self._unlimited = False
        self._over_count = None
        self._sum_count = None
        self._fetching = False
        self._poll_running = False
        self._switching = False
        self._switch_cooldown_remaining = 0
        self._switch_from_pool = False
        self._pending_backup_success = False
        self._pending_restore_success = False
        self._probing = False
        self._probe_scheduled = False
        self._last_fetched_account_id = ""
        self._startup_busy = False
        self._startup_overlay = None
        self._startup_step = 0
        self._startup_refresh_started = False
        self._startup_refresh_done = False
        self._startup_finished = False
        self._log_buffer: list[str] = []
        self._injected_cached = False
        self._inject_refreshing = False

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_poll_tick)
        self._probe_timer = QTimer(self)
        self._probe_timer.timeout.connect(self._on_probe_schedule_tick)
        self._switch_cooldown_timer = QTimer(self)
        self._switch_cooldown_timer.timeout.connect(self._on_switch_cooldown_tick)

        self.auto_switch_sig.connect(self._on_auto_switched)
        self.ui_log_sig.connect(self._append_log_ui)
        self.inject_status_sig.connect(self._on_inject_status)
        self._load_persisted_auth_state()
        self._build_ui()
        self._wire_worker()
        self._load_settings()
        self._refresh_device_display()
        self._update_auth_ui()

    def _startup_steps(self) -> list[tuple[str, int, Callable[[], object]]]:
        return [
            ('正在加载号池页面…', 12, lambda: self._ensure_page(3)),
            ('正在加载账号库…', 24, lambda: self._ensure_page(4, defer_refresh=True)),
            ('正在加载设备页面…', 36, lambda: self._ensure_page(1)),
            ('正在加载对话备份…', 48, lambda: self._ensure_page(2)),
            ('正在加载日志页面…', 60, lambda: self._ensure_page(5)),
        ]

    def _ensure_startup_overlay(self) -> None:
        if self._startup_overlay is None:
            self._startup_overlay = create_startup_overlay(self)

    def _show_startup_overlay(self, message: str, percent: int = 0) -> None:
        self._startup_busy = True
        self._ensure_startup_overlay()
        self._startup_overlay.setGeometry(self.rect())
        self._startup_overlay.set_progress(percent, message)
        self._startup_overlay.raise_()
        self._startup_overlay.show()
        if hasattr(self, 'nav_list'):
            self.nav_list.setEnabled(False)
        QApplication.processEvents()

    def _hide_startup_overlay(self) -> None:
        self._startup_busy = False
        if self._startup_overlay is not None:
            self._startup_overlay.hide()
        if hasattr(self, 'nav_list'):
            self.nav_list.setEnabled(True)

    def _on_startup_refresh_progress(self, done: int, total: int) -> None:
        if total <= 0:
            pct, msg = 90, '正在同步账号数据…'
        else:
            pct = 62 + int(33 * done / max(total, 1))
            msg = f'正在同步账号数据…（{done}/{total}）'
        self._show_startup_overlay(msg, min(pct, 98))

    def _on_startup_refresh_done(self) -> None:
        self._startup_refresh_done = True
        QTimer.singleShot(0, self._run_startup_step)

    def _finish_startup(self) -> None:
        if self._startup_finished:
            return
        self._startup_finished = True
        self._hide_startup_overlay()
        self._flush_log_buffer()
        QTimer.singleShot(0, self._post_startup)
        QTimer.singleShot(200, self._refresh_inject_status)

    def _post_startup(self) -> None:
        try:
            self._bootstrap_session(defer_sync=True)
        except Exception as e:
            self._append_log(f'[startup] 恢复登录失败: {e}')
        QTimer.singleShot(0, self._start_seamless_server)
        if self.api.is_logged_in:
            threading.Thread(target=self._sync_seamless_auto_switch, daemon=True).start()

    def _run_startup_step(self) -> None:
        if self._startup_finished:
            return

        steps = self._startup_steps()
        if self._startup_step < len(steps):
            message, percent, action = steps[self._startup_step]
            self._startup_step += 1
            self._show_startup_overlay(message, percent)
            try:
                action()
            except Exception as e:
                self._append_log(f'[startup] 步骤失败: {e}')
            QTimer.singleShot(0, self._run_startup_step)
            return

        if not self._startup_refresh_done:
            if not self._startup_refresh_started:
                self._startup_refresh_started = True
                self._show_startup_overlay('正在同步账号数据…', 62)
                self._refresh_table_chunked(
                    on_progress=self._on_startup_refresh_progress,
                    on_done=self._on_startup_refresh_done,
                )
            return

        self._show_startup_overlay('启动完成', 100)
        QTimer.singleShot(50, self._finish_startup)

    def begin_startup(self, app=None, splash=None) -> None:
        """显示主窗口与全屏遮罩，分步完成耗时初始化后再允许操作。"""
        self._startup_step = 0
        self._startup_refresh_started = False
        self._startup_refresh_done = False
        self._startup_finished = False
        self.show()
        if app is not None:
            app.processEvents()
        self._show_startup_overlay('正在打开窗口…', 4)
        if splash is not None:
            splash.finish(self)
        QTimer.singleShot(0, self._run_startup_step)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._startup_overlay is not None and self._startup_overlay.isVisible():
            self._startup_overlay.setGeometry(self.rect())

    def _thread_log(self, text: str) -> None:
        self.worker.log.emit(text)

    def _start_seamless_server(self) -> None:
        try:
            err = wire_seamless_server(self.api, self._emit_auto_switched)
            if err:
                self._append_log(f"[pool_tester] seamless_server start failed: {err}")
            else:
                self._append_log("[pool_tester] seamless_server started")
        except Exception as e:
            self._append_log(f"[pool_tester] seamless_server start failed: {e}")

    def _emit_auto_switched(self, email: str) -> None:
        self.auto_switch_sig.emit(email or "")

    @Slot(str)
    def _on_auto_switched(self, email: str) -> None:
        self._append_log(f"【自动换号】已切换至 {email}")
        if hasattr(self, "switch_status"):
            self.switch_status.setText(f"自动换号成功: {email}")
        if mark_account_used(email):
            self._refresh_table()
        self._refresh_inject_status()

    def _sync_seamless_auto_switch(self) -> None:
        if not self.api.is_logged_in:
            return
        try:
            sync_seamless_config(self.api, self._append_log)
        except Exception as e:
            self._append_log(f"【自动换号】同步配置失败: {e}")

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_sidebar())

        content = QWidget()
        content.setObjectName("ContentArea")
        content_lay = QVBoxLayout(content)
        content_lay.setContentsMargins(28, 24, 28, 24)
        content_lay.setSpacing(18)
        self.stack = QStackedWidget()
        self._page_builders = {
            1: self._build_page_device,
            2: self._build_page_backup,
            3: self._build_page_pool,
            4: self._build_page_accounts,
            5: self._build_page_logs,
        }
        self._pages_ready = {0: True}
        self.stack.addWidget(self._build_page_auth())
        for index in range(1, 6):
            self.stack.addWidget(self._make_page_placeholder(index))
        content_lay.addWidget(self.stack)
        layout.addWidget(content, 1)

    def _make_page_placeholder(self, index: int) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        hint = QLabel("页面加载中…")
        hint.setObjectName("HintLabel")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addStretch(1)
        lay.addWidget(hint)
        lay.addStretch(1)
        wrap.setProperty("page_index", index)
        return wrap

    def _ensure_page(self, index: int, *, defer_refresh: bool = False) -> None:
        if self._pages_ready.get(index):
            return
        builder = self._page_builders.get(index)
        if builder is None:
            return
        old = self.stack.widget(index)
        page = builder()
        self.stack.removeWidget(old)
        old.deleteLater()
        self.stack.insertWidget(index, page)
        self._pages_ready[index] = True
        if index == 3:
            self._load_pool_settings()
            self._flush_log_buffer()
            QTimer.singleShot(0, self._refresh_inject_status)
        elif index == 4:
            self._load_probe_settings()
            if not defer_refresh:
                self._refresh_table()
        elif index == 2:
            self._refresh_backup_list()
        elif index == 5:
            cfg = load_config()
            if hasattr(self, "verbose_log_cb"):
                self.verbose_log_cb.setChecked(bool(cfg.get("verbose_log", False)))
            self._flush_log_buffer()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(230)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(18, 22, 18, 18)
        sb.setSpacing(14)

        title = QLabel(APP_NAME)
        title.setObjectName("SidebarTitle")
        sub = QLabel("拉取 · 切号 · 风控")
        sub.setObjectName("SidebarSub")
        sb.addWidget(title)
        sb.addWidget(sub)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("NavList")
        self.nav_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for item in NAV_ITEMS:
            QListWidgetItem(item, self.nav_list)
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self._goto_page)
        sb.addWidget(self.nav_list, 1)

        self.sidebar_status = QFrame()
        self.sidebar_status.setObjectName("SidebarStatus")
        st = QGridLayout(self.sidebar_status)
        st.setContentsMargins(14, 12, 14, 12)
        st.setHorizontalSpacing(8)
        st.setVerticalSpacing(8)
        self.chip_login = QLabel("未登录")
        self.chip_login.setObjectName("SidebarStatValueLong")
        self.chip_activated = QLabel("未激活")
        self.chip_activated.setObjectName("SidebarStatValue")
        self.chip_quota = QLabel("额度 —")
        self.chip_quota.setObjectName("SidebarStatValue")
        self.chip_expire = QLabel("—")
        self.chip_expire.setObjectName("SidebarStatValueLong")
        self.chip_inject = QLabel("注入 —")
        self.chip_inject.setObjectName("SidebarStatValue")
        pairs = [
            ("登录", self.chip_login),
            ("激活", self.chip_activated),
            ("额度", self.chip_quota),
            ("到期", self.chip_expire),
            ("注入", self.chip_inject),
        ]
        for row, (label, value) in enumerate(pairs):
            l = QLabel(label)
            l.setObjectName("SidebarStatLabel")
            st.addWidget(l, row, 0)
            st.addWidget(value, row, 1)
        sb.addWidget(self.sidebar_status)
        return sidebar

    def _goto_page(self, index: int) -> None:
        if self._startup_busy:
            return
        index = max(0, index)
        self._ensure_page(index)
        self.stack.setCurrentIndex(index)
        if self.nav_list.currentRow() != index:
            self.nav_list.setCurrentRow(index)
        if index == NAV_ITEMS.index("对话备份"):
            self._refresh_backup_list()

    def _page_header(self, title: str, desc: str) -> QWidget:
        head = QWidget()
        lay = QVBoxLayout(head)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        title_lbl = QLabel(title)
        title_lbl.setObjectName("PageTitle")
        desc_lbl = QLabel(desc)
        desc_lbl.setObjectName("PageDesc")
        desc_lbl.setWordWrap(True)
        lay.addWidget(title_lbl)
        lay.addWidget(desc_lbl)
        return head

    def _panel(self) -> QFrame:
        p = QFrame()
        p.setObjectName("Panel")
        lay = QVBoxLayout(p)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        return p

    def _vfield(self, label: str, widget: QWidget) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lbl = QLabel(label)
        lbl.setObjectName("FieldLabel")
        lay.addWidget(lbl)
        lay.addWidget(widget)
        return w

    def _scroll_page(self, inner: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        return scroll

    def _set_auth_stat(self, key: str, value: str, tooltip: str = "") -> None:
        label = self._auth_stat_labels.get(key)
        if label:
            label.setText(value)
            label.setToolTip(tooltip or value)

    def _load_persisted_auth_state(self) -> None:
        state = load_auth_state()
        self._device_activated = bool(state.get("activated") or state.get("banned"))
        self._activation_code = state.get("activation_code") or ""
        self._end_time = state.get("end_time") or ""
        self._unlimited = bool(state.get("unlimited"))
        self._over_count = state.get("over_count")
        self._sum_count = state.get("sum_count")

    def _quota_display_text(self) -> str:
        if self._unlimited:
            return "无限"
        if self._sum_count is None and self._over_count is None:
            return "—"
        return f"{self._over_count or 0} / {self._sum_count or 0}"

    def _build_page_auth(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        root.addWidget(self._page_header("授权登录", "登录账号、激活设备，查看当前绑定状态。"))

        split = QHBoxLayout()
        split.setSpacing(16)

        login_panel = self._panel()
        lp = login_panel.layout()
        section = QLabel("账号登录")
        section.setObjectName("AuthSectionTitle")
        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("请输入邮箱")
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("请输入密码")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.remember_cb = QCheckBox("记住邮箱")
        self.login_btn = QPushButton("登录")
        self.login_btn.setObjectName("PrimaryBtn")
        self.login_btn.clicked.connect(self._on_login)
        self.password_input.returnPressed.connect(self._on_login)
        lp.addWidget(section)
        lp.addWidget(self._vfield("邮箱", self.email_input))
        lp.addWidget(self._vfield("密码", self.password_input))
        lp.addWidget(self.remember_cb)
        lp.addWidget(self.login_btn)
        lp.addStretch(1)

        state_panel = self._panel()
        sp = state_panel.layout()
        top = QHBoxLayout()
        title = QLabel("设备状态")
        title.setObjectName("AuthSectionTitle")
        self.status_badge = QLabel("未激活")
        self.status_badge.setObjectName("StatusBadgeExpired")
        self.init_btn = QPushButton("刷新")
        self.init_btn.clicked.connect(self._on_init)
        copy_btn = QPushButton("复制 ID")
        copy_btn.clicked.connect(self._on_copy_device_code)
        top.addWidget(title)
        top.addWidget(self.status_badge)
        top.addStretch(1)
        top.addWidget(self.init_btn)
        top.addWidget(copy_btn)
        sp.addLayout(top)

        card = QFrame()
        card.setObjectName("StatusCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(16, 14, 16, 14)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        self._auth_stat_labels = {}
        rows = [
            ("到期时间", "expire", "AuthExpireValue"),
            ("剩余额度", "quota", "KvValue"),
            ("绑定账号", "account", "KvValue"),
            ("激活码", "code", "KvValueMono"),
            ("设备 ID", "device", "KvValueMono"),
        ]
        for row, (key_text, key, value_obj) in enumerate(rows):
            k = QLabel(key_text)
            k.setObjectName("KvKey")
            v = QLabel("—")
            v.setObjectName(value_obj)
            v.setWordWrap(True)
            self._auth_stat_labels[key] = v
            grid.addWidget(k, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(v, row, 1)
        sp.addWidget(card)

        divider = QFrame()
        divider.setObjectName("AuthDivider")
        divider.setFixedHeight(1)
        sp.addWidget(divider)

        redeem_title = QLabel("填写授权码以激活本机")
        redeem_title.setObjectName("FieldLabel")
        self.redeem_input = QLineEdit()
        self.redeem_input.setPlaceholderText("授权码")
        self.redeem_btn = QPushButton("激活")
        self.redeem_btn.setObjectName("PrimaryBtn")
        self.redeem_btn.clicked.connect(self._on_redeem)
        redeem_row = QHBoxLayout()
        redeem_row.addWidget(self.redeem_input, 1)
        redeem_row.addWidget(self.redeem_btn)
        hint = QLabel("一码一机，请勿重复绑定。")
        hint.setObjectName("HintLabel")
        sp.addWidget(redeem_title)
        sp.addLayout(redeem_row)
        sp.addWidget(hint)

        split.addWidget(login_panel, 1)
        split.addWidget(state_panel, 2)
        root.addLayout(split, 1)
        return page

    def _build_page_device(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        root.addWidget(self._page_header("设备克隆", "导出或导入设备配置，用于虚拟机风控测试。"))
        panel = self._panel()
        panel.setMaximumWidth(860)
        p = panel.layout()

        self.device_code_label = QLabel("—")
        self.device_code_label.setObjectName("KvValueMono")
        self.device_code_label.setWordWrap(True)
        self.config_dir_label = QLabel("—")
        self.config_dir_label.setObjectName("KvValueMono")
        self.config_dir_label.setWordWrap(True)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)
        for row, (name, widget) in enumerate([("Device Code", self.device_code_label), ("配置目录", self.config_dir_label)]):
            k = QLabel(name)
            k.setObjectName("KvKey")
            grid.addWidget(k, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(widget, row, 1)
        p.addLayout(grid)

        row = QHBoxLayout()
        copy_btn = QPushButton("复制")
        copy_btn.clicked.connect(self._on_copy_device_code)
        export_btn = QPushButton("导出克隆包")
        export_btn.clicked.connect(self._on_export_bundle)
        import_btn = QPushButton("导入克隆包")
        import_btn.clicked.connect(self._on_import_bundle)
        reset_btn = QPushButton("重置 Device Code")
        reset_btn.setObjectName("DangerBtn")
        reset_btn.clicked.connect(self._on_reset_device_code)
        for btn in (copy_btn, export_btn, import_btn, reset_btn):
            row.addWidget(btn)
        row.addStretch(1)
        p.addLayout(row)
        banner = QLabel("克隆流程：物理机导出 → 复制到虚拟机 → 导入 → 检查设备状态 → 拉号，观察风控。")
        banner.setObjectName("InfoBanner")
        p.addWidget(banner)
        root.addWidget(panel)
        root.addStretch(1)
        return page

    def _build_page_backup(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        root.addWidget(self._page_header(
            "对话备份",
            "备份或恢复 Cursor 的 state.vscdb，保留全部 Agent / Chat 对话历史（仅本机）。",
        ))

        panel = self._panel()
        p = panel.layout()

        self.backup_db_path_label = QLabel("—")
        self.backup_db_path_label.setObjectName("KvValueMono")
        self.backup_db_path_label.setWordWrap(True)
        path_row = QHBoxLayout()
        path_row.addWidget(QLabel("数据库路径"))
        path_row.addWidget(self.backup_db_path_label, 1)
        p.addLayout(path_row)

        btns = QHBoxLayout()
        self.backup_btn = QPushButton("备份全部对话")
        self.backup_btn.setObjectName("PrimaryBtn")
        self.backup_btn.clicked.connect(self._on_backup_conversations)
        self.restore_btn = QPushButton("恢复选中备份")
        self.restore_btn.clicked.connect(self._on_restore_conversation)
        self.delete_backup_btn = QPushButton("删除选中备份")
        self.delete_backup_btn.setObjectName("AccountsDangerBtn")
        self.delete_backup_btn.clicked.connect(self._on_delete_backup)
        refresh_btn = QPushButton("刷新列表")
        refresh_btn.clicked.connect(self._refresh_backup_list)
        for btn in (self.backup_btn, self.restore_btn, self.delete_backup_btn, refresh_btn):
            btns.addWidget(btn)
        btns.addStretch(1)
        p.addLayout(btns)

        self.backup_status = QLabel(
            "备份可在 Cursor 运行时尝试；恢复前请完全退出 Cursor。"
        )
        self.backup_status.setObjectName("InfoBanner")
        self.backup_status.setWordWrap(True)
        self.backup_status.setMinimumHeight(44)
        p.addWidget(self.backup_status)

        self.backup_table = QTableWidget(0, 4)
        self.backup_table.setObjectName("AccountTable")
        self.backup_table.setHorizontalHeaderLabels(["时间", "大小", "Cursor 版本", "文件名"])
        self.backup_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.backup_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.backup_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.backup_table.verticalHeader().setVisible(False)
        bh = self.backup_table.horizontalHeader()
        bh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        bh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        bh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        bh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        p.addWidget(self.backup_table, 1)
        _apply_table_palette(self.backup_table)

        root.addWidget(panel, 1)
        self.backup_db_path_label.setText(db_path_display())
        return page

    def _compact_interval_block(self, title: str, widget: QWidget, hint: str) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lbl = QLabel(title)
        lbl.setObjectName("FieldLabel")
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        widget.setFixedHeight(38)
        hint_lbl = QLabel(hint)
        hint_lbl.setObjectName("HintLabel")
        hint_lbl.setWordWrap(True)
        lay.addWidget(lbl)
        lay.addWidget(widget)
        lay.addWidget(hint_lbl)
        lay.addStretch(1)
        return wrap

    def _build_page_pool(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)
        root.addWidget(self._page_header("号池切号", "从号池拉取账号保存，或直接切号登录 Cursor。"))

        top_row = QWidget()
        top_row.setObjectName("PoolTopRow")
        top_lay = QHBoxLayout(top_row)
        top_lay.setContentsMargins(0, 0, 0, 0)
        top_lay.setSpacing(16)

        switch_panel = self._panel()
        switch_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sp = switch_panel.layout()
        title = QLabel("Cursor 切号")
        title.setObjectName("AuthSectionTitle")

        path_title = QLabel("Cursor 安装目录")
        path_title.setObjectName("FieldLabel")
        self.cursor_path_input = QLineEdit()
        self.cursor_path_input.setPlaceholderText(
            r"例如 C:\Users\你的用户名\AppData\Local\Programs\cursor"
        )
        self.cursor_path_browse_btn = QPushButton("浏览…")
        self.cursor_path_browse_btn.clicked.connect(self._on_browse_cursor_path)
        self.cursor_path_save_btn = QPushButton("保存路径")
        self.cursor_path_save_btn.setObjectName("PrimaryBtn")
        self.cursor_path_save_btn.clicked.connect(self._on_save_cursor_path)
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_row.addWidget(self.cursor_path_input, 1)
        path_row.addWidget(self.cursor_path_browse_btn)
        path_row.addWidget(self.cursor_path_save_btn)
        path_hint = QLabel(
            "请填写 Cursor 安装根目录（含 Cursor.exe 的文件夹）。不做自动扫盘，保存后才检测注入。"
        )
        path_hint.setObjectName("HintLabel")
        path_hint.setWordWrap(True)

        self.inject_label = QLabel("请先配置 Cursor 安装目录")
        self.inject_label.setObjectName("HintLabel")
        self.force_full_cb = QCheckBox("强制完整重启（无感失败或账号不可用时勾选）")
        self.switch_pool_btn = QPushButton("从号池获取并登录 Cursor")
        self.switch_pool_btn.setObjectName("PrimaryBtn")
        self.switch_pool_btn.clicked.connect(self._on_switch_from_pool)
        self.switch_cooldown_bar = QProgressBar()
        self.switch_cooldown_bar.setFormat("风控冷却 %v / %m 秒")
        self.switch_cooldown_bar.setVisible(False)
        self.switch_status = QLabel(
            f"切号成功后强制冷却 {SWITCH_COOLDOWN_SECONDS} 秒。"
            "已注入 Cursor 时，429/限流由 seamless 自动换号。"
        )
        self.switch_status.setObjectName("InfoBanner")
        self.switch_status.setWordWrap(True)
        sp.addWidget(title)
        sp.addWidget(path_title)
        sp.addLayout(path_row)
        sp.addWidget(path_hint)
        sp.addWidget(self.inject_label)
        sp.addWidget(self.force_full_cb)
        sp.addWidget(self.switch_pool_btn)
        sp.addWidget(self.switch_cooldown_bar)
        sp.addWidget(self.switch_status)
        sp.addStretch(1)
        self._load_cursor_path_ui()

        fetch_panel = self._panel()
        fetch_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        fp = fetch_panel.layout()
        title2 = QLabel("号池拉取")
        title2.setObjectName("AuthSectionTitle")

        interval_card = QFrame()
        interval_card.setObjectName("IntervalConfigCard")
        interval_lay = QVBoxLayout(interval_card)
        interval_lay.setContentsMargins(14, 12, 14, 12)
        interval_lay.setSpacing(10)

        interval_title = QLabel("定时配置")
        interval_title.setObjectName("IntervalConfigTitle")
        interval_lay.addWidget(interval_title)

        self.interval_spin = QSpinBox()
        self.interval_spin.setObjectName("IntervalSpinBox")
        self.interval_spin.setRange(5, 3600)
        self.interval_spin.setSuffix(" 秒")
        self.interval_spin.setValue(60)

        self.interval_jitter_spin = QSpinBox()
        self.interval_jitter_spin.setObjectName("IntervalSpinBox")
        self.interval_jitter_spin.setRange(0, 600)
        self.interval_jitter_spin.setSuffix(" 秒")
        self.interval_jitter_spin.setValue(0)
        self.interval_jitter_spin.setToolTip("在基础间隔上额外随机等待 0~N 秒（N 为上限，每次随机，非固定值）")

        interval_fields = QHBoxLayout()
        interval_fields.setSpacing(12)
        interval_fields.addWidget(self._compact_interval_block(
            "基础间隔",
            self.interval_spin,
            "两次拉取之间的最短等待。",
        ), 1)
        interval_fields.addWidget(self._compact_interval_block(
            "随机上限",
            self.interval_jitter_spin,
            "每次再随机 0~N 秒（N 为上限）。",
        ), 1)
        interval_lay.addLayout(interval_fields)
        self.interval_spin.valueChanged.connect(lambda _=None: self._save_settings())
        self.interval_jitter_spin.valueChanged.connect(lambda _=None: self._save_settings())

        self.force_new_cb = QCheckBox("force_new（强制新号）")
        self.quota_label = QLabel("剩余额度: —")
        self.quota_label.setObjectName("QuotaLabel")
        self.fetch_once_btn = QPushButton("拉取一次")
        self.fetch_once_btn.clicked.connect(self._on_fetch_once)
        self.poll_btn = QPushButton("开始定时拉取")
        self.poll_btn.clicked.connect(self._toggle_poll)
        quota_btn = QPushButton("刷新额度")
        quota_btn.clicked.connect(self._on_quota)
        btns = QHBoxLayout()
        for btn in (self.fetch_once_btn, self.poll_btn, quota_btn):
            btns.addWidget(btn)
        btns.addStretch(1)
        self.fetch_progress = QProgressBar()
        self.fetch_progress.setRange(0, 0)
        self.fetch_progress.setVisible(False)
        fp.addWidget(title2)
        fp.addWidget(interval_card)
        fp.addWidget(self.force_new_cb)
        fp.addWidget(self.quota_label)
        fp.addLayout(btns)
        fp.addWidget(self.fetch_progress)
        fp.addStretch(1)

        top_lay.addWidget(switch_panel, 1)
        top_lay.addWidget(fetch_panel, 1)
        root.addWidget(top_row, 3)

        log_panel = self._panel()
        log_panel.setObjectName("PoolLogPanel")
        log_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lp = log_panel.layout()
        log_head = QHBoxLayout()
        log_title = QLabel("运行日志")
        log_title.setObjectName("AuthSectionTitle")
        clear_pool_log_btn = QPushButton("清空")
        clear_pool_log_btn.clicked.connect(self._on_clear_pool_log)
        log_head.addWidget(log_title)
        log_head.addStretch(1)
        log_head.addWidget(clear_pool_log_btn)
        lp.addLayout(log_head)

        self.pool_log_view = QTextEdit()
        self.pool_log_view.setObjectName("PoolLogView")
        self.pool_log_view.setReadOnly(True)
        self.pool_log_view.setMinimumHeight(110)
        self.pool_log_view.setMaximumHeight(220)
        self.pool_log_view.setFont(QFont("Consolas", 10))
        self.pool_log_view.setPlaceholderText("拉取、切号、定时任务日志将显示在这里…")
        lp.addWidget(self.pool_log_view, 1)
        root.addWidget(log_panel, 2)
        return page

    def _build_page_accounts(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(self._page_header("账号库", "本地保存的拉取账号，可一键登录 Cursor。"), 1)
        self.accounts_stats_chip = AccountStatsChipWidget()
        self.accounts_stats_chip.clicked.connect(self._show_account_stats_dialog)
        export_btn = QPushButton("导出")
        export_btn.setObjectName("AccountsHeaderBtn")
        export_btn.setFixedSize(104, 40)
        export_btn.clicked.connect(self._on_export)
        clear_btn = QPushButton("清空")
        clear_btn.setObjectName("AccountsDangerBtn")
        clear_btn.setFixedSize(72, 40)
        clear_btn.clicked.connect(self._on_clear_accounts)
        header.addWidget(self.accounts_stats_chip)
        self.accounts_stats_chip.setToolTip("点击查看账号库统计详情（可切 = 本地可用且探测正常）")
        header.addWidget(export_btn)
        header.addWidget(clear_btn)
        root.addLayout(header)

        self.accounts_empty_wrap = QLabel("暂无账号，请先在「号池切号」页面拉取账号。")
        self.accounts_empty_wrap.setObjectName("HintLabel")
        root.addWidget(self.accounts_empty_wrap)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.probe_selected_btn = QPushButton("探测选中")
        self.probe_selected_btn.setObjectName("AccountsHeaderBtn")
        self.probe_selected_btn.setFixedHeight(40)
        self.probe_selected_btn.clicked.connect(self._on_probe_selected)
        self.probe_all_btn = QPushButton("探测全部")
        self.probe_all_btn.setObjectName("AccountsHeaderBtn")
        self.probe_all_btn.setFixedHeight(40)
        self.probe_all_btn.clicked.connect(self._on_probe_all)
        self.probe_schedule_cb = QCheckBox("定时探测")
        self.probe_interval_spin = QSpinBox()
        self.probe_interval_spin.setRange(5, 24 * 60)
        self.probe_interval_spin.setSuffix(" 分钟")
        self.probe_interval_spin.setValue(30)
        self.probe_interval_spin.setFixedWidth(120)
        self.probe_interval_spin.valueChanged.connect(self._on_probe_settings_changed)
        self.probe_schedule_cb.toggled.connect(self._on_probe_schedule_toggled)
        toolbar.addWidget(self.probe_selected_btn)
        toolbar.addWidget(self.probe_all_btn)
        toolbar.addWidget(self.probe_schedule_cb)
        toolbar.addWidget(self.probe_interval_spin)
        toolbar.addStretch(1)
        root.addLayout(toolbar)

        self.probe_progress = QProgressBar()
        self.probe_progress.setVisible(False)
        self.probe_progress.setTextVisible(True)
        self.probe_progress.setFormat("探测中 %v / %m")
        root.addWidget(self.probe_progress)

        self.table = QTableWidget(0, 6)
        self.table.setObjectName("AccountTable")
        self.table.setHorizontalHeaderLabels(["邮箱", "本地", "探测", "用量", "操作", "拉取时间"])
        for col in (1, 2, 3):
            header_item = self.table.horizontalHeaderItem(col)
            if header_item:
                header_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
                )
        self.table.setAlternatingRowColors(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setWordWrap(False)
        header_view = self.table.horizontalHeader()
        header_view.setStretchLastSection(False)
        header_view.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 78)
        self.table.setColumnWidth(2, 78)
        self.table.setColumnWidth(3, 108)
        self.table.setColumnWidth(4, 330)
        self.table.setColumnWidth(5, 172)
        _apply_table_palette(self.table)
        root.addWidget(self.table, 1)
        return page

    def _build_page_logs(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        header = QHBoxLayout()
        header.addWidget(self._page_header("日志", "API 请求与操作记录。"), 1)
        self.verbose_log_cb = QCheckBox("完整 JSON")
        clear_btn = QPushButton("清空")
        clear_btn.clicked.connect(self._on_clear_log)
        header.addWidget(self.verbose_log_cb)
        header.addWidget(clear_btn)
        root.addLayout(header)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("Consolas", 10))
        root.addWidget(self.log_view, 1)
        return page

    def _update_header_chips(self) -> None:
        email = self.api.user_info.get("email", "") if self.api.is_logged_in else ""
        self.chip_login.setText(email or ("已登录" if self.api.is_logged_in else "未登录"))
        self.chip_login.setToolTip(email or self.chip_login.text())
        self.chip_activated.setText("已激活" if self._device_activated else "未激活")
        self.chip_quota.setText(self._quota_display_text())
        self.chip_expire.setText(_format_expire_time(self._end_time))
        self.chip_inject.setText("开启" if self._injected_cached else "关闭")

    def _wire_worker(self) -> None:
        self.worker.log.connect(self._append_log)
        self.worker.login_done.connect(self._on_login_done)
        self.worker.redeem_done.connect(self._on_redeem_done)
        self.worker.init_done.connect(self._on_init_done)
        self.worker.quota_done.connect(self._on_quota_done)
        self.worker.fetch_done.connect(self._on_fetch_done)
        self.worker.switch_done.connect(self._on_switch_done)
        self.worker.backup_done.connect(self._on_backup_done)
        self.worker.restore_done.connect(self._on_restore_done)
        self.worker.backup_delete_done.connect(self._on_backup_delete_done)
        self.worker.backup_list_done.connect(self._on_backup_list_done)
        self.worker.probe_progress.connect(self._on_probe_progress)
        self.worker.probe_item_done.connect(self._on_probe_item_done)
        self.worker.probe_batch_done.connect(self._on_probe_batch_done)

    def _run_bg(self, fn) -> None:
        threading.Thread(target=fn, daemon=True).start()

    def _append_log(self, text: str) -> None:
        """任意线程可调用；实际写 UI 通过信号回到主线程。"""
        self.ui_log_sig.emit(str(text or ""))

    def _flush_log_buffer(self) -> None:
        if not self._log_buffer:
            return
        pending = self._log_buffer[:]
        self._log_buffer.clear()
        for line in pending:
            if hasattr(self, "log_view"):
                self.log_view.append(line)
            if hasattr(self, "pool_log_view") and any(
                marker in line for marker in _POOL_LOG_MARKERS
            ):
                self.pool_log_view.append(line)
        if hasattr(self, "log_view"):
            self.log_view.ensureCursorVisible()
        if hasattr(self, "pool_log_view"):
            self.pool_log_view.ensureCursorVisible()

    @Slot(str)
    def _append_log_ui(self, text: str) -> None:
        try:
            ts = datetime.now().strftime("%H:%M:%S")
        except Exception:
            ts = "--:--:--"
        line = f"[{ts}] {text}"
        wrote = False
        if hasattr(self, "log_view"):
            self.log_view.append(line)
            self.log_view.ensureCursorVisible()
            wrote = True
        if hasattr(self, "pool_log_view") and any(marker in text for marker in _POOL_LOG_MARKERS):
            self.pool_log_view.append(line)
            self.pool_log_view.ensureCursorVisible()
            wrote = True
        if not wrote:
            self._log_buffer.append(line)
            if len(self._log_buffer) > 800:
                self._log_buffer = self._log_buffer[-600:]

    def _on_clear_pool_log(self) -> None:
        if hasattr(self, "pool_log_view"):
            self.pool_log_view.clear()
        self._append_log("号池页日志已清空")

    def _log_json(self, raw: dict) -> None:
        if hasattr(self, "verbose_log_cb") and self.verbose_log_cb.isChecked():
            self._append_log(json.dumps(raw, ensure_ascii=False, indent=2))

    def _refresh_device_display(self) -> None:
        paths = config_paths()
        code = current_device_code() or self.api.device.code
        if hasattr(self, "device_code_label"):
            self.device_code_label.setText(code or "—")
            self.config_dir_label.setText(paths.get("config_dir", "—"))
        self._set_auth_stat("device", code or "—")

    def _reload_api_client(self) -> None:
        self.api = ApiClient()
        self.switcher = SwitchBridge(self.api, self._thread_log)
        self.worker.api = self.api
        self.worker.switcher = self.switcher
        try:
            from core import seamless_server

            seamless_server.set_api_client(self.api)
        except Exception:
            pass
        self._append_log("导入/重置配置后重建 ApiClient，使内存中的 device_code / token 与磁盘一致。")

    def _on_copy_device_code(self) -> None:
        text = self.device_code_label.text().strip()
        QApplication.clipboard().setText(text)
        self._append_log(f"已复制 device_code: {text}")

    def _on_export_bundle(self) -> None:
        default = f"wuxian-clone-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        path, _ = QFileDialog.getSaveFileName(self, "导出克隆包", default, "JSON (*.json)")
        if not path:
            return
        try:
            info = export_bundle(path)
            self._append_log(f"已导出克隆包: {path}\n  device_code={info.get('device_code')}\n  含登录会话={info.get('has_user')}  本地激活标记={info.get('activated')}\n  ⚠ 含 token，请勿泄露")
            app_alert(
                self,
                "导出成功",
                f"已保存到:\n{path}",
                lines=[
                    f"device_code: {info.get('device_code')}",
                    f"含登录 token: {'是' if info.get('has_user') else '否'}",
                ],
                note="将此文件复制到虚拟机后，点「导入克隆包」即可模拟同一设备。",
                kind="success",
            )
        except Exception as e:
            app_alert(self, "导出失败", str(e), kind="error")

    def _on_import_bundle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入克隆包", "", "JSON (*.json)")
        if not path:
            return
        if not app_confirm(
            self,
            "确认导入",
            "导入将覆盖本机 device.json / user.json / 激活标记，使本机与服务端视为「同一设备」。",
            lines=["用于虚拟机克隆测试"],
            note="确定继续导入？",
            confirm_text="开始导入",
        ):
            return
        try:
            info = import_bundle(path)
            self._reload_api_client()
            self._refresh_device_display()
            self._update_auth_ui()
            self._append_log(f"已导入克隆包\n  device_code={info.get('device_code')}\n  用户={info.get('user_email') or '(无)'}\n  导出时间={info.get('exported_at') or '未知'}\n  来源={info.get('source_config_dir')}")
            app_alert(
                self,
                "导入成功",
                f"device_code: {info.get('device_code')}",
                lines=[f"用户: {info.get('user_email') or '未包含登录会话'}"],
                note="建议点击「检查设备状态」验证服务端是否认可此设备。",
                kind="success",
            )
        except Exception as e:
            app_alert(self, "导入失败", str(e), kind="error")

    def _on_reset_device_code(self) -> None:
        if not app_confirm(
            self,
            "确认重置",
            "将生成新的 device_code，服务端会视为「新设备」。",
            lines=["当前激活绑定会失效，需重新激活授权码"],
            note="确定继续重置？",
            confirm_text="重置",
            danger=True,
        ):
            return
        old, new = reset_device_code()
        self._reload_api_client()
        self._device_activated = False
        self._activation_code = ""
        self._refresh_device_display()
        self._update_auth_ui()
        self._append_log(f"已重置 device_code\n  旧: {old or '(无)'}\n  新: {new}")
        app_alert(
            self,
            "已重置",
            f"新 device_code:\n{new}",
            note="请重新登录并激活授权码（若需测试新设备风控）。",
            kind="success",
        )

    def _set_backup_buttons_enabled(self, enabled: bool) -> None:
        self.backup_btn.setEnabled(enabled)
        self.restore_btn.setEnabled(enabled)
        self.delete_backup_btn.setEnabled(enabled)

    def _selected_backup_filename(self) -> str:
        row = self.backup_table.currentRow()
        if row < 0:
            return ""
        item = self.backup_table.item(row, 3)
        if not item:
            return ""
        name = item.data(Qt.ItemDataRole.UserRole)
        if name:
            return str(name).strip()
        return item.text().strip()

    def _refresh_backup_list(self) -> None:
        self._run_bg(self.worker.do_list_backups)

    @Slot(list)
    def _on_backup_list_done(self, rows: list) -> None:
        self.backup_table.setRowCount(0)
        for row_data in rows:
            row = self.backup_table.rowCount()
            self.backup_table.insertRow(row)
            created = str(row_data.get("created_at") or "").replace("T", " ")[:19]
            for col, key in enumerate(("created_at", "size_human", "cursor_version", "filename")):
                val = created if key == "created_at" else str(row_data.get(key) or "—")
                item = QTableWidgetItem(val)
                if key == "filename":
                    item.setData(Qt.ItemDataRole.UserRole, row_data.get("filename", ""))
                self.backup_table.setItem(row, col, item)
        if self._pending_backup_success:
            self._pending_backup_success = False
            latest = rows[0] if rows else {}
            ts = str(latest.get("created_at") or "").replace("T", " ")[:19]
            size = latest.get("size_human") or ""
            ver = latest.get("cursor_version") or ""
            lines = ["✓  备份成功，对话历史已保存到本机"]
            meta = "  ·  ".join(x for x in (ts, size, ver) if x and x != "—")
            if meta:
                lines.append(meta)
            _apply_banner_style(self.backup_status, "success", "\n".join(lines))
            return
        if self._pending_restore_success:
            self._pending_restore_success = False
            _apply_banner_style(
                self.backup_status,
                "success",
                "✓  恢复成功，请重新打开 Cursor 查看对话历史",
            )
            return
        if not rows:
            _apply_banner_style(
                self.backup_status,
                "info",
                "暂无备份。点击「备份全部对话」创建第一份备份。",
            )
        else:
            _apply_banner_style(
                self.backup_status,
                "info",
                f"共 {len(rows)} 份备份。恢复前请完全退出 Cursor。",
            )

    def _on_backup_conversations(self) -> None:
        self._set_backup_buttons_enabled(False)
        _apply_banner_style(self.backup_status, "progress", "正在备份 Cursor 对话数据库，请稍候…")
        self._append_log("开始备份 Cursor state.vscdb …")
        self._run_bg(self.worker.do_backup)

    @Slot(bool, str)
    def _on_backup_done(self, ok: bool, msg: str) -> None:
        self._set_backup_buttons_enabled(True)
        self._append_log(f"对话备份 {'成功' if ok else '失败'}: {msg}")
        if ok:
            self._pending_backup_success = True
            self._refresh_backup_list()
        else:
            _apply_banner_style(self.backup_status, "error", f"✗  备份失败：{msg}")

    def _on_restore_conversation(self) -> None:
        filename = self._selected_backup_filename()
        if not filename:
            app_alert(self, "提示", "请先在列表中选择要恢复的备份。")
            return
        if not app_confirm(
            self,
            "确认恢复",
            f"将把备份「{filename}」覆盖回 Cursor 数据库。",
            lines=["恢复前请完全退出 Cursor", "当前数据库会自动备份保护"],
            note="确定继续恢复？",
            confirm_text="开始恢复",
        ):
            return
        self._set_backup_buttons_enabled(False)
        _apply_banner_style(self.backup_status, "progress", f"正在恢复备份「{filename}」，请稍候…")
        self._append_log(f"开始恢复对话备份: {filename}")
        self._run_bg(lambda: self.worker.do_restore(filename))

    @Slot(bool, str)
    def _on_restore_done(self, ok: bool, msg: str) -> None:
        self._set_backup_buttons_enabled(True)
        self._append_log(f"对话恢复 {'成功' if ok else '失败'}: {msg}")
        if ok:
            self._pending_restore_success = True
            self._refresh_backup_list()
        else:
            _apply_banner_style(self.backup_status, "error", f"✗  恢复失败：{msg}")

    def _on_delete_backup(self) -> None:
        filename = self._selected_backup_filename()
        if not filename:
            app_alert(self, "提示", "请先在列表中选择要删除的备份。")
            return
        row = self.backup_table.currentRow()
        size_item = self.backup_table.item(row, 1) if row >= 0 else None
        size_text = size_item.text().strip() if size_item else ""
        size_hint = f"（约 {size_text}）" if size_text else ""
        if not app_confirm(
            self,
            "确认删除",
            f"将永久删除备份「{filename}」{size_hint}。",
            note="此操作不可恢复，确定删除？",
            confirm_text="删除",
            danger=True,
        ):
            return
        self._set_backup_buttons_enabled(False)
        _apply_banner_style(self.backup_status, "progress", f"正在删除备份「{filename}」…")
        self._append_log(f"删除对话备份: {filename}")
        self._run_bg(lambda: self.worker.do_delete_backup(filename))

    @Slot(bool, str)
    def _on_backup_delete_done(self, ok: bool, msg: str) -> None:
        self._set_backup_buttons_enabled(True)
        self._append_log(f"删除对话备份 {'成功' if ok else '失败'}: {msg}")
        if ok:
            _apply_banner_style(self.backup_status, "success", f"✓  {msg}")
            self._refresh_backup_list()
        else:
            _apply_banner_style(self.backup_status, "error", f"✗  {msg}")

    def _bootstrap_session(self, *, defer_sync: bool = False) -> None:
        if self.api.is_logged_in:
            email = self.api.user_info.get("email") or "(未知邮箱)"
            self._append_log(f"已从本地恢复登录会话: {email}")
            if not self.email_input.text().strip():
                self.email_input.setText(self.api.user_info.get("email", ""))
            self._on_init()
            if not defer_sync:
                self._sync_seamless_auto_switch()
        elif has_saved_user_session():
            self._append_log("检测到本地会话文件，但 token 可能已失效，请重新登录")
        if self._device_activated:
            self._append_log("本地标记: 本机曾激活过，正在向服务端确认…")

    def _update_auth_ui(self) -> None:
        email = self.api.user_info.get("email", "") if self.api.is_logged_in else ""
        self._set_auth_stat("account", email or "—")
        self._set_auth_stat("expire", _format_expire_time(self._end_time))
        self._set_auth_stat("quota", self._quota_display_text())
        self._set_auth_stat("code", self._activation_code or "—")
        self._set_auth_stat("device", current_device_code() or self.api.device.code or "—")
        if self._device_activated:
            self.status_badge.setText("已激活")
            self.status_badge.setObjectName("StatusBadgeAvailable")
        else:
            self.status_badge.setText("未激活")
            self.status_badge.setObjectName("StatusBadgeExpired")
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)
        self.redeem_btn.setEnabled(not self._device_activated)
        self._update_header_chips()

    def _default_cursor_hint_path(self) -> str:
        local = os.environ.get("LOCALAPPDATA") or ""
        if local:
            return os.path.join(local, "Programs", "cursor")
        return r"%LOCALAPPDATA%\Programs\cursor"

    def _load_cursor_path_ui(self) -> None:
        if not hasattr(self, "cursor_path_input"):
            return
        try:
            from core.cursor_process import load_user_cursor_path

            path = load_user_cursor_path() or ""
        except Exception:
            path = ""
        self.cursor_path_input.setText(path)
        if not path:
            self.cursor_path_input.setPlaceholderText(
                f"例如 {self._default_cursor_hint_path()}"
            )

    def _on_browse_cursor_path(self) -> None:
        start = self.cursor_path_input.text().strip() or self._default_cursor_hint_path()
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "选择 Cursor 安装目录", start)
        if path:
            self.cursor_path_input.setText(path)

    def _on_save_cursor_path(self) -> None:
        path = self.cursor_path_input.text().strip().strip('"')
        if not path:
            app_alert(self, "提示", "请填写 Cursor 安装目录", kind="warning")
            return
        try:
            from core.cursor_process import (
                save_user_cursor_path,
                validate_user_cursor_path,
            )
        except Exception as e:
            app_alert(self, "保存失败", str(e), kind="error")
            return
        if not os.path.isdir(path):
            app_alert(self, "路径无效", f"目录不存在:\n{path}", kind="warning")
            return
        if not validate_user_cursor_path(path):
            app_alert(
                self,
                "路径无效",
                "该目录下未找到 Cursor 程序文件（workbench）。",
                lines=[f"请选择安装根目录，Windows 通常为：\n{self._default_cursor_hint_path()}"],
                kind="warning",
            )
            return
        if not save_user_cursor_path(path):
            app_alert(self, "保存失败", "无法写入配置文件", kind="error")
            return
        self.switcher.invalidate_inject_cache()
        self._append_log(f"已保存 Cursor 安装目录: {path}")
        app_alert(self, "已保存", f"Cursor 安装目录已保存：\n{path}", kind="success")
        self._refresh_inject_status()

    def _refresh_inject_status(self) -> None:
        """后台检测注入；仅使用用户配置或标准路径，不扫盘。"""
        if self._inject_refreshing:
            return
        self._inject_refreshing = True
        if hasattr(self, "inject_label"):
            self.inject_label.setText("检测注入状态中…")

        def work() -> None:
            try:
                ready = self.switcher.is_cursor_path_ready()
                injected = self.switcher.is_injected(use_cache=False) if ready else False
            except Exception:
                ready, injected = False, False
            self.inject_status_sig.emit(bool(injected), bool(ready))

        threading.Thread(target=work, daemon=True).start()

    @Slot(bool, bool)
    def _on_inject_status(self, injected: bool, path_ready: bool = True) -> None:
        self._inject_refreshing = False
        self._injected_cached = bool(injected) and bool(path_ready)
        if hasattr(self, "inject_label") and hasattr(self, "force_full_cb"):
            if not path_ready:
                self.inject_label.setText("未找到 Cursor · 请在上方填写安装目录并保存")
            else:
                mode = (
                    "无感热替换"
                    if injected and not self.force_full_cb.isChecked()
                    else "完整重启"
                )
                self.inject_label.setText(
                    f"无感注入: {'已开启' if injected else '未开启'}  ·  切号模式: {mode}"
                )
        self._update_header_chips()

    def _apply_init_data(self, raw: dict) -> None:
        data = raw.get("data") or {}
        if data:
            self._device_activated = bool(data.get("activated"))
            self._activation_code = data.get("activation_code") or data.get("card_key") or self._activation_code
            self._end_time = data.get("end_time") or self._end_time
            self._unlimited = bool(data.get("unlimited"))
            self._over_count = data.get("over_count")
            self._sum_count = data.get("sum_count")
            update_auth_state_from_init(data)
            save_local_activated_flag(self._device_activated)
        self._update_auth_ui()

    def _set_email_field(self, email: str) -> None:
        self.email_input.setText(email or "")
        self.email_input.setCursorPosition(0)

    def _load_settings(self) -> None:
        cfg = load_config()
        self.remember_cb.setChecked(bool(cfg.get("remember")))
        if cfg.get("email"):
            self._set_email_field(cfg.get("email", ""))

    def _load_pool_settings(self) -> None:
        cfg = load_config()
        self.interval_spin.blockSignals(True)
        self.interval_jitter_spin.blockSignals(True)
        self.interval_spin.setValue(int(cfg.get("interval", 60) or 60))
        self.interval_jitter_spin.setValue(int(cfg.get("interval_jitter", 0) or 0))
        self.interval_spin.blockSignals(False)
        self.interval_jitter_spin.blockSignals(False)
        self.force_new_cb.setChecked(bool(cfg.get("force_new", False)))
        self.force_full_cb.setChecked(bool(cfg.get("force_full", False)))

    def _load_probe_settings(self) -> None:
        cfg = load_config()
        if not hasattr(self, "probe_interval_spin"):
            return
        self.probe_interval_spin.blockSignals(True)
        self.probe_schedule_cb.blockSignals(True)
        self.probe_interval_spin.setValue(int(cfg.get("probe_interval", 30) or 30))
        self.probe_schedule_cb.setChecked(bool(cfg.get("probe_scheduled", False)))
        self.probe_interval_spin.blockSignals(False)
        self.probe_schedule_cb.blockSignals(False)
        self._probe_scheduled = self.probe_schedule_cb.isChecked()
        if self._probe_scheduled:
            self._start_probe_schedule()

    def _save_settings(self) -> None:
        cfg = load_config()
        cfg["remember"] = self.remember_cb.isChecked()
        cfg["email"] = self.email_input.text().strip() if self.remember_cb.isChecked() else ""
        if hasattr(self, "interval_spin"):
            cfg["interval"] = self.interval_spin.value()
            cfg["interval_jitter"] = self.interval_jitter_spin.value()
            cfg["force_new"] = self.force_new_cb.isChecked()
            cfg["force_full"] = self.force_full_cb.isChecked()
        if hasattr(self, "verbose_log_cb"):
            cfg["verbose_log"] = self.verbose_log_cb.isChecked()
        if hasattr(self, "probe_interval_spin"):
            cfg["probe_interval"] = self.probe_interval_spin.value()
            cfg["probe_scheduled"] = self.probe_schedule_cb.isChecked()
        save_config(cfg)

    def _make_centered_badge_cell(self, badge: QLabel) -> QWidget:
        wrap = QWidget()
        wrap.setObjectName("TableStatusCell")
        wrap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addStretch(1)
        lay.addWidget(badge, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addStretch(1)
        return wrap

    def _make_status_badge(self, status: str) -> QWidget:
        text, obj = _status_label(status)
        badge = QLabel(text)
        badge.setObjectName(obj)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(56, 28)
        return self._make_centered_badge_cell(badge)

    def _confirm_global_action(
        self,
        title: str,
        text: str,
        *,
        confirm_text: str = "确定",
        danger: bool = False,
    ) -> bool:
        chunks = [part.strip() for part in str(text or "").replace("\r\n", "\n").split("\n") if part.strip()]
        message = chunks[0] if chunks else ""
        note = ""
        lines: list[str] = []
        if len(chunks) > 1 and chunks[-1].endswith("？"):
            note = chunks[-1]
            lines = chunks[1:-1]
        elif len(chunks) > 1:
            lines = chunks[1:]
        return app_confirm(
            self,
            title,
            message,
            lines=lines or None,
            note=note,
            confirm_text=confirm_text,
            danger=danger,
        )

    def _update_table_probe_row(self, account_id: str, result: dict) -> None:
        accounts = load_accounts()
        for row, acc in enumerate(accounts):
            if acc.get("id") != account_id:
                continue
            merged = dict(acc)
            for key in ("probe_status", "probe_percent", "probe_wall_percent", "probe_message"):
                if key in result:
                    merged[key] = result[key]
            self.table.setCellWidget(row, 2, self._make_probe_badge(merged))
            self.table.setCellWidget(row, 3, self._make_usage_cell(merged))
            break

    def _make_usage_cell(self, acc: dict) -> QWidget:
        wrap = QWidget()
        wrap.setObjectName("TableUsageCell")
        wrap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(0)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        value, variant, tip = _usage_bar_info(acc)
        if tip:
            wrap.setToolTip(tip)

        if value is None:
            placeholder = QLabel("—")
            placeholder.setObjectName("AccountUsagePlaceholder")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(placeholder)
            return wrap

        bar = UsageBarWidget(value, variant)
        lay.addWidget(bar, 1)
        return wrap

    def _make_probe_badge(self, acc: dict) -> QWidget:
        probe_status = acc.get("probe_status") or ""
        probe_percent = acc.get("probe_percent")
        probe_wall = acc.get("probe_wall_percent")
        text, obj = classify_for_ui(probe_status, probe_percent, probe_wall)
        badge = QLabel(text)
        badge.setObjectName(obj)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(56, 28)
        tip = acc.get("probe_message") or ""
        if tip:
            badge.setToolTip(tip)
        return self._make_centered_badge_cell(badge)

    def _make_table_action_buttons(self, acc: dict) -> QWidget:
        wrap = QWidget()
        wrap.setObjectName("TableActionCell")
        wrap.setMinimumWidth(318)
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(5, 4, 5, 4)
        lay.setSpacing(6)
        detail = QPushButton("详情")
        detail.setObjectName("TableBtnDetail")
        detail.setFixedSize(50, 28)
        detail.clicked.connect(lambda _=None, a=acc: self._show_account_detail(a))
        login = QPushButton("登录")
        login.setObjectName("TableBtn")
        login.setFixedSize(50, 28)
        login.clicked.connect(lambda _=None, a=acc: self._on_switch_local(a))
        copy = QPushButton("复制")
        copy.setObjectName("TableBtnSecondary")
        copy.setFixedSize(50, 28)
        copy.clicked.connect(lambda _=None, a=acc: self._copy_token(a))
        used = QPushButton("标已用")
        used.setObjectName("TableBtnWarn")
        used.setFixedSize(62, 28)
        used.setToolTip("将本地状态标记为已用")
        used.clicked.connect(lambda _=None, aid=acc.get("id", ""): self._mark_row_used(aid))
        delete = QPushButton("删除")
        delete.setObjectName("DangerTableBtn")
        delete.setFixedSize(50, 28)
        delete.clicked.connect(lambda _=None, aid=acc.get("id", ""): self._delete_row(aid))
        if acc.get("status") == "used":
            used.setEnabled(False)
        for btn in (detail, login, copy, used, delete):
            lay.addWidget(btn)
        return wrap

    def _show_account_detail(self, acc: dict) -> None:
        AccountDetailDialog(acc, self).exec()

    def _populate_table_row(self, row: int, acc: dict) -> None:
        self.table.setRowHeight(row, 58)
        email = acc.get("email", "")
        fetched = _format_fetched_at(acc.get("fetched_at", ""))
        for col, value in ((0, email), (5, fetched)):
            item = QTableWidgetItem(value)
            if col == 0:
                item.setToolTip(email)
            elif col == 5:
                item.setToolTip(fetched)
            item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row, col, item)
        self.table.setCellWidget(row, 1, self._make_status_badge(acc.get("status", "available")))
        self.table.setCellWidget(row, 2, self._make_probe_badge(acc))
        self.table.setCellWidget(row, 3, self._make_usage_cell(acc))
        self.table.setCellWidget(row, 4, self._make_table_action_buttons(acc))

    def _refresh_table(self) -> None:
        if not hasattr(self, "table"):
            return
        accounts = load_accounts()
        self.accounts_empty_wrap.setVisible(not accounts)
        self.table.setVisible(bool(accounts))
        self.table.setRowCount(len(accounts))
        for row, acc in enumerate(accounts):
            self._populate_table_row(row, acc)
        self._update_accounts_stats_chip()

    def _refresh_table_chunked(
        self,
        *,
        on_progress: Callable[[int, int], object] | None = None,
        on_done: Callable[[], object] | None = None,
        batch_size: int = 20,
    ) -> None:
        if not hasattr(self, "table"):
            if on_done:
                on_done()
            return
        accounts = load_accounts()
        total = len(accounts)
        self.accounts_empty_wrap.setVisible(not accounts)
        self.table.setVisible(bool(accounts))
        self.table.setRowCount(total)
        if total <= 0:
            self._update_accounts_stats_chip()
            if on_progress:
                on_progress(0, 0)
            if on_done:
                on_done()
            return

        state = {'index': 0}

        def tick() -> None:
            start = state['index']
            if start >= total:
                self._update_accounts_stats_chip()
                if on_done:
                    on_done()
                return
            end = min(start + batch_size, total)
            for row in range(start, end):
                self._populate_table_row(row, accounts[row])
            state['index'] = end
            if on_progress:
                on_progress(end, total)
            QTimer.singleShot(0, tick)

        tick()

    def _update_accounts_stats_chip(self) -> None:
        if not hasattr(self, "accounts_stats_chip"):
            return
        self.accounts_stats_chip.set_stats(summarize_accounts())

    def _show_account_stats_dialog(self) -> None:
        stats = summarize_accounts()
        if not stats.get("total"):
            app_alert(self, "提示", "账号库为空")
            return
        AccountStatsDialog(stats, self).exec()

    def _copy_token(self, acc: dict) -> None:
        token = acc.get("token", "")
        if not token:
            app_alert(self, "提示", "无 Token", kind="warning")
            return
        QApplication.clipboard().setText(token)
        self._append_log(f"已复制 Token: {acc.get('email', '')}")

    def _delete_row(self, account_id: str) -> None:
        if delete_account(account_id):
            self._refresh_table()

    def _mark_row_used(self, account_id: str) -> None:
        if update_status(account_id, "used"):
            self._append_log("账号已手动标记为已用")
            self._refresh_table()

    def _set_probe_ui_busy(self, busy: bool, total: int = 0) -> None:
        self._probing = busy
        self.probe_selected_btn.setEnabled(not busy)
        self.probe_all_btn.setEnabled(not busy)
        self.probe_progress.setVisible(busy)
        if busy:
            self.probe_progress.setRange(0, max(total, 1))
            self.probe_progress.setValue(0)
        else:
            self.probe_progress.setValue(0)

    def _start_probe(self, account_ids: list[str]) -> None:
        if self._probing:
            return
        ids = [aid for aid in account_ids if aid]
        if not ids:
            app_alert(self, "提示", "没有可探测的账号")
            return
        self._set_probe_ui_busy(True, len(ids))
        # 单条探测最坏约 20s（双端点超时）；批量按条数放宽，超时后强制收尾 UI
        watchdog_ms = min(180_000, max(25_000, 20_000 * len(ids)))
        QTimer.singleShot(watchdog_ms, self._probe_watchdog)
        try:
            self._append_log(
                f"【探测】开始并发探测 {len(ids)} 条账号（{min(PROBE_MAX_WORKERS, len(ids))} 线程，仅 Token 鉴权）…"
            )
            self._run_bg(lambda: self.worker.do_probe_accounts(ids))
        except Exception as e:
            self._set_probe_ui_busy(False)
            app_alert(self, "探测失败", str(e), kind="error")

    def _probe_watchdog(self) -> None:
        if not self._probing:
            return
        self._append_log("【探测】等待超时，已恢复界面（后台任务可能仍在进行）")
        try:
            self.worker.request_probe_stop()
        except Exception:
            pass
        self._set_probe_ui_busy(False)

    def _on_probe_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not rows:
            app_alert(self, "提示", "请先选中要探测的账号")
            return
        accounts = load_accounts()
        ids = [accounts[r].get("id", "") for r in rows if 0 <= r < len(accounts)]
        self._start_probe(ids)

    def _on_probe_all(self) -> None:
        accounts = load_accounts()
        if not accounts:
            app_alert(self, "提示", "没有可探测的账号")
            return
        count = len(accounts)
        if not self._confirm_global_action(
            "确认探测全部",
            f"将对全部 {count} 条账号并发探测用量。\n"
            "仅使用各账号自己的 Token，不写入本机设备信息。\n\n"
            "确定继续？",
            confirm_text="开始探测",
        ):
            return
        ids = [a.get("id", "") for a in accounts]
        self._start_probe(ids)

    def _probe_single_async(self, account_id: str) -> None:
        if not account_id or self._probing:
            return
        self._set_probe_ui_busy(True, 1)
        self._run_bg(lambda: self.worker.do_probe_accounts([account_id]))

    @Slot(int, int, str)
    def _on_probe_progress(self, done: int, total: int, email: str) -> None:
        self.probe_progress.setMaximum(max(total, 1))
        self.probe_progress.setValue(done)
        if email:
            self.probe_progress.setFormat(f"探测中 {done}/{total}: {email}")

    @Slot(str, dict)
    def _on_probe_item_done(self, account_id: str, result: dict) -> None:
        self._update_table_probe_row(account_id, result)

    @Slot(bool, str)
    def _on_probe_batch_done(self, ok: bool, msg: str) -> None:
        self._set_probe_ui_busy(False)
        self._append_log(f"【探测】{msg}")
        self._refresh_table()

    def _on_probe_settings_changed(self) -> None:
        self._save_settings()
        if self._probe_scheduled:
            self._start_probe_schedule()

    def _on_probe_schedule_toggled(self, checked: bool) -> None:
        self._probe_scheduled = checked
        self._save_settings()
        if checked:
            self._start_probe_schedule()
        else:
            self._probe_timer.stop()
            self._append_log("已停止定时探测")

    def _start_probe_schedule(self) -> None:
        minutes = self.probe_interval_spin.value()
        self._probe_timer.start(max(minutes, 5) * 60 * 1000)
        self._append_log(f"定时探测已开启，间隔 {minutes} 分钟")

    def _on_probe_schedule_tick(self) -> None:
        if self._probing:
            self._append_log("【探测】手动批量进行中，跳过本轮定时探测")
            return
        minutes = self.probe_interval_spin.value()
        max_age = max(minutes, 5) * 60
        accounts = get_accounts_needing_probe(max_age)
        if not accounts:
            return
        ids = [a.get("id", "") for a in accounts if a.get("id")]
        self._append_log(f"【探测】定时任务：{len(ids)} 条待重探")
        self._start_probe(ids)

    def _require_ready(self) -> bool:
        if not self.api.is_logged_in:
            app_alert(self, "提示", "请先登录", kind="warning")
            return False
        if not self._device_activated:
            app_alert(self, "提示", "本机未激活，请先激活授权码后再操作", kind="warning")
            return False
        return True

    def _on_login(self) -> None:
        email = self.email_input.text().strip()
        password = self.password_input.text()
        if not email or not password:
            app_alert(self, "提示", "请填写邮箱和密码", kind="warning")
            return
        self.login_btn.setEnabled(False)
        self._append_log(f"登录: {email}")
        self._run_bg(lambda: self.worker.do_login(email, password))

    @Slot(bool, str, dict)
    def _on_login_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.login_btn.setEnabled(True)
        self._append_log(f"登录 {'成功' if ok else '失败'}: {msg}")
        self._log_json(raw)
        if ok:
            self.password_input.clear()
            self._save_settings()
            self._update_auth_ui()
            self._sync_seamless_auto_switch()
            self._on_init()
        else:
            app_alert(self, "登录失败", msg, kind="error")

    def _on_redeem(self) -> None:
        if self._device_activated:
            app_alert(
                self,
                "无需激活",
                f"本机已激活，请勿重复绑定授权码。\n当前码: {self._activation_code or '(未知)'}",
            )
            return
        code = self.redeem_input.text().strip()
        if not code:
            app_alert(self, "提示", "请填写授权码", kind="warning")
            return
        if not self.api.is_logged_in:
            app_alert(self, "提示", "请先登录", kind="warning")
            return
        if not app_confirm(
            self,
            "确认激活",
            "每个授权码只能绑定一台机器。",
            note="确认在本机激活？",
            confirm_text="激活",
        ):
            return
        self.redeem_btn.setEnabled(False)
        self._append_log(f"激活授权码: {code[:4]}***")
        self._run_bg(lambda: self.worker.do_redeem(code))

    @Slot(bool, str, dict)
    def _on_redeem_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.redeem_btn.setEnabled(not ok)
        self._append_log(f"激活 {'成功' if ok else '失败'}: {msg}")
        self._log_json(raw)
        if ok:
            self.redeem_input.clear()
            self._on_init()
            self._on_quota()
        else:
            app_alert(self, "激活失败", msg, kind="error")

    def _on_init(self) -> None:
        self.init_btn.setEnabled(False)
        self._append_log("检查设备状态 (init_device)…")
        self._run_bg(self.worker.do_init)

    @Slot(bool, str, dict)
    def _on_init_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.init_btn.setEnabled(True)
        if ok:
            self._apply_init_data(raw)
        self._append_log(msg if ok else f"init_device 失败: {msg}")
        self._log_json(raw)

    def _on_quota(self) -> None:
        self._run_bg(self.worker.do_quota)

    @Slot(bool, str, dict)
    def _on_quota_done(self, ok: bool, msg: str, raw: dict) -> None:
        if not ok:
            self._append_log(f"额度查询失败: {msg}")
            return
        data = raw.get("data") or {}
        self._unlimited = bool(data.get("unlimited"))
        self._over_count = data.get("over_count", self._over_count)
        self._sum_count = data.get("sum_count", self._sum_count)
        self.quota_label.setText(f"剩余额度: {'无限' if self._unlimited else self._quota_display_text()}")
        self._update_auth_ui()

    def _poll_wait_seconds(self) -> tuple[int, int, int]:
        base = self.interval_spin.value()
        jitter = random.randint(0, self.interval_jitter_spin.value()) if self.interval_jitter_spin.value() > 0 else 0
        return base + jitter, base, jitter

    def _schedule_next_poll(self) -> None:
        if not self._poll_running:
            return
        wait, base, jitter = self._poll_wait_seconds()
        jmax = self.interval_jitter_spin.value()
        self._poll_timer.start(wait * 1000)
        if jitter > 0:
            extra = f" + 随机 {jitter}s（本次抽取，上限 {jmax}s）"
        else:
            extra = f"（随机上限 {jmax}s，本次未加）" if jmax > 0 else ""
        self._append_log(f"下次拉取: {wait}s 后（基础 {base}s{extra}）")

    def _on_fetch_once(self) -> None:
        if self._require_ready():
            self._do_fetch()

    def _toggle_poll(self) -> None:
        if self._poll_running:
            self._poll_running = False
            self._poll_timer.stop()
            self.poll_btn.setText("开始定时拉取")
            self._append_log("已停止定时拉取")
            return
        if not self._require_ready():
            return
        self._poll_running = True
        self.poll_btn.setText("停止拉取")
        self._save_settings()
        jmax = self.interval_jitter_spin.value()
        jitter_desc = f"随机 0~{jmax}s" if jmax > 0 else "无随机抖动"
        self._append_log(
            f"开始定时拉取，基础间隔 {self.interval_spin.value()}s，{jitter_desc}（仅保存，不自动切号）"
        )
        self._do_fetch()

    def _on_poll_tick(self) -> None:
        if self._poll_running:
            self._do_fetch()

    def _do_fetch(self) -> None:
        if self._fetching:
            return
        self._fetching = True
        self.fetch_once_btn.setEnabled(False)
        self.poll_btn.setEnabled(False)
        self.fetch_progress.setVisible(True)
        force_new = self.force_new_cb.isChecked()
        self._append_log(f"【拉取保存】get_credentials(force_new={force_new}) …")
        self._run_bg(lambda: self.worker.do_fetch(force_new))

    @Slot(bool, str, dict)
    def _on_fetch_done(self, ok: bool, msg: str, raw: dict) -> None:
        self._fetching = False
        self.fetch_once_btn.setEnabled(True)
        self.poll_btn.setEnabled(True)
        self.fetch_progress.setVisible(False)
        self._append_log(f"【拉取保存】{'成功' if ok else '失败'}: {msg}")
        self._log_json(raw)
        if ok:
            data = raw.get("data") or {}
            email = data.get("email")
            token = data.get("token")
            if email and token:
                entry = add_account(
                    email=email,
                    token=token,
                    pwd=data.get("pwd") or data.get("password") or "",
                    refresh_token=data.get("refresh_token") or "",
                    api_message=msg,
                    raw=data,
                )
                self._append_log(f"【拉取保存】已写入账号库: {email}（未登录 Cursor）")
                self._refresh_table()
                aid = entry.get("id", "")
                if aid:
                    self._append_log(f"【探测】拉取后自动探测: {email}")
                    self._probe_single_async(aid)
            else:
                self._append_log(f"【拉取保存】响应缺少邮箱或 Token: {msg}")
        else:
            self._append_log(f"【拉取保存】失败: {msg}")
        if self._poll_running:
            self._schedule_next_poll()

    def _update_switch_pool_btn(self) -> None:
        if self._switching:
            self.switch_pool_btn.setEnabled(False)
            self.switch_pool_btn.setText("切号进行中…")
            return
        if self._switch_cooldown_remaining > 0:
            self.switch_pool_btn.setEnabled(False)
            self.switch_pool_btn.setText(f"冷却中，请等待 {self._switch_cooldown_remaining} 秒")
            self.switch_cooldown_bar.setVisible(True)
            self.switch_cooldown_bar.setValue(SWITCH_COOLDOWN_SECONDS - self._switch_cooldown_remaining)
            return
        self.switch_pool_btn.setEnabled(True)
        self.switch_pool_btn.setText("从号池获取并登录 Cursor")
        self.switch_cooldown_bar.setVisible(False)

    def _start_switch_cooldown(self, seconds: int) -> None:
        self._switch_cooldown_remaining = seconds
        self.switch_cooldown_bar.setRange(0, seconds)
        self.switch_cooldown_bar.setValue(0)
        self.switch_cooldown_bar.setVisible(True)
        self._switch_cooldown_timer.start(1000)
        self._update_switch_pool_btn()
        self.switch_status.setText(f"切号成功，已进入 {seconds} 秒风控冷却，冷却结束后可再次切号。")
        self._append_log(f"切号冷却开始: {seconds}s")

    def _on_switch_cooldown_tick(self) -> None:
        self._switch_cooldown_remaining -= 1
        if self._switch_cooldown_remaining <= 0:
            self._switch_cooldown_timer.stop()
            self._switch_cooldown_remaining = 0
            self.switch_status.setText("冷却结束，可以再次从号池切号。")
            self._append_log("切号冷却结束")
        self._update_switch_pool_btn()

    def _on_switch_from_pool(self) -> None:
        if self._switch_cooldown_remaining > 0:
            app_alert(
                self,
                "冷却中",
                f"切号成功后需等待 {self._switch_cooldown_remaining} 秒才能再次操作。",
                note="用于降低风控触发风险。",
                kind="warning",
            )
            return
        if not self._require_ready() or self._switching:
            return
        force_full = self.force_full_cb.isChecked()
        mode = "完整重启" if force_full else ("无感热替换" if self._injected_cached else "完整重启")
        if SwitchConfirmDialog(mode=mode, cooldown_seconds=SWITCH_COOLDOWN_SECONDS, parent=self).exec() != QDialog.DialogCode.Accepted:
            return
        self._switching = True
        self._switch_from_pool = True
        self.switch_status.setText("正在从号池获取账号并登录 Cursor…")
        self._update_switch_pool_btn()
        self._append_log(f"【切号】开始从号池获取并登录 Cursor（模式: {mode}）…")
        self._run_bg(lambda: self.worker.do_switch_pool(self.force_new_cb.isChecked(), force_full))

    def _on_switch_local(self, acc: dict) -> None:
        # 账号库切号仅依赖本地凭证，与登录/激活状态无关
        if self._switching:
            return
        email = acc.get("email", "")
        token = acc.get("token", "")
        refresh = acc.get("refresh_token", "")
        if not email or not token:
            app_alert(self, "提示", "本地账号缺少邮箱或 Token", kind="warning")
            return
        self._goto_page(PAGE_POOL)
        self._switching = True
        self._switch_from_pool = False
        self.switch_status.setText(f"本地账号登录: {email}")
        self._update_switch_pool_btn()
        self._append_log(f"【切号】本地账号登录: {email}")
        self._run_bg(lambda: self.worker.do_switch_local(email, token, refresh))

    @Slot(object)
    def _on_switch_done(self, outcome: SwitchOutcome) -> None:
        self._switching = False
        self.switcher.invalidate_inject_cache()
        for step in getattr(outcome, "steps", []) or []:
            self._append_log(f"【切号】  → {step}")
        ok = bool(outcome.ok)
        mode = outcome.mode or "—"
        self._append_log(f"【切号】{'成功' if ok else '失败'} [{mode}]: {outcome.message}")
        self.switch_status.setText(f"{'成功' if ok else '失败'}: {outcome.message}" + (f" ({outcome.email})" if outcome.email else ""))
        self._refresh_inject_status()
        self._update_switch_pool_btn()
        if ok:
            if self._switch_from_pool:
                data = outcome.account_data or {}
                email = outcome.email or data.get("email") or ""
                token = data.get("token") or ""
                if email and token:
                    entry = add_account(
                        email=email,
                        token=token,
                        pwd=data.get("pwd") or data.get("password") or "",
                        refresh_token=data.get("refresh_token") or "",
                        api_message=outcome.message,
                        raw=data,
                    )
                    mark_account_used(email)
                    self._append_log(f"【切号】已写入账号库并标记已用: {email}")
                    self._refresh_table()
                    aid = entry.get("id", "")
                    if aid:
                        self._append_log(f"【探测】切号后自动探测: {email}")
                        self._probe_single_async(aid)
                elif email:
                    if mark_account_used(email):
                        self._refresh_table()
            elif outcome.email:
                self._append_log(f"【切号】当前账号: {outcome.email}")
                if mark_account_used(outcome.email):
                    self._refresh_table()
            cooldown = SWITCH_COOLDOWN_SECONDS if self._switch_from_pool else 0
            if cooldown > 0:
                self._start_switch_cooldown(cooldown)
            SwitchDoneDialog(
                email=outcome.email or "",
                message=outcome.message or "Cursor 已完整重启。",
                cooldown_seconds=cooldown,
                parent=self,
            ).exec()
        else:
            app_alert(self, "切号失败", outcome.message, kind="error")

    def _on_export(self) -> None:
        accounts = load_accounts()
        if not accounts:
            app_alert(self, "提示", "账号库为空，无可导出内容")
            return
        default_name = f"accounts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        path, _selected = QFileDialog.getSaveFileName(
            self,
            "导出账号库",
            default_name,
            "CSV 表格 (*.csv);;JSON 完整备份 (*.json)",
        )
        if not path:
            return
        try:
            fmt, count = export_accounts(path)
            fmt_label = "CSV" if fmt == "csv" else "JSON"
            self._append_log(f"【导出】已导出 {count} 条账号 → {path}（{fmt_label}）")
            app_alert(
                self,
                "导出成功",
                f"已导出 {count} 条账号到:\n{path}",
                lines=[f"格式: {fmt_label}"],
                note="⚠ 文件含 Token 等敏感信息，请勿泄露或上传到公共位置。",
                kind="success",
            )
        except Exception as e:
            app_alert(self, "导出失败", str(e), kind="error")

    def _on_clear_accounts(self) -> None:
        accounts = load_accounts()
        if not accounts:
            return
        if not self._confirm_global_action(
            "确认清空账号库",
            f"将永久删除本地保存的 {len(accounts)} 条账号及探测记录，此操作不可恢复。\n\n确定清空？",
            confirm_text="清空",
            danger=True,
        ):
            return
        clear_accounts()
        self._refresh_table()

    def _on_clear_log(self) -> None:
        self.log_view.clear()
        self._append_log("日志已清空")

    def closeEvent(self, event) -> None:
        self._save_settings()
        self._poll_timer.stop()
        self._probe_timer.stop()
        self.worker.request_probe_stop()
        self._switch_cooldown_timer.stop()
        try:
            from core import seamless_server

            seamless_server.stop_server()
        except Exception:
            pass
        super().closeEvent(event)


def _apply_table_palette(table: QTableWidget) -> None:
    """确保选中行使用浅蓝底 + 深色字，避免系统主题把选中文字洗白。"""
    pal = table.palette()
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#dbeafe"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#172033"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#172033"))
    table.setPalette(pal)


def run_application(app: QApplication, splash) -> int:
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#dbeafe"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#172033"))
    app.setPalette(palette)

    splash.set_message("正在构建主界面…")
    app.processEvents()

    win = MainWindow()
    splash.set_message("正在打开窗口…")
    app.processEvents()
    win.begin_startup(app, splash)
    return app.exec()


def main() -> int:
    """无闪屏入口（供调试）。"""
    from app_icon import apply_app_icon

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    apply_app_icon(app)
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6b7280"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#dbeafe"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#172033"))
    app.setPalette(palette)
    win = MainWindow()
    win.begin_startup(app)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
