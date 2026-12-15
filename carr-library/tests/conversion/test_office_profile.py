"""Private profile ownership and independent resource bounds."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import time

import pytest

from carr_library.conversion import ConversionService, office, office_profile
from carr_library.conversion import service as service_module
from carr_library.conversion.models import ConversionError


@pytest.fixture
def roots(tmp_path, monkeypatch):
    root = tmp_path / 'temp'
    root.mkdir()
    stage = tmp_path / ('Ч' * 100) / 'stage'
    stage.mkdir(parents=True)
    root, stage = root.resolve(), stage.resolve()
    monkeypatch.setattr(office_profile, 'short_profile_root', lambda: root)
    return root, stage


def test_separate_profile_admission_and_cleanup(roots):
    root, stage = roots
    with office_profile.separate_profile(root, stage) as receipt:
        path, identity = office_profile.admit_profile(receipt, stage)
        assert path.parent == root and path != stage
        assert path.stat().st_ino == identity[1]
        assert len(path.as_uri()) < len((stage / 'libreoffice-profile').as_uri())
        (path / 'owned').write_bytes(b'test')
    assert not path.exists()
    assert stage.is_dir()


def test_none_root_preserves_original_stage(roots):
    _, stage = roots
    with office_profile.separate_profile(None, stage) as receipt:
        assert receipt is None


def test_no_relocation_when_temp_is_not_shorter(roots):
    root, _ = roots
    # The approved root is inside the stage: never scan the same bytes twice.
    with office_profile.separate_profile(root, root.parent) as receipt:
        assert receipt is None



@pytest.mark.parametrize('bad', [
    None, {}, {'path': 'relative', 'identity': [1, 2]},
    {'path': 'relative', 'identity': [True, 2]},
    {'path': 'relative', 'identity': [1, 2, 3]},
])
def test_invalid_profile_receipts_fail_closed(roots, bad):
    _, stage = roots
    with pytest.raises(ConversionError):
        office_profile.admit_profile(bad, stage)


def test_wrong_profile_identity_and_nonempty_are_rejected(roots):
    root, stage = roots
    with office_profile.separate_profile(root, stage) as receipt:
        path = Path(receipt['path'])
        invalid = dict(receipt, identity=[receipt['identity'][0], receipt['identity'][1] + 1])
        with pytest.raises(ConversionError, match='identity'):
            office_profile.admit_profile(invalid, stage)
        (path / 'foreign').write_bytes(b'x')
        with pytest.raises(ConversionError, match='not empty'):
            office_profile.admit_profile(receipt, stage)


def test_replaced_profile_is_not_deleted(roots):
    root, stage = roots
    with pytest.raises(ConversionError, match='identity'):
        with office_profile.separate_profile(root, stage) as receipt:
            path = Path(receipt['path'])
            moved = path.with_name(path.name + '-moved')
            path.rename(moved)
            path.mkdir()
            (path / 'foreign').write_bytes(b'preserve')
    assert (path / 'foreign').read_bytes() == b'preserve'
    assert moved.is_dir()


def test_cleanup_after_failure(roots):
    root, stage = roots
    with pytest.raises(InterruptedError):
        with office_profile.separate_profile(root, stage) as receipt:
            path = Path(receipt['path'])
            (path / 'owned').write_bytes(b'x')
            raise InterruptedError('synthetic cancellation')
    assert not path.exists()


def test_external_profile_is_included_in_total_byte_budget(roots):
    root, stage = roots
    (stage / 'snapshot').write_bytes(b'x' * 60)
    with office_profile.separate_profile(root, stage) as receipt:
        path, identity = office_profile.admit_profile(receipt, stage)
        (path / 'cache').write_bytes(b'x' * 41)
        with pytest.raises(ConversionError, match='byte budget'):
            office._native_usage(stage, 100, time.monotonic() + 10, (path, identity))
        office._native_usage(stage, 101, time.monotonic() + 10, (path, identity))


def test_external_profile_is_included_in_total_entry_budget(roots, monkeypatch):
    root, stage = roots
    monkeypatch.setattr(office, 'MAX_STAGE_ENTRIES', 3)
    (stage / 'source').write_bytes(b'x')
    with office_profile.separate_profile(root, stage) as receipt:
        path, identity = office_profile.admit_profile(receipt, stage)
        (path / 'one').write_bytes(b'x')
        office._native_usage(stage, 100, time.monotonic() + 10, (path, identity))
        (path / 'two').write_bytes(b'x')
        with pytest.raises(ConversionError, match='entry budget'):
            office._native_usage(stage, 100, time.monotonic() + 10, (path, identity))


@pytest.mark.parametrize('platform,version,supported', [
    ('nt', (3, 11, 9), False),
    ('nt', (3, 11, 10), True),
    ('nt', (3, 11, 18), True),
    ('nt', (3, 12, 3), False),
    ('nt', (3, 12, 4), True),
    ('nt', (3, 13, 0), True),
    ('posix', (3, 11, 18), False),
])
def test_short_profile_requires_the_actual_private_mkdir_capability(
        tmp_path, monkeypatch, platform, version, supported):
    # Replace only this module's capability inputs; retain real path guards.
    root = tmp_path.resolve()
    monkeypatch.setattr(office_profile, 'os', SimpleNamespace(name=platform))
    monkeypatch.setattr(office_profile, 'sys', SimpleNamespace(version_info=version))
    monkeypatch.setattr(office_profile.tempfile, 'gettempdir', lambda: str(root))
    assert office_profile.short_profile_root() == (root if supported else None)


@pytest.mark.parametrize('primary_type', [InterruptedError, ConversionError,
                                           KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize('cleanup_kind', ['replacement', 'rmtree'])
def test_profile_cleanup_preserves_primary_and_retry(
        roots, monkeypatch, primary_type, cleanup_kind):
    root, stage = roots
    original = stage / 'оригінал.txt'
    original.write_bytes(b'unchanged source')
    primary = primary_type('primary conversion outcome')
    cleanup = OSError('secondary cleanup failure')
    real_rmtree = office_profile.shutil.rmtree

    with monkeypatch.context() as scoped:
        with pytest.raises(primary_type) as captured:
            with office_profile.separate_profile(root, stage) as receipt:
                path = Path(receipt['path'])
                (path / 'owned').write_bytes(b'owned')
                if cleanup_kind == 'replacement':
                    moved = path.with_name(path.name + '-moved')
                    path.rename(moved)
                    path.mkdir()
                    (path / 'foreign').write_bytes(b'preserve')
                else:
                    def fail_owned(value, *args, **kwargs):
                        if Path(value) == path:
                            raise cleanup
                        return real_rmtree(value, *args, **kwargs)
                    scoped.setattr(office_profile.shutil, 'rmtree', fail_owned)
                raise primary
    assert captured.value is primary
    assert any('profile cleanup also failed' in note for note in primary.__notes__)
    assert original.read_bytes() == b'unchanged source'
    if cleanup_kind == 'replacement':
        assert (path / 'foreign').read_bytes() == b'preserve'
        assert (moved / 'owned').read_bytes() == b'owned'
    else:
        assert (path / 'owned').read_bytes() == b'owned'

    # A failed cleanup is not an acknowledged result. A new operation must
    # still be able to create, admit and remove its own independent profile.
    with office_profile.separate_profile(root, stage) as retry:
        retry_path, _ = office_profile.admit_profile(retry, stage)
        assert retry_path != path
    assert not retry_path.exists()
    assert original.read_bytes() == b'unchanged source'


def test_profile_cleanup_failure_without_primary_is_not_success(roots, monkeypatch):
    root, stage = roots
    failure = OSError('standalone cleanup failure')
    real_rmtree = office_profile.shutil.rmtree

    with monkeypatch.context() as scoped:
        with pytest.raises(OSError) as captured:
            with office_profile.separate_profile(root, stage) as receipt:
                path = Path(receipt['path'])
                (path / 'owned').write_bytes(b'owned')

                def fail_owned(value, *args, **kwargs):
                    if Path(value) == path:
                        raise failure
                    return real_rmtree(value, *args, **kwargs)
                scoped.setattr(office_profile.shutil, 'rmtree', fail_owned)
    assert captured.value is failure
    assert (path / 'owned').read_bytes() == b'owned'
    with office_profile.separate_profile(root, stage) as retry:
        retry_path, _ = office_profile.admit_profile(retry, stage)
    assert not retry_path.exists()


def test_initial_profile_admission_failure_survives_cleanup(roots, monkeypatch):
    root, stage = roots
    primary = InterruptedError('initial profile admission stopped')
    real_check = office_profile.check_profile
    observed = {}

    def replace_on_first_check(path, identity):
        if not observed:
            moved = path.with_name(path.name + '-moved')
            path.rename(moved)
            path.mkdir()
            (path / 'foreign').write_bytes(b'preserve')
            observed.update(path=path, moved=moved)
            raise primary
        return real_check(path, identity)

    with monkeypatch.context() as scoped:
        scoped.setattr(office_profile, 'check_profile', replace_on_first_check)
        with pytest.raises(InterruptedError) as captured:
            with office_profile.separate_profile(root, stage):
                pytest.fail('The profile was never admitted.')
    assert captured.value is primary
    assert any('profile cleanup also failed' in note for note in primary.__notes__)
    assert (observed['path'] / 'foreign').read_bytes() == b'preserve'
    assert observed['moved'].is_dir()
    with office_profile.separate_profile(root, stage) as retry:
        retry_path, _ = office_profile.admit_profile(retry, stage)
    assert not retry_path.exists()


@pytest.mark.parametrize('primary_type', [
    InterruptedError, ConversionError, KeyboardInterrupt, SystemExit, GeneratorExit,
])
@pytest.mark.parametrize('cleanup_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_profile_cleanup_process_control_precedence_and_retry(
        roots, monkeypatch, primary_type, cleanup_type):
    root, stage = roots
    original = stage / 'оригінал.txt'
    original.write_bytes(b'unchanged source')
    primary = primary_type('primary conversion outcome')
    cleanup = cleanup_type('secondary cleanup signal')
    real_rmtree = office_profile.shutil.rmtree
    path = None

    with monkeypatch.context() as scoped:
        with pytest.raises(type(primary) if isinstance(
                primary, (KeyboardInterrupt, SystemExit, GeneratorExit))
                else cleanup_type) as captured:
            with office_profile.separate_profile(root, stage) as receipt:
                path = Path(receipt['path'])
                (path / 'owned').write_bytes(b'owned')

                def fail_owned(value, *args, **kwargs):
                    if Path(value) == path:
                        raise cleanup
                    return real_rmtree(value, *args, **kwargs)

                scoped.setattr(office_profile.shutil, 'rmtree', fail_owned)
                raise primary

    expected = primary if isinstance(
        primary, (KeyboardInterrupt, SystemExit, GeneratorExit)) else cleanup
    assert captured.value is expected
    if expected is primary:
        assert any('profile cleanup also failed' in note
                   for note in primary.__notes__)
    else:
        assert any('profile operation also failed' in note
                   for note in cleanup.__notes__)
    assert (path / 'owned').read_bytes() == b'owned'
    assert original.read_bytes() == b'unchanged source'

    # A failed cleanup remains visible, but a new operation can still own
    # and clean a different profile without touching the original document.
    with office_profile.separate_profile(root, stage) as retry:
        retry_path, _ = office_profile.admit_profile(retry, stage)
        assert retry_path != path
    assert not retry_path.exists()
    assert original.read_bytes() == b'unchanged source'



def test_conversion_service_keeps_legacy_source_after_profile_process_control_cleanup(
        roots, monkeypatch):
    root, stage = roots
    source = stage / 'Старий-документ.doc'
    original = bytes.fromhex('d0cf11e0a1b11ae1') + b'legacy-compound-document'
    source.write_bytes(original)
    output = stage / 'reading'
    output.mkdir()

    # A pinned-looking local inventory is sufficient for the service boundary:
    # the worker is controlled below, while OfficeSelection still validates and
    # hashes every ordinary installation component.
    office_root = stage.parent / 'office-fixture'
    for relative in (
            'program/soffice', 'program/soffice.bin',
            'share/registry/main.xcd', 'share/registry/writer.xcd',
            'share/registry/calc.xcd', 'share/registry/impress.xcd'):
        component = office_root / relative
        component.parent.mkdir(parents=True, exist_ok=True)
        component.write_bytes(('fixture:' + relative).encode('ascii'))
    executable = office_root / 'program/soffice'

    monkeypatch.setattr(office_profile, 'short_profile_root', lambda: root)
    converter = ConversionService(output, input_roots=(source,), office=executable)

    primary = InterruptedError('legacy Office worker stopped before publication')
    cleanup = KeyboardInterrupt('private profile cleanup interrupted')
    observed = {}
    real_rmtree = office_profile.shutil.rmtree

    def fail_only_the_owned_profile(value, *args, **kwargs):
        if observed.get('failed_profile') is not None and Path(value) == observed['failed_profile']:
            raise cleanup
        return real_rmtree(value, *args, **kwargs)

    def interrupted_worker(message, **kwargs):
        profile, _ = office_profile.admit_profile(
            message['adapter']['profile'], Path(message['source']).parent)
        observed['failed_profile'] = profile
        (profile / 'worker-owned').write_bytes(b'private worker state')
        raise primary

    monkeypatch.setattr(service_module, '_invoke', interrupted_worker)
    monkeypatch.setattr(office_profile.shutil, 'rmtree', fail_only_the_owned_profile)

    with pytest.raises(KeyboardInterrupt) as captured:
        converter.extract(source, 'reading.txt')

    assert captured.value is cleanup
    assert any('Private LibreOffice profile operation also failed' in note
               and 'InterruptedError' in note for note in cleanup.__notes__)
    assert source.read_bytes() == original
    assert list(output.iterdir()) == []
    assert (observed['failed_profile'] / 'worker-owned').read_bytes() == b'private worker state'

    # An explicit retry receives a new parent-owned profile. It publishes a
    # normal reading result while leaving the failed operation's profile
    # untouched until the test explicitly removes its synthetic residue.
    monkeypatch.setattr(office_profile.shutil, 'rmtree', real_rmtree)

    def successful_worker(message, **kwargs):
        profile, _ = office_profile.admit_profile(
            message['adapter']['profile'], Path(message['source']).parent)
        observed['retry_profile'] = profile
        assert profile != observed['failed_profile']
        (profile / 'worker-owned').write_bytes(b'retry worker state')

        text = 'Legacy Office reading copy.'
        raw = text.encode('utf-8')
        Path(message['output']).write_bytes(raw)
        details = {
            'engine': 'selected-libreoffice-doc',
            'separator': '\n\n',
            'segments': [{
                'output_characters': [0, len(text)],
                'text_sha256': sha256(raw).hexdigest(),
                'printed_label': None,
                'printed_label_verified': False,
            }],
            'warnings': [],
            'source_sha256': message['sha256'],
            'source_size': message['source_size'],
        }
        Path(message['report']).write_text(json.dumps(details), encoding='utf-8')
        return {'state': 'complete', 'text_bytes': len(raw), 'records': 1}

    monkeypatch.setattr(service_module, '_invoke', successful_worker)
    result = converter.extract(source, 'reading.txt')

    assert result.path.read_text(encoding='utf-8') == 'Legacy Office reading copy.'
    assert result.report['source_sha256'] == sha256(original).hexdigest()
    assert source.read_bytes() == original
    assert len(list(output.iterdir())) == 2
    assert not observed['retry_profile'].exists()
    assert (observed['failed_profile'] / 'worker-owned').read_bytes() == b'private worker state'
    real_rmtree(observed['failed_profile'])

def test_profile_cleanup_runs_when_interrupted_after_identity_capture(roots, monkeypatch):
    import sys

    root, stage = roots
    state = {'armed': False, 'armed_once': False, 'path': None}
    real_mkdtemp = office_profile.tempfile.mkdtemp
    real_identity = office_profile._identity

    def record_mkdtemp(*args, **kwargs):
        value = real_mkdtemp(*args, **kwargs)
        state['path'] = Path(value)
        return value

    def arm_identity(path):
        identity = real_identity(path)
        if not state['armed_once']:
            state['armed'] = True
            state['armed_once'] = True
        return identity

    profile_code = office_profile.separate_profile.__wrapped__.__code__

    def interrupt_after_identity(frame, event, arg):
        if frame.f_code is profile_code and event == 'line' and state['armed']:
            state['armed'] = False
            raise KeyboardInterrupt('interrupted after private profile identity capture')
        return interrupt_after_identity

    previous_trace = sys.gettrace()
    with monkeypatch.context() as scoped:
        scoped.setattr(office_profile.tempfile, 'mkdtemp', record_mkdtemp)
        scoped.setattr(office_profile, '_identity', arm_identity)
        sys.settrace(interrupt_after_identity)
        try:
            with pytest.raises(KeyboardInterrupt, match='after private profile identity capture'):
                with office_profile.separate_profile(root, stage):
                    pytest.fail('The private profile must not be yielded after interruption.')
        finally:
            sys.settrace(previous_trace)

    assert state['path'] is not None
    assert not state['path'].exists()
