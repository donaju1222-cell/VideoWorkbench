"""Small window-local dispatcher; never registers an operating-system hotkey."""
from PySide6.QtCore import QObject,QEvent,Qt,QTimer
from PySide6.QtWidgets import QApplication,QWidget,QLineEdit,QTextEdit,QPlainTextEdit,QAbstractSpinBox,QComboBox

class LocalKeys(QObject):
    names={Qt.Key.Key_Equal:'=',Qt.Key.Key_Minus:'-',Qt.Key.Key_M:'M',Qt.Key.Key_1:'1',Qt.Key.Key_2:'2',Qt.Key.Key_Delete:'Delete',Qt.Key.Key_Left:'Left',Qt.Key.Key_Right:'Right',Qt.Key.Key_Up:'Up',Qt.Key.Key_Down:'Down',Qt.Key.Key_Space:'Space',Qt.Key.Key_Escape:'Escape',Qt.Key.Key_F11:'F11'}
    def __init__(self,window,claims,handle):
        super().__init__(window);self.window=window;self.claims=claims;self.handle=handle;self.held=set();self.dispatching=False;self.focus_target=None;self.focus_origin=None;self.focus_attempts=0;self.focus_timer=QTimer(self);self.focus_timer.setSingleShot(True);self.focus_timer.timeout.connect(self.apply_focus);QApplication.instance().installEventFilter(self)
    def editing(self):
        widget=QApplication.focusWidget()
        while widget and widget is not self.window:
            if isinstance(widget,(QLineEdit,QTextEdit,QPlainTextEdit,QAbstractSpinBox,QComboBox)):return True
            widget=widget.parentWidget()
        return False
    def available(self):
        modal=QApplication.activeModalWidget()
        return self.window.isVisible() and self.window.isActiveWindow() and not QApplication.activePopupWidget() and (modal is None or modal is self.window)
    def focus_view(self,target):
        self.focus_target=target;self.focus_origin=QApplication.focusWidget();self.focus_attempts=0;self.focus_timer.start(0)
    def apply_focus(self):
        from shiboken6 import isValid
        target=self.focus_target
        if target is None or not isValid(target) or not target.isVisible():return
        current=QApplication.focusWidget()
        if current is not self.focus_origin and self.editing():self.focus_target=None;return
        if not self.available():
            self.focus_attempts+=1
            if self.focus_attempts<5:self.focus_timer.start(40)
            return
        self.focus_target=None;target.setFocusPolicy(Qt.FocusPolicy.StrongFocus);target.setFocus(Qt.FocusReason.OtherFocusReason)
    def eventFilter(self,obj,event):
        if self.focus_target is not None and ((event.type()==QEvent.Type.WindowActivate and obj is self.window) or (event.type()==QEvent.Type.Hide and isinstance(obj,QWidget) and obj.isWindow() and obj.parentWidget() is self.window)):
            self.focus_attempts=0;self.focus_timer.start(0)
        if self.focus_target is not None and event.type() in (QEvent.Type.MouseButtonPress,QEvent.Type.KeyPress) and isinstance(obj,QWidget) and obj.window() is self.window:
            if event.type()==QEvent.Type.MouseButtonPress:
                # An explicit user click takes precedence over a deferred focus return.
                self.focus_target=None;self.focus_timer.stop()
            widget=obj
            while self.focus_target is not None and widget and widget is not self.window:
                if isinstance(widget,(QLineEdit,QTextEdit,QPlainTextEdit,QAbstractSpinBox)):
                    self.focus_target=None;self.focus_timer.stop();break
                widget=widget.parentWidget()

        if event.type()==QEvent.Type.WindowDeactivate and obj is self.window:self.held.clear()
        if event.type() not in (QEvent.Type.ShortcutOverride,QEvent.Type.KeyPress,QEvent.Type.KeyRelease):return False
        if not isinstance(obj,QWidget) or obj.window() is not self.window or not self.available():return False
        undo_key=event.key()==Qt.Key.Key_Z and (event.modifiers()==Qt.KeyboardModifier.ControlModifier or (event.type()==QEvent.Type.KeyRelease and 'Undo' in self.held))
        name='Undo' if undo_key else self.names.get(event.key())
        if not name or (name!='Undo' and event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier != Qt.KeyboardModifier.NoModifier):return False
        if event.type()==QEvent.Type.KeyRelease and not event.isAutoRepeat():self.held.discard(name)
        if self.editing():
            # Suppress the parent QAction while preserving the editor's native key.
            if event.type()==QEvent.Type.ShortcutOverride and self.claims(name):event.accept();return True
            return False
        if not self.claims(name):return False
        if event.type()==QEvent.Type.ShortcutOverride:event.accept();return True
        if event.type()==QEvent.Type.KeyRelease:
            if not event.isAutoRepeat():self.held.discard(name)
            return True
        if event.isAutoRepeat() or name in self.held:return True
        self.held.add(name);self.dispatch(name);return True
    def dispatch(self,name):
        if self.dispatching:return
        self.dispatching=True
        try:self.handle(name)
        finally:self.dispatching=False
    def native(self,name):
        # mpv native child key -> IPC -> Qt signal. Same focus and modal guards.
        if self.available() and not self.editing() and self.claims(name):self.dispatch(name)
