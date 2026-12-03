"""Portable reviewed export names; no Windows device access."""
from types import SimpleNamespace

import pytest
from carr_library.audio.book_export import output_name
from carr_library.audio.paths import filename_component


@pytest.mark.parametrize('title', ['CON.chapter', 'prn.1', 'AUX.txt', 'nul .part',
                                    'COM1.chapter', 'LPT9.txt', 'COM¹.chapter',
                                    'lpt².wav', 'COM³.txt', 'CONIN$.chapter', 'conout$.part'])
def test_reserved_dotted_title_has_portable_output(title, tmp_path):
    plan = fake_plan(title)
    name = output_name(plan, 1)
    assert name == '_' + title + '-123456789abc'
    assert filename_component(name) == name
    target = tmp_path / name
    target.mkdir()
    assert target.is_dir()
    assert output_name(plan, 1) == name


@pytest.mark.parametrize('title, expected', [
    ('CON', 'CON'), ('COM10.chapter', 'COM10.chapter'), ('Книга. Розділ 1', 'Книга. Розділ 1'),
    ('  .Title.  ', 'Title'), ('a/b:c', 'a_b_c'), ('...', 'Book part'),
    ('x' * 200, 'x' * 110), ('Name\x00\x85', 'Name__'), ('_CON.chapter', '_CON.chapter'),
])
def test_ordinary_existing_names_unchanged(title, expected):
    name = output_name(fake_plan(title), 1)
    assert name == expected + '-123456789abc'
    assert filename_component(name) == name


def test_invalid_unicode_is_rejected_before_path_access():
    with pytest.raises(ValueError, match='Unicode'):
        output_name(fake_plan('bad\ud800.title'), 1)


def fake_plan(title):
    return SimpleNamespace(project=lambda index: SimpleNamespace(title=title),
                           job_id=lambda index: '123456789abcdef0')
