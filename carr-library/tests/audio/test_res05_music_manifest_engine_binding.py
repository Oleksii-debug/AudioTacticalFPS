"""Shared production model inventory must not confuse distinct engines.

Synthetic resolver only; no model inference or installed runtime claim.
"""
from itertools import permutations
from types import SimpleNamespace

import pytest

from carr_library.audio.models import MusicCue, Scene
from carr_library.audio.production import _render_input_inventory

ENGINES = ('ace-step', 'musicgen', 'fluidsynth')
REF = 'shared/manifest.json'


def _scene(index, engine, reference):
    return Scene(id=f'scene-{index}', title=f'Scene {index}', events=(),
                 music=MusicCue(engine=engine, model_manifest=reference),
                 minimum_duration=1)


def _inventory(tmp_path, specs, calls):
    def resolve(reference, engine):
        calls.append((reference, engine))
        return SimpleNamespace(
            engine=engine,
            cache_identity=lambda: {'engine': engine, 'ref': reference},
        )
    plan = SimpleNamespace(scenes=tuple(
        _scene(index, engine, ref) for index, (engine, ref) in enumerate(specs)
    ))
    return _render_input_inventory(
        plan, tmp_path, cancelled=lambda: False, selected_music_model=resolve)


@pytest.mark.parametrize('first,second', list(permutations(ENGINES, 2)))
def test_conflicting_shared_manifest(tmp_path, first, second):
    calls = []
    with pytest.raises(ValueError, match='cannot be shared by different music engines'):
        _inventory(tmp_path, [(first, REF), (second, REF)], calls)
    assert calls == [(REF, first)]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('engine', ENGINES)
def test_same_engine_reuses_inventory(tmp_path, engine):
    calls = []
    _, _, models, identities, _ = _inventory(
        tmp_path, [(engine, REF), ('procedural', None), (engine, REF)], calls)
    assert calls == [(REF, engine)]
    assert models[REF].engine == engine
    assert identities[REF]['engine'] == engine


@pytest.mark.parametrize('first,second', list(permutations(ENGINES, 2)))
def test_distinct_refs_remain_independent(tmp_path, first, second):
    calls = []
    _, _, models, identities, _ = _inventory(
        tmp_path, [(first, REF), (second, 'other/manifest.json')], calls)
    assert calls == [(REF, first), ('other/manifest.json', second)]
    assert [model.engine for model in models.values()] == [first, second]
    assert [identity['engine'] for identity in identities.values()] == [first, second]
