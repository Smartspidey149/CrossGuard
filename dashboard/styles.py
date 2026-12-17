APP_STYLE = """
QWidget {
    background: #101419;
    color: #e8edf2;
    font-family: "Segoe UI";
    font-size: 10pt;
}
QMainWindow { background: #101419; }
QFrame#Sidebar { background: #151a20; border-right: 1px solid #252c35; }
QFrame#Topbar { background: #151a20; border-bottom: 1px solid #252c35; }
QFrame#Card {
    background: #191f27;
    border: 1px solid #29313b;
    border-radius: 12px;
}
QLabel#Logo { color: #f5f7fa; font-size: 19pt; font-weight: 700; }
QLabel#Muted { color: #98a4b2; }
QLabel#PageTitle { color: #f4f6f8; font-size: 18pt; font-weight: 650; }
QPushButton {
    background: #222a34;
    border: 1px solid #313c49;
    border-radius: 7px;
    padding: 8px 13px;
    color: #e8edf2;
}
QPushButton:hover { background: #2a3542; border-color: #3b8f79; }
QPushButton:pressed { background: #17473d; }
QPushButton:disabled { color: #697582; background: #1a2027; }
QPushButton#Primary { background: #176f5d; border-color: #238a73; font-weight: 600; }
QPushButton#Primary:hover { background: #1b806b; }
QPushButton#Danger { background: #812e37; border-color: #a53d49; }
QPushButton#Nav {
    text-align: left;
    padding: 11px 14px;
    background: transparent;
    border: none;
    color: #aab4bf;
}
QPushButton#Nav:hover, QPushButton#Nav[active="true"] {
    color: #ffffff;
    background: #202a32;
    border-left: 3px solid #39b394;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #11171d;
    border: 1px solid #303a45;
    border-radius: 6px;
    padding: 7px;
    selection-background-color: #19725f;
}
QComboBox QAbstractItemView { background: #191f27; selection-background-color: #176f5d; }
QTableWidget {
    background: #151a20;
    alternate-background-color: #191f27;
    gridline-color: #28313a;
    border: 1px solid #29313b;
    border-radius: 8px;
}
QHeaderView::section {
    background: #1c232b;
    color: #9eabb8;
    border: none;
    padding: 8px;
    font-weight: 600;
}
QScrollBar:vertical { background: #12171d; width: 10px; }
QScrollBar::handle:vertical { background: #38434f; min-height: 24px; border-radius: 5px; }
QCheckBox { spacing: 8px; }
QStatusBar { background: #151a20; color: #98a4b2; }
"""
