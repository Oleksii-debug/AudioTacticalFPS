"""Fresh discovery/review and dispatch use the current local catalogue.

The engines are controlled local adapters. No synthesis, native UI or model
inference is asserted by these tests.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import runtime_settings
from carr_library.assistant import production as p
from carr_library.audio.engines import Voice, VoiceRegistry


MIB = 1024 ** 2
VOICE = 'fixture:voice'


def voice(identity=VOICE, languages=('uk', 'en'), available=True):
    return Voice(id=identity, name=identity, engine='fixture',
                 languages=languages, available=available)


class Catalogue:
    id = 'fixture'

    def __init__(self, rows):
        self.rows = rows
        self.reads = 0

    def voices(self, *, cancelled=lambda: False):
        self.reads += 1
        return tuple(self.rows)


def adapter(tmp_path, *, registry=None):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()

    def forbidden(*args, **kwargs):
        pytest.fail('A catalogue review or rejected dispatch must not render.')

    return p.LocalProduction(private, registry=registry, renderer=forbidden), output


def test_voice_discovery_refreshes_injected_registry(tmp_path):
    engine = Catalogue([voice()])
    production, _ = adapter(tmp_path, registry=VoiceRegistry([engine]))
    assert production.voices()[0].id == VOICE
    engine.rows = [voice('fixture:other')]
    assert [row.id for row in production.voices()] == ['fixture:other']
    assert engine.reads == 2


@pytest.mark.parametrize('rows', [[], [voice(available=False)], [voice(), voice()]])
def test_direct_review_rejects_stale_voice_catalogue(tmp_path, rows):
    engine = Catalogue([voice()])
    registry = VoiceRegistry([engine])
    production, output = adapter(tmp_path, registry=registry)
    registry.voices()  # prior successful discovery, not current approval
    engine.rows = rows
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        production.review_audio_choices({'text': 'Привіт.', 'input_kind': 'script', 'voice_ids': [VOICE], 'language': 'uk'},
                                        max_bytes=2 * MIB, render=True)
    assert engine.reads == 2
    assert not list(output.iterdir())


def test_newly_installed_voice_is_visible_at_review(tmp_path):
    engine = Catalogue([])
    registry = VoiceRegistry([engine])
    production, output = adapter(tmp_path, registry=registry)
    registry.voices()
    engine.rows = [voice()]
    args = {'text': 'Привіт.', 'input_kind': 'script', 'voice_ids': [VOICE], 'language': 'uk'}
    assert production.review_audio_choices(args, max_bytes=2 * MIB, render=True) == args
    assert engine.reads == 2 and not list(output.iterdir())


def test_implicit_language_uses_current_order_not_stale_cache(tmp_path):
    engine = Catalogue([voice(languages=('en', 'uk'))])
    registry = VoiceRegistry([engine])
    production, output = adapter(tmp_path, registry=registry)
    registry.voices()
    engine.rows = [voice(languages=('uk', 'en'))]
    args = {'text': 'Привіт.', 'input_kind': 'script', 'voice_ids': [VOICE]}
    reviewed = production.review_audio_choices(args, max_bytes=2 * MIB, render=False)
    assert reviewed == {**args, 'language': 'uk'} and 'language' not in args
    assert engine.reads == 2 and not list(output.iterdir())


def test_auto_registry_observes_changed_configured_engine_set(tmp_path, monkeypatch):
    old = Catalogue([voice()])
    new = Catalogue([voice('fixture:new')])
    registries = [VoiceRegistry([old]), VoiceRegistry([new])]
    calls = []
    def factory(root, *, ffmpeg):
        calls.append(root)
        return registries[len(calls) - 1]
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry', factory, raising=False)
    monkeypatch.setattr(p, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    production, output = adapter(tmp_path)
    assert production.voices()[0].id == VOICE
    assert production.voices()[0].id == 'fixture:new'
    assert calls == [production.private_root] * 2
    assert not list(output.iterdir())


def test_dispatch_rebuilds_auto_registry_after_review(tmp_path, monkeypatch):
    old = Catalogue([voice()])
    new = Catalogue([])
    registries = [VoiceRegistry([old]), VoiceRegistry([new])]
    calls = []
    def factory(root, *, ffmpeg):
        calls.append(root)
        return registries[len(calls) - 1]
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry', factory, raising=False)
    monkeypatch.setattr(p, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    production, output = adapter(tmp_path)
    args = {'text': 'Привіт.', 'input_kind': 'script', 'voice_ids': [VOICE], 'language': 'uk'}
    approved = production.review_audio_choices(args, max_bytes=2 * MIB, render=True)
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        production({**approved, 'operation_id': 'a' * 32, '_artifact_budget_bytes': 2 * MIB},
                   output, lambda: False, lambda _: None)
    assert calls == [production.private_root] * 2
    assert old.reads == new.reads == 1 and not list(output.iterdir())


def test_legacy_registry_keeps_caller_owned_instance(tmp_path):
    class Legacy:
        def voices(self):
            return [voice()]
    registry = Legacy()
    production, _ = adapter(tmp_path, registry=registry)
    assert production._registry() is registry
    assert production.voices()[0].id == VOICE


def test_cancelled_refresh_never_publishes_inventory(tmp_path):
    stopped = False
    class CancelledCatalogue(Catalogue):
        def voices(self, *, cancelled=lambda: False):
            nonlocal stopped
            stopped = True
            return super().voices(cancelled=cancelled)
    registry = VoiceRegistry([CancelledCatalogue([voice()])])
    production, _ = adapter(tmp_path, registry=registry)
    with pytest.raises(InterruptedError):
        production.voices(cancelled=lambda: stopped)
    assert registry._voices is None


def test_dispatch_reuses_exact_admitted_binary_for_catalogue_and_renderer(tmp_path, monkeypatch):
    from hashlib import sha256
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    first = tmp_path / 'ffmpeg-first'
    second = tmp_path / 'ffmpeg-second'
    resolved, configured, rendered = [], [], []
    registry = VoiceRegistry([Catalogue([voice()])])
    def resolve(selected):
        resolved.append(selected)
        return first if len(resolved) == 1 else second
    def factory(root, *, ffmpeg):
        assert root == private
        configured.append(ffmpeg)
        return registry
    def renderer(plan, project, *, engine, ffmpeg, **kwargs):
        assert engine is registry
        rendered.append(ffmpeg)
        project.mkdir()
        master = project / 'master.wav'
        raw = b'Synthetic artifact, no real audio qualification.'
        master.write_bytes(raw)
        return {'status': 'complete', 'output': str(master), 'files': [
            {'name': master.name, 'size': len(raw), 'sha256': sha256(raw).hexdigest()}]}
    monkeypatch.setattr(p, 'resolve_ffmpeg', resolve)
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry', factory)
    production = p.LocalProduction(private, renderer=renderer)
    result = production({'text': 'Привіт.', 'voice_ids': [VOICE], 'language': 'uk',
                         'operation_id': 'a' * 32, '_artifact_budget_bytes': 2 * MIB},
                        output, lambda: False, lambda _: None)
    assert result['artifacts'] and resolved == [None]
    assert configured == rendered == [first]
