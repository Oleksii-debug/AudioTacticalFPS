"""One restored library, two independent faults, same public service path."""
from dataclasses import replace
from pathlib import Path
from hashlib import sha256
from uuid import uuid4
import shutil
import pytest
from carr_library.application import open_existing_library
from carr_library.audio import book_store, book_export
from carr_library.audio.book_audio import BookAudioService, accepted_book_exports
from fixtures_book import ToneEngine

FROZEN = Path(__file__).parent / 'retained-old'

def inventory(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}

@pytest.mark.parametrize('point', ['presence','identity'])
def test_old_library_prepare_save_then_export_retry(tmp_path, monkeypatch, point):
    original = inventory(FROZEN)
    restored = tmp_path / 'old-copy'
    shutil.copytree(FROZEN, restored)
    app = open_existing_library(restored / 'library')
    store = book_store.BookStore(app.root)
    old_plan_path, = (app.root / book_store.DIRECTORY / 'plans').glob('*.json')
    old_plan = store.load(old_plan_path.stem)
    workspace = old_plan.source['source_anchor']['workspace']
    old_plan_bytes = old_plan_path.read_bytes()
    old_export, = (restored / 'confirmed-exports').iterdir()
    old_render, = (app.root/'audio-projects'/old_plan.job_id(1)/'audio/renders').iterdir()
    export_bytes, render_bytes = inventory(old_export), inventory(old_render)
    engine = ToneEngine()
    def service():
        return BookAudioService(open_existing_library(app.root), workspace,
                                engine=engine, ffmpeg=Path('/usr/bin/ffmpeg'))
    books = service()
    # First prove the retained old output can be acknowledged without rendering.
    old_result, = books.run(old_plan.id, old_export.parent,
                            approval=books.review(old_plan,old_export.parent).fingerprint)
    assert old_result['reused'] and engine.calls == []
    new_plan = replace(old_plan, id=uuid4().hex)
    output = restored / 'composed-export'
    output.mkdir()
    new_path = store.path(new_plan.id,'plans')
    approved = books.review(new_plan,output)
    assert not approved.prepared
    save_error = InterruptedError('Stop during plan save')
    saved_stage = []
    original_unlink = Path.unlink
    def fail_publish(src,dst,**kwargs):
        assert Path(dst) == new_path
        saved_stage.append(Path(src))
        raise save_error
    def fail_unlink(path,*args,**kwargs):
        if saved_stage and Path(path) == saved_stage[0]:
            raise PermissionError(13,'Secondary plan cleanup error')
        return original_unlink(path,*args,**kwargs)
    with monkeypatch.context() as faults:
        faults.setattr(book_store,'publish_noreplace',fail_publish)
        faults.setattr(Path,'unlink',fail_unlink)
        with pytest.raises(InterruptedError) as caught:
            books.prepare(new_plan,output,approval=approved.fingerprint)
        assert caught.value is save_error
    assert not new_path.exists() and saved_stage[0].is_file()
    failed_save_bytes = saved_stage[0].read_bytes()
    assert engine.calls == [] and list(output.iterdir()) == []
    books.close()
    books = service()
    reviewed = books.review(new_plan,output)
    ready = books.prepare(new_plan,output,approval=reviewed.fingerprint)
    assert ready.prepared and books.load(new_plan.id).fingerprint == new_plan.fingerprint
    assert saved_stage[0].read_bytes() == failed_save_bytes
    # The newly prepared plan renders normally but copying its accepted PCM
    # to the external destination is interrupted, and cleanup also fails.
    export_error = InterruptedError('Stop during book export')
    stage = []
    original_copy = book_export.publish_new
    original_present = book_export.optional_present
    original_identity = book_export._directory_identity
    def fail_copy(source,destination,**kwargs):
        original_copy(source,destination,**kwargs)
        stage.append(Path(destination).parent)
        raise export_error
    def presence(path):
        if point=='presence' and stage and Path(path)==stage[0]:
            raise OSError('Secondary export presence failure')
        return original_present(path)
    def identity(path):
        if point=='identity' and stage and Path(path)==stage[0]:
            raise ValueError('Secondary export identity failure')
        return original_identity(path)
    with monkeypatch.context() as faults:
        faults.setattr(book_export,'publish_new',fail_copy)
        faults.setattr(book_export,'optional_present',presence)
        faults.setattr(book_export,'_directory_identity',identity)
        with pytest.raises(InterruptedError) as caught:
            books.run(new_plan.id,output,approval=ready.fingerprint)
        assert caught.value is export_error
    assert accepted_book_exports(export_error) == {}
    target = output/book_export.output_name(new_plan,1)
    assert not target.exists() and stage[0].is_dir()
    stage_bytes = inventory(stage[0]); assert stage_bytes
    render_calls = tuple(engine.calls); assert render_calls
    books.close()
    books = service()
    item, = books.run(new_plan.id,output,approval=books.review(new_plan,output).fingerprint)
    assert item['status']=='complete' and item['retained_completion'] and not item['reused']
    assert tuple(engine.calls)==render_calls
    item, = books.run(new_plan.id,output,approval=books.review(new_plan,output).fingerprint)
    assert item['reused'] and tuple(engine.calls)==render_calls
    assert inventory(stage[0])==stage_bytes
    assert saved_stage[0].read_bytes()==failed_save_bytes
    assert old_plan_path.read_bytes()==old_plan_bytes
    assert inventory(old_export)==export_bytes and inventory(old_render)==render_bytes
    assert inventory(FROZEN)==original
