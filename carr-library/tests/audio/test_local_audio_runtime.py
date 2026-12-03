"""Real files and atomic preferences; public non-executable runtime fixtures."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from carr_library.audio import jobs, local_runtime, runtime


@pytest.fixture
def selected(tmp_path, monkeypatch):
    root = tmp_path / 'Prepared audio ü' / 'runtime'
    root.mkdir(parents=True)
    payloads = {'ffmpeg.exe': b'public synthetic executable identity',
                'ffprobe.exe': b'public synthetic companion identity',
                'LICENSE.txt': b'public original notice fixture'}
    members = {name: ('pinned/' + name, len(data), hashlib.sha256(data).hexdigest())
               for name, data in payloads.items()}
    monkeypatch.setattr(runtime, 'ARCHIVE_MEMBERS', members)
    for name, data in payloads.items():
        (root / name).write_bytes(data)
    manifest = {'schema': 1, 'archive_sha256': runtime.FFMPEG_ARCHIVE_SHA256,
                'source_commit': runtime.FFMPEG_SOURCE_COMMIT,
                'native_validation': {'status': 'NOT_RUN'},
                'files': {name: {'bytes': size, 'sha256': sha} for name, (_, size, sha) in members.items()}}
    (root / 'ffmpeg-runtime.json').write_text(json.dumps(manifest), encoding='utf-8')
    settings = tmp_path / 'preferences' / 'local-audio.json'
    monkeypatch.setattr(local_runtime, 'preference_file', lambda: settings)
    monkeypatch.delenv('CARR_FFMPEG', raising=False)
    monkeypatch.setattr(runtime.os, 'get_exec_path', lambda *a, **k: [])
    monkeypatch.setattr(runtime, 'bundled_ffmpeg', lambda: None)
    return root.resolve(), local_runtime.LocalRuntimeStore()


def activate(root, store):
    reviewed = store.inspect(root)
    return store.activate(reviewed, expected_sha256=store.snapshot().sha256)


def test_unconfigured_discovery_and_review_are_read_only(selected):
    root, store = selected
    assert runtime.resolve_ffmpeg() is None
    reviewed = store.inspect(root)
    assert reviewed.directory == str(root)
    assert not store.path.parent.exists()


def test_explicit_choice_survives_new_store_without_environment_or_library_state(selected):
    root, store = selected
    reviewed = activate(root, store)
    reopened = local_runtime.LocalRuntimeStore()
    assert reopened.snapshot().selection == reviewed
    assert runtime.resolve_ffmpeg() == root / 'ffmpeg.exe'
    value = json.loads(store.path.read_bytes())
    assert value == {'schema': 1, 'settings_directory': str(store.path.parent),
                     'selection': asdict(reviewed)}
    assert (root / 'ffmpeg-runtime.json').read_text().find('NOT_RUN') >= 0


def test_explicit_and_environment_choices_precede_even_invalid_saved_preferences(selected, tmp_path, monkeypatch):
    _, store = selected
    store.path.parent.mkdir()
    store.path.write_text('{invalid preferences', encoding='utf-8')
    chosen, environment = tmp_path / 'chosen.exe', tmp_path / 'environment.exe'
    chosen.write_bytes(b'Explicit choice is a separate unchanged contract.')
    environment.write_bytes(b'Environment selection is still authoritative.')
    monkeypatch.setenv('CARR_FFMPEG', str(environment))
    assert runtime.resolve_ffmpeg(chosen) == chosen.resolve()
    assert runtime.resolve_ffmpeg() == environment.resolve()
    monkeypatch.delenv('CARR_FFMPEG')
    with pytest.raises(ValueError, match='Local audio component'):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize('changed', ['ffmpeg.exe', 'ffprobe.exe', 'LICENSE.txt', 'manifest', 'unexpected', 'missing'])
def test_saved_runtime_changes_refuse_use_instead_of_falling_back(selected, monkeypatch, changed):
    root, store = selected
    activate(root, store)
    before = store.path.read_bytes()
    if changed == 'manifest':
        with (root / 'ffmpeg-runtime.json').open('ab') as stream:
            stream.write(b'\n')
    elif changed == 'unexpected':
        (root / 'new.exe').write_bytes(b'unreviewed')
    elif changed == 'missing':
        (root / 'ffprobe.exe').unlink()
    else:
        raw = (root / changed).read_bytes()
        (root / changed).write_bytes(b'X' + raw[1:])
    monkeypatch.setattr(runtime, 'bundled_ffmpeg', lambda: pytest.fail('A saved refusal must not discover a substitute.'))
    monkeypatch.setattr(runtime.os, 'get_exec_path', lambda *a, **k: pytest.fail('A saved refusal must not inspect PATH.'))
    with pytest.raises(ValueError, match='Local audio component'):
        runtime.resolve_ffmpeg()
    assert store.path.read_bytes() == before


def test_missing_runtime_can_be_explicitly_forgotten_without_deleting_its_files(selected):
    root, store = selected
    activate(root, store)
    moved = root.with_name('retained-runtime')
    root.rename(moved)
    with pytest.raises(ValueError, match='unavailable or changed'):
        store.resolve()
    store.forget(expected_sha256=store.snapshot().sha256)
    assert runtime.resolve_ffmpeg() is None
    assert (moved / 'ffmpeg.exe').is_file()


@pytest.mark.parametrize('data', [b'not JSON', b'{"schema":1,"schema":1}',
    b'{"schema":true,"settings_directory":"/old","selection":null}',
    b'{"schema":1,"settings_directory":"/old","selection":null}'])
def test_bounded_invalid_settings_need_explicit_repair_and_can_be_forgotten(selected, data):
    _, store = selected
    store.path.parent.mkdir()
    store.path.write_bytes(data)
    snapshot = store.snapshot()
    assert snapshot.error and snapshot.sha256 == hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError, match='needs review'):
        store.resolve()
    store.forget(expected_sha256=snapshot.sha256)
    assert store.snapshot().error is None and store.resolve() is None


def test_changed_review_cannot_overwrite_the_existing_choice(selected):
    root, store = selected
    activate(root, store)
    snapshot, reviewed = store.snapshot(), store.inspect(root)
    before = store.path.read_bytes()
    (root / 'ffprobe.exe').write_bytes(b'changed after the review')
    with pytest.raises(ValueError, match='integrity'):
        store.activate(reviewed, expected_sha256=snapshot.sha256)
    assert store.path.read_bytes() == before


def test_concurrent_new_choice_wins_over_stale_review_and_stale_forget(selected):
    root, store = selected
    first = store.inspect(root)
    stale = store.snapshot()
    other = root.with_name('second-runtime')
    shutil.copytree(root, other)
    activate(other, local_runtime.LocalRuntimeStore())
    before = store.path.read_bytes()
    with pytest.raises(ValueError, match='selection changed'):
        store.activate(first, expected_sha256=stale.sha256)
    with pytest.raises(ValueError, match='selection changed'):
        store.forget(expected_sha256=stale.sha256)
    assert store.path.read_bytes() == before
    assert runtime.resolve_ffmpeg() == other / 'ffmpeg.exe'


def test_cancel_after_settings_stage_is_written_preserves_prior_selection(selected, monkeypatch):
    root, store = selected
    activate(root, store)
    before, reviewed = store.path.read_bytes(), store.inspect(root)
    stopped = [False]
    original = jobs._admit_json_stage
    def cancel_after_stage(*args):
        result = original(*args)
        stopped[0] = True
        return result
    monkeypatch.setattr(jobs, '_admit_json_stage', cancel_after_stage)
    with pytest.raises(InterruptedError):
        store.activate(reviewed, expected_sha256=store.snapshot().sha256, cancelled=lambda: stopped[0])
    assert store.path.read_bytes() == before
    assert not list(store.path.parent.glob('.checkpoint-*'))


def test_retained_runtime_rejects_replaced_inventory_before_preference_commit(selected, monkeypatch):
    root, store = selected
    activate(root, store)
    before, reviewed = store.path.read_bytes(), store.inspect(root)
    original = jobs._admit_json_stage
    def add_foreign_after_stage(*args):
        result = original(*args)
        (root / 'unexpected.dll').write_bytes(b'new foreign inventory')
        return result
    monkeypatch.setattr(jobs, '_admit_json_stage', add_foreign_after_stage)
    with pytest.raises(ValueError, match='unexpected or missing'):
        store.activate(reviewed, expected_sha256=store.snapshot().sha256)
    assert store.path.read_bytes() == before
    assert (root / 'unexpected.dll').read_bytes() == b'new foreign inventory'


def test_preference_location_never_lives_in_the_portable_installation(tmp_path, monkeypatch):
    program = tmp_path / 'program'
    program.mkdir()
    monkeypatch.setenv('CARR_PROGRAM_DIR', str(program))
    with pytest.raises(ValueError, match='inside the program folder'):
        local_runtime.LocalRuntimeStore(program / 'state/local-audio.json')
    assert not (program / 'state').exists()


def test_runtime_and_preference_review_refuse_hardlink_aliases(selected, tmp_path):
    root, store = selected
    (tmp_path / 'alias').hardlink_to(root / 'ffmpeg.exe')
    with pytest.raises(ValueError, match='without links'):
        store.inspect(root)
    assert not store.path.exists()


def test_oversized_saved_selection_is_not_silently_discarded(selected):
    _, store = selected
    store.path.parent.mkdir()
    store.path.write_bytes(b'x' * (local_runtime.MAX_SETTINGS_BYTES + 1))
    with pytest.raises(ValueError, match='too large'):
        store.resolve()


def _independent_system_voice(monkeypatch, root):
    from carr_library.audio import engines
    def which(name):
        assert name == 'espeak-ng', 'A saved runtime must not fall through to a different FFmpeg on PATH.'
        return str(root / 'ffprobe.exe')
    monkeypatch.setattr(engines.shutil, 'which', which)
    return engines


def test_reader_registry_discovers_saved_flite_without_path_or_environment(selected, tmp_path, monkeypatch):
    root, store = selected
    activate(root, store)
    _independent_system_voice(monkeypatch, root)
    from carr_library.runtime_settings import configured_voice_registry
    library = tmp_path / 'not-created-library'
    registry = configured_voice_registry(library)
    assert registry.engines['flite'].binary == root / 'ffmpeg.exe'
    assert 'espeak-ng' in registry.engines and not library.exists()


def test_broken_saved_flite_remains_visible_without_disabling_system_voice(selected, monkeypatch):
    root, store = selected
    activate(root, store)
    engines = _independent_system_voice(monkeypatch, root)
    (root / 'ffmpeg.exe').write_bytes(b'changed after explicit selection')
    registry = engines.default_registry()
    assert 'flite' not in registry.engines and 'espeak-ng' in registry.engines
    notice = next(row for row in registry.notices if row['engine'] == 'flite')
    assert notice['available'] is False
    assert 'Local audio component' in notice['reason'] and 'review or forget' in notice['reason']


@pytest.mark.parametrize('environment', [False, True])
def test_registry_does_not_replace_an_invalid_explicit_audio_override(selected, monkeypatch, environment):
    root, store = selected
    activate(root, store)
    engines = _independent_system_voice(monkeypatch, root)
    invalid = root / 'missing-override.exe'
    if environment:
        monkeypatch.setenv('CARR_FFMPEG', str(invalid))
    with pytest.raises((OSError, ValueError)):
        engines.default_registry(ffmpeg=None if environment else invalid)
