from PySide6.QtWidgets import *
from PySide6.QtCore import QDate,QDateTime,Qt
class FilterDialog(QDialog):
    def __init__(self,criteria,parent=None):
        super().__init__(parent);self.setWindowTitle('组合筛选');self.resize(570,620);self.criteria=dict(criteria);layout=QVBoxLayout(self);form=QFormLayout();self.fields={};self.dates={}
        for key,label in [('path','所在路径包含'),('codec','编码格式包含')]:w=QLineEdit(str(criteria.get(key,'')));self.fields[key]=w;form.addRow(label,w)
        for key,label in [('min_size','最小大小（MB）'),('max_size','最大大小（MB，0 不限制）'),('duration_min','最小时长（秒）'),('width_min','最小宽度'),('height_min','最小高度')]:
            w=QDoubleSpinBox();w.setRange(0,1e12);w.setDecimals(2);w.setValue(criteria.get(key,0)/(1048576 if 'size' in key else 1));self.fields[key]=w;form.addRow(label,w)
        for key,label in [('created','创建日期'),('modified','修改日期'),('imported','导入日期')]:
            row=QHBoxLayout();check=QCheckBox('启用');check.setChecked(key+'_min' in criteria or key+'_max' in criteria);lo=QDateEdit(QDate.currentDate().addYears(-1));hi=QDateEdit(QDate.currentDate());lo.setCalendarPopup(True);hi.setCalendarPopup(True)
            if key+'_min' in criteria:lo.setDate(QDateTime.fromSecsSinceEpoch(int(criteria[key+'_min'])).date())
            if key+'_max' in criteria:hi.setDate(QDateTime.fromSecsSinceEpoch(int(criteria[key+'_max'])).date())
            row.addWidget(check);row.addWidget(lo);row.addWidget(QLabel('至'));row.addWidget(hi);form.addRow(label,row);self.dates[key]=(check,lo,hi)
        self.initial=self.snapshot()
        layout.addLayout(form);layout.addStretch();buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel|QDialogButtonBox.StandardButton.Reset);buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject);buttons.button(QDialogButtonBox.StandardButton.Reset).clicked.connect(self.clear);layout.addWidget(buttons)
    def snapshot(self):
        return (tuple((key,w.text() if isinstance(w,QLineEdit) else w.value()) for key,w in self.fields.items()),tuple((key,check.isChecked(),lo.date().toJulianDay(),hi.date().toJulianDay()) for key,(check,lo,hi) in self.dates.items()))
    def clear(self):self.criteria={};self.accept()
    def save(self):
        if self.snapshot()==self.initial:self.accept();return
        result={k:v for k,v in self.criteria.items() if k=='kind'}
        for key,w in self.fields.items():
            value=w.text().strip() if isinstance(w,QLineEdit) else w.value()*(1048576 if 'size' in key else 1)
            if value:result[key]=value
        for key,(check,lo,hi) in self.dates.items():
            if check.isChecked():
                if lo.date()>hi.date():QMessageBox.warning(self,'日期范围','开始日期不能晚于结束日期');return
                result[key+'_min']=lo.date().startOfDay().toSecsSinceEpoch();result[key+'_max']=hi.date().addDays(1).startOfDay().toSecsSinceEpoch()-1
        if result.get('min_size',0)>result.get('max_size',float('inf')):QMessageBox.warning(self,'大小范围','最小大小不能超过最大大小');return
        self.criteria=result;self.accept()
