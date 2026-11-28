"""Compatibility seams between retained file import and explicit large profiles."""
from dataclasses import asdict
from hashlib import sha256
from types import SimpleNamespace
import json
import os

import pytest

from carr_library.application import LibraryApp
from carr_library.catalog.intake import MAX_BYTES
from carr_library.catalog.streaming_pdf import FileAsset, MAX_PDF_BYTES
from carr_library.extract.page_ocr import Config
from carr_library.ingest import file_pdf, publication_identity, source_profiles, worker
from carr_library.ingest.retained_assets import RetainedAssets
from carr_library.ingest.source_profiles import LargeTextProfile, PdfProfile
from carr_library.ingest.streamed_text import TextProfile


def metadata():
    return dict(title='Original', authors=[], language=None, edition=None,
                volume=None, collections=[], work_id='work', edition_id='edition')


def _assert_successor_acknowledgement(before_raw, after_raw, child):
    from carr_library.ingest.batches import validate_saved_scan_successor
    before, after = json.loads(before_raw), json.loads(after_raw)
    assert 'published_successor' not in before['scan']
    acknowledgement = {'version': 1, 'batch_id': child['batch_id'],
                       'request_sha256': child['scan']['request_sha256']}
    assert after['scan']['published_successor'] == acknowledgement
    validate_saved_scan_successor(after, child)
    expected = json.loads(before_raw)
    expected['scan']['published_successor'] = acknowledgement
    assert isinstance(after['updated'], str) and after['updated']
    expected['updated'] = after['updated']
    assert after_raw == (json.dumps(expected, ensure_ascii=False, sort_keys=True,
                                   separators=(',', ':')) + '\n').encode('utf-8')


@pytest.mark.parametrize('budget', [None, 1024**2], ids=['historical-default', 'explicit-pdf'])
def test_legacy_pdf_request_identity_keeps_exact_original_shape(tmp_path, budget):
    root, source = tmp_path / 'library', tmp_path / 'source.pdf'
    record = worker._request_record(root, 'workspace', source, metadata(), Config(), 'a' * 32,
                                   pdf_max_bytes=budget)
    expected = dict(version=1, request_id='a' * 32, data_dir=str(root.resolve()),
                    workspace='workspace', source=str(source.absolute()), metadata=metadata(),
                    config=asdict(Config()), expected_manifest=None, pinned_asset=None, resume_job=None)
    if budget is not None:
        expected['pdf_max_bytes'] = budget
    assert json.loads(publication_identity.request_identity(record)) == expected
    assert 'source_profile' not in record


def test_legacy_text_profile_retains_its_exact_schema_with_explicit_suffix(tmp_path):
    profile = TextProfile(1024)
    assert (profile.suffix, profile.mime, profile.maximum_timeout, profile.maximum_records) == (
        '.txt', 'text/plain', 600, 8192)
    assert profile.to_dict() == {'schema': 'carr-streamed-text-profile/1', 'maximum_bytes': 1024}
    record = worker._request_record(tmp_path, 'workspace', tmp_path / 'book.txt',
                                    metadata(), Config(), 'b' * 32, source_profile=profile)
    assert record['version'] == 2
    assert json.loads(publication_identity.request_identity(record))['source_profile'] == profile.to_dict()


@pytest.mark.parametrize('profile', [TextProfile(1024), LargeTextProfile(1024), PdfProfile(1024)],
                         ids=['legacy-text', 'large-text', 'large-pdf'])
def test_explicit_profile_never_acquires_legacy_pdf_launch_budget(tmp_path, profile):
    source = tmp_path / ('source' + profile.suffix)
    with pytest.raises(ValueError, match='allowance'):
        worker._request_record(tmp_path, 'workspace', source, metadata(), Config(), 'c' * 32,
                               source_profile=profile, pdf_max_bytes=1024)


@pytest.mark.parametrize('profile,version', [
    (TextProfile(1024), 3), (LargeTextProfile(1024), 2),
    (PdfProfile(1024), 2), (LargeTextProfile(1024), 1)],
    ids=['old-text-as-large', 'large-text-as-old', 'large-pdf-as-old', 'large-as-legacy'])
def test_publication_identity_rejects_crossed_profile_version(tmp_path, profile, version):
    record = worker._request_record(tmp_path, 'workspace', tmp_path / ('source' + profile.suffix),
                                    metadata(), Config(), 'd' * 32, source_profile=profile)
    record['version'] = version
    with pytest.raises(ValueError, match='profile|schema'):
        publication_identity.request_identity(record)


@pytest.mark.parametrize('size', [MAX_BYTES + 1, MAX_PDF_BYTES], ids=['over-byte-intake', 'native-limit'])
def test_legacy_pdf_catalog_admission_does_not_require_new_profile_or_read_configs(size):
    class NoQuery:
        def execute(self, *args):
            pytest.fail('Historical FileAsset admission must not reinterpret configuration rows.')
    assert source_profiles.catalog_profile(NoQuery(), 'a' * 64, 'application/pdf', size) is None


@pytest.mark.parametrize('size', [129 * 1024**2, 4 * 1024**3], ids=['over-old-text', 'new-maximum'])
def test_large_text_catalog_bytes_still_require_exact_sealed_profile(size):
    class NoSeal:
        def execute(self, statement, parameters):
            assert 'JOIN sealed' in statement and parameters == ('a' * 64,)
            return iter(())
    with pytest.raises(ValueError, match='sealed'):
        source_profiles.catalog_profile(NoSeal(), 'a' * 64, 'text/plain', size)


def test_large_pdf_keeps_existing_native_unsigned_long_byte_ceiling(tmp_path, monkeypatch):
    monkeypatch.setattr(file_pdf, 'regular_file',
                        lambda _: SimpleNamespace(st_nlink=1, st_size=MAX_PDF_BYTES + 1))
    with pytest.raises(ValueError, match='allowance'):
        file_pdf._regular(tmp_path / 'source.pdf', PdfProfile(4 * 1024**3))


@pytest.mark.parametrize('profile', [TextProfile(1024), LargeTextProfile(1024), PdfProfile(1024)],
                         ids=['legacy-text', 'large-text', 'large-pdf'])
def test_profiled_retention_cancellation_preserves_original_and_existing_receipt(tmp_path, profile):
    original = tmp_path / ('source' + profile.suffix)
    raw = b'%PDF-1.7\noriginal' if isinstance(profile, PdfProfile) else b'Exact original\r\n'
    original.write_bytes(raw)
    root = tmp_path / 'originals'
    root.mkdir()
    retained = RetainedAssets(root)
    digest = sha256(raw).hexdigest()
    target = retained.retain_file(original, profile.mime, digest, len(raw), profile=profile)
    before = target.read_bytes()
    with pytest.raises(InterruptedError):
        retained.resolve(digest, profile=profile, cancelled=lambda: True)
    assert target.read_bytes() == before == original.read_bytes()


def test_legacy_file_asset_overload_keeps_original_bytes_and_current_identity(tmp_path):
    source = tmp_path / 'source.pdf'
    source.write_bytes(b'%PDF-1.7\nExact retained original\n')
    asset = FileAsset.capture(source)
    root = tmp_path / 'originals'
    root.mkdir()
    target = RetainedAssets(root).retain_file(asset)
    assert target.read_bytes() == source.read_bytes()
    assert target.name == asset.digest + '.pdf'


def test_small_page_budget_preserves_current_cursor_schema_and_saved_child(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Bounded continuation')
    folder = tmp_path / 'sources'
    folder.mkdir()
    for number in range(3):
        (folder / f'{number}.txt').write_text(f'Immutable source {number}', encoding='utf-8')
    first = app.plan_import_batch_page(workspace, [folder], file_budget=1, timeout=60)
    assert first['version'] == 2 and first['total'] == 1
    assert set(first['scan']) == {'roots', 'cursor', 'next_batch_id', 'previous_batch_id',
                                  'request_sha256', 'review_required', 'unscanned_sources'}
    selected = first['scan']['next_batch_id']
    parent = app.root / 'import-batches' / (first['batch_id'] + '.json')
    before = parent.read_bytes()
    second = app.continue_import_scan(workspace, first['batch_id'], file_budget=1)
    assert second['batch_id'] == selected and second['total'] == 1
    assert second['scan']['previous_batch_id'] == first['batch_id']
    acknowledged = parent.read_bytes()
    _assert_successor_acknowledgement(before, acknowledged, second)
    child_path = app.root / 'import-batches' / (selected + '.json')
    child_before = child_path.read_bytes()
    from carr_library.ingest import batch_scan
    monkeypatch.setattr(batch_scan, 'scan_paths_page',
                        lambda *a, **k: pytest.fail('An exact persisted successor must not be rescanned.'))
    assert LibraryApp(app.root).continue_import_scan(workspace, first['batch_id']) == second
    assert parent.read_bytes() == acknowledged and child_path.read_bytes() == child_before


@pytest.mark.parametrize('options', [
    {'file_budget': 0}, {'file_budget': True}, {'entry_budget': 20001},
    {'timeout': 601}, {'timeout': float('nan')}],
    ids=['zero-files', 'boolean-files', 'too-many-entries', 'over-time', 'nonfinite-time'])
def test_explicit_scan_budgets_fail_before_any_batch_publication(tmp_path, options):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Bounded scan')
    source = tmp_path / 'source.txt'
    source.write_text('Unchanged source', encoding='utf-8')
    with pytest.raises(ValueError):
        app.plan_import_batch_page(workspace, [source], **options)
    directory = app.root / 'import-batches'
    assert not directory.exists() or not tuple(directory.glob('*.json'))
    assert source.read_bytes() == b'Unchanged source'


def test_page_create_never_replaces_foreign_target_after_preflight(tmp_path, monkeypatch):
    from carr_library.audio import jobs
    from carr_library.ingest.batches import ImportBatchStore
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Create only')
    source = tmp_path / 'source.txt'
    source.write_text('Original', encoding='utf-8')
    actual = jobs.publish_noreplace
    created = []
    def occupy(stage, destination, **options):
        destination.write_bytes(b'foreign result')
        created.append(destination)
        return actual(stage, destination, **options)
    monkeypatch.setattr(jobs, 'publish_noreplace', occupy)
    with pytest.raises(FileExistsError):
        ImportBatchStore(app).plan_page(workspace, [source])
    assert len(created) == 1 and created[0].read_bytes() == b'foreign result'


def test_continuation_reconfirms_directory_durability_before_saved_child_acknowledgement(tmp_path, monkeypatch):
    from carr_library.audio import jobs
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Retained child')
    folder = tmp_path / 'sources'
    folder.mkdir()
    for number in range(2):
        (folder / f'{number}.txt').write_text(f'Original {number}', encoding='utf-8')
    first = app.plan_import_batch_page(workspace, [folder], file_budget=1)
    child_id = first['scan']['next_batch_id']
    child_path = app.root / 'import-batches' / (child_id + '.json')
    parent_path = app.root / 'import-batches' / (first['batch_id'] + '.json')
    parent_before = parent_path.read_bytes()
    def refuse(_):
        raise OSError('injected directory durability failure')
    with monkeypatch.context() as patch:
        patch.setattr(jobs, '_sync_directory', refuse)
        with pytest.raises(OSError, match='durability'):
            app.continue_import_scan(workspace, first['batch_id'], file_budget=1)
        assert child_path.is_file()
        child_before = child_path.read_bytes()
        assert parent_path.read_bytes() == parent_before
        with pytest.raises(OSError, match='durability'):
            app.continue_import_scan(workspace, first['batch_id'])
        assert parent_path.read_bytes() == parent_before
        assert child_path.read_bytes() == child_before
    result = app.continue_import_scan(workspace, first['batch_id'])
    assert result['batch_id'] == child_id
    assert child_path.read_bytes() == child_before
    acknowledged = parent_path.read_bytes()
    _assert_successor_acknowledgement(parent_before, acknowledged, result)
    from carr_library.ingest import batch_scan
    monkeypatch.setattr(batch_scan, 'scan_paths_page',
                        lambda *a, **k: pytest.fail('The durable saved child must not be rescanned.'))
    assert app.continue_import_scan(workspace, first['batch_id']) == result
    assert child_path.read_bytes() == child_before and parent_path.read_bytes() == acknowledged
