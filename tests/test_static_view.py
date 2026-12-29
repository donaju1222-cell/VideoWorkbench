from fractions import Fraction
import pytest
from PySide6.QtGui import QImage,QTransform
from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="module")
def qapp():
    app=QApplication.instance() or QApplication([])
    return app
from video_workbench.ui.image_pair import ImagePair
from video_workbench.adapters.frame_decode import FrameDecoder,Locator,DecodedFrame,NoFrames,NoNeighbor

def decoder_with_times(times):
    decoder=object.__new__(FrameDecoder)
    def window(media,begin,end):
        frames=[DecodedFrame(Locator(int(t*1000),Fraction(1,1000),n,0),b'') for n,t in enumerate(times) if begin<=t<=end]
        if not frames:raise NoFrames('empty')
        return frames
    decoder.window=window
    return decoder

def test_display_and_sparse_neighbor_are_timestamp_based():
    d=decoder_with_times([Fraction(0),Fraction(1),Fraction(2)])
    media={'start':Fraction(0),'duration':Fraction(3)}
    current=d.displayed(media,Fraction(17,10),Fraction(0),Fraction(3))
    assert current.locator.seconds==1
    assert d.neighbor(media,current.locator,1).seconds==2
    with pytest.raises(NoNeighbor):d.neighbor(media,current.locator,1,end=Fraction(2))

def test_display_does_not_suppress_decode_errors():
    d=decoder_with_times([])
    def fail(*args):raise RuntimeError('decode failure')
    d.window=fail
    with pytest.raises(RuntimeError):d.displayed({},Fraction(1),Fraction(0),Fraction(2))

def test_pair_keeps_full_images_and_sar_without_recreating_views(qapp):
    p=ImagePair();a=QImage(108,192,QImage.Format.Format_RGB32);a.fill(0xff00aa00);b=QImage(60,108,QImage.Format.Format_RGB32);b.fill(0xff0000aa)
    p.set_images(a,b,(108,192),(60,108));views=[id(v) for v in p.panes];p.set_zoom(4);state=p.view_state()
    p.set_images(a,b,(108,192),(60,108));assert views==[id(v) for v in p.panes];assert p.panes[0].item.pixmap().width()==108;assert p.view_state()==state;assert p.panes[1].display_size==(60,108)
    # A failed second image cannot leave a mixed pair.
    with pytest.raises(ValueError):p.set_images(a,b,(108,192),(-1,108))
    assert p.panes[1].display_size==(60,108)
    p.clear();assert p.panes[0].item.pixmap().isNull();p.close()
