"""Permanent P8 source preparation with real tiny files and bounded transports.

Synthetic bytes exercise publication and refusal, not model quality. The real
compiled recipe is separately bound to the already frozen original model hashes.
"""
import base64
from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('p8_resource_setup', ROOT / 'packaging/prepare_p8_resource.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def row(raw, **extra):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), **extra)


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    original = b'abcDEFghiJKL'
    derived = b'abc--ghi'
    recipe = dict(source=row(original), output=row(derived), operations=[
        {'copy': {'offset': 0, 'bytes': 3}},
        {'literal_base64': base64.b64encode(b'--').decode()},
        {'copy': {'offset': 6, 'bytes': 3}}])
    operations = setup.validate_operations(recipe)
    payloads = {'source-model_quantized.onnx': original, 'tokenizer.json': b'tokenizer fixture',
                'official-README.md': b'original model-card fixture'}
    incoming = tmp_path / 'original'
    incoming.mkdir()
    for name, body in payloads.items():
        (incoming / name).write_bytes(body)
    source = row(original, local='source-model_quantized.onnx', url='https://huggingface.co/source')
    tokenizer = row(payloads['tokenizer.json'], local='tokenizer.json', url='https://huggingface.co/tokenizer')
    metadata = [row(payloads['official-README.md'], local='official-README.md', url='https://huggingface.co/card')]
    monkeypatch.setattr(setup, 'inputs', lambda: (recipe, setup.canonical(recipe), b'License fixture',
                                                 operations, source, tokenizer, metadata))
    monkeypatch.setattr(setup, 'RESERVE_BYTES', 1024)
    monkeypatch.setattr(setup, 'plan', lambda: {'required_free_bytes': 4096})
    return SimpleNamespace(source=incoming, target=tmp_path / 'new-bundle', payloads=payloads,
                           recipe=recipe, operations=operations, derived=derived)


def prepare(fixture, **kwargs):
    return setup.prepare(fixture.target, from_directory=fixture.source, accept_license=True, **kwargs)


def test_real_plan_is_inert_and_binds_the_original_resource(monkeypatch, tmp_path):
    monkeypatch.setattr(setup, 'download', lambda *args: pytest.fail('Plan opened network'))
    info = setup.plan()
    recipe, raw, license_raw, operations, source, tokenizer, metadata = setup.inputs()
    assert info['action'] == 'PLAN_ONLY'
    assert info['model_calls'] == 0 and info['production_activation'] is False
    assert info['quality_acceptance'] == 'NOT_ASSESSED'
    assert source['sha256'] == 'c9428382bb48bb31e01a6034647c86d6270761781735cafbf6d5cb4a396d0450'
    assert recipe['output']['sha256'] == '2f17ea187d0313917a5ddc94cc06d3e567e8ff31c98240679d2c36f5019af604'
    assert recipe['output']['bytes'] == 1064033018
    assert sha256(raw).hexdigest() == setup.RECIPE_SHA256
    assert sha256(license_raw).hexdigest() == setup.LICENSE_SHA256
    assert len(metadata) == 9 and all('-api.json' not in item['local'] for item in metadata)
    assert all('/resolve/' in item['url'] or '/raw/' in item['url'] for item in metadata)
    assert source['bytes'] == 1219344796 and tokenizer['bytes'] == 11422654
    assert len(operations) <= 64
    assert not list(tmp_path.iterdir())


def test_changed_recipe_is_rejected_before_download(monkeypatch, tmp_path):
    (tmp_path / setup.RECIPE).write_bytes(b'{}')
    monkeypatch.setattr(setup, 'SUPPORT', tmp_path)
    with pytest.raises(ValueError, match='recipe changed'):
        setup.plan()


def test_real_files_are_published_as_one_complete_exact_bundle(fixture):
    result = prepare(fixture)
    assert result['status'] == 'PREPARED' and result['model_calls'] == 0
    assert (fixture.target / 'resource/model_no_yes.onnx').read_bytes() == fixture.derived
    assert (fixture.target / 'resource/tokenizer.json').read_bytes() == fixture.payloads['tokenizer.json']
    manifest = json.loads((fixture.target / setup.MANIFEST).read_bytes())
    assert manifest == result['manifest']
    assert manifest['resource_directory'] == 'resource'
    assert manifest['production_activation'] is False and manifest['quality_acceptance'] == 'NOT_ASSESSED'
    assert set(p.relative_to(fixture.target).as_posix() for p in fixture.target.rglob('*') if p.is_file()) == set(manifest['files']) | {setup.MANIFEST}
    for name, wanted in manifest['files'].items():
        assert row((fixture.target / name).read_bytes()) == wanted
    assert {p.name: p.read_bytes() for p in fixture.source.iterdir()} == fixture.payloads
    assert not list(fixture.target.parent.glob('.p8-resource-*'))


@pytest.mark.parametrize('arguments', [{}, {'allow_download': True}, {'from_directory': 'somewhere'}])
def test_license_acceptance_is_required_before_any_source_read(fixture, monkeypatch, arguments):
    monkeypatch.setattr(setup, 'inputs', lambda: pytest.fail('Read before explicit acceptance'))
    with pytest.raises(ValueError, match='license'):
        setup.prepare(fixture.target, **arguments)
    assert not fixture.target.exists()


@pytest.mark.parametrize('arguments', [{}, {'allow_download': True, 'from_directory': 'somewhere'}])
def test_source_route_is_explicit_and_unambiguous(fixture, arguments):
    with pytest.raises(ValueError, match='either explicit'):
        setup.prepare(fixture.target, accept_license=True, **arguments)


def test_corrupt_omitted_source_bytes_still_fail_whole_source_identity(fixture):
    path = fixture.source / 'source-model_quantized.onnx'
    path.write_bytes(b'abcXEFghiJKL')
    with pytest.raises(ValueError, match='Publisher resource SHA256'):
        prepare(fixture)
    assert not fixture.target.exists() and not list(fixture.target.parent.glob('.p8-resource-*'))


@pytest.mark.parametrize('raw', [b'abcDEFghiJK', b'abcDEFghiJKL!'])
def test_wrong_sized_local_source_is_refused(fixture, raw):
    (fixture.source / 'source-model_quantized.onnx').write_bytes(raw)
    with pytest.raises(ValueError, match='size differs'):
        prepare(fixture)
    assert not fixture.target.exists()


def test_changed_literal_cannot_publish_different_graph(fixture):
    fixture.operations[1] = ('literal', b'XX')
    with pytest.raises(ValueError, match='original verified bytes'):
        prepare(fixture)
    assert not fixture.target.exists()


def test_source_replacement_is_detected_before_publication(fixture, monkeypatch):
    original = setup.stream_materialize
    def replace(incoming, outgoing, row, *args, **kwargs):
        result = original(incoming, outgoing, row, *args, **kwargs)
        if row.get('local') == 'source-model_quantized.onnx':
            path = fixture.source / row['local']
            path.unlink()
            path.write_bytes(fixture.payloads[row['local']])
        return result
    monkeypatch.setattr(setup, 'stream_materialize', replace)
    with pytest.raises(RuntimeError, match='changed'):
        prepare(fixture)
    assert not fixture.target.exists()


def test_existing_destination_is_never_replaced(fixture):
    fixture.target.mkdir()
    sentinel = fixture.target / 'keep.txt'
    sentinel.write_bytes(b'original')
    with pytest.raises(ValueError, match='already exists'):
        prepare(fixture)
    assert sentinel.read_bytes() == b'original'


def test_racing_destination_is_never_replaced(fixture, monkeypatch):
    publish = setup.publish_directory_no_replace
    def raced(stage, target):
        target.mkdir()
        (target / 'keep.txt').write_bytes(b'concurrent owner')
        publish(stage, target)
    monkeypatch.setattr(setup, 'publish_directory_no_replace', raced)
    with pytest.raises(FileExistsError):
        prepare(fixture)
    assert (fixture.target / 'keep.txt').read_bytes() == b'concurrent owner'
    assert not list(fixture.target.parent.glob('.p8-resource-*'))


def test_linked_source_is_refused(fixture):
    path = fixture.source / 'source-model_quantized.onnx'
    destination = path.with_suffix('.original')
    path.rename(destination)
    try:
        path.symlink_to(destination)
    except OSError:
        # A hard link is also refused, without requiring Windows developer mode.
        os.link(destination, path)
    with pytest.raises(ValueError, match='plain, unlinked'):
        prepare(fixture)
    assert not fixture.target.exists()


def test_cancel_before_preparation_has_no_source_or_directory_effect(fixture, monkeypatch):
    monkeypatch.setattr(setup, 'inputs', lambda: pytest.fail('Cancelled preparation read support'))
    with pytest.raises(InterruptedError):
        prepare(fixture, cancelled=lambda: True)
    assert not fixture.target.exists()


def test_cancel_after_source_stream_cleans_only_owned_stage(fixture, monkeypatch):
    original = setup.stream_materialize
    cancelled = [False]
    def stop_after(*args, **kwargs):
        result = original(*args, **kwargs)
        cancelled[0] = True
        return result
    monkeypatch.setattr(setup, 'stream_materialize', stop_after)
    with pytest.raises(InterruptedError):
        prepare(fixture, cancelled=lambda: cancelled[0])
    assert not fixture.target.exists() and not list(fixture.target.parent.glob('.p8-resource-*'))
    assert {p.name: p.read_bytes() for p in fixture.source.iterdir()} == fixture.payloads


def test_cancel_after_commit_reports_the_published_result(fixture, monkeypatch):
    publish = setup.publish_directory_no_replace
    cancelled = [False]
    def stop_after_commit(stage, target):
        publish(stage, target)
        cancelled[0] = True
    monkeypatch.setattr(setup, 'publish_directory_no_replace', stop_after_commit)
    assert prepare(fixture, cancelled=lambda: cancelled[0])['status'] == 'PREPARED'
    assert (fixture.target / setup.MANIFEST).is_file()


def fail_after_cleanup(monkeypatch):
    cleanup = setup.tempfile.TemporaryDirectory.cleanup
    def failed(owner):
        cleanup(owner)
        raise OSError('injected private stage cleanup failure')
    monkeypatch.setattr(setup.tempfile.TemporaryDirectory, 'cleanup', failed)


def test_cleanup_failure_after_commit_preserves_published_success(fixture, monkeypatch):
    fail_after_cleanup(monkeypatch)
    result = prepare(fixture)
    assert result['status'] == 'PREPARED'
    assert result['cleanup_warning']['error'] == 'OSError'
    assert 'published' in result['cleanup_warning']['message']
    assert (fixture.target / 'resource/model_no_yes.onnx').read_bytes() == fixture.derived
    assert json.loads((fixture.target / setup.MANIFEST).read_bytes()) == result['manifest']
    assert not list(fixture.target.parent.glob('.p8-resource-*'))


def test_cleanup_failure_before_commit_preserves_original_failure(fixture, monkeypatch):
    fail_after_cleanup(monkeypatch)
    (fixture.source / 'source-model_quantized.onnx').write_bytes(b'abcXEFghiJKL')
    with pytest.raises(ValueError, match='Publisher resource SHA256') as error:
        prepare(fixture)
    assert error.value.__notes__ == ['Private P8 staging cleanup also failed (OSError).']
    assert not fixture.target.exists()


def test_low_space_fails_before_staging_or_source_access(fixture, monkeypatch):
    monkeypatch.setattr(setup.shutil, 'disk_usage', lambda path: SimpleNamespace(free=0))
    with pytest.raises(ValueError, match='Insufficient space'):
        prepare(fixture)
    assert not fixture.target.exists() and not list(fixture.target.parent.glob('.p8-resource-*'))


def test_dropped_reserve_during_stream_does_not_publish(fixture, monkeypatch):
    calls = [0]
    def usage(path):
        calls[0] += 1
        return SimpleNamespace(free=8192 if calls[0] == 1 else 0)
    monkeypatch.setattr(setup.shutil, 'disk_usage', usage)
    with pytest.raises(ValueError, match='reserve exhausted'):
        prepare(fixture)
    assert not fixture.target.exists()


@pytest.mark.parametrize('operation', [
    {'copy': {'offset': -1, 'bytes': 3}}, {'copy': {'offset': True, 'bytes': 3}},
    {'copy': {'offset': 0, 'bytes': 0}}, {'copy': {'offset': 10, 'bytes': 3}},
    {'copy': {'offset': 0, 'bytes': True}}, {'literal_base64': '!!!!'},
    {'literal_base64': ''}, {'literal_base64': 'YQ==' + '\n'}, {'other': 'value'}])
def test_invalid_recipes_fail_before_resource_use(fixture, operation):
    recipe = dict(fixture.recipe, operations=[operation])
    with pytest.raises((ValueError, TypeError)):
        setup.validate_operations(recipe)


def test_overlapping_source_ranges_are_rejected(fixture):
    recipe = dict(fixture.recipe, operations=[{'copy': {'offset': 0, 'bytes': 3}},
                                            {'copy': {'offset': 1, 'bytes': 5}}])
    with pytest.raises(ValueError, match='bounded and ordered'):
        setup.validate_operations(recipe)


@pytest.mark.parametrize('url', ['http://huggingface.co/model', 'https://example.com/model',
    'https://huggingface.co.evil.example/model', 'https://user:token@huggingface.co/model',
    'https://huggingface.co:444/model', 'https://127.0.0.1/model',
    'https://huggingface.co/model#fragment', 'file:///model'])
def test_nonpublisher_or_credential_urls_are_refused(url):
    with pytest.raises(ValueError, match='HTTPS publisher'):
        setup.checked_url(url)


class Response(io.BytesIO):
    status = 200
    def __init__(self, raw, **headers):
        super().__init__(raw)
        self.headers = headers
    def geturl(self):
        return 'https://huggingface.co/exact-model'


def test_download_has_no_credentials_and_follows_only_bounded_public_redirects(monkeypatch):
    requests = []
    def open_request(request, timeout):
        requests.append(request)
        if len(requests) == 1:
            raise HTTPError(request.full_url, 302, 'redirect', {'Location': '/exact-model'}, io.BytesIO())
        return Response(b'abc', **{'Content-Length': '3'})
    monkeypatch.setattr(setup, 'build_opener', lambda *args: SimpleNamespace(open=open_request))
    with setup.download(row(b'abc', url='https://huggingface.co/initial'), lambda: False, setup.monotonic() + 10) as response:
        assert response.read() == b'abc'
    assert len(requests) == 2
    assert all('Authorization' not in request.headers and 'Cookie' not in request.headers for request in requests)


@pytest.mark.parametrize('headers', [{'Content-Length': '2'}, {'Content-Length': '-1'},
                                   {'Content-Encoding': 'gzip'}, {'Content-Length': '99999999999'}])
def test_wrong_download_headers_fail_before_body_read(monkeypatch, headers):
    response = Response(b'abc', **headers)
    monkeypatch.setattr(setup, 'build_opener', lambda *args: SimpleNamespace(open=lambda *a, **k: response))
    with pytest.raises(ValueError):
        with setup.download(row(b'abc', url='https://huggingface.co/model'), lambda: False, setup.monotonic() + 10):
            pytest.fail('Invalid response admitted')


def test_external_redirect_is_rejected_before_second_request(monkeypatch):
    requests = []
    def open_request(request, timeout):
        requests.append(request)
        raise HTTPError(request.full_url, 302, 'redirect', {'Location': 'https://example.com/secret'}, io.BytesIO())
    monkeypatch.setattr(setup, 'build_opener', lambda *args: SimpleNamespace(open=open_request))
    with pytest.raises(ValueError, match='HTTPS publisher'):
        with setup.download(row(b'abc', url='https://huggingface.co/model'), lambda: False, setup.monotonic() + 10):
            pytest.fail('Foreign redirect admitted')
    assert len(requests) == 1


@pytest.mark.parametrize('body', [b'abcDEFghiJK', b'abcDEFghiJKL!', b'abcXEFghiJKL'])
def test_untrusted_download_body_cannot_publish(fixture, monkeypatch, body):
    @contextmanager
    def fake_download(row, cancelled, deadline):
        yield io.BytesIO(body if row['local'] == 'source-model_quantized.onnx' else fixture.payloads[row['local']])
    monkeypatch.setattr(setup, 'download', fake_download)
    with pytest.raises(ValueError):
        setup.prepare(fixture.target, allow_download=True, accept_license=True)
    assert not fixture.target.exists() and not list(fixture.target.parent.glob('.p8-resource-*'))


@pytest.mark.parametrize('stop', ['deadline', 'cancel'])
def test_partial_download_receives_check_overall_deadline_and_cancellation(fixture, monkeypatch, stop):
    state = dict(time=0, reads=0, cancelled=False)
    monkeypatch.setattr(setup, 'monotonic', lambda: state['time'])
    class PartialResponse(io.BytesIO):
        def read1(self, maximum):
            state['reads'] += 1
            raw = super().read(1)
            if state['reads'] == 2:
                state['time'] = setup.MAX_SECONDS + 1 if stop == 'deadline' else 0
                state['cancelled'] = stop == 'cancel'
            return raw
        def read(self, maximum=-1):
            assert maximum == 1, 'A complete-size read hides intermediate receives.'
            return super().read(maximum)
    @contextmanager
    def incoming(row, cancelled, deadline):
        yield PartialResponse(fixture.payloads[row['local']])
    monkeypatch.setattr(setup, 'download', incoming)
    with pytest.raises(TimeoutError if stop == 'deadline' else InterruptedError):
        setup.prepare(fixture.target, allow_download=True, accept_license=True,
                      cancelled=lambda: state['cancelled'])
    assert state['reads'] == 2
    assert not fixture.target.exists() and not list(fixture.target.parent.glob('.p8-resource-*'))
