"""Bounded Word records and actual canonical CSL formatting; no Office claim."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as N

import pytest

from carr_library.citations import word_records as model
from carr_library.citations.word_bridge import (
    WordDecision, build_proposal, completed_receipt, _runs, _restore_items,
)

_spec = importlib.util.spec_from_file_location('word_record_fixtures', Path(__file__).with_name('word_fixtures.py'))
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)


def test_metadata_xml_roundtrip_is_inert_and_preserves_complete_current_wire(monkeypatch):
    value = fixture.installed_capture(fixture.proposal())
    metadata = value['metadata']
    import subprocess
    monkeypatch.setattr(subprocess.Popen, '__init__', lambda *a, **k: pytest.fail('Passive metadata launched a child.'))
    xml = model.metadata_xml(metadata)
    assert model.parse_metadata_xml(xml) == metadata
    assert model.validate_capture(value) is value
    assert model.canonical(metadata) == model.canonical(json.loads(model.canonical(metadata)))
    assert model.LEGACY_NAMESPACE != model.NAMESPACE


@pytest.mark.parametrize('raw', [
    b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":"\\ud800"}',
], ids=['duplicate', 'nan', 'infinity', 'surrogate'])
def test_strict_json_refuses_ambiguous_or_unencodable_records(raw):
    with pytest.raises(ValueError):
        model.parse_json(raw)



@pytest.mark.parametrize('value', [
    {'\ud800': 'visible'},
    {'nested': [{'text': '\udfff'}]},
], ids=['surrogate-key', 'nested-surrogate'])
def test_strict_json_rejects_surrogates_in_keys_and_nested_values(value):
    with pytest.raises(ValueError):
        model.canonical(value)
    raw = json.dumps(value, ensure_ascii=True).encode('ascii')
    with pytest.raises(ValueError):
        model.parse_json(raw)


def test_unicode_record_preserves_canonical_bytes_and_valid_non_bmp_text():
    raw = b'{"\\ud83d\\ude00":{"nested":["\\u041a\\u0438\\u0457\\u0432","\\ud83d\\ude03"]}}'
    value = model.parse_json(raw)
    assert value == {'😀': {'nested': ['Київ', '😃']}}
    expected = json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('ascii')
    assert model.canonical(value) == expected
    assert model.parse_json(expected) == value


@pytest.mark.parametrize('change', [
    lambda c: c['document'].__setitem__('pid', True),
    lambda c: c['document'].__setitem__('text', 'bad\0text'),
    lambda c: c['selection'].__setitem__('start', -1),
    lambda c: c['metadata'].__setitem__('revision', True),
    lambda c: c['metadata'].__setitem__('extra', 'not admitted'),
    lambda c: c['controls'][0].__setitem__('native_id', 'changed'),
    lambda c: c['controls'][0].__setitem__('text', 'changed'),
    lambda c: c['controls'].append(deepcopy(c['controls'][0])),
    lambda c: c['metadata']['interchange']['clusters'][0]['items'][0].__setitem__('id', 'foreign'),
    lambda c: c['metadata']['source_scope'].__setitem__('snapshot_sha256', 'BAD'),
], ids=['pid-type', 'nul', 'negative-range', 'revision-type', 'unknown-field',
        'native-binding', 'edited-range', 'duplicate-range', 'foreign-reference', 'source-digest'])
def test_changed_or_forged_capture_refuses_before_any_operation(change):
    value = fixture.installed_capture(fixture.proposal())
    change(value)
    with pytest.raises(ValueError):
        model.validate_capture(value)


@pytest.mark.parametrize('attribute,value', [
    ('readonly', True), ('protection', 0), ('track_revisions', True), ('undo_level', 1),
])
def test_existing_word_editing_policy_is_never_modified_or_bypassed(attribute, value):
    current = fixture.capture()
    current['document'][attribute] = value
    with pytest.raises(ValueError, match='writable'):
        model.validate_proposal(fixture.proposal(current), current)
    assert current['document'][attribute] == value


@pytest.mark.parametrize('kind', ['selection', 'control', 'field', 'foreign-story'])
def test_insertion_requires_a_collapsed_main_story_outside_foreign_objects(kind):
    current = fixture.capture()
    if kind == 'selection':
        current['selection']['end'] = 1
    elif kind == 'foreign-story':
        current['selection']['story'] = 3
    elif kind == 'control':
        current['controls'].append(dict(native_id='zotero', tag='ZOTERO_ITEM', story=1,
            start=0, end=2, anchor=0, text='ZZ', locked=False, note_index=None))
    else:
        current['fields'].append(dict(start=0, end=2, story=1, code_sha256='a' * 64, result_sha256='b' * 64))
    before = deepcopy(current)
    with pytest.raises(ValueError):
        model.validate_proposal(fixture.proposal(current), current)
    assert current == before


@pytest.mark.parametrize('story,foreign', [(1, 'field'), (3, 'field'), (1, 'control'), (3, 'control')])
def test_replacing_managed_text_never_discards_nested_foreign_fields_or_controls(story, foreign):
    current = fixture.installed_capture(fixture.proposal())
    managed = current['controls'][0]
    managed['story'] = story
    if foreign == 'field':
        current['fields'].append(dict(start=1, end=2, story=story,
            code_sha256='a' * 64, result_sha256='b' * 64))
    else:
        current['controls'].append(dict(native_id='foreign', tag='ZOTERO_ITEM', story=story,
            start=1, end=2, anchor=1, text='Z', locked=False, note_index=None))
    with pytest.raises(ValueError, match='overlap'):
        model.mutation_allowed(current, insertion=False)


@pytest.mark.parametrize('change', [
    lambda p: p.__setitem__('revision', True),
    lambda p: p.__setitem__('session', '0' * 32),
    lambda p: p.__setitem__('capture_sha256', '0' * 64),
    lambda p: p['operations'][0].__setitem__('text', 'unreviewed'),
    lambda p: p['operations'][0]['runs'][0].__setitem__('styles', [['nested']]),
    lambda p: p['operations'][0]['runs'][0].__setitem__('styles', ['bold', 'bold']),
    lambda p: p['operations'][0].__setitem__('native_id', 'invented'),
], ids=['revision-type', 'session', 'capture-hash', 'text', 'style-type', 'duplicate-style', 'new-native-id'])
def test_whole_proposal_binding_is_required(change):
    current = fixture.capture()
    value = fixture.proposal(current)
    change(value)
    with pytest.raises(ValueError):
        model.validate_proposal(value, current)


@pytest.mark.parametrize('field,value', [
    ('proposal_sha256', '0' * 64), ('metadata_sha256', '0' * 64),
    ('revision', True), ('saved_by_bridge', True),
])
def test_completed_receipt_cannot_self_assert_a_different_commit(field, value):
    proposal = fixture.proposal()
    receipt = fixture.receipt(proposal)
    receipt[field] = value
    with pytest.raises(ValueError):
        completed_receipt(receipt, proposal)


def test_completed_binding_requires_exact_text_identity_inventory_and_metadata():
    proposal = fixture.proposal()
    good = fixture.receipt(proposal)
    assert completed_receipt(good, proposal) == good
    for field, value in [('text_sha256', '0' * 64), ('story', 3), ('tag', 'resonance:cite:' + '0' * 32)]:
        bad = deepcopy(good)
        bad['bindings'][0][field] = value
        with pytest.raises(ValueError):
            completed_receipt(bad, proposal)
    bad = deepcopy(good); bad['bindings'] *= 2
    with pytest.raises(ValueError):
        completed_receipt(bad, proposal)


def test_approval_is_exact_single_explicit_and_revocable():
    value = WordDecision()
    token = model.fingerprint(fixture.proposal())
    value.offer(token)
    assert not value.state(token)
    with pytest.raises(ValueError):
        value.approve('0' * 64)
    value.approve(token)
    assert value.state(token)
    with pytest.raises(ValueError):
        value.approve(token)
    value.close()
    assert value.closed and not value.state(token)
    with pytest.raises(ValueError):
        value.approve(token)


def test_typography_preserves_unicode_underline_superscript_and_literal_text():
    runs = _runs('  <i>Книга 😀</i> <u>under</u><sup>2</sup>  ', 'Книга 😀 under2')
    assert ''.join(run['text'] for run in runs) == 'Книга 😀 under2'
    assert any(run['styles'] == ['underline'] for run in runs)
    assert model.utf16_length('😀') == 2
    model.validate_runs(runs, 'Книга 😀 under2')
    with pytest.raises(ValueError):
        _runs('<a href="https://example.invalid">active</a>', 'active')


def test_duplicate_reference_items_preserve_their_distinct_verified_locators():
    cluster = fixture.interchange()['clusters'][0]
    cluster['items'] = [{'id': 'ref', 'locator': '11', 'label': 'page'}, {'id': 'ref', 'locator': '23', 'label': 'page'}]
    cluster['locator_evidence'] = [{'reference_id': 'ref', 'locator_verified': True}] * 2
    items = _restore_items(cluster)
    assert [item.locator for item in items] == ['11', '23']
    assert all(item.locator_verified for item in items)


@pytest.mark.parametrize('style, note, expected', [
    ('apa', False, '(Smith, 2020)'), ('ieee', False, '[1]'),
    ('chicago-note', True, 'Jane Smith'),
])
def test_actual_canonical_processor_builds_complete_source_bound_proposal(tmp_path, style, note, expected):
    current = fixture.capture()
    intent = {'action': 'insert_citation', 'citation_id': None, 'items': [
        dict(reference_id='ref', locator=None, label='page', locator_verified=False,
             prefix='', suffix='', suppress_author=False)]}
    records = [fixture.reference()]
    before = deepcopy(records)
    result = build_proposal(current, intent, records=records,
        preview=N(style=style, locale='en-US'), directory=tmp_path,
        source_scope=dict(workspace='fixture', snapshot_sha256='e' * 64, name_mode='family-given'),
        cancelled=lambda: False)
    assert expected in result['operations'][0]['text']
    assert result['operations'][0]['note'] is note
    assert result['interchange']['processor']['name'] == 'citeproc-js'
    assert result['interchange']['clusters'][0]['locator_evidence'][0]['locator_verified'] is None
    assert records == before
    model.validate_proposal(result, current)


def test_actual_regeneration_retains_stable_ids_and_updates_the_entire_sequence(tmp_path):
    current = fixture.installed_capture(fixture.proposal())
    identifier = current['metadata']['interchange']['clusters'][0]['id']
    intent = {'action': 'edit_citation', 'citation_id': identifier, 'items': [
        dict(reference_id='ref', locator='12', label='page', locator_verified=True,
             prefix='', suffix='', suppress_author=False)]}
    result = build_proposal(current, intent, records=[fixture.reference()],
        preview=N(style='apa', locale='en-US'), directory=tmp_path,
        source_scope=dict(workspace='fixture', snapshot_sha256='e' * 64, name_mode='family-given'),
        cancelled=lambda: False)
    assert result['document_id'] == current['metadata']['document_id']
    assert result['revision'] == 2
    assert result['operations'][0]['native_id'] == current['controls'][0]['native_id']
    assert result['interchange']['clusters'][0]['id'] == identifier
    assert '12' in result['operations'][0]['text']
    assert not any(row['native_id'] is None for row in result['operations'])


def test_real_bibliography_only_preview_includes_all_selected_records_without_invented_citations(tmp_path):
    current = fixture.capture()
    result = build_proposal(current, dict(action='regenerate_bibliography', citation_id=None, items=[]),
        records=[fixture.reference()], preview=N(style='apa', locale='en-US'), directory=tmp_path,
        source_scope=dict(workspace='fixture', snapshot_sha256='e' * 64, name_mode='family-given'),
        cancelled=lambda: False)
    assert result['interchange']['clusters'] == []
    assert len(result['operations']) == 1
    assert result['operations'][0]['tag'].startswith(model.TAG_BIBLIOGRAPHY)
    assert 'Source methods' in result['operations'][0]['text']


def retained_pinpoint_pair():
    return fixture.retained_pinpoint_pair()


def retained_regeneration():
    return dict(action='regenerate_bibliography', citation_id=None, items=[])


@pytest.mark.parametrize('change', ['reference', 'workspace', 'snapshot', 'name-mode'])
def test_stale_saved_locator_claims_cannot_authorize_current_formatting(tmp_path, monkeypatch, change):
    from carr_library.citations import word_bridge as bridge
    current = retained_pinpoint_pair()
    records = [fixture.reference()]
    scope = deepcopy(current['metadata']['source_scope'])
    if change == 'reference':
        records[0]['title'] = 'New edition with different pagination'
    elif change == 'workspace':
        scope['workspace'] = 'another-current-workspace'
    elif change == 'snapshot':
        scope['snapshot_sha256'] = '0' * 64
    else:
        scope['name_mode'] = 'family-given'
    before = deepcopy(current)
    review = bridge.locator_review(current, retained_regeneration(), records=records, source_scope=scope)
    assert len(review.labels) == 2
    assert '12' in review.labels[0] and '23' in review.labels[1]
    monkeypatch.setattr(bridge, 'render_interchange',
        lambda *a, **k: pytest.fail('Unreviewed stale pinpoints reached the formatting child.'))
    with pytest.raises(ValueError, match='explicitly recheck'):
        build_proposal(current, retained_regeneration(), records=records,
            preview=N(style='apa', locale='en-US'), directory=tmp_path,
            source_scope=scope, cancelled=lambda: False)
    assert current == before
    assert all(row['locator_evidence'][0]['locator_verified'] is True
               for row in current['metadata']['interchange']['clusters'])


def test_explicit_edit_cannot_reauthorize_another_stale_occurrence(tmp_path, monkeypatch):
    from carr_library.citations import word_bridge as bridge
    current = retained_pinpoint_pair()
    intent = {'action': 'edit_citation', 'citation_id': fixture.CITATION, 'items': [
        dict(reference_id='ref', locator='31', label='page', locator_verified=True,
             prefix='', suffix='', suppress_author=False)]}
    records = [fixture.reference()]
    records[0]['title'] = 'Revised source'
    scope = deepcopy(current['metadata']['source_scope'])
    review = bridge.locator_review(current, intent, records=records, source_scope=scope)
    assert len(review.labels) == 1 and 'd' * 32 in review.labels[0] and '23' in review.labels[0]
    real_render = bridge.render_interchange
    monkeypatch.setattr(bridge, 'render_interchange',
        lambda *a, **k: pytest.fail('Another occurrence was implicitly reauthorized.'))
    with pytest.raises(ValueError, match='explicitly recheck'):
        build_proposal(current, intent, records=records, preview=N(style='apa', locale='en-US'),
            directory=tmp_path, source_scope=scope, cancelled=lambda: False)
    monkeypatch.setattr(bridge, 'render_interchange', real_render)
    result = build_proposal(current, intent, records=records, preview=N(style='apa', locale='en-US'),
        directory=tmp_path, source_scope=scope, cancelled=lambda: False, reviewed_locators=review.token)
    assert [row['items'][0]['locator'] for row in result['interchange']['clusters']] == ['31', '23']
    assert [row['id'] for row in result['interchange']['clusters']] == [fixture.CITATION, 'd' * 32]
    assert result['interchange']['references'] == records
    model.validate_proposal(result, current)


def test_fresh_batch_review_repairs_two_stale_occurrences_in_one_real_regeneration(tmp_path):
    from carr_library.citations import word_bridge as bridge
    inspected = retained_pinpoint_pair()
    records = [fixture.reference()]
    records[0]['title'] = 'Reviewed revised edition'
    scope = dict(workspace='current-workspace', snapshot_sha256='1' * 64, name_mode='family-given')
    review = bridge.locator_review(inspected, retained_regeneration(), records=records, source_scope=scope)
    assert len(review.labels) == 2
    assert 'Reviewed revised edition' in review.explanation and 'current-workspace' in review.explanation
    held = deepcopy(inspected)
    held['session'] = 'e' * 32  # Only the fresh child session changes, not the inspected document.
    assert bridge.locator_review(held, retained_regeneration(), records=records, source_scope=scope).token == review.token
    before = deepcopy(held)
    result = build_proposal(held, retained_regeneration(), records=records,
        preview=N(style='apa', locale='en-US'), directory=tmp_path, source_scope=scope,
        cancelled=lambda: False, reviewed_locators=review.token)
    assert result['revision'] == 2 and result['document_id'] == held['metadata']['document_id']
    assert [row['id'] for row in result['interchange']['clusters']] == [fixture.CITATION, 'd' * 32]
    assert [row['items'][0]['locator'] for row in result['interchange']['clusters']] == ['12', '23']
    assert result['interchange']['references'] == records
    assert [row['native_id'] for row in result['operations'][:2]] == [
        row['native_id'] for row in held['controls']]
    assert len(result['operations']) == 3  # Two existing citations and one new bibliography.
    assert result['interchange']['processor']['name'] == 'citeproc-js'
    assert review.token not in model.canonical(result).decode('ascii')
    assert held == before
    model.validate_proposal(result, held)


@pytest.mark.parametrize('change', ['document', 'scope', 'reference', 'intent', 'retained-locator'])
def test_batch_review_binding_refuses_any_later_document_source_or_intent_change(tmp_path, monkeypatch, change):
    from carr_library.citations import word_bridge as bridge
    current = retained_pinpoint_pair()
    records = [fixture.reference()]
    records[0]['title'] = 'Revised source'
    scope = deepcopy(current['metadata']['source_scope'])
    intent = retained_regeneration()
    review = bridge.locator_review(current, intent, records=records, source_scope=scope)
    if change == 'document':
        current['document']['pid'] += 1
    elif change == 'scope':
        scope['snapshot_sha256'] = '2' * 64
    elif change == 'reference':
        records[0]['publisher'] = 'A changed current publisher'
    elif change == 'intent':
        intent = {'action': 'insert_citation', 'citation_id': None, 'items': [
            dict(reference_id='ref', locator=None, label='page', locator_verified=False,
                 prefix='', suffix='', suppress_author=False)]}
    else:
        current['metadata']['interchange']['clusters'][0]['items'][0]['locator'] = '999'
        current['metadata_xml_sha256'] = model.fingerprint(current['metadata'])
    assert bridge.locator_review(current, intent, records=records, source_scope=scope).token != review.token
    before = deepcopy(current)
    monkeypatch.setattr(bridge, 'render_interchange',
        lambda *a, **k: pytest.fail('A stale review reached the formatting child.'))
    with pytest.raises(ValueError, match='explicitly recheck'):
        build_proposal(current, intent, records=records, preview=N(style='apa', locale='en-US'),
            directory=tmp_path, source_scope=scope, cancelled=lambda: False,
            reviewed_locators=review.token)
    assert current == before


@pytest.mark.parametrize('kind', ['unchanged-pinpoints', 'changed-reference-without-pinpoints'])
def test_unaffected_current_citations_do_not_require_an_unrelated_batch_review(tmp_path, kind):
    from carr_library.citations import word_bridge as bridge
    current = retained_pinpoint_pair() if kind == 'unchanged-pinpoints' else fixture.installed_capture(fixture.proposal())
    records = [fixture.reference()]
    scope = deepcopy(current['metadata']['source_scope'])
    if kind == 'changed-reference-without-pinpoints':
        records[0]['title'] = 'New edition without a retained pinpoint assertion'
        scope['snapshot_sha256'] = '3' * 64
    assert bridge.locator_review(current, retained_regeneration(), records=records, source_scope=scope) is None
    result = build_proposal(current, retained_regeneration(), records=records,
        preview=N(style='apa', locale='en-US'), directory=tmp_path, source_scope=scope, cancelled=lambda: False)
    assert result['interchange']['references'] == records
    assert result['revision'] == current['metadata']['revision'] + 1
    model.validate_proposal(result, current)


@pytest.mark.parametrize('position', ['start', 'inside', 'end'])
def test_fresh_pinpoint_review_does_not_authorize_insertion_at_managed_boundaries(
        tmp_path, monkeypatch, position):
    from carr_library.citations import word_bridge as bridge
    current = retained_pinpoint_pair()
    last = current['controls'][-1]
    point = {'start': last['start'], 'inside': last['start'] + 1,
             'end': last['end']}[position]
    current['selection'] = dict(start=point, end=point, story=1)
    model.validate_capture(current)
    records = [fixture.reference()]
    records[0]['title'] = 'Reviewed revised edition'
    scope = deepcopy(current['metadata']['source_scope'])
    intent = retained_regeneration()
    review = bridge.locator_review(current, intent, records=records, source_scope=scope)
    assert review is not None and len(review.labels) == 2
    assert current['metadata']['bibliography'] is None
    before = deepcopy(current)
    monkeypatch.setattr(bridge, 'render_interchange',
        lambda *a, **k: pytest.fail('An unsafe bibliography insertion reached the formatting child.'))
    with pytest.raises(ValueError, match='outside existing content controls and fields'):
        build_proposal(current, intent, records=records,
            preview=N(style='apa', locale='en-US'), directory=tmp_path,
            source_scope=scope, cancelled=lambda: False, reviewed_locators=review.token)
    assert current == before
