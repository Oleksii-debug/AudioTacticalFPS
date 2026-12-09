"""Stop propagation at typed backup inventories and native guard handoff."""
from contextlib import contextmanager, nullcontext
from hashlib import sha256
from threading import Event

from filelock import FileLock, Timeout
import pytest
from carr_library import library_backup as library
from carr_library.assistant import snapshots, state, templates, translation_state as translation


def files(root, namespace, jobs=0, *, cache=False, control=False, transient=False):
    folder = root / namespace
    folder.mkdir(parents=True)
    for number in range(jobs):
        identity = f'{number + 1:032x}'
        (folder / (identity + '.json')).write_bytes(b'{"synthetic":true}')
        if control:
            (folder / (identity + '.control.json')).write_bytes(b'{"command":"pause"}')
    if cache:
        (folder / 'languages-synthetic.json').write_bytes(b'{}')
    if transient:
        (folder / '.state.lock').touch()
    return folder


def hashes(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*.json') if p.is_file()}


def unlockable(folder, names):
    for name in names:
        with FileLock(str(folder / name), timeout=0):
            pass


# Every individual acquisition boundary is exercised, with the cache both
# absent and present. The job identities and native lock count are distinct.
@pytest.mark.parametrize('cache', [False, True])
@pytest.mark.parametrize('jobs, stop_at', [(n, i) for n in (1, 3, 10, 32)
                                           for i in range(1, n + 1)])
def test_translation_stop_after_job_lock(tmp_path, monkeypatch, cache, jobs, stop_at):
    folder = files(tmp_path, translation.DIRECTORY, jobs, cache=cache)
    before, stop, seen = hashes(tmp_path), Event(), []
    original = translation.snapshot_job_guard

    @contextmanager
    def acquire(directory, identity):
        with original(directory, identity):
            seen.append(identity)
            if len(seen) == stop_at:
                stop.set()
            yield

    monkeypatch.setattr(translation, 'snapshot_job_guard', acquire)
    with pytest.raises(InterruptedError):
        with translation.snapshot_guard(tmp_path, cancelled=stop.is_set):
            pytest.fail('cancelled guard handed over')
    assert len(seen) == stop_at
    unlockable(folder, ['.state.lock', *(i + '.lock' for i in seen)])
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('variant, stage', [(v, s) for v in ('absent', 'empty', 'job', 'cache', 'transient')
    for s in ('before', 'lookup', 'inventory') if (v, s) != ('absent', 'inventory')])
def test_translation_guard_boundaries(tmp_path, monkeypatch, variant, stage):
    if variant != 'absent':
        files(tmp_path, translation.DIRECTORY, int(variant == 'job'),
              cache=variant == 'cache', transient=variant == 'transient')
    stop, seen, before = Event(), [], hashes(tmp_path)
    lookup, inventory = translation.optional_present, translation.state_paths

    def observe(path):
        seen.append('lookup')
        value = lookup(path)
        if stage == 'lookup':
            stop.set()
        return value

    def scan(root, **kwargs):
        seen.append('inventory')
        value = inventory(root, **kwargs)
        if stage == 'inventory':
            stop.set()
        return value

    monkeypatch.setattr(translation, 'optional_present', observe)
    monkeypatch.setattr(translation, 'state_paths', scan)
    if stage == 'before':
        stop.set()
    with pytest.raises(InterruptedError):
        with translation.snapshot_guard(tmp_path, cancelled=stop.is_set):
            pytest.fail('cancelled guard handed over')
    if stage == 'before':
        assert not seen
    if stage == 'lookup':
        assert seen == ['lookup']
    folder = tmp_path / translation.DIRECTORY
    if folder.exists():
        unlockable(folder, ['.state.lock'])
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('namespace', ['assistant', 'templates'])
@pytest.mark.parametrize('variant, stage', [(v, s) for v in ('absent', 'empty', 'job', 'transient')
    for s in ('before', 'lookup', 'end') if (v, s) != ('absent', 'end')])
def test_inventory_stop_boundaries(tmp_path, monkeypatch, namespace, variant, stage):
    module = snapshots if namespace == 'assistant' else templates
    scan = snapshots.state_paths if namespace == 'assistant' else templates.template_paths
    directory = 'state/assistant' if namespace == 'assistant' else 'state/assistant/templates'
    if variant != 'absent':
        folder = files(tmp_path, directory, int(variant == 'job'))
        if variant == 'transient':
            (folder / ('.state.lock' if namespace == 'assistant' else '.workflow-templates.lock')).touch()
    stop, seen, before = Event(), [], hashes(tmp_path)
    lookup = module.optional_present

    def observe(path):
        seen.append(path)
        value = lookup(path)
        if stage == 'lookup':
            stop.set()
        return value

    monkeypatch.setattr(module, 'optional_present', observe)
    if stage == 'end' and variant == 'empty' and namespace == 'assistant':
        directory_check = module._directory
        def inspect_dir(path):
            directory_check(path)
            if path.name == 'assistant':
                stop.set()
        monkeypatch.setattr(module, '_directory', inspect_dir)
    if stage == 'end' and (variant != 'empty' or namespace == 'templates'):
        regular = module.regular
        def inspect(path, **kwargs):
            value = regular(path, **kwargs)
            if path.name.endswith(('.json', '.lock')) or (variant == 'empty' and path.name == 'templates'):
                stop.set()
            return value
        monkeypatch.setattr(module, 'regular', inspect)
    if stage == 'before':
        stop.set()
    with pytest.raises(InterruptedError):
        scan(tmp_path, cancelled=stop.is_set)
    if stage == 'before':
        assert not seen
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('writing', [False, True])
@pytest.mark.parametrize('jobs', [0, 1, 3])
@pytest.mark.parametrize('stage', ['before', 'lookup', 'native'])
def test_template_guard_stop(tmp_path, monkeypatch, writing, jobs, stage):
    folder = files(tmp_path, 'state/assistant/templates', jobs)
    before, stop, seen = hashes(tmp_path), Event(), []
    lookup, guard = templates.optional_present, templates._native_guard

    def observe(path):
        seen.append('lookup')
        result = lookup(path)
        if stage == 'lookup':
            stop.set()
        return result

    @contextmanager
    def acquire(path, **kwargs):
        with guard(path, **kwargs):
            seen.append('native')
            if stage == 'native':
                stop.set()
            yield

    monkeypatch.setattr(templates, 'optional_present', observe)
    monkeypatch.setattr(templates, '_native_guard', acquire)
    if stage == 'before':
        stop.set()
    with pytest.raises(InterruptedError):
        with templates.template_snapshot_guard(tmp_path, writing=writing, cancelled=stop.is_set):
            pytest.fail('cancelled template guard handed over')
    if stage == 'before':
        assert not seen
    if stage == 'lookup':
        assert seen == ['lookup']
    unlockable(folder, ['.workflow-templates.lock'])
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('kind, stage, expected', [
    ('job', 'inventory', []), ('job', 'read', ['read']),
    ('job', 'document', ['read', 'document']),
    ('job', 'sources', ['read', 'document', 'sources']),
    ('job', 'retained', ['read', 'document', 'sources', 'retained']),
    ('control', 'inventory', []), ('control', 'read', ['read']),
    ('control', 'document', ['read', 'document']),
    ('template', 'inventory', []), ('template', 'read', ['read']),
    ('template', 'decode', ['read', 'decode']),
    ('template', 'template', ['read', 'decode', 'template']),
])
@pytest.mark.parametrize('number', [1, 2, 8])
def test_assistant_validation_stop(tmp_path, monkeypatch, kind, stage, expected, number):
    from carr_library.assistant import transcription
    folder = files(tmp_path, 'state/assistant/templates' if kind == 'template' else 'state/assistant',
                   number, control=kind == 'control')
    paths = sorted(folder.glob('*.control.json' if kind == 'control' else '*.json'))
    before, stop, calls = hashes(tmp_path), Event(), []
    def mark(name, value=None):
        calls.append(name)
        if stage == name:
            stop.set()
        return value
    def inventory(root, **kwargs):
        if stage == 'inventory':
            stop.set()
        return tuple(paths)
    monkeypatch.setattr(snapshots, 'state_paths', inventory)
    monkeypatch.setattr(snapshots, 'read_bytes', lambda path, **k: mark('read', path.read_bytes()))
    monkeypatch.setattr(snapshots, 'validate_state_document', lambda *a: mark('document', {}))
    monkeypatch.setattr(snapshots, 'validate_sources', lambda *a: mark('sources'))
    monkeypatch.setattr(transcription, 'validate_retained', lambda *a, **k: mark('retained'))
    monkeypatch.setattr(snapshots, 'decode_state_json', lambda *a: mark('decode', {}))
    monkeypatch.setattr(snapshots, 'validate_saved_template', lambda *a: mark('template'))
    with pytest.raises(InterruptedError):
        snapshots.validate_state_tree(None, tmp_path, cancelled=stop.is_set)
    assert calls == expected
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('namespace', ['assistant', 'translation'])
@pytest.mark.parametrize('jobs', [0, 1, 3])
@pytest.mark.parametrize('phase', ['initial', 'recheck', 'verify'])
def test_complete_backup_propagates_stop(tmp_path, monkeypatch, namespace, jobs, phase):
    # Isolate unrelated producers. The target inventories, native guards,
    # complete-backup guard, and its final verification are production functions.
    folder = files(tmp_path, 'state/' + namespace, jobs)
    before, stop, seen = hashes(tmp_path), Event(), []
    name = '_assistant_files' if namespace == 'assistant' else '_translation_files'
    original = getattr(library, name)
    selected_call = {'initial': 1, 'recheck': 2, 'verify': 3}[phase]
    def inventory(root, *, cancelled=lambda: False):
        seen.append(cancelled)
        if len(seen) == selected_call:
            stop.set()
        return original(root, cancelled=cancelled)
    monkeypatch.setattr(library, name, inventory)
    for other in ('_projects', '_resource_policy_files', '_recording_files', '_media_files',
                  '_book_files', 'session_paths', '_transcription_files'):
        monkeypatch.setattr(library, other, lambda *a, **k: ())
    for other in ('_legacy_asr_guard', 'session_snapshot_guard', '_recording_guard', '_media_guard',
                  '_book_guard', '_resource_policy_guard', '_legacy_ui_guard', '_appearance_guard'):
        monkeypatch.setattr(library, other, lambda *a, **k: nullcontext())
    monkeypatch.setattr(library.voice_profile_backup, 'state_paths', lambda *a, **k: ())
    monkeypatch.setattr(library.voice_profile_backup, 'snapshot_guard', lambda *a, **k: nullcontext())
    with pytest.raises(InterruptedError):
        with library._locked_sidecars(tmp_path, cancelled=stop.is_set) as verify:
            assert phase == 'verify'
            verify()
            pytest.fail('cancelled backup accepted')
    assert len(seen) == selected_call
    assert all(callback() for callback in seen)
    unlockable(folder, ['.state.lock', *(p.stem + '.lock' for p in folder.glob('*.json'))])
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('jobs', [0, 1, 3, 32])
@pytest.mark.parametrize('cache', [False, True])
def test_translation_default_contract(tmp_path, jobs, cache):
    folder = files(tmp_path, translation.DIRECTORY, jobs, cache=cache)
    before = hashes(tmp_path)
    with translation.snapshot_guard(tmp_path):
        with pytest.raises(Timeout):
            with FileLock(str(folder / '.state.lock'), timeout=0):
                pass
    unlockable(folder, ['.state.lock', *(p.stem + '.lock' for p in folder.glob('*.json')
                                          if not p.name.startswith('languages-'))])
    assert hashes(tmp_path) == before
