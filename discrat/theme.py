"""Native Qt Widgets styling. Labels are transparent (v0.1.1 fix)."""

DARK = {
    'base':'#171a20','side':'#1d222a','panel':'#202630','raised':'#282f3a',
    'border':'#353d49','text':'#e5eaf1','muted':'#9aa7b8','accent':'#6ca8ff',
    'hover':'#303a49','field':'#171d25','selection':'#28415f',
}
LIGHT = {
    'base':'#f3f5f8','side':'#e9edf3','panel':'#ffffff','raised':'#edf1f7',
    'border':'#d4dce7','text':'#26303d','muted':'#627185','accent':'#2366c4',
    'hover':'#dce6f4','field':'#ffffff','selection':'#c5daf5',
}


def stylesheet(theme: str) -> str:
    c = DARK if theme == 'Dark' else LIGHT
    return f'''
    QWidget {{ background-color: {c['base']}; color: {c['text']}; font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif; font-size: 13px; }}
    QMainWindow, QStackedWidget {{ background-color: {c['base']}; }}
    QDialog, QMessageBox, QInputDialog, QFileDialog {{ background-color: {c['base']}; }}
    QFrame#sidebar {{ background-color: {c['side']}; border-right: 1px solid {c['border']}; }}
    QFrame#topbar {{ background-color: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
    QFrame#statusbar {{ background-color: {c['side']}; border-top: 1px solid {c['border']}; }}
    QFrame#card {{ background-color: {c['panel']}; border: 1px solid {c['border']}; border-radius: 9px; }}
    /* Bug fix: the old blanket QWidget background rendered rectangles behind QLabel text. */
    QLabel {{ background: transparent; border: none; padding: 0; }}
    QLabel#muted {{ color: {c['muted']}; }}
    QLabel#heading {{ font-size: 25px; font-weight: 700; }}
    QLabel#subheading {{ font-size: 17px; font-weight: 600; }}
    QLabel#brand {{ font-size: 17px; font-weight: 800; letter-spacing: .4px; }}
    QLabel#eyebrow {{ color: {c['muted']}; font-size: 11px; font-weight: 700; }}
    QPushButton {{ background-color: {c['raised']}; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 8px 12px; text-align: center; }}
    QPushButton:hover {{ background-color: {c['hover']}; }}
    QPushButton:disabled {{ color: {c['muted']}; }}
    QPushButton#nav {{ background-color: transparent; border: none; border-radius: 6px; padding: 11px 13px; text-align: left; }}
    QPushButton#nav:hover {{ background-color: {c['hover']}; }}
    QPushButton#nav:checked {{ background-color: {c['raised']}; border-left: 3px solid {c['accent']}; color: {c['accent']}; font-weight: 650; }}
    QPushButton#primary {{ background-color: {c['accent']}; color: {'#0d1725' if theme == 'Dark' else '#ffffff'}; font-weight: 700; border: none; }}
    QPushButton#primary:hover {{ background-color: {'#8cbcff' if theme == 'Dark' else '#1653a8'}; }}
    QPushButton#sidebarToggle {{ background-color: transparent; border: none; font-size: 17px; padding: 3px; }}
    QPushButton#sidebarToggle:hover {{ background-color: {c['hover']}; }}
    QPushButton:focus, QComboBox:focus, QLineEdit:focus {{ border: 1px solid {c['accent']}; }}
    QMenu {{ background-color: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 5px; }}
    QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 4px; }}
    QMenu::item:selected {{ background-color: {c['selection']}; }}
    QMenu::item:disabled {{ color: {c['muted']}; }}
    QMenu::separator {{ height: 1px; background-color: {c['border']}; margin: 5px 8px; }}
    QScrollArea {{ background-color: {c['base']}; border: none; }}
    QLineEdit, QPlainTextEdit, QComboBox, QListWidget, QTreeWidget, QTableWidget {{
        background-color: {c['field']}; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 5px;
        padding: 7px; selection-background-color: {c['selection']};
    }}
    QListWidget#projectsList, QListWidget#recentProjects {{ outline: none; }}
    QListWidget::item {{ padding: 10px 8px; margin: 2px 0; border-radius: 5px; }}
    QListWidget::item:selected {{ background-color: {c['selection']}; color: {c['text']}; }}
    QListWidget::item:hover:!selected {{ background-color: {c['hover']}; }}
    QTreeWidget {{ padding: 4px; }}
    QTreeWidget::item {{ padding: 3px; }}
    QTreeWidget::item:selected {{ background-color: {c['selection']}; color: {c['text']}; }}
    QHeaderView::section {{ background-color: {c['raised']}; color: {c['muted']}; border: none; padding: 7px; }}
    QComboBox QAbstractItemView {{ background-color: {c['panel']}; color: {c['text']}; selection-background-color: {c['selection']}; }}
    QTabWidget::pane {{ border: 1px solid {c['border']}; background-color: {c['field']}; border-radius: 5px; }}
    QTabBar::tab {{ background-color: {c['panel']}; color: {c['muted']}; padding: 9px 16px; border-right: 1px solid {c['border']}; }}
    QTabBar::tab:selected {{ background-color: {c['field']}; color: {c['text']}; border-top: 2px solid {c['accent']}; }}
    QTabBar::tab:hover:!selected {{ background-color: {c['hover']}; }}
    QPlainTextEdit {{ font-family: 'Cascadia Code', 'Consolas', 'DejaVu Sans Mono', monospace; }}
    QSplitter::handle {{ background-color: {c['border']}; width: 1px; }}
    QScrollBar:vertical {{ background-color: {c['field']}; width: 10px; margin: 0; }}
    QScrollBar::handle:vertical {{ background-color: {c['border']}; border-radius: 4px; min-height: 28px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{ background-color: {c['field']}; height: 10px; margin: 0; }}
    QScrollBar::handle:horizontal {{ background-color: {c['border']}; border-radius: 4px; min-width: 28px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    '''
