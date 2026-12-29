"""Display-only support gate for the existing VidCoder profile passthrough.
No profile mutation, encoder selection, or fallback. Unknown capabilities stay hidden.
"""
import math

def assess(profile,encoders):
    if not isinstance(profile,dict) or not profile:return '未支持','原生profile缺失'
    code=profile.get('VideoEncoder');info=encoders.get(code)
    if info is None:return '未支持','当前宿主未向工作台开放该编码器：'+str(code)
    if code not in ('x264','x265','vce_h264','vce_h265'):return '尚未确认','编码器不在现有桥接核实范围'
    if profile.get('ContainerName') not in ('av_mp4','av_mkv'):return '尚未确认','当前工作台容器映射尚未核实'
    mode=profile.get('VideoEncodeRateType')
    if type(mode) is not int or mode not in (0,1,2):return '未支持','无法准确映射原生码率模式'
    preset=profile.get('VideoPreset')
    if preset and preset not in (info.get('presets') or []):return '尚未确认','宿主未确认该速度预设'
    try:
        if mode==2:
            q=info.get('quality',{});value=float(profile['Quality'])
            if not math.isfinite(value) or not float(q['Low'])<=value<=float(q['High']):return '未支持','质量数值不在宿主报告范围'
        elif float(profile['TargetSize' if mode==0 else 'VideoBitrate'])<=0:return '未支持','目标大小或码率无效'
        if mode!=2 and profile.get('MultiPass') and not info.get('multipass'):return '未支持','宿主不支持该模式的多遍编码，当前适配会丢弃该要求'
    except (KeyError,ValueError,TypeError):return '尚未确认','关键码率/质量元数据不足'
    audio=profile.get('AudioEncodings')
    if not isinstance(audio,list):return '尚未确认','音频模板格式未确认'
    if any(not isinstance(a,dict) or a.get('Encoder') not in ('av_aac','copy','copy:ac3') for a in audio):return '尚未确认','音频编码模板超出此次已核实范围'
    if profile.get('AudioEncoderFallback') not in (None,'','av_aac','none'):return '尚未确认','音频后备编码器超出此次已核实范围'
    return '已支持','完整VCProfile透传及原生编码工厂已核对；实际输出仍取决于输入轨道/设备能力'
