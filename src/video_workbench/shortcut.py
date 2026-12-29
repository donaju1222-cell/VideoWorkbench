"""Explicit Windows shortcut creation for this portable executable, before any workspace opens."""
from pathlib import Path
import argparse,sys

def create(executable,directory,app_id,version):
    import pythoncom
    from win32com.shell import shell
    from win32com.propsys import propsys,pscon
    executable=Path(executable).resolve(strict=True);directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True)
    path=directory/('VideoWorkbench '+version+'.lnk')
    if path.exists():raise FileExistsError('Shortcut already exists; no existing shortcut was overwritten: '+str(path))
    pythoncom.CoInitialize()
    try:
        link=pythoncom.CoCreateInstance(shell.CLSID_ShellLink,None,pythoncom.CLSCTX_INPROC_SERVER,shell.IID_IShellLink)
        link.SetPath(str(executable));link.SetWorkingDirectory(str(executable.parent));link.SetDescription('VideoWorkbench '+version);link.SetIconLocation(str(executable),0)
        store=link.QueryInterface(propsys.IID_IPropertyStore);store.SetValue(pscon.PKEY_AppUserModel_ID,propsys.PROPVARIANTType(app_id));store.Commit()
        link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path),0);del store,link
    finally:pythoncom.CoUninitialize()
    return path

def main():
    p=argparse.ArgumentParser();p.add_argument('--create-shortcut',action='store_true');p.add_argument('--shortcut-dir',type=Path);args=p.parse_args()
    if not getattr(sys,'frozen',False):p.error('Use the packaged VideoWorkbench.exe for shortcut creation')
    from win32com.shell import shell,shellcon
    from video_workbench.distribution import metadata
    info=metadata();dest=args.shortcut_dir or Path(shell.SHGetFolderPath(0,shellcon.CSIDL_DESKTOPDIRECTORY,None,0))
    create(sys.executable,dest,info['app_user_model_id'],info['version']);return 0
