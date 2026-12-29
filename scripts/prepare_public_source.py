"""Create an allowlisted public source snapshot; never export private Git history."""
from pathlib import Path
import argparse,json,hashlib,shutil,zipfile,subprocess,re
ROOT=Path(__file__).resolve().parents[1]
PUBLIC_SCRIPTS = {
    'prepare_public_source.py', 'prepare_release.py', 'restore_dependencies.py',
    'fix_windows_bundle.py', 'run_isolated_test.py', 'build_release.ps1',
    'setup.ps1', 'run_dev.ps1', 'test.ps1', 'test_media.ps1', 'verify_media.py',
    'analyze_periodic_video_pacing.py', 'summarize_playback_uia_etw.py',
    'diagnose_wall_layout.py',
    'assemble_release.py',
}
PUBLIC_PACKAGING = {
    'entry_dev.py', 'entry_release.py', 'release_config.json',
    'requirements-release-lock.txt', 'native-dependencies.lock.json',
    'DEPENDENCIES.md', 'vidcoder-changes.json', 'vidcoder-changes.patch',
    'third-party-components.json', 'THIRD_PARTY_SOURCES.json',
}

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--bundle',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    bundle=args.bundle.resolve();dest=args.output.resolve()
    if not dest.is_relative_to(ROOT/'test-output') or dest.exists():raise ValueError('Use a new private test-output destination')
    selected=[]
    for folder in ('src','tests','scripts','packaging','vendor/VidCoder','tools/licenses'):
        for p in (ROOT/folder).rglob('*'):
            if not p.is_file():continue
            rel=p.relative_to(ROOT).as_posix()
            if folder == 'scripts' and p.name not in PUBLIC_SCRIPTS:continue
            if folder == 'packaging' and p.name not in PUBLIC_PACKAGING:continue
            if rel == 'tests/test_release_materials.py':continue
            if any(x in p.parts for x in ('__pycache__','.pytest_cache','obj','bin','.git','.vs')) or rel.startswith('scripts/experiments/'):continue
            if p.suffix.lower() in ('.exe','.dll','.pdb','.sqlite3','.db','.log','.pfx','.p12','.pem','.key','.zip','.7z'):continue
            selected.append(p)
    selected += [ROOT/n for n in ('LICENSE','pyproject.toml','.gitattributes','run-dev.cmd','download/ffmpeg-9.0.2-full_build/LICENSE','download/ffmpeg-9.0.2-full_build/README.txt')]
    for p in selected:
        rel=p.relative_to(ROOT);target=dest/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
    release_docs=dest/'docs/release';release_docs.mkdir(parents=True)
    shutil.copyfile(ROOT/'docs/release/THIRD_PARTY_NOTICES.md',release_docs/'THIRD_PARTY_NOTICES.md')
    shutil.copyfile(ROOT/'docs/release/RELEASE_NOTES_0.5.0.md',release_docs/'RELEASE_NOTES_0.5.0.md')
    # Use standalone instructions, excluding the private manual-test conversation.
    shutil.copyfile(ROOT/'docs/release/QUICK_START_PUBLIC.md',release_docs/'QUICK_START_PUBLIC.md')
    if (ROOT/'docs/release/PUBLIC_README.md').is_file():
        shutil.copyfile(ROOT/'docs/release/PUBLIC_README.md',release_docs/'PUBLIC_README.md')
    # All native build inputs are restored from the same matching runtime asset.
    lock=json.loads((ROOT/'packaging/native-dependencies.lock.json').read_text(encoding='utf8'));entries=[]
    with zipfile.ZipFile(bundle) as z:
        roots={n.split('/')[0] for n in z.namelist() if '/' in n};assert len(roots)==1;prefix=next(iter(roots))
        names=set(z.namelist())
        for item in lock['files']:
            row=dict(item);path=row['path'];local=dest/path
            if local.is_file():row.update(management='git',sha256=sha(local),bytes=local.stat().st_size);row.pop('member',None)
            else:
                if 'member' in row:rel='/'.join(row['member'].split('/')[1:])
                elif path.startswith('vendor/VidCoder/Lib/'):rel='tools/vidcoder-taskflow-delivery/'+Path(path).name
                else:rel=path
                member=prefix+'/'+rel
                if member not in names:raise ValueError('Missing input: '+path+' from '+member)
                data=z.read(member);row.update(management='rc-bundle',member=member,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
            entries.append(row)
    candidate_version=prefix.removeprefix('VideoWorkbench-')
    lock['files']=entries;lock['candidate_version']=candidate_version;lock['versions']['source_default_ffmpeg_ffprobe']=lock['versions']['release_ffmpeg_ffprobe'];lock['archive']={'relative_hint':bundle.name,'sha256':sha(bundle),'bytes':bundle.stat().st_size,'policy':'Download the matching runtime ZIP from this version release; validate before restoring.'}
    (dest/'packaging/native-dependencies.lock.json').write_text(json.dumps(lock,indent=2),encoding='utf8')
    (dest/'packaging/DEPENDENCIES.md').write_text('''# Build dependencies\n\nUse Python 3.11 on Windows x64. Install packaging/requirements-release-lock.txt in a virtual environment. Download the matching runtime ZIP from the same release; then run `python scripts/restore_dependencies.py --bundle <runtime.zip>`. This restores exact native inputs without a private historical archive. The public development tools use the same FFmpeg as the release.\n\nTo rebuild modified VidCoder, use vendor/VidCoder sources and its GPL license, the .NET SDK required by its target, Directory.Packages.props, and the corresponding HandBrake source/build materials. Runtime restoration and rebuilding every upstream binary are distinct operations.\n''',encoding='utf8')
    (dest/'README.md').write_text('''# VideoWorkbench\n\nWindows x64 video asset, playback, comparison and compression workspace. Author: JUN. Contact: donaju1222@gmail.com.\n\nThis source snapshot is being prepared for 0.5.0 RC7; public binary distribution is pending completion of corresponding third-party build/source materials.\n\n## Run\n\nExtract the complete matching Windows runtime ZIP, keep `_internal` and `tools`, and run VideoWorkbench.exe. Python and the .NET SDK are not needed to use the runtime.\n\n## Build\n\n1. Create a Python 3.11 virtual environment.\n2. Install `packaging/requirements-release-lock.txt`, then `pip install -e . --no-deps`.\n3. Run `python scripts/restore_dependencies.py --bundle <matching-runtime.zip>`.\n4. Use `run-dev.cmd` for an isolated development library; build with `python scripts/prepare_release.py --candidate rc8`.\n\nNative dependency restoration is pinned to the same runtime asset, not a private old ZIP. See packaging/DEPENDENCIES.md.\n\n## Tests\n\nProduct regression sources are in tests/. Start with test_tool_recovery.py, test_domain.py, test_default_sort.py, test_catalog_retry.py and the Library groups. Optional native/GUI integrations require a Windows session and matching tools. Not all historical broad-suite failures are closed.\n\n## Licenses\n\nSelf-authored code: MIT (LICENSE). VidCoder and third-party components keep their own licenses. Corresponding third-party source archives, checksums and notices accompany the release materials; MIT does not replace those licenses. Private databases, logs, test outputs, maintenance records and the original local Git history are excluded from this snapshot.\n''',encoding='utf8')
    # Restoring dependencies must not make native runtime payloads publishable in Git.
    ignored = ['.venv/', '__pycache__/', '.pytest_cache/', '*.egg-info/', 'build/',
               'dist/', 'test-output/', 'local-data/', '**/bin/', '**/obj/',
               '/tools/github-cli/']
    ignored += ['/' + row['path'] for row in entries if row['management'] == 'rc-bundle']
    (dest/'.gitignore').write_text('\n'.join(dict.fromkeys(ignored))+'\n',encoding='utf8')
    readme=dest/'README.md'
    public_readme=ROOT/'docs/release/PUBLIC_README.md'
    if public_readme.is_file():
        readme.write_text(public_readme.read_text(encoding='utf8'),encoding='utf8')
    else:
        build_command='python scripts/prepare_release.py'
        if '-rc' in candidate_version:build_command+=' --candidate '+candidate_version.split('-')[-1]
        readme.write_text(readme.read_text(encoding='utf8').replace('RC7',candidate_version).replace('python scripts/prepare_release.py --candidate rc8',build_command),encoding='utf8')
    findings=[]
    for p in dest.rglob('*'):
        if not p.is_file() or p.suffix.lower() not in ('.py','.cs','.json','.md','.txt','.toml','.ps1','.props','.targets','.xml','.yml','.yaml'):continue
        text=p.read_text(encoding='utf-8-sig',errors='replace')
        for rule,pattern in [('private-key',r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),('github-token',r'gh[pousr]_[A-Za-z0-9]{30,}'),('aws-access-id',r'AKIA[0-9A-Z]{16}')]:
            if re.search(pattern,text):findings.append({'path':p.relative_to(dest).as_posix(),'rule':rule})
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    snapshot={'source_commit':commit,
              'source_dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),
              'files_sha256':{p.relative_to(dest).as_posix():sha(p) for p in dest.rglob('*') if p.is_file()}}
    (dest/'packaging/source-snapshot.json').write_text(json.dumps(snapshot,indent=2)+'\n',encoding='utf8')
    result={'output':str(dest),'files':sum(p.is_file() for p in dest.rglob('*')),'source_commit':commit,'secret_pattern_findings':findings,'native_inputs':len(entries),'dependency_bundle_sha256':lock['archive']['sha256']}
    (dest.parent/'public-source-check.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result));return bool(findings)

if __name__=='__main__':raise SystemExit(main())
