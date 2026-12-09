"""Named voice admission refuses stale runtime identities before dispatch."""
from hashlib import sha256
from types import SimpleNamespace

import pytest

from carr_library.audio import kx47_named_voice as named


class DispatchReached(Exception):
    """Stop a valid synthesis at the output boundary, before any worker."""


@pytest.fixture
def selected_voice(tmp_path, monkeypatch):
    root = tmp_path / 'runtime'
    root.mkdir()
    names = ('encoder', 'converter', 'script', 'interpreter')
    for name in names:
        (root / name).write_bytes(name.encode())
    reviews = []
    dispatches = []
    cancelled = [False]

    def identity(toolkit, *, cancelled=lambda: False):
        assert toolkit == root
        named._stopped(cancelled)
        reviews.append(toolkit)
        result = {name: sha256((toolkit / name).read_bytes()).hexdigest()
                  for name in names}
        return result

    pinned = identity(root)
    reviews.clear()
    monkeypatch.setattr(named, 'openvoice_transfer_identity', identity)
    manifest = SimpleNamespace(settings={'runtime': pinned}, license='synthetic',
                               revision='test', cache_identity=lambda: {'test': 'revision'},
                               manifest_sha256='b' * 64)
    profile = SimpleNamespace(id='p', name='Approved voice', enabled=True, engine=named.ENGINE,
                              manifest_sha256=manifest.manifest_sha256)
    store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda _: profile))
    engine = named.NamedOpenVoiceEngine(store, profile, None)
    carriers = {'uk': ('base:uk', 'a'), 'en': ('base:en', 'b')}
    monkeypatch.setattr(engine, '_selected', lambda *_: (manifest, root, carriers, root / 'profile.npz'))
    monkeypatch.setattr(engine, '_verified_carrier', lambda row, language, _:
                        named.Voice(row[0], language, (language,), 'base'))

    def output(path):
        dispatches.append(path)
        raise DispatchReached

    monkeypatch.setattr(named, '_output', output)
    destination = tmp_path / 'take.wav'

    def invoke(operation):
        if operation == 'voices':
            return engine.voices(cancelled=lambda: cancelled[0])
        if operation == 'cache':
            return engine.cache_identity(engine.voice_id, cancelled=lambda: cancelled[0])
        return engine.synthesize('Synthetic test', destination, voice=engine.voice_id,
                                 language='uk', cancelled=lambda: cancelled[0])

    return SimpleNamespace(root=root, invoke=invoke, reviews=reviews, dispatches=dispatches,
                           destination=destination, cancelled=cancelled, engine=engine)


@pytest.mark.parametrize('operation', ['voices', 'cache', 'synthesize'])
@pytest.mark.parametrize('component', ['encoder', 'converter', 'script', 'interpreter'])
def test_changed_runtime_is_refused_before_dispatch(selected_voice, operation, component):
    fixture = selected_voice
    path = fixture.root / component
    original = path.read_bytes()
    path.write_bytes(bytes([original[0] ^ 1]) + original[1:])  # same-size mutation
    with pytest.raises(named.EngineUnavailable, match='OpenVoice model changed'):
        fixture.invoke(operation)
    assert fixture.reviews == [fixture.root]
    assert not fixture.dispatches
    assert not fixture.destination.exists()
    path.write_bytes(original)
    if operation == 'synthesize':
        with pytest.raises(DispatchReached):
            fixture.invoke(operation)
        assert fixture.dispatches == [fixture.destination]
    elif operation == 'voices':
        assert fixture.invoke(operation)[0].languages == ('uk', 'en')
    else:
        assert fixture.invoke(operation)['adapter'] == 'kx47-registered-voice-7'


@pytest.mark.parametrize('operation', ['voices', 'cache', 'synthesize'])
def test_missing_runtime_is_refused_before_dispatch(selected_voice, operation):
    fixture = selected_voice
    (fixture.root / 'converter').unlink()
    with pytest.raises(FileNotFoundError):
        fixture.invoke(operation)
    assert not fixture.dispatches
    assert not fixture.destination.exists()


@pytest.mark.parametrize('operation', ['voices', 'cache', 'synthesize'])
def test_runtime_review_observes_cancellation(selected_voice, operation, monkeypatch):
    fixture = selected_voice
    original = named.openvoice_transfer_identity

    def cancelling_identity(toolkit, *, cancelled):
        result = original(toolkit, cancelled=cancelled)
        fixture.cancelled[0] = True
        return result

    monkeypatch.setattr(named, 'openvoice_transfer_identity', cancelling_identity)
    with pytest.raises(InterruptedError):
        fixture.invoke(operation)
    assert fixture.reviews == [fixture.root]
    assert not fixture.dispatches
    assert not fixture.destination.exists()
