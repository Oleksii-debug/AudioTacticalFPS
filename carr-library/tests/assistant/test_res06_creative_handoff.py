"""Independent creative fixture oracle; actual model execution is a separate gate."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from res06_creative_handoff import ASSET, declared_language, goal, validate_scene

UK, EN = 'local-uk:voice', 'local-en:voice'


def fixture():
    return {
        'input_kind': 'script', 'output_format': 'wav', 'sample_rate': 24000, 'export_stems': True,
        'roles': [dict(name=name, voice=voice, language=language, pan=pan, rate=0, pitch=0,
                       volume=1, effects=()) for name, voice, language, pan in
                  [('Guide', UK, 'uk', -1), ('Guest', EN, 'en', 1), ('Narrator', 'sapi5:default', 'en', 0)]],
        'scenes': [{'events': [
            dict(kind='line', role='Guide', literal=False, text='Що сховано в оранжереї?', delivery={'profile': 'question'}),
            dict(kind='pause', seconds=0.25),
            dict(kind='line', role='Guest', literal=False, text='A rare orchid survived.', delivery={'profile': 'statement'})],
            'music': dict(mood='calm', tempo=90, gain=0.1, seed=7, engine='procedural', model_manifest=None),
            'clips': [dict(asset=ASSET, start=0, duration=0.2, gain_db=-18, track='ambience',
                           pan=0, trim_start=0, fade_in=0, fade_out=0)]}]}


def test_goal_not_a_script():
    value = goal(UK, EN)
    assert UK in value and EN in value and ASSET in value
    assert fixture()['scenes'][0]['events'][0]['text'] not in value
    assert fixture()['scenes'][0]['events'][2]['text'] not in value


@pytest.mark.parametrize('voices', [(UK, UK), ('', EN), (UK, None)])
def test_invalid_voice_selection(voices):
    with pytest.raises(ValueError):
        goal(*voices)


def test_complete_creative_scene():
    source = fixture()
    before = deepcopy(source)
    assert validate_scene(source, UK, EN) == ('Що сховано в оранжереї?', 'A rare orchid survived.')
    assert source == before


@pytest.mark.parametrize('path,value', [
    (('output_format',), 'mp3'), (('sample_rate',), 48000), (('export_stems',), False),
    (('roles', 0, 'voice'), 'invented:voice'), (('roles', 1, 'voice'), UK),
    (('roles', 0, 'language'), 'en'), (('roles', 2, 'voice'), 'invented:voice'), (('roles', 1, 'pan'), 0), (('roles', 0, 'rate'), 1),
    (('scenes', 0, 'events', 1, 'seconds'), 0.5),
    (('scenes', 0, 'events', 0, 'delivery'), None),
    (('scenes', 0, 'events', 2, 'delivery'), {'profile': 'dry'}),
    (('scenes', 0, 'events', 2, 'selected_take'), 'unknown.wav'),
    (('scenes', 0, 'events', 0, 'text'), 'Ви готові?'),
    (('scenes', 0, 'events', 0, 'text'), 'Is it here?'),
    (('scenes', 0, 'music'), None), (('scenes', 0, 'music', 'seed'), 8),
    (('scenes', 0, 'music', 'engine'), 'musicgen'),
    (('scenes', 0, 'clips'), []), (('scenes', 0, 'clips', 0, 'asset'), 'invented.wav'),
    (('scenes', 0, 'clips', 0, 'duration'), 0.3), (('scenes', 0, 'clips', 0, 'gain_db'), -12),
    (('scenes', 0, 'clips', 0, 'track'), 'music'),
    (('master_effects',), [{'kind': 'unexpected'}]), (('markers',), ['unexpected']),
])
def test_reject_changed_fixture(path, value):
    source = fixture()
    cursor = source
    for key in path[:-1]:
        cursor = cursor[key]
    cursor[path[-1]] = value
    before = deepcopy(source)
    with pytest.raises(ValueError):
        validate_scene(source, UK, EN)
    assert source == before


def test_ordinary_parser_contract():
    from carr_library.audio.production import parse_script
    script = (f'[output format=wav sample_rate=24000 stems=true]\n'
              f'[role Guide voice="{UK}" language=uk pan=left]\n'
              f'[role Guest voice="{EN}" language=en pan=right]\n'
              '[music mood=calm tempo=90 gain=0.1 seed=7]\n'
              '[delivery profile=question]\nGuide: Що сховано в оранжереї?\n'
              '[pause 0.25]\n[delivery profile=statement]\nGuest: A rare orchid survived.\n'
              f'[clip "{ASSET}" start=0 duration=0.2 gain_db=-18 track=ambience]')
    assert validate_scene(parse_script(script).to_dict(), UK, EN) == (
        'Що сховано в оранжереї?', 'A rare orchid survived.')


@pytest.mark.parametrize('languages,requested,expected', [
    (('en-US',), 'en', True), (('uk-UA',), 'uk', True),
    (('en', 'uk'), 'uk', True), (('en-US',), 'uk', False), ((), 'en', False),
])
def test_declared_voice_language(languages, requested, expected):
    assert declared_language(SimpleNamespace(languages=languages), requested) is expected
