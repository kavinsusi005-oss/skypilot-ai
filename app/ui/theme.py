"""Windows 11 dark Fluent-inspired QSS theme for SKYPILOT AI."""

FLUENT_DARK_QSS = """
QMainWindow, QWidget {
    background-color: #13151a;
    color: #e8ecf2;
    font-family: "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}

QFrame#Sidebar {
    background-color: #101216;
    border-right: 1px solid #232730;
}

QFrame#RightPanel {
    background-color: #151820;
    border-left: 1px solid #232730;
}

QFrame#Card {
    background-color: #1a1e26;
    border: 1px solid #272c38;
    border-radius: 10px;
}

QFrame#HeaderBar {
    background-color: #161920;
    border-bottom: 1px solid #232730;
}

QFrame#ComposerBar {
    background-color: #1c212c;
    border: 1.5px solid #4f8cff;
    border-radius: 12px;
}

QLabel#BrandTitle {
    font-size: 16px;
    font-weight: 700;
    color: #ffffff;
    letter-spacing: 0.6px;
}

QLabel#BrandSub {
    font-size: 11px;
    color: #8b95a7;
}

QLabel#SectionTitle {
    font-size: 12px;
    font-weight: 600;
    color: #9aa4b6;
    letter-spacing: 0.4px;
}

QLabel#PageTitle {
    font-size: 18px;
    font-weight: 600;
    color: #f4f6fa;
}

QLabel#StatusPill {
    background-color: #1e293b;
    color: #93c5fd;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}

QPushButton {
    background-color: #232833;
    color: #e6ebf2;
    border: 1px solid #313847;
    border-radius: 8px;
    padding: 7px 13px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2b3140;
    border-color: #434d63;
}

QPushButton:pressed {
    background-color: #1e222c;
}

QPushButton:disabled {
    background-color: #191c23;
    color: #5b6475;
    border-color: #242933;
}

QPushButton#NavBtn {
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 9px 12px;
    text-align: left;
    color: #b7c0d0;
    font-size: 13px;
}

QPushButton#NavBtn:hover {
    background-color: #1b1f27;
    color: #ffffff;
}

QPushButton#NavBtn[active="true"] {
    background-color: #1f2b42;
    color: #60a5fa;
    font-weight: 600;
    border-left: 3px solid #4f8cff;
}

QPushButton#PrimaryBtn {
    background-color: #3b82f6;
    color: #ffffff;
    border: 1px solid #4f8cff;
    font-weight: 600;
}

QPushButton#PrimaryBtn:hover {
    background-color: #4f8cff;
}

QPushButton#StopBtn {
    background-color: #dc2626;
    color: #ffffff;
    border: 1px solid #ef4444;
    font-weight: 700;
    border-radius: 8px;
    padding: 9px 12px;
}

QPushButton#StopBtn:hover {
    background-color: #ef4444;
}

QPushButton#MicBtn {
    background-color: #232833;
    border: 1px solid #334155;
    border-radius: 20px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton#MicBtn[recording="true"] {
    background-color: #b91c1c;
    border-color: #f87171;
    color: #ffffff;
}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #12151b;
    color: #f1f5f9;
    border: 1px solid #2c3342;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: #3b82f6;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border-color: #4f8cff;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #2f3646;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #475269;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QTableWidget {
    background-color: #151820;
    alternate-background-color: #191d26;
    gridline-color: #252b37;
    border: 1px solid #272c38;
    border-radius: 8px;
}

QHeaderView::section {
    background-color: #1d222c;
    color: #cbd5e1;
    border: none;
    border-bottom: 1px solid #2e3545;
    padding: 6px 8px;
    font-weight: 600;
}

QTabWidget::pane {
    border: 1px solid #272c38;
    border-radius: 8px;
    background-color: #151820;
}

QTabBar::tab {
    background-color: #1a1e26;
    color: #9aa4b6;
    padding: 8px 16px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 4px;
}

QTabBar::tab:selected {
    background-color: #232a38;
    color: #60a5fa;
    font-weight: 600;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #414b60;
    background-color: #12151b;
}

QCheckBox::indicator:checked {
    background-color: #3b82f6;
    border-color: #4f8cff;
}

QFrame#UserBubble {
    background-color: #1e3a5f;
    border: 1px solid #2d5a91;
    border-radius: 12px;
}

QFrame#AssistantBubble {
    background-color: #1a1e26;
    border: 1px solid #2a303e;
    border-radius: 12px;
}

QFrame#SystemBubble {
    background-color: #171a21;
    border: 1px dashed #334155;
    border-radius: 10px;
}
"""
