"""One idempotent catalog retry; no encoder or task scheduler changes."""
from types import SimpleNamespace
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from video_workbench.ui.refinement import Refinement

@pytest.fixture
def controller():
    app=QApplication.instance() or QApplication([]);calls=[];shown=[];obj=object.__new__(Refinement)
    obj.closed=False;obj.catalog_retries=0;obj.catalog_retry=QTimer();obj.catalog_retry.setSingleShot(True);obj.catalog_retry.setInterval(1000);obj.catalog_retry.timeout.connect(obj.request_catalog)
    obj.s=SimpleNamespace(host=SimpleNamespace(async_call=lambda request,callback:calls.append((request,callback))),capabilities=SimpleNamespace(pool=SimpleNamespace(waitForDone=lambda _:True)))
    obj.panel=SimpleNamespace(set_catalog=shown.append);obj.preview=SimpleNamespace(cancel=lambda **kwargs:None)
    yield obj,calls,shown
    obj.close();obj.catalog_retry.deleteLater();app.processEvents()

def test_failed_catalog_retries_once_then_reports(controller):
    obj,calls,shown=controller;obj.refresh_catalog();assert len(calls)==1 and calls[0][0]=={'Op':'catalog'}
    calls[-1][1]({'error':'controlled startup timeout'});assert obj.catalog_retry.isActive() and len(calls)==1
    obj.catalog_retry.stop();obj.request_catalog();assert len(calls)==2
    calls[-1][1]({'error':'persistent failure'});assert not obj.catalog_retry.isActive() and len(shown)==2

def test_retry_success_preserves_original_catalog_loading(controller):
    obj,calls,shown=controller;obj.refresh_catalog();calls[0][1]({'error':'controlled sharing failure'});obj.catalog_retry.stop();obj.request_catalog()
    result={'presets':[{'name':'real-identity','profile':{'Quality':22}}]};calls[-1][1](result)
    assert shown[-1] is result and obj.s.native_catalog is result and not obj.catalog_retry.isActive()

def test_close_cancels_retry_and_ignores_late_callback(controller):
    obj,calls,shown=controller;obj.refresh_catalog();callback=calls[0][1];callback({'error':'timeout'});obj.close();assert not obj.catalog_retry.isActive()
    obj.request_catalog();obj.refresh_catalog();callback({'presets':['late']})
    assert len(calls)==1 and shown==[{'error':'timeout'}]
