"""One external job at a time; all workspace mutations remain on the Qt thread."""
import os
import shutil
import sys
import time
import tempfile
import json
import re
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal
from video_workbench.adapters.compression import command
from video_workbench.adapters.vidcoder import HostClient, native_request, tool
from video_workbench.adapters.export import publish
from video_workbench.infrastructure.lifecycle import BoundedLog
from video_workbench.application.jobs import WAITING, RUNNING, NATIVE_BACKENDS, SUPPORTED_BACKENDS
from video_workbench.domain.models import normalize


class Encoding(QObject):
    changed = Signal()

    def __init__(self, workspace, parent=None):
        super().__init__(parent)
        self.s = workspace
        self.s.host=HostClient(workspace,self)
        self.native_pending=False
        self.cancel_started=None;self.connection_failed_since=None;self.verify_started=None
        self.native=False
        self.finalizing=False;self.published_current=False
        self.source_reads={}
        self.active = None
        self.paused = False
        self.cancelled = False
        self.proc = None
        self.job_handle = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.dispatch)
        self.timer.start(500)
        for job in self.s.jobs:
            if job.config.get('_read_identity') and job.config.get('_backend')=='vidcoder-v1':
                job.config['_backend']='vidcoder-read-v1';self.s.save('job',job)
            if not job.config.get('_backend'):
                job.config['_backend']='legacy-unspecified'
                self.s.save('job',job)
            if job.status in RUNNING and job.config.get('_backend') in NATIVE_BACKENDS:
                job.status='等待恢复查询'; self.s.save('job',job)
            elif job.status in RUNNING:
                job.status = '已中断'
                job.error = '上次执行中断；请检查输出目录后手动重试，不会自动重复执行'
                self.s.save('job', job)

        from video_workbench.application.shared_crf import SharedSearch
        self.shared=SharedSearch(workspace);self.shared.recover();self.shared_preparing=False

    def executable(self):
        configured = self.s.settings.ui_preferences.get('ab_av1', '')
        bundled = Path(sys.executable).parent / 'tools' / 'ab-av1.exe'
        return configured or tool('ab_av1',self.s) or (str(bundled) if bundled.exists() else shutil.which('ab-av1') or '')

    def dispatch(self):
        if self.active:
            if self.finalizing:
                self.message=self.phase;self.changed.emit();return
            if self.native and ((self.cancel_started and time.monotonic()-self.cancel_started>60) or (self.connection_failed_since and time.monotonic()-self.connection_failed_since>60) or (self.verify_started and time.monotonic()-self.verify_started>60)):
                self.paused=True;self.complete('状态待核查','原生取消/连接/验证未在期限内确认；已暂停后续入队执行，保留任务身份和暂存。未标记为已取消，宿主可能仍在运行。');return
            if self.native and not self.native_pending:self.poll_native()
            self.message = f'{self.phase} · 已运行 {int(time.monotonic()-self.started)} 秒 · 剩余时间未知'
            if self.active.config.get('_prediction'):
                from video_workbench.application.auxiliary import prediction_text
                self.message += '\n'+prediction_text(self.active.config['_prediction'])
            self.changed.emit()
            return
        if self.paused or getattr(self.parent(), 'clearing', False):
            return
        executable = self.executable()
        
        job = next((j for j in self.s.jobs if j.id not in self.s.edits.pending_ids and (j.status in WAITING or j.status=='等待恢复查询') and j.config.get('_backend') in SUPPORTED_BACKENDS), None)
        if job is None:
            return
        if not self.s.families.ensure_bound(job):return
        self.active = job;self.published_current=False
        self.native=job.config.get('_backend') in NATIVE_BACKENDS
        self.cancelled = False
        self.preparing_auto=False
        self.cancel_started=None;self.connection_failed_since=None;self.verify_started=None
        self.phase = '准备编码'
        self.message = self.phase
        self.started = time.monotonic()
        self.temp = None
        self.log = None
        self.log_path=self.s.repo.directory/'encoding-logs'/(job.id+'.log')
        self.searching = False
        self.search_text = ''
        try:
            if job.config.get('_backend')=='vidcoder-read-v1' and not job.config.get('_read_identity'):raise ValueError('受保护任务缺少来源身份，拒绝执行')
            if job.config.get('_read_identity'):
                from video_workbench.infrastructure.source_read import SourceRead
                guard=SourceRead(job.source_path,job.config['_read_identity']);guard.__enter__();self.source_reads[job.id]=guard
            src = Path(job.source_path).resolve(strict=True)
            files=getattr(self.parent(), 'file_operations', None)
            if files and files.busy_path(str(src)):
                guard=self.source_reads.pop(job.id,None)
                if guard is not None:guard.__exit__(None,None,None)
                self.active=None
                return
            st = src.stat()
            actual = f'{normalize(str(src))}|{st.st_size}|{st.st_mtime_ns}'
            if not job.fingerprint or actual != job.fingerprint:
                raise ValueError('源文件与入队快照不一致，请重新入队')
            self.s.families.assert_source(job)
            self.source_stamp = actual
            params = job.config.get('parameters', job.config)
            suffix = '.' + params.get('container', 'mkv' if job.config.get('type') == 'quality' else 'mp4')
            directory = Path(job.output or src.parent).resolve(strict=True)
            self.temp = Path(tempfile.mkdtemp(prefix='.workbench-encode-', dir=directory))
            self.staged = self.temp / ('encoded' + suffix)
            if self.native:
                if job.config.get('_external_id'):
                    self.temp.rmdir();self.staged=Path(job.config['_staged']);self.temp=self.staged.parent
                    self.poll_native();return
                self.s.lifecycle.register(self.temp,'encode',output_root=str(self.temp.parent.resolve()),job=job.id)
                if job.config.get('type')=='gpu_fixed':
                    self.preparing_auto=True;self.native_pending=True;self.phase='读取GPU固定规则';job.status='分析中';self.s.save('job',job)
                    from video_workbench.application.gpu_auto import prepare
                    def gpu_ready(data):
                        if self.active is not job:return
                        self.preparing_auto=False;self.native_pending=False
                        if self.cancelled:self.complete('已取消','规格读取已结束，未启动编码');return
                        if data.get('error'):self.complete('失败',data['error']);return
                        job.config=data['config'];self.s.save('job',job)
                        if data['skip']:self.complete('无收益跳过','无需处理：已满足1080p/60fps且已知视频流码率≤2500kbps，未提交原生编码');return
                        self.submit_native(job,src)
                    self.s.host.work(lambda:prepare(src,self.s.settings.ffprobe,job.config),gpu_ready);return
                self.submit_native(job,src);return
            self.s.lifecycle.register(self.temp,'encode',output_root=str(self.temp.parent.resolve()),job=job.id)
            if job.config.get('_auto_policy'):
                if job.config.get('_shared_crf_mode'):self.shared_preparing=self.shared.get(job.config['_shared_id'])['state']!='ready'
                self.preparing_auto=True;self.phase='读取自动规格与时间戳'
                from video_workbench.application.auto_policy import prepare
                preparation=object();self.prepare_token=preparation
                def planned(result):
                    if self.active is not job or self.prepare_token is not preparation:return
                    self.preparing_auto=False
                    if self.cancelled:self.complete('已取消','规格读取已结束，未启动编码');return
                    if result.get('error'):self.complete('失败',result['error']);return
                    job.config['_auto_plan']=result;self.s.save('job',job)
                    try:
                        if job.config.get('_shared_crf_mode'):self.shared.begin(self,job,executable,src)
                        else:self._launch_ab(job,executable,src)
                    except Exception as exc:self.complete('失败',str(exc))
                self.s.host.work(lambda:prepare(src,self.s.settings.ffprobe,job.config['_auto_policy']),planned);return
            self._launch_ab(job,executable,src)
        except Exception as exc:self.complete('失败',str(exc))

    def submit_native(self,job,src):
        if job.config.get('_read_identity'):
            from video_workbench.infrastructure.source_read import validate_identity
            validate_identity(src,job.config['_read_identity'])
        job.config.update(_external_id=job.config.get('_attempt',job.id),_staged=str(self.staged));job.status='编码中';self.s.save('job',job);self.s.repo.flush()
        self.native_pending=True
        self.s.host.async_call(native_request(job.config['_external_id'],src,self.staged,job.config),lambda d,j=job:self.native_reply(d) if self.active is j else None)

    def _launch_ab(self,job,executable,src,args_override=None):
        if self.active is not job:return
        try:
            expected=job.config.get('_read_identity')
            if expected and normalize(str(src))!=normalize(job.source_path):
                record=self.shared.get(job.config['_shared_id'])
                member=next(x for x in record['frozen']['members'] if normalize(x['path'])==normalize(str(src)))
                expected=member.get('read_identity')
            if expected:
                from video_workbench.infrastructure.source_read import validate_identity
                validate_identity(src,expected)
            args = args_override if args_override is not None else command(executable, src, self.staged, job.config)
            logs = self.s.repo.directory / 'encoding-logs'
            logs.mkdir(exist_ok=True)
            self.log_path = logs / (job.id + '.log')
            self.s.lifecycle.track_log(self.log_path)
            self.log = BoundedLog(self.log_path)
            self.log.write(('\nCOMMAND ' + repr(args) + '\n').encode('utf8'))
            env = QProcessEnvironment.systemEnvironment()
            ffmpeg = shutil.which(self.s.settings.ffmpeg)
            if not ffmpeg:
                raise ValueError('FFmpeg 不可用，请在设置中配置程序路径')
            env.insert('PATH', str(Path(ffmpeg).parent) + os.pathsep + env.value('PATH'))
            env.insert('AB_AV1_CACHE', 'false')
            self.proc = QProcess(self)
            self.proc.setProcessEnvironment(env)
            self.proc.setWorkingDirectory(str(self.temp))
            self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            self.proc.readyReadStandardOutput.connect(self.read)
            self.proc.started.connect(self.contain)
            self.proc.finished.connect(self.finished)
            self.proc.errorOccurred.connect(self.error)
            job.status = '分析中' if self.searching else '编码中'
            job.error = ''
            job.output_verified = False
            self.s.save('job', job)
            self.proc.start(args[0], args[1:])
        except Exception as exc:self.complete('失败',str(exc))

    def contain(self):
        try:
            import win32job, win32api, win32con
            self.job_handle = win32job.CreateJobObject(None, '')
            info = win32job.QueryInformationJobObject(self.job_handle, win32job.JobObjectExtendedLimitInformation)
            info['BasicLimitInformation']['LimitFlags'] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(self.job_handle, win32job.JobObjectExtendedLimitInformation, info)
            process = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, int(self.proc.processId()))
            try: win32job.AssignProcessToJobObject(self.job_handle, process)
            finally: process.Close()
        except Exception as exc:
            self.phase = '无法建立子进程保护：' + str(exc)
            if self.log:self.log.write((self.phase+'\n').encode('utf8'));self.log.flush()
            self.proc.kill()

    def read(self):
        raw = bytes(self.proc.readAllStandardOutput())
        if self.log:
            self.log.write(raw)
            self.log.flush()
        text = raw.decode('utf8', 'replace')
        if self.searching:self.search_text += text;return
        if 'verifying' in text: self.phase = '验证输出'
        elif 'sample' in text or 'vmaf' in text: self.phase = '搜索质量参数'
        elif 'encoding' in text: self.phase = f"使用共享 CRF {self.active.config['_shared_crf']:g} 编码" if self.active and '_shared_crf' in self.active.config else '编码中'

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.complete('失败', '压缩模块无法启动：' + self.proc.errorString())

    def cancel(self):
        if not self.active: return
        if self.finalizing:
            if self.published_current:
                self.phase='结果已经发布，等待记录确认；此阶段不再取消或重交原生任务';return
            self.cancelled=True;self.phase='发布前取消，等待意图回执';return
        self.cancelled = True
        self.cancel_started=self.cancel_started or time.monotonic()
        if getattr(self,'preparing_auto',False):
            if self.active.id in self.source_reads:self.phase='取消已请求，等待规格读取线程安全结束';return
            self.preparing_auto=False;self.complete('已取消','规格准备已取消，未启动编码');return
        if self.native:
            self.native_pending=True
            self.s.host.async_call({'Op':'cancel','Id':self.active.config['_external_id']},lambda d,j=self.active:self.native_reply(d) if self.active is j else None);return
        if getattr(self,'preparing_auto',False):self.preparing_auto=False;self.complete('已取消','已取消自动规格准备，未启动编码');return
        if self.job_handle:
            import win32job
            win32job.TerminateJobObject(self.job_handle, 1)
        elif self.proc: self.proc.kill()

    def finished(self, code, status):
        if not self.active or self.finalizing: return
        if not self.native:self.read()
        if self.searching:
            self.shared.finished(self,code,status);return
        if self.cancelled:
            self.complete('已取消', '用户取消；未发布输出')
            return
        if code != 0 or status != QProcess.ExitStatus.NormalExit or (not self.native and not self.job_handle):
            self.complete('失败', f'编码未成功（退出 {code}）；日志：{getattr(self, "log_path", "")}')
            return
        try:
            src = Path(self.active.source_path)
            st = src.stat()
            if f'{normalize(str(src))}|{st.st_size}|{st.st_mtime_ns}' != self.source_stamp:
                raise ValueError('编码期间源文件变化；拒绝发布')
            if not self.staged.is_file() or not self.staged.stat().st_size:
                raise ValueError('编码器未产生有效文件')
            if self.active.config.get('_auto_policy',{}).get('require_smaller') and self.staged.stat().st_size>=st.st_size:
                self.active.config['_actual']={'source_bytes':st.st_size,'output_bytes':self.staged.stat().st_size,'seconds':round(time.monotonic()-self.started,2),'ratio':self.staged.stat().st_size/st.st_size if st.st_size else None}
                self.complete('无收益跳过',f'压缩收益不足：原片 {st.st_size} 字节，输出 {self.staged.stat().st_size} 字节；未发布，原片保留');return
            self.finalizing=True;self.phase='保存发布意图与视频来源'
            job=self.active
            self.s.families.prepare_publication(job,self.staged,lambda r:self.publish_ready(job,r))
        except Exception as exc:
            self.complete('失败', '源文件校验/结果发布失败：'+str(exc))

    def publish_ready(self,job,receipt):
        if self.active is not job:return
        if receipt.error:self.complete('失败','发布意图未提交，未移动输出：'+receipt.error);return
        if self.cancelled:self.complete('已取消','发布前取消，未发布输出');return
        try:
            src=Path(job.source_path);st=src.stat();self.s.families.assert_source(job)
            if f'{normalize(str(src))}|{st.st_size}|{st.st_mtime_ns}'!=self.source_stamp:raise ValueError('发布前源文件变化')
            p=receipt.value
            if p['state']=='committed':raise ValueError('该执行尝试已经发布，拒绝重复发布')
            output=publish(self.staged,self.temp.parent,src.stem+'.compressed',self.staged.suffix,
                           receipt=(p['receipt_path'],p['id'],p['identity']))
            self.published_current=True
            job.config['_result_path']=output;stat=Path(output).stat()
            job.config['_result_stamp']=[stat.st_size,stat.st_mtime_ns]
            job.config['_actual']={'source_bytes':st.st_size,'output_bytes':stat.st_size,'seconds':round(time.monotonic()-self.started,2),'ratio':stat.st_size/st.st_size if st.st_size else None}
            self.phase='输出已发布，等待来源与任务记录提交'
            def committed(r):
                if self.active is not job:return
                if r.error:
                    job.output_verified=False
                    self.complete('状态待核查','文件已发布但版本/任务事务未确认；保留发布回执，不自动重编码：'+r.error)
                else:
                    job.output_verified=True;self.complete('已完成',f'输出：{output}\n日志：{self.log_path}')
            self.s.families.commit_publication(job,p['id'],committed)
        except Exception as exc:self.complete('失败','发布未确认，保留暂存与回执：'+str(exc))

    def complete(self, state, detail):
        job = self.active
        if job is None: return
        if getattr(self,'shared_preparing',False):
            try:self.shared.stop(self,state,detail)
            except Exception as exc:detail+='；共享状态保存失败：'+str(exc);self.paused=True
            self.shared_preparing=False
        self.searching=False;self.prepare_token=None
        self.finalizing=False
        job.status, job.error = state, detail
        if state in ('已完成','已取消','无收益跳过','失败','已中断'):job.config['_finished_at']=time.time()
        self.s.save('job', job)
        if self.log:self.log.close()
        if self.job_handle:self.job_handle.Close()
        self.job_handle=None
        try:
            if self.log:self.s.lifecycle.state(self.log_path,'closed')
            if self.temp and state in ('已完成','已取消','无收益跳过'):
                self.s.lifecycle.state(self.temp,'completed' if state in ('已完成','无收益跳过') else 'canceled');self.s.lifecycle.remove(self.temp,confirmed=True)
            elif self.temp:self.s.lifecycle.state(self.temp,'diagnostic')
        except Exception as exc:
            job.error+='\n生命周期记录/清理失败，保留可恢复文件：'+str(exc)
            self.s.save('job',job)
        if self.temp and state not in ('已完成','已取消','无收益跳过'):
            job.error+='\n暂存：'+str(self.temp);self.s.save('job',job)
        if self.proc: self.proc.deleteLater()
        self.proc = None
        # Uncertain host state is not proof that its source reads have stopped.
        if state!='状态待核查':
            guard=self.source_reads.pop(job.id,None)
            if guard is not None:guard.__exit__(None,None,None)
        self.active = None
        self.s.queue_service.reindex()
        self.changed.emit()

    def retry(self, ids):
        retried=[]
        for job in self.s.jobs:
            if job.id not in self.s.edits.pending_ids and job.id in ids and job.status in ('失败', '已取消', '已中断') and job.config.get('_backend') in SUPPORTED_BACKENDS:
                # A retry is a new external attempt; never reuse a terminal native identity.
                import uuid
                job.config.pop('_history_dismissed',None);job.config.pop('_finished_at',None)
                job.config.pop('_external_id',None);job.config.pop('_staged',None);job.config.pop('_family_result_version',None)
                job.config['_attempt']=uuid.uuid4().hex
                job.status, job.error = '等待执行', ''
                self.s.save('job', job);retried.append(job)
        if retried and hasattr(self.s,'notifications'):self.s.notifications.retry(retried)
        self.changed.emit()

    def poll_native(self):
        self.native_pending=True
        self.s.host.async_call({'Op':'query','Id':self.active.config['_external_id']},lambda d,j=self.active:self.native_reply(d) if self.active is j else None)

    def native_reply(self,data):
        try:self._native_reply(data)
        except Exception as exc:
            self.native_pending=False;self.paused=True
            if self.active:self.complete('状态待核查','原生状态处理异常，保留任务与暂存：'+str(exc))
    def _native_reply(self,data):
        if self.finalizing:return
        self.native_pending=False
        if not self.active:return
        if data.get('id') and data['id']!=self.active.config.get('_external_id'):return
        state=data.get('state')
        if not state:
            if self.connection_failed_since is None:self.connection_failed_since=time.monotonic()
            # Transport loss is not a backend failure and must never cause resubmission.
            self.phase='宿主连接待恢复：'+data.get('error','未知错误')
            if 'Unknown durable task ID' in data.get('error',''):
                protected=self.active.config.get('_backend')=='vidcoder-read-v1'
                if protected:self.paused=True
                self.complete('状态待核查' if protected else '已中断','宿主无此持久任务身份；未自动重交，请核查输出；受保护读取不据此释放')
            return
        self.connection_failed_since=None
        if data.get('maintenance_warning'):self.active.error=data['maintenance_warning']
        self.active.config['_native_projection']=data
        if (data.get('nativeResult') or {}).get('LogPath'):
            self.log_path=Path(data['nativeResult']['LogPath']);self.active.config['_log_path']=str(self.log_path)
        self.phase={'Scanning':'原生扫描','Queued':'原生队列等待','Encoding':'原生编码','CancelPending':'等待原生取消','Paused':'原生暂停'}.get(state,state)
        if data.get('nativePaused') and state in ('Queued','Encoding','Paused'):self.phase='原生队列已暂停；请检查磁盘/资源，或取消任务'
        if data.get('progress') is not None:self.phase+=f" {data['progress']:.1f}%"
        if data.get('legacy_host') and state not in ('Succeeded','Failed','Canceled','Interrupted'):
            self.paused=True;self.complete('状态待核查','旧宿主接口无法安全确认任务身份。保留恢复信息；先核查日志和实际输出，再正常退出旧宿主。未认定原生任务已取消。');return
        if state=='Interrupted' and self.active.config.get('_backend')=='vidcoder-read-v1':
            self.paused=True;self.complete('状态待核查','宿主重启/中断不能证明旧消费者已经停止；保留来源保护和暂存');return
        if state=='Uncertain':self.paused=True;self.complete('状态待核查',data.get('error') or '原生任务身份无法确认，保留暂存，未标记取消');return
        if state=='Canceled':self.complete('已取消','VidCoder 已确认取消');return
        if state in ('Failed','Interrupted'):
            self.complete('失败' if state=='Failed' else '已中断',data.get('error') or str(data.get('nativeResult')));return
        if state=='Succeeded':
            self.native_pending=True;self.verify_started=time.monotonic();self.phase='核查输出并安全发布'
            def verify():
                import subprocess
                p=subprocess.run([self.s.settings.ffprobe,'-v','error','-show_format','-show_streams','-of','json',str(self.staged)],capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
                info=json.loads(p.stdout)
                if p.returncode or not any(x.get('codec_type')=='video' for x in info.get('streams',[])):raise ValueError('输出媒体验证失败')
                return {'verified':True}
            self.s.host.work(verify,lambda d,j=self.active:self.native_verified(d) if self.active is j else None)
        self.changed.emit()

    def native_verified(self,data):
        if not self.active:return
        if not data.get('verified'):self.complete('失败','输出验证失败：'+data.get('error','无法确认媒体有效性'));return
        if self.cancelled:self.complete('已取消','输出未发布');return
        # Reuse the existing fingerprint check and no-overwrite Windows publication.
        self.finished(0,QProcess.ExitStatus.NormalExit)
