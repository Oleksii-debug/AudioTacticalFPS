"""Portable admission/failure tests; no native office runtime is simulated as qualified."""
from hashlib import sha256
import os
from pathlib import Path
import time

import pytest

from carr_library.conversion import ConversionBudget, ConversionError, ConversionService
from carr_library.conversion import office


def installed(tmp_path):
    root = tmp_path / 'chosen-office'
    (root / 'program').mkdir(parents=True)
    (root / 'share/registry').mkdir(parents=True)
    for name in ('soffice', 'soffice.bin'):
        (root / 'program' / name).write_bytes(b'Synthetic admission-only component, never executed.')
    prefix = '<oor:data xmlns:oor="http://openoffice.org/2001/registry">'
    properties = ''.join('<prop oor:name="' + name + '"/>' for name in (
        'DisableMacrosExecution', 'DisableActiveContent', 'DisableOLEAutomation',
        'BlockUntrustedRefererLinks', 'SecureURL'))
    (root / 'share/registry/main.xcd').write_text(prefix + properties + '</oor:data>')
    for module in ('writer.xcd', 'calc.xcd', 'impress.xcd'):
        names = sorted({name for inp, mod, _, out in office.FILTERS.values()
                        if mod == module for name in (inp, out)})
        values = ''.join('<node oor:name="' + name + '"><prop oor:name="Flags">'
                         '<value>IMPORT EXPORT</value></prop></node>' for name in names)
        (root / 'share/registry' / module).write_text(prefix +
            '<oor:component-data oor:package="org.openoffice.TypeDetection" oor:name="Filter">'
            '<node oor:name="Filters">' + values + '</node></oor:component-data></oor:data>')
    return root / 'program/soffice'


def test_selected_inventory_checks_fixed_installed_filter_without_executing(tmp_path, monkeypatch):
    path = installed(tmp_path)
    selection = office.OfficeSelection.capture(path).snapshot()
    monkeypatch.setattr(office.subprocess, 'Popen', lambda *a, **k: pytest.fail('Admission executed code.'))
    for suffix in office.OFFICE_SUFFIXES:
        assert office._admit(selection, suffix, time.monotonic() + 5) == path
    assert set(selection) == {'root', 'root_identity', 'executable', 'files'}
    for row in selection['files']:
        raw = (path.parent.parent / row['name']).read_bytes()
        assert row['bytes'] == len(raw) and row['sha256'] == sha256(raw).hexdigest()


@pytest.mark.parametrize('change', ['component', 'replace-root', 'add-launch-helper'])
def test_queued_selection_refuses_new_authority_before_worker(tmp_path, monkeypatch, change):
    path = installed(tmp_path)
    source, output = tmp_path / 'original.doc', tmp_path / 'output'
    source.write_bytes(bytes.fromhex('d0cf11e0a1b11ae1') + b'original')
    output.mkdir()
    converter = ConversionService(output, input_roots=(source,), office=path)
    if change == 'component':
        (path.parent / 'soffice.bin').write_bytes(b'changed component')
    elif change == 'replace-root':
        path.parent.parent.rename(tmp_path / 'retained-original-office')
        installed(tmp_path)
    else:
        (path.parent / 'oosplash').write_bytes(b'new launch helper')
    from carr_library.conversion import service
    monkeypatch.setattr(service, '_invoke', lambda *a, **k: pytest.fail('Changed selection reached worker.'))
    with pytest.raises(ConversionError, match='changed'):
        converter.extract(source, 'reading.txt')
    assert source.read_bytes().endswith(b'original') and list(output.iterdir()) == []


def test_snapshot_rechecks_earlier_component_after_last_hash(tmp_path):
    path = installed(tmp_path)
    selection = office.OfficeSelection.capture(path)
    changed = False
    def cancelled():
        nonlocal changed
        # Called before each block and once after the complete inventory.
        return False
    real = selection._unchanged
    calls = []
    from unittest.mock import patch
    def final_check():
        nonlocal changed
        calls.append(1)
        if len(calls) == 2:
            path.write_bytes(b'changed after hashing')
            changed = True
        return real()
    with patch.object(office.OfficeSelection, '_unchanged', lambda self: final_check()):
        with pytest.raises(ConversionError, match='changed'):
            selection.snapshot(cancelled=cancelled)
    assert changed


@pytest.mark.parametrize('change', ['hash', 'extra-row', 'wrong-root', 'filter', 'security-property'])
def test_worker_admission_refuses_changed_or_incomplete_inventory(tmp_path, change):
    path = installed(tmp_path)
    selection = office.OfficeSelection.capture(path).snapshot()
    if change == 'hash':
        selection['files'][0]['sha256'] = '0' * 64
    elif change == 'extra-row':
        selection['files'].append(dict(selection['files'][0]))
    elif change == 'wrong-root':
        selection['root_identity'][1] += 1
    else:
        selected = path.parent.parent / 'share/registry' / ('writer.xcd' if change == 'filter' else 'main.xcd')
        raw = selected.read_text().replace('MS Word 97', 'Other Filter') if change == 'filter' else selected.read_text().replace('DisableMacrosExecution', 'UnsupportedSetting')
        selected.write_text(raw)
        # This newly selected but incapable installation has honest hashes.
        selection = office.OfficeSelection.capture(path).snapshot()
    with pytest.raises((ConversionError, ValueError, RuntimeError)):
        office._admit(selection, '.doc', time.monotonic() + 5)


@pytest.mark.parametrize('suffix,data', [
    ('.doc', b'renamed text'), ('.ppt', b'renamed text'), ('.xls', b'renamed text'),
    ('.wpd', b'renamed text'), ('.pdb', b'\0' * 78),
], ids=['doc', 'ppt', 'xls', 'wordperfect', 'foreign-pdb'])
def test_fixed_adapter_rejects_false_format_before_runtime_admission(tmp_path, monkeypatch, suffix, data):
    monkeypatch.setattr(office, '_admit', lambda *a, **k: pytest.fail('Invalid header reached native admission.'))
    with pytest.raises(ConversionError):
        office.office_records(tmp_path / ('source' + suffix), data, suffix,
                              ConversionBudget(), time.monotonic() + 5, {})


def test_expired_deadline_never_spawns_a_native_process(tmp_path, monkeypatch):
    monkeypatch.setattr(office.subprocess, 'Popen', lambda *a, **k: pytest.fail('Expired operation executed code.'))
    with pytest.raises(TimeoutError):
        office._run([tmp_path / 'selected'], tmp_path, time.monotonic() - 1)


def test_native_launch_keeps_existing_owner_and_scrubs_unselected_configuration(tmp_path, monkeypatch):
    observed = {}
    monkeypatch.setenv('PYTHONPATH', 'foreign')
    monkeypatch.setenv('LD_PRELOAD', 'foreign')
    monkeypatch.setenv('http_proxy', 'foreign')
    monkeypatch.setenv('PATH', 'foreign')
    class Child:
        returncode = 0
        def __init__(self, args, **options):
            observed.update(args=args, **options)
            options['stdout'].write(b'LibreOffice 25.2\n')
        def poll(self): return 0
        def wait(self): observed['settled'] = True
    monkeypatch.setattr(office.subprocess, 'Popen', Child)
    raw, warnings = office._run([tmp_path / 'soffice', '--version'], tmp_path, time.monotonic() + 5)
    assert raw == b'LibreOffice 25.2\n' and warnings is False
    assert observed['shell'] is False and observed['start_new_session'] is False and observed['settled']
    assert set(observed['env']).isdisjoint({'PYTHONPATH', 'LD_PRELOAD', 'http_proxy'})
    assert observed['env']['PATH'] != 'foreign' and observed['env']['MAX_CONCURRENCY'] == '1'
    assert observed['env']['TMPDIR'] == str(tmp_path)


@pytest.mark.parametrize('kind', ['bytes', 'entries', 'lookup', 'link'])
def test_staging_budget_and_lookup_failures_cannot_report_complete(tmp_path, monkeypatch, kind):
    (tmp_path / 'file').write_bytes(b'0123456789')
    maximum = 100
    if kind == 'bytes': maximum = 9
    elif kind == 'entries': monkeypatch.setattr(office, 'MAX_STAGE_ENTRIES', 0)
    elif kind == 'lookup':
        monkeypatch.setattr(office.os, 'scandir', lambda value: (_ for _ in ()).throw(PermissionError('synthetic')))
    else:
        # A portable hardlink is a real alias; no symlink privilege is needed.
        os.link(tmp_path / 'file', tmp_path / 'alias')
    with pytest.raises((ConversionError, PermissionError, ValueError)):
        office._stage_usage(tmp_path, maximum, time.monotonic() + 5)


def test_profile_is_per_operation_and_disables_active_content_and_external_updates():
    from defusedxml import ElementTree
    root = ElementTree.fromstring(office.PROFILE)
    values = {(item.attrib[office._NS + 'path'], prop.attrib[office._NS + 'name']): prop.findtext('value')
              for item in root for prop in item}
    scripting = '/org.openoffice.Office.Common/Security/Scripting'
    for key in ('DisableMacrosExecution', 'DisableActiveContent', 'DisableOLEAutomation', 'BlockUntrustedRefererLinks'):
        assert values[scripting, key] == 'true'
    assert values[scripting, 'MacroSecurityLevel'] == '3'
    assert not values[scripting, 'SecureURL']
    assert values['/org.openoffice.Office.Calc/Content/Update', 'Link'] == '1'


# These controls exercise actual filesystem metadata. They do not qualify a
# LibreOffice version, source format or rendered reading-copy fidelity.
from contextlib import contextmanager


@contextmanager
def _held_stage_writer(path, *, delete_on_close=False):
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        import msvcrt
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
        # The ordinary owner is exclusive; the delete-on-close owner uses
        # LibreOffice's read/write sharing without delete sharing.
        # Native handles and adopted CRT descriptors are non-inheritable.
        flags = 0x100 | (0x04000000 if delete_on_close else 0)
        sharing = 0x3 if delete_on_close else 0
        handle = create(str(path), 0xC0000000, sharing, None, 2, flags, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        descriptor = None
        try:
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY | os.O_NOINHERIT)
            handle = None
            stream = os.fdopen(descriptor, 'w+b', buffering=0)
            descriptor = None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            elif handle is not None and not close(handle):
                raise ctypes.WinError(ctypes.get_last_error())
    else:
        stream = path.open('w+b', buffering=0)
    try:
        yield stream
    finally:
        stream.close()
        if delete_on_close and os.name != 'nt':
            path.unlink()


@pytest.mark.parametrize('delete_on_close', [False, True])
def test_live_office_staging_observes_actual_held_files_without_cached_size(
        tmp_path, delete_on_close):
    stage = tmp_path / 'owned'
    stage.mkdir()
    target = stage / 'lu-live-\u03a9.tmp'
    with _held_stage_writer(target, delete_on_close=delete_on_close) as writer:
        writer.write(b'abc')
        os.fsync(writer.fileno())
        if os.name == 'nt' and not delete_on_close:
            with pytest.raises(PermissionError):
                with target.open('rb'):
                    pytest.fail('The actual exclusive writer admitted a new data-read handle.')
        first = office._stage_file(target, live=True)
        assert first.st_nlink == 1 and first.st_size == 3
        office._stage_usage(stage, 3, time.monotonic() + 5, live=True)
        writer.seek(0, os.SEEK_END)
        writer.write(b'defgh')
        os.fsync(writer.fileno())
        grown = office._stage_file(target, live=True)
        assert grown.st_nlink == 1 and grown.st_size == 8
        assert (grown.st_dev, grown.st_ino) == (first.st_dev, first.st_ino)
        with pytest.raises(ConversionError, match='byte budget'):
            office._stage_usage(stage, 7, time.monotonic() + 5, live=True)
    assert target.exists() is (not delete_on_close)
    if not delete_on_close:
        assert target.read_bytes() == b'abcdefgh'
    office._stage_usage(stage, 8, time.monotonic() + 5)


@pytest.mark.parametrize('kind', ['hardlink', 'directory', 'linked-parent'])
def test_live_office_staging_keeps_actual_alias_type_and_parent_refusals(
        tmp_path, kind):
    stage, outside = tmp_path / 'owned', tmp_path / 'outside'
    stage.mkdir()
    outside.mkdir()
    original = outside / 'original'
    original.write_bytes(b'Outside bytes remain unchanged.')
    target = stage / 'candidate'
    if kind == 'hardlink':
        os.link(original, target)
    elif kind == 'directory':
        target.mkdir()
    else:
        if os.name == 'nt':
            import subprocess
            command = Path(os.environ['SYSTEMROOT']) / 'System32/cmd.exe'
            subprocess.run([str(command), '/d', '/c', 'mklink', '/J',
                            str(target), str(outside)], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        else:
            target.symlink_to(outside, target_is_directory=True)
        target = target / original.name
    if kind == 'hardlink' and os.name != 'nt':
        # The current portable metadata helper reports aliases; the staging
        # inventory below is the existing boundary that refuses them.
        assert office._stage_file(target, live=True).st_nlink == 2
    else:
        with pytest.raises((ValueError, OSError)):
            office._stage_file(target, live=True)
    if kind != 'directory':
        with pytest.raises((ValueError, OSError)):
            office._stage_usage(stage, 1024, time.monotonic() + 5, live=True)
    assert original.read_bytes() == b'Outside bytes remain unchanged.'


@pytest.mark.parametrize('boundary', ['adoption', 'metadata'])
def test_live_office_metadata_errors_propagate_once_and_close_owned_handles(
        tmp_path, monkeypatch, boundary):
    target = tmp_path / 'observed'
    target.write_bytes(b'Unchanged source.')
    original_error = PermissionError('actual metadata boundary refuses this observation')
    calls = []
    if os.name == 'nt':
        import ctypes
        import msvcrt
        real_adopt, real_fstat = msvcrt.open_osfhandle, os.fstat
        handles, descriptors = [], []
        def adopt(handle, flags):
            handles.append(handle)
            if boundary == 'adoption':
                calls.append(boundary)
                raise original_error
            descriptor = real_adopt(handle, flags)
            descriptors.append(descriptor)
            return descriptor
        def inspect(descriptor):
            if descriptor in descriptors:
                calls.append(boundary)
                assert os.get_inheritable(descriptor) is False
                real_fstat(descriptor)  # The real metadata handle is open here.
                raise original_error
            return real_fstat(descriptor)
        monkeypatch.setattr(msvcrt, 'open_osfhandle', adopt)
        monkeypatch.setattr(os, 'fstat', inspect)
    else:
        real_lstat = Path.lstat
        def inspect(path, *args, **kwargs):
            if path == target:
                calls.append(boundary)
                real_lstat(path, *args, **kwargs)
                raise original_error
            return real_lstat(path, *args, **kwargs)
        monkeypatch.setattr(Path, 'lstat', inspect)
    with pytest.raises(PermissionError) as caught:
        office._stage_file(target, live=True)
    assert caught.value is original_error and calls == [boundary]
    if os.name == 'nt':
        query = ctypes.WinDLL('kernel32', use_last_error=True).GetHandleInformation
        query.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
        query.restype = ctypes.c_int32
        assert len(handles) == 1
        flags = ctypes.c_uint32()
        ctypes.set_last_error(0)
        assert not query(handles[0], ctypes.byref(flags))
        assert ctypes.get_last_error() == 6  # ERROR_INVALID_HANDLE: actual owner closed.
    monkeypatch.undo()
    assert target.read_bytes() == b'Unchanged source.'


def test_live_office_staging_rechecks_actual_root_and_parent_identity(tmp_path, monkeypatch):
    stage, displaced = tmp_path / 'owned', tmp_path / 'retired'
    stage.mkdir()
    target = stage / 'source'
    target.write_bytes(b'Original staged source.')
    initial = stage.stat()
    original = office._stage_file
    changed, denied = [], []
    def observe(path, **kwargs):
        info = original(path, **kwargs)
        if Path(path) == target and not changed:
            try:
                stage.rename(displaced)
            except PermissionError as error:
                # An actual Windows enumeration can prevent directory rename.
                # This is native prevention, not a simulated successful swap.
                if os.name != 'nt' or getattr(error, 'winerror', None) != 5:
                    raise
                denied.append(error)
                raise
            stage.mkdir()
            target.write_bytes(b'Original staged source.')
            changed.append(True)
        return info
    monkeypatch.setattr(office, '_stage_file', observe)
    with pytest.raises((ConversionError, PermissionError)) as caught:
        office._stage_usage(stage, 1024, time.monotonic() + 5, live=True)
    if denied:
        assert len(denied) == 1 and caught.value is denied[0]
        assert os.name == 'nt' and caught.value.winerror == 5
        assert not changed and not displaced.exists()
        current = stage.stat()
        assert (current.st_dev, current.st_ino) == (initial.st_dev, initial.st_ino)
        assert target.read_bytes() == b'Original staged source.'
    else:
        assert isinstance(caught.value, ConversionError)
        assert 'staging was replaced' in str(caught.value) and changed == [True]
        assert (displaced / 'source').read_bytes() == target.read_bytes() == b'Original staged source.'
    monkeypatch.undo()
    if os.name == 'nt':
        import ctypes
        import msvcrt
        parent, old_parent = tmp_path / 'parent', tmp_path / 'old-parent'
        parent.mkdir()
        selected = parent / 'source'
        selected.write_bytes(b'Fresh parent identity.')
        initial = parent.stat()
        real_fstat = os.fstat
        changed, denied, handles = [], [], []
        def replace_parent(descriptor):
            info = real_fstat(descriptor)
            if not handles:
                handles.append(msvcrt.get_osfhandle(descriptor))
                try:
                    parent.rename(old_parent)
                except PermissionError as error:
                    if getattr(error, 'winerror', None) != 5:
                        raise
                    denied.append(error)
                    raise
                parent.mkdir()
                selected.write_bytes(b'Fresh parent identity.')
                changed.append(True)
            return info
        monkeypatch.setattr(os, 'fstat', replace_parent)
        with pytest.raises((ConversionError, PermissionError)) as caught:
            office._stage_file(selected, live=True)
        if denied:
            assert len(denied) == 1 and caught.value is denied[0] and caught.value.winerror == 5
            assert not changed and not old_parent.exists()
            current = parent.stat()
            assert (current.st_dev, current.st_ino) == (initial.st_dev, initial.st_ino)
            assert selected.read_bytes() == b'Fresh parent identity.'
        else:
            assert isinstance(caught.value, ConversionError)
            assert 'parent was replaced' in str(caught.value) and changed == [True]
            assert selected.read_bytes() == (old_parent / 'source').read_bytes() == b'Fresh parent identity.'
        query = ctypes.WinDLL('kernel32', use_last_error=True).GetHandleInformation
        query.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
        query.restype = ctypes.c_int32
        assert len(handles) == 1
        flags = ctypes.c_uint32()
        ctypes.set_last_error(0)
        assert not query(handles[0], ctypes.byref(flags))
        assert ctypes.get_last_error() == 6


@pytest.mark.parametrize('kind', ['entries', 'depth', 'bytes', 'deadline'])
def test_live_office_staging_keeps_existing_finite_budgets(tmp_path, monkeypatch, kind):
    stage = tmp_path / 'owned'
    stage.mkdir()
    (stage / 'source').write_bytes(b'1234')
    maximum, deadline = 4, time.monotonic() + 5
    if kind == 'entries':
        monkeypatch.setattr(office, 'MAX_STAGE_ENTRIES', 0)
    elif kind == 'depth':
        nested = stage
        for _ in range(17):
            nested = nested / 'd'
            nested.mkdir()
    elif kind == 'bytes':
        maximum = 3
    else:
        deadline = time.monotonic() - 1
    with pytest.raises((ConversionError, TimeoutError)):
        office._stage_usage(stage, maximum, deadline, live=True)
    assert (stage / 'source').read_bytes() == b'1234'


@pytest.mark.parametrize('outcome', ['complete', 'alias', 'growth', 'lookup'])
def test_office_run_retains_strict_audit_after_actual_native_child_exit(
        tmp_path, monkeypatch, outcome):
    import sys
    stage = tmp_path / 'owned'
    stage.mkdir()
    payload, release = stage / 'payload', stage / 'release'
    payload.write_bytes(b'abc')
    original_popen, original_usage, original_lstat = office.subprocess.Popen, office._stage_usage, Path.lstat
    children, streams, strict, changed, stdin_observations = [], [], [], [], []
    error = PermissionError('strict final metadata refusal')
    code = (
        "from pathlib import Path; import sys,time\n"
        "release=Path(sys.argv[1]); deadline=time.monotonic()+5\n"
        "while not release.exists():\n"
        " if time.monotonic()>=deadline: raise RuntimeError('Parent did not finish live audit')\n"
        " time.sleep(.005)\n"
        "sys.stdout.buffer.write(b'closed')\n"
    )
    def spawn(*args, **kwargs):
        child = original_popen(*args, **kwargs)
        children.append(child)
        streams.extend(kwargs[name] for name in ('stdout', 'stderr'))
        stdin_observations.append(kwargs['stdin'])
        return child
    def lstat(path, *args, **kwargs):
        if outcome == 'lookup' and changed and path == payload:
            raise error
        return original_lstat(path, *args, **kwargs)
    def usage(root, maximum, deadline, *, live=False):
        if not live:
            strict.append(bool(children) and children[0].poll() is not None)
        result = original_usage(root, maximum, deadline, live=live)
        if live and not changed:
            release.write_bytes(b'release')
            assert children[0].wait(timeout=5) == 0
            if outcome == 'alias':
                os.link(payload, stage / 'alias')
            elif outcome == 'growth':
                payload.write_bytes(b'x' * 101)
            changed.append(True)
        return result
    monkeypatch.setattr(office.subprocess, 'Popen', spawn)
    monkeypatch.setattr(office, '_stage_usage', usage)
    monkeypatch.setattr(Path, 'lstat', lstat)
    try:
        args = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', code, str(release)]
        if outcome == 'complete':
            raw, warnings = office._run(args, stage, time.monotonic() + 10, stage_limit=100)
            assert raw == b'closed' and warnings is False
        else:
            with pytest.raises((ValueError, ConversionError, PermissionError)) as caught:
                office._run(args, stage, time.monotonic() + 10, stage_limit=100)
            if outcome == 'lookup':
                assert caught.value is error
        assert strict == [False, True] and changed == [True]
        assert len(children) == 1 and children[0].poll() == 0
        assert len(streams) == 2 and all(stream.closed for stream in streams)
        assert stdin_observations == [office.subprocess.DEVNULL]
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait()


@pytest.mark.parametrize('boundary', ['directory', 'file-parent', 'inventory'])
@pytest.mark.parametrize('live', [False, True])
def test_live_stage_directory_disappearance_requires_actual_missing_metadata(
        tmp_path, monkeypatch, boundary, live):
    from carr_library.audio import jobs
    stage = tmp_path / 'owned-stage'
    stage.mkdir()
    fixed = stage / 'retained'
    fixed.write_bytes(b'Unchanged staged input.')
    transient = stage / 'transient'
    transient.mkdir()
    payload = transient / 'payload'
    if boundary == 'file-parent':
        payload.write_bytes(b'Temporary native bytes.')
    identity = stage.stat().st_dev, stage.stat().st_ino
    real_checked = office.checked_directory
    removed, actual_errors = [], []

    def checked(path, **options):
        if Path(path).absolute() == transient and not removed:
            if payload.exists():
                payload.unlink()
            transient.rmdir()
            removed.append(transient)
        try:
            return real_checked(path, **options)
        except ValueError as error:
            if Path(path).absolute() == transient:
                actual_errors.append(error)
            raise

    monkeypatch.setattr(office, 'checked_directory', checked)
    monkeypatch.setattr(jobs, 'checked_directory', checked)

    def observe():
        if boundary == 'directory':
            return office._stage_directory(transient, live=live)
        if boundary == 'file-parent':
            return office._stage_file(payload, live=live)
        return office._stage_usage(stage, 1024, time.monotonic() + 10, live=live)

    if live and boundary == 'inventory':
        assert observe() is None
    elif live:
        with pytest.raises(FileNotFoundError) as caught:
            observe()
        assert Path(caught.value.filename) == transient
        assert caught.value.__cause__ in actual_errors
    else:
        with pytest.raises(ValueError) as caught:
            observe()
        assert caught.value is actual_errors[0]
        assert caught.value.args == ('The project directory does not exist.',)
    assert removed == [transient] and actual_errors
    assert not transient.exists() and fixed.read_bytes() == b'Unchanged staged input.'
    assert (stage.stat().st_dev, stage.stat().st_ino) == identity
    office._stage_usage(stage, 1024, time.monotonic() + 10)


@pytest.mark.parametrize('case', ['unrelated', 'subclass', 'present-directory', 'present-file'])
def test_live_stage_normalization_never_reinterprets_other_or_present_path_refusals(
        tmp_path, monkeypatch, case):
    selected = tmp_path / 'candidate'
    if case == 'present-directory':
        selected.mkdir()
    elif case == 'present-file':
        selected.write_bytes(b'Not a directory.')
    class SpecificRefusal(ValueError):
        pass
    error = (SpecificRefusal('The project directory does not exist.') if case == 'subclass'
             else ValueError('Other checked-directory refusal') if case == 'unrelated'
             else ValueError('The project directory does not exist.'))
    real_checked = office.checked_directory
    calls = []
    def checked(path, **options):
        if Path(path).absolute() == selected:
            calls.append(selected)
            if case.startswith('present-'):
                selected.lstat()  # The actual named object exists at refusal.
            raise error
        return real_checked(path, **options)
    monkeypatch.setattr(office, 'checked_directory', checked)
    with pytest.raises(ValueError) as caught:
        office._stage_directory(selected, live=True)
    assert caught.value is error and calls == [selected]
    if case == 'present-file':
        assert selected.read_bytes() == b'Not a directory.'
    else:
        assert selected.is_dir() is (case == 'present-directory')


@pytest.mark.parametrize('boundary', ['missing-name', 'existing-ancestor'])
def test_live_stage_missing_confirmation_preserves_actual_lookup_errors(
        tmp_path, monkeypatch, boundary):
    selected = tmp_path / 'missing'
    real_checked, real_lstat = office.checked_directory, Path.lstat
    armed, seen = [], []
    error = PermissionError('Fresh live directory metadata is unavailable.')
    def checked(path, **options):
        try:
            return real_checked(path, **options)
        except ValueError:
            if Path(path).absolute() == selected:
                armed.append(True)
            raise
    def inspect(path, *args, **kwargs):
        expected = selected if boundary == 'missing-name' else tmp_path
        if armed and path == expected:
            seen.append(path)
            if path == tmp_path:
                real_lstat(path, *args, **kwargs)
            else:
                with pytest.raises(FileNotFoundError):
                    real_lstat(path, *args, **kwargs)
            raise error
        return real_lstat(path, *args, **kwargs)
    monkeypatch.setattr(office, 'checked_directory', checked)
    monkeypatch.setattr(Path, 'lstat', inspect)
    with pytest.raises(PermissionError) as caught:
        office._stage_directory(selected, live=True)
    assert caught.value is error and seen == [selected if boundary == 'missing-name' else tmp_path]
    assert not selected.exists()


@pytest.mark.parametrize('kind', ['file', 'link'])
def test_live_stage_disappearance_rechecks_the_current_existing_ancestor(
        tmp_path, monkeypatch, kind):
    parent, retained, outside = [tmp_path / name for name in ('parent', 'retained-parent', 'outside')]
    parent.mkdir()
    outside.mkdir()
    original = outside / 'original'
    original.write_bytes(b'Outside source unchanged.')
    selected = parent / 'missing'
    real_checked = office.checked_directory
    changed = []
    def checked(path, **options):
        try:
            return real_checked(path, **options)
        except ValueError:
            if Path(path).absolute() == selected and not changed:
                parent.rename(retained)
                if kind == 'file':
                    parent.write_bytes(b'Not a directory.')
                elif os.name == 'nt':
                    import subprocess
                    executable = Path(os.environ['SYSTEMROOT']) / 'System32/cmd.exe'
                    subprocess.run([str(executable), '/d', '/c', 'mklink', '/J',
                                    str(parent), str(outside)], check=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
                else:
                    parent.symlink_to(outside, target_is_directory=True)
                changed.append(True)
            raise
    monkeypatch.setattr(office, 'checked_directory', checked)
    with pytest.raises((ValueError, NotADirectoryError)):
        office._stage_directory(selected, live=True)
    assert changed == [True] and retained.is_dir()
    assert original.read_bytes() == b'Outside source unchanged.'
    assert not (outside / 'missing').exists()


@pytest.mark.parametrize('live', [False, True])
def test_missing_stage_root_is_never_an_optional_transient_directory(tmp_path, live):
    stage = tmp_path / 'missing-root'
    with pytest.raises(ValueError, match='The project directory does not exist'):
        office._stage_usage(stage, 1024, time.monotonic() + 10, live=live)
    assert not stage.exists()


def test_reappeared_stage_directory_cannot_reuse_an_earlier_absence(
        tmp_path, monkeypatch):
    selected = tmp_path / 'reappearing'
    real_checked, real_lstat = office.checked_directory, Path.lstat
    original_errors, created = [], []
    def checked(path, **options):
        try:
            return real_checked(path, **options)
        except ValueError as error:
            if Path(path).absolute() == selected:
                original_errors.append(error)
            raise
    def inspect(path, *args, **kwargs):
        try:
            return real_lstat(path, *args, **kwargs)
        except FileNotFoundError:
            if path == selected and original_errors and not created:
                selected.mkdir()
                created.append(True)
            raise
    monkeypatch.setattr(office, 'checked_directory', checked)
    monkeypatch.setattr(Path, 'lstat', inspect)
    with pytest.raises(ValueError) as caught:
        office._stage_directory(selected, live=True)
    assert caught.value is original_errors[0] and created == [True]
    assert selected.is_dir() and list(selected.iterdir()) == []


def test_actual_child_exit_keeps_missing_directory_refusal_in_the_final_audit(
        tmp_path, monkeypatch):
    import subprocess
    import sys
    from types import SimpleNamespace
    stage = tmp_path / 'owned-stage'
    stage.mkdir()
    fixed = stage / 'source'
    fixed.write_bytes(b'Unchanged source.')
    release = stage / 'release'
    transient = stage / 'final-transient'
    real_popen, real_usage, real_checked = subprocess.Popen, office._stage_usage, office.checked_directory
    children, streams, final, removed, actual_errors = [], [], [], [], []
    code = (
        'from pathlib import Path; import sys,time\n'
        'release=Path(sys.argv[1]); deadline=time.monotonic()+10\n'
        'while not release.exists():\n'
        ' if time.monotonic()>=deadline: raise RuntimeError("Parent did not complete the live check")\n'
        ' time.sleep(.005)\n'
        'sys.stdout.buffer.write(b"closed")\n'
    )
    def spawn(*args, **options):
        child = real_popen(*args, **options)
        children.append(child)
        streams.extend(options[name] for name in ('stdout', 'stderr'))
        assert options['stdin'] is subprocess.DEVNULL
        return child
    def usage(root, maximum, deadline, *, live=False):
        if not live and children:
            assert children[0].poll() == 0
            final.append(True)
        result = real_usage(root, maximum, deadline, live=live)
        if live and not release.exists():
            release.write_bytes(b'Parent completed the real live audit.')
            assert children[0].wait(timeout=10) == 0
            transient.mkdir()
        return result
    def checked(path, **options):
        if final and Path(path).absolute() == transient and not removed:
            transient.rmdir()
            removed.append(True)
        try:
            return real_checked(path, **options)
        except ValueError as error:
            if final and Path(path).absolute() == transient:
                actual_errors.append(error)
            raise
    # Keep the real global Popen class and cached Windows subclass bases intact.
    monkeypatch.setattr(office, 'subprocess', SimpleNamespace(**{
        **vars(subprocess), 'Popen': spawn}))
    monkeypatch.setattr(office, '_stage_usage', usage)
    monkeypatch.setattr(office, 'checked_directory', checked)
    try:
        with pytest.raises(ValueError) as caught:
            office._run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', code, str(release)],
                        stage, time.monotonic() + 20, stage_limit=1024)
        assert caught.value is actual_errors[0]
        assert caught.value.args == ('The project directory does not exist.',)
        assert final == [True] and removed == [True]
        assert len(children) == 1 and children[0].poll() == 0
        assert len(streams) == 2 and all(stream.closed for stream in streams)
        assert fixed.read_bytes() == b'Unchanged source.' and not transient.exists()
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait()


@pytest.mark.parametrize('boundary,levels', [
    ('directory', 1), ('directory', 2), ('file-parent', 1), ('file-parent', 2),
])
def test_live_stage_handles_real_nested_ancestor_removal_after_its_first_stat(
        tmp_path, monkeypatch, boundary, levels):
    from carr_library.audio import jobs
    stage = tmp_path / 'owned-stage'
    stage.mkdir()
    fixed = stage / 'retained'
    fixed.write_bytes(b'Original retained bytes.')
    root_identity = (stage.stat().st_dev, stage.stat().st_ino)
    ancestors = [stage / 'first']
    if levels == 2:
        ancestors.append(ancestors[-1] / 'second')
    selected = ancestors[-1] / 'transient'
    selected.mkdir(parents=True)
    real_checked = office.checked_directory
    removed, actual_errors, safe = [], {}, []
    def checked(path, **options):
        target = Path(path).absolute()
        if target in [selected, *reversed(ancestors)] and target not in removed:
            assert target.is_dir() and list(target.iterdir()) == []
            target.rmdir()
            removed.append(target)
        try:
            result = real_checked(path, **options)
        except ValueError as error:
            if target in [selected, *ancestors]:
                assert type(error) is ValueError
                assert error.args == ('The project directory does not exist.',)
                actual_errors.setdefault(target, []).append(error)
            raise
        if target == stage:
            safe.append(result)
        return result
    monkeypatch.setattr(office, 'checked_directory', checked)
    monkeypatch.setattr(jobs, 'checked_directory', checked)
    with pytest.raises(FileNotFoundError) as caught:
        if boundary == 'directory':
            office._stage_directory(selected, live=True)
        else:
            office._stage_file(selected / 'payload', live=True)
    assert Path(caught.value.filename) == selected
    assert caught.value.__cause__ is actual_errors[selected][-1]
    assert removed == [selected, *reversed(ancestors)]
    assert all(actual_errors[path] for path in [selected, *ancestors])
    assert safe == [stage] and not selected.exists()
    assert fixed.read_bytes() == b'Original retained bytes.'
    assert (stage.stat().st_dev, stage.stat().st_ino) == root_identity
    office._stage_usage(stage, 1024, time.monotonic() + 10)


@pytest.mark.parametrize('kind', ['unrelated', 'subclass', 'permission', 'present', 'fresh-metadata'])
def test_live_nested_ancestor_normalization_keeps_exact_other_refusal_objects(
        tmp_path, monkeypatch, kind):
    stage = tmp_path / 'owned-stage'
    parent = stage / 'transient-parent'
    parent.mkdir(parents=True)
    fixed = stage / 'retained'
    fixed.write_bytes(b'Retained original.')
    selected = parent / 'missing'
    real_checked, real_lstat = office.checked_directory, Path.lstat
    class SpecificRefusal(ValueError):
        pass
    error = (SpecificRefusal('The project directory does not exist.') if kind == 'subclass'
             else PermissionError('Ancestor metadata denied.') if kind in ('permission', 'fresh-metadata')
             else ValueError('Other ancestor refusal.') if kind == 'unrelated'
             else ValueError('The project directory does not exist.'))
    seen, actual_missing, metadata = [], [], []
    def checked(path, **options):
        target = Path(path).absolute()
        if target == parent:
            seen.append(target)
            if kind == 'present':
                assert parent.is_dir()
                raise error
            parent.rmdir()
            if kind != 'fresh-metadata':
                raise error
            try:
                return real_checked(path, **options)
            except ValueError as missing:
                actual_missing.append(missing)
                raise
        return real_checked(path, **options)
    def inspect(path, *args, **options):
        if path == parent and actual_missing:
            with pytest.raises(FileNotFoundError):
                real_lstat(path, *args, **options)
            metadata.append(path)
            raise error
        return real_lstat(path, *args, **options)
    monkeypatch.setattr(office, 'checked_directory', checked)
    monkeypatch.setattr(Path, 'lstat', inspect)
    with pytest.raises(type(error)) as caught:
        office._stage_directory(selected, live=True)
    assert caught.value is error and seen == [parent]
    assert metadata == ([parent] if kind == 'fresh-metadata' else [])
    assert fixed.read_bytes() == b'Retained original.'
    assert parent.is_dir() is (kind == 'present')
    assert not selected.exists()


@pytest.mark.parametrize('kind', ['directory', 'file', 'link'])
def test_reappeared_nested_ancestor_cannot_reuse_its_confirmed_absence(
        tmp_path, monkeypatch, kind):
    stage = tmp_path / 'owned-stage'
    parent = stage / 'transient-parent'
    parent.mkdir(parents=True)
    outside = tmp_path / 'outside'
    outside.mkdir()
    protected = outside / 'retained'
    protected.write_bytes(b'Outside original.')
    selected = parent / 'missing'
    real_checked = office.checked_directory
    removed, reappeared, actual_errors = [], [], []
    def checked(path, **options):
        target = Path(path).absolute()
        if target == parent and not removed:
            parent.rmdir()
            removed.append(parent)
            try:
                return real_checked(path, **options)
            except ValueError as error:
                actual_errors.append(error)
                raise
        result = real_checked(path, **options)
        if target == stage and removed and not reappeared:
            if kind == 'directory':
                parent.mkdir()
            elif kind == 'file':
                parent.write_bytes(b'Replacement file.')
            elif os.name == 'nt':
                import subprocess
                executable = Path(os.environ['SYSTEMROOT']) / 'System32/cmd.exe'
                subprocess.run([str(executable), '/d', '/c', 'mklink', '/J',
                                str(parent), str(outside)], check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
            else:
                parent.symlink_to(outside, target_is_directory=True)
            reappeared.append(parent)
        return result
    monkeypatch.setattr(office, 'checked_directory', checked)
    with pytest.raises(ValueError) as caught:
        office._stage_directory(selected, live=True)
    assert caught.value is actual_errors[0]
    assert removed == reappeared == [parent]
    assert protected.read_bytes() == b'Outside original.'
    assert not (outside / 'missing').exists()
    assert parent.is_file() if kind == 'file' else parent.is_dir()
