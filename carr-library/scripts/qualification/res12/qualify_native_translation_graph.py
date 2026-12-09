"""Opt-in Windows D15-B: actual Hy-MT3, public Piper and OCR in one restored graph.

No model substitution, cloud provider, private data, or application installation.
ASR remains synthetic; translation quality and physical/NVDA are not claimed.
The approved native translator is prepared separately, never inside the library.
"""
from pathlib import Path
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT), str(ROOT / 'scripts')]

FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
WEIGHTS = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
LOCK = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'
PROTOCOL = 'cb1f439798aca2527d5eda00fc557a879c746fda4b3605f3888864b1d85fd54c'
BRIDGE = 'aa147082177b65af131eef4402b506dff9d94612441b6191cf58fc636c660784'


def digest(raw):
    from hashlib import sha256
    return sha256(raw).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True) + '\n',
                    encoding='utf-8')


def bridge_worker(manifest, directory, challenge):
    spec = importlib.util.spec_from_file_location(
        'res12_native_translation_setup', ROOT / 'packaging/setup_local_translation.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)

    def ready(info):
        target = directory / 'ready.json'
        tmp = directory / 'ready.tmp'
        write_json(tmp, {**info, 'worker_pid': os.getpid(),
                         'worker_parent_pid': os.getppid(), 'challenge': challenge})
        os.replace(tmp, target)

    result = helper.run(manifest, cancelled=(directory / 'stop.txt').exists,
                        on_ready=ready, approved_manifest_sha256=digest(manifest.read_bytes()))
    assert result == {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False}
    write_json(directory / 'stopped.json', result)


if __name__ == '__main__':
    assert len(sys.argv) == 5 and sys.argv[1] == '--bridge-worker'
    bridge_worker(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    raise SystemExit(0)


import pytest
from scripts.qualification.res12.qualify_public_piper_graph import (
    test_public_piper_and_ocr_in_complete_library as _piper_ocr)
from tests.storage.test_backup_unified_audio import combined
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_state import HYMT_NEW_CONTEXT_SCHEMA
from carr_library.assistant.translation_structure import capture_library, source_text
from carr_library.providers import (BudgetLedger, DirectTransport, ProviderGateway,
                                    ProviderProfile, ProfileStore, HYMT_CONTEXT_MODEL)


@pytest.fixture(scope='session')
def native_bridge(tmp_path_factory):
    manifest = Path(os.environ['CARR_RES12_HYMT_MANIFEST']).resolve(strict=True)
    directory = tmp_path_factory.mktemp('owned-native-translation')
    challenge = secrets.token_hex(32)
    expected_manifest = digest(manifest.read_bytes())
    with (directory / 'bridge.log.txt').open('x', encoding='utf-8') as log:
        child = subprocess.Popen(
            [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
             '--bridge-worker', str(manifest), str(directory), challenge],
            stdout=log, stderr=subprocess.STDOUT)
        try:
            ready = directory / 'ready.json'
            deadline = time.monotonic() + 600
            while not ready.exists():
                assert child.poll() is None and time.monotonic() < deadline, 'Native bridge not ready'
                time.sleep(.2)
            info = json.loads(ready.read_text(encoding='utf-8'))
            assert type(info.get('worker_pid')) is int and info['worker_pid'] > 0
            assert info['bridge_pid'] == info['worker_pid']
            assert info['worker_pid'] == child.pid or info['worker_parent_pid'] == child.pid
            assert info['challenge'] == challenge and child.poll() is None
            assert info['family'] == FAMILY and info['model_sha256'] == WEIGHTS
            assert info['source_lock_sha256'] == LOCK and info['api_weight_attestation'] is False
            assert info['manifest_sha256'] == expected_manifest
            assert info['wire_revision'] == 'explicit-context/1'
            assert info['context_protocol_sha256'] == PROTOCOL
            assert info['context_bridge_sha256'] == BRIDGE
            endpoint = urlsplit(info['endpoint'])
            assert endpoint.scheme == 'http' and endpoint.hostname == '127.0.0.1'
            assert endpoint.port and not endpoint.username and not endpoint.password
            yield info
        finally:
            (directory / 'stop.txt').write_text('stop\n', encoding='utf-8')
            try:
                assert child.wait(timeout=90) == 0
                assert json.loads((directory / 'stopped.json').read_text(encoding='utf-8')) == {
                    'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False}
                assert digest(manifest.read_bytes()) == expected_manifest
                print('NATIVE_TRANSLATION_BRIDGE_STOP: PASS', flush=True)
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=30)


class NoVault:
    def get(self, *args):
        raise AssertionError('No credential lookup')
    def put(self, *args):
        raise AssertionError('No credential write')
    def delete(self, *args):
        raise AssertionError('No credential deletion')


class ObservedTransport(DirectTransport):
    def __init__(self, endpoint):
        self.endpoint, self.calls = endpoint, []

    def get(self, profile, route, headers, **kwargs):
        assert profile.endpoint == self.endpoint and route == '/languages' and not headers
        return super().get(profile, route, headers, **kwargs)

    def post(self, profile, route, payload, headers, **kwargs):
        assert profile.endpoint == self.endpoint and route == '/translate-context' and not headers
        request = json.loads(payload)
        assert set(request) == {'q', 'source', 'target', 'format', 'background'}
        assert request['format'] == 'text' and request['q'].strip()
        raw = super().post(profile, route, payload, headers, **kwargs)
        self.calls.append({'request_sha256': digest(payload), 'response_sha256': digest(raw)})
        return raw


class DeniedTransport:
    def __init__(self):
        self.calls = 0

    def _deny(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError('Restored export must not call any provider')

    get = post = _deny


def export_hashes(directory):
    files = {path.name: digest(path.read_bytes()) for path in directory.iterdir() if path.is_file()}
    assert {'original.txt', 'translated.txt', 'bilingual.txt', 'translation.narration.json',
            'translation-provenance.json'} <= set(files)
    marker = json.loads((directory / 'translation-provenance.json').read_text(encoding='utf-8'))
    assert marker['source_is_immutable'] is True and marker['quotation_authority'] is False
    assert marker['files'] == {key: value for key, value in files.items() if key != 'translation-provenance.json'}
    return files


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_native_translation_in_public_graph(combined, tmp_path, monkeypatch, route, native_bridge):
    app, _, page, *_ = combined
    workspace = page.location.workspace
    source, target, original = (
        ('en', 'uk', 'The archive holds two records. The courier did not remove the sealed box.')
        if route == 'direct' else
        ('uk', 'en', 'У бібліотеці збережено два звіти. Кур’єр не забирав запечатану коробку.'))
    background = 'Fictional archival report. Preserve negation and distinguish a record from a sealed box.'
    retained = app.add_text(workspace, 'Public translation fixture', original)
    document = capture_library(app, [{'workspace': workspace, 'edition': retained['edition'],
                                     'kind': 'document', 'first': 1, 'last': None}])
    value = source_text(document)
    assert value == original
    assert HYMT_CONTEXT_MODEL == FAMILY
    vault = NoVault()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile(id='d15b-hymt3', name='Reviewed local Hy-MT3',
        provider='libretranslate-local', endpoint=native_bridge['endpoint'], model=FAMILY,
        capabilities=('translation',), local=True))
    transport = ObservedTransport(profile.endpoint)
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
                              vault=vault, transport=transport)
    service = TranslationService(app.root, profiles=profiles, gateway=gateway)
    service.refresh_languages(profile, approval=language_approval(profile))
    preview = service.preview(profile, value, source, target, structure=document, background=background)
    assert preview['calls'] > 0 and not transport.calls
    approval = translation_approval(profile, value, source, target, 0,
                                    structure=document, background=background)
    identity = service.submit(profile, value, source, target, approval=approval,
        structure=document, background=background, title='Public archived translation',
        expected_language_catalog_sha256=preview['language_catalog_sha256'])
    assert not transport.calls
    assert service.resume(identity)['status'] == 'complete'
    assert len(transport.calls) == preview['calls'] == approval.max_calls
    job = service.jobs.load(identity)
    assert job['schema'] == HYMT_NEW_CONTEXT_SCHEMA and job['source_text'] == original
    assert job['structure'] == document and job['background'] == background
    assert all(row['estimate_micros'] == 0 and row['state'] == 'complete'
               for row in gateway.ledger.report(identity))
    before = tmp_path / 'real-translation-before'
    assert service.export(identity, before)['status'] == 'complete'
    hashes = export_hashes(before)
    assert (before / 'original.txt').read_bytes() == original.encode('utf-8')
    translated = (before / 'translated.txt').read_text(encoding='utf-8')
    assert translated.strip() and translated != original
    count = len(transport.calls)

    # Same library root, same direct/protected backup, same detached-original
    # restoration. The existing actual Piper/OCR harness is not weakened.
    _piper_ocr(combined, tmp_path, monkeypatch, route)
    assert not app.root.exists()
    assert len(transport.calls) == count

    restored = tmp_path / 'new-library'
    assert not (restored / 'api-connections.json').exists()
    no_transport = DeniedTransport()
    restored_gateway = ProviderGateway(BudgetLedger(restored / 'api-operations.sqlite'),
                                       vault=vault, transport=no_transport)
    restored_service = TranslationService(restored, gateway=restored_gateway,
                                          profiles=ProfileStore(restored / 'api-connections.json', vault))
    restored_job = restored_service.jobs.load(identity)
    for field in ('source_text', 'source_sha256', 'structure', 'background', 'receipts', 'status'):
        assert restored_job[field] == job[field]
    assert restored_service.resume(identity)['status'] == 'complete'
    after = tmp_path / 'real-translation-after'
    assert restored_service.export(identity, after)['status'] == 'complete'
    assert export_hashes(after) == hashes
    assert not no_transport.calls and not restored_gateway.ledger.report(identity)
    assert not (restored / 'api-connections.json').exists()
    print('NATIVE_TRANSLATION_COMPLETE_GRAPH: ' + json.dumps({
        'route': route, 'source': source, 'target': target,
        'actual_translation_calls': count, 'restored_translation_calls': no_transport.calls,
        'actual_translation_model': FAMILY, 'model_sha256': WEIGHTS,
        'runtime_manifest_sha256': native_bridge['manifest_sha256'],
        'source_sha256': digest(original.encode('utf-8')), 'export_sha256': hashes,
        'wire_receipts': transport.calls, 'asr_model': 'NOT_RUN',
        'human_translation_quality': 'NOT_RUN', 'human_listening': 'NOT_RUN',
        'native_nvda': 'NOT_RUN',
    }, ensure_ascii=False), flush=True)
