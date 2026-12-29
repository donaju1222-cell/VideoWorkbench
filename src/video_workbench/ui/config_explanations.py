"""Read-only presentation of existing effective configurations; never edits a profile."""
import json
from video_workbench.application.auto_configs import effective
from video_workbench.application.auto_policy import POLICY

def automatic(c):
 if c.get('type') not in ('quality','gpu_fixed'):return '历史配置（保留原值）','历史策略不通过当前自动配置编辑器重新定义。'
 e=effective(c);gpu=c.get('type')=='gpu_fixed';p=c.get('_auto_policy') or {}
 parts=[str(e.get('encoder','未设置')),str(e.get('preset','未设置'))]
 if gpu:parts += [f"平均码率上限 {c.get('max_bitrate','未设置')} kbps（非固定文件体积）",'不执行CRF/VMAF搜索']
 else:parts += [f"自动CRF搜索 · VMAF目标 ≥ {e['min_vmaf']}",f"采样预计体积 ≤ 原片 {e['max_encoded_percent']}%"]
 from video_workbench.application.auto_policy import specifications
 resolution,limit=specifications(p)
 scale=gpu or bool(p) and resolution!='source';fps=gpu or bool(p) and limit!='source'
 bounds=(1280,720) if resolution=='720p' and not gpu else (1920,1080)
 parts += [f"尺寸上限 {bounds[0]}×{bounds[1]}（竖屏对调，不放大）" if scale else '跟随原视频分辨率',f"帧率上限 {60 if gpu else limit}fps" if fps else '跟随原视频帧率']
 if c.get('_shared_crf_mode'):parts.insert(0,'指定参照分别寻优 · 算术平均CRF')
 details=[' · '.join(parts),'VMAF是客观画质指标，不等于主观无损；软件方案在指定编码配置下搜索CRF，不跨编码器全局寻优。' if not gpu else 'AMD原生固定码率路径；不自动切换CPU，不提供VMAF搜索保证。','采样预计体积门槛不保证最终文件比例；音轨、字幕和封装会影响最终大小。' if not gpu else '码率上限不等于所有素材都会明显缩小。','保留原有输出完整性检查。'+('ab-av1启用--verify和--fail-fast。' if not gpu else '通过原生宿主及既有结果检查。')]
 if p.get('require_smaller'):details.append('完整输出不小于原片时标记无收益跳过，不发布该结果；不因此删除原片。')
 else:details.append('当前配置没有启用实际体积必须小于原片的保护。')
 details.append('失败不发布无效输出，保留原有诊断和安全输出流程。规格参数以现有执行实现为准，不是全局最优保证。')
 if c.get('_shared_crf_mode'):details.insert(0,'参照视频属于当前批次：每个参照分别搜索CRF，取算术平均供整个批次使用，可减少其他成员重复搜索。不保证逐条达到目标VMAF或预计体积。请在批次成员列表中勾选并设为参照；不自动使用第一条。')
 summary=' · '.join(parts)
 if c.get('_shared_crf_mode'):summary=f"H.265 · {e['preset']} · 参照平均 CRF · VMAF目标 {e['min_vmaf']}\n"+('跟随原分辨率' if not scale else '最高'+resolution)+' / '+('原帧率' if not fps else limit+'fps')+'；不保证逐片画质'
 return summary,'\n'.join(details)

def manual(profile):
 if not profile:return '等待原生预设读取','没有可用于说明的原生配置。'
 mode=profile.get('VideoEncodeRateType');rate=f"RF/CQ {profile.get('Quality','未设置')}" if mode==2 else f"平均码率 {profile.get('VideoBitrate','未设置')} kbps" if mode==1 else f"目标大小预算 {profile.get('TargetSize','未设置')} MiB" if mode==0 else '原生质量模式未确认'
 w,h=profile.get('Width',0),profile.get('Height',0);fps=profile.get('Framerate',0)
 summary=' · '.join([str(profile.get('VideoEncoder','未设置')),str(profile.get('VideoPreset','由原生配置控制')),rate,f"尺寸字段 {w or '原生'}×{h or '原生'}",f"{'固定' if profile.get('ConstantFramerate') else '峰值'}帧率 {fps}" if fps else '原片帧率',str(profile.get('ContainerName','原生容器'))])
 detail=summary+'\n尺寸是否限制或主动调整取决于原生SizingMode/ScalingMode，不按预设名称猜测。设备名称表示兼容目标，不保证任意设备/输入均可用。未编辑的音频、滤镜、裁切等保留原生模板。轨道选择另由Picker控制；空Picker不保证全部音轨/字幕均保留。\n'+json.dumps({k:profile[k] for k in ['SizingMode','ScalingMode','AudioEncodings','AudioEncoderFallback','VideoProfile','VideoLevel','VideoOptions'] if k in profile},ensure_ascii=False)
 return summary,detail
