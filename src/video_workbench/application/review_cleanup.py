"""Review-specific safety gate; Shell and action records remain shared."""
from pathlib import Path
from video_workbench.application.families import file_identity,same_file
from video_workbench.application.review import ReviewWorkflow
from video_workbench.domain.models import normalize

def eligible(s,operations,bid,vid):
    d=s.families.data;b=d['review_batch'][bid];v=d['video_version'][vid];fid=v['family_id'];family=d['video_family'][fid]
    if b.get('phase')=='abandoned' or any(ReviewWorkflow.unfinished(f) for f in b['families'].values()):raise ValueError('审核批次尚未完成或已放弃')
    f=b['families'].get(fid)
    if not f or vid not in f['candidates'] or vid not in family['eliminated'] or family.get('kept_version_id')==vid:raise ValueError('不属于当前有效淘汰结果')
    same_object=lambda key: key in d['video_version'] and all(d['video_version'][key]['identity'][k]==v['identity'][k] for k in ('device','file_id'))
    if any(same_object(x.get('kept_version_id')) for x in d['video_family'].values()):raise ValueError('版本仍是有效保留者')
    for other in d['review_batch'].values():
        if other.get('phase')!='abandoned' and any(ReviewWorkflow.unfinished(x) and any(same_object(key) for key in x['candidates']) for x in other['families'].values()):raise ValueError('版本被未完成审核或重审占用')
    if any(j.status not in ('已完成','失败','已取消','已中断','无收益跳过') for j in s.jobs):raise ValueError('仍有等待、运行或状态不确定任务，请结束任务后整理')
    if any(r.get('review') and r['review'][1]==vid and r['status'] in ('成功','待核查') for r in operations.history):raise ValueError('已有回收/待核查记录；还原后也不会自动再次加入')
    if not same_file(file_identity(v['path']),v['identity']):raise ValueError('文件身份变化，拒绝整理')
    return v

def risk(path):return any(x in str(path).lower() for x in ('steamapps','wallpaper','workshop','games'))
