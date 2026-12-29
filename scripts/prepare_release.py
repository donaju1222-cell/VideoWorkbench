"""Reproducible local bundle build; preflight produces no final archive or brand icon."""
from pathlib import Path
import argparse,json,subprocess,sys,shutil,hashlib,time,tempfile,re
ROOT=Path(__file__).resolve().parents[1]

def run(argv):
    subprocess.run([str(x) for x in argv],cwd=ROOT,check=True)

def source_provenance(root):
    root=Path(root).resolve()
    try:
        top=Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],cwd=root,text=True,stderr=subprocess.DEVNULL).strip()).resolve()
        if top==root:
            return {'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
                    'source_dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=root,text=True).strip())}
    except (OSError,subprocess.CalledProcessError):
        pass
    # GitHub/source ZIP downloads have no .git; never inherit a parent checkout.
    snapshot=json.loads((root/'packaging/source-snapshot.json').read_text(encoding='utf8'))
    modified=False
    for relative,expected in snapshot['files_sha256'].items():
        path=root/relative
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            modified=True;break
    return {'source_commit':snapshot['source_commit'],
            'source_dirty':bool(snapshot['source_dirty']) or modified,
            'source_archive':True,'source_archive_modified':modified}

def copy_license_materials(source,destination):
    """Keep notice contents intact while bounding Windows distribution paths."""
    source=Path(source);destination=Path(destination);destination.mkdir(parents=True)
    records=[]
    for number,path in enumerate(sorted(p for p in source.rglob('*') if p.is_file()),1):
        relative=path.relative_to(source).as_posix()
        name=f'{number:04d}.txt'
        shutil.copyfile(path,destination/name)
        records.append({'file':name,'source_path':relative,
                        'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    (destination/'INDEX.json').write_text(json.dumps(records,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    (destination/'README.txt').write_text('License/notice contents are preserved unchanged. INDEX.json maps each numbered file to its original component and source path, with SHA256. Short names avoid Windows path-length failures.\n',encoding='utf8')

def publish_directory(source,destination,retries=8):
    """Same-volume publication; never falls back to copying or deleting a release."""
    source=Path(source).resolve();destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError('Release output exists: '+str(destination))
    if source.drive.casefold()!=destination.drive.casefold():raise ValueError('Release publication requires the same volume')
    for attempt in range(retries):
        try:source.rename(destination);return
        except OSError as exc:
            if getattr(exc,'winerror',None) not in (5,32,33) or attempt+1==retries:raise
            time.sleep(min(1.,.25*(attempt+1)))

def copy_mpv_runtime(output):
    # Child mpv must resolve its direct MSVC imports without a developer-machine PATH.
    output=Path(output);internal=output/'_internal'
    for name,source in [('MSVCP140.dll',internal/'PySide6/MSVCP140.dll'),('VCRUNTIME140.dll',internal/'VCRUNTIME140.dll'),('VCRUNTIME140_1.dll',internal/'VCRUNTIME140_1.dll')]:
        if not source.is_file():raise RuntimeError('Bundled mpv runtime missing: '+name)
        shutil.copy2(source,output/'tools/mpv'/name)

def main():
    p=argparse.ArgumentParser();p.add_argument('--preflight',action='store_true');p.add_argument('--icon',type=Path);p.add_argument('--keep-work',action='store_true',help='Retain successful build scratch for diagnosis');p.add_argument('--candidate',help='Independent prerelease output, e.g. rc2');a=p.parse_args()
    if a.candidate and (a.preflight or not re.fullmatch(r'rc[1-9][0-9]*',a.candidate)):p.error('--candidate requires rcN and cannot combine with --preflight')
    config=json.loads((ROOT/'packaging/release_config.json').read_text(encoding='utf8'));version=config['version']
    icon=(a.icon or ROOT/config['icon_source']).resolve()
    if not a.preflight and not icon.is_file():p.error('Official icon is not approved/present. Phase 1 uses --preflight only.')
    if a.icon and not icon.is_file():p.error('Icon path does not exist')
    release_name=version+('-'+a.candidate if a.candidate else '')
    output=ROOT/('test-output/release-prep1/preflight' if a.preflight else 'dist/VideoWorkbench-'+release_name)
    if output.exists():p.error('Output already exists; preserve or explicitly relocate it before rebuilding: '+str(output))
    if shutil.disk_usage(ROOT).free < 3*1024**3:p.error('At least 3 GiB free space is required before building')
    work_root=ROOT/('build/release-preflight' if a.preflight else 'build/release-'+release_name);work_root.mkdir(parents=True,exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='attempt-',dir=work_root))
    resources=work/'resources';resources.mkdir(exist_ok=True);icons=resources/'icons';shutil.copytree(ROOT/'src/video_workbench/ui/icons',icons,dirs_exist_ok=True)
    if icon.is_file() and (not a.preflight or a.icon):shutil.copy2(icon,icons/'app.ico')
    info={'version':version,'preflight':a.preflight,'app_user_model_id':config['app_user_model_id']}
    # Build provenance travels with the executable; it does not alter runtime paths.
    info.update(source_provenance(ROOT))
    if a.candidate:info['candidate']=a.candidate
    meta=resources/'distribution.json';meta.write_text(json.dumps(info),encoding='utf8')
    # VS_FF_PRERELEASE prevents the phase-1 verification executable from claiming final status.
    display=version+'-prep1' if a.preflight else release_name;flags=2 if a.preflight or a.candidate else 0
    version_tuple=tuple(int(x) for x in version.split('.'))+(0,)
    vf=resources/'windows-version.txt';vf.write_text("VSVersionInfo(ffi=FixedFileInfo(filevers="+str(version_tuple)+",prodvers="+str(version_tuple)+",mask=0x3f,flags="+str(flags)+",OS=0x40004,fileType=0x1,subtype=0x0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',[StringStruct('FileDescription','VideoWorkbench release preparation' if "+str(a.preflight)+" else 'VideoWorkbench'),StringStruct('FileVersion','"+display+"'),StringStruct('ProductName','VideoWorkbench'),StringStruct('ProductVersion','"+display+"'),StringStruct('OriginalFilename','VideoWorkbench.exe')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])",encoding='utf8')
    temporary_dist=Path(tempfile.mkdtemp(prefix='output-',dir=work))
    args=[sys.executable,'-m','PyInstaller','--noconfirm','--windowed','--onedir','--paths',ROOT/'src','--name','VideoWorkbench','--hidden-import','PySide6.QtSvg','--add-data',str(icons)+';video_workbench/ui/icons','--add-data',str(meta)+';video_workbench','--add-data',str(ROOT/'src/video_workbench/adapters/review_choice.lua')+';video_workbench/adapters','--version-file',vf,'--distpath',temporary_dist,'--workpath',work/'pyinstaller','--specpath',work,'--exclude-module','pytest','--exclude-module','pytestqt']
    if icon.is_file() and (not a.preflight or a.icon):args+=['--icon',icon]
    args+=[ROOT/'packaging/entry_release.py'];run(args)
    final_output=output;output=temporary_dist/'VideoWorkbench';run([sys.executable,ROOT/'scripts/fix_windows_bundle.py',output])
    tools=output/'tools';tools.mkdir()
    for dest,source in config['files'].items():shutil.copy2(ROOT/source,tools/dest)
    for dest,source in config['directories'].items():
        if dest=='licenses':copy_license_materials(ROOT/source,tools/dest)
        else:shutil.copytree(ROOT/source,tools/dest,ignore=shutil.ignore_patterns('*.pdb','*.log','__pycache__'))
    copy_mpv_runtime(output)
    ff=ROOT/'download/ffmpeg-9.0.2-full_build'
    for name in ('LICENSE','README.txt'):
        if (ff/name).is_file():shutil.copy2(ff/name,tools/'licenses'/('FFmpeg9-'+name))
    shutil.copy2(ROOT/'LICENSE',output/'LICENSE.txt')
    # Preserve installed Python-component license texts; this does not substitute for corresponding-source obligations.
    import importlib.metadata as metadata
    for package in ('PySide6','PySide6_Addons','PySide6_Essentials','shiboken6','psutil','pywin32','PyInstaller'):
        dist=metadata.distribution(package)
        for entry in dist.files or []:
            name=entry.as_posix();low=name.lower()
            if '.dist-info/' in low and ('/licenses/' in low or entry.name.lower().startswith(('license','copying','copyright'))):
                source=Path(dist.locate_file(entry))
                if source.is_file():
                    target=tools/'licenses'/package/entry.name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    python_license=Path(sys.base_prefix)/'LICENSE.txt'
    if python_license.is_file():shutil.copy2(python_license,tools/'licenses/Python-LICENSE.txt')
    (tools/'DEPENDENCIES.md').write_text('Bundled tools: FFmpeg/FFprobe 9.x, ab-av1 0.11.x, modified VidCoder taskflow host, private .NET 10 runtime and mpv 0.41.x. Paths are relative to this bundle; no system PATH configuration is required. Upstream license texts are preserved under tools/licenses. See THIRD_PARTY_NOTICES.md for component credits and source locations.\n',encoding='utf8')
    component_list=ROOT/'packaging/third-party-components.json'
    if component_list.is_file():shutil.copy2(component_list,tools/'COMPONENTS.json')
    public_readme=ROOT/'docs/release/PUBLIC_README.md'
    if public_readme.is_file():shutil.copy2(public_readme,output/'README.md')
    (output/'STAGE-1-NOT-FINAL.txt').write_text('Release-preparation validation only. Not the final 0.4.0 distribution. No approved brand icon. License/source distribution materials still require completion.\n',encoding='utf8') if a.preflight else None
    (output/'Create desktop shortcut.cmd').write_text('@echo off\n"%~dp0VideoWorkbench.exe" --create-shortcut\nif errorlevel 1 (echo Shortcut not created. An existing shortcut is never overwritten. & pause)\n',encoding='ascii')
    for name in (f'RELEASE_NOTES_{version}.md',f'QUICK_START_{version}.md','THIRD_PARTY_NOTICES.md'):
        source=ROOT/'docs/release'/('QUICK_START_PUBLIC.md' if name.startswith('QUICK_START_') and (ROOT/'docs/release/QUICK_START_PUBLIC.md').is_file() else name)
        if source.is_file():shutil.copy2(source,output/name)
    manifest={p.relative_to(output).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in output.rglob('*') if p.is_file()}
    output.parent.mkdir(parents=True,exist_ok=True);final_output.parent.mkdir(parents=True,exist_ok=True)
    publish_directory(output,final_output);output=final_output
    evidence=ROOT/'test-output'/('release-'+release_name if a.candidate else 'release-candidate');evidence.mkdir(parents=True,exist_ok=True)
    (ROOT/'test-output/release-prep1/build-manifest.json' if a.preflight else evidence/'build-manifest.json').write_text(json.dumps({'output':str(output),'preflight':a.preflight,'icon_applied':icon.is_file() and (not a.preflight or bool(a.icon)),'files':manifest},indent=2),encoding='utf8')
    if not a.keep_work:
        # Only this successful attempt; failures retain their bounded diagnostic workspace.
        if not work.resolve().is_relative_to(work_root.resolve()):raise ValueError('Unexpected scratch directory')
        shutil.rmtree(work)
    print(json.dumps({'output':str(output),'preflight':a.preflight,'files':len(manifest)}));return 0
if __name__=='__main__':raise SystemExit(main())
