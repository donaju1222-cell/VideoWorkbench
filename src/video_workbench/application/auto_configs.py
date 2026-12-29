"""Named automatic profiles; safety flags are not user options."""
from copy import deepcopy
from video_workbench.application.auto_policy import DEFAULT,POLICY
PRESETS={e:['ultrafast','superfast','veryfast','faster','fast','medium','slow','slower','veryslow'] for e in ('libx264','libx265')}
PRESETS['libsvtav1']=[str(i) for i in range(14)]
NATIVE={'type':'quality','_auto_config_v':1,'_native_defaults':True,'_profile_name':'原生 AV1 · ab-av1','_auto_policy':{'require_smaller':True,'scale':False,'fps':False}}
DAILY=dict(deepcopy(DEFAULT),_auto_config_v=1,_profile_name='优化省空间 · x264',_auto_policy=deepcopy(POLICY))
from video_workbench.application.gpu_auto import GPU
SHARED=dict(deepcopy(DAILY),encoder='libx265',_profile_name='相似视频 · H.265 共享寻优',_shared_crf_mode=True,_auto_policy={'version':2,'resolution':'source','frame_rate':'source','scale':False,'fps':False,'require_smaller':True})
BUILTINS={'native':NATIVE,'daily':DAILY,'gpu':GPU,'shared':SHARED}
def effective(c):
 if c.get('type')=='gpu_fixed':return dict(c,min_vmaf='不搜索',max_encoded_percent='真实净收益检查')
 if c.get('_native_defaults'):return {'encoder':'libsvtav1','preset':'8','min_vmaf':95,'max_encoded_percent':80}
 return dict(c,encoder=c.get('encoder','libx264'),preset=c.get('preset','medium'),min_vmaf=c.get('min_vmaf',{'最高保护':97,'均衡保护':95,'允许轻微损失':90}.get(c.get('level'),88)),max_encoded_percent=c.get('max_encoded_percent',80))
def validate(c):
 if c.get('_shared_crf_mode') and (c.get('encoder')!='libx265' or c.get('_native_defaults')):return '共享寻优仅使用软件libx265配置'
 from video_workbench.application.auto_policy import specifications
 try:specifications(c.get('_auto_policy'))
 except (ValueError,TypeError,AttributeError):return '自动输出规格无效'
 if c.get('type')=='gpu_fixed':return '' if c.get('encoder')=='vce_h265' and c.get('preset')=='quality' and c.get('max_bitrate')==2500 else 'GPU固定规则不合法'
 if c.get('type')!='quality':return '旧A/C策略仅供历史保留，请显式选择新自动配置'
 e=effective(c)
 if e['encoder'] not in PRESETS:return '不支持的自动编码器'
 if str(e['preset']) not in PRESETS[e['encoder']]:return '速度预设与编码器不兼容'
 try:
  if not 0<float(e['min_vmaf'])<=100 or not 0<float(e['max_encoded_percent'])<=1000:return '画质或预计体积限制超出范围'
 except (ValueError,TypeError):return '画质或预计体积限制必须为数字'
 return ''
def describe(c):
 if c.get('type')=='gpu_fixed':return c.get('_profile_name','GPU')+' · vce_h265 / quality · ABR≤2500kbps · 最高1080p/60PFR · 无质量搜索'
 if c.get('type')!='quality':return '历史策略：'+str(c)
 from video_workbench.application.auto_policy import specifications
 e=effective(c);p=c.get('_auto_policy',POLICY)
 return f"{c.get('_profile_name','历史/未命名配置')} · {e['encoder']} / {e['preset']} · VMAF {e['min_vmaf']} · 预测 {e['max_encoded_percent']}% · "+({'source':'原尺寸','1080p':'最高1080p','720p':'最高720p'}[specifications(p)[0]])+' / '+('原帧率' if specifications(p)[1]=='source' else '最高'+specifications(p)[1]+'fps')
