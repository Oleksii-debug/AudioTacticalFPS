"""A replaced media job/stage is not owned by the active run."""
from contextlib import contextmanager
import shutil
import pytest
from carr_library.audio import media_conversion as store
from test_res08_queue_resume import scenario


@pytest.mark.parametrize('which', ['library','job'])
@pytest.mark.parametrize('boundary', ['lock','admission','before_convert','after_convert','after_publish','last_progress'])
def test_namespace_replacement_never_writes_or_deletes_replacement(tmp_path, monkeypatch, which, boundary):
    library = tmp_path / 'library'; library.mkdir()
    s = scenario(library, monkeypatch, count=1, existing=0)
    original_id = (library.stat().st_dev, library.stat().st_ino)
    def current():
        info=library.stat()
        if (info.st_dev, info.st_ino) != original_id:
            raise ValueError('The selected media library has changed; reopen the tool.')
    s.service._current = current
    source = library if which == 'library' else s.job
    moved = tmp_path / 'original'
    foreign = {}
    def replace():
        assert not moved.exists()
        source.rename(moved)
        # Replacement includes the same path names and valid copied bytes.
        # The run may not claim them or erase its apparent temporary stage.
        shutil.copytree(moved, source)
        marker = s.job / 'foreign-marker'; marker.write_bytes(b'foreign')
        foreign.update({p.relative_to(source): p.read_bytes() for p in source.rglob('*') if p.is_file()})
    original_lock = store.project_lock
    @contextmanager
    def lock(*args, **kwargs):
        with original_lock(*args, **kwargs):
            if boundary == 'lock': replace()
            yield
    monkeypatch.setattr(store,'project_lock',lock)
    original_admission=s.service._admission
    @contextmanager
    def admission(*args, **kwargs):
        with original_admission(*args, **kwargs) as lease:
            if boundary == 'admission': replace()
            yield lease
    s.service._admission=admission
    def convert(*args, **kwargs):
        result=s.convert(*args, **kwargs)
        if boundary == 'after_convert': replace()
        return result
    monkeypatch.setattr(store.media_worker,'convert_item',convert)
    original_publish=store.publish_noreplace
    def publish(*args, **kwargs):
        result=original_publish(*args, **kwargs)
        if boundary == 'after_publish': replace()
        return result
    monkeypatch.setattr(store,'publish_noreplace',publish)
    def progress(done,total,phase):
        if boundary == 'before_convert' and phase.startswith('Converting'): replace()
        if boundary == 'last_progress' and phase.startswith('Verified'): replace()
    with pytest.raises(ValueError,match='directory has changed|library has changed'):
        s.service.run(s.job.name,progress=progress)
    assert moved.is_dir() and foreign
    actual={p.relative_to(source): p.read_bytes() for p in source.rglob('*') if p.is_file()}
    assert actual == foreign


def test_stage_replacement_is_retained_without_receipt(tmp_path,monkeypatch):
    s=scenario(tmp_path,monkeypatch,count=1,existing=0)
    moved=tmp_path/'original-stage'; foreign={}
    def convert(job,definition,row,stage,ffmpeg,**kwargs):
        result=s.convert(job,definition,row,stage,ffmpeg,**kwargs)
        stage.rename(moved); shutil.copytree(moved,stage)
        (stage/'foreign-marker').write_bytes(b'foreign')
        foreign['stage']=stage
        foreign['files']={p.name:p.read_bytes() for p in stage.iterdir()}
        return result
    monkeypatch.setattr(store.media_worker,'convert_item',convert)
    with pytest.raises(ValueError,match='stage directory has changed'):
        s.service.run(s.job.name)
    assert moved.is_dir()
    assert {p.name:p.read_bytes() for p in foreign['stage'].iterdir()}==foreign['files']
    assert not list((s.job/'results').iterdir())
    assert s.state['status']=='failed'
