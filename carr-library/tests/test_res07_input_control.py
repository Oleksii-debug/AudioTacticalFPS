"""Bound input admission and reject malformed transcription controls."""
from pathlib import Path
import hashlib
from threading import Event

import pytest
from carr_library import transcription_service as service
from tests.test_res07_input_identity import job, _replace


@pytest.mark.parametrize('limit', [1, 3, 1000])
def test_source_iterator_stops_at_first_excess_item(monkeypatch, limit):
    monkeypatch.setattr(service, 'MAX_INPUTS', limit)
    observed = []

    def sources():
        for number in range(limit + 10):
            observed.append(number)
            yield 'unused.wav'

    def unexpected_path(*args):
        pytest.fail('Oversized selection must fail before filesystem admission')

    monkeypatch.setattr(service, 'local_path', unexpected_path)
    with pytest.raises(ValueError, match='files or folders'):
        service.selected_inputs(sources())
    assert len(observed) == limit + 1


def test_source_iterator_honors_cancel_before_consumption():
    observed = []

    def sources():
        observed.append(True)
        yield 'unused.wav'

    with pytest.raises(InterruptedError):
        service.selected_inputs(sources(), cancelled=lambda: True)
    assert not observed


def test_source_iterator_honors_cancel_during_materialization():
    observed = []

    def sources():
        for number in range(10):
            observed.append(number)
            yield 'unused.wav'

    with pytest.raises(InterruptedError):
        service.selected_inputs(sources(), cancelled=lambda: bool(observed))
    assert observed == [0]


@pytest.mark.parametrize('source', ['file.wav', b'file.wav', Path('file.wav')])
def test_scalar_source_is_not_a_sequence(monkeypatch, source):
    def unexpected_path(*args):
        pytest.fail('Scalar selection must fail before filesystem admission')

    monkeypatch.setattr(service, 'local_path', unexpected_path)
    with pytest.raises(ValueError, match='sequence'):
        service.selected_inputs(source)


def test_directory_enumeration_checks_cancel_per_child(tmp_path, monkeypatch):
    folder = tmp_path / 'sources'
    folder.mkdir()
    for number in range(8):
        (folder / f'{number}.wav').write_bytes(b'test')
    old_iterdir = Path.iterdir
    observed = []

    def listing(path):
        for child in old_iterdir(path):
            if path == folder:
                observed.append(child)
            yield child

    monkeypatch.setattr(Path, 'iterdir', listing)
    with pytest.raises(InterruptedError):
        service.selected_inputs([folder], cancelled=lambda: bool(observed))
    assert len(observed) == 1


def test_valid_unicode_and_video_selection_preserve_identity(tmp_path):
    folder = tmp_path / 'Записи'
    folder.mkdir()
    for name in ('англійська.wav', 'українська.mp3', 'дві-мови.mp4'):
        (folder / name).write_bytes(name.encode())
    (folder / 'note.txt').write_bytes(b'ignored')
    accepted = service.selected_inputs(iter([folder]))
    assert {row[2] for row in accepted} == {'англійська.wav', 'українська.mp3', 'дві-мови.mp4'}
    for path, root, relative, size, identity in accepted:
        assert path == root / relative
        assert size == len(path.read_bytes())
        assert identity == service.file_identity(path.stat())


@pytest.mark.parametrize('action,flag_name', [('pause', 'pause.flag'), ('resume', 'pause.flag'), ('stop', 'stop.flag')])
def test_nonempty_control_is_rejected_without_mutation(tmp_path, monkeypatch, action, flag_name):
    instance = object.__new__(service.TranscriptionService)
    monkeypatch.setattr(instance, '_job', lambda identity: tmp_path)
    flag = tmp_path / flag_name
    original = b'not an empty protocol control'
    flag.write_bytes(original)
    before = hashlib.sha256(original).hexdigest()
    with pytest.raises(ValueError, match='empty owned file'):
        instance.control('a'*32, action)
    assert hashlib.sha256(flag.read_bytes()).hexdigest() == before


def test_valid_empty_controls_are_idempotent(tmp_path, monkeypatch):
    instance = object.__new__(service.TranscriptionService)
    monkeypatch.setattr(instance, '_job', lambda identity: tmp_path)
    for action, name in [('pause', 'pause.flag'), ('stop', 'stop.flag')]:
        instance.control('a'*32, action)
        instance.control('a'*32, action)
        assert (tmp_path / name).read_bytes() == b''
    instance.control('a'*32, 'resume')
    instance.control('a'*32, 'resume')
    assert not (tmp_path / 'pause.flag').exists()
    assert (tmp_path / 'stop.flag').exists()


def test_metadata_listing_passes_cancellation_to_definition(tmp_path, monkeypatch):
    instance = object.__new__(service.TranscriptionService)
    instance.root = tmp_path
    identity = 'a'*32
    (tmp_path / identity).mkdir()
    cancel = lambda: False
    observed = []

    def definition(job_id, *, verify_inputs, cancelled=lambda: False):
        observed.append((job_id, verify_inputs, cancelled))
        return {'id': job_id, 'title': 'Заголовок', 'inputs': [1]}

    monkeypatch.setattr(instance, 'definition', definition)
    assert instance.jobs(cancelled=cancel) == ({'id': identity, 'title': 'Заголовок', 'inputs': 1},)
    assert observed == [(identity, False, cancel)]


def test_empty_job_listing_honors_cancel(tmp_path):
    instance = object.__new__(service.TranscriptionService)
    instance.root = tmp_path / 'missing'
    with pytest.raises(InterruptedError):
        instance.jobs(cancelled=lambda: True)


@pytest.mark.parametrize('cancel_phase', ['before', 'after'])
def test_metadata_only_definition_honors_cancel(tmp_path, monkeypatch, cancel_phase):
    instance = object.__new__(service.TranscriptionService)
    monkeypatch.setattr(instance, '_job', lambda identity: tmp_path)
    (tmp_path / 'job.json').write_text('{}')
    called = []
    value = {'id': 'a'*32}

    def read(*args, **kwargs):
        called.append('read')
        return value, b'{}'

    monkeypatch.setattr(service, '_read_json_snapshot', read)
    monkeypatch.setattr(service, 'validate_definition', lambda value, **kw: value)
    with pytest.raises(InterruptedError):
        instance.definition('a'*32, verify_inputs=False,
                            cancelled=lambda: cancel_phase == 'before' or bool(called))
    assert called == ([] if cancel_phase == 'before' else ['read'])


@pytest.mark.parametrize('boundary', ['job-directory', 'initial-recheck', 'digest', 'final-recheck'])
def test_saved_job_listing_settles_stop_before_classification_or_next_read(job, tmp_path, monkeypatch, boundary):
    original_root, value = job
    library = tmp_path / 'reopened'
    root = library / service.DIRECTORY / value['id']
    root.parent.mkdir(parents=True)
    original_root.rename(root)
    instance = service.TranscriptionService(library)
    expected = instance.jobs()
    assert expected == ({'id': value['id'], 'title': value['title'], 'inputs': 2},)
    definition = root / 'job.json'
    original = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
    stopped = Event()
    later = []
    stats = 0
    actual_job, actual_regular, actual_digest = instance._job, service.regular, service.digest_file

    def observed_job(identity):
        path = actual_job(identity)
        if boundary == 'job-directory':
            stopped.set()
        return path

    def observed_regular(path):
        nonlocal stats
        path = Path(path)
        if stopped.is_set():
            later.append(('stat', path.name))
        if path == definition:
            stats += 1
        hit = path == definition and (boundary == 'initial-recheck' and stats == 2
                                      or boundary == 'final-recheck' and stats == 3)
        if hit:
            _replace(path)
        result = actual_regular(path)
        if hit:
            stopped.set()
        return result

    def observed_digest(path, **kwargs):
        path = Path(path)
        if stopped.is_set():
            later.append(('digest', path.name))
        hit = path == definition and boundary == 'digest'
        if hit:
            raw = original[path]
            changed = raw.replace(b'Synthetic', b'Synthetix')
            assert changed != raw and len(changed) == len(raw)
            path.write_bytes(changed)
        result = actual_digest(path, **kwargs)
        if hit:
            stopped.set()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(instance, '_job', observed_job)
        patch.setattr(service, 'regular', observed_regular)
        patch.setattr(service, 'digest_file', observed_digest)
        with pytest.raises(InterruptedError, match='stopped'):
            instance.jobs(cancelled=stopped.is_set)
    assert stopped.is_set() and later == []
    for path, raw in original.items():
        if boundary == 'digest' and path == definition:
            assert path.read_bytes() == raw.replace(b'Synthetic', b'Synthetix')
            path.write_bytes(raw)
        else:
            assert path.read_bytes() == raw
    assert instance.jobs() == expected
    assert instance.definition(value['id']) == value
    assert all(path.read_bytes() == raw for path, raw in original.items())
    assert not Path(value['source_provenance'][0]['path']).exists()


def test_missing_job_namespace_settles_stop_after_existence_observation(tmp_path, monkeypatch):
    instance = service.TranscriptionService(tmp_path)
    assert instance.jobs() == ()
    stop = Event()
    exists = Path.exists
    def observed(path):
        result = exists(path)
        if path == instance.root:
            stop.set()
        return result
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'exists', observed)
        with pytest.raises(InterruptedError, match='stopped'):
            instance.jobs(cancelled=stop.is_set)
    assert stop.is_set() and not instance.root.exists()
    assert instance.jobs() == ()
