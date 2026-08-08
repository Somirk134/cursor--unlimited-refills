"""启动闪屏 — Qt 闪屏。"""
from __future__ import annotations

from version import APP_NAME


class CircularProgressWidget:
    """环形进度指示器（工厂函数返回 QWidget 子类实例）。"""

    @staticmethod
    def create(parent=None, *, size: int = 96, line_width: int = 7):
        from PySide6.QtCore import Qt, QRectF
        from PySide6.QtGui import QColor, QFont, QPainter, QPen
        from PySide6.QtWidgets import QWidget

        class _Ring(QWidget):
            def __init__(self, parent_widget=None) -> None:
                super().__init__(parent_widget)
                self._value = 0
                self._line_width = line_width
                self.setFixedSize(size, size)

            def set_value(self, value: int) -> None:
                self._value = max(0, min(100, int(value)))
                self.update()

            def value(self) -> int:
                return self._value

            def paintEvent(self, _event) -> None:
                painter = QPainter(self)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                inset = self._line_width / 2 + 4
                rect = QRectF(inset, inset, self.width() - inset * 2, self.height() - inset * 2)

                track = QPen(QColor('#e2e8f0'), self._line_width)
                track.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(track)
                painter.drawArc(rect, 0, 360 * 16)

                if self._value > 0:
                    progress = QPen(QColor('#3b82f6'), self._line_width)
                    progress.setCapStyle(Qt.PenCapStyle.RoundCap)
                    painter.setPen(progress)
                    span = int(360 * 16 * self._value / 100)
                    painter.drawArc(rect, 90 * 16, -span)

                painter.setPen(QColor('#0f172a'))
                font = QFont()
                font.setPointSize(13)
                font.setBold(True)
                painter.setFont(font)
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f'{self._value}%')

        return _Ring(parent)


def create_qt_splash():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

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
            self.setFixedSize(360, 260)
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

            title = QLabel(APP_NAME)
            title.setObjectName('SplashTitle')
            title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            subtitle = QLabel('正在启动，请稍候…')
            subtitle.setObjectName('SplashSubtitle')
            subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            self._ring = CircularProgressWidget.create(card, size=88)
            self._ring.set_value(0)

            self._message = QLabel('初始化…')
            self._message.setObjectName('SplashMessage')
            self._message.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            lay.addWidget(title)
            lay.addWidget(subtitle)
            lay.addSpacing(4)
            ring_row = QWidget()
            ring_lay = QVBoxLayout(ring_row)
            ring_lay.setContentsMargins(0, 0, 0, 0)
            ring_lay.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            ring_lay.addWidget(self._ring)
            lay.addWidget(ring_row)
            lay.addWidget(self._message)
            outer.addWidget(card)

        def set_message(self, text: str) -> None:
            self._message.setText(str(text or ''))

        def set_progress(self, percent: int, message: str | None = None) -> None:
            self._ring.set_value(percent)
            if message is not None:
                self.set_message(message)

        def finish(self, main_window=None) -> None:
            if main_window is not None:
                main_window.raise_()
                main_window.activateWindow()
            self.close()

    return StartupSplash()


def create_startup_overlay(parent):
    """主窗口内全屏遮罩 — 初始化完成前拦截所有点击。"""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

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
                """
            )

            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
            outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

            card = QFrame()
            card.setObjectName('StartupOverlayCard')
            card.setFixedWidth(320)
            lay = QVBoxLayout(card)
            lay.setContentsMargins(28, 28, 28, 24)
            lay.setSpacing(14)

            title = QLabel('正在初始化')
            title.setObjectName('StartupOverlayTitle')
            title.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            self._ring = CircularProgressWidget.create(card, size=96)
            self._ring.set_value(0)
            ring_row = QWidget()
            ring_lay = QVBoxLayout(ring_row)
            ring_lay.setContentsMargins(0, 0, 0, 0)
            ring_lay.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            ring_lay.addWidget(self._ring)

            self._message = QLabel('请稍候…')
            self._message.setObjectName('StartupOverlayMessage')
            self._message.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            self._message.setWordWrap(True)

            lay.addWidget(title)
            lay.addWidget(ring_row)
            lay.addWidget(self._message)
            outer.addWidget(card)

        def set_message(self, text: str) -> None:
            self._message.setText(str(text or ''))

        def set_progress(self, percent: int, message: str | None = None) -> None:
            self._ring.set_value(percent)
            if message is not None:
                self.set_message(message)

    return StartupOverlay(parent)
