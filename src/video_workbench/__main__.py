import argparse
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from video_workbench.infrastructure.storage import data_directory
from video_workbench.infrastructure.library import LibraryRepository
from video_workbench.application.workbench import Workbench
from video_workbench.ui.main_window import MainWindow

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--channel',choices=['dev','release'],default='dev');parser.add_argument('--data-dir',type=Path);parser.add_argument('--smoke',action='store_true');args=parser.parse_args()
    app=QApplication(sys.argv);app.setOrganizationName('VideoWorkbench');app.setApplicationName('VideoWorkbenchDev' if args.channel=='dev' else 'VideoWorkbench')
    from video_workbench.distribution import configure_application
    configure_application(app,args.channel)
    repo=LibraryRepository(args.data_dir or data_directory(args.channel));service=Workbench(repo,verify_files=False)
    window=MainWindow(service,args.channel)
    from video_workbench.ui.desktop_notifications import DesktopNotifications
    window.desktop_notifications=DesktopNotifications(service,window)
    from video_workbench.distribution import configure_window
    configure_window(window,args.channel)
    window.show()
    if args.smoke:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500,window.close)
    result=app.exec();repo.close();return result

if __name__=='__main__':raise SystemExit(main())
