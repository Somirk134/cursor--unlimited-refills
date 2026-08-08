"""Cursor 号池助手界面样式表。"""

APP_STYLESHEET = """
* {
    outline: none;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
}

QMainWindow, QWidget#AppRoot {
    background: #eef2f6;
    color: #172033;
}

QWidget#ContentArea {
    background: #eef2f6;
}

QFrame#Sidebar {
    background: #101827;
    border: none;
    border-right: 1px solid #202a3b;
}

QLabel#SidebarTitle {
    color: #f8fafc;
    font-size: 18px;
    font-weight: 800;
}

QLabel#SidebarSub {
    color: #93a4ba;
    font-size: 12px;
}

QListWidget#NavList {
    background: transparent;
    border: none;
    padding: 4px 10px;
    color: #cbd5e1;
    font-size: 14px;
}

QListWidget#NavList::item {
    min-height: 42px;
    padding: 0 16px;
    margin: 3px 0;
    border-radius: 8px;
}

QListWidget#NavList::item:hover {
    background: #1d283a;
    color: #ffffff;
}

QListWidget#NavList::item:selected {
    background: #2563eb;
    color: #ffffff;
}

QFrame#SidebarStatus {
    background: #1a2435;
    border: 1px solid #25334a;
    border-radius: 8px;
}

QLabel#SidebarStatLabel {
    color: #91a2ba;
    font-size: 11px;
    font-weight: 700;
}

QLabel#SidebarStatValue, QLabel#SidebarStatValueLong {
    color: #f8fafc;
    font-size: 12px;
    font-weight: 700;
}

QLabel#SidebarStatValueLong {
    font-size: 11px;
}

QLabel#PageTitle {
    color: #111827;
    font-size: 25px;
    font-weight: 850;
}

QLabel#PageDesc {
    color: #667085;
    font-size: 13px;
}

QFrame#Panel {
    background: #ffffff;
    border: 1px solid #dbe3ee;
    border-radius: 8px;
}

QLabel#AuthSectionTitle {
    color: #111827;
    font-size: 16px;
    font-weight: 800;
}

QLabel#FieldLabel, QLabel#KvKey, QLabel#DetailKey {
    color: #64748b;
    font-size: 12px;
    font-weight: 750;
}

QLabel#KvValue, QLabel#KvValueMono, QLabel#DisplayValue,
QLabel#DetailValue, QLabel#AuthExpireValue {
    color: #172033;
    font-size: 13px;
    font-weight: 650;
}

QLabel#KvValueMono, QLabel#DetailValue, QLabel#AuthExpireValue {
    font-family: Consolas, "Cascadia Mono", monospace;
}

QFrame#StatusCard {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}

QLabel#StatusBadgeAvailable {
    background: #dcfce7;
    color: #166534;
    border: 1px solid #bbf7d0;
    border-radius: 14px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#StatusBadgeUsed {
    background: #fef3c7;
    color: #92400e;
    border: 1px solid #fde68a;
    border-radius: 14px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#StatusBadgeExpired, QLabel#StatusBadgeDefault {
    background: #f1f5f9;
    color: #64748b;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#StatusBadgeProbeOk {
    background: #dcfce7;
    color: #166534;
    border: 1px solid #bbf7d0;
    border-radius: 14px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#StatusBadgeProbeWarn {
    background: #ffedd5;
    color: #c2410c;
    border: 1px solid #fed7aa;
    border-radius: 14px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#StatusBadgeProbeBad {
    background: #fee2e2;
    color: #b91c1c;
    border: 1px solid #fecaca;
    border-radius: 14px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#StatusBadgeProbeMuted {
    background: #f1f5f9;
    color: #64748b;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#QuotaLabel {
    color: #0f766e;
    font-size: 13px;
    font-weight: 800;
}

QLabel#HintLabel {
    color: #667085;
    font-size: 12px;
}

QLabel#InfoBanner {
    background: #eff6ff;
    color: #1e3a8a;
    border: 1px solid #bfdbfe;
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
}

QLabel#SuccessBanner {
    background: #ecfdf5;
    color: #065f46;
    border: 1px solid #a7f3d0;
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
    font-weight: 650;
}

QLabel#ErrorBanner {
    background: #fff1f2;
    color: #9f1239;
    border: 1px solid #fecdd3;
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
    font-weight: 650;
}

QLabel#ProgressBanner {
    background: #f8fafc;
    color: #475569;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
}

QMessageBox {
    background: #ffffff;
}

QMessageBox QLabel {
    color: #172033;
    font-size: 13px;
    min-width: 280px;
}

QMessageBox QPushButton {
    min-width: 72px;
}

QFrame#AuthDivider {
    background: #e5e7eb;
    border: none;
}

QFrame#IntervalConfigCard {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}

QFrame#PoolLogPanel {
    margin-top: 4px;
}

QLabel#IntervalConfigTitle {
    color: #334155;
    font-size: 12px;
    font-weight: 800;
}

QSpinBox, QSpinBox#IntervalSpinBox {
    background: #ffffff;
    border: 1px solid #cfd8e3;
    border-radius: 7px;
    padding: 0 10px;
    min-height: 38px;
    min-width: 120px;
    color: #172033;
    font-size: 13px;
}

QSpinBox:hover, QSpinBox#IntervalSpinBox:hover {
    border-color: #aab7c8;
}

QSpinBox:focus, QSpinBox#IntervalSpinBox:focus {
    border: 1px solid #2563eb;
    background: #fbfdff;
}

QSpinBox::up-button, QSpinBox::down-button,
QSpinBox#IntervalSpinBox::up-button, QSpinBox#IntervalSpinBox::down-button {
    width: 20px;
    border: none;
    background: transparent;
}

QLineEdit {
    background: #ffffff;
    border: 1px solid #cfd8e3;
    border-radius: 7px;
    padding: 0 12px;
    min-height: 38px;
    color: #172033;
    font-size: 13px;
    selection-background-color: #bfdbfe;
}

QLineEdit:hover {
    border-color: #aab7c8;
}

QLineEdit:focus {
    border: 1px solid #2563eb;
    background: #fbfdff;
}

QPushButton {
    background: #ffffff;
    color: #243044;
    border: 1px solid #cfd8e3;
    border-radius: 7px;
    padding: 8px 14px;
    min-height: 34px;
    font-size: 13px;
    font-weight: 750;
}

QPushButton:hover {
    background: #f8fafc;
    border-color: #aab7c8;
}

QPushButton:pressed {
    background: #edf2f7;
}

QPushButton:disabled {
    color: #94a3b8;
    background: #f1f5f9;
    border-color: #dbe3ee;
}

QPushButton#PrimaryBtn {
    background: #2563eb;
    color: #ffffff;
    border: 1px solid #2563eb;
}

QPushButton#PrimaryBtn:hover {
    background: #1d4ed8;
    border-color: #1d4ed8;
}

QPushButton#DangerBtn, QPushButton#DangerTableBtn, QPushButton#AccountsDangerBtn {
    background: #fff1f2;
    color: #be123c;
    border-color: #fecdd3;
}

QPushButton#DangerBtn:hover, QPushButton#DangerTableBtn:hover, QPushButton#AccountsDangerBtn:hover {
    background: #ffe4e6;
}

QPushButton#TableBtn, QPushButton#TableBtnDetail, QPushButton#TableBtnSecondary, QPushButton#TableBtnWarn, QPushButton#DangerTableBtn {
    min-height: 24px;
    min-width: 0px;
    padding: 0 6px;
    font-size: 12px;
    font-weight: 750;
    border-radius: 6px;
}

QPushButton#AccountsHeaderBtn, QPushButton#AccountsDangerBtn {
    min-height: 38px;
    min-width: 0px;
    padding: 0 14px;
    font-size: 13px;
    font-weight: 800;
    border-radius: 8px;
}

QPushButton#TableBtn {
    background: #2563eb;
    border-color: #2563eb;
    color: #ffffff;
}

QPushButton#TableBtnDetail, QPushButton#TableBtnSecondary {
    background: #f8fafc;
}

QPushButton#TableBtnWarn {
    background: #fffbeb;
    color: #92400e;
    border-color: #fde68a;
}

QPushButton#TableBtnWarn:hover {
    background: #fef3c7;
    border-color: #fcd34d;
}

QPushButton#DetailCopyBtn {
    min-height: 26px;
    padding: 3px 10px;
    font-size: 12px;
}

QCheckBox {
    color: #344054;
    font-size: 13px;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #aab7c8;
    border-radius: 4px;
    background: #ffffff;
}

QCheckBox::indicator:checked {
    background: #2563eb;
    border-color: #2563eb;
}

QProgressBar {
    border: 1px solid #dbe3ee;
    border-radius: 6px;
    background: #f1f5f9;
    color: #475569;
    text-align: center;
    min-height: 16px;
}

QProgressBar::chunk {
    background: #2563eb;
    border-radius: 5px;
}

QTextEdit, QTextEdit#DetailRawView {
    background: #0f172a;
    color: #dbeafe;
    border: 1px solid #1e293b;
    border-radius: 8px;
    padding: 10px;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 12px;
}

QTextEdit#PoolLogView {
    background: #0f172a;
    color: #cbd5e1;
    border: 1px solid #1e293b;
    border-radius: 8px;
    padding: 10px 12px;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 12px;
}

QFrame#Panel QFrame#IntervalConfigCard QLabel#HintLabel {
    font-size: 11px;
    line-height: 1.35;
}

QTableWidget {
    background: #ffffff;
    color: #172033;
    selection-background-color: #dbeafe;
    selection-color: #172033;
    outline: none;
}

QTableWidget#AccountTable {
    background: #ffffff;
    border: 1px solid #dbe3ee;
    border-radius: 8px;
    gridline-color: #edf2f7;
    color: #172033;
    font-size: 13px;
    selection-background-color: #dbeafe;
    selection-color: #172033;
}

QTableWidget::item {
    color: #172033;
    padding: 10px 14px;
    border-bottom: 1px solid #edf2f7;
}

QTableWidget::item:selected,
QTableWidget::item:selected:active,
QTableWidget::item:selected:!active {
    background-color: #dbeafe;
    color: #172033;
}

QTableWidget::item:hover {
    background-color: #f8fafc;
    color: #172033;
}

QTableWidget#AccountTable::item {
    padding: 9px 12px;
    border-bottom: 1px solid #edf2f7;
    color: #172033;
}

QTableWidget#AccountTable::item:selected,
QTableWidget#AccountTable::item:selected:active,
QTableWidget#AccountTable::item:selected:!active {
    background-color: #dbeafe;
    color: #172033;
}

QTableWidget#AccountTable::item:hover {
    background-color: #f8fafc;
    color: #172033;
}

QTableWidget#AccountTable QWidget#TableStatusCell {
    background: transparent;
}

QTableWidget#AccountTable QWidget#TableUsageCell {
    background: transparent;
}

QTableWidget#AccountTable QWidget#TableActionCell {
    background: transparent;
}

QLabel#AccountUsagePlaceholder {
    color: #94a3b8;
    font-size: 13px;
    font-weight: 700;
}

QTableWidget QWidget {
    background: transparent;
}

QHeaderView::section {
    background: #f8fafc;
    color: #64748b;
    border: none;
    border-bottom: 1px solid #dbe3ee;
    padding: 10px 12px;
    font-size: 12px;
    font-weight: 800;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    width: 8px;
    background: transparent;
}

QScrollBar::handle:vertical {
    background: #cbd5e1;
    border-radius: 4px;
    min-height: 40px;
}

QDialog#AccountDetailDialog {
    background: #eef2f6;
}

QDialog#AccountStatsDialog {
    background: #eef2f6;
}

QLabel#StatsDialogTitle {
    color: #111827;
    font-size: 20px;
    font-weight: 850;
}

QLabel#StatsDialogSubtitle {
    color: #64748b;
    font-size: 12px;
    font-weight: 600;
}

QLabel#StatsSectionTitle {
    color: #334155;
    font-size: 13px;
    font-weight: 800;
}

QFrame#StatsMetricCard {
    background: #ffffff;
    border: 1px solid #dbe3ee;
    border-radius: 10px;
}

QLabel#StatsMetricValue {
    color: #0f172a;
    font-size: 24px;
    font-weight: 850;
}

QLabel#StatsMetricValueWarn {
    color: #c2410c;
    font-size: 24px;
    font-weight: 850;
}

QLabel#StatsMetricValueOk {
    color: #166534;
    font-size: 24px;
    font-weight: 850;
}

QLabel#StatsMetricValueMuted {
    color: #64748b;
    font-size: 24px;
    font-weight: 850;
}

QLabel#StatsMetricLabel {
    color: #64748b;
    font-size: 12px;
    font-weight: 700;
}

QLabel#StatsMetricHint {
    color: #94a3b8;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#AccountStatsChip {
    background: #f8fafc;
    border: 1px solid #dbe3ee;
    border-radius: 8px;
    color: #334155;
    font-size: 12px;
    font-weight: 800;
    padding: 0 14px;
    text-align: center;
}

QPushButton#AccountStatsChip:hover {
    background: #eff6ff;
    border-color: #93c5fd;
    color: #1d4ed8;
}

QPushButton#AccountStatsChip:disabled {
    background: #f8fafc;
    border-color: #e2e8f0;
    color: #94a3b8;
}

QWidget#AccountStatsChip:hover {
    background: #eff6ff;
    border: 1px solid #93c5fd;
}

QFrame#StatsChartPanel {
    background: #ffffff;
    border: 1px solid #dbe3ee;
    border-radius: 10px;
}

QLabel#StatsChartCaption {
    color: #64748b;
    font-size: 12px;
    font-weight: 700;
}

QDialog#SwitchDoneDialog {
    background: #ffffff;
}

QLabel#SwitchDoneTitle {
    color: #111827;
    font-size: 18px;
    font-weight: 850;
}

QLabel#SwitchDoneSubtitle {
    color: #475569;
    font-size: 13px;
    font-weight: 600;
}

QFrame#SwitchDoneEmailCard {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}

QLabel#SwitchDoneEmailLabel {
    color: #64748b;
    font-size: 11px;
    font-weight: 700;
}

QLabel#SwitchDoneEmailValue {
    color: #0f172a;
    font-size: 14px;
    font-weight: 800;
}

QLabel#SwitchDoneNote {
    color: #b45309;
    background: #fffbeb;
    border: 1px solid #fde68a;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 700;
}

QDialog#SwitchConfirmDialog {
    background: #ffffff;
}

QLabel#SwitchConfirmTitle {
    color: #111827;
    font-size: 18px;
    font-weight: 850;
}

QLabel#SwitchConfirmDesc {
    color: #475569;
    font-size: 13px;
    font-weight: 600;
}

QFrame#SwitchConfirmModeCard {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}

QLabel#SwitchConfirmModeKey {
    color: #64748b;
    font-size: 12px;
    font-weight: 700;
}

QLabel#SwitchConfirmModeValueFull {
    color: #9a3412;
    background: #ffedd5;
    border: 1px solid #fdba74;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 800;
}

QLabel#SwitchConfirmModeValueSeamless {
    color: #166534;
    background: #dcfce7;
    border: 1px solid #86efac;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 800;
}

QFrame#SwitchConfirmTipsPanel {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}

QLabel#SwitchConfirmBullet {
    color: #94a3b8;
    font-size: 14px;
    font-weight: 800;
}

QLabel#SwitchConfirmTip {
    color: #475569;
    font-size: 12px;
    font-weight: 600;
}

QLabel#SwitchConfirmNote {
    color: #b45309;
    background: #fffbeb;
    border: 1px solid #fde68a;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 700;
}

QPushButton#SwitchConfirmCancelBtn {
    background: #ffffff;
    color: #475569;
    border: 1px solid #cfd8e3;
    border-radius: 7px;
    font-size: 13px;
    font-weight: 750;
    padding: 0 14px;
}

QPushButton#SwitchConfirmCancelBtn:hover {
    background: #f8fafc;
    border-color: #aab7c8;
}

QDialog#AppDialog {
    background: #ffffff;
}

QLabel#AppDialogTitle {
    color: #111827;
    font-size: 18px;
    font-weight: 850;
}

QLabel#AppDialogMessage {
    color: #475569;
    font-size: 13px;
    font-weight: 600;
}

QFrame#AppDialogTipsPanel {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}

QLabel#AppDialogBullet {
    color: #94a3b8;
    font-size: 14px;
    font-weight: 800;
}

QLabel#AppDialogTip {
    color: #475569;
    font-size: 12px;
    font-weight: 600;
}

QLabel#AppDialogNote {
    color: #b45309;
    background: #fffbeb;
    border: 1px solid #fde68a;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 700;
}

QLabel#AppDialogNoteError {
    color: #b91c1c;
    background: #fef2f2;
    border: 1px solid #fecaca;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 700;
}

QLabel#DetailTitle {
    color: #111827;
    font-size: 20px;
    font-weight: 850;
}

QFrame#DetailPanel {
    background: #ffffff;
    border: 1px solid #dbe3ee;
    border-radius: 8px;
}
"""
