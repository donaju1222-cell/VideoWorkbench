"""Display-only sampling branches, compact controls and destruction regression."""
import pytest
from PySide6.QtCore import Qt,QRect
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QPushButton
from video_workbench.ui.image_pair import ImagePair
from video_workbench.ui.control_layout import ControlFlow

@pytest.fixture(scope='module')
def qapp():return QApplication.instance() or QApplication([])

@pytest.mark.parametrize('zoom',[4,8,16])
def test_sampling_preserves_full_pixmaps_and_view(qapp,zoom):
    p=ImagePair();p.resize(1000,700);p.show();qapp.processEvents()
    a=QImage(1080,1920,QImage.Format.Format_RGB32);a.fill(0xff112233)
    b=QImage(608,1080,QImage.Format.Format_RGB32);b.fill(0xff223344)
    p.set_images(a,b,(1080,1920),(607.5,1080),comparison_key='same-real-frame');p.set_zoom(zoom);p.pan(p.panes[0],(20,-30))
    state=p.state;signature=p.signature;keys=[v.item.pixmap().cacheKey() for v in p.panes]
    for mode in ('auto','smooth','nearest','auto'):
        p.set_sampling(mode)
        for pane in p.panes:
            raw=pane.item.sceneBoundingRect();magnified=max(raw.width()*pane.viewport().devicePixelRatioF()/pane.pixel_size[0],raw.height()*pane.viewport().devicePixelRatioF()/pane.pixel_size[1])>=1-1e-9
            smooth=mode=='smooth' or (mode=='auto' and not magnified)
            assert pane.item.transformationMode()==(Qt.TransformationMode.SmoothTransformation if smooth else Qt.TransformationMode.FastTransformation)
        assert p.state==state and p.signature==signature and keys==[v.item.pixmap().cacheKey() for v in p.panes]
    p.close();p.deleteLater();qapp.processEvents()

def test_controls_wrap_and_never_expand(qapp):
    import shiboken6
    for _ in range(3):
        w=QWidget();box=QVBoxLayout(w);row=ControlFlow();box.addLayout(row);buttons=[QPushButton(str(n)*8) for n in range(6)]
        for b in buttons:row.addWidget(b)
        for width in (1000,320,1000):
            w.resize(width,200);w.show();qapp.processEvents();row.activate()
            for b in buttons:
                assert b.width()==b.sizeHint().width()
                assert b.x()>=0 and b.geometry().right()<w.width()
            assert not any(a.geometry().intersects(b.geometry()) for i,a in enumerate(buttons) for b in buttons[i+1:])
            if width==320:assert len({b.y() for b in buttons})>1
        w.close();shiboken6.delete(w)


def test_audio_resize_does_not_change_audio_binding(qapp):
    from types import SimpleNamespace
    from PySide6.QtCore import QObject,Signal
    from video_workbench.ui.audio_controls import AudioControls
    class Player(QObject):
        started=Signal();mute_changed=Signal(bool);volume_changed=Signal(int)
        def __init__(self):super().__init__();self.widget=QWidget();self.calls=[]
        def set_muted(self,v):self.calls.append(('mute',v))
        def set_volume(self,v):self.calls.append(('volume',v))
    saved=[];service=SimpleNamespace(settings=SimpleNamespace(ui_preferences={}),persist_settings=lambda:saved.append(True));player=Player();w=AudioControls(service,player)
    initial=list(player.calls)
    for width in (800,200):w.resize(width,40);w.show();qapp.processEvents()
    assert player.calls==initial and not saved
    w.mute.click();assert saved and player.calls[-2:]==[('mute',True),('volume',70)]
    w.volume.setValue(37);assert service.settings.ui_preferences['active_audio']=={'muted':True,'volume':37}
    w.close();w.deleteLater();qapp.processEvents()
