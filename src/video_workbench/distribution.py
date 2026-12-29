"""Release-only application identity and optional artwork; no data migration or services."""
from pathlib import Path
import json,sys
from PySide6.QtGui import QIcon

from video_workbench import __version__
VERSION=__version__
APP_ID='VideoWorkbench.Desktop'

def metadata():
    path=Path(__file__).with_name('distribution.json')
    return json.loads(path.read_text(encoding='utf8')) if path.is_file() else {'version':VERSION,'preflight':False,'app_user_model_id':APP_ID}

def configure_application(app,channel='release'):
    info=metadata();app.setApplicationVersion(info['version']+('.dev1' if channel=='dev' else ''))
    if channel=='release':app.setApplicationDisplayName('VideoWorkbench')
    if sys.platform=='win32' and channel=='release':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(info['app_user_model_id'])
    icon=Path(__file__).parent/'ui/icons/app.ico'
    if icon.is_file():app.setWindowIcon(QIcon(str(icon)))

def configure_window(window,channel='release'):
    info=metadata();action=window.actions.get('help.version')
    if action is not None and channel=='release':
        action.triggered.disconnect()
        action.triggered.connect(lambda:window.message('VideoWorkbench '+info['version']+(' '+info['candidate'].upper() if info.get('candidate') else '')+(' · 发行准备验证（非正式发布）' if info.get('preflight') else '')+'\n素材库 Library v1（独立数据目录） · 正式通道'))
    icon=Path(__file__).parent/'ui/icons/app.ico'
    if icon.is_file():window.setWindowIcon(QIcon(str(icon)))
    if channel=='release':window.setWindowTitle('VideoWorkbench · 视频工作台 · '+info['version']+(' '+info['candidate'].upper() if info.get('candidate') else '')+(' · 发行准备验证（非正式发布）' if info.get('preflight') else ''))
