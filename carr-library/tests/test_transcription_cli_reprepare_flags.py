"""The actual CLI parser must distinguish omission from an explicit reversal."""
import argparse
import pytest
from carr_library.transcription_cli import _settings, _settings_arguments
from carr_library.transcription_receipt import DEFAULT_SETTINGS


PAIRS = (
    ('multilingual', '--multilingual', '--no-multilingual'),
    ('vad_filter', '--vad', '--no-vad'),
    ('include_headers', '--include-headers', '--no-include-headers'),
    ('condition_on_previous_text', '--previous-text', '--no-previous-text'),
)


def parse(*flags):
    parser = argparse.ArgumentParser()
    _settings_arguments(parser)
    return parser.parse_args(flags)


@pytest.mark.parametrize('key,on,off', PAIRS)
@pytest.mark.parametrize('enabled', [True, False])
def test_explicit_override_and_omission(key, on, off, enabled):
    base = dict(DEFAULT_SETTINGS, **{key: not enabled})
    before = dict(base)
    assert _settings(parse(), base=base) == before
    result = _settings(parse(on if enabled else off), base=base)
    assert result == dict(before, **{key: enabled})
    assert base == before


@pytest.mark.parametrize('key,on,off', PAIRS)
@pytest.mark.parametrize('reverse', [False, True])
def test_conflicting_flags_rejected(key, on, off, reverse, capsys):
    with pytest.raises(SystemExit) as exc:
        parse(*((off, on) if reverse else (on, off)))
    assert exc.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


def test_new_job_defaults_unchanged():
    assert _settings(parse()) == dict(DEFAULT_SETTINGS)


def test_combined_reverse_with_language_model_and_exports():
    base = dict(DEFAULT_SETTINGS, multilingual=True, vad_filter=False,
                include_headers=True, condition_on_previous_text=False,
                language='auto', model='small', parallel_files=3)
    result = _settings(parse('--no-multilingual', '--vad', '--no-include-headers',
        '--previous-text', '--language', 'uk', '--model', 'medium',
        '--format', 'txt', '--format', 'srt', '--format', 'vtt', '--format', 'json'),
        base=base, model='large-v3')
    assert result == dict(base, multilingual=False, vad_filter=True,
        include_headers=False, condition_on_previous_text=True, language='uk',
        model='medium', output_txt=True, output_srt=True, output_vtt=True, output_json=True)
    assert base['model'] == 'small' and base['language'] == 'auto'
