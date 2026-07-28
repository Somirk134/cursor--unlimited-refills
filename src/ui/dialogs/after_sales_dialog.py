# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'ui\\dialogs\\after_sales_dialog.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""售后群二维码弹窗：根据后台 `after_sales.*` 配置展示标题 + 二维码图片 + 提示文字。"""
from __future__ import annotations
from io import BytesIO
import urllib.request
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget
class _ImageLoader(QThread):
    """后台线程拉取远程图片，避免主线程卡顿。"""
    loaded = Signal(bytes)
    failed = Signal(str)
    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self._url = url
    def run(self):
        # irreducible cflow, using cdg fallback
        # ***<module>._ImageLoader.run: Failure: Compilation Error
        try:
            req = urllib.request.Request(self._url, headers={'User-Agent': 'WuxianAssistant'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                self.loaded.emit(resp.read())
        except Exception as e:
            self.failed.emit(str(e))
class AfterSalesDialog(QDialog):
    """售后群二维码弹窗。\n\n    展示标题 + 图片 + 提示文字 + 关闭按钮。\n    支持本地文件路径、`http(s)://...`、以及 `/uploads/...` 等绝对/相对 URL。\n    """
    def __init__(self, title: str, qr_url: str, tip: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title or '加入售后群')
        self.setModal(True)
        self.setMinimumWidth(360)
        self.setStyleSheet('background:#ffffff;')
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 22)
        root.setSpacing(14)
        title_lbl = QLabel(title or '加入售后群')
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet('font-size:18px;font-weight:700;color:#1f2937;')
        root.addWidget(title_lbl)
        self._img_lbl = QLabel('加载中...')
        self._img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_lbl.setMinimumSize(260, 260)
        self._img_lbl.setStyleSheet('border:1px solid #e5e7eb;border-radius:8px;background:#fafafa;color:#94a3b8;font-size:13px;')
        root.addWidget(self._img_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        if tip:
            tip_lbl = QLabel(tip)
            tip_lbl.setWordWrap(True)
            tip_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tip_lbl.setStyleSheet('color:#475569;font-size:13px;line-height:1.6;')
            root.addWidget(tip_lbl)
        close_btn = QPushButton('关闭')
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet('QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #4f46e5,stop:1 #6366f1);color:#fff;border:none;border-radius:10px;padding:9px 26px;font-size:13px;font-weight:700;}QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #4338ca,stop:1 #4f46e5);}')
        close_btn.clicked.connect(self.accept)
        btn_wrap = QWidget()
        btn_layout = QVBoxLayout(btn_wrap)
        btn_layout.setContentsMargins(0, 6, 0, 0)
        btn_layout.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        root.addWidget(btn_wrap)
        self._loader = None
        self._load_image(qr_url)
    def _load_image(self, url: str):
        if url.lower().startswith(('http://', 'https://')):
            self._loader = _ImageLoader(url, self)
            self._loader.loaded.connect(self._on_image_loaded)
            self._loader.failed.connect(self._on_image_failed)
            self._loader.start()
        else:
            pm = QPixmap(url)
            if pm.isNull():
                self._img_lbl.setText('图片加载失败')
            else:
                self._set_pixmap(pm)
    def _on_image_loaded(self, data: bytes):
        pm = QPixmap()
        if not pm.loadFromData(data):
            self._img_lbl.setText('图片解析失败')
            return None
        else:
            self._set_pixmap(pm)
    def _on_image_failed(self, err: str):
        self._img_lbl.setText(f'图片加载失败\n{err}')
    def _set_pixmap(self, pm: QPixmap):
        max_side = 320
        if pm.width() > max_side or pm.height() > max_side:
            pm = pm.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._img_lbl.setPixmap(pm)
        self._img_lbl.setText('')
        self._img_lbl.setFixedSize(pm.width() + 20, pm.height() + 20)
    @staticmethod
    def show_qr(title: str, qr_url: str, tip: str, parent=None):
        dlg = AfterSalesDialog(title=title, qr_url=qr_url, tip=tip, parent=parent)
        dlg.exec()