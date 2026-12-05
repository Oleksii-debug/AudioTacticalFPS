"""CLI and independent export verification follow the declared chunk join policy."""
from copy import deepcopy
from hashlib import sha256
import json
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library import translation_cli
from tests.assistant.test_translation import ready, submit, text_calls
from tests.assistant.test_res09_probe_export_binding import probe, render_legacy_html, write_json
from tests.test_translation_cli import invoke


POLICY = 'restore missing source whitespace at artificial chunk seams; stored receipts unchanged'


@pytest.mark.parametrize('pause', [False, True])
def test_cli_read_translation_preserves_missing_artificial_seam(ready, capsys, monkeypatch, pause):
    service, profile, _, transport = ready
    original_post = transport.post

    def stripped(*args, **kwargs):
        value = json.loads(original_post(*args, **kwargs))
        row = value['data']['translations'][0]
        row['translatedText'] = row['translatedText'].strip()
        return json.dumps(value).encode()

    monkeypatch.setattr(transport, 'post', stripped)
    source = 'word ' * 2000
    identity = submit(service, profile, source)
    stop = Event()

    def progress(done, total, phase):
        if pause and done == 2:
            stop.set()

    service.resume(identity, cancelled=stop.is_set, progress=progress)
    job = service.jobs.load(identity)
    assert job['status'] == ('paused' if pause else 'complete')
    assert len(job['receipts']) == (2 if pause else 3)
    before = service.jobs.path(identity).read_bytes()
    calls = len(text_calls(transport))
    status, result = invoke(service, capsys, 'read', '--job', identity, '--part', 'translation')
    assert status == 0 and result['value'] == ' '.join(row['text'] for row in job['receipts'])
    assert result['status'] == job['status'] and result['quotation_authority'] is False
    assert service.jobs.path(identity).read_bytes() == before
    assert len(text_calls(transport)) == calls
    status, original = invoke(service, capsys, 'read', '--job', identity, '--part', 'original')
    assert status == 0 and original['value'] == source


def test_cli_passes_cancellation_to_shared_renderer(ready, capsys, monkeypatch):
    service, profile, _, transport = ready
    identity = submit(service, profile)
    service.resume(identity)
    seen = []

    def stopped(value, *, cancelled):
        assert value['id'] == identity and callable(cancelled)
        seen.append(cancelled())
        raise InterruptedError('synthetic stop during derivative assembly')

    monkeypatch.setattr(translation_cli, 'rendered_translation', stopped)
    calls = len(text_calls(transport))
    status, result = invoke(service, capsys, 'read', '--job', identity, '--part', 'translation')
    assert status == 130 and result['status'] == 'cancelled' and seen == [False]
    assert len(text_calls(transport)) == calls
    # Original and structure inspection retain their separate existing values.
    assert invoke(service, capsys, 'read', '--job', identity, '--part', 'original')[0] == 0
    assert invoke(service, capsys, 'read', '--job', identity, '--part', 'structure')[0] == 0
    assert seen == [False]


def archive(tmp_path, left, right, outputs, joined, *, policy=POLICY, second_section=None):
    """Write known expected bytes independently of either joining implementation."""
    literal = '\n```literal```\n'
    second = {'kind': 'literal', 'text': literal} if second_section is None else second_section
    second_output = literal if second_section is None else 'Кінець'
    documents = [dict(title='First', sections=[dict(kind='paragraph', text=left + right), second]),
                 dict(title='Second', sections=[dict(kind='paragraph', text='Other')])]
    parts = [left, right, second['text'], '\n\n', 'Other']
    values = [*outputs, second_output, '\n\n', 'Інший']
    source, translated = ''.join(parts), joined + ''.join(values[2:])
    receipts = [dict(index=index, text=value, source_sha256=probe.digest(part.encode()),
                     translation_sha256=probe.digest(value.encode()))
                for index, (part, value) in enumerate(zip(parts, values))]
    job = dict(id='joined-job', source_text=source, source_language='en', target_language='uk',
        receipts=receipts, structure={'documents': documents},
        profile=dict(provider='libretranslate-local', endpoint='http://127.0.0.1:5000', model='fixture'))
    structured = deepcopy(documents)
    for row, output in zip(structured[0]['sections'] + structured[1]['sections'],
                           (joined, second_output, values[-1])):
        row['translated'] = output
    (tmp_path / 'original.txt').write_bytes(source.encode())
    (tmp_path / 'translated.txt').write_bytes(translated.encode())
    (tmp_path / 'bilingual.txt').write_bytes((
        'MACHINE TRANSLATION DERIVATIVE; NOT SOURCE QUOTATION AUTHORITY\n\n' + '\n\n'.join(
        'ORIGINAL\n' + part + '\nTRANSLATION\n' + value for part, value in zip(parts, values))).encode())
    write_json(tmp_path / 'translation.narration.json', dict(kind='research-narration-draft', version=1,
        source_id='translation-source:' + probe.digest(source.encode()), source_text=source,
        source_sha256=probe.digest(source.encode()), reading_sha256=probe.digest(translated.encode()),
        edits=[dict(start=0, end=len(source), before=source, after=translated,
                    reason='Machine translation derivative; not a source quotation', substitutions=[])]))
    write_json(tmp_path / 'structured-translation.json', dict(schema='carr-structured-translation-export/1',
        documents=structured, source_is_immutable=True, quotation_authority=False))
    (tmp_path / 'structured-bilingual.html').write_bytes(render_legacy_html(structured).encode())
    report = dict(schema='carr-translation-export/4', job_id=job['id'], source_sha256=probe.digest(source.encode()),
        documents=2, source_language='en', target_language='uk', quotation_authority=False, source_is_immutable=True,
        local_runtime_identity='not attested by the local API', **job['profile'],
        structure_sha256=probe.digest(json.dumps(job['structure'], ensure_ascii=False,
            sort_keys=True, separators=(',', ':'), allow_nan=False).encode()),
        chunks=[{key: value for key, value in row.items() if key != 'text'} for row in receipts],
        files={name: probe.digest((tmp_path / name).read_bytes()) for name in probe.FILES})
    if policy != 'missing':
        report['chunk_join_policy'] = policy
    write_json(tmp_path / 'translation-provenance.json', report)

    def split(section):
        return (left, right) if section is documents[0]['sections'][0] else (section['text'],)

    return SimpleNamespace(folder=tmp_path, job=job, parts=parts, report=report,
                           split=split, structured=structured, translated=translated)


def verify(value):
    assert probe.verify_export(value.folder, value.job, parts=value.parts,
                               section_parts=value.split) == value.report['files']
    probe.verify_export_details(value.folder, value.job, value.parts, value.split, html_profile='legacy')


@pytest.mark.parametrize('left,right,outputs,joined', [
    ('Source ', 'text', ('Перший', 'другий'), 'Перший другий'),
    ('Source\r\n', '\ttext', ('А', 'Б'), 'А\r\n\tБ'),
    ('Source\u00a0', 'text', ('А', 'Б'), 'А\u00a0Б'),
    ('Source', '\u202ftext', ('А', 'Б'), 'А\u202fБ'),
    ('forced', 'split', ('не', 'ділити'), 'неділити'),
    ('Source ', 'text', ('А ', 'Б'), 'А Б'),
    ('Source ', 'text', ('А', '\tБ'), 'А\tБ'),
])
def test_probe_accepts_only_exact_declared_source_seams(tmp_path, left, right, outputs, joined):
    verify(archive(tmp_path, left, right, outputs, joined))


def test_probe_does_not_restore_whitespace_between_explicit_sections(tmp_path):
    value = archive(tmp_path, 'Source ', 'tail ', ('А', 'Б'), 'А Б',
                    second_section={'kind': 'paragraph', 'text': ' Next'})
    verify(value)
    assert 'А БКінець' in value.translated


def test_probe_requires_independent_source_chunks_for_new_policy(tmp_path):
    value = archive(tmp_path, 'Source ', 'tail', ('А', 'Б'), 'А Б')
    with pytest.raises(RuntimeError, match='Source chunk inventory'):
        probe.verify_export(value.folder, value.job)


def test_probe_keeps_legacy_missing_policy_raw_concatenation(tmp_path):
    value = archive(tmp_path, 'Source ', 'tail', ('А', 'Б'), 'АБ', policy='missing')
    assert probe.verify_export(value.folder, value.job) == value.report['files']
    verify(value)


@pytest.mark.parametrize('entry', ['basic', 'details'])
@pytest.mark.parametrize('policy', [None, '', 'future-policy', True, {}])
def test_probe_rejects_unknown_join_policy(tmp_path, entry, policy):
    value = archive(tmp_path, 'Source ', 'tail', ('А', 'Б'), 'АБ', policy=policy)
    with pytest.raises(RuntimeError, match='Unsupported exported chunk join policy'):
        if entry == 'basic':
            probe.verify_export(value.folder, value.job)
        else:
            probe.verify_export_details(value.folder, value.job, value.parts, value.split, html_profile='legacy')


@pytest.mark.parametrize('policy,wrong', [(POLICY, 'АБ'), ('missing', 'А Б'), (POLICY, 'А  Б')])
def test_policy_does_not_allow_alternative_rehashed_derivative(tmp_path, policy, wrong):
    value = archive(tmp_path, 'Source ', 'tail', ('А', 'Б'), wrong, policy=policy)
    with pytest.raises(RuntimeError):
        verify(value)


@pytest.mark.parametrize('case', ['receipt_order', 'source_hash', 'output_hash', 'source_parts'])
def test_join_policy_retains_exact_receipt_and_source_binding(tmp_path, case):
    value = archive(tmp_path, 'Source ', 'tail', ('А', 'Б'), 'А Б')
    if case == 'receipt_order':
        value.job['receipts'][0]['index'] = 1
    elif case == 'source_hash':
        value.job['receipts'][0]['source_sha256'] = '0' * 64
    elif case == 'output_hash':
        value.job['receipts'][1]['translation_sha256'] = '0' * 64
    else:
        value.parts[0] += value.parts[1][0]
        value.parts[1] = value.parts[1][1:]
        assert ''.join(value.parts) == value.job['source_text']
    value.report['chunks'] = [{key: item for key, item in row.items() if key != 'text'}
                              for row in value.job['receipts']]
    write_json(value.folder / 'translation-provenance.json', value.report)
    with pytest.raises(RuntimeError):
        verify(value)


def test_join_policy_keeps_raw_bilingual_receipts(tmp_path):
    value = archive(tmp_path, 'Source ', 'tail', ('А', 'Б'), 'А Б')
    path = value.folder / 'bilingual.txt'
    path.write_bytes(path.read_bytes().replace('TRANSLATION\nА'.encode(), 'TRANSLATION\nА '.encode()))
    value.report['files'][path.name] = probe.digest(path.read_bytes())
    write_json(value.folder / 'translation-provenance.json', value.report)
    with pytest.raises(RuntimeError, match='Bilingual derivative changed'):
        verify(value)


def test_join_policy_counts_restored_separators_in_output_budget():
    parts = ['x '] * 40
    translated = 'y' * 200_000
    receipts = [dict(index=index, text=translated, source_sha256=sha256(part.encode()).hexdigest(),
                     translation_sha256=sha256(translated.encode()).hexdigest())
                for index, part in enumerate(parts)]
    job = dict(source_text=''.join(parts), receipts=receipts,
               structure={'documents': [{'sections': [{'kind': 'paragraph', 'text': ''.join(parts)}]}]})
    with pytest.raises(RuntimeError, match='output budget'):
        probe._expected_export_translation({'chunk_join_policy': POLICY}, job, parts, lambda section: tuple(parts))
