"""Encoded metadata is evidence, not an assumption from FFmpeg arguments."""
import json
from types import SimpleNamespace

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.media_types import ConversionPreset


FORMATS = ('wav', 'flac', 'mp3', 'ogg', 'opus', 'm4a', 'm4b', 'aiff', 'aac', 'wma')


def inventory(preset):
    container = {'opus': 'ogg', 'm4a': 'mov', 'm4b': 'mov', 'wma': 'asf'}.get(preset.format, preset.format)
    value = {'format': {'format_name': container, 'duration': '1'},
             'streams': [{'index': 0, 'codec_type': 'audio', 'codec_name': 'pcm_s16le',
                          'sample_rate': '48000', 'channels': 2, 'duration': '1'}]}
    scope = value['streams'][0] if preset.format in ('ogg', 'opus') else value['format']
    scope['tags'] = {name: getattr(preset, name) for name in ('title', 'artist', 'album')
                     if getattr(preset, name)}
    return value, scope


def probe(monkeypatch, value, preset=None):
    commands = []
    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(stdout=json.dumps(value, ensure_ascii=False).encode('utf-8'))
    monkeypatch.setattr(worker, '_run', run)
    result = worker.probe_media('ffprobe', 'synthetic media', cancelled=lambda: False,
                                budget=AudioBudget(), expected_preset=preset)
    return result, commands[0]


@pytest.mark.parametrize('format', FORMATS)
def test_exact_output_metadata_by_muxer_scope(monkeypatch, format):
    preset = ConversionPreset(format=format, title=' Україна 🎵 ', artist='Ім’я = е\u0301', album='Альбом')
    value, scope = inventory(preset)
    scope['tags'] = {key.upper(): tag for key, tag in scope['tags'].items()}
    result, command = probe(monkeypatch, value, preset)
    assert len(result[2]) == 1
    entries = command[command.index('-show_entries') + 1]
    assert 'stream_tags=language,title,artist,album' in entries
    assert 'format_tags=title,artist,album' in entries


@pytest.mark.parametrize('format', FORMATS)
def test_missing_or_changed_requested_tag_is_not_verified(monkeypatch, format):
    preset = ConversionPreset(format=format, title='Назва', artist='Автор', album='Альбом')
    value, scope = inventory(preset)
    del scope['tags']['artist']
    with pytest.raises(ValueError, match='metadata: artist'):
        probe(monkeypatch, value, preset)
    scope['tags']['artist'] = preset.artist
    scope['tags']['album'] = 'other album'
    with pytest.raises(ValueError, match='metadata: album'):
        probe(monkeypatch, value, preset)


@pytest.mark.parametrize('format', ('wav', 'opus'))
def test_unselected_and_conflicting_secondary_metadata_is_rejected(monkeypatch, format):
    preset = ConversionPreset(format=format, title='Назва')
    value, scope = inventory(preset)
    other = value['format'] if format == 'opus' else value['streams'][0]
    other['tags'] = {'artist': 'unselected'}
    with pytest.raises(ValueError, match='metadata: artist'):
        probe(monkeypatch, value, preset)
    other['tags'] = {'title': 'different'}
    with pytest.raises(ValueError, match='metadata: title'):
        probe(monkeypatch, value, preset)
    other['tags'] = {'title': preset.title, 'encoder': 'runtime'}
    probe(monkeypatch, value, preset)


def test_ambiguous_case_variant_tags_are_rejected(monkeypatch):
    preset = ConversionPreset(title='Назва')
    value, scope = inventory(preset)
    scope['tags']['TITLE'] = preset.title
    with pytest.raises(ValueError, match='ambiguous encoded audio metadata'):
        probe(monkeypatch, value, preset)


def test_non_string_tag_is_rejected(monkeypatch):
    preset = ConversionPreset(artist='Автор')
    value, scope = inventory(preset)
    scope['tags']['artist'] = 1
    with pytest.raises(ValueError, match='ambiguous encoded audio metadata'):
        probe(monkeypatch, value, preset)


def test_input_inspection_does_not_apply_output_tag_policy(monkeypatch):
    preset = ConversionPreset(artist='Автор')
    value, scope = inventory(preset)
    scope['tags']['artist'] = 'unselected input artist'
    result, command = probe(monkeypatch, value)
    assert len(result[2]) == 1
    assert 'format_tags' not in command[command.index('-show_entries') + 1]
