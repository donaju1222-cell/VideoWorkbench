"""Fixed GPU rules, executed exclusively by the existing native host."""
from copy import deepcopy
import json,subprocess,math
from fractions import Fraction
GPU={'type':'gpu_fixed','_auto_config_v':1,'_profile_name':'GPU 快速省空间 · AMD H.265','encoder':'vce_h265','preset':'quality','max_bitrate':2500,'_auto_policy':{'require_smaller':True}}
def freeze(s,c):
 if c.get('encoder')!='vce_h265' or c.get('preset')!='quality' or c.get('max_bitrate')!=2500:raise ValueError('GPU固定规则不合法')
 catalog=getattr(s,'native_catalog',{});enc=next((e for e in catalog.get('encoders',[]) if e['name']=='vce_h265'),None)
 if not enc or 'quality' not in enc.get('presets',[]):raise ValueError('原生AMD H.265 / quality不可用，不会切换CPU')
 preset=next((p for p in catalog.get('presets',[]) if p.get('profile')),None)
 if not preset:raise ValueError('缺少原生预设模板')
 result=deepcopy(c);profile=deepcopy(preset['profile']);profile.update(VideoEncoder='vce_h265',VideoPreset='quality',VideoProfile='auto',VideoLevel='auto',VideoOptions=None,VideoTunes=[],VideoEncodeRateType=1,VideoBitrate=2500,MultiPass=False,TwoPass=False,Framerate=60,ConstantFramerate=False,SizingMode=0,ScalingMode=0,ContainerName='av_mp4',CroppingType=2,Cropping={'Top':0,'Bottom':0,'Left':0,'Right':0},UseAnamorphic=False)
 result.update(native_profile=profile,native_preset=preset['name'],native_picker={'AudioSelectionMode':2,'SubtitleSelectionMode':3,'PassThroughMetadata':True,'SourceFileRemoval':0,'PostEncodeActionEnabled':False},container='mp4');return result
def rate(value):
 try:return float(Fraction(value or '0/1'))
 except (ValueError,ZeroDivisionError):return 0
def prepare(source,probe,config):
 p=subprocess.run([probe,'-v','error','-show_streams','-of','json',str(source)],capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
 if p.returncode:raise ValueError(p.stderr.decode('utf8','replace')[-400:])
 v=next(v for v in json.loads(p.stdout)['streams'] if v.get('codec_type')=='video' and not v.get('disposition',{}).get('attached_pic'))
 sar=Fraction(v.get('sample_aspect_ratio','1:1').replace(':','/')) if v.get('sample_aspect_ratio') not in (None,'N/A','0:1') else Fraction(1)
 rotation=next((float(x['rotation']) for x in v.get('side_data_list',[]) if 'rotation' in x),0)
 if abs(rotation/90-round(rotation/90))>.001:raise ValueError('GPU规则暂不支持非90度旋转')
 w,h=v['width']*float(sar),v['height']
 if rotation%360:raise ValueError('GPU自动方案暂未完成带旋转标记素材的原生方向验证，未提交编码；可用手动模式处理')
 if round(rotation)%180:w,h=h,w
 bw,bh=(1080,1920) if h>w else (1920,1080);bitrate=int(v.get('bit_rate','0') or 0);fps=rate(v.get('avg_frame_rate'));nominal=rate(v.get('r_frame_rate'))
 # Skip only when both frame-rate metadata bounds are known; unknown/VFR is not assumed compliant.
 skip=w<=bw and h<=bh and 0<fps<=60 and 0<nominal<=60 and 0<bitrate<=2500000
 if 0<bitrate<1000 and not skip:raise ValueError('视频流码率低于原生ABR最小1kbps，未提高码率编码')
 c=deepcopy(config);c['native_profile'].update(Width=bw,Height=bh,VideoBitrate=max(1,min(2500,math.floor(bitrate/1000))) if bitrate>0 else 2500)
 c['_gpu_plan']={'display_size':[w,h],'rotation':rotation,'video_bitrate':bitrate or None,'target_kbps':c['native_profile']['VideoBitrate'],'unknown_bitrate_rule':'仅使用视频流bit_rate；未知采用2500目标但不跳过，最终真实字节收益保护','skip':skip}
 return {'config':c,'skip':skip}
