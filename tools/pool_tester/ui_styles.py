"""号池测试工具 — 现代侧边栏布局主题"""

APP_STYLESHEET = """
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 14px;
}

QMainWindow, QWidget#AppRoot {
    background: #f1f5f9;
    color: #0f172a;
}

QFrame#Sidebar {
    background: #0f172a;
    border: none;
    min-width: 220px;
    max-width: 220px;
}

QFrame#ContentArea {
    background: #f1f5f9;
    border: none;
}

QLabel#SidebarTitle {
    color: #f8fafc;
    font-size: 15px;
    font-weight: 700;
    padding: 4px 0;
}

QLabel#SidebarSub {
    color: #94a3b8;
    font-size: 12px;
}

QListWidget#NavList {
    background: transparent;
    border: none;
    outline: none;
    padding: 4px 8px;
}

QListWidget#NavList::item {
    color: #cbd5e1;
    padding: 11px 14px;
    border-radius: 8px;
    margin: 2px 0;
    font-weight: 600;
}

QListWidget#NavList::item:selected {
    background: #2563eb;
    color: #ffffff;
}

QListWidget#NavList::item:hover:!selected {
    background: #1e293b;
    color: #f1f5f9;
}

QFrame#SidebarStatus {
    background: #1e293b;
    border-radius: 10px;
    margin: 8px 12px 12px 12px;
}

QLabel#SidebarStatLabel {
    color: #94a3b8;
    font-size: 11px;
    font-weight: 600;
}

QLabel#SidebarStatValue {
    color: #e2e8f0;
    font-size: 11px;
    font-weight: 600;
}

QLabel#SidebarStatValueLong {
    color: #e2e8f0;
    font-size: 10px;
    font-weight: 500;
}

QLabel#PageTitle {
    color: #0f172a;
    font-size: 22px;
    font-weight: 700;
}

QLabel#PageDesc {
    color: #64748b;
    font-size: 13px;
    margin-bottom: 4px;
}

QLabel#FieldLabel {
    color: #334155;
    font-size: 13px;
    font-weight: 600;
}

QLabel#KvKey {
    color: #64748b;
    font-size: 13px;
    font-weight: 600;
    min-width: 72px;
}

QLabel#KvValue {
    color: #0f172a;
    font-size: 13px;
    font-weight: 500;
}

QLabel#KvValueMono {
    color: #0f172a;
    font-size: 13px;
    font-weight: 500;
    font-family: Consolas, "Courier New", monospace;
}

QLabel#AuthExpireValue {
    color: #1d4ed8;
    font-size: 14px;
    font-weight: 700;
    background: transparent;
}

QFrame#AuthExpireBanner {
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    border-radius: 8px;
    margin-bottom: 4px;
}

QFrame#AuthInfoRow {
    background: transparent;
    border: none;
}

QFrame#StatusCard QLabel {
    background: transparent;
}

QLabel#HintLabel {
    color: #64748b;
    font-size: 13px;
}

QLabel#AuthSectionTitle {
    color: #0f172a;
    font-size: 15px;
    font-weight: 700;
}

QFrame#AuthDivider {
    background: #e2e8f0;
    border: none;
    max-height: 1px;
}

QFrame#AuthStatTile {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
}

QFrame#AuthStatTileHighlight {
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    border-radius: 10px;
}

QLabel#AuthStatKey {
    color: #64748b;
    font-size: 12px;
    font-weight: 600;
}

QLabel#AuthStatValue {
    color: #0f172a;
    font-size: 15px;
    font-weight: 700;
}

QFrame#AuthStatTileHighlight QLabel#AuthStatValue {
    color: #1d4ed8;
    font-size: 16px;
}

QLabel#AuthStatValueMono {
    color: #0f172a;
    font-size: 13px;
    font-weight: 600;
    font-family: Consolas, "Courier New", monospace;
}

QLabel#QuotaLabel {
    color: #2563eb;
    font-size: 14px;
    font-weight: 700;
}

QFrame#Panel {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
}

QFrame#StatusCard {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
}

QLineEdit, QSpinBox {
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 0 12px;
    color: #0f172a;
    font-size: 14px;
    min-height: 36px;
    max-height: 36px;
    selection-background-color: #bfdbfe;
}

QLineEdit:focus, QSpinBox:focus {
    border: 2px solid #2563eb;
    padding: 0 11px;
}

QLineEdit:read-only {
    background: #f8fafc;
    color: #475569;
}

QTextEdit {
    background: #0f172a;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 12px;
    font-family: Consolas, "Courier New", monospace;
    font-size: 13px;
}

QPushButton {
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 9px 16px;
    color: #0f172a;
    font-weight: 600;
    min-height: 36px;
}

QPushButton:hover {
    background: #f8fafc;
    border-color: #94a3b8;
}

QPushButton:disabled {
    color: #94a3b8;
    background: #f1f5f9;
}

QPushButton#PrimaryBtn {
    background: #2563eb;
    color: #ffffff;
    border: none;
    padding: 10px 18px;
}

QPushButton#PrimaryBtn:hover {
    background: #1d4ed8;
}

QPushButton#DangerBtn {
    color: #dc2626;
    border-color: #fca5a5;
}

QPushButton#DangerBtn:hover {
    background: #fef2f2;
}

QPushButton#TableBtn {
    background: #2563eb;
    color: #ffffff;
    border: none;
    padding: 0;
    font-size: 12px;
    font-weight: 600;
    min-height: 0;
    min-width: 0;
    border-radius: 6px;
}

QPushButton#TableBtn:hover {
    background: #1d4ed8;
}

QPushButton#TableBtnDetail {
    background: #ffffff;
    color: #2563eb;
    border: 1px solid #93c5fd;
    padding: 0;
    font-size: 12px;
    font-weight: 600;
    min-height: 0;
    min-width: 0;
    border-radius: 6px;
}

QPushButton#TableBtnDetail:hover {
    background: #eff6ff;
    border-color: #2563eb;
}

QPushButton#TableBtnSecondary {
    background: #ffffff;
    color: #334155;
    border: 1px solid #cbd5e1;
    padding: 0;
    font-size: 12px;
    font-weight: 600;
    min-height: 0;
    min-width: 0;
    border-radius: 6px;
}

QPushButton#TableBtnSecondary:hover {
    background: #f8fafc;
}

QPushButton#DangerTableBtn {
    background: #ffffff;
    color: #dc2626;
    border: 1px solid #fca5a5;
    padding: 0;
    font-size: 12px;
    font-weight: 600;
    min-height: 0;
    min-width: 0;
    border-radius: 6px;
}

QPushButton#DangerTableBtn:hover {
    background: #fef2f2;
}

QLabel#StatusBadgeAvailable {
    background: #dcfce7;
    color: #166534;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 700;
}

QLabel#StatusBadgeUsed {
    background: #e2e8f0;
    color: #475569;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 700;
}

QLabel#StatusBadgeExpired {
    background: #fef3c7;
    color: #92400e;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 700;
}

QLabel#StatusBadgeError {
    background: #fee2e2;
    color: #b91c1c;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 700;
}

QLabel#StatusBadgeDefault {
    background: #f1f5f9;
    color: #64748b;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 700;
}

QDialog#AccountDetailDialog {
    background: #f8fafc;
}

QLabel#DetailTitle {
    color: #0f172a;
    font-size: 17px;
    font-weight: 700;
}

QFrame#DetailPanel {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
}

QLabel#DetailKey {
    color: #64748b;
    font-size: 13px;
    font-weight: 600;
    min-width: 96px;
}

QLabel#DetailValue {
    color: #0f172a;
    font-size: 13px;
    font-weight: 500;
    font-family: Consolas, "Courier New", monospace;
}

QPushButton#DetailCopyBtn {
    background: #f8fafc;
    color: #334155;
    border: 1px solid #cbd5e1;
    padding: 0;
    font-size: 11px;
    font-weight: 600;
    min-height: 0;
    min-width: 0;
    border-radius: 6px;
}

QPushButton#DetailCopyBtn:hover {
    background: #ffffff;
}

QTextEdit#DetailRawView {
    background: #f8fafc;
    color: #334155;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 10px;
    font-family: Consolas, "Courier New", monospace;
    font-size: 12px;
}

QTableWidget#AccountTable {
    border: none;
    border-radius: 10px;
}

QTableWidget#AccountTable::item {
    padding: 8px 10px;
}

QCheckBox {
    spacing: 8px;
    color: #334155;
}

QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 4px;
    border: 1px solid #cbd5e1;
    background: #ffffff;
}

QCheckBox::indicator:checked {
    background: #2563eb;
    border-color: #2563eb;
}

QProgressBar {
    border: none;
    background: #e2e8f0;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
}

QProgressBar::chunk {
    background: #2563eb;
    border-radius: 3px;
}

QTableWidget {
    background: #ffffff;
    color: #0f172a;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    gridline-color: #f1f5f9;
    alternate-background-color: #f8fafc;
    selection-background-color: #dbeafe;
    selection-color: #0f172a;
}

QTableWidget::item {
    padding: 10px 8px;
}

QTableWidget QWidget {
    background: transparent;
}

QHeaderView::section {
    background: #f8fafc;
    color: #475569;
    font-weight: 700;
    font-size: 13px;
    border: none;
    border-bottom: 1px solid #e2e8f0;
    padding: 12px 8px;
}

QLabel#InfoBanner {
    background: #eff6ff;
    color: #1e40af;
    border: 1px solid #bfdbfe;
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
}

QLabel#WarnBanner {
    background: #fffbeb;
    color: #92400e;
    border: 1px solid #fde68a;
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}
"""
