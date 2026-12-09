"""The director must accept only the actual submitted operation's render."""
import hashlib
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import pytest

from carr_library.audio.models import digest

JOB = 'a' * 32
OTHER = 'c' * 32
KEY = 'b' * 64


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / 'scripts'))
    return importlib.import_module('res06_omnivoice_handoff')


@pytest.mark.parametrize('variant', ['exact', 'another-valid-job', 'foreign-operation',
    'missing-operation', 'wrong-operation', 'legacy-directory', 'wrong-run-directory',
    'extra-directory', 'short-key', 'uppercase-key', 'nonhex-key', 'wrong-render-container',
    'wrong-job-id', 'missing-job-id'])
def test_direct_job_binding(tmp_path, probe, variant):
    root = tmp_path.resolve() / 'approved'
    root.mkdir()
    plan = SimpleNamespace(input_kind='script', source_sha256='d' * 64,
                           to_dict=lambda: {'fixture': True})
    op = uuid5(NAMESPACE_URL, 'carr-assistant:' + JOB + ':0').hex
    other = uuid5(NAMESPACE_URL, 'carr-assistant:' + OTHER + ':0').hex
    key = {'short-key': 'b', 'uppercase-key': 'B' * 64, 'nonhex-key': 'z' * 64}.get(variant, KEY)
    folder = root / ('audio-' + (other if variant in ('another-valid-job', 'foreign-operation') else op)) / 'renders' / key
    if variant == 'legacy-directory':
        folder = root / 'legacy'
    elif variant == 'wrong-run-directory':
        folder = folder.parent / ('e' * 64)
    elif variant == 'extra-directory':
        folder = folder / 'nested'
    elif variant == 'wrong-render-container':
        folder = folder.parent.parent / 'other' / key
    folder.mkdir(parents=True)
    master = folder / 'master.mp3'
    master.write_bytes(b'fixture')
    files = [{'name': master.name, 'size': 7, 'sha256': hashlib.sha256(b'fixture').hexdigest()}]
    marker = {'status': 'complete', 'output_name': master.name, 'run_key': key,
        'source_sha256': plan.source_sha256, 'input_kind': plan.input_kind,
        'plan_sha256': digest(plan.to_dict()), 'duration_seconds': 1.0, 'files': files}
    (folder / 'complete.json').write_text(json.dumps(marker), encoding='utf-8')
    actual = {'output': str(master), 'run_key': key, 'source_sha256': plan.source_sha256,
        'input_kind': plan.input_kind, 'duration_seconds': 1.0,
        'operation_id': other if variant == 'another-valid-job' else op,
        'artifacts': [{'path': str(master), 'size': 7, 'sha256': files[0]['sha256']}]}
    if variant == 'missing-operation':
        del actual['operation_id']
    elif variant == 'wrong-operation':
        actual['operation_id'] = 'f' * 32
    job = {'wrong-job-id': 'not-a-job', 'missing-job-id': None}.get(variant, JOB)
    scope = SimpleNamespace(output_root=root)
    # Each altered receipt is coherent enough to fool the former metadata-only oracle.
    assert probe.verify_direct_receipt(actual, scope, plan) == {**marker, 'output': str(master)}
    if variant == 'exact':
        assert probe.verify_direct_job_receipt(actual, scope, plan, job) == {**marker, 'output': str(master)}
    else:
        with pytest.raises(ValueError, match='Direct job'):
            probe.verify_direct_job_receipt(actual, scope, plan, job)
