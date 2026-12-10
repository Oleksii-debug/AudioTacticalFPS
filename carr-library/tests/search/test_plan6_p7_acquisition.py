"""Bounded first-response transport tests with in-memory HTTP; no network or weights."""
import copy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import acquire_p7_development as acquire


class Response(BytesIO):
    def __init__(self, body, *, status=200, headers=None, url='https://huggingface.co/exact'):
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


def test_original_single_response_is_hashed_and_published_without_retry(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch)
    destination = tmp_path / row['local']
    receipt = acquire.download_first(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert destination.read_bytes() == b'fixed inert publisher bytes'
    assert receipt['status'] == 'VERIFIED' and receipt['requests_started'] == 1
    assert len(opener.calls) == 1
    request, timeout = opener.calls[0]
    assert acquire.registry.REVISION in request.full_url
    assert request.headers.get('Authorization') is None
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
        acquire.download_first(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert len(opener.calls) == 1 and records[-1]['status'] == 'FAIL'
    assert destination.with_name(destination.name + '.partial').is_file()
    assert not destination.exists()


def test_wrong_digest_keeps_the_exact_original_partial_bytes(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch)
    row['sha256'] = '0' * 64
    destination = tmp_path / row['local']
    with pytest.raises(ValueError, match='byte identity'):
        acquire.download_first(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    raw = destination.with_name(destination.name + '.partial').read_bytes()
    assert raw == b'fixed inert publisher bytes'
    assert records[-1]['sha256'] == sha256(raw).hexdigest()
    assert records[-1]['bytes_received'] == len(raw)
    assert len(opener.calls) == 1


def test_oversized_response_is_stopped_after_one_extra_bound_check_byte(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch, body=b'123456789')
    row.update(bytes=4, maximum_bytes=4)
    destination = tmp_path / row['local']
    with pytest.raises(ValueError, match='exceeded'):
        acquire.download_first(row, destination, deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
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
        acquire.download_first(row, tmp_path / row['local'], deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert records[-1]['status'] == 'FAIL' and records[-1]['sha256'] == row['sha256']
    assert len(opener.calls) == 1


def test_existing_first_partial_is_never_reopened_or_replaced(monkeypatch, tmp_path):
    row, opener, records = setup(monkeypatch)
    partial = tmp_path / 'config.json.partial'
    partial.write_bytes(b'original first partial')
    with pytest.raises(FileExistsError):
        acquire.download_first(row, tmp_path / 'config.json', deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    assert partial.read_bytes() == b'original first partial'
    assert opener.calls == []


def test_http_error_retains_first_status_and_bounded_original_body_without_second_get(monkeypatch, tmp_path):
    row, _, records = setup(monkeypatch)
    body = b'original publisher rejection' * 400
    error = HTTPError('https://huggingface.co/public', 403, 'Forbidden', {}, BytesIO(body))
    opener = Opener(error)
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: opener)
    with pytest.raises(HTTPError):
        acquire.download_first(row, tmp_path / 'config.json', deadline=300., checkpoint=lambda value: records.append(copy.deepcopy(value)))
    receipt = records[-1]
    assert receipt['response_status'] == 403 and receipt['status'] == 'FAIL'
    assert receipt['http_error_body']['truncated'] is True
    assert (tmp_path / 'config.json.http-error').read_bytes() == body[:8192]
    assert receipt['http_error_body']['sha256'] == sha256(body[:8192]).hexdigest()
    assert len(opener.calls) == 1


@pytest.mark.parametrize('url', [
    'http://huggingface.co/a', 'https://huggingface.co:444/a',
    'https://huggingface.co.unapproved.invalid/a', 'https://user:secret@huggingface.co/a',
    'https://127.0.0.1/a', 'file:///tmp/a', 'https://huggingface.co/a#fragment',
])
def test_redirect_destinations_cannot_escape_the_fixed_https_publisher_set(url):
    with pytest.raises(ValueError):
        acquire.checked_url(url)


def test_redirect_count_is_bounded_and_signed_queries_are_not_stored_in_host_list():
    guard = acquire.PublisherRedirects()
    request = Request('https://huggingface.co/exact')
    for index in range(acquire.MAX_REDIRECTS):
        guard.redirect_request(request, None, 302, 'Found', {}, 'https://cas-bridge.xethub.hf.co/exact?signature=private')
    assert guard.hosts == ['cas-bridge.xethub.hf.co'] * acquire.MAX_REDIRECTS
    with pytest.raises(ValueError, match='redirect bound'):
        guard.redirect_request(request, None, 302, 'Found', {}, 'https://huggingface.co/exact')


def test_preflight_failure_prevents_all_resource_requests_and_keeps_zero_model_calls(monkeypatch, tmp_path):
    def reject(source):
        raise ValueError('source not published')
    monkeypatch.setattr(acquire.development, 'preflight', reject)
    monkeypatch.setattr(acquire, 'build_opener', lambda *args: pytest.fail('download before preflight'))
    report = acquire.acquire(tmp_path / 'new', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL' and report['resources'] == []
    assert report['error']['message'] == 'source not published'
    assert report['model_calls'] == 0 and report['automatic_retry'] is False
    assert not (tmp_path / 'new').exists()


def test_registry_is_sealed_to_publisher_metadata_and_returned_dicts_cannot_mutate_it():
    acquire.registry.assert_sealed()
    original = acquire.registry.manifest()
    assert len(original['files']) == 6
    assert sum(row['bytes'] for row in original['files']) == 357945603
    assert original['revision'] == '5807a06097ed1e68331fec2201751ccaf356d96b'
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
    report = acquire.acquire(tmp_path / 'new', '0' * 40, lambda value: None)
    assert report['status'] == 'FAIL' and report['resources'] == []
    assert report['error']['type'] == 'ValueError'
    assert 'Frozen P7 prerequisite bytes' in report['error']['message']
    assert report['model_calls'] == 0 and report['automatic_retry'] is False
    assert not (tmp_path / 'new').exists()
