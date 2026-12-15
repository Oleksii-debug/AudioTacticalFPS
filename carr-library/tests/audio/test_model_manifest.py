import hashlib
import json
import os
from pathlib import Path

import pytest

from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path, read_json, offline_environment


def manifest(tmp_path, **updates):
    asset = tmp_path / 'voice.onnx'
    asset.write_bytes(b'synthetic non-model test fixture')
    value = {'schema_version': 1, 'engine': 'piper', 'model_id': 'synthetic-fixture',
             'revision': 'a' * 40, 'license': 'synthetic-only', 'license_accepted': True,
             'files': {'voice.onnx': hashlib.sha256(asset.read_bytes()).hexdigest()}}
    value.update(updates)
    path = tmp_path / 'manifest.json'
    path.write_text(json.dumps(value), encoding='utf-8')
    return path


def test_exact_manifest_hashes_and_mutated_asset(tmp_path):
    model = LocalModelManifest.load(manifest(tmp_path))
    assert model.verify()['files'] == 1
    assert model.cache_identity()['revision'] == 'a' * 40
    (tmp_path / 'voice.onnx').write_bytes(b'modified')
    with pytest.raises(ModelManifestError, match='Checksum'):
        model.verify()


def test_reopen_manifest_and_model_with_preserved_modification_time(tmp_path):
    path = manifest(tmp_path)
    timestamp = 1_660_000_000_000_000_000
    for selected in (path, tmp_path / 'voice.onnx'):
        os.utime(selected, ns=(timestamp, timestamp))
    model = LocalModelManifest.load(path)
    assert model.verify()['files'] == 1


def test_moving_revision_and_wrong_engine_fail_closed(tmp_path):
    with pytest.raises(ModelManifestError, match='exact model revision'):
        LocalModelManifest.load(manifest(tmp_path, revision='main'))
    with pytest.raises(ModelManifestError, match='another engine'):
        LocalModelManifest.load(manifest(tmp_path), engine='musicgen')


@pytest.mark.parametrize('name', ['../outside.onnx', '/absolute.onnx', 'C:/model.onnx',
                                 'parent\\file.onnx', 'https://example.test/model', 'a/./b', 'a//b'])
def test_asset_paths_cannot_escape_manifest_root(tmp_path, name):
    with pytest.raises(ModelManifestError):
        LocalModelManifest.load(manifest(tmp_path, files={name: 'a' * 64}))


def test_manifest_duplicate_keys_and_nonfinite_values_rejected(tmp_path):
    path = tmp_path / 'manifest.json'
    path.write_text('{"schema_version":1,"schema_version":2}', encoding='utf-8')
    with pytest.raises(ModelManifestError, match='duplicate'):
        read_json(path)
    path.write_text('{"gain": NaN}', encoding='utf-8')
    with pytest.raises(ModelManifestError, match='Nonfinite'):
        read_json(path)


def test_manifest_changed_between_validation_and_use(tmp_path):
    path = manifest(tmp_path)
    model = LocalModelManifest.load(path)
    path.write_text(path.read_text() + ' ', encoding='utf-8')
    with pytest.raises(ModelManifestError, match='changed'):
        model.verify()


def test_license_and_execution_consent_not_inferred(tmp_path):
    model = LocalModelManifest.load(manifest(tmp_path, license_accepted=False))
    with pytest.raises(ModelManifestError, match='accept'):
        model.verify()
    model = LocalModelManifest.load(manifest(tmp_path, engine='musicgen', license='CC-BY-NC-4.0',
                                           personal_noncommercial=True))
    with pytest.raises(ModelManifestError, match='trusted MusicGen checkpoint'):
        model.verify()


def test_musicgen_requires_both_pinned_checkpoints_and_noncommercial_profile(tmp_path):
    model = LocalModelManifest.load(manifest(tmp_path, engine='musicgen', license='CC-BY-NC-4.0',
                                           trusted_weights=True, personal_noncommercial=False))
    with pytest.raises(ModelManifestError, match='personal noncommercial'):
        model.verify()
    model = LocalModelManifest.load(manifest(tmp_path, engine='musicgen', license='CC-BY-NC-4.0',
                                           trusted_weights=True, personal_noncommercial=True))
    with pytest.raises(ModelManifestError, match='Both MusicGen checkpoints'):
        model.verify()


def test_linked_asset_is_rejected(tmp_path):
    external = tmp_path / 'external'
    external.write_bytes(b'external')
    linked = tmp_path / 'linked'
    try:
        linked.symlink_to(external)
    except (OSError, NotImplementedError):
        pytest.skip('This filesystem cannot create a test symlink.')
    with pytest.raises(ModelManifestError, match='Linked paths'):
        local_path(linked)


def test_manifest_byte_budget_and_cancellation(tmp_path):
    model = LocalModelManifest.load(manifest(tmp_path))
    with pytest.raises(ModelManifestError, match='budget'):
        model.verify(max_asset_bytes=1)
    with pytest.raises(InterruptedError):
        digest_file(model.path, cancelled=lambda: True)


def test_boolean_schema_and_acceptance_strings_are_rejected(tmp_path):
    with pytest.raises(ModelManifestError, match='schema version'):
        LocalModelManifest.load(manifest(tmp_path, schema_version=True))
    with pytest.raises(ModelManifestError, match='booleans'):
        LocalModelManifest.load(manifest(tmp_path, license_accepted='yes'))


def test_complete_runtime_inventory_rejects_unlisted_python_file(tmp_path):
    model = LocalModelManifest.load(manifest(tmp_path))
    assert model.verify(require_complete=True)['files'] == 1
    (tmp_path/'unexpected_import.py').write_text('raise RuntimeError()', encoding='utf-8')
    with pytest.raises(ModelManifestError, match='missing from its reviewed manifest'):
        model.verify(require_complete=True)


def test_worker_environment_excludes_host_credentials(monkeypatch):
    for name in ('PROVIDER_API_KEY', 'HF_TOKEN', 'AWS_SECRET_ACCESS_KEY', 'HTTP_PROXY'):
        monkeypatch.setenv(name, 'synthetic-secret')
    environment = offline_environment()
    assert not any(name in environment for name in ('PROVIDER_API_KEY', 'HF_TOKEN', 'AWS_SECRET_ACCESS_KEY', 'HTTP_PROXY'))
    assert environment['HF_HUB_OFFLINE'] == '1'


def test_complete_torch_sized_runtime_inventory_and_mutation(tmp_path, record_property):
    """Real regular files and hashes, not weights or a model-inference claim."""
    import time

    started = time.perf_counter()
    empty_digest = hashlib.sha256(b'').hexdigest()
    names = ['state_dict.bin', 'compression_state_dict.bin']
    prefix = 'runtime/lib/python3.11/site-packages/synthetic_dependency_fixture/modules'
    names.extend(f'{prefix}/module_{number:05}.py' for number in range(10701))
    for name in names:
        asset = tmp_path / name
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.touch()
    raw = {'schema_version': 1, 'engine': 'musicgen',
           'model_id': 'synthetic-inventory-only-not-a-model',
           'revision': 'a' * 40, 'license': 'CC-BY-NC-4.0',
           'license_accepted': True, 'trusted_weights': True,
           'personal_noncommercial': True,
           'files': {name: empty_digest for name in names}}
    path = tmp_path / 'manifest.json'
    path.write_text(json.dumps(raw, separators=(',', ':')), encoding='utf-8')
    assert path.stat().st_size > 1024 * 1024
    model = LocalModelManifest.load(path, engine='musicgen')
    before_verify = time.perf_counter()
    report = model.verify(require_complete=True)
    verify_seconds = time.perf_counter() - before_verify
    assert report['files'] == 10703 and report['bytes'] == 0
    assert model.asset(names[-1]) == tmp_path / names[-1]
    with pytest.raises(ModelManifestError, match='relative paths'):
        model.asset('../outside.py')
    with pytest.raises(ModelManifestError, match='not in the verified manifest'):
        model.asset('runtime/unlisted.py')
    # The first sorted checkpoint is checked again rather than trusted from
    # the preceding inventory pass; no model loader executes these fixtures.
    (tmp_path / 'compression_state_dict.bin').write_bytes(b'mutated fixture')
    with pytest.raises(ModelManifestError, match='Checksum mismatch'):
        model.verify()
    record_property('synthetic_inventory_files', len(names))
    record_property('serialized_manifest_bytes', path.stat().st_size)
    record_property('verification_seconds', round(verify_seconds, 6))
    record_property('total_fixture_seconds', round(time.perf_counter() - started, 6))
    record_property('model_inference', 'NOT_RUN')


def test_model_inventory_file_count_remains_bounded(tmp_path):
    from carr_library.audio.model_manifest import MAX_MODEL_FILES
    files = {f'file_{number}.bin': 'a' * 64 for number in range(MAX_MODEL_FILES + 1)}
    with pytest.raises(ModelManifestError, match='List every required local asset'):
        LocalModelManifest.load(manifest(tmp_path, files=files))


def test_model_manifest_bytes_remain_bounded_before_json_parse(tmp_path):
    from carr_library.audio.model_manifest import MAX_MODEL_MANIFEST_BYTES
    path = tmp_path / 'oversized.json'
    with path.open('wb') as stream:
        stream.seek(MAX_MODEL_MANIFEST_BYTES)
        stream.write(b' ')
    with pytest.raises(ModelManifestError, match='bounded regular file'):
        LocalModelManifest.load(path)


def test_complete_inventory_directory_budget_remains_enforced(tmp_path, monkeypatch):
    import carr_library.audio.model_manifest as module
    model = LocalModelManifest.load(manifest(tmp_path))
    for index in range(5):
        (tmp_path / f'empty_{index}').mkdir()
    monkeypatch.setattr(module, 'MAX_MODEL_DIRECTORY_ENTRIES', 3)
    with pytest.raises(ModelManifestError, match='directory entry budget'):
        model.verify(require_complete=True)


def test_complete_inventory_can_be_cancelled_before_hashing_assets(tmp_path):
    model = LocalModelManifest.load(manifest(tmp_path))
    for index in range(5):
        (tmp_path / f'empty_{index}').mkdir()
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls == 4
    with pytest.raises(InterruptedError, match='verification cancelled'):
        model.verify(require_complete=True, cancelled=cancelled)
    assert calls == 4


@pytest.mark.parametrize('kind', ['symlink', 'reparse'])
def test_local_asset_rejects_linked_ancestor_before_descendant_lstat(tmp_path, monkeypatch, kind):
    """Contract probe: never reach a child through a rejected ancestor."""
    import stat
    from types import SimpleNamespace

    parent = tmp_path / 'linked-model-root'
    child = parent / 'weights.bin'
    original = Path.lstat
    inspected = []

    def inspect(path, *args, **kwargs):
        inspected.append(path)
        if path == child:
            pytest.fail('A descendant was inspected through an unreviewed ancestor.')
        if path == parent:
            return SimpleNamespace(
                st_mode=stat.S_IFLNK if kind == 'symlink' else stat.S_IFDIR,
                st_file_attributes=0 if kind == 'symlink' else 0x400,
            )
        return original(path, *args, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(Path, 'lstat', inspect)
        with pytest.raises(ModelManifestError, match='Linked paths|Reparse points'):
            local_path(child)
    assert parent in inspected
    assert child not in inspected


def test_local_asset_rejects_mapped_drive_before_filesystem_probe(tmp_path, monkeypatch):
    """Simulated Win32 drive-type result; does not mount or access a share."""
    from types import SimpleNamespace
    import carr_library.audio.model_manifest as module

    target = tmp_path / 'weights.bin'
    queried = []

    def drive_type(anchor):
        queried.append(anchor)
        return 4  # DRIVE_REMOTE, as used by the existing audio path guard.

    def forbid_lstat(*args, **kwargs):
        pytest.fail('A mapped network drive was probed before admission.')

    with monkeypatch.context() as scoped:
        scoped.setattr(module, 'sys', SimpleNamespace(platform='win32'))
        scoped.setattr(module, '_windows_drive_type', drive_type)
        scoped.setattr(Path, 'lstat', forbid_lstat)
        with pytest.raises(ModelManifestError, match='mapped network drive'):
            local_path(target)
    assert queried == [target.anchor]


@pytest.mark.parametrize('engine', ['fluidsynth', 'ace-step', 'musicgen'])
def test_music_publication_verification_excludes_bound_progress_observer(tmp_path, monkeypatch, engine):
    """Real file inventory, synthetic assets; no synthesis or native runtime."""
    from carr_library.audio.music import _verify_music_manifest_for_publication
    from carr_library.progress import ProgressHub, current_progress

    names = [f'{index:03d}.bin' for index in range(126)]
    names += ['compression_state_dict.bin', 'state_dict.bin']
    payload = b'synthetic fixture'
    for name in names:
        (tmp_path / name).write_bytes(payload)
    path = tmp_path / 'manifest.json'
    path.write_text(json.dumps({
        'schema_version': 1, 'engine': engine, 'model_id': 'synthetic-only',
        'revision': 'a' * 40,
        'license': 'CC-BY-NC-4.0' if engine == 'musicgen' else 'synthetic-only',
        'license_accepted': True, 'trusted_weights': True,
        'personal_noncommercial': True,
        'files': {name: hashlib.sha256(payload).hexdigest() for name in names},
    }), encoding='utf-8')
    model = LocalModelManifest.load(path, engine=engine)
    reporter = ProgressHub().start('Local audio')
    original_update = reporter.update
    events = []
    first = tmp_path / names[0]

    def observe(**values):
        events.append(values.get('phase'))
        if values.get('phase') == 'Checking local runtime file 128 of 128':
            # This asset was already hashed when the final progress update ran.
            first.write_bytes(b'changed after earlier hash')
        return original_update(**values)

    monkeypatch.setattr(reporter, 'update', observe)
    with reporter.bind():
        _verify_music_manifest_for_publication(model, lambda: False)
        assert current_progress() is reporter
        assert first.read_bytes() == payload
        assert events == []
        with pytest.raises(InterruptedError, match='verification cancelled'):
            _verify_music_manifest_for_publication(model, lambda: True)
        assert current_progress() is reporter
        # The quiet fence must not disable actual integrity verification.
        first.write_bytes(b'changed before verification')
        with pytest.raises(ModelManifestError, match='Checksum'):
            _verify_music_manifest_for_publication(model, lambda: False)
        assert current_progress() is reporter
        assert events == []
    assert current_progress() is None
