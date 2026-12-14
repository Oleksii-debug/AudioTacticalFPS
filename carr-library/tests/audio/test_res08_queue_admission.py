import pytest
from carr_library.audio import playlist as p
from carr_library.audio.jobs import RenderCancelled

PROJECT = 'a' * 32
HASH = 'b' * 64

def row(**changes):
    return dict(asset=HASH + '.wav', label='Розділ 1', sha256=HASH,
                bytes=444, frames=100, sample_rate=16000, channels=2) | changes

def payload(*rows):
    value = p.QueueState(PROJECT).payload()
    value['items'] = list(rows)
    return value

@pytest.mark.parametrize('rate', [1, 7999, 192001, 384000])
def test_invalid_rate(rate):
    with pytest.raises(ValueError):
        p.parse_queue(payload(row(sample_rate=rate)), PROJECT)

@pytest.mark.parametrize('rate', [8000, 16000, 44100, 96000, 192000])
def test_valid_rate(rate):
    assert p.parse_queue(payload(row(sample_rate=rate)), PROJECT).items[0].sample_rate == rate

@pytest.mark.parametrize('channels,frames,size', [(1,1,44),(2,1,46),(1,100,243),(2,100,443)])
def test_pcm_needs_header(channels, frames, size):
    with pytest.raises(ValueError):
        p.parse_queue(payload(row(channels=channels, frames=frames, bytes=size)), PROJECT)

@pytest.mark.parametrize('channels', [1,2])
def test_exact_header_and_data(channels):
    size=44+100*channels*2
    assert p.parse_queue(payload(row(channels=channels,bytes=size)), PROJECT).items[0].bytes == size

@pytest.mark.parametrize('change', [dict(bytes=448),dict(frames=99),dict(sample_rate=44100),dict(channels=1)])
def test_duplicate_geometry_conflict(change):
    with pytest.raises(ValueError):
        p.parse_queue(payload(row(),row(**change)), PROJECT)

def test_duplicate_labels_preserved():
    state=p.parse_queue(payload(row(),row(label='Розділ 2')),PROJECT)
    assert len(state.items)==2 and state.items[0].asset==state.items[1].asset
    assert state.items[0].label != state.items[1].label

def test_cancelled_empty_queue(tmp_path):
    with pytest.raises(RenderCancelled):
        p.verify_items(tmp_path,p.QueueState(PROJECT),cancelled=lambda:True)

def test_cancelled_missing_queue(tmp_path):
    with pytest.raises(RenderCancelled):
        p.inspect_queue(tmp_path,PROJECT,cancelled=lambda:True)

def test_cancel_during_missing_queue_read(tmp_path,monkeypatch):
    flag=False
    def read(path):
        nonlocal flag
        flag=True
        return None,None
    monkeypatch.setattr(p,'_read',read)
    with pytest.raises(RenderCancelled):
        p.inspect_queue(tmp_path,PROJECT,cancelled=lambda:flag)

def test_empty_and_missing_without_cancel(tmp_path):
    assert p.verify_items(tmp_path,p.QueueState(PROJECT))==()
    assert p.inspect_queue(tmp_path,PROJECT) is None


@pytest.mark.parametrize(
    'boundary,expected_calls',
    [
        ('guard-identity', ['identity']),
        ('guard-provenance', ['identity', 'identity', 'provenance']),
        ('review-verify', ['verify']),
        ('review-wav', ['verify', 'wav']),
    ],
)
def test_legacy_review_stop_at_verified_boundaries(tmp_path, monkeypatch, boundary,
                                                   expected_calls):
    from types import SimpleNamespace
    from carr_library.audio import ffmpeg, legacy_playlist as migration
    from tests.audio.test_legacy_playlist import _fixture
    from carr_library.audio.legacy_playlist_state import NAME

    app, source, original, old = _fixture(tmp_path)
    original_bytes = original.read_bytes()
    queue_bytes = (source / NAME).read_bytes()
    review = migration.review_root(app.root, source)
    stopped = False
    calls = []
    real_identity = migration.native_identity
    real_provenance = migration.provenance
    real_verify = migration.verify_pcm
    real_wav_info = ffmpeg.wav_info

    def identity(path):
        nonlocal stopped
        calls.append('identity')
        result = real_identity(path)
        if boundary == 'guard-identity':
            stopped = True
        return result

    def provenance(*args, **kwargs):
        nonlocal stopped
        calls.append('provenance')
        result = real_provenance(*args, **kwargs)
        stopped = True
        return result

    def verify(*args, **kwargs):
        nonlocal stopped
        calls.append('verify')
        result = real_verify(*args, **kwargs)
        if boundary == 'review-verify':
            stopped = True
        return result

    def wav_info(path):
        nonlocal stopped
        calls.append('wav')
        result = real_wav_info(path)
        if boundary == 'review-wav':
            stopped = True
            return SimpleNamespace(frames=result.frames + 1, rate=result.rate,
                                   channels=result.channels)
        return result

    with monkeypatch.context() as patch:
        if boundary.startswith('guard'):
            patch.setattr(migration, 'native_identity', identity)
            patch.setattr(migration, 'provenance', provenance)
            with pytest.raises(InterruptedError, match='Historical queue import cancelled'):
                migration._guard(review, migration._check(lambda: stopped))
        else:
            patch.setattr(migration, 'verify_pcm', verify)
            patch.setattr(ffmpeg, 'wav_info', wav_info)
            with pytest.raises(InterruptedError, match='Historical queue import cancelled'):
                migration.review_root(app.root, source, cancelled=lambda: stopped)

    assert calls == expected_calls
    projects = app.root / 'audio-projects'
    assert not projects.exists() or not tuple(projects.iterdir())
    assert original.read_bytes() == original_bytes
    assert (source / NAME).read_bytes() == queue_bytes

    # An explicit retry uses the unchanged original and publishes only once.
    retry = migration.review_root(app.root, source)
    assert retry.raw == review.raw and retry.assets == review.assets
    imported = migration.import_reviewed(retry)
    store = p.PlaylistStore(app.root, imported.project_id)
    current = store.review()
    assert [item.label for item in current.state.items] == [
        item['label'] for item in old['items']
    ]
    assert (current.state.index, current.state.frame, current.state.accuracy) == (
        old['index'], old['frame'], 'historical_cursor')
    assert all(path.read_bytes() == original_bytes for path in store.paths(current))
    assert len(tuple(projects.iterdir())) == 1
    assert (source / NAME).read_bytes() == queue_bytes
    assert original.read_bytes() == original_bytes
