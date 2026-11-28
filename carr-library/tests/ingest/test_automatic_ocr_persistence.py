"""Opt-in OCR transport through current identities and actual isolated workers.

Painted native PDF/TXT inputs test persistence, not language-detection quality.
No OCR engine/model is substituted and no optional prerequisite is skipped.
"""
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.catalog.intake import snapshot
from carr_library.conversion import ConversionBudget, ConversionError, ConversionService
from carr_library.conversion import service as conversion_service
from carr_library.conversion.worker import convert_request
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.ingest import worker
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.publication_identity import (
    PublicationAttempt, request_identity, validate_configuration)
from carr_library.ingest.source_profiles import PdfProfile, profile_from_config


MANUAL = dict(languages='eng', dpi=300, timeout=30, max_pixels=20_000_000,
              orientation=False, model_policy='default', model_pack_path=None,
              model_pack_sha256=None, model_profile='installed')


def metadata():
    return dict(title='Exact OCR request', authors=['Synthetic author'], language='en',
                edition=None, volume=None, collections=[],
                work_id=uuid4().hex, edition_id=uuid4().hex)


def native_pdf(path):
    """A real painted page: no OCR candidate or recognizer is simulated here."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
        DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 14 Tf 30 240 Td (Original railway evidence.) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    with path.open('wb') as destination:
        writer.write(destination)
    writer.close()
    return path


def prepared(tmp_path, *, automatic=True):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Saved OCR choice')
    source = tmp_path / 'Україна.txt'
    source.write_bytes('Original railway evidence.\r\nДругий рядок.'.encode('utf-8'))
    config = Config(automatic_languages=automatic)
    selected = metadata()
    record = worker.prepare_request(app.root, workspace, source, selected, config,
        expected_manifest=snapshot(source.parent, source.name).manifest())
    return app, workspace, source, selected, config, record


@pytest.mark.parametrize('explicit', [False, True], ids=['default', 'explicit-manual'])
def test_manual_serialization_keeps_exact_released_json_bytes(explicit):
    config = Config(automatic_languages=False) if explicit else Config()
    # Literal baseline is independent of dataclass field enumeration.
    expected = ('{"dpi":300,"languages":"eng","max_pixels":20000000,'
                '"model_pack_path":null,"model_pack_sha256":null,'
                '"model_policy":"default","model_profile":"installed",'
                '"orientation":false,"timeout":30}')
    assert config_dict(config) == MANUAL
    assert canonical(config_dict(config)).encode('utf-8') == expected.encode('utf-8')
    assert len(config_dict(config)) == 9 and 'automatic_languages' not in config_dict(config)
    assert validate_configuration(config_dict(config)) == config


@pytest.mark.parametrize('automatic', [False, True], ids=['manual-nine', 'automatic-ten'])
def test_prepared_request_and_actual_resumed_worker_keep_exact_choice(tmp_path, monkeypatch, automatic):
    app, workspace, source, selected, config, planned = prepared(tmp_path, automatic=automatic)
    raw = source.read_bytes()
    request_path = app.root / 'import-requests' / (planned['request_id'] + '.json')
    before = request_path.read_bytes()
    expected = dict(MANUAL, **({'automatic_languages': True} if automatic else {}))
    frozen = request_identity(planned)
    attempt = PublicationAttempt(uuid4().hex, frozen)
    assert attempt.request()['config'] == planned['config'] == expected
    assert worker.prepare_request(app.root, workspace, source, selected, config,
        request_id=planned['request_id'], expected_manifest=planned['expected_manifest']) == planned
    assert request_path.read_bytes() == before

    invoke, calls = worker._invoke, []
    def observed(message, **options):
        calls.append(dict(message))
        return invoke(message, **options)
    monkeypatch.setattr(worker, '_invoke', observed)
    result = LibraryApp(app.root).resume_import(workspace, planned['request_id'])
    assert result['state'] == 'complete' and result['isolated'] is True, result
    assert len(calls) == 1 and calls[0]['request_id'] == planned['request_id']
    assert calls[0]['request_sha256'] == sha256(frozen.encode('utf-8')).hexdigest()
    saved = worker.load_request(app.root, planned['request_id'])
    assert saved['config'] == expected and source.read_bytes() == raw
    with app.read(workspace) as db:
        receipt = db.execute('SELECT request_id,attempt FROM import_publication '
                             'WHERE revision=?', (result['id'],)).fetchone()
        assert tuple(receipt) == (planned['request_id'], saved['attempt'])
    assert LibraryApp(app.root).resume_import(workspace, planned['request_id'])['id'] == result['id']
    assert len(calls) == 1
    assert app.search(workspace, 'railway')[0].quote == 'railway'


@pytest.mark.parametrize('replacement', [Config(), Config(languages='ukr', automatic_languages=True)],
                         ids=['automatic-to-manual', 'different-bootstrap-model'])
def test_prepared_automatic_request_cannot_be_silently_retargeted(tmp_path, replacement):
    app, workspace, source, selected, _, planned = prepared(tmp_path)
    request_path = app.root / 'import-requests' / (planned['request_id'] + '.json')
    before = request_path.read_bytes()
    with pytest.raises(ValueError, match='planned identity'):
        worker.prepare_request(app.root, workspace, source, selected, replacement,
            request_id=planned['request_id'], expected_manifest=planned['expected_manifest'])
    assert request_path.read_bytes() == before
    assert worker.load_request(app.root, planned['request_id'])['config']['automatic_languages'] is True
    assert app.browse(workspace) == ()


def invalid_configuration(change):
    value = dict(MANUAL, automatic_languages=True)
    if change in ('false', 'zero', 'one', 'text', 'null'):
        value['automatic_languages'] = dict(false=False, zero=0, one=1, text='true', null=None)[change]
    elif change == 'legacy-opt-in':
        del value['model_pack_path']
        del value['model_pack_sha256']
    elif change == 'partial-pack':
        del value['model_pack_sha256']
    elif change == 'unknown':
        value['run_command'] = 'unselected'
    elif change == 'boolean-budget':
        value['timeout'] = True
    else:
        raise AssertionError(change)
    return value


@pytest.mark.parametrize('change', [
    'false', 'zero', 'one', 'text', 'null', 'legacy-opt-in',
    'partial-pack', 'unknown', 'boolean-budget'])
def test_noncanonical_saved_opt_in_refuses_before_actual_worker_launch(tmp_path, monkeypatch, change):
    app, workspace, _, _, _, record = prepared(tmp_path)
    record['config'] = invalid_configuration(change)
    with pytest.raises(ValueError):
        validate_configuration(record['config'])
    with pytest.raises(ValueError):
        request_identity(record)
    worker._store(app.root, record['request_id'], record)
    path = app.root / 'import-requests' / (record['request_id'] + '.json')
    before = path.read_bytes()
    monkeypatch.setattr(worker, '_invoke', lambda *a, **k:
                        pytest.fail('Invalid saved configuration reached a native worker.'))
    with pytest.raises(ValueError):
        app.resume_import(workspace, record['request_id'])
    assert path.read_bytes() == before
    assert app.browse(workspace) == ()


@pytest.mark.parametrize('change', ['mode', 'model'])
def test_actual_worker_refuses_config_changed_after_parent_fingerprint(tmp_path, monkeypatch, change):
    app, workspace, source, _, _, planned = prepared(tmp_path)
    before = source.read_bytes()
    invoke, replies = worker._invoke, []
    def changed(message, **options):
        record = worker.load_request(app.root, planned['request_id'])
        if change == 'mode':
            del record['config']['automatic_languages']
        else:
            record['config']['languages'] = 'ukr'
        worker._store(app.root, planned['request_id'], record)
        reply = invoke(message, **options)
        replies.append(reply)
        return reply
    monkeypatch.setattr(worker, '_invoke', changed)
    result = app.resume_import(workspace, planned['request_id'])
    assert len(replies) == 1 and replies[0]['state'] == 'failed'
    assert 'changed before this worker attempt' in replies[0]['message']
    assert result['state'] == 'failed' and not result.get('publication_recovered')
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    assert source.read_bytes() == before


@pytest.mark.parametrize('automatic', [False, True], ids=['manual', 'automatic'])
@pytest.mark.parametrize('file_backed', [False, True], ids=['ordinary-pdf', 'file-profile-pdf'])
def test_actual_native_pdf_binds_same_config_in_request_journal_and_checkpoint(
        tmp_path, automatic, file_backed):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Native PDF identity')
    source = native_pdf(tmp_path / 'painted.pdf')
    before = source.read_bytes()
    config = Config(automatic_languages=automatic)
    profile = PdfProfile(1024 * 1024) if file_backed else None
    result = app.import_file(workspace, source, config=config, source_profile=profile)
    assert result['state'] == 'complete' and result['isolated'] is True, result
    assert result['verified'] is False
    request = worker.load_request(app.root, result['request_id'])
    expected = dict(MANUAL, **({'automatic_languages': True} if automatic else {}))
    assert request['config'] == expected
    assert request['version'] == (3 if file_backed else 1)
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
        settings = json.loads(db.execute('SELECT config FROM job WHERE id=?',
                                         (result['id'],)).fetchone()[0])
        payload, digest = db.execute('SELECT payload,digest FROM checkpoint WHERE job=?',
                                     (result['id'],)).fetchone()
    page = json.loads(payload)
    assert settings['config'] == expected and page['provenance']['config'] == expected
    assert ('language_detection' in settings['runtime_identity']) is automatic
    assert page['provenance']['method'] == 'native' and page['status'] == 'candidate'
    assert sha256(payload.encode('utf-8')).hexdigest() == digest
    assert profile_from_config(settings) == profile
    assert source.read_bytes() == before
    assert app.resume_import(workspace, result['request_id'])['id'] == result['id']


@pytest.mark.parametrize('automatic', [False, True], ids=['manual', 'automatic'])
def test_saved_scan_pages_and_reopened_batch_forward_choice_to_real_worker(tmp_path, automatic):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Bound scan configuration')
    selected = tmp_path / 'selected'
    selected.mkdir()
    for index in range(3):
        (selected / (str(index) + '.txt')).write_text(
            'Original scan source ' + str(index), encoding='utf-8')
    config = Config(automatic_languages=automatic)
    first = app.plan_import_batch_page(workspace, [selected], config=config, file_budget=1)
    second = LibraryApp(app.root).continue_import_scan(workspace, first['batch_id'])
    expected = config_dict(config)
    assert first['config'] == second['config'] == expected
    assert second['scan']['previous_batch'] == first['batch_id']
    completed = LibraryApp(app.root).run_import_batch(workspace, first['batch_id'])
    assert completed['counts']['complete'] == 1 and completed['counts']['failed'] == 0
    row, = completed['rows']
    assert row['result']['isolated'] is True
    saved = worker.load_request(app.root, row['request_id'])
    assert saved['config'] == expected and saved['metadata']['edition_id'] == row['edition_id']
    assert LibraryApp(app.root).import_batch(workspace, second['batch_id'])['config'] == expected


@pytest.mark.parametrize('automatic', [False, True], ids=['manual', 'automatic'])
def test_conversion_service_sends_canonical_choice_to_actual_worker(tmp_path, monkeypatch, automatic):
    source = native_pdf(tmp_path / 'source.pdf')
    before = source.read_bytes()
    output = tmp_path / 'reading'
    output.mkdir()
    config = Config(automatic_languages=automatic)
    invoke, messages = conversion_service._invoke, []
    def observed(message, **options):
        messages.append(dict(message))
        return invoke(message, **options)
    monkeypatch.setattr(conversion_service, '_invoke', observed)
    service = ConversionService(output, input_roots=(source,), ocr_config=config)
    result = service.extract(source, 'reading.txt')
    assert len(messages) == 1 and messages[0]['ocr_config'] == config_dict(config)
    assert len(messages[0]['ocr_config']) == (10 if automatic else 9)
    assert 'Original railway evidence.' in result.path.read_text(encoding='utf-8')
    assert result.report['verified_for_quotation'] is False
    assert result.report['source_sha256'] == sha256(before).hexdigest()
    assert source.read_bytes() == before


@pytest.mark.parametrize('change', [
    'false', 'one', 'text', 'null', 'legacy-opt-in', 'partial-pack', 'unknown'])
def test_conversion_transport_refuses_noncanonical_opt_in_before_source_read(tmp_path, monkeypatch, change):
    source = tmp_path / 'source.txt'
    source.write_bytes(b'Original source')
    output, report = tmp_path / 'reading.txt', tmp_path / 'details.json'
    message = dict(action='convert', source=str(source), output=str(output), report=str(report),
        sha256=sha256(source.read_bytes()).hexdigest(), source_size=source.stat().st_size,
        budget=asdict(ConversionBudget()), ocr_config=invalid_configuration(change), timeout=120)
    from carr_library.conversion import worker as conversion_worker
    monkeypatch.setattr(conversion_worker, 'verified_reader', lambda *a, **k:
                        pytest.fail('Invalid OCR configuration reached source bytes.'))
    with pytest.raises(ConversionError, match='OCR configuration'):
        convert_request(message)
    assert source.read_bytes() == b'Original source'
    assert not output.exists() and not report.exists()
