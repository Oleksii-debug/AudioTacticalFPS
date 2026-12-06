"""Admission of a published shared-renderer result, with synthetic local bytes.

No model, paid service, media inference, or application installation is used.
The fake renderer returns the actual shared renderer's public-result projection.
"""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.assistant import production
from carr_library.audio import jobs
from carr_library.audio.models import digest
from carr_library.audio.production import _public_result
from carr_library.operations import ResourceBroker


RUN_KEY = 'a' * 64
SOURCE = 'f' * 64
OPERATION = 'b' * 32
PLAN_DOCUMENT = {'fixture': 'reviewed typed plan', 'source_sha256': SOURCE}


@pytest.fixture
def harness(tmp_path, monkeypatch):
    private = tmp_path / 'private'
    private.mkdir()
    original = private / 'original.txt'
    original.write_bytes(b'original must remain unchanged')
    output = tmp_path / 'output'
    output.mkdir()
    state = SimpleNamespace(variant='normal', calls=0, stop=False, fired=False,
                            marker_reads=0, marker_stats=0, armed=False)
    monkeypatch.setattr(production, 'resolve_ffmpeg', lambda _: tmp_path / 'ffmpeg')
    monkeypatch.setattr(ResourceBroker, 'for_app', lambda *args, **kwargs: object())

    def renderer(plan, project, *, on_status, **options):
        state.calls += 1
        directory = project / 'renders' / ('c' * 64 if state.variant == 'directory' else RUN_KEY)
        directory.mkdir(parents=True, exist_ok=True)
        master = directory / ('alternate.wav' if state.variant == 'output-name' else 'master.wav')
        master.write_bytes(b'synthetic PCM payload')
        timeline = directory / 'timeline.json'
        timeline.write_bytes(b'{}')
        state.marker = directory / 'complete.json'
        published = {
            'schema_version': 1, 'status': 'complete', 'run_key': RUN_KEY,
            'output_name': master.name, 'stem_names': [], 'duration_seconds': 1.0,
            'source_sha256': SOURCE, 'input_kind': 'script', 'plan_sha256': digest(plan.to_dict()),
            'files': [{'name': p.name, 'size': p.stat().st_size,
                       'sha256': sha256(p.read_bytes()).hexdigest()} for p in (master, timeline)],
        }
        # Change both the persisted marker and the returned projection. Merely
        # comparing them cannot establish that they belong to the approved plan.
        if state.variant == 'wrong-plan-both':
            published['plan_sha256'] = 'e' * 64
        elif state.variant == 'missing-plan-both':
            published.pop('plan_sha256')
        elif state.variant == 'wrong-source-both':
            published['source_sha256'] = 'e' * 64
        elif state.variant == 'wrong-kind-both':
            published['input_kind'] = 'narration'
        elif state.variant == 'legacy-provenance':
            published.pop('source_sha256')
            published.pop('input_kind')
        elif state.variant == 'wrong-schema-both':
            published['schema_version'] = 2
        elif state.variant == 'boolean-schema-both':
            published['schema_version'] = True
        jobs.atomic_json(state.marker, published)
        result = _public_result(published, directory)
        state.published = published
        state.master, state.timeline = master, timeline
        if state.variant == 'manifest-path':
            result['manifest'] = str(directory / 'unrelated.json')
        if state.variant == 'missing-run-key':
            result.pop('run_key')
        on_status('Synthetic renderer finished.')
        return result

    # Select the actual default-renderer branch of LocalProduction. Only its
    # renderer call is replaced; the adapter and file helpers are real.
    monkeypatch.setattr(production, 'render_project', renderer)
    adapter = production.LocalProduction(private, registry=object())
    monkeypatch.setattr(adapter, 'plan', lambda *args, **kwargs: SimpleNamespace(
        synthesis_roles=(), source_sha256=SOURCE, input_kind='script',
        output_format='wav', scenes=(), to_dict=lambda: PLAN_DOCUMENT))

    def progress(_message):
        if state.variant == 'delete':
            state.marker.unlink()
        elif state.variant == 'malformed':
            state.marker.write_text('{', encoding='utf-8')
        elif state.variant == 'duplicate':
            state.marker.write_text('{"status":"failed",' +
                json.dumps(state.published)[1:], encoding='utf-8')
        elif state.variant in ('status', 'duration', 'typed-plan', 'files', 'boolean-duration'):
            changed = dict(state.published)
            key, value = {
                'status': ('status', 'failed'),
                'duration': ('duration_seconds', 2.0),
                'typed-plan': ('plan_sha256', 'e' * 64),
                'files': ('files', []),
                'boolean-duration': ('duration_seconds', True),
            }[state.variant]
            changed[key] = value
            jobs.atomic_json(state.marker, changed)
        elif state.variant == 'cancel':
            state.stop = True

    def cancelled():
        if state.armed and not state.fired:
            state.fired = True
            jobs.atomic_json(state.marker, {**state.published, 'status': 'failed'})
        return state.stop

    state.run = lambda: adapter({'operation_id': OPERATION,
        '_artifact_budget_bytes': 1024 ** 2}, output, cancelled, progress)
    state.adapter = adapter
    yield state
    assert original.read_bytes() == b'original must remain unchanged'


@pytest.mark.parametrize('variant', [
    'delete', 'malformed', 'duplicate', 'status', 'duration', 'typed-plan',
    'files', 'boolean-duration', 'directory', 'output-name', 'manifest-path',
    'missing-run-key',
])
def test_default_renderer_cannot_accept_changed_or_misbound_marker(harness, variant):
    harness.variant = variant
    with pytest.raises((ValueError, RuntimeError, OSError)):
        harness.run()
    assert harness.calls == 1
    assert harness.master.read_bytes() == b'synthetic PCM payload'
    assert harness.timeline.read_bytes() == b'{}'


def test_stable_marker_keeps_existing_payload_inventory_and_can_reopen(harness):
    first = harness.run()
    second = harness.run()
    assert first == second and harness.calls == 2
    assert first['output'] == str(harness.master)
    assert first['artifacts'] == [str(harness.master), str(harness.timeline)]
    assert [row['path'] for row in first['_renderer_receipts']] == first['artifacts']
    assert jobs.read_json(harness.marker) == harness.published


def test_marker_is_checked_again_after_last_nonstopping_probe(harness, monkeypatch):
    real = production.regular_file

    def observe(path):
        info = real(path)
        if Path(path).name == 'complete.json':
            harness.marker_stats += 1
            if harness.marker_stats == 2:
                # The first explicit stat is before the marker read, the
                # second is in the first final sweep. Arm the next callback.
                harness.armed = True
        return info

    monkeypatch.setattr(production, 'regular_file', observe)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        harness.run()
    assert harness.fired and harness.calls == 1


def test_stop_after_publication_still_wins(harness):
    harness.variant = 'cancel'
    with pytest.raises(jobs.RenderCancelled):
        harness.run()
    assert harness.calls == 1 and harness.marker.is_file()


@pytest.mark.parametrize('variant', [
    'wrong-plan-both', 'missing-plan-both', 'wrong-source-both',
    'wrong-kind-both', 'wrong-schema-both', 'boolean-schema-both',
])
def test_self_consistent_marker_must_still_belong_to_reviewed_plan(harness, variant):
    harness.variant = variant
    with pytest.raises(ValueError, match='completion marker does not match'):
        harness.run()
    assert harness.calls == 1
    assert jobs.read_json(harness.marker) == harness.published
    assert harness.master.read_bytes() == b'synthetic PCM payload'


def test_legacy_marker_with_upgraded_plan_hash_keeps_source_identity(harness):
    harness.variant = 'legacy-provenance'
    result = harness.run()
    assert result['source_sha256'] == SOURCE
    assert result['input_kind'] == 'script'
    assert harness.published['plan_sha256'] == digest(PLAN_DOCUMENT)
    assert 'source_sha256' not in harness.published
    assert 'input_kind' not in harness.published
