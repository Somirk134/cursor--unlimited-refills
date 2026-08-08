"""启动闪屏 — Qt 闪屏。"""
from __future__ import annotations


def create_qt_splash():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout, QWidget

    class StartupSplash(QWidget):
        """Qt 闪屏 — PySide6 就绪后接管。"""

        def __init__(self) -> None:
            super().__init__()
            self.setObjectName('StartupSplash')
            self.setWindowFlags(
                Qt.WindowType.SplashScreen
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
            )
            self.setFixedSize(360, 200)
            self.setStyleSheet(
                """
                QWidget#StartupSplash { background: #eef2f6; }
                QLabel#SplashTitle { color: #0f172a; font-size: 20px; font-weight: 850; }
                QLabel#SplashSubtitle { color: #64748b; font-size: 12px; font-weight: 600; }
                QLabel#SplashMessage { color: #475569; font-size: 12px; font-weight: 700; }
                QFrame#SplashCard {
                    background: #ffffff;
                    border: 1px solid #dbe3ee;
                    border-radius: 12px;
                }
                QProgressBar#SplashProgress {
                    border: none;
                    border-radius: 4px;
                    background: #e2e8f0;
                    min-height: 6px;
                    max-height: 6px;
                }
                QProgressBar#SplashProgress::chunk {
                    background: #3b82f6;
                    border-radius: 4px;
                }
                """
            )

            outer = QVBoxLayout(self)
            outer.setContentsMargins(24, 22, 24, 22)
            outer.setSpacing(12)

            card = QFrame()
            card.setObjectName('SplashCard')
            lay = QVBoxLayout(card)
            lay.setContentsMargins(22, 20, 22, 20)
            lay.setSpacing(10)

            title = QLabel('号池测试工具')
            title.setObjectName('SplashTitle')
            title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            subtitle = QLabel('正在启动，请稍候…')
            subtitle.setObjectName('SplashSubtitle')
            subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            self._message = QLabel('初始化…')
            self._message.setObjectName('SplashMessage')
            self._message.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            self._progress = QProgressBar()
            self._progress.setObjectName('SplashProgress')
            self._progress.setRange(0, 0)
            self._progress.setTextVisible(False)
            self._progress.setFixedHeight(6)

            lay.addWidget(title)
            lay.addWidget(subtitle)
            lay.addSpacing(6)
            lay.addWidget(self._progress)
            lay.addWidget(self._message)
            outer.addWidget(card)

        def set_message(self, text: str) -> None:
            self._message.setText(str(text or ''))

        def finish(self, main_window=None) -> None:
            if main_window is not None:
                main_window.raise_()
                main_window.activateWindow()
            self.close()

    return StartupSplash()


def create_startup_overlay(parent):
    """主窗口内全屏遮罩 — 初始化完成前拦截所有点击。"""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout, QWidget

    class StartupOverlay(QWidget):
        def __init__(self, parent_widget=None) -> None:
            super().__init__(parent_widget)
            self.setObjectName('StartupOverlay')
            self.setStyleSheet(
                """
                QWidget#StartupOverlay { background: rgba(15, 23, 42, 0.42); }
                QFrame#StartupOverlayCard {
                    background: #ffffff;
                    border: 1px solid #dbe3ee;
                    border-radius: 12px;
                }
                QLabel#StartupOverlayTitle {
                    color: #0f172a;
                    font-size: 17px;
                    font-weight: 850;
                }
                QLabel#StartupOverlayMessage {
                    color: #475569;
                    font-size: 12px;
                    font-weight: 700;
                }
                QProgressBar#StartupOverlayProgress {
                    border: none;
                    border-radius: 4px;
                    background: #e2e8f0;
                    min-height: 6px;
                    max-height: 6px;
                }
                QProgressBar#StartupOverlayProgress::chunk {
                    background: #3b82f6;
                    border-radius: 4px;
                }
                """
            )

            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
            outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

            card = QFrame()
            card.setObjectName('StartupOverlayCard')
            card.setFixedWidth(340)
            lay = QVBoxLayout(card)
            lay.setContentsMargins(28, 24, 28, 24)
            lay.setSpacing(12)

            title = QLabel('正在初始化')
            title.setObjectName('StartupOverlayTitle')
            title.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            self._progress = QProgressBar()
            self._progress.setObjectName('StartupOverlayProgress')
            self._progress.setRange(0, 0)
            self._progress.setTextVisible(False)
            self._progress.setFixedHeight(6)

            self._message = QLabel('请稍候…')
            self._message.setObjectName('StartupOverlayMessage')
            self._message.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            self._message.setWordWrap(True)

            lay.addWidget(title)
            lay.addWidget(self._progress)
            lay.addWidget(self._message)
            outer.addWidget(card)

        def set_message(self, text: str) -> None:
            self._message.setText(str(text or ''))

    return StartupOverlay(parent)
