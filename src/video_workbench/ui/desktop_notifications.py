"""One Qt system-tray notification transport; no task or preview state changes."""
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication,QSystemTrayIcon

class DesktopNotifications(QObject):
    def __init__(self,s,parent=None):
        super().__init__(parent);self.s=s;self.tray=None;s.notifications.set_sender(self.send)
        QApplication.instance().aboutToQuit.connect(self.close)
    def send(self,event):
        if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():raise RuntimeError('Windows notification transport unavailable')
        if self.tray is None:
            self.tray=QSystemTrayIcon(QApplication.instance().windowIcon(),self);self.tray.setToolTip('VideoWorkbench');self.tray.show()
        icon=QSystemTrayIcon.MessageIcon.Warning if event['warning'] else QSystemTrayIcon.MessageIcon.Information
        self.tray.showMessage(event['title'],event['message'],icon,5000)
    def close(self):
        self.s.notifications.timer.stop()
        if self.tray:self.tray.hide()
