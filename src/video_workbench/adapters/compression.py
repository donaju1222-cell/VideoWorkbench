"""Narrow ab-av1 command adapter; never accepts the final destination as output."""
from pathlib import Path
from video_workbench.domain.contracts import ENCODERS


def command(executable, source, temporary_output, config):
    source = Path(source).resolve(strict=True)
    output = Path(temporary_output).resolve()
    if output == source or output.exists():
        raise ValueError('编码暂存目标必须是未占用的新文件')
    kind = config.get('type', 'fixed')
    if kind == 'target_size':
        raise ValueError('目标体积模式尚未接入：预测比例不能保证最终体积')
    if kind == 'quality' and config.get('_shared_crf_mode'):
        from video_workbench.application.shared_crf import encode_command
        return encode_command(executable,source,output,config)
    if kind == 'quality':
        if config.get('_auto_config_v'):
            from video_workbench.application.auto_configs import validate
            reason=validate(config)
            if reason:raise ValueError(reason)
            args=[str(executable),'auto-encode','-i',str(source),'-o',str(output),'--verify','--fail-fast','--cache','false','--temp-dir',str(output.parent)]
            if not config.get('_native_defaults'):
                for key,flag in [('encoder','-e'),('preset','--preset'),('min_vmaf','--min-vmaf'),('max_encoded_percent','--max-encoded-percent')]:args += [flag,str(config[key])]
        else:
            encoder = config.get('encoder','libx264')
            if encoder not in ('libx264','libx265') or config.get('preset','medium') not in ENCODERS[encoder]['presets']:
                raise ValueError('B 仅支持已验证的软件编码器及其预设')
            # Require an explicit metric until product levels have a verified mapping.
            score = config.get('min_vmaf', {'最高保护': 97, '均衡保护': 95, '允许轻微损失': 90}.get(config.get('level')))
            if not isinstance(score, (int, float)) or not 0 < score <= 100:
                raise ValueError('质量等级尚未映射到经过验证的 VMAF 目标')
            args = [str(executable), 'auto-encode', '-i', str(source), '-o', str(output),
                    '-e', config.get('encoder','libx264'), '--preset', config.get('preset','medium'), '--min-vmaf', str(score),
                    '--max-encoded-percent', str(config.get('max_encoded_percent',100)), '--verify', '--fail-fast',
                    '--cache', 'false', '--temp-dir', str(output.parent)]
        if config.get('_auto_policy'):
            plan=config.get('_auto_plan')
            if plan is None:raise ValueError('新自动任务缺少媒体规格计划')
            if plan['filter']:args+=['--vfilter',plan['filter'],'--reference-vfilter',plan['reference_filter']]
            if not config.get('_native_defaults'):args+=['--vmaf-fps','0','--vmaf-scale','none','--enc','fps_mode=vfr']
        return args
    if kind != 'fixed':
        raise ValueError('不支持的任务策略')
    params = config.get('parameters', config)
    encoder = params.get('encoder', 'libx264')
    if encoder not in ENCODERS:
        raise ValueError('未支持的编码器')
    cap = ENCODERS[encoder]
    quality = params.get('quality', 23)
    preset = str(params.get('preset', 'medium'))
    if not isinstance(quality, (int, float)) or not cap['quality'][0] <= quality <= cap['quality'][1]:
        raise ValueError('质量参数越界')
    if preset not in cap['presets']:
        raise ValueError('速度预设不适用于编码器')
    container = params.get('container', 'mp4')
    if container not in ('mp4', 'mkv', 'webm') or output.suffix != '.' + container:
        raise ValueError('容器与暂存文件后缀不一致')
    if container == 'webm' and encoder != 'libsvtav1':
        raise ValueError('WebM 不支持当前编码器')
    args = [str(executable), 'encode', '-i', str(source), '-o', str(output),
            '-e', encoder, '--preset', preset, '--crf', str(quality), '--verify', '--fail-fast']
    from video_workbench.application.auxiliary import video_filters
    filters = video_filters(params)
    if filters:
        args += ['--vfilter', filters]
    for key, flag in [('audio', 'an'), ('subtitles', 'sn')]:
        value = params.get(key, '保留')
        if value not in ('保留', '移除'):
            raise ValueError('不支持的音轨或字幕策略')
        if value == '移除':
            args += ['--enc', flag]
    return args


def search_command(executable,source,temporary,config):
    from copy import deepcopy
    normal=deepcopy(config);normal.pop('_shared_crf_mode',None);normal.pop('_shared_crf',None)
    args=command(executable,source,Path(temporary)/'search-not-output.mkv',normal)
    i=args.index('-o');args=args[:i]+args[i+2:];args[1]='crf-search'
    return [x for x in args if x not in ('--verify','--fail-fast')]+['--stdout-format','json']
