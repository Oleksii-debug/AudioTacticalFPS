"""Multilingual export names must fit real portable directory components."""
from types import SimpleNamespace

import pytest

from carr_library.audio.book_export import output_name


def _plan(title, job='0123456789abcdef0123456789abcdef'):
    return SimpleNamespace(
        project=lambda index: SimpleNamespace(title=title),
        job_id=lambda index: job,
    )


@pytest.mark.parametrize('title', [
    'a'*110, 'а'*110, '日本語'*36+'日本', '😀'*110, 'a'*80+'😀'*30,
    '字'*79+'abcd'+'字'*20, '字'*80+' .'+'字'*20, 'a'*100+'é'*10,
    'ᚠ'*110, '𐍈'*110, 'я́'*55, 'مرحبا'*22, 'a'*70+'日本語'*13,
    'a'*30+'𐍈'*80, 'a'*4+'字'*106,
])
def test_multilingual_component_fits_real_directory(tmp_path, title):
    name = output_name(_plan(title), 1)
    assert name.endswith('-0123456789ab')
    assert len(name.encode('utf-8')) <= 255
    assert '\ufffd' not in name
    assert title.startswith(name[:-13].rstrip(' .'))
    target = tmp_path / name
    target.mkdir()
    (target / 'test.wav').write_bytes(b'PCM test')
    assert (target / 'test.wav').read_bytes() == b'PCM test'


@pytest.mark.parametrize(('title', 'expected'), [
    ('Book part', 'Book part'), ('Розділ 1', 'Розділ 1'),
    ('a'*110, 'a'*110), ('字'*80+'ab', '字'*80+'ab'),
    ('𐍈'*60+'ab', '𐍈'*60+'ab'), ('a/b:c', 'a_b_c'),
    ('...', 'Book part'), ('a\x00b', 'a_b'),
])
def test_existing_portable_names_unchanged(title, expected):
    assert output_name(_plan(title), 1) == expected + '-0123456789ab'


@pytest.mark.parametrize('title', ['字'*110, '😀'*110, 'a'*100])
def test_distinct_jobs_keep_distinct_names(tmp_path, title):
    names = [output_name(_plan(title, job*32), 1) for job in ('a', 'b')]
    assert names[0] != names[1]
    for name in names:
        (tmp_path / name).mkdir()


@pytest.mark.parametrize('title', ['CON.'+'字'*100, 'LPT1.'+'😀'*100, 'COM¹.'+'𐍈'*100, 'AUX.short'])
def test_device_prefix_and_byte_budget_coexist(tmp_path, title):
    from carr_library.audio.paths import filename_component
    name = output_name(_plan(title), 1)
    assert name.startswith('_')
    assert name.endswith('-0123456789ab')
    assert len(name.encode('utf-8')) <= 255
    assert filename_component(name) == name
    (tmp_path / name).mkdir()


@pytest.mark.parametrize('title', ['\ud800', '\udfff', 'розділ\ud800текст'])
def test_invalid_unicode_title_fails_at_name_admission(title):
    with pytest.raises(ValueError, match='valid Unicode'):
        output_name(_plan(title), 1)


@pytest.mark.parametrize('control', ['\x1f', '\x7f', '\x85', '\x9f', '\n', '\t'])
def test_controls_are_replaced_without_losing_neighbouring_text(tmp_path, control):
    name = output_name(_plan('до' + control + 'після'), 1)
    assert name == 'до_після-0123456789ab'
    (tmp_path / name).mkdir()


@pytest.mark.parametrize('device', ['CONIN$', 'CONOUT$', 'PRN', 'NUL', 'COM²', 'LPT³'])
def test_additional_reserved_aliases_keep_full_job_identity(tmp_path, device):
    from carr_library.audio.paths import filename_component
    name = output_name(_plan(device + '.' + '𐍈'*110), 1)
    assert name.startswith('_' + device + '.')
    assert name.endswith('-0123456789ab')
    assert len(name.encode('utf-8')) <= 255
    assert filename_component(name) == name
    (tmp_path / name).mkdir()
