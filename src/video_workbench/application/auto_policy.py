"""Specification planning only; all scaling/rate conversion is done by FFmpeg filters."""
import json,subprocess,math
from fractions import Fraction
DEFAULT={'type':'quality','encoder':'libx264','preset':'medium','min_vmaf':88,'max_encoded_percent':80}
POLICY={'version':1,'max_width':1920,'max_height':1080,'max_fps':60,'require_smaller':True}
def specifications(policy):
    p=POLICY if policy is None else policy
    resolution=p.get('resolution','1080p' if p.get('scale',True) else 'source')
    fps=p.get('frame_rate','60' if p.get('fps',True) else 'source')
    if resolution not in ('source','1080p','720p') or fps not in ('source','60','30'):raise ValueError('自动输出规格策略无效')
    return resolution,fps

def prepare(source,ffprobe,policy=None):
    policy=POLICY if policy is None else policy
    def probe(extra):
        p=subprocess.run([ffprobe,'-v','error',*extra,'-of','json',str(source)],capture_output=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if p.returncode:raise ValueError(p.stderr.decode('utf8','replace')[-600:])
        return json.loads(p.stdout)
    info=probe(['-show_streams','-show_format']);v=next(s for s in info['streams'] if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic'))
    w,h=int(v['width']),int(v['height'])
    try:sar=float(Fraction(v.get('sample_aspect_ratio','1:1').replace(':','/')))
    except (ValueError,ZeroDivisionError):sar=1
    if sar<=0:sar=1
    dw,dh=w*sar,h;rotation=next((float(x['rotation']) for x in v.get('side_data_list',[]) if 'rotation' in x),float(v.get('tags',{}).get('rotate',0)))
    if abs(rotation/90-round(rotation/90))>.001:raise ValueError('自动规格暂不支持非90度旋转，请手动处理')
    if round(rotation)%180:dw,dh=dh,dw
    resolution,fps_limit=specifications(policy)
    limit=(1280,720) if resolution=='720p' else (1920,1080)
    bound=limit[::-1] if dh>dw else limit;factor=min(1,bound[0]/dw,bound[1]/dh);filters=[]
    target=None
    if factor<1 and resolution!='source':
        target=(max(2,math.floor(dw*factor/2)*2),max(2,math.floor(dh*factor/2)*2));filters+=['scale='+str(target[0])+':'+str(target[1])+':flags=lanczos','setsar=1']
    elif w%2 or h%2:filters.append('pad=ceil(iw/2)*2:ceil(ih/2)*2')
    def rate(key):
        try:return float(Fraction(v.get(key,'0/0')))
        except (ValueError,ZeroDivisionError):return 0
    avg,nominal=rate('avg_frame_rate'),rate('r_frame_rate')
    sample=probe(['-select_streams','v:0','-read_intervals','%+5','-show_entries','frame=best_effort_timestamp_time'])
    pts=[float(f['best_effort_timestamp_time']) for f in sample.get('frames',[]) if 'best_effort_timestamp_time' in f];steps=[b-a for a,b in zip(pts,pts[1:]) if b>a]
    try:precision=max(.0002,float(Fraction(v.get('time_base','1/1000000'))))
    except (ValueError,ZeroDivisionError):precision=.0002
    uniform=avg>0 and abs(avg-nominal)<.001 and steps and all(abs(t-1/avg)<=precision+0.000001 for t in steps)
    if fps_limit!='source' and uniform and avg>int(fps_limit)+.001:filters.append('fps='+fps_limit)
    elif fps_limit!='source' and not uniform:filters.append("select='isnan(prev_selected_t)+gte(t-prev_selected_t,1/"+fps_limit+"-0.000001)'")
    vf=','.join(filters)
    return {'filter':vf,'reference_filter':vf,'target':target,'source_size':[w,h],'sar':sar,'rotation':rotation,'avg_fps':avg,'r_fps':nominal,'sample_uniform':bool(uniform),'fps_mode':'vfr','specifications':[resolution,fps_limit],'compatibility':[v.get('pix_fmt'),'hdr' if v.get('color_transfer') in ('smpte2084','arib-std-b67') else 'sdr',v.get('color_primaries'),v.get('color_space')]}
