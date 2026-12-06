"""RES-08 duration disclosure and cancellation at folder admission boundaries."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from carr_library.ui import media_conversion as m


@pytest.mark.parametrize('formats,wma,aac', [
    ([], False, False), (['wav','flac','opus','mp3','ogg'], False, False),
    (['wma'], True, False), (['wmav2'], True, False), (['aac'], False, True),
    (['m4a'], False, True), (['m4b'], False, True), (['wma','aac','flac'], True, True),
])
def test_notes(formats, wma, aac):
    note = m._duration_note(iter(formats))
    assert ('exact source duration is not qualified' in note) is wma
    assert ('do not prove presentation duration' in note) is aac


def dialog():
    result = Mock()
    result.frame = SimpleNamespace(ui_language='en')
    result._t = m.MediaConversionDialog._t.__get__(result, m.MediaConversionDialog)
    result.report = Mock()
    return result


@pytest.mark.parametrize('fmt,warning', [('wma','WMA can omit'), ('m4a','AAC-family'), ('wav',None)])
def test_prepared_report(fmt, warning):
    view = dialog()
    definition = dict(title='test',processor=dict(ffmpeg_sha256='a',ffprobe_sha256='b'),
        allowance=dict(disk_bytes=1048576,timeout_seconds=10,threads=1),inputs=[dict(preset=dict(format=fmt))])
    m.MediaConversionDialog._selected(view,'job',definition)
    msg = view.report.call_args.args[0]
    assert view.definition is definition
    assert ('WMA can omit' in msg or 'AAC-family' in msg) is bool(warning)
    if warning: assert warning in msg


@pytest.mark.parametrize('codec,warning', [('wmav2','WMA can omit'), ('aac','AAC-family'), ('flac',None)])
def test_verified_report(codec, warning):
    view = dialog()
    summary = dict(completed=1,total=1,outputs=[dict(path='file',bytes=123,decoded_frames=47,codec=codec)])
    m.MediaConversionDialog._verified(view,summary)
    msg = view.report.call_args.args[0]
    assert view.summary is summary
    assert '47 decoded frames' in view.outputs.SetItems.call_args.args[0][0]
    assert ('WMA can omit' in msg or 'AAC-family' in msg) is bool(warning)
    if warning: assert warning in msg


@pytest.mark.parametrize('boundary',['before_io','last_file','directory_recheck'])
def test_folder_late_cancel(tmp_path,monkeypatch,boundary):
    file = tmp_path/'а.wav'; file.write_bytes(b'fixture')
    stopped = boundary == 'before_io'
    calls=[]
    def local(path,**kwargs):
        calls.append(path)
        return Path(path)
    def regular(path,*,directory=False):
        nonlocal stopped
        info=Path(path).stat()
        if boundary=='last_file' and not directory: stopped=True
        if boundary=='directory_recheck' and directory and len(calls)>1: stopped=True
        return info
    monkeypatch.setattr(m,'local_path',local)
    monkeypatch.setattr(m,'regular',regular)
    with pytest.raises(InterruptedError):
        m.folder_inputs(tmp_path,cancelled=lambda:stopped)
    if boundary=='before_io': assert calls==[]


def test_folder_still_sorted(tmp_path,monkeypatch):
    for name in ('Z.wav','a.FLAC','ignore.txt'):
        (tmp_path/name).write_bytes(b'fixture')
    monkeypatch.setattr(m,'local_path',lambda path,**kw: Path(path))
    monkeypatch.setattr(m,'regular',lambda path,**kw: Path(path).stat())
    assert [Path(x).name for x in m.folder_inputs(tmp_path)]==['a.FLAC','Z.wav']
