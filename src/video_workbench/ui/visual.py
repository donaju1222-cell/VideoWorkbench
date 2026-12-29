"""Presentation tokens and widget decoration only; no services, signals or persistence."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor,QPalette
from PySide6.QtWidgets import QApplication,QAbstractItemView,QLabel,QPushButton,QToolButton,QGroupBox

DARK=dict(bg='#111820',panel='#1b2430',raised='#263344',input='#141d28',border='#344358',text='#e5ebf2',muted='#9aaabd',accent='#458ef0',hover='#304861',selected='#23466c',recycled='#dce2e8',recycled_text='#657181')
LIGHT=dict(bg='#f2f5f9',panel='#ffffff',raised='#e9eff6',input='#ffffff',border='#cbd5e2',text='#213147',muted='#63748a',accent='#286fd4',hover='#dce9f9',selected='#d9e9fd',recycled='#e7ebef',recycled_text='#737f8e')

def colors(widget):
    return DARK if widget is not None and (widget.window().property('visualTheme') or QApplication.instance().property('visualTheme'))=='dark' else LIGHT

def role(widget,value):
    widget.setProperty('visualRole',value)
    widget.style().unpolish(widget);widget.style().polish(widget);widget.update()
    return widget

def install(window,appearance,runtime=False):
    dark=effective_theme(appearance)=='dark'
    c=DARK if dark else LIGHT;window.setProperty('visualTheme','dark' if dark else 'light')
    palette=window.palette()
    for field,key in ((QPalette.ColorRole.Window,'bg'),(QPalette.ColorRole.WindowText,'text'),(QPalette.ColorRole.Base,'input'),(QPalette.ColorRole.AlternateBase,'panel'),(QPalette.ColorRole.Text,'text'),(QPalette.ColorRole.Button,'raised'),(QPalette.ColorRole.ButtonText,'text'),(QPalette.ColorRole.Highlight,'accent')):palette.setColor(field,QColor(c[key]))
    palette.setColor(QPalette.ColorRole.HighlightedText,QColor('white'));window.setPalette(palette)
    css="""
    QWidget { background:BG; color:TEXT; font-family:'Microsoft YaHei UI','Segoe UI'; font-size:13px; }
    QMainWindow,QDialog { background:BG; }
    QDialog#browsePopup { background:PANEL; border:1px solid BORDER; border-radius:6px; }
    QLabel { background:transparent; border:0; }
    QLabel[themePlaceholder='true'] { background:RAISED; color:MUTED; }
    QLabel[visualRole='heading'] { font-size:15px; font-weight:600; color:TEXT; }
    QLabel[visualRole='muted'] { color:MUTED; }
    QLabel[visualRole='summary'] { background:PANEL; border:1px solid BORDER; border-radius:7px; padding:10px; }
    QWidget#globalNavigation { background:PANEL; border-radius:8px; }
    QWidget#browseQueries { background:PANEL; border:1px solid BORDER; border-radius:8px; }
    QLabel#productWordmark { font-size:16px; font-weight:600; padding:0 8px; }
    QMenuBar { background:BG; padding:0 7px; border-bottom:1px solid BORDER; }
    QMenuBar::item { background:transparent; padding:4px 9px; border-radius:4px; }
    QMenuBar::item:selected { background:HOVER; }
    QMenu { background:PANEL; border:1px solid BORDER; padding:5px; }
    QMenu::item { padding:7px 23px 7px 12px; border-radius:4px; }
    QMenu::item:selected { background:HOVER; }
    QMenu::separator { height:1px; background:BORDER; margin:5px; }
    QPushButton,QToolButton { background:RAISED; border:1px solid BORDER; border-radius:5px; padding:5px 10px; min-height:20px; }
    QPushButton:hover,QToolButton:hover { background:HOVER; border-color:ACCENT; }
    QPushButton:pressed,QToolButton:pressed { background:SELECTED; }
    QPushButton:focus,QToolButton:focus { border-color:ACCENT; }
    QPushButton:disabled,QToolButton:disabled { background:PANEL; color:MUTED; border-color:BORDER; }
    QPushButton[visualRole='primary'] { background:ACCENT; border-color:ACCENT; color:white; font-weight:600; }
    QPushButton[visualRole='primary']:disabled { background:RAISED; color:MUTED; border-color:BORDER; }
    QPushButton[visualRole='danger'],QToolButton[visualRole='danger'] { color:#ed928a; }
    QToolButton[visualRole='nav'] { background:transparent; border:1px solid transparent; font-weight:600; padding:7px 13px; }
    QToolButton[visualRole='nav']:hover { background:HOVER; border-color:BORDER; }
    QToolButton[visualRole='navCurrent'] { background:SELECTED; border-color:ACCENT; color:TEXT; font-weight:600; padding:7px 13px; }
    QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox { background:INPUT; border:1px solid BORDER; border-radius:5px; min-height:22px; padding:3px 7px; selection-background-color:ACCENT; }
    QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus { border-color:ACCENT; }
    QLineEdit:disabled,QComboBox:disabled,QSpinBox:disabled,QDoubleSpinBox:disabled { color:MUTED; background:PANEL; }
    QComboBox::drop-down { border:0; width:21px; }
    QComboBox::down-arrow { image:url("ARROW_URL"); width:10px; height:6px; }
    QComboBox QAbstractItemView { background:PANEL; selection-background-color:SELECTED; selection-color:TEXT; padding:4px; }
    QGroupBox { background:PANEL; border:1px solid BORDER; border-radius:7px; margin-top:10px; padding:10px 9px 7px; font-weight:600; }
    QGroupBox::title { subcontrol-origin:margin; left:12px; padding:0 5px; color:TEXT; }
    QWidget#parameterFields { background:transparent; }
    QScrollArea { border:0; background:BG; }
    QAbstractItemView { background:INPUT; alternate-background-color:PANEL; border:1px solid BORDER; border-radius:6px; outline:0; selection-background-color:SELECTED; selection-color:TEXT; }
    QAbstractItemView::item { padding:5px 6px; border:1px solid transparent; }
    QAbstractItemView::item:hover { background:HOVER; }
    QAbstractItemView::item:selected { background:SELECTED; border-color:ACCENT; }
    QHeaderView::section { background:PANEL; color:MUTED; border:0; border-bottom:1px solid BORDER; padding:8px; font-weight:600; }
    QTreeWidget::branch { background:transparent; }
    QTabWidget::pane { border:1px solid BORDER; border-radius:6px; padding:3px; }
    QTabBar::tab { background:BG; color:MUTED; padding:9px 24px; border-bottom:2px solid transparent; }
    QTabBar::tab:selected { background:PANEL; color:TEXT; border-bottom-color:ACCENT; }
    QSlider::groove:horizontal { height:4px; background:BORDER; border-radius:2px; }
    QSlider::sub-page:horizontal { background:ACCENT; border-radius:2px; }
    QSlider::handle:horizontal { background:ACCENT; border:2px solid PANEL; width:12px; margin:-6px 0; border-radius:7px; }
    QScrollBar:vertical { background:BG; width:10px; margin:1px; }
    QScrollBar::handle:vertical { background:BORDER; border-radius:4px; min-height:26px; }
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0; }
    QScrollBar:horizontal { background:BG; height:10px; margin:1px; }
    QScrollBar::handle:horizontal { background:BORDER; border-radius:4px; min-width:26px; }
    QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal { width:0; }
    QSplitter::handle { background:BG; }
    QSplitter::handle:hover { background:BORDER; }
    QStatusBar { background:PANEL; color:MUTED; border-top:1px solid BORDER; }
    QStatusBar::item { border:0; }
    QPlainTextEdit,QTextEdit { background:INPUT; border:1px solid BORDER; border-radius:6px; padding:6px; }
    QCheckBox { spacing:7px; background:transparent; }
    /* Stage B: native input mechanics retained; subcontrols only. */
    QSpinBox,QDoubleSpinBox { padding-right:26px; }
    QSpinBox::up-button,QDoubleSpinBox::up-button { subcontrol-origin:border; subcontrol-position:top right; width:22px; height:14px; background:RAISED; border-left:1px solid BORDER; border-bottom:1px solid BORDER; border-top-right-radius:4px; }
    QSpinBox::down-button,QDoubleSpinBox::down-button { subcontrol-origin:border; subcontrol-position:bottom right; width:22px; height:14px; background:RAISED; border-left:1px solid BORDER; border-bottom-right-radius:4px; }
    QSpinBox::up-button:hover,QDoubleSpinBox::up-button:hover,QSpinBox::down-button:hover,QDoubleSpinBox::down-button:hover { background:HOVER; }
    QSpinBox::up-button:pressed,QDoubleSpinBox::up-button:pressed,QSpinBox::down-button:pressed,QDoubleSpinBox::down-button:pressed { background:SELECTED; }
    QSpinBox::up-button:disabled,QDoubleSpinBox::up-button:disabled,QSpinBox::down-button:disabled,QDoubleSpinBox::down-button:disabled { background:PANEL; }
    QSpinBox::up-arrow,QDoubleSpinBox::up-arrow { image:url("UP_URL"); width:10px; height:6px; }
    QSpinBox::down-arrow,QDoubleSpinBox::down-arrow { image:url("ARROW_URL"); width:10px; height:6px; }
    QComboBox { padding-right:27px; }
    QComboBox:hover { border-color:MUTED; }
    QComboBox:focus { border:1px solid ACCENT; }
    QComboBox::drop-down { subcontrol-origin:border; subcontrol-position:top right; width:23px; border-left:1px solid BORDER; }
    QComboBox QAbstractItemView { color:TEXT; border:1px solid BORDER; outline:0; }
    QComboBox QAbstractItemView::item { min-height:22px; padding:4px 8px; }
    QComboBox QAbstractItemView::item:hover { background:HOVER; }
    QComboBox QAbstractItemView::item:selected { background:SELECTED; color:TEXT; border:1px solid ACCENT; }
    QMenu::item:disabled,QMenuBar::item:disabled { color:MUTED; }
    QMenu::right-arrow { image:url("RIGHT_URL"); width:6px; height:10px; }
    QToolButton[popupMode="1"] { padding-right:30px; }
    QToolButton[popupMode="2"] { padding-right:24px; }
    QToolButton::menu-button { width:21px; border-left:1px solid BORDER; border-top-right-radius:4px; border-bottom-right-radius:4px; }
    QToolButton::menu-button:hover { background:HOVER; }
    QToolButton::menu-button:pressed { background:SELECTED; }
    QToolButton::menu-arrow { image:url("ARROW_URL"); width:10px; height:6px; }
    QScrollBar::handle:hover { background:MUTED; }
    QScrollBar::handle:pressed { background:ACCENT; }
    QScrollBar::add-page,QScrollBar::sub-page { background:transparent; }
    QCheckBox::indicator,QRadioButton::indicator { width:15px; height:15px; border:1px solid BORDER; background:INPUT; }
    QCheckBox::indicator { border-radius:3px; }
    QRadioButton::indicator { border-radius:8px; }
    QCheckBox::indicator:hover,QRadioButton::indicator:hover { border-color:ACCENT; }
    QCheckBox::indicator:checked { background:ACCENT; border-color:ACCENT; image:url("CHECK_URL"); }
    QCheckBox::indicator:indeterminate { background:SELECTED; border:2px solid ACCENT; }
    QRadioButton::indicator:checked { background:ACCENT; border:4px solid PANEL; }
    QCheckBox:disabled,QRadioButton:disabled { color:MUTED; }
    QCheckBox::indicator:disabled,QRadioButton::indicator:disabled { border-color:BORDER; background:RAISED; }
    QTabBar::tab:hover { background:HOVER; }
    QTabBar::tab:disabled { color:MUTED; }
    QProgressBar { background:INPUT; border:1px solid BORDER; border-radius:4px; min-height:14px; text-align:center; color:TEXT; }
    QProgressBar::chunk { background:ACCENT; border-radius:3px; }
    QPushButton[visualRole='danger']:disabled,QToolButton[visualRole='danger']:disabled { color:MUTED; }
    QComboBox QAbstractItemView::item:disabled { color:MUTED; }
    QMenu::indicator { width:14px; height:14px; }
    QMenu::indicator:checked { background:ACCENT; image:url("CHECK_URL"); border-radius:3px; }
    QToolTip { color:TEXT; background:PANEL; border:1px solid BORDER; padding:6px; }

    """
    for token,stem in [('UP_URL','chevron-up'),('RIGHT_URL','chevron-right'),('CHECK_URL','check')]:css=css.replace(token,(Path(__file__).parent/'icons'/(stem+('-dark.svg' if dark else '-light.svg'))).as_posix())
    css=css.replace('ARROW_URL',(Path(__file__).parent/'icons'/('chevron-dark.svg' if dark else 'chevron-light.svg')).as_posix())
    for key in sorted(c,key=len,reverse=True):css=css.replace(key.upper(),c[key])
    if runtime:return css
    window.setStyleSheet(css)
    window.centralWidget().layout().setContentsMargins(12,8,12,8);window.centralWidget().layout().setSpacing(9)
    window.split.setHandleWidth(7);window.vertical.setHandleWidth(7)
    panel=window.panel
    role(panel.title,'heading');role(panel.state,'muted');role(panel.native_hint,'muted')
    role(panel.queue_button,'primary');role(panel.generate_button,'primary')
    role(window.refinement.profiles.status,'muted')
    panel.form.setVerticalSpacing(5);panel.form.setHorizontalSpacing(10);panel.form.setContentsMargins(0,4,0,0)
    panel.form.parentWidget().setObjectName('parameterFields')
    window.refinement.profiles.layout().setContentsMargins(0,0,0,0)
    window.bottom.layout().setSpacing(5);window.bottom.layout().setAlignment(Qt.AlignmentFlag.AlignTop)
    window.queue_panel.layout().setContentsMargins(6,0,6,4);window.queue_panel.layout().setSpacing(5)
    window.queue_panel.layout().itemAt(2).layout().setAlignment(Qt.AlignmentFlag.AlignLeft)
    role(window.queue_panel.summary,'heading');role(window.queue_panel.progress,'muted')
    for view in (window.table,window.screening.list,window.screening.history):view.setAlternatingRowColors(True)
    role(window.screening.message,'muted');role(window.single.title,'heading')
    for button in window.screening.findChildren(QPushButton):
        if button.text()=='移入回收站':role(button,'danger')
    # Properties are assigned before the stylesheet is polished for the first frame.
    window.setStyleSheet(css)

def task_style(dialog):
    dialog.layout().setContentsMargins(14,14,14,14);dialog.layout().setSpacing(10)
    for panel in dialog.panels:
        panel.layout().setContentsMargins(12,12,12,12);panel.layout().setSpacing(10)
        role(panel.summary,'summary');role(panel.progress,'muted');role(panel.stop_button,'danger')
        role(panel.result_button,'primary');panel.list.setAlternatingRowColors(True);panel.list.header().setStretchLastSection(True)
        panel.list.setColumnWidth(0,570);panel.controls.layout().setSpacing(8)

def review_style(center):
    center.layout().setContentsMargins(14,14,14,14);center.layout().setSpacing(14)
    center.left.layout().setContentsMargins(0,0,10,0);center.left.layout().setSpacing(8)
    role(center.pending_label,'summary');role(center.summary,'muted');role(center.message,'muted')
    role(center.new_button,'primary');role(center.abandon_button,'danger');role(center.play_button,'primary')
    center.families.setSpacing(3)
    for card in center.cards:card.setMinimumHeight(96)
    center.cleanup.layout().setSpacing(8);center.cleanup.rows.setAlternatingRowColors(True);center.cleanup.records.setAlternatingRowColors(True)


def windows_app_theme():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
        return 'light' if winreg.QueryValueEx(key,'AppsUseLightTheme')[0] else 'dark'

def effective_theme(appearance):
    if appearance in ('light','dark'):return appearance
    import sys
    if sys.platform=='win32':
        try:return windows_app_theme()
        except OSError:pass
    return 'dark' if QApplication.styleHints().colorScheme()==Qt.ColorScheme.Dark else 'light'

from PySide6.QtCore import QObject,QEvent

class Theme(QObject):
    def __init__(self,app):
        super().__init__(app);self.app=app;self.root=None;self.mode='system';self.applied=None;self.app.installEventFilter(self)
        import sys
        if sys.platform=='win32':
            self.watcher=WindowsThemeWatch(self);self.watcher.changed.connect(self.system_changed);app.aboutToQuit.connect(self.watcher.close)
        app.styleHints().colorSchemeChanged.connect(self.system_changed)
    def system_changed(self,*args):
        if self.mode=='system':self.apply(self.mode)
    def eventFilter(self,obj,event):
        from PySide6.QtWidgets import QWidget
        if event.type()==QEvent.Type.Show and isinstance(obj,QWidget) and obj.isWindow():
            obj.setProperty('visualTheme',self.app.property('visualTheme'));obj.setPalette(self.app.palette())
        return False
    def apply(self,mode):
        self.mode=mode if mode in ('light','dark','system') else 'system'
        if self.root is None:return
        actual=effective_theme(self.mode)
        if self.applied==actual:return
        self.applied=actual
        css=install(self.root,actual,runtime=True)
        self.app.setPalette(self.root.palette());self.app.setProperty('visualTheme',self.root.property('visualTheme'));self.app.setStyleSheet(css);self.root.setStyleSheet('')
        for window in self.app.topLevelWidgets():
            window.setProperty('visualTheme',self.app.property('visualTheme'));window.setPalette(self.app.palette())
            for widget in [window,*window.findChildren(__import__('PySide6.QtWidgets',fromlist=['QWidget']).QWidget)]:
                style=widget.styleSheet()
                if 'background:#eef0f2;color:#46515a' in style or widget.property('themePlaceholder'):
                    widget.setProperty('themePlaceholder',True);c=DARK if self.app.property('visualTheme')=='dark' else LIGHT
                    widget.setStyleSheet('background:'+c['raised']+';color:'+c['muted'])
                from PySide6.QtWidgets import QWidget
                QWidget.update(widget)

def theme_for(window,service):
    app=QApplication.instance()
    if not hasattr(app,'workbench_theme'):app.workbench_theme=Theme(app)
    theme=app.workbench_theme;theme.root=window;theme.applied=None;install(window,service.settings.appearance);theme.apply(service.settings.appearance)
    return theme


from PySide6.QtCore import Signal

class WindowsThemeWatch(QObject):
    """One event-driven registry watch; no WM filter or polling loop."""
    changed=Signal()
    def __init__(self,parent):
        super().__init__(parent)
        import threading
        self.closed=threading.Event();self.ready=threading.Event();self.error=None;self.stop_handle=None
        self.thread=threading.Thread(target=self.run,name='WorkbenchThemeWatch',daemon=True);self.thread.start()
    def run(self):
        import ctypes,winreg
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True);advapi=ctypes.WinDLL('advapi32',use_last_error=True)
        kernel.CreateEventW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.BOOL,wintypes.LPCWSTR];kernel.CreateEventW.restype=wintypes.HANDLE
        kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.SetEvent.argtypes=[wintypes.HANDLE]
        kernel.WaitForMultipleObjects.argtypes=[wintypes.DWORD,ctypes.POINTER(wintypes.HANDLE),wintypes.BOOL,wintypes.DWORD];kernel.WaitForMultipleObjects.restype=wintypes.DWORD
        advapi.RegNotifyChangeKeyValue.argtypes=[wintypes.HANDLE,wintypes.BOOL,wintypes.DWORD,wintypes.HANDLE,wintypes.BOOL];advapi.RegNotifyChangeKeyValue.restype=wintypes.LONG
        key=None;event=None;stop=None
        try:
            key=winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize',0,winreg.KEY_NOTIFY|winreg.KEY_QUERY_VALUE)
            event=kernel.CreateEventW(None,False,False,None);stop=kernel.CreateEventW(None,True,False,None)
            if not event or not stop:raise ctypes.WinError(ctypes.get_last_error())
            self.stop_handle=stop;handles=(wintypes.HANDLE*2)(stop,event)
            while True:
                status=advapi.RegNotifyChangeKeyValue(int(key),False,4,event,True)
                if status:raise OSError(status,'RegNotifyChangeKeyValue failed')
                self.ready.set()
                if self.closed.is_set():break
                self.changed.emit()
                result=kernel.WaitForMultipleObjects(2,handles,False,0xffffffff)
                if result==0:break
                if result!=1:raise ctypes.WinError(ctypes.get_last_error())
        except OSError as exc:self.error=str(exc)
        finally:
            self.stop_handle=None
            if key:key.Close()
            if event:kernel.CloseHandle(event)
            if stop:kernel.CloseHandle(stop)
            self.ready.set()
    def close(self):
        import ctypes
        self.closed.set();handle=self.stop_handle
        if handle:
            kernel=ctypes.WinDLL('kernel32',use_last_error=True);kernel.SetEvent.argtypes=[ctypes.c_void_p];kernel.SetEvent(handle)
        self.thread.join(timeout=2)
