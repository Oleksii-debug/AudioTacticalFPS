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


def dialog(language):
    result = Mock()
    result.frame = SimpleNamespace(ui_language=language)
    # Exercise the production translator, not Mock's implicit return values.
    result._t = lambda message, **values: m.MediaConversionDialog._t(result, message, **values)
    result.report = Mock()
    return result


@pytest.mark.parametrize('language,wma,aac,prepared', [
    ('en', 'WMA can omit', 'AAC-family', 'Prepared originals and settings are frozen.'),
    ('uk', 'WMA може пропускати', 'сімейства AAC', 'Підготовлені оригінали й параметри зафіксовано.'),
])
@pytest.mark.parametrize('fmt', ['wma', 'm4a', 'wav'])
def test_prepared_report(fmt, language, wma, aac, prepared):
    view = dialog(language)
    definition = dict(title='Назва {raw} Ω',processor=dict(ffmpeg_sha256='a',ffprobe_sha256='b'),
        allowance=dict(disk_bytes=1048576,timeout_seconds=10,threads=1),inputs=[dict(preset=dict(format=fmt))])
    m.MediaConversionDialog._selected(view,'job',definition)
    msg = view.report.call_args.args[0]
    assert view.definition is definition
    assert view.title.ChangeValue.call_args.args[0] == definition['title']
    assert msg.startswith(prepared)
    assert (wma in msg) is (fmt == 'wma')
    assert (aac in msg) is (fmt == 'm4a')
    if fmt == 'wma':
        assert 'WAV' in msg and 'FLAC' in msg


@pytest.mark.parametrize('language,wma,aac,verified,frames', [
    ('en', 'WMA can omit', 'AAC-family', 'Verified 1/1', '47 decoded frames'),
    ('uk', 'WMA може пропускати', 'сімейства AAC', 'Перевірено 1/1', 'декодованих кадрів: 47'),
])
@pytest.mark.parametrize('codec', ['wmav2', 'aac', 'flac'])
def test_verified_report(codec, language, wma, aac, verified, frames):
    view = dialog(language)
    summary = dict(completed=1,total=1,outputs=[dict(path='Файл {raw} Ω',bytes=123,decoded_frames=47,codec=codec)])
    # This unit exercises presentation after the reviewed job is accepted.
    m.MediaConversionDialog._verified(view, summary, current=lambda: True)
    msg = view.report.call_args.args[0]
    assert view.summary is summary
    row = view.outputs.SetItems.call_args.args[0][0]
    assert 'Файл {raw} Ω' in row and frames in row
    assert msg.startswith(verified)
    assert (wma in msg) is (codec == 'wmav2')
    assert (aac in msg) is (codec == 'aac')
    if codec == 'wmav2':
        assert 'WAV' in msg and 'FLAC' in msg


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_stale_verified_report_does_not_replace_current_review(language):
    view = dialog(language)
    previous = dict(completed=1, total=2, outputs=[])
    obsolete = dict(completed=2, total=2, outputs=[])
    view.summary = previous
    m.MediaConversionDialog._verified(view, obsolete, current=lambda: False)
    assert view.summary is previous
    view.outputs.SetItems.assert_not_called()
    view.controls.assert_not_called()
    view.report.assert_not_called()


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
