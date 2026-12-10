"""Bounded first-response transport tests with in-memory HTTP; no network or weights."""
import copy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
import stat
import warnings
import zipfile
import json
from urllib.error import HTTPError
from urllib.request import Request

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import acquire_p8_development as acquire


class Response(BytesIO):
    def __init__(self, body, *, status=200, headers=None, url='https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/actions/artifacts/16370626508/zip'):
        super().__init__(body)
        self.status, self.headers, self.url = status, headers or {}, url

    def geturl(self):
        return self.url


class Opener:
    def __init__(self, response):
        self.response, self.calls = response, []

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def setup(monkeypatch, body=b'fixed inert publisher bytes', **response):
    row = dict(path='config.json', local='config.json', bytes=len(body),
               maximum_bytes=len(body), sha256=sha256(body).hexdigest())
    opener = Opener(Response(body, **response))
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: opener)
    monkeypatch.setattr(acquire, 'monotonic', lambda: 0.)
    records = []
    return row, opener, records


def call_download(row, destination, *, deadline, checkpoint):
    return acquire.download_first(acquire.API + '/actions/artifacts/16370626508/zip', destination,
        token='t' * 40, deadline=deadline, checkpoint=checkpoint, maximum=row['maximum_bytes'],
        expected_bytes=row['bytes'], expected_sha256=row['sha256'], allow_redirects=True)


def test_original_single_response_is_hashed_and_published_without_retry(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch)
    destination = tmp_path / row['local']
    receipt = call_download(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert destination.read_bytes() == b'fixed inert publisher bytes'
    assert receipt['status'] == 'VERIFIED' and receipt['requests_started'] == 1
    assert len(opener.calls) == 1
    request, timeout = opener.calls[0]
    assert request.full_url == acquire.API + '/actions/artifacts/16370626508/zip'
    assert request.headers.get('Authorization') == 'Bearer ' + 't' * 40
    assert timeout == acquire.SOCKET_SECONDS
    assert not destination.with_name(destination.name + '.partial').exists()
    assert records[0]['status'] == 'STARTED' and records[-1]['status'] == 'VERIFIED'


@pytest.mark.parametrize('change', [
    {'status': 206},
    {'headers': {'Content-Encoding': 'gzip'}},
    {'headers': {'Content-Length': '9999'}},
    {'headers': {'Content-Length': '0'}},
    {'headers': {'Content-Length': '²'}},
    {'headers': {'Content-Length': '-2'}},
    {'url': 'http://huggingface.co/model'},
    {'url': 'https://unapproved.invalid/model'},
])
def test_transport_metadata_failure_is_retained_without_any_retry(monkeypatch, tmp_path, change):
    row, opener, records = setup(monkeypatch, **change)
    destination = tmp_path / row['local']
    with pytest.raises(ValueError):
        call_download(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert len(opener.calls) == 1 and records[-1]['status'] == 'FAIL'
    assert destination.with_name(destination.name + '.partial').is_file()
    assert not destination.exists()


def test_wrong_digest_keeps_the_exact_original_partial_bytes(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch)
    row['sha256'] = '0' * 64
    destination = tmp_path / row['local']
    with pytest.raises(ValueError, match='byte_identity'):
        call_download(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    raw = destination.with_name(destination.name + '.partial').read_bytes()
    assert raw == b'fixed inert publisher bytes'
    assert records[-1]['sha256'] == sha256(raw).hexdigest()
    assert records[-1]['bytes_received'] == len(raw)
    assert len(opener.calls) == 1


def test_oversized_response_is_stopped_after_one_extra_bound_check_byte(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch, body=b'123456789')
    row.update(bytes=4, maximum_bytes=4)
    destination = tmp_path / row['local']
    with pytest.raises(ValueError, match='byte_bound'):
        call_download(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert destination.with_name(destination.name + '.partial').read_bytes() == b'12345'
    assert records[-1]['bytes_received'] == 5
    assert len(opener.calls) == 1


def test_late_complete_response_cannot_be_promoted_despite_matching_hash(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch)
    clock = [0.]
    original = opener.response.read
    def read(size):
        block = original(size)
        if not block:
            clock[0] = 300.
        return block
    opener.response.read = read
    monkeypatch.setattr(acquire, 'monotonic', lambda: clock[0])
    with pytest.raises(TimeoutError):
        call_download(row, tmp_path / row['local'], deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert records[-1]['status'] == 'FAIL' and records[-1]['sha256'] == row['sha256']
    assert len(opener.calls) == 1


def test_existing_first_partial_is_never_reopened_or_replaced(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch)
    partial = tmp_path / 'config.json.partial'
    partial.write_bytes(b'original first partial')
    with pytest.raises(FileExistsError):
        call_download(row, tmp_path / 'config.json', deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert partial.read_bytes() == b'original first partial'
    assert opener.calls == []


def test_http_error_retains_first_status_and_bounded_original_body_without_second_get(monkeypatch, tmp_path):
    row, _, records = setup(monkeypatch)
    body = b'original publisher rejection' * 400
    error = HTTPError('https://api.github.com/public', 403, 'Forbidden', {}, BytesIO(body))
    opener = Opener(error)
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: opener)
    with pytest.raises(acquire.AcquisitionError, match='http_status_403'):
        call_download(row, tmp_path / 'config.json', deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    receipt = records[-1]
    assert receipt['response_status'] == 403 and receipt['status'] == 'FAIL'
    assert receipt['http_error_body']['truncated'] is True
    assert (tmp_path / 'config.json.http-error').read_bytes() == body[:8192]
    assert receipt['http_error_body']['sha256'] == sha256(body[:8192]).hexdigest()
    assert len(opener.calls) == 1


@pytest.mark.parametrize('url', [
    'http://api.github.com/a', 'https://api.github.com:444/a',
    'https://api.github.com.unapproved.invalid/a', 'https://user:secret@huggingface.co/a',
    'https://127.0.0.1/a', 'file:///tmp/a', 'https://api.github.com/a#fragment',
])
def test_redirect_destinations_cannot_escape_the_fixed_https_publisher_set(url):
    with pytest.raises(ValueError):
        acquire.checked_url(url)


def test_signed_redirects_never_receive_the_read_token_and_have_a_fixed_bound(monkeypatch, tmp_path):
    row, _, records = setup(monkeypatch)
    redirects = []
    class Redirecting:
        def open(self, request, timeout):
            redirects.append(request)
            if len(redirects) <= acquire.MAX_REDIRECTS:
                raise HTTPError(request.full_url, 302, 'Found',
                    {'Location': 'https://results.blob.core.windows.net/pinned?signature=private'}, None)
            return Response(b'fixed inert publisher bytes',
                url='https://results.blob.core.windows.net/pinned?signature=private')
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: Redirecting())
    result = call_download(row, tmp_path / 'config.json', deadline=300.,
                           checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert len(redirects) == acquire.MAX_REDIRECTS + 1
    assert redirects[0].headers['Authorization'] == 'Bearer ' + 't' * 40
    assert all(request.headers.get('Authorization') is None for request in redirects[1:])
    assert result['redirects'] == ['results.blob.core.windows.net'] * acquire.MAX_REDIRECTS
    assert 'private' not in json.dumps(result) and 't' * 40 not in json.dumps(result)


def test_excessive_redirects_fail_without_a_fifth_request(monkeypatch, tmp_path):
    row, _, records = setup(monkeypatch)
    calls = []
    class Looping:
        def open(self, request, timeout):
            calls.append(request)
            raise HTTPError(request.full_url, 302, 'Found',
                {'Location': 'https://results.blob.core.windows.net/fixed'}, None)
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: Looping())
    with pytest.raises(acquire.AcquisitionError, match='excess_redirect'):
        call_download(row, tmp_path / 'config.json', deadline=300.,
                      checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert len(calls) == acquire.MAX_REDIRECTS + 1
    assert records[-1]['status'] == 'FAIL'


def test_metadata_requests_refuse_redirects_and_do_not_export_the_token(monkeypatch, tmp_path):
    row, _, records = setup(monkeypatch)
    opener = Opener(HTTPError(acquire.API + '/actions/runs/1', 302, 'Found',
                    {'Location': 'https://results.blob.core.windows.net/fixed?signature=private'}, None))
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: opener)
    with pytest.raises(acquire.AcquisitionError, match='unexpected_or_excess_redirect'):
        acquire.download_first(acquire.API + '/actions/runs/1', tmp_path / 'metadata.json',
            token='t' * 40, deadline=300., maximum=1024,
            checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert len(opener.calls) == 1 and 'private' not in json.dumps(records)

def test_preflight_failure_prevents_all_resource_requests_and_keeps_zero_model_calls(monkeypatch, tmp_path):
    def reject(source):
        raise ValueError('source not published')
    monkeypatch.setattr(acquire.development, 'preflight', reject)
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: pytest.fail('download before preflight'))
    report = acquire.acquire(tmp_path / 'new', tmp_path / 'evidence', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL' and report['resources'] == []
    assert report['error']['type'] == 'AcquisitionError' and report['error']['reason'] == 'source_preflight: source not published'
    assert report['model_calls'] == 0 and report['automatic_retry'] is False
    assert not (tmp_path / 'new').exists()


def test_registry_is_sealed_to_publisher_metadata_and_returned_dicts_cannot_mutate_it():
    acquire.registry.assert_sealed()
    original = acquire.registry.manifest()
    assert len(original['files']) == 2 and len(original['metadata_files']) == 11
    assert sum(row['bytes'] for row in original['files']) == 1075455672
    assert original['derivation']['source_revision'] == '1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6'
    assert original['preparation_provenance']['original_artifact']['id'] == 16370626508
    assert original['preparation_provenance']['original_receipt']['sha256'] == acquire.development.PREPARATION_RECEIPT_SHA256
    assert original['license'] == 'Apache-2.0'
    changed = acquire.registry.manifest()
    changed['files'][0]['sha256'] = '0' * 64
    assert acquire.registry.manifest() == original


def test_source_inventory_allows_authentic_empty_python_but_not_empty_receipts(tmp_path):
    path = tmp_path / '__init__.py'
    path.write_bytes(b'')
    assert acquire.development.read_bytes(path, allow_empty=True) == b''
    with pytest.raises(ValueError):
        acquire.development.read_bytes(path)


@pytest.mark.parametrize('relative', [
    acquire.development.GRAPH_INSPECTION_RECEIPT,
    acquire.development.PROSPECTIVE_SELECTION,
])
def test_graph_and_selection_byte_rejection_precedes_first_resource_request(monkeypatch, tmp_path, relative):
    development = acquire.development
    original = development.read_bytes
    target = development.ROOT / relative
    monkeypatch.setattr(development, 'read_bytes',
        lambda path, *args: original(path, *args) + b' ' if path == target else original(path, *args))
    monkeypatch.setattr(development, 'preflight', lambda source: development.prerequisite_evidence())
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: pytest.fail('resource request after bad graph proof'))
    report = acquire.acquire(tmp_path / 'new', tmp_path / 'evidence', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL' and report['resources'] == []
    assert report['error']['type'] == 'AcquisitionError'
    assert 'Frozen P8 prerequisite bytes' in report['error']['reason']
    assert report['model_calls'] == 0 and report['automatic_retry'] is False
    assert not (tmp_path / 'new').exists()


def original_metadata():
    pin = acquire.registry.manifest()['preparation_provenance']['original_artifact']
    run = dict(id=acquire.ORIGINAL_RUN, head_sha=acquire.ORIGINAL_SOURCE,
               head_branch=acquire.ORIGINAL_BRANCH, run_attempt=1, status='completed',
               conclusion='success', event='push', path=acquire.ORIGINAL_WORKFLOW,
               repository={'full_name': acquire.REPOSITORY})
    jobs = dict(total_count=1, jobs=[dict(id=acquire.ORIGINAL_JOB, run_id=acquire.ORIGINAL_RUN,
        run_attempt=1, head_sha=acquire.ORIGINAL_SOURCE,
        name='PREPARATION_ONLY one fixed resource, zero inference', status='completed', conclusion='success')])
    artifacts = dict(total_count=1, artifacts=[dict(id=pin['id'], name=pin['name'],
        size_in_bytes=pin['bytes'], digest='sha256:' + pin['sha256'], expired=False,
        archive_download_url=acquire.API + '/actions/artifacts/' + str(pin['id']) + '/zip',
        workflow_run=dict(id=acquire.ORIGINAL_RUN, head_sha=acquire.ORIGINAL_SOURCE,
                          head_branch=acquire.ORIGINAL_BRANCH))])
    return run, jobs, artifacts


def test_exact_original_metadata_accepts_only_the_successful_preparation_identity():
    pin = acquire.validate_original_metadata(*original_metadata())
    assert pin['id'] == 16370626508 and pin['bytes'] == 1092824670
    assert pin['sha256'] == 'e3850c362802feca6bf4ec78e35ee51f42eb3d301637e0967afc98bba0db13f6'


@pytest.mark.parametrize('mutate', [
    lambda r, j, a: r.update(head_sha='0' * 40),
    lambda r, j, a: r.update(run_attempt=2),
    lambda r, j, a: r.update(run_attempt=True),
    lambda r, j, a: r.update(conclusion='failure'),
    lambda r, j, a: r.update(path='foreign.yml'),
    lambda r, j, a: j.update(total_count=2),
    lambda r, j, a: j.update(total_count=True),
    lambda r, j, a: j['jobs'][0].update(run_attempt=True),
    lambda r, j, a: j['jobs'][0].update(id=148928493419),
    lambda r, j, a: j['jobs'][0].update(conclusion='skipped'),
    lambda r, j, a: a.update(total_count=True),
    lambda r, j, a: a['artifacts'][0].update(id=1),
    lambda r, j, a: a['artifacts'][0].update(expired=True),
    lambda r, j, a: a['artifacts'][0].update(size_in_bytes=1092824671),
    lambda r, j, a: a['artifacts'][0].update(digest='sha256:' + '0' * 64),
    lambda r, j, a: a['artifacts'][0]['workflow_run'].update(head_sha='0' * 40),
])
def test_foreign_incomplete_expired_or_rewritten_metadata_is_rejected(mutate):
    values = original_metadata()
    mutate(*values)
    with pytest.raises(acquire.AcquisitionError):
        acquire.validate_original_metadata(*values)


def test_metadata_mismatch_prevents_the_zip_get_and_all_model_work(monkeypatch, tmp_path):
    values = original_metadata()
    values[0]['head_sha'] = '0' * 40
    calls = []
    monkeypatch.setattr(acquire.development, 'preflight', lambda source: {'status': 'PASS_PRE_MODEL'})
    monkeypatch.setattr(acquire, 'monotonic', lambda: 0.)
    def metadata_only(url, destination, **kwargs):
        calls.append(url)
        assert len(calls) <= 3
        destination.write_bytes(json.dumps(values[len(calls) - 1]).encode())
        return {'status': 'VERIFIED'}
    monkeypatch.setattr(acquire, 'download_first', metadata_only)
    monkeypatch.setattr(acquire.candidate, 'verify_bundle', lambda *args: pytest.fail('model bundle after bad provenance'))
    report = acquire.acquire(tmp_path / 'bundle', tmp_path / 'evidence', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL' and report['error']['reason'] == 'original_run_identity_or_completion'
    assert len(calls) == 3 and report['resources'] == [] and report['model_calls'] == 0


def make_zip(extra=None):
    rows = [dict(path='preparation/resource/model_no_yes.onnx', local='model_no_yes.onnx'),
            dict(path='preparation/resource/tokenizer.json', local='tokenizer.json'),
            dict(path='preparation/metadata/official-README.md', local='official-README.md')]
    stream = BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
        for row in rows:
            body = ('inert-' + row['local']).encode()
            row.update(bytes=len(body), maximum_bytes=len(body), sha256=sha256(body).hexdigest())
            archive.writestr(row['path'], body)
        if extra is not None:
            if isinstance(extra, str):
                info = zipfile.ZipInfo()
                # Preserve the exact wire spelling on every host; ZipInfo's
                # constructor otherwise normalizes backslashes on Windows.
                info.filename = info.orig_filename = extra
                extra = info
            archive.writestr(extra, b'inert-extra')
    stream.seek(0)
    return stream, rows


def test_exact_selected_zip_members_are_streamed_and_metadata_stays_separate(tmp_path):
    stream, rows = make_zip()
    snapshots = []
    with zipfile.ZipFile(stream) as archive:
        selected, inventory = acquire.inspect_zip(archive, rows)
        assert len(selected) == len(inventory) == 3
        for row in rows:
            destination = tmp_path / row['local']
            record = acquire.extract_first(archive, selected[row['path']], row, destination,
                deadline=acquire.monotonic() + 10., checkpoint=lambda value: snapshots.append(copy.deepcopy(value)))
            assert record['status'] == 'VERIFIED'
            assert destination.stat().st_size == row['bytes']
            assert sha256(destination.read_bytes()).hexdigest() == row['sha256']
    assert len([row for row in snapshots if row['status'] == 'VERIFIED']) == 3


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'a\\b', 'a//b', 'a/./b', 'a/../b', 'C:drive', 'a\x00b'])
def test_unsafe_zip_paths_are_rejected_before_any_extraction(name):
    stream, rows = make_zip(name)
    with zipfile.ZipFile(stream) as archive:
        assert archive.infolist()[-1].orig_filename == name
        with pytest.raises(acquire.AcquisitionError):
            acquire.inspect_zip(archive, rows)


def test_zip_symlink_duplicate_missing_and_oversized_members_are_rejected():
    link = zipfile.ZipInfo('link')
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    stream, rows = make_zip(link)
    with zipfile.ZipFile(stream) as archive, pytest.raises(acquire.AcquisitionError, match='type'):
        acquire.inspect_zip(archive, rows)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', UserWarning)
        stream, rows = make_zip('preparation/resource/tokenizer.json')
    with zipfile.ZipFile(stream) as archive, pytest.raises(acquire.AcquisitionError, match='duplicate'):
        acquire.inspect_zip(archive, rows)
    stream, rows = make_zip()
    with zipfile.ZipFile(stream) as archive, pytest.raises(acquire.AcquisitionError, match='missing'):
        acquire.inspect_zip(archive, rows + [dict(path='missing', bytes=1)])
    with zipfile.ZipFile(stream) as archive:
        archive.infolist()[0].file_size = acquire.MAX_ZIP_UNCOMPRESSED + 1
        with pytest.raises(acquire.AcquisitionError, match='size'):
            acquire.inspect_zip(archive, rows)


def test_wrong_member_hash_keeps_its_original_partial_without_replacement(tmp_path):
    stream, rows = make_zip()
    records = []
    with zipfile.ZipFile(stream) as archive:
        selected, _ = acquire.inspect_zip(archive, rows)
        row = dict(rows[0], sha256='0' * 64)
        with pytest.raises(acquire.AcquisitionError, match='identity'):
            acquire.extract_first(archive, selected[row['path']], row, tmp_path / row['local'],
                deadline=acquire.monotonic() + 10., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert records[-1]['status'] == 'FAIL'
    assert (tmp_path / (row['local'] + '.partial')).read_bytes() == b'inert-model_no_yes.onnx'
    assert not (tmp_path / row['local']).exists()


def test_original_crc_failure_is_retained_before_member_publication(tmp_path):
    stream, rows = make_zip()
    raw = stream.getvalue().replace(b'inert-model_no_yes.onnx', b'Xnert-model_no_yes.onnx', 1)
    records = []
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        selected, _ = acquire.inspect_zip(archive, rows)
        row = rows[0]
        with pytest.raises(zipfile.BadZipFile):
            acquire.extract_first(archive, selected[row['path']], row, tmp_path / row['local'],
                deadline=acquire.monotonic() + 10., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert records[-1]['status'] == 'FAIL' and not (tmp_path / rows[0]['local']).exists()


def test_existing_resource_and_overlapping_evidence_roots_are_not_replaced(monkeypatch, tmp_path):
    monkeypatch.setattr(acquire.development, 'preflight', lambda source: {'status': 'PASS_PRE_MODEL'})
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: pytest.fail('transport after unsafe roots'))
    report = acquire.acquire(tmp_path / 'bundle', tmp_path / 'bundle' / 'evidence', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL' and report['error']['reason'] == 'bundle_and_evidence_must_be_disjoint'
    original = tmp_path / 'original'
    original.mkdir()
    (original / 'keep').write_bytes(b'original')
    report = acquire.acquire(original, tmp_path / 'evidence', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL'
    assert (original / 'keep').read_bytes() == b'original'


def test_deadline_before_first_body_keeps_failure_and_zero_model_calls(monkeypatch, tmp_path):
    clock = [0.]
    monkeypatch.setattr(acquire, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(acquire.development, 'preflight', lambda source: {'status': 'PASS_PRE_MODEL'})
    def fail_before_requests(*args, **kwargs):
        clock[0] = acquire.ACQUISITION_SECONDS
        raise TimeoutError('fixed deadline')
    monkeypatch.setattr(acquire, 'download_first', fail_before_requests)
    report = acquire.acquire(tmp_path / 'bundle', tmp_path / 'evidence', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL' and report['error']['reason'] == 'deadline_exceeded'
    assert report['elapsed_seconds'] == acquire.ACQUISITION_SECONDS and report['model_calls'] == 0


@pytest.mark.parametrize('late_publication', [False, True])
def test_complete_inert_artifact_path_verifies_all13_members_and_final_deadline(monkeypatch, tmp_path, late_publication):
    manifest = copy.deepcopy(acquire.registry.manifest())
    bodies = {}
    stream = BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
        for row in manifest['files'] + manifest['metadata_files']:
            body = ('inert-' + row['local']).encode()
            row.update(bytes=len(body), maximum_bytes=len(body), sha256=sha256(body).hexdigest())
            bodies[row['local']] = body
            archive.writestr(row['path'], body)
    zipped = stream.getvalue()
    artifact = manifest['preparation_provenance']['original_artifact']
    artifact.update(bytes=len(zipped), sha256=sha256(zipped).hexdigest())
    monkeypatch.setattr(acquire.registry, 'manifest', lambda: copy.deepcopy(manifest))
    monkeypatch.setattr(acquire.registry, 'manifest_identity', lambda: 'f' * 64)
    monkeypatch.setattr(acquire.registry, 'BUNDLE_BYTES', sum(row['bytes'] for row in manifest['files']))
    monkeypatch.setattr(acquire.development, 'preflight', lambda source: {'status': 'PASS_PRE_MODEL'})
    verified = []
    monkeypatch.setattr(acquire.candidate, 'verify_bundle', lambda directory: verified.append(directory))
    monkeypatch.setenv('GH_TOKEN', 't' * 40)
    values = original_metadata()
    responses = [json.dumps(value).encode() for value in values] + [zipped]
    calls, snapshots, clock = [], [], [0.]
    monkeypatch.setattr(acquire, 'monotonic', lambda: clock[0])
    class InertHTTP:
        def open(self, request, timeout):
            calls.append(request.full_url)
            assert len(calls) <= 4
            return Response(responses[len(calls) - 1], url=request.full_url)
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: InertHTTP())
    def checkpoint(value):
        snapshots.append(copy.deepcopy(value))
        if late_publication and value['status'] == 'VERIFIED_NO_MODEL_LOAD':
            clock[0] = acquire.ACQUISITION_SECONDS
    bundle, evidence = tmp_path / 'bundle', tmp_path / 'evidence'
    result = acquire.acquire(bundle, evidence, '0' * 40, checkpoint)
    assert len(calls) == 4 and verified == [bundle]
    assert len(result['resources']) == 2 and len(result['metadata']) == 11
    assert all(row['status'] == 'VERIFIED' for row in result['resources'] + result['metadata'])
    assert sorted(path.name for path in bundle.iterdir()) == ['model_no_yes.onnx', 'tokenizer.json']
    assert len(list((evidence / 'metadata').iterdir())) == 11
    assert (evidence / 'original-preparation.zip').read_bytes() == zipped
    assert result['model_calls'] == result['native_operator_calls'] == result['exports'] == result['publisher_requests'] == 0
    assert result['automatic_retry'] is False and result['permanent_distribution'] is False
    assert result['status'] == ('FAIL' if late_publication else 'VERIFIED_NO_MODEL_LOAD')
    if late_publication:
        assert snapshots[-1]['status'] == 'FAIL'
        assert result['error']['reason'] == 'receipt_publication_after_deadline'
