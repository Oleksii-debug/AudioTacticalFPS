"""Native speech controls must match the renderer's actual Role arguments."""
from pathlib import Path

import pytest

from carr_library.assistant import production as p
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.production import parse_script

BUDGET = 2 * 1024**2
VOICE = 'fixture:voice'


class Catalogue:
    id = 'fixture'

    def __init__(self, controls):
        self.controls = controls
        self.reads = 0

    def voices(self, *, cancelled=lambda: False):
        self.reads += 1
        return (Voice(VOICE, 'Fixture voice', ('en',), self.id, controls=self.controls),)


def setup(tmp_path, monkeypatch, controls, *, strict_registry=True):
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    engine = Catalogue(controls)
    def forbidden(*args, **kwargs):
        pytest.fail('A reviewed or rejected operation must not invoke the renderer.')
    registry = VoiceRegistry([engine]) if strict_registry else engine
    adapter = p.LocalProduction(root, registry=registry, renderer=forbidden)
    monkeypatch.setattr(p, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    return adapter, engine, output


def args_for(settings='', dialogue='Actor: Text.'):
    script = f'[role Actor voice={VOICE} language=en {settings}]\n{dialogue}'
    return {'text': script, 'input_kind': 'script', 'voice_ids': [VOICE], 'language': 'en'}


@pytest.mark.parametrize('setting,control', [('rate=2', 'rate'), ('pitch=-2', 'pitch'), ('volume=0.5', 'volume')])
def test_review_rejects_unadvertised_native_control(tmp_path, monkeypatch, setting, control):
    adapter, engine, output = setup(tmp_path, monkeypatch, tuple(c for c in ('rate','pitch','volume') if c != control))
    with pytest.raises(ValueError, match='advertise.*native.*'+control):
        adapter.review_audio_choices(args_for(setting), max_bytes=BUDGET, render=True)
    assert engine.reads == 1 and not list(output.iterdir())


@pytest.mark.parametrize('controls', [(), ('volume',), ('rate','pitch','volume')])
def test_default_controls_do_not_require_native_adjustment(tmp_path, monkeypatch, controls):
    adapter, _, _ = setup(tmp_path, monkeypatch, controls)
    args = args_for()
    assert adapter.review_audio_choices(args, max_bytes=BUDGET, render=True) == args


def test_supported_controls_and_structured_plan(tmp_path, monkeypatch):
    adapter, _, _ = setup(tmp_path, monkeypatch, ('rate','pitch','volume'))
    args = args_for('rate=2 pitch=1 volume=0.7')
    structured = {'script': parse_script(args['text'], voice=VOICE, language='en').to_dict()}
    assert adapter.review_audio_choices(structured, max_bytes=BUDGET, render=True) == structured


def test_dispatch_rechecks_removed_control(tmp_path, monkeypatch):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('rate','pitch','volume'))
    approved = adapter.review_audio_choices(args_for('pitch=2'), max_bytes=BUDGET, render=True)
    engine.controls = ('volume',)
    with pytest.raises(ValueError, match='advertise.*native.*pitch'):
        adapter({**approved, 'operation_id': 'a'*32, '_artifact_budget_bytes': BUDGET}, output,
                lambda: False, lambda _: None)
    assert engine.reads == 2 and not list(output.iterdir())


def test_unused_role_and_dsp_delivery_do_not_require_native_controls(tmp_path, monkeypatch):
    adapter, _, _ = setup(tmp_path, monkeypatch, ('volume',))
    args = args_for('pitch=2 rate=1', '[delivery tempo=1.1 pitch=1]\nNarrator: Text.')
    assert adapter.review_audio_choices(args, max_bytes=BUDGET, render=True) == args


def test_detached_plan_preserves_unavailable_native_control(tmp_path, monkeypatch):
    adapter, engine, _ = setup(tmp_path, monkeypatch, ('volume',))
    args = args_for('pitch=2')
    assert adapter.review_audio_choices(args, max_bytes=BUDGET, render=False) == args
    assert engine.reads == 0


@pytest.mark.parametrize('controls', ['volume', ('volume', None), 123])
@pytest.mark.parametrize('strict_registry', [True, False])
def test_malformed_control_inventory_is_rejected(tmp_path, monkeypatch, controls, strict_registry):
    adapter, _, output = setup(tmp_path, monkeypatch, controls, strict_registry=strict_registry)
    # The canonical registry rejects malformed Voice records at enumeration;
    # a legacy custom registry still needs the assistant's own admission gate.
    error = 'available, unambiguous local voice' if strict_registry else 'valid native control inventory'
    with pytest.raises(ValueError, match=error):
        adapter.review_audio_choices(args_for('volume=0.5'), max_bytes=BUDGET, render=True)
    if strict_registry:
        assert adapter.registry.notices[0]['available'] is False
    assert not list(output.iterdir())
