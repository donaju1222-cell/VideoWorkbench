"""Assemble the public ZIP/source assets from an already built release directory."""
from pathlib import Path
import argparse,hashlib,json,shutil,subprocess,sys,zipfile

ROOT=Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def write_zip(path,entries,compression):
    with zipfile.ZipFile(path,'x',compression,compresslevel=1 if compression==zipfile.ZIP_DEFLATED else None) as archive:
        for source,name in entries:archive.write(source,name)
    with zipfile.ZipFile(path) as archive:
        bad=archive.testzip()
        if bad:raise ValueError('Archive CRC error: '+bad)
    return {'file':path.name,'bytes':path.stat().st_size,'sha256':sha(path)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();runtime=args.runtime.resolve();out=args.output.resolve()
    if not runtime.is_relative_to(ROOT/'dist') or not (runtime/'VideoWorkbench.exe').is_file():raise ValueError('Use a built runtime under dist/')
    if not out.is_relative_to(ROOT/'dist') or out.exists():raise ValueError('Use a new release directory under dist/')
    version=json.loads((ROOT/'packaging/release_config.json').read_text(encoding='utf8'))['version']
    tag='v'+version;out.mkdir(parents=True)
    evidence=ROOT/'test-output/publish-ready';evidence.mkdir(parents=True,exist_ok=True)
    assets=[]
    runtime_zip=out/f'VideoWorkbench-{version}-win-x64.zip'
    runtime_files=sorted(p for p in runtime.rglob('*') if p.is_file())
    assets.append(write_zip(runtime_zip,[(p,runtime.name+'/'+p.relative_to(runtime).as_posix()) for p in runtime_files],zipfile.ZIP_DEFLATED))
    export=evidence/'public-source'
    subprocess.run([sys.executable,str(ROOT/'scripts/prepare_public_source.py'),'--bundle',str(runtime_zip),'--output',str(export)],cwd=ROOT,check=True)
    lock=json.loads((export/'packaging/native-dependencies.lock.json').read_text(encoding='utf8'))
    with zipfile.ZipFile(runtime_zip) as archive:
        for row in lock['files']:
            if row['management']=='rc-bundle':
                info=archive.getinfo(row['member'])
                if info.file_size!=row['bytes']:raise ValueError('Native input size differs: '+row['path'])
            elif sha(export/row['path'])!=row['sha256']:raise ValueError('Source input differs: '+row['path'])
    snapshot=json.loads((export/'packaging/source-snapshot.json').read_text(encoding='utf8'))
    source_names=sorted(snapshot['files_sha256'])+['packaging/source-snapshot.json']
    assets.append(write_zip(out/f'VideoWorkbench-{version}-source.zip',[(export/name,f'VideoWorkbench-{version}-source/'+name) for name in source_names],zipfile.ZIP_DEFLATED))
    index=json.loads((ROOT/'packaging/THIRD_PARTY_SOURCES.json').read_text(encoding='utf8'))
    source_paths=sorted({row['file'] for row in index['sources']})
    entries=[(ROOT/name,name) for name in source_paths]
    entries += [(ROOT/'packaging/THIRD_PARTY_SOURCES.json','SOURCE_INDEX.json'),
                (ROOT/'docs/release/THIRD_PARTY_NOTICES.md','THIRD_PARTY_NOTICES.md')]
    assets.append(write_zip(out/f'VideoWorkbench-{version}-third-party-sources.zip',entries,zipfile.ZIP_STORED))
    sums=out/'SHA256SUMS.txt'
    sums.write_text(''.join(row['sha256']+'  '+row['file']+'\n' for row in assets),encoding='ascii')
    assets.append({'file':sums.name,'bytes':sums.stat().st_size,'sha256':sha(sums)})
    shutil.copyfile(ROOT/'docs/release/RELEASE_NOTES_0.5.0.md',out/'RELEASE_NOTES.md')
    result={'version':version,'tag':tag,'owner':'donaju1222-cell','repository':'VideoWorkbench',
            'state':'ready','published':False,'assets':assets,
            'source_worktree':'worktrees/public-release','source_export':export.relative_to(ROOT).as_posix(),
            'runtime_directory':runtime.relative_to(ROOT).as_posix(),
            'notice_policy':'Component-level notices, retained upstream licenses and existing source assets; no upstream contact or recursive provenance gate.'}
    (out/'release.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    (evidence/'assets.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'output':str(out),'state':'ready','runtime_files':len(runtime_files),'source_files':len(source_names),'third_party_archives':len(source_paths),'native_inputs':len(lock['files']),'assets':assets}),flush=True)


if __name__=='__main__':main()
