"""Mark-XXXIX-OR / J.A.R.V.I.S. inspired dark cyan HUD QSS theme for SKYPILOT AI."""

FLUENT_DARK_QSS = """
QMainWindow, QWidget {
    background-color: #00060a;
    color: #d8f8ff;
    font-family: "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}

QFrame#Sidebar {
    background-color: #010d14;
    border-right: 1px solid #0d3347;
}

QFrame#RightPanel {
    background-color: #010d14;
    border-left: 1px solid #0d3347;
}

QFrame#Card {
    background-color: #01131e;
    border: 1px solid #0f4060;
    border-radius: 8px;
}

QFrame#HeaderBar {
    background-color: #010c12;
    border-bottom: 1px solid #1a5c7a;
}

QFrame#ComposerBar {
    background-color: #01131e;
    border: 1.5px solid #00d4ff;
    border-radius: 10px;
}

QLabel#BrandTitle {
    font-family: "Consolas", "Courier New", monospace;
    font-size: 15px;
    font-weight: 700;
    color: #00d4ff;
    letter-spacing: 1px;
}

QLabel#BrandSub {
    font-family: "Consolas", "Courier New", monospace;
    font-size: 9px;
    color: #4a9aaa;
    letter-spacing: 0.6px;
}

QLabel#SectionTitle {
    font-family: "Consolas", "Courier New", monospace;
    font-size: 10px;
    font-weight: 700;
    color: #00d4ff;
    letter-spacing: 0.8px;
}

QLabel#PageTitle {
    font-family: "Consolas", "Courier New", monospace;
    font-size: 16px;
    font-weight: 700;
    color: #00d4ff;
}

QLabel#StatusPill {
    background-color: #011c2b;
    color: #8ffcff;
    border: 1px solid #1a5c7a;
    border-radius: 9px;
    padding: 3px 10px;
    font-family: "Consolas", monospace;
    font-size: 10px;
    font-weight: 600;
}

QPushButton {
    background-color: #021a28;
    color: #8ffcff;
    border: 1px solid #144d69;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #052a3f;
    border-color: #00d4ff;
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #01131e;
}

QPushButton:disabled {
    background-color: #010e16;
    color: #355e6e;
    border-color: #0d2a3a;
}

QPushButton#NavBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 10px;
    text-align: left;
    color: #7cc4d4;
    font-size: 12px;
}

QPushButton#NavBtn:hover {
    background-color: #021c2a;
    color: #d8f8ff;
    border-color: #0f4060;
}

QPushButton#NavBtn[active="true"] {
    background-color: #03263a;
    color: #00d4ff;
    font-weight: 700;
    border-left: 3px solid #00d4ff;
    border-color: #145475;
}

QPushButton#PrimaryBtn {
    background-color: #008eb3;
    color: #ffffff;
    border: 1px solid #00d4ff;
    font-weight: 700;
}

QPushButton#PrimaryBtn:hover {
    background-color: #00b4e0;
}

QPushButton#StopBtn {
    background-color: #3d0c16;
    color: #ff6680;
    border: 1px solid #ff3355;
    font-family: "Consolas", monospace;
    font-weight: 700;
    font-size: 11px;
    border-radius: 6px;
    padding: 8px 10px;
}

QPushButton#StopBtn:hover {
    background-color: #ff3355;
    color: #ffffff;
}

QPushButton#MicBtn {
    background-color: #021a28;
    border: 1px solid #1a5c7a;
    border-radius: 18px;
    padding: 6px 12px;
    font-weight: 600;
}

QPushButton#MicBtn[recording="true"] {
    background-color: #7a1126;
    border-color: #ff3355;
    color: #ffffff;
}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #000d14;
    color: #d8f8ff;
    border: 1px solid #144d69;
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: #008eb3;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border-color: #00d4ff;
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
    width: 7px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #144d69;
    border-radius: 3px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #00d4ff;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QTableWidget {
    background-color: #010d14;
    alternate-background-color: #02141f;
    gridline-color: #0d3347;
    border: 1px solid #0f4060;
    border-radius: 6px;
}

QHeaderView::section {
    background-color: #021c2a;
    color: #00d4ff;
    border: none;
    border-bottom: 1px solid #1a5c7a;
    padding: 6px 8px;
    font-weight: 700;
}

QTabWidget::pane {
    border: 1px solid #0f4060;
    border-radius: 6px;
    background-color: #010d14;
}

QTabBar::tab {
    background-color: #01131e;
    color: #5ab8cc;
    padding: 7px 14px;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    margin-right: 4px;
}

QTabBar::tab:selected {
    background-color: #03263a;
    color: #00d4ff;
    font-weight: 700;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 3px;
    border: 1px solid #1a5c7a;
    background-color: #000d14;
}

QCheckBox::indicator:checked {
    background-color: #00b4e0;
    border-color: #00d4ff;
}

QFrame#UserBubble {
    background-color: #03283d;
    border: 1px solid #00a8cc;
    border-radius: 10px;
}

QFrame#AssistantBubble {
    background-color: #01141f;
    border: 1px solid #0f4c69;
    border-radius: 10px;
}

QFrame#SystemBubble {
    background-color: #010d14;
    border: 1px dashed #1a5c7a;
    border-radius: 8px;
}
"""
