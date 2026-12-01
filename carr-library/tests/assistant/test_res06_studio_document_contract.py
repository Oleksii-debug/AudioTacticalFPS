"""Pure Studio handoff coverage: formats/rates are plan fields, not codec tests."""
from dataclasses import replace

import pytest
from carr_library.audio.models import FORMATS, SAMPLE_RATES
from carr_library.audio.production import parse_script, plan_narration
from carr_library.audio.studio_document import (
    document_output_settings, reconstruct_studio_settings, validate_output_settings,
)


VOICE, LANGUAGE = 'fixture:actor', 'uk'
MIB = 1024 ** 2
SOURCES = [
    ('script', '[role Narrator voice=fixture:narrator language=en]\n'
     '[role Actor pan=left]\n[music mood=calm gain=0.15 seed=7]\n'
     '[delivery profile=dry tempo=1.02]\nNarrator: Hello.\n[pause 0.25]\n'
     '[language uk]\nActor: Привіт.\n'
     '[clip rain.wav id=rain-bed start=0 duration=1 gain_db=-18 track=ambience]\n'
     '[marker id=marker-one scene=scene-000001 position=0.2 label=Start]'),
    ('script', '[pause 0.25]\n[duration 1]'),
    ('script', '[role Narrator voice=fixture:explicit language=en]\nActor: Hello.'),
    ('narration', '[pause 7]\r\nLiteral text\fНова сторінка.\f'),
]


@pytest.mark.parametrize('mode,source', SOURCES, ids=['scene', 'voice-free', 'legacy', 'literal'])
@pytest.mark.parametrize('fmt', FORMATS)
@pytest.mark.parametrize('rate', SAMPLE_RATES)
def test_all_output_fields_roundtrip(mode, source, fmt, rate):
    parser = parse_script if mode == 'script' else plan_narration
    base = parser(source, title='Сцена / Scene', voice=VOICE, language=LANGUAGE)
    plan = replace(base, output_format=fmt, sample_rate=rate,
                   export_stems=(rate % 3 == 0), disk_budget_bytes=8*MIB)
    expected = plan.to_dict()
    v, lang, settings = reconstruct_studio_settings(plan)
    rebuilt = replace(parser(source, title=plan.title, voice=v, language=lang), **settings)
    assert rebuilt == plan
    assert plan.to_dict() == expected
    assert rebuilt.original_script == source
    assert validate_output_settings(settings) == settings


def payload(version):
    result = dict(kind='research-audio-studio', version=version, mode='LOCAL ONLY',
                  project_id='a'*32, title='Scene', voice=VOICE, language=LANGUAGE,
                  output_dir='unused', source_reference=None, draft={})
    if version >= 2:
        result['input_kind'] = 'script'
    if version == 3:
        result['output_settings'] = {'output_format': 'flac'}
    return result


@pytest.mark.parametrize('version', [1, 2, 3])
def test_document_versions(version):
    p = payload(version)
    assert document_output_settings(p, invalid_message='invalid') == p.get('output_settings', {})
    if version == 3:
        returned = document_output_settings(p, invalid_message='invalid')
        returned['output_format'] = 'wav'
        assert p['output_settings']['output_format'] == 'flac'


@pytest.mark.parametrize('value', [None, [], {'output_format': 'unknown'}, {'export_stems': 1},
    {'sample_rate': True}, {'sample_rate': 48000.0}, {'sample_rate': 48001},
    {'disk_budget_bytes': True}, {'disk_budget_bytes': MIB-1}, {'unknown': 1}])
def test_invalid_output_overrides(value):
    with pytest.raises(ValueError):
        validate_output_settings(value)


@pytest.mark.parametrize('field,value', [('version', True), ('version', 4), ('kind', 'other'),
    ('mode', 'CLOUD'), ('input_kind', 'unknown'), ('output_settings', {}),
    ('output_settings', {'export_stems': 1}), ('unknown', 1)])
def test_reject_bad_versioned_document(field, value):
    p = payload(3)
    p[field] = value
    with pytest.raises(ValueError):
        document_output_settings(p, invalid_message='invalid')


@pytest.mark.parametrize('setting', [{'output_format': 'wav'}, {'sample_rate': 24000},
    {'export_stems': False}, {'disk_budget_bytes': 8*MIB}])
def test_book_part_cannot_change_output(setting):
    with pytest.raises(ValueError, match='new book plan'):
        validate_output_settings(setting, source_reference={'kind': 'book-audio-part'})


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4, 5, 6, 7])
def test_cancellation_at_each_legacy_reconstruction_checkpoint(stop_at):
    plan = parse_script(SOURCES[2][1], title='Scene', voice=VOICE, language=LANGUAGE)
    original = plan.to_dict()
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(InterruptedError):
        reconstruct_studio_settings(plan, cancelled=cancelled)
    assert calls == stop_at
    assert plan.to_dict() == original


@pytest.mark.parametrize('rate', SAMPLE_RATES)
def test_marker_grid_rejects_only_incompatible_rate(rate):
    source = SOURCES[0][1].replace('position=0.2', 'position=0.25')
    plan = parse_script(source, title='Scene', voice=VOICE, language=LANGUAGE)
    if rate == 22050:
        with pytest.raises(ValueError, match='sample grid'):
            replace(plan, sample_rate=rate)
    else:
        updated = replace(plan, sample_rate=rate)
        v, lang, settings = reconstruct_studio_settings(updated)
        assert replace(parse_script(source, title='Scene', voice=v, language=lang), **settings) == updated
