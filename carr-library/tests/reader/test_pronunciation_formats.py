"""Reviewed foreign syntax on the current non-cascading narrator and backup."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup
from carr_library.reader.narration import (
    NarrationStore, PronunciationRule, new_project, pronunciation_preview, revise, undo,
    encode_pronunciation_dictionary, MAX_DICTIONARY_BYTES,
)
from carr_library.reader.pronunciation_formats import parse_dictionary, read_dictionary
from carr_library.ui.narration_editor import NarrationController

def bxd(rows):
    value = '\ufeffVersion=1\r\nDelimiter=\x03\r\nAuthored fixture\x03Tests\x03No borrowed dictionary contents\r\n'
    for index, row in enumerate(rows, 1):
        fields = [str(index).rjust(32, 'A'), str(index), '1', '0', '0', '0', '0',
                  row['pattern'], row['replacement'], '']
        for column, item in row.get('fields', {}).items():
            fields[column] = item
        value += '\x03'.join(fields) + '\r\n'
    return value.encode('utf-8')


def rendered(raw, kind, source, **kwargs):
    parsed = parse_dictionary(raw, format=kind, **kwargs)
    project = new_project(source)
    before = project
    after, count = pronunciation_preview(source, parsed.rules, timeout=10.0)
    assert project is before and project.original_text == project.current_text == source
    return parsed, project, before, SimpleNamespace(after=after, count=count)


def test_dic_order_and_case_use_the_existing_actual_substitution_worker():
    raw = b'cat=short\ncatalog=long\n$CAT=capital\n'
    parsed, document, snapshot, preview = rendered(raw, 'dic', 'CAT catalog cat cats scat.')
    assert [rule.ignore_case for rule in parsed.rules] == [False, True, True]
    assert 'longest pattern' in parsed.notice
    assert preview.after == 'capital long short cats scat.'
    applied = revise(document, preview.after, label='Reviewed pronunciation')
    assert applied.original_text == 'CAT catalog cat cats scat.'
    assert undo(applied).current_text == applied.original_text
    assert snapshot is document


@pytest.mark.parametrize('pattern,expected', [
    ('cat', 'X cats scat xcatx'),
    ('cat*', 'X Xs scat xcatx'),
    ('*cat', 'X cats sX xcatx'),
    ('*cat*', 'X Xs sX xXx'),
])
def test_dic_edge_templates_change_only_the_matched_literal(pattern, expected):
    _parsed, _document, _snapshot, preview = rendered(
        (pattern + '=X\n').encode(), 'dic', 'cat cats scat xcatx')
    assert preview.after == expected


def test_rex_captures_and_case_are_translated_without_a_new_regex_engine():
    raw = b'(\\d+) kg=$1 kilograms\n@kg=KILOGRAMS\n'
    parsed, document, snapshot, preview = rendered(raw, 'rex', 'Carry 12 KG, and kg.')
    assert parsed.rules[0].spoken == r'\g<1> kilograms'
    assert [rule.ignore_case for rule in parsed.rules] == [True, False]
    assert preview.after == 'Carry 12 kilograms, and KILOGRAMS.'
    applied = revise(document, preview.after, label='Reviewed pronunciation')
    assert applied.original_sha256 == sha256(b'Carry 12 KG, and kg.').hexdigest()
    assert applied.current_text == preview.after and document is snapshot


def test_rex_escaped_separator_and_literal_replacement_are_unambiguous():
    _parsed, _doc, _snapshot, preview = rendered(
        br'a\=b=equals $0; $$' + b'\n', 'rex', 'a=b')
    assert preview.after == 'equals a=b; $'


def test_bxd_ordinal_is_not_pattern_type_and_file_order_stays_authoritative():
    raw = bxd([
        {'pattern': 'A', 'replacement': 'B', 'fields': {1: '18', 3: '1'}},
        {'pattern': '(B)', 'replacement': '$1C', 'fields': {1: '2', 4: '1'}},
        {'pattern': 'never', 'replacement': 'activated', 'fields': {2: '0'}},
    ])
    parsed, document, _snapshot, preview = rendered(raw, 'bxd', 'A never')
    assert len(parsed.rules) == 2 and parsed.disabled == 1
    assert parsed.rules[0].regex is True and parsed.rules[1].regex is True
    assert parsed.rules[0].written == r'(?<![^\W_])A(?![^\W_])'
    assert parsed.rules[1].written == '(B)'
    assert preview.after == 'B never'
    assert document.current_text == 'A never'
    assert 'non-cascading' in parsed.notice
    assert 'disabled BXD rules omitted' in parsed.notice and 'file order retained' in parsed.notice


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-8-sig', 'utf-16', 'utf-16-be'])
def test_bom_declared_unicode_is_preserved_without_encoding_guessing(encoding):
    text = 'Київ=Кийів\n'
    raw = text.encode(encoding)
    if encoding == 'utf-16-be':
        raw = b'\xfe\xff' + raw
    parsed = parse_dictionary(raw, format='dic')
    assert 'Київ' in parsed.rules[0].written and parsed.rules[0].spoken == 'Кийів'


def test_legacy_codepage_requires_an_explicit_choice():
    raw = 'Київ=Кийів\n'.encode('cp1251')
    with pytest.raises(ValueError, match='encoding'):
        parse_dictionary(raw, format='dic')
    parsed = parse_dictionary(raw, format='dic', encoding='cp1251')
    assert parsed.rules[0].spoken == 'Кийів'
    with pytest.raises(ValueError, match='conflicts'):
        parse_dictionary(b'\xef\xbb\xbfcat=X\n', format='dic', encoding='cp1251')


@pytest.mark.parametrize('kind,raw,message', [
    ('dic', b'word-list-without-replacements\n', 'unescaped ='),
    ('dic', b'1000\nword\n', 'unescaped ='),
    ('dic', b'ca*t=X\n', 'edge'),
    ('rex', br'(?P<code>cat)=$1' + b'\n', 'manual review'),
    ('rex', br'(cat)=$2' + b'\n', 'missing'),
    ('rex', br'cat=\U$0' + b'\n', 'manual review'),
    ('rex', br'\1=octal-or-backreference' + b'\n', 'hexadecimal'),
    ('rex', br'\x{D800}=partial-surrogate' + b'\n', 'complete Unicode'),
    ('dic', b'cat=X\0\n', 'NUL'),
    ('dic', b'\xff\xfe\x00\x00c\x00\x00\x00', 'UTF-32'),
    ('txt', b'cat=X\n', 'supported'),
])
def test_unestablished_or_malformed_syntax_is_an_actionable_atomic_refusal(kind, raw, message):
    with pytest.raises(ValueError, match=message):
        parse_dictionary(raw, format=kind)


@pytest.mark.parametrize('mutation', ['version', 'delimiter', 'boundary', 'flag', 'duplicate', 'extra'])
def test_bxd_unknown_fields_are_never_silently_reinterpreted(mutation):
    raw = bxd([{'pattern': 'cat', 'replacement': 'X'}])
    if mutation == 'version':
        raw = raw.replace(b'Version=1', b'Version=2')
    elif mutation == 'delimiter':
        raw = raw.replace(b'Delimiter=\x03', b'Delimiter=|')
    elif mutation == 'boundary':
        raw = bxd([{'pattern': 'cat', 'replacement': 'X', 'fields': {5: '4'}}])
    elif mutation == 'flag':
        raw = bxd([{'pattern': 'cat', 'replacement': 'X', 'fields': {4: '3'}}])
    elif mutation == 'duplicate':
        raw = bxd([{'pattern': 'cat', 'replacement': 'X'},
                   {'pattern': 'dog', 'replacement': 'Y', 'fields': {1: '1'}}])
    else:
        raw = raw.rstrip(b'\r\n') + b'\x03extra\n'
    with pytest.raises(ValueError, match='BXD dictionary line'):
        parse_dictionary(raw, format='bxd')


def test_all_dictionary_limits_and_cancel_remain_prepublication():
    for value, message in [
        (b'cat=X\n' * 1001, '1000'),
        (b'# comment\n' * 4097, '4096'),
        (b'c' * 16385 + b'=X\n', '16384'),
        (b'x' * (MAX_DICTIONARY_BYTES + 1), '1 MiB'),
    ]:
        with pytest.raises(ValueError, match=message):
            parse_dictionary(value, format='dic')
    visited = []
    def cancelled():
        visited.append(True)
        return len(visited) >= 5
    with pytest.raises(InterruptedError):
        parse_dictionary(b'cat=X\n' * 10, format='dic', cancelled=cancelled)
    assert len(visited) == 5


def test_review_import_preview_apply_undo_save_reopen_and_complete_backup(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Reviewed dictionary')
    source = app.add_text(workspace, 'Original', 'Keep the cat.')
    source_path = app.assets.resolve(source['asset'])
    original = source_path.read_bytes()
    store = NarrationStore(app.root)
    project = new_project('Keep the cat.', title='Imported rules')
    controller = NarrationController(store, project)
    controller.save()
    selected = tmp_path / 'reviewed.dic'
    raw = b'cat=kitten\n'
    selected.write_bytes(raw)
    prior_bytes = (app.root / 'narration-projects' / (project.id + '.json')).read_bytes()
    review = controller.review_dictionary(selected)
    assert review.captured.sha256 == sha256(raw).hexdigest()
    assert controller.project == project and controller.project.rules == ()
    assert (app.root / 'narration-projects' / (project.id + '.json')).read_bytes() == prior_bytes
    assert 'Original and reading text are unchanged' in controller.accept_dictionary(review)
    rules = controller.project.rules
    assert rules and controller.pending_text == 'Keep the cat.'
    after, count = pronunciation_preview(controller.pending_text, rules, timeout=10)
    assert after == 'Keep the kitten.' and count == 1
    assert controller.pending_text == 'Keep the cat.'
    controller.apply(after, label='Reviewed pronunciation')
    controller.undo()
    assert controller.pending_text == 'Keep the cat.'
    controller.redo()
    controller.save()
    saved, token = store.load(project.id)
    assert saved.rules == rules and saved.current_text == 'Keep the kitten.'
    assert saved.original_text == 'Keep the cat.' and source_path.read_bytes() == original
    own = (app.root / 'narration-projects' / (project.id + '.json')).read_bytes()
    import subprocess
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k:
        pytest.fail('Passive saved-rule backup or restore started a worker.'))
    archive = tmp_path / 'backup'
    manifest = app.backup(archive)
    shutil.rmtree(app.root)
    restored = tmp_path / 'restored'
    restore_backup(archive, restored, expected_manifest_sha256=manifest)
    assert NarrationStore(restored).load(project.id) == (saved, token)
    assert (restored / 'narration-projects' / (project.id + '.json')).read_bytes() == own
    assert LibraryApp(restored).assets.resolve(source['asset']).read_bytes() == original
    assert selected.read_bytes() == raw


def test_unsupported_import_preserves_current_saved_rules(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    store = NarrationStore(root)
    project = replace(new_project('cat'), rules=(PronunciationRule('old', 'retained'),))
    controller = NarrationController(store, project)
    controller.save()
    before = (root / 'narration-projects' / (project.id + '.json')).read_bytes()
    selected = tmp_path / 'bad.bxd'
    raw = bxd([{'pattern': 'cat', 'replacement': 'X', 'fields': {5: '4'}}])
    selected.write_bytes(raw)
    with pytest.raises(ValueError, match='boundary'):
        controller.review_dictionary(selected)
    assert controller.project == project and selected.read_bytes() == raw
    assert (root / 'narration-projects' / (project.id + '.json')).read_bytes() == before


@pytest.mark.parametrize('rule,text,expected', [
    ('**=STAR', '*', 'STAR'),
    ('$$=DOLLAR', '$', 'DOLLAR'),
    ('===EQUAL', '=', 'EQUAL'),
    ('##=HASH', '#', 'HASH'),
])
def test_documented_dic_doubled_special_symbols_are_literal_patterns(rule, text, expected):
    _parsed, _document, _snapshot, preview = rendered(
        ('# ordinary comment\n' + rule + '\n').encode(), 'dic', text)
    assert preview.after == expected


def test_current_json_import_preserves_arbitrary_selected_filename(tmp_path):
    selected = tmp_path / 'reviewed.rules'
    rules = (PronunciationRule('retained', 'existing JSON'),)
    before = encode_pronunciation_dictionary(rules)
    selected.write_bytes(before)
    captured = read_dictionary(selected)
    assert captured.dictionary.rules == rules and captured.sha256 == sha256(before).hexdigest()
    assert selected.read_bytes() == before and captured.dictionary.format == 'json'


# Independent author-tool observations from our own synthetic inputs. The
# executable/help is not redistributed and is never launched by these tests.
_AUTHOR = json.loads((Path(__file__).with_name('fixtures')
    / 'pronunciation_author_observations.json').read_text(encoding='utf-8'))
_AUTHOR_REFUSALS = {
    'bxd-field-2-2': 'unrecognized enable, case or pattern flags',
    'bxd-field-3-2': 'unrecognized enable, case or pattern flags',
    'bxd-field-6-1': 'phoneme output',
    'bxd-field-6-2': 'phoneme output',
    'bxd-field-6-3': 'unrecognized BXD output mode',
    'bxd-boundaries-0-1': 'phoneme output',
    'bxd-boundaries-1-1': 'phoneme output',
    'rex-39': 'manual review',
}


def test_author_observation_identity_and_file_ending_are_explicit():
    assert _AUTHOR['source']['commit'] == '822438759db212c1d32773a333f5a30b0734de43'
    assert _AUTHOR['source']['run_id'] == 46027229611
    assert _AUTHOR['selection']['archive_sha256'] == (
        '1e4954fb8a934a53d8228219fd457336e18fed1fb463b4f04c12e71346359e04')
    assert _AUTHOR['selection']['executable_sha256'] == (
        'e9985d73f18d6d6a3c3a4a47dc833aa5149e274e6cab3437db0c2490dceac0e1')
    assert _AUTHOR['selection']['archive_member'] == 'blb2txt.exe'
    assert len(_AUTHOR['cases']) == 49
    baseline = _AUTHOR['cases'][0]
    assert baseline['case'] == 'baseline' and baseline['kind'] is None
    assert baseline['output'] == baseline['input'] + '\r\n'
    assert all(row['exit_code'] == 0 and row['stderr'] == '' for row in _AUTHOR['cases'])
    assert len({row['case'] for row in _AUTHOR['cases']}) == len(_AUTHOR['cases'])


@pytest.mark.parametrize('row', [row for row in _AUTHOR['cases'] if row['kind'] is not None],
                         ids=lambda row: 'author-' + row['case'])
def test_authored_grammar_corpus_has_explicit_execution_differences(row):
    raw = row['dictionary'].encode('utf-8')
    if row['case'] in _AUTHOR_REFUSALS:
        with pytest.raises(ValueError, match=_AUTHOR_REFUSALS[row['case']]):
            parse_dictionary(raw, format=row['kind'])
        return
    if row['case'] == 'bxd-field-2-0':
        parsed = parse_dictionary(raw, format='bxd')
        assert parsed.rules == () and parsed.disabled == 1
        assert row['output'] == row['input'] + '\r\n'
        return
    parsed, project, snapshot, preview = rendered(raw, row['kind'], row['input'])
    assert row['output'].endswith('\r\n')
    if row['case'] in ('bxd-ordinal-versus-physical', 'rex-order'):
        assert row['input'] == 'A' and row['output'] == 'C\r\n'
        assert preview.after == 'B'
        assert 'non-cascading' in parsed.notice and 'not imported' in parsed.notice
    else:
        assert preview.after == row['output'][:-2]
    assert project is snapshot and project.current_text == project.original_text == row['input']
    assert project.cursor == 0 and parsed.rules and parsed.format == row['kind']


def test_longest_match_remains_current_narrator_semantics_for_imported_rules():
    parsed, project, _, preview = rendered(b'cat=X\ncatalog=Y\n', 'rex', 'catalog cat')
    assert preview.after == 'Y X'
    assert 'longest match wins' in parsed.notice and project.current_text == 'catalog cat'


def test_aggregate_rule_budget_is_validated_before_acceptance():
    raw = '\n'.join('word' + str(i) + '=' + ('x' * 1000) for i in range(70)).encode()
    with pytest.raises(ValueError, match='budget'):
        parse_dictionary(raw, format='dic')
