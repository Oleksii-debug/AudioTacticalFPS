"""Reject malformed full titles; retain portable audio export directory names."""
from types import SimpleNamespace

import pytest
from carr_library.audio.book_export import output_name
from carr_library.audio.paths import filename_component


def plan_for(title):
    return SimpleNamespace(project=lambda index: SimpleNamespace(title=title),
                           job_id=lambda index: '123456789abcdef0')


@pytest.mark.parametrize('bad', ['\ud800', '\udfff', '\ud83d\ude00'])
@pytest.mark.parametrize('prefix', ['', 'Title', 'x' * 110, '界' * 120])
def test_invalid_full_title_is_rejected_before_truncation(bad, prefix):
    with pytest.raises(ValueError, match='Unicode'):
        output_name(plan_for(prefix + bad + '.chapter'), 1)


@pytest.mark.parametrize('title', ['Книга. Розділ 1', '界' * 110, '😀' * 110,
                                    'CON.' + '界' * 110, 'LPT².' + '😀' * 110])
def test_valid_title_remains_portable_and_writable(title, tmp_path):
    name = output_name(plan_for(title), 1)
    assert filename_component(name) == name
    assert name.endswith('-123456789abc')
    assert len(name.encode('utf-8')) <= 255
    folder = tmp_path / name
    folder.mkdir()
    payload = folder / 'master.wav'
    payload.write_bytes(b'synthetic export fixture')
    assert payload.read_bytes() == b'synthetic export fixture'
