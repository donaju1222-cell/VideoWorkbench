"""Extension candidates plus fingerprint-bound evidence; never reads files on a GUI query."""
from pathlib import Path
import os,re
VIDEO={'.mp4','.mkv','.mov','.avi','.webm','.m4v','.ts','.mts','.wmv','.flv','.mpeg','.mpg'}
IMAGE={'.jpg','.jpeg','.png','.bmp','.gif','.webp','.tif','.tiff','.avif','.heic'}
AUDIO={'.aac','.m4a','.wav','.flac','.mp3','.ac3','.opus','.ogg'}
SUBTITLE={'.srt','.ass','.ssa','.vtt','.sub','.idx'}
EVIDENCE_KEY='_classification'

def is_ambiguous(path):
    p=Path(path)
    return p.suffix.lower()=='.ts' and not p.name.lower().endswith('.d.ts')

def fingerprint(path,size,mtime):
    return [os.path.normcase(os.path.abspath(str(path))),size,mtime]

def current_evidence(path,metadata,size,mtime):
    evidence=(metadata or {}).get(EVIDENCE_KEY,{})
    return evidence if isinstance(evidence,dict) and evidence.get('version')==1 and evidence.get('evidence') in ('ffprobe-video','ffprobe-audio','typescript-text','unconfirmed') and evidence.get('fingerprint')==fingerprint(path,size,mtime) else None

def stream_kind(metadata):
    streams=(metadata or {}).get('streams',[]) or []
    if not isinstance(streams,(list,tuple)):return 'unknown'
    streams=[s for s in streams if isinstance(s,dict)]
    if any(s.get('codec_type')=='video' and not (s.get('disposition') or {}).get('attached_pic') for s in streams):return 'video'
    if any(s.get('codec_type')=='audio' for s in streams):return 'audio'
    return 'unknown'

def classify(path,metadata=None,size=None,mtime=None):
    p=Path(path)
    if p.name.lower().endswith(('.d.ts','.d.mts','.d.cts')):return 'other'
    if is_ambiguous(path):
        metadata=metadata or {}
        if EVIDENCE_KEY in metadata:
            evidence=current_evidence(path,metadata,size,mtime)
            if not evidence:return 'unknown'
            reason=evidence.get('evidence')
            if reason=='typescript-text':return 'other'
            kind=stream_kind(metadata)
            return kind if reason=='ffprobe-'+kind and kind in ('video','audio') else 'unknown'
        # Legacy probe metadata belongs to the indexed path/size/mtime; normal
        # import/refresh/relocation already discards it when that identity changes.
        return stream_kind(metadata)
    suffix=p.suffix.lower()
    return next((kind for kind,extensions in [('video',VIDEO),('image',IMAGE),('audio',AUDIO),('subtitle',SUBTITLE)] if suffix in extensions),'other')

def asset_kind(asset):
    return classify(asset.path,asset.metadata,asset.size,asset.mtime)

def needs_classification(asset):
    return is_ambiguous(asset.path) and asset_kind(asset)=='unknown' and not current_evidence(asset.path,asset.metadata,asset.size,asset.mtime)

def analysis_candidate(asset):
    return asset.kind in ('video','image') or (is_ambiguous(asset.path) and asset.kind=='unknown')

def with_evidence(asset,metadata,evidence):
    sources=asset.metadata.get('_classification_batches',[])
    return {**metadata,**({'_classification_batches':list(sources)} if sources else {}),EVIDENCE_KEY:{'version':1,'fingerprint':fingerprint(asset.path,asset.size,asset.mtime),'evidence':evidence}}

# This is a conservative text-evidence recognizer, not a TypeScript parser.
# Ambiguous/untyped text is deliberately left unknown. Bounded I/O runs only
# inside the analysis worker, after a probe has failed to establish media streams.
def typescript_source(path):
    try:
        with open(path,'rb') as handle:raw=handle.read(65536)
        text=raw.decode('utf-8-sig')
    except (OSError,UnicodeError):return False
    if not text or any(ord(c)<32 and c not in '\r\n\t' for c in text):return False
    code=re.sub(r'/\*.*?\*/|//[^\r\n]*|\x27(?:\\.|[^\x27\\])*\x27|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`',' ',text,flags=re.S)
    identifier=r'[A-Za-z_$][\w$]*'
    declaration=bool(re.search(r'\b(?:interface|type)\s+'+identifier+r'(?:\s*<[^>\n]+>)?\s*(?:extends\s+[^\n{]+)?[={]',code))
    binding=bool(re.search(r'\b(?:const|let|var|readonly|public|private|protected)\s+'+identifier+r'\s*[?!]?\s*:\s*'+identifier,code))
    function=bool(re.search(r'\bfunction\s+'+identifier+r'\s*\([^)]*:\s*'+identifier+r'[^)]*\)\s*(?::[^\n{]+)?\s*\{',code))
    module=bool(re.search(r'\bexport\s+(?:default\s+)?(?:interface|type|function|class|enum|const|let)\b',code))
    return (module and (declaration or binding or function)) or (declaration and (binding or function))
