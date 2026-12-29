from copy import deepcopy
from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QScrollArea,QFormLayout,QComboBox,QSpinBox,QDoubleSpinBox,QPushButton,QLineEdit,QFileDialog,QGroupBox,QToolButton,QSizePolicy
from video_workbench.domain.contracts import ENCODERS

class ParameterPanel(QWidget):
    catalog_changed = Signal()
    display_loaded = Signal()
    edited = Signal(dict)
    apply_requested = Signal()
    preview_requested = Signal()
    queue_requested = Signal()
    compare_requested = Signal()
    predict_requested = Signal()
    cancel_prediction = Signal()
    output_changed = Signal(str)
    def __init__(self):
        super().__init__(); self.loading=False; self.native_presets={}; self.native_name="Fast 1080p30";self.base={};self.picker={};self.dirty=set();self.last_draft={};self.encoder_info={}
        layout=QVBoxLayout(self)
        self.title=QLabel('选择一个视频'); layout.addWidget(self.title)
        self.preview=QLabel('压缩预览尚未生成'); self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter); self.preview.setMinimumHeight(180); self.preview.setStyleSheet('background:#080b10;color:#9baac1;border-radius:6px'); layout.addWidget(self.preview)
        self.compare_button=QPushButton('全屏对比');self.compare_button.setToolTip('打开现有最大化比较窗口；未生成压缩预览时仍可查看原片');self.compare_button.clicked.connect(self.compare_requested);layout.addWidget(self.compare_button)
        self.state=QLabel('参数草稿仅在点击应用后保存为配置快照'); self.state.setWordWrap(True); layout.addWidget(self.state)
        scroll=QScrollArea();self.form_scroll=scroll; scroll.setWidgetResizable(True); body=QWidget(); form=QFormLayout(body); self.controls={};self.form=form;form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        self.native_combo=QComboBox();self.native_combo.addItem('等待 VidCoder 原生预设…');form.addRow('VidCoder 原生预设',self.native_combo);self.native_combo.currentTextChanged.connect(self.select_native)
        choices={'encoder':['libx264','libx265'],'quality':None,'preset':ENCODERS['libx264']['presets'],'resolution':['原始','3840x2160','1920x1080','1280x720'],'resolution_mode':['限制最大分辨率','主动调整分辨率'],'fps':['原始','24','25','30','60'],'container':['mp4','mkv'],'audio':['保留','第一音轨','指定音轨','移除'],'subtitles':['保留','第一字幕','指定字幕','移除']}
        labels=['编码器','质量 / CRF','速度预设','分辨率','尺寸策略','帧率','输出容器','音轨','字幕']
        for (key, values),label in zip(choices.items(),labels):
            control=QDoubleSpinBox() if values is None else QComboBox()
            if values is None: control.setRange(0,51); control.valueChanged.connect(self.changed)
            else: control.addItems(values); control.currentTextChanged.connect(self.changed)
            self.controls[key]=control; form.addRow(label,control)
        self.controls['encoder'].currentTextChanged.connect(self.capabilities)
        for key,label,values in [('rate_control','码率控制',['固定质量 CRF','平均码率 kbps','目标大小 MiB（估算，非严格上限）']),('multipass','多遍编码',['关闭','开启'])]:
            c=QComboBox();c.addItems(values);c.currentTextChanged.connect(self.changed);self.controls[key]=c;form.addRow(label,c)
        for key,label,default in [('bitrate','平均码率 kbps',2000),('target_size','目标大小 MiB',100)]:
            c=QSpinBox();c.setRange(1,1000000);c.setValue(default);c.valueChanged.connect(self.changed);self.controls[key]=c;form.addRow(label,c)
        for key,label in [('audio_indices','音轨编号（1,2…）'),('subtitle_indices','字幕编号（1,2…）')]:
            c=QLineEdit('1');c.textEdited.connect(self.changed);self.controls[key]=c;form.addRow(label,c)
        self.native_hint=QLabel('使用 VidCoder 原生预设、音频编码与滤镜；目标大小是预算估算，不是完整自动 A。');self.native_hint.setWordWrap(True);form.addRow(self.native_hint)
        self.predict_button=QPushButton('预测当前参数的大小 / 耗时'); self.predict_button.clicked.connect(self.predict_requested)
        self.cancel_predict_button=QPushButton('取消预测'); self.cancel_predict_button.clicked.connect(self.cancel_prediction)
        self.prediction=QLabel('按需预测视频部分，不影响直接入队'); self.prediction.setWordWrap(True)
        form.addRow(self.predict_button); form.addRow(self.cancel_predict_button); form.addRow(self.prediction)
        from video_workbench.ui.output_location import OutputLocation
        self.output_control=OutputLocation();self.export_box=self.output_control
        self.output_mode=self.output_control.mode;self.output_path=self.output_control.path;self.output_pick=self.output_control.pick
        self.output_control.changed.connect(self.output_changed.emit)
        scroll.setWidget(body); layout.addWidget(scroll,1)
        layout.addWidget(self.export_box)
        row=QHBoxLayout(); self.apply_button=QPushButton('应用参数'); self.queue_button=QPushButton('加入压缩队列')
        self.apply_button.clicked.connect(self.apply_requested); self.queue_button.clicked.connect(self.queue_requested)
        row.addWidget(self.apply_button); row.addWidget(self.queue_button); layout.addLayout(row)
        self.generate_button=QPushButton('生成画质预览');self.generate_button.clicked.connect(self.preview_requested);layout.addWidget(self.generate_button)
        self.predict_button.hide();self.cancel_predict_button.hide();self.prediction.hide()
        self.organize_layout()
        self.setEnabled(False)
    @staticmethod
    def fold(parent,title):
        toggle=QToolButton();toggle.setText(title);toggle.setCheckable(True);toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);toggle.setArrowType(Qt.ArrowType.RightArrow)
        body=QWidget();inside=QVBoxLayout(body);inside.setContentsMargins(0,0,0,0);body.hide()
        def changed(on):body.setVisible(on);toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        toggle.toggled.connect(changed);parent.addWidget(toggle);parent.addWidget(body);return inside
    def organize_layout(self):
        root=self.layout();body=self.form_scroll.takeWidget()
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        for control in [self.native_combo,*self.controls.values()]:
            if isinstance(control,QComboBox):
                control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);control.setMinimumContentsLength(8);control.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        while root.count():root.takeAt(0)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content=QWidget();content.setMinimumWidth(0);sections=QVBoxLayout(content);sections.setContentsMargins(4,0,9,6);sections.setSpacing(9);sections.setAlignment(Qt.AlignmentFlag.AlignTop)
        current=QGroupBox('当前视频');info=QVBoxLayout(current);self.title.setWordWrap(True);info.addWidget(self.title);info.addWidget(self.state);sections.addWidget(current)
        settings=QGroupBox('压缩设置');settings_layout=QVBoxLayout(settings);self.profile_layout=QVBoxLayout();settings_layout.addLayout(self.profile_layout)
        self.advanced_toggle=QToolButton();self.advanced_toggle.setText('轨道与尺寸策略');self.advanced_toggle.setCheckable(True);self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.toggled.connect(lambda checked:(self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow),self.rules()))
        settings_layout.addWidget(body);settings_layout.addWidget(self.advanced_toggle);sections.addWidget(settings)
        output=QGroupBox('输出与任务');out=QVBoxLayout(output);out.addWidget(self.export_box);actions=QHBoxLayout();actions.addWidget(self.apply_button);actions.addWidget(self.queue_button);out.addLayout(actions);sections.addWidget(output)
        preview=QGroupBox('真实画质预览');self.preview_layout=QVBoxLayout(preview);self.preview.setMinimumHeight(42);self.preview.setWordWrap(True);self.preview_layout.addWidget(self.preview);self.preview_layout.addWidget(self.generate_button);self.preview_layout.addWidget(self.compare_button);self.compare_button.setText('全屏画质比较');sections.addWidget(preview)
        # Native refresh is exposed by the unified scheme management menu.
        scroll.setWidget(content);root.addWidget(scroll);self.form_scroll.deleteLater();self.sidebar_scroll=scroll
        self.rules()
    def native_code(self,encoder=None):return {'libx264':'x264','libx265':'x265'}.get(encoder or self.value('encoder'),encoder or self.value('encoder'))
    def capabilities(self,encoder):
        old=self.loading;self.loading=True;info=self.encoder_info.get(self.native_code(encoder))
        if info:
            q=info['quality'];self.controls['quality'].setRange(q['Low'],q['High']);self.controls['quality'].setSingleStep(q['Granularity'])
            self.form.labelForField(self.controls['quality']).setText('质量 / '+info['qualityName'])
            self.controls['rate_control'].setItemText(0,'固定质量 '+info['qualityName'])
            c=self.controls['preset'];previous=c.currentText();c.clear();c.addItems(info.get('presets') or []);c.setCurrentText(previous)
            if not old:
                c.setCurrentText(info.get('defaultPreset','balanced' if encoder.startswith('vce_') else 'medium'));self.controls['quality'].setValue(info.get('defaultQuality',22))
                self.dirty.update(('preset','quality'));self.native_hint.setText('编码器已更换：质量数值已按原生配置重置，不代表与上一编码器画质等价。')
        elif encoder in ENCODERS:
            cap=ENCODERS[encoder];self.controls['quality'].setRange(*cap['quality']);self.controls['preset'].clear();self.controls['preset'].addItems(cap['presets'])
        self.loading=old
        if not old:self.changed()
    def value(self,key):
        c=self.controls[key]
        return c.value() if isinstance(c,(QSpinBox,QDoubleSpinBox)) else c.text() if isinstance(c,QLineEdit) else c.currentText()
    def put(self,key,value):
        c=self.controls[key]
        if isinstance(c,(QSpinBox,QDoubleSpinBox)):c.setValue(value or 0)
        elif isinstance(c,QLineEdit):c.setText(str(value))
        else:
            value=str(value)
            if c.findText(value)<0:c.addItem(value)
            c.setCurrentText(value)
    def rules(self):
        mode=self.controls['rate_control'].currentIndex()
        for key,visible in {'quality':mode==0,'bitrate':mode==1,'target_size':mode==2,'multipass':mode in (1,2) and self.encoder_info.get(self.native_code(),{}).get('multipass',False),'audio_indices':self.value('audio')=='指定音轨','subtitle_indices':self.value('subtitles')=='指定字幕'}.items():self.form.setRowVisible(self.controls[key],visible)
        if hasattr(self,'advanced_toggle'):
            opened=self.advanced_toggle.isChecked()
            for key in ('audio','subtitles','resolution_mode'):self.form.setRowVisible(self.controls[key],opened)
            for key,mode in [('audio_indices','audio'),('subtitle_indices','subtitles')]:self.form.setRowVisible(self.controls[key],opened and self.controls[mode].isEnabled() and self.value(mode).startswith('指定'))
        self.native_hint.setText('根据视频时长及轨道开销估算编码预算，不保证最终体积或画质。目标大小仅保存参数，不生成短片预览。' if mode==2 else '保留原生预设中未编辑的轨道编码、滤镜、裁切、色彩及高级设置。')
        available=self.native_code() in self.encoder_info
        self.apply_button.setEnabled(available);self.queue_button.setEnabled(available)
        self.controls['preset'].setEnabled(bool(self.encoder_info.get(self.native_code(),{}).get('presets')))
        self.apply_button.setToolTip('' if available else '原生宿主未报告此编码器可用；不会切换到其他编码器')
        if self.native_code().startswith('vce_'):self.native_hint.setText(self.native_hint.text()+' AMD CQ数值不等同CPU RF/CRF；切换编码器会重置质量和速度为原生配置。')
        self.apply_button.setText('应用参数')
        self.generate_button.setEnabled(available and mode!=2)
        self.generate_button.setToolTip('目标大小暂不支持真实片段预算预览' if mode==2 else '使用已应用配置；命中会话缓存时直接播放')
    def config(self):
        p={k:self.value(k) for k in self.controls};profile=deepcopy(self.base);picker=deepcopy(self.picker)
        if not profile:return p
        d=self.dirty
        for key,field in [('quality','Quality'),('preset','VideoPreset'),('bitrate','VideoBitrate'),('target_size','TargetSize')]:
            if key in d:profile[field]=p[key]
        if 'encoder' in d:profile.update(VideoPreset=p['preset'],VideoProfile='auto',VideoLevel='auto',VideoTunes=[],VideoOptions=None)
        if 'encoder' in d:profile['VideoEncoder']=self.native_code(p['encoder'])
        if 'container' in d:profile['ContainerName']='av_'+p['container']
        profile['VideoEncodeRateType']=[2,1,0][self.controls['rate_control'].currentIndex()]
        if profile['VideoEncodeRateType']!=2:profile['MultiPass']=p['multipass']=='开启' and self.encoder_info.get(self.native_code(),{}).get('multipass',False)
        # Native factory selects exactly one rate branch; dormant values remain for later switching.
        if 'resolution' in d:
            profile['Width'],profile['Height']=(0,0) if p['resolution']=='原始' else tuple(map(int,p['resolution'].split('x')))
        if 'resolution_mode' in d:profile['ScalingMode']=0 if p['resolution_mode']=='限制最大分辨率' else 1
        if 'fps' in d and not p['fps'].startswith('由原生'):profile.update(Framerate=0 if p['fps']=='原始' else float(p['fps']),ConstantFramerate=p['fps']!='原始')
        for key,field,modes,indices in [('audio','AudioSelectionMode',{'保留':2,'第一音轨':3,'指定音轨':4,'移除':5},'AudioIndices'),('subtitles','SubtitleSelectionMode',{'保留':3,'第一字幕':5,'指定字幕':6,'移除':4},'SubtitleIndices')]:
            if key in d and p[key] in modes:picker[field]=modes[p[key]]
            k='audio_indices' if key=='audio' else 'subtitle_indices'
            if k in d:picker[indices]=p[k]
        p.update(_native_unavailable=self.native_code() not in self.encoder_info,native_profile=profile,native_picker=picker,native_preset=self.native_name)
        return p
    def changed(self,*args):
        if self.loading:return
        for key,c in self.controls.items():
            if c is self.sender():self.dirty.add(key)
        self.rules();self.edited.emit(self.config())
    def display_profile(self,profile,picker):
        self.loading=True;self.base=deepcopy(profile);self.picker=deepcopy(picker);self.dirty=set()
        self.put('encoder',{'x265':'libx265','x264':'libx264'}.get(profile.get('VideoEncoder'),profile.get('VideoEncoder','未知编码器')));self.capabilities(self.value('encoder'))
        for k,f,default in [('quality','Quality',23),('preset','VideoPreset','medium'),('bitrate','VideoBitrate',2000),('target_size','TargetSize',100)]:self.put(k,profile.get(f,default))
        self.put('container','mkv' if 'mkv' in profile.get('ContainerName','') else 'mp4')
        self.controls['rate_control'].setCurrentIndex({2:0,1:1,0:2}.get(profile.get('VideoEncodeRateType',2),0));self.put('multipass','开启' if profile.get('MultiPass') else '关闭')
        w,h=profile.get('Width',0),profile.get('Height',0)
        self.put('resolution',f'{w}x{h}' if w and h else '由原生预设控制' if w or h else '原始')
        self.controls['resolution'].setEnabled(profile.get('SizingMode',0)==0 and (bool(w)==bool(h)))
        scaling=profile.get('ScalingMode',0);self.put('resolution_mode',{0:'限制最大分辨率',1:'主动调整分辨率'}.get(scaling,'由原生预设控制'));self.controls['resolution_mode'].setEnabled(scaling in (0,1) and profile.get('SizingMode',0)==0)
        fps=profile.get('Framerate',0);self.put('fps',('由原生预设控制（上限 '+str(fps)+'）') if fps and not profile.get('ConstantFramerate') else str(fps) if fps else '原始')
        self.controls['fps'].setToolTip('原生峰值帧率保留；主动选择数字将使用固定帧率。')
        self.put('audio',{2:'保留',3:'第一音轨',4:'指定音轨',5:'移除'}.get(picker.get('AudioSelectionMode',2),'由原生预设控制'))
        self.put('subtitles',{3:'保留',5:'第一字幕',6:'指定字幕',4:'移除'}.get(picker.get('SubtitleSelectionMode',3),'由原生预设控制'))
        self.put('audio_indices',picker.get('AudioIndices','1'));self.put('subtitle_indices',picker.get('SubtitleIndices','1'))
        self.loading=False;self.rules()
    def load(self,asset,session):
        self.last_draft=deepcopy(session.draft);self.native_name=session.draft.get('native_preset','Fast 1080p30')
        self.loading=True;self.native_combo.setCurrentText(self.native_name);self.loading=False
        profile=session.draft.get('native_profile') or self.native_presets.get(self.native_name)
        if profile:self.display_profile(profile,session.draft.get('native_picker',{}))
        else:self.base={};self.picker={};self.dirty=set()
        self.setEnabled(True);self.title.setText(asset.path.split('\\')[-1]);self.preview.setText(session.preview_state);self.state.setText('参数状态：'+session.preview_state);self.state.setToolTip(f'内部配置版本 {session.version}')
        streams=asset.metadata.get('streams')
        for key,kind in [('audio','audio'),('subtitles','subtitle')]:
            absent=isinstance(streams,list) and not any(x.get('codec_type')==kind for x in streams)
            self.controls[key].setEnabled(not absent);self.controls[key].setToolTip('当前素材没有对应轨道' if absent else '轨道信息未知时由 VidCoder 扫描确认')
            if absent:self.form.setRowVisible(self.controls['audio_indices' if key=='audio' else 'subtitle_indices'],False)
        self.display_loaded.emit()
    def pick_output(self):
        path=QFileDialog.getExistingDirectory(self,'选择导出文件夹',self.output_path.text())
        if path:self.output_path.setText(path);self.output_mode.setCurrentIndex(1);self.output_changed.emit(path)
    def set_catalog(self,data):
        if data.get('error'):self.state.setText('VidCoder 不可用：'+data['error']);return
        effective=self.config() if self.base else None
        self.encoder_info={e['name']:e for e in data.get('encoders',[])}
        self.loading=True;previous=self.value('encoder');self.controls['encoder'].clear();self.controls['encoder'].addItems([{'x264':'libx264','x265':'libx265'}.get(k,k) for k in self.encoder_info]);self.put('encoder',previous);self.loading=False
        self.native_presets={p['name']:p['profile'] for p in data.get('presets',[]) if p.get('profile',{}).get('VideoEncoder') in self.encoder_info}
        for code,info in self.encoder_info.items():
            candidates=[(name,p) for name,p in self.native_presets.items() if p['VideoEncoder']==code and p.get('VideoEncodeRateType')==2]
            candidates.sort(key=lambda x:'1080' not in x[0])
            if candidates:info.update(defaultQuality=candidates[0][1].get('Quality',22),defaultPreset=candidates[0][1].get('VideoPreset','medium'))
        self.loading=True;self.native_combo.clear();self.native_combo.addItems(list(self.native_presets));self.native_combo.setCurrentText(self.native_name);self.loading=False
        if effective:self.display_profile(effective['native_profile'],effective.get('native_picker',{}))
        elif self.native_name in self.native_presets:self.display_profile(self.native_presets[self.native_name],{})
        self.catalog_changed.emit()
    def select_native(self,name):
        if self.loading or name not in self.native_presets:return
        self.native_name=name;self.display_profile(self.native_presets[name],{});self.edited.emit(self.config())
