"""Local cross-lane consumer replay. Native modal and translator are controlled doubles;
all source readers, approvals, BRF formatter and export writers are actual product modules.
"""
from contextlib import contextmanager
from hashlib import sha256, sha1
from pathlib import Path
from threading import Event
from types import SimpleNamespace as NS, ModuleType
import json, sys, os
import pytest
from carr_library.ui import document_conversion as ui, export_destination, research_actions
from carr_library.reader import braille_export as braille
from carr_library.research.export_file import capture_export_destination

@pytest.fixture
def route(tmp_path, monkeypatch):
    root = tmp_path / 'library'; root.mkdir()
    source = tmp_path / 'Стара книга.txt'; target = tmp_path / 'Раніше збережена копія.brf'
    # BOM + 65,532 ASCII bytes + a two-byte character spans the 64 KiB read boundary.
    text = 'A' * 65532 + 'ї\r\nПродовження\r\n'
    original = b'\xef\xbb\xbf' + text.encode('utf-8'); source.write_bytes(original)
    prior = b'OLD BRF\r\n'; target.write_bytes(prior)
    calls=[]; state=NS(mutate=lambda stage: None, stop=None, output=0, language='en', translation=[])
    frame=NS(library=NS(root=root),working=False,busy=False,_closing=False,ui_language='en',cancel_event=Event())
    frame.report=lambda message:calls.append(('report',message))
    frame.run_job=lambda title,operation,done,failed:calls.append(('job',title,operation,done,failed))
    wx=ModuleType('wx');wx.ID_OK=1;wx.FD_OPEN=2;wx.FD_FILE_MUST_EXIST=4;wx.FD_SAVE=8
    class FileDialog:
        def __init__(self,parent,title,**kwargs):
            self.stage='source' if kwargs['style']&wx.FD_OPEN else 'target'
            calls.append((self.stage,title));state.mutate(self.stage+'-create')
        def ShowModal(self):
            state.mutate(self.stage);return 0 if state.stop==self.stage else wx.ID_OK
        def GetPath(self):
            state.mutate(self.stage+'-path');return str(source if self.stage=='source' else target)
        def Destroy(self):
            calls.append(('destroy',self.stage));state.mutate(self.stage+'-destroy')
    wx.FileDialog=FileDialog; monkeypatch.setitem(sys.modules,'wx',wx)
    class NativeDialogs:
        def choose(self,parent,title,label,choices):
            return 0 if len(choices)==len(braille.TABLES) else state.output
        def fields(self,parent,title,fields):return {'cells':'40','lines':'2'}
    monkeypatch.setattr(research_actions,'NativeDialogs',NativeDialogs)
    def approve(parent,path,*,private_root):
        calls.append(('approve',path));return capture_export_destination(path,private_root=private_root)
    monkeypatch.setattr(export_destination,'approve_export_destination',approve)
    def translate(value,table,*,cancelled):
        assert not cancelled();state.translation.append((value,table));return '⠁\n\n⠃\n'
    monkeypatch.setattr(braille,'translate_text',translate)
    def unchanged():
        assert source.read_bytes()==original and target.read_bytes()==prior
        assert set(tmp_path.iterdir())=={root,source,target}
    return NS(frame=frame,source=source,target=target,root=root,calls=calls,state=state,text=text,original=original,prior=prior,unchanged=unchanged)

def jobs(route):return [row for row in route.calls if row[0]=='job']

def stopped_reader(monkeypatch, route):
    real=braille.verified_reader; reads=[]
    @contextmanager
    def observed(path):
        with real(path) as stream:
            class Stream:
                def read(self,size):
                    block=stream.read(size);reads.append((size,len(block)));route.frame.cancel_event.set();return block
            yield Stream()
    monkeypatch.setattr(braille,'verified_reader',observed)
    return real,reads

@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('stage',['source','source-path','target','target-path'])
@pytest.mark.parametrize('output_format',['unicode','brf'])
def test_dual_error_then_stop_then_fresh_real_publication(route,monkeypatch,language,stage,output_format):
    route.frame.ui_language=language;route.state.output=int(output_format=='brf');picker=stage.split('-')[0]
    def fault(current):
        if current==stage:raise OSError('primary {detail} Україна')
        if current==picker+'-destroy':raise RuntimeError('secondary {cleanup} &')
    route.state.mutate=fault;ui.export_braille(route.frame)
    prefix='Braille export could not start: ' if language=='en' else 'Не вдалося розпочати експорт шрифтом Брайля: '
    cleanup='Braille file picker cleanup also failed: ' if language=='en' else 'Також не вдалося закрити діалог вибору файла шрифту Брайля: '
    assert route.calls[-1]==('report',prefix+'primary {detail} Україна '+cleanup+'secondary {cleanup} &')
    assert not jobs(route) and route.calls.count(('destroy',picker))==1 and not route.frame._braille_export_modal_active
    route.unchanged()
    route.state.mutate=lambda _:None;ui.export_braille(route.frame);assert len(jobs(route))==1
    real,reads=stopped_reader(monkeypatch,route)
    with pytest.raises(InterruptedError,match='cancelled'):
        jobs(route)[0][2]()
    assert reads==[(65536,65536)],reads
    assert route.state.translation==[];route.unchanged()
    monkeypatch.setattr(braille,'verified_reader',real);route.frame.cancel_event.clear()
    ui.export_braille(route.frame);assert len(jobs(route))==2
    job=jobs(route)[1];receipt=job[2]();job[3](receipt)
    expected=b'A\r\n\r\n\fB\r\n' if output_format=='brf' else '⠁\n\n⠃\n'.encode('utf-8')
    assert receipt.path==route.target and receipt.cleanup_warning is None
    assert route.target.read_bytes()==expected;assert route.source.read_bytes()==route.original
    assert route.state.translation==[(route.text,'uk.utb')]
    assert set(route.source.parent.iterdir())=={route.root,route.source,route.target}
    assert str(route.target) in route.calls[-1][1] and not route.frame._braille_export_modal_active

@pytest.mark.parametrize('output_format',['unicode','brf'])
def test_standalone_stop_after_first_actual_read_and_retry(route,monkeypatch,output_format):
    route.state.output=int(output_format=='brf');ui.export_braille(route.frame)
    real,reads=stopped_reader(monkeypatch,route)
    with pytest.raises(InterruptedError,match='cancelled'):jobs(route)[0][2]()
    assert reads==[(65536,65536)],reads
    route.unchanged();assert route.state.translation==[]
    monkeypatch.setattr(braille,'verified_reader',real);route.frame.cancel_event.clear();ui.export_braille(route.frame)
    result=jobs(route)[1][2]();jobs(route)[1][3](result)
    assert result.path==route.target
    assert route.target.read_bytes()==(b'A\r\n\r\n\fB\r\n' if output_format=='brf' else '⠁\n\n⠃\n'.encode())
    assert route.source.read_bytes()==route.original

@pytest.mark.parametrize('output_format',['unicode','brf'])
def test_prior_approval_invalid_after_external_change_then_fresh_confirmation(route,output_format):
    route.state.output=int(output_format=='brf');ui.export_braille(route.frame)
    changed=b'Newer independent user work\r\n';route.target.write_bytes(changed)
    with pytest.raises((OSError,ValueError,RuntimeError)):
        jobs(route)[0][2]()
    assert route.target.read_bytes()==changed and route.source.read_bytes()==route.original
    ui.export_braille(route.frame);assert len(jobs(route))==2
    receipt=jobs(route)[1][2]();jobs(route)[1][3](receipt)
    assert receipt.path==route.target and receipt.cleanup_warning is None
    assert route.target.read_bytes()==(b'A\r\n\r\n\fB\r\n' if output_format=='brf' else '⠁\n\n⠃\n'.encode())
    assert route.source.read_bytes()==route.original
    assert set(route.source.parent.iterdir())=={route.root,route.source,route.target}
