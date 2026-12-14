from pathlib import Path
from hashlib import sha256
import pytest
from carr_library import transcription_subtitles as subtitles
from carr_library.research import export_file


@pytest.mark.parametrize('boundary', ['close', 'final-lstat'])
def test_saved_subtitle_consumer_stops_before_writer_and_reopens(tmp_path, monkeypatch, boundary):
    root = tmp_path / 'library'
    root.mkdir()
    original = root / 'original.wav'
    original.write_bytes(b'unchanged synthetic original')
    project = dict(schema=subtitles.SCHEMA, id='a' * 32, title='Субтитри',
        source=dict(job_id='b' * 32, run_id='c' * 32, completion_sha256='1' * 64,
                    output_path='outputs/transcript.json', output_sha256='2' * 64,
                    input_path='inputs/original.wav', input_sha256=sha256(original.read_bytes()).hexdigest(),
                    original_cues_sha256='4' * 64), duration_ms=1500,
        cues=[dict(id='cue-000001', start_ms=0, end_ms=1000, text='Старий текст', speakers=[])],
        speaker_annotation=None)
    destination = tmp_path / 'Редаговані субтитри.json'
    first = subtitles.save_project(project, destination, private_root=root)
    before = destination.read_bytes()
    loaded, observed = subtitles.load_project(destination)
    assert loaded == project and observed == first['sha256'] == sha256(before).hexdigest()
    revised = subtitles.revise_cue(loaded, 0, text='Новий текст', start_ms=0, end_ms=1100, speakers=['Автор'])
    cancelled = False
    in_fingerprint = False
    fingerprint_done = False
    writer_calls = []
    original_close = export_file.os.close
    original_lstat = Path.lstat
    fingerprint = export_file._content_fingerprint
    writer = subtitles.write_export

    def observe_close(descriptor):
        nonlocal cancelled
        original_close(descriptor)
        if in_fingerprint and boundary == 'close':
            cancelled = True

    def observe_lstat(path, *args, **kwargs):
        nonlocal cancelled
        if path == destination and fingerprint_done and boundary == 'final-lstat':
            cancelled = True
        return original_lstat(path, *args, **kwargs)

    def observe_fingerprint(*args, **kwargs):
        nonlocal in_fingerprint, fingerprint_done
        in_fingerprint = True
        try:
            result = fingerprint(*args, **kwargs)
        finally:
            in_fingerprint = False
        fingerprint_done = True
        return result

    def observe_writer(*args, **kwargs):
        writer_calls.append(True)
        return writer(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(export_file.os, 'close', observe_close)
        patch.setattr(Path, 'lstat', observe_lstat)
        patch.setattr(export_file, '_content_fingerprint', observe_fingerprint)
        patch.setattr(subtitles, 'write_export', observe_writer)
        with pytest.raises(TimeoutError, match='destination was not changed'):
            subtitles.save_project(revised, destination, private_root=root,
                                   expected_sha256=observed, cancelled=lambda: cancelled)

    assert cancelled and fingerprint_done
    assert destination.read_bytes() == before
    assert subtitles.load_project(destination) == (loaded, observed)
    assert original.read_bytes() == b'unchanged synthetic original'
    assert not list(tmp_path.glob('.research-export-*'))
    retry = subtitles.save_project(revised, destination, private_root=root, expected_sha256=observed)
    assert subtitles.load_project(destination) == (revised, retry['sha256'])
    assert retry['sha256'] == sha256(destination.read_bytes()).hexdigest() != observed
    assert revised['source'] == loaded['source'] and revised['id'] == loaded['id']
    assert not list(tmp_path.glob('.research-export-*'))
    assert writer_calls == [], 'cancelled destination capture must not enter the writer'
