"""号池拉取测试 — PySide6 可视化界面"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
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
    load_config,
    save_config,
    update_status,
    accounts_file_path,
)

# 复用主项目 API 客户端
from api.client import ApiClient


class ApiWorker(QObject):
    """后台线程执行网络请求，结果通过信号回传 UI。"""

    log = Signal(str)
    login_done = Signal(bool, str, dict)
    redeem_done = Signal(bool, str, dict)
    init_done = Signal(bool, str, dict)
    quota_done = Signal(bool, str, dict)
    fetch_done = Signal(bool, str, dict)

    def __init__(self, api: ApiClient):
        super().__init__()
        self.api = api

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


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('号池拉取测试工具')
        self.resize(1100, 720)

        self.api = ApiClient()
        self.worker = ApiWorker(self.api)
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_poll_tick)
        self._fetching = False
        self._poll_running = False

        self._build_ui()
        self._wire_worker()
        self._load_settings()
        self._refresh_table()
        self._update_status_bar()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # —— 授权区 ——
        auth_box = QGroupBox('授权与登录')
        auth_form = QFormLayout(auth_box)
        auth_form.setSpacing(8)

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText('用户邮箱（领号前需登录）')
        auth_form.addRow('邮箱', self.email_input)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText('用户密码')
        auth_form.addRow('密码', self.password_input)

        self.redeem_input = QLineEdit()
        self.redeem_input.setPlaceholderText('激活码 / 授权码（兑换 Cursor 额度）')
        auth_form.addRow('授权码', self.redeem_input)

        self.remember_cb = QCheckBox('记住邮箱与授权码（密码不保存）')
        auth_form.addRow('', self.remember_cb)

        auth_btn_row = QHBoxLayout()
        self.login_btn = QPushButton('登录')
        self.login_btn.clicked.connect(self._on_login)
        self.redeem_btn = QPushButton('激活授权码')
        self.redeem_btn.clicked.connect(self._on_redeem)
        self.init_btn = QPushButton('检查设备状态')
        self.init_btn.clicked.connect(self._on_init)
        auth_btn_row.addWidget(self.login_btn)
        auth_btn_row.addWidget(self.redeem_btn)
        auth_btn_row.addWidget(self.init_btn)
        auth_btn_row.addStretch()
        auth_form.addRow('', auth_btn_row)

        self.auth_status = QLabel('未登录')
        self.auth_status.setStyleSheet('color: #64748b; font-size: 12px;')
        auth_form.addRow('状态', self.auth_status)

        layout.addWidget(auth_box)

        # —— 拉号控制 ——
        poll_box = QGroupBox('号池拉取（风控测试）')
        poll_row = QHBoxLayout(poll_box)

        poll_row.addWidget(QLabel('间隔(秒)'))
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(10, 3600)
        self.interval_spin.setValue(60)
        self.interval_spin.setFixedWidth(80)
        poll_row.addWidget(self.interval_spin)

        self.force_new_cb = QCheckBox('force_new（强制新号，跳过复用逻辑）')
        poll_row.addWidget(self.force_new_cb)

        self.fetch_once_btn = QPushButton('立即拉取一次')
        self.fetch_once_btn.clicked.connect(self._on_fetch_once)
        poll_row.addWidget(self.fetch_once_btn)

        self.poll_btn = QPushButton('开始每 60s 拉取')
        self.poll_btn.clicked.connect(self._toggle_poll)
        poll_row.addWidget(self.poll_btn)

        self.quota_btn = QPushButton('刷新额度')
        self.quota_btn.clicked.connect(self._on_quota)
        poll_row.addWidget(self.quota_btn)

        poll_row.addStretch()

        self.quota_label = QLabel('剩余额度: —')
        self.quota_label.setStyleSheet('font-weight: 600; color: #0f172a;')
        poll_row.addWidget(self.quota_label)

        layout.addWidget(poll_box)

        # —— 账号表 + 日志 ——
        splitter = QSplitter(Qt.Orientation.Vertical)

        table_wrap = QWidget()
        table_layout = QVBoxLayout(table_wrap)
        table_layout.setContentsMargins(0, 0, 0, 0)

        table_hdr = QHBoxLayout()
        table_hdr.addWidget(QLabel('本地账号库'))
        table_hdr.addStretch()
        self.export_btn = QPushButton('导出 CSV')
        self.export_btn.clicked.connect(self._on_export)
        self.clear_btn = QPushButton('清空列表')
        self.clear_btn.clicked.connect(self._on_clear_accounts)
        table_hdr.addWidget(self.export_btn)
        table_hdr.addWidget(self.clear_btn)
        table_layout.addLayout(table_hdr)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ['邮箱', '密码', 'Token', '状态', '拉取时间', 'API 消息', '操作']
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        table_layout.addWidget(self.table)

        splitter.addWidget(table_wrap)

        log_wrap = QWidget()
        log_layout = QVBoxLayout(log_wrap)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_layout.addWidget(QLabel('请求日志（风控返回会显示在这里）'))
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont('Consolas', 10))
        log_layout.addWidget(self.log_view)
        splitter.addWidget(log_wrap)
        splitter.setSizes([420, 200])

        layout.addWidget(splitter, 1)

        hint = QLabel(
            f'数据文件: {accounts_file_path()}  ·  device_code: {self.api.device.code}'
        )
        hint.setStyleSheet('color: #94a3b8; font-size: 11px;')
        layout.addWidget(hint)

    def _wire_worker(self) -> None:
        self.worker.log.connect(self._append_log)
        self.worker.login_done.connect(self._on_login_done)
        self.worker.redeem_done.connect(self._on_redeem_done)
        self.worker.init_done.connect(self._on_init_done)
        self.worker.quota_done.connect(self._on_quota_done)
        self.worker.fetch_done.connect(self._on_fetch_done)

    def _run_bg(self, fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _append_log(self, text: str) -> None:
        ts = datetime.now().strftime('%H:%M:%S')
        self.log_view.append(f'[{ts}] {text}')
        self.log_view.ensureCursorVisible()

    def _load_settings(self) -> None:
        cfg = load_config()
        if cfg.get('remember'):
            self.remember_cb.setChecked(True)
            self.email_input.setText(cfg.get('email', ''))
            self.redeem_input.setText(cfg.get('redeem_code', ''))
        self.interval_spin.setValue(int(cfg.get('interval', 60) or 60))
        self.force_new_cb.setChecked(bool(cfg.get('force_new', False)))

    def _save_settings(self) -> None:
        cfg = {
            'remember': self.remember_cb.isChecked(),
            'email': self.email_input.text().strip() if self.remember_cb.isChecked() else '',
            'redeem_code': self.redeem_input.text().strip() if self.remember_cb.isChecked() else '',
            'interval': self.interval_spin.value(),
            'force_new': self.force_new_cb.isChecked(),
        }
        save_config(cfg)

    def _update_status_bar(self) -> None:
        logged = '已登录' if self.api.is_logged_in else '未登录'
        nick = (self.api.user_info or {}).get('email', '')
        self.auth_status.setText(f'{logged}  {nick}  ·  device: {self.api.device.code[:16]}…')

    def _refresh_table(self) -> None:
        accounts = load_accounts()
        self.table.setRowCount(len(accounts))
        for row, a in enumerate(accounts):
            email = a.get('email', '')
            pwd = a.get('pwd', '')
            token = a.get('token', '')
            token_show = (token[:24] + '…') if len(token) > 24 else token
            status = a.get('status', 'available')
            fetched = a.get('fetched_at', '')
            api_msg = a.get('api_message', '')

            self.table.setItem(row, 0, QTableWidgetItem(email))
            self.table.setItem(row, 1, QTableWidgetItem(pwd))
            self.table.setItem(row, 2, QTableWidgetItem(token_show))
            self.table.setItem(row, 3, QTableWidgetItem(status))
            self.table.setItem(row, 4, QTableWidgetItem(fetched))
            self.table.setItem(row, 5, QTableWidgetItem(api_msg))

            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(4, 2, 4, 2)
            btn_layout.setSpacing(4)

            copy_btn = QPushButton('复制Token')
            copy_btn.setProperty('account_id', a.get('id'))
            copy_btn.clicked.connect(lambda _=False, acc=a: self._copy_token(acc))
            use_btn = QPushButton('标记已用')
            use_btn.clicked.connect(lambda _=False, aid=a.get('id'): self._mark_used(aid))
            del_btn = QPushButton('删除')
            del_btn.clicked.connect(lambda _=False, aid=a.get('id'): self._delete_row(aid))
            btn_layout.addWidget(copy_btn)
            btn_layout.addWidget(use_btn)
            btn_layout.addWidget(del_btn)
            self.table.setCellWidget(row, 6, btn_widget)

    def _copy_token(self, acc: dict) -> None:
        token = acc.get('token', '')
        if token:
            QApplication.clipboard().setText(token)
            self._append_log(f'已复制 Token: {acc.get("email", "")}')
        else:
            QMessageBox.warning(self, '提示', '该条记录没有 Token')

    def _mark_used(self, account_id: str) -> None:
        update_status(account_id, 'used')
        self._refresh_table()

    def _delete_row(self, account_id: str) -> None:
        delete_account(account_id)
        self._refresh_table()

    def _on_login(self) -> None:
        email = self.email_input.text().strip()
        password = self.password_input.text()
        if not email or not password:
            QMessageBox.warning(self, '提示', '请填写邮箱和密码')
            return
        self.login_btn.setEnabled(False)
        self._append_log(f'登录请求: {email}')
        self._run_bg(self.worker.do_login, email, password)

    @Slot(bool, str, dict)
    def _on_login_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.login_btn.setEnabled(True)
        self._append_log(f'登录 {"成功" if ok else "失败"}: {msg}')
        if raw:
            self._append_log(json.dumps(raw, ensure_ascii=False, indent=2))
        self._update_status_bar()
        self._save_settings()
        if ok:
            self._on_init()

    def _on_redeem(self) -> None:
        code = self.redeem_input.text().strip()
        if not code:
            QMessageBox.warning(self, '提示', '请填写授权码')
            return
        if not self.api.is_logged_in:
            QMessageBox.warning(self, '提示', '请先登录后再激活授权码')
            return
        self.redeem_btn.setEnabled(False)
        self._append_log(f'激活请求: {code[:4]}***')
        self._run_bg(self.worker.do_redeem, code)

    @Slot(bool, str, dict)
    def _on_redeem_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.redeem_btn.setEnabled(True)
        self._append_log(f'激活 {"成功" if ok else "失败"}: {msg}')
        if raw:
            self._append_log(json.dumps(raw, ensure_ascii=False, indent=2))
        self._save_settings()
        if ok:
            self._on_init()
            self._on_quota()

    def _on_init(self) -> None:
        self.init_btn.setEnabled(False)
        self._append_log('设备初始化 init_device …')
        self._run_bg(self.worker.do_init)

    @Slot(bool, str, dict)
    def _on_init_done(self, ok: bool, msg: str, raw: dict) -> None:
        self.init_btn.setEnabled(True)
        self._append_log(f'init_device {"OK" if ok else "FAIL"}: {msg}')
        if raw:
            self._append_log(json.dumps(raw, ensure_ascii=False, indent=2))
        d = raw.get('data') or {}
        if ok and d.get('banned'):
            self._append_log('⚠ 设备已被封禁')
        elif ok and not d.get('activated'):
            self._append_log('⚠ 设备未激活，请先填写授权码并激活')

    def _on_quota(self) -> None:
        self._run_bg(self.worker.do_quota)

    @Slot(bool, str, dict)
    def _on_quota_done(self, ok: bool, msg: str, raw: dict) -> None:
        if not ok:
            self._append_log(f'额度查询失败: {msg}')
            return
        d = raw.get('data') or {}
        if d.get('unlimited'):
            self.quota_label.setText('剩余额度: 无限')
        else:
            remain = d.get('over_count', 0)
            total = d.get('sum_count', 0)
            self.quota_label.setText(f'剩余额度: {remain} / {total}')

    def _on_fetch_once(self) -> None:
        if not self.api.is_logged_in:
            QMessageBox.warning(self, '提示', '请先登录')
            return
        self._do_fetch()

    def _toggle_poll(self) -> None:
        if self._poll_running:
            self._poll_timer.stop()
            self._poll_running = False
            self.poll_btn.setText('开始每 60s 拉取')
            self._append_log('已停止定时拉取')
            return
        if not self.api.is_logged_in:
            QMessageBox.warning(self, '提示', '请先登录')
            return
        sec = self.interval_spin.value()
        self._poll_timer.start(sec * 1000)
        self._poll_running = True
        self.poll_btn.setText('停止定时拉取')
        self._append_log(f'开始定时拉取，间隔 {sec}s')
        self._save_settings()
        self._do_fetch()

    def _on_poll_tick(self) -> None:
        self._do_fetch()

    def _do_fetch(self) -> None:
        if self._fetching:
            self._append_log('跳过：上一次拉取尚未结束')
            return
        self._fetching = True
        self.fetch_once_btn.setEnabled(False)
        force = self.force_new_cb.isChecked()
        self._append_log(f'拉取号池 get_credentials(force_new={force}) …')
        self._run_bg(self.worker.do_fetch, force)

    @Slot(bool, str, dict)
    def _on_fetch_done(self, ok: bool, msg: str, raw: dict) -> None:
        self._fetching = False
        self.fetch_once_btn.setEnabled(True)
        self._append_log(f'领号 {"成功" if ok else "失败"}: {msg}')
        self._append_log(json.dumps(raw, ensure_ascii=False, indent=2))

        if ok:
            data = raw.get('data') or {}
            email = data.get('email', '')
            token = data.get('token', '')
            if email and token:
                entry = add_account(
                    email=email,
                    token=token,
                    pwd=data.get('pwd', '') or '',
                    refresh_token=data.get('refresh_token', '') or '',
                    api_message=msg,
                    raw=data,
                )
                self._append_log(f'已保存到本地: {entry.get("email")}')
                self._refresh_table()
            else:
                self._append_log('成功但无 email/token，未写入本地库')
        else:
            # 风控拦截等信息也记录到日志，便于观察
            flags = []
            if raw.get('device_blocked'):
                flags.append('device_blocked')
            if raw.get('auth_expired'):
                flags.append('auth_expired')
            if raw.get('user_banned'):
                flags.append('user_banned')
            if flags:
                self._append_log(f'风控标记: {", ".join(flags)}')

        self._on_quota()

    def _on_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, '导出 CSV', 'accounts.csv', 'CSV (*.csv)'
        )
        if path:
            export_csv(path)
            self._append_log(f'已导出: {path}')
            QMessageBox.information(self, '导出成功', f'已保存到 {path}')

    def _on_clear_accounts(self) -> None:
        reply = QMessageBox.question(
            self, '确认', '清空本地账号列表？（不影响服务端号池）',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            clear_accounts()
            self._refresh_table()
            self._append_log('本地账号列表已清空')

    def closeEvent(self, event) -> None:
        self._save_settings()
        self._poll_timer.stop()
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
