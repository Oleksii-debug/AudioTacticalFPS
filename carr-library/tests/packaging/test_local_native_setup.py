"""Owner-local completion with public synthetic inputs; no native execution claim."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import re
import tarfile
from types import SimpleNamespace
import urllib.error
from zipfile import ZipFile

import pytest
import zstandard


ROOT = Path(__file__).resolve().parents[2]


def load(name, parent=None):
    spec = importlib.util.spec_from_file_location('local_native_test_' + name,
                                                  (parent or ROOT / 'packaging') / (name + '.py'))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


setup = load('setup_local_native')
verifier = load('install_windows')
builder = load('build_windows_bundle')
delivery = load('create_delivery')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def seal(root, value):
    value['files'] = {p.relative_to(root).as_posix(): sha(p.read_bytes())
                      for p in root.rglob('*') if p.is_file() and p.name != 'bundle-manifest.json'}
    raw = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    (root / 'bundle-manifest.json').write_bytes(raw)
    return raw


def decoder_pe(imports=('python311.dll', 'VCRUNTIME140.dll', 'KERNEL32.dll'), delayed=()):
    """Synthetic import-table bytes only; this fixture is never executed."""
    data = bytearray(0x1200)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3c, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', data, 0x84, 0x8664, 1, 0, 0, 0, 240, 0x2022)
    optional = 0x98
    struct.pack_into('<H', data, optional, 0x20b)
    struct.pack_into('<I', data, optional + 108, 16)
    section = optional + 240
    data[section:section + 8] = b'.rdata\0\0'
    struct.pack_into('<IIII', data, section + 8, 0x1000, 0x1000, 0x1000, 0x200)
    name_rva = 0x1400
    for directory, width, entries, table_rva in [(1, 20, imports, 0x1000),
                                                (13, 32, delayed, 0x1200)]:
        if not entries:
            continue
        struct.pack_into('<II', data, optional + 112 + directory * 8,
                         table_rva, width * (len(entries) + 1))
        for index, name in enumerate(entries):
            fields = [0] * (width // 4)
            fields[1 if directory == 13 else 3] = name_rva
            if directory == 13:
                fields[0] = 1
            struct.pack_into('<' + 'I' * len(fields), data,
                             0x200 + table_rva - 0x1000 + index * width, *fields)
            raw = name.encode('ascii') + b'\0'
            offset = 0x200 + name_rva - 0x1000
            data[offset:offset + len(raw)] = raw
            name_rva += len(raw)
    return bytes(data)


def test_decoder_import_admission_covers_eager_and_delay_dependencies():
    report = setup._decoder_imports(decoder_pe(
        delayed=('api-ms-win-crt-runtime-l1-1-0.dll', 'VCRUNTIME140_1.dll')))
    assert report['machine'] == 'x86_64' and report['msvcp_dependency'] is False
    assert report['imports'] == ['kernel32.dll', 'python311.dll', 'vcruntime140.dll']
    assert report['delay_imports'] == ['api-ms-win-crt-runtime-l1-1-0.dll', 'vcruntime140_1.dll']


@pytest.mark.parametrize('library,delayed', [
    ('MSVCP140.dll', False), ('MSVCP140_1.dll', True),
    ('msvcr120.dll', False), ('foreign-helper.dll', True),
    ('../python311.dll', False),
])
def test_decoder_rejects_missing_cpp_runtime_and_other_external_libraries(library, delayed):
    imports = ('python311.dll',) if delayed else ('python311.dll', library)
    with pytest.raises(ValueError):
        setup._decoder_imports(decoder_pe(imports, (library,) if delayed else ()))


@pytest.mark.parametrize('case', ['x86', 'truncated', 'name-range', 'no-terminator', 'delay-va', 'directory-count'])
def test_decoder_rejects_malformed_or_unbounded_import_directories(case):
    data = bytearray(decoder_pe(delayed=('kernel32.dll',)))
    if case == 'x86':
        struct.pack_into('<H', data, 0x84, 0x14c)
    elif case == 'truncated':
        data = data[:440]
    elif case == 'name-range':
        struct.pack_into('<I', data, 0x200 + 12, 0xfffffff0)
    elif case == 'no-terminator':
        struct.pack_into('<I', data, 0x98 + 112 + 8 + 4, 60)
    elif case == 'delay-va':
        struct.pack_into('<I', data, 0x400, 0)
    else:
        struct.pack_into('<I', data, 0x98 + 108, 1000000)
    with pytest.raises(ValueError):
        setup._decoder_imports(bytes(data))



# Import-name tables independently inspected from the exact 506183-byte wheel,
# SHA256 daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2.
# The PE fixtures below reproduce these observed names only; no native bytes
# are embedded or executed by this source suite.
@pytest.mark.parametrize('member,python_dll,imports', [
    (
        'zstandard/_cffi.cp311-win_amd64.pyd', 'python3.dll',
        ('python3.dll', 'KERNEL32.dll', 'VCRUNTIME140.dll',
         'api-ms-win-crt-heap-l1-1-0.dll', 'api-ms-win-crt-time-l1-1-0.dll',
         'api-ms-win-crt-stdio-l1-1-0.dll', 'api-ms-win-crt-runtime-l1-1-0.dll',
         'api-ms-win-crt-utility-l1-1-0.dll'),
    ),
    (
        'zstandard/backend_c.cp311-win_amd64.pyd', 'python311.dll',
        ('python311.dll', 'KERNEL32.dll', 'VCRUNTIME140.dll',
         'api-ms-win-crt-heap-l1-1-0.dll', 'api-ms-win-crt-time-l1-1-0.dll',
         'api-ms-win-crt-stdio-l1-1-0.dll', 'api-ms-win-crt-runtime-l1-1-0.dll'),
    ),
])
def test_observed_pinned_decoder_import_tables_keep_each_members_distinct_abi(
        member, python_dll, imports):
    assert setup.DECODER_PYTHON_DLLS[member] == python_dll
    report = setup._decoder_imports(decoder_pe(imports), python_dll=python_dll)
    assert report['python_runtime'] == python_dll
    assert report['imports'] == sorted(name.lower() for name in imports)
    assert report['delay_imports'] == []
    assert report['msvcp_dependency'] is False


def test_decoder_admits_the_cffi_stable_abi_without_changing_the_c_backend_contract():
    raw = decoder_pe(('python3.dll', 'VCRUNTIME140.dll', 'KERNEL32.dll'),
                     ('api-ms-win-crt-runtime-l1-1-0.dll',))
    report = setup._decoder_imports(raw, python_dll='python3.dll')
    assert report['python_runtime'] == 'python3.dll'
    assert report['sha256'] == sha(raw)
    assert report['imports'] == ['kernel32.dll', 'python3.dll', 'vcruntime140.dll']
    assert report['delay_imports'] == ['api-ms-win-crt-runtime-l1-1-0.dll']
    assert report['msvcp_dependency'] is False
    with pytest.raises(ValueError, match='must import python311.dll'):
        setup._decoder_imports(raw)


@pytest.mark.parametrize('python_dll,imports,delayed', [
    ('python3.dll', ('python311.dll',), ()),
    ('python3.dll', ('python310.dll',), ()),
    ('python311.dll', ('python3.dll',), ()),
    ('python311.dll', (), ()),
    ('python3.dll', ('python3.dll', 'python311.dll'), ()),
    ('python311.dll', ('python311.dll',), ('python3.dll',)),
    ('python3.dll', ('python3.dll',), ('MSVCP140.dll',)),
    ('python3.dll', ('python3.dll',), ('foreign-helper.dll',)),
])
def test_decoder_rejects_swapped_mixed_and_unapproved_abi_imports(python_dll, imports, delayed):
    with pytest.raises(ValueError):
        setup._decoder_imports(decoder_pe(imports, delayed), python_dll=python_dll)


@pytest.mark.parametrize('python_dll', ['python.dll', 'python312.dll', '../python3.dll'])
def test_decoder_abi_selection_cannot_admit_another_python_dll(python_dll):
    with pytest.raises(ValueError, match='unknown Python ABI contract'):
        setup._decoder_imports(decoder_pe(), python_dll=python_dll)


@pytest.mark.parametrize('wrong_member', [
    'zstandard/backend_c.cp311-win_amd64.pyd',
    'zstandard/_cffi.cp311-win_amd64.pyd',
])
def test_decoder_extraction_binds_each_native_member_to_its_python_abi(
        tmp_path, monkeypatch, wrong_member):
    wheel = tmp_path / 'decoder.whl'
    expected = {
        'zstandard/backend_c.cp311-win_amd64.pyd': 'python311.dll',
        'zstandard/_cffi.cp311-win_amd64.pyd': 'python3.dll',
    }
    with ZipFile(wheel, 'w') as archive:
        archive.writestr('zstandard/__init__.py', '# Nonexecuted synthetic fixture.\n')
        for member, library in expected.items():
            if member == wrong_member:
                library = 'python3.dll' if library == 'python311.dll' else 'python311.dll'
            archive.writestr(member, decoder_pe((library, 'KERNEL32.dll')))
    monkeypatch.setattr(setup, 'DECODER', dict(
        name=wheel.name, size=wheel.stat().st_size, sha256=sha(wheel.read_bytes())))
    destination = tmp_path / 'decoder'
    destination.mkdir()
    with pytest.raises(ValueError, match=re.escape(wrong_member) + '.*must import'):
        setup._extract_decoder(wheel, destination, verifier)
    assert not (destination / wrong_member).exists()


@pytest.fixture
def core(tmp_path, monkeypatch):
    wheels = tmp_path / 'wheels'
    wheels.mkdir()
    dep = wheels / 'fixture-1.0-py3-none-any.whl'
    with ZipFile(dep, 'w') as archive:
        archive.writestr('fixture-1.0.dist-info/METADATA',
                         'Metadata-Version: 2.3\nName: fixture\nVersion: 1.0\n')
    app = tmp_path / 'universal_research_library-1.0-py3-none-any.whl'
    with ZipFile(app, 'w') as archive:
        archive.writestr('universal_research_library-1.0.dist-info/METADATA',
                         'Metadata-Version: 2.3\nName: universal-research-library\nVersion: 1.0\nRequires-Dist: fixture==1.0\n')
        archive.writestr('carr_library/__main__.py', "print('public synthetic fixture')\n")
        archive.writestr('carr_library/native_runtime.py', '# synthetic inventory only\n')
        archive.writestr('carr_library/native_checks.py', '# synthetic inventory only\n')
    lock = tmp_path / 'synthetic.lock'
    lock.write_text('fixture==1.0 --hash=sha256:' + sha(dep.read_bytes()) + '\n')
    root = tmp_path / 'core with spaces Ω'
    builder.build_bundle(app, wheels, lock, root)
    (root / 'runtime').mkdir()
    (root / 'runtime/python.exe').write_bytes(b'PUBLIC NONEXECUTABLE PYTHON SENTINEL')
    value = json.loads((root / 'bundle-manifest.json').read_bytes())
    value.update(bundled_python=True, source_commit='a' * 40, source_tree='b' * 40)
    raw = seal(root, value)
    local = tmp_path / 'user-local'
    local.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(setup, '_require_windows', lambda *args: None)
    def synthetic_shortcut(target, value, work, verifier):
        # This explicit source-test double does not claim COM execution.
        path = work / 'public-nonexecuted-shortcut.lnk'
        path.write_bytes(b'\x4c\0\0\0' + bytes.fromhex('0114020000000000c000000000000046') + b'\0' * 56)
        return path

    monkeypatch.setattr(setup, '_shortcut', synthetic_shortcut)
    return SimpleNamespace(root=root, value=value, raw=raw, local=local, tmp=tmp_path)


def test_real_builder_seals_only_setup_source_and_transfer_gate_stays_closed(core):
    _, raw, value = setup._bundle(core.root)
    assert raw == core.raw
    assert all('tools/native-setup/' + name in value['files'] for name in setup.SETUP_FILES)
    assert not any(name.startswith('native-runtime/') for name in value['files'])
    delivery._require_transferable_runtime_inventory(value)
    with pytest.raises(ValueError, match='distribution clearance'):
        delivery._require_transferable_runtime_inventory(dict(value, bundled_native_runtime=True))


@pytest.mark.parametrize('arguments,answer', [([], None), (['--interactive'], 'NO'), (['--interactive'], '')])
def test_plan_or_refusal_creates_no_cache_process_or_program(core, monkeypatch, arguments, answer):
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('A declined plan must not download.'))
    monkeypatch.setattr(setup, '_run_owned', lambda *a, **k: pytest.fail('A declined plan must not execute.'))
    if answer is not None:
        monkeypatch.setattr('builtins.input', lambda _: answer)
    assert setup.main(['--bundle', str(core.root), *arguments]) == 0
    assert list(core.local.iterdir()) == []
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw


def test_changed_helper_is_rejected_before_download_or_execution(core, monkeypatch):
    helper = core.root / 'tools/native-setup/add_native_runtime.py'
    helper.write_bytes(helper.read_bytes() + b'\n# changed\n')
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('Tampered source must not download.'))
    assert setup.main(['--bundle', str(core.root), '--download']) == 1
    assert list(core.local.iterdir()) == []


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    data = b'public synthetic download\x00'
    record = dict(name='fixture.bin', url='https://files.pythonhosted.org/exact-input',
                  size=len(data), sha256=sha(data))
    cache = tmp_path / 'cache'
    cache.mkdir()
    requests = []

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return record['url']

    class Opener:
        def open(self, request, *, timeout):
            requests.append((request, timeout))
            return Response(data)

    monkeypatch.setattr(setup, '_opener', lambda: Opener())
    return SimpleNamespace(data=data, record=record, cache=cache, requests=requests, Response=Response)


def test_exact_download_cached_bytes_and_original_are_retained(downloads):
    target = setup._download(downloads.record, downloads.cache, verifier)
    assert target.read_bytes() == downloads.data
    assert setup._download(downloads.record, downloads.cache, verifier) == target
    assert len(downloads.requests) == 1 and downloads.requests[0][1] == 15
    assert not list(downloads.cache.glob('*.partial'))


@pytest.mark.parametrize('kind', ['wrong-hash', 'overlong', 'redirect', 'cancel'])
def test_failed_download_keeps_foreign_data_and_publishes_nothing(downloads, monkeypatch, kind):
    sentinel = downloads.cache / 'keep.txt'
    sentinel.write_bytes(b'foreign bytes')

    class Response(downloads.Response):
        def geturl(self):
            return 'https://unexpected.example/input' if kind == 'redirect' else downloads.record['url']

        def read1(self, count):
            if kind == 'cancel':
                raise KeyboardInterrupt
            return super().read1(count)

    data = downloads.data + b'extra' if kind == 'overlong' else (
        b'x' * len(downloads.data) if kind == 'wrong-hash' else downloads.data)
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: Response(data)))
    with pytest.raises(KeyboardInterrupt if kind == 'cancel' else ValueError):
        setup._download(downloads.record, downloads.cache, verifier)
    assert sentinel.read_bytes() == b'foreign bytes'
    assert sorted(p.name for p in downloads.cache.iterdir()) == ['keep.txt']


def test_network_retry_is_bounded_and_can_resume_after_transient_failure(downloads, monkeypatch):
    calls = []

    def open(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1:
            raise urllib.error.URLError('synthetic transient connection failure')
        return downloads.Response(downloads.data)

    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=open))
    assert setup._download(downloads.record, downloads.cache, verifier).read_bytes() == downloads.data
    assert len(calls) == 2
    assert not list(downloads.cache.glob('*.partial'))


def test_slow_drip_cannot_hide_overall_download_deadline(downloads, monkeypatch):
    clock = [0.0]
    reads = []
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])

    class Response(downloads.Response):
        def read(self, count):
            pytest.fail('Aggregating HTTP reads must not hide a slow-drip peer.')

        def read1(self, count):
            reads.append(count)
            clock[0] += setup.DOWNLOAD_SECONDS + 1
            return super().read1(1)

    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: Response(downloads.data)))
    with pytest.raises(TimeoutError):
        setup._download(downloads.record, downloads.cache, verifier)
    assert len(reads) == 1 and not list(downloads.cache.iterdir())


def test_atomic_receipt_failure_leaves_no_partial_final_and_no_foreign_overwrite(tmp_path, monkeypatch):
    target = tmp_path / 'receipt.json'
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'fsync', lambda _: (_ for _ in ()).throw(OSError('synthetic disk full')))
        with pytest.raises(OSError):
            setup._write_json(target, {'complete': True})
    assert not list(tmp_path.iterdir())
    target.write_bytes(b'foreign receipt')
    with pytest.raises(FileExistsError):
        setup._write_json(target, {'complete': True})
    assert target.read_bytes() == b'foreign receipt'
    assert sorted(p.name for p in tmp_path.iterdir()) == ['receipt.json']


@pytest.fixture
def synthetic_native(core, monkeypatch):
    from carr_library import native_runtime as native
    binary = bytearray(134)
    binary[:2] = b'MZ'
    struct.pack_into('<I', binary, 60, 128)
    binary[128:] = b'PE\x00\x00\x64\x86'
    contents = {'Library/bin/' + name: bytes(binary) for name in native.DLLS}
    contents.update({'info/licenses/' + name: b'Synthetic public license\n'
                     for name in ('LICENSE.TXT', 'LICENSE.RTF', 'LICENSE.DOCX')})
    selected = {name: dict(destination=('bin/' + Path(name).name if name.startswith('Library/')
                                       else 'licenses/' + Path(name).name), size=len(data), sha256=sha(data))
                for name, data in contents.items()}
    archive = core.tmp / 'native.conda'
    tar_bytes = io.BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode='w') as tar:
        for name, data in contents.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    with ZipFile(archive, 'w') as zip:
        zip.writestr('pkg-synthetic.tar.zst', zstandard.ZstdCompressor().compress(tar_bytes.getvalue()))
    lock = dict(schema=1, use_scope='private-local-installation', selected_original_files=selected,
                package=dict(url='https://conda.anaconda.org/synthetic', size=archive.stat().st_size,
                             sha256=sha(archive.read_bytes())))
    raw_lock = json.dumps(lock).encode()
    helpers = core.root / 'tools/native-setup'
    (helpers / 'native-runtime/source-lock.json').write_bytes(raw_lock)
    monkeypatch.setattr(setup, 'NATIVE_LOCK_SHA256', sha(raw_lock))
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', sha(raw_lock))
    monkeypatch.setattr(native, 'DLLS', {name: (len(binary), sha(binary)) for name in native.DLLS})
    host = {'vcruntime140.dll': b'public host fixture', 'vcruntime140_1.dll': b'public host fixture 2'}
    for name, data in host.items():
        (core.root / 'runtime' / name).write_bytes(data)
    monkeypatch.setattr(native, 'HOST_DLLS', {name: sha(data) for name, data in host.items()})
    decoder = core.tmp / 'decoder.whl'
    with ZipFile(decoder, 'w') as zip:
        zip.writestr('zstandard/__init__.py', '# public nonexecuted decoder fixture\n')
        zip.writestr('zstandard/backend_c.cp311-win_amd64.pyd', decoder_pe())
        zip.writestr('zstandard/_cffi.cp311-win_amd64.pyd',
                     decoder_pe(('python3.dll', 'VCRUNTIME140.dll', 'KERNEL32.dll')))
        zip.writestr('zstandard-0.25.0.dist-info/licenses/LICENSE', 'Public synthetic license')
    monkeypatch.setattr(setup, 'DECODER', dict(name=decoder.name, url='https://files.pythonhosted.org/synthetic',
                                             size=decoder.stat().st_size, sha256=sha(decoder.read_bytes())))
    core.raw = seal(core.root, core.value)
    commands = []

    def run(command, *, cwd, log, timeout=1800):
        commands.append(list(map(str, command)))
        log.write_text('Source test: explicit native-process double, not Windows execution.\n')
        if any(str(arg).endswith('prepare_native_runtime.py') for arg in command):
            prepare = load('prepare_native_runtime', helpers)
            prepare.prepare(archive, Path(command[-1]))
        else:
            target = Path(cwd)
            (target / '.venv/Scripts').mkdir(parents=True)
            (target / '.venv/Scripts/python.exe').write_bytes(b'NONEXECUTABLE INSTALLED FIXTURE')
            (target / '.venv/.installation-complete').touch()

    monkeypatch.setattr(setup, '_run_owned', run)
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('Retained-input mode must stay offline.'))
    return SimpleNamespace(core=core, archive=archive, decoder=decoder, commands=commands)


def install_arguments(fixture, output, report=None):
    args = ['--bundle', str(fixture.core.root), '--download', '--output', str(output),
            '--native-archive', str(fixture.archive), '--decoder-wheel', str(fixture.decoder)]
    if report:
        args += ['--report', str(report)]
    return args


def test_existing_prepare_attach_and_install_composition_preserves_source_and_data(synthetic_native):
    fixture = synthetic_native
    core = fixture.core
    data = core.local / 'Universal Research Library'
    data.mkdir()
    (data / 'keep.bin').write_bytes(b'owned library bytes\x00')
    output = core.tmp / 'new program'
    report = core.tmp / 'setup.json'
    assert setup.main(install_arguments(fixture, output, report)) == 0
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw
    assert (data / 'keep.bin').read_bytes() == b'owned library bytes\x00'
    actual = json.loads((output / 'bundle-manifest.json').read_bytes())
    assert actual['bundled_native_runtime'] is True
    assert {k: v for k, v in actual['files'].items() if not k.startswith('native-runtime/')} == core.value['files']
    assert len(fixture.commands) == 2 and fixture.commands[-1][-1] == str(output / 'install_windows.py')
    assert setup._installed(core.root, core.raw, core.value, verifier) == output
    assert json.loads(report.read_bytes())['original_bundle_unchanged'] is True
    assert json.loads(report.read_bytes())['nvda'] == 'NOT_RUN'
    decoder_report = json.loads(report.read_bytes())['setup_decoder_pe']
    assert len(decoder_report) == 2
    assert decoder_report['zstandard/backend_c.cp311-win_amd64.pyd']['python_runtime'] == 'python311.dll'
    assert decoder_report['zstandard/_cffi.cp311-win_amd64.pyd']['python_runtime'] == 'python3.dll'
    assert json.loads(report.read_bytes())['shortcut_status'] == 'PASS'
    assert json.loads(report.read_bytes())['shortcut_created'] is True
    with pytest.raises(ValueError, match='distribution clearance'):
        delivery._require_transferable_runtime_inventory(actual)


def test_installer_failure_retains_owned_program_and_never_advertises_ready(synthetic_native, monkeypatch):
    fixture, core = synthetic_native, synthetic_native.core
    original = setup._run_owned

    def fail_install(command, **kwargs):
        if str(command[-1]).endswith('install_windows.py'):
            raise RuntimeError('synthetic actual-installer failure')
        original(command, **kwargs)

    monkeypatch.setattr(setup, '_run_owned', fail_install)
    output = core.tmp / 'failed program'
    report = core.tmp / 'must-not-exist.json'
    assert setup.main(install_arguments(fixture, output, report)) == 1
    assert output.is_dir() and not (output / '.venv/.installation-complete').exists()
    assert not setup._state_path(core.raw).exists() and not report.exists()
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw


def test_retry_after_removed_old_program_preserves_historical_receipt(synthetic_native):
    fixture, core = synthetic_native, synthetic_native.core
    first, second = core.tmp / 'first', core.tmp / 'second'
    assert setup.main(install_arguments(fixture, first)) == 0
    state = setup._state_path(core.raw)
    old = state.read_bytes()
    shutil.rmtree(first)  # Explicit user removal, not a setup side effect.
    assert setup.main(install_arguments(fixture, second)) == 0
    assert setup._installed(core.root, core.raw, core.value, verifier) == second
    assert [p.read_bytes() for p in state.parent.glob('*.retained-*.json')] == [old]


def test_forwarding_ignores_partial_source_environment(synthetic_native, monkeypatch):
    fixture, core = synthetic_native, synthetic_native.core
    target = core.tmp / 'installed'
    assert setup.main(install_arguments(fixture, target)) == 0
    (core.root / '.venv/Scripts').mkdir(parents=True)
    (core.root / '.venv/Scripts/python.exe').write_bytes(b'never execute partial source environment')
    calls = []
    monkeypatch.setattr(setup, '_forward', lambda *args: calls.append(args) or 0)
    assert setup.main(['--bundle', str(core.root), '--forward', 'launch', '--', '--self-test']) == 0
    assert calls == [(target, 'launch', ['--', '--self-test'])]


def test_forward_child_matches_existing_model_and_ocr_launch_contract(tmp_path, monkeypatch):
    target = tmp_path / 'actual target'
    (target / 'models').mkdir(parents=True)
    (target / 'models/minilm-manifest.json').write_bytes(b'{}')
    (target / 'ocr').mkdir()
    (target / 'ocr/ocr-manifest.json').write_bytes(b'{}')
    calls = []
    monkeypatch.setenv('CARR_PROGRAM_DIR', 'unrelated original source')
    monkeypatch.setenv('CARR_FFMPEG', 'explicit retained user audio choice')
    monkeypatch.setattr(setup.subprocess, 'call', lambda *a, **k: calls.append((a, k)) or 0)
    assert setup._forward(target, 'launch', ['--', '--self-test']) == 0
    command, kwargs = calls[0][0][0], calls[0][1]
    assert command[-1] == '--self-test' and '--' not in command
    assert command[command.index('--model-dir') + 1] == str(target / 'models/minilm')
    assert kwargs['env']['CARR_PROGRAM_DIR'] == str(target)
    assert kwargs['env']['CARR_OCR_DIR'] == str(target / 'ocr')
    assert kwargs['env']['CARR_FFMPEG'] == 'explicit retained user audio choice'


@pytest.mark.parametrize('mode', ['launcher-check', 'self-test', 'check-installation'])
def test_native_diagnostic_does_not_install_without_receipt(core, monkeypatch, mode):
    monkeypatch.setattr(setup, '_install', lambda *a: pytest.fail('A diagnostic must not install.'))
    assert setup.main(['--bundle', str(core.root), '--native-launcher', mode]) == 10
    assert not list(core.local.iterdir())


def test_native_diagnostic_invalid_receipt_is_not_readiness(core):
    path = setup._state_path(core.raw)
    path.parent.mkdir(parents=True)
    path.write_text('{}')
    assert setup.main(['--bundle', str(core.root), '--native-launcher', 'launcher-check']) == 5
    assert path.read_text() == '{}'


@pytest.mark.parametrize('launcher', ['Install.cmd', 'ResearchLibrary.cmd', 'CheckInstallation.cmd', 'SetupLocalAudio.cmd'])
def test_shipped_loader_rejects_an_unsealed_extra_helper_before_its_first_instruction(core, launcher):
    # The generic verifier intentionally tolerates extra non-runtime files.
    # A launcher must explicitly admit its executable helper, not just verify
    # every listed file and then execute an additional unlisted path.
    relative = 'tools/native-setup/setup_local_native.py'
    value = json.loads(core.raw)
    value['files'].pop(relative)
    (core.root / 'bundle-manifest.json').write_text(json.dumps(value), encoding='utf-8')
    witness = core.tmp / ('must-not-execute-' + launcher + '.txt')
    (core.root / relative).write_text(
        'from pathlib import Path\nPath(' + repr(str(witness)) + ').write_text("UNSEALED CODE RAN")\n',
        encoding='utf-8')
    verifier.verify(core.root)
    cmd = (ROOT / 'packaging' / launcher).read_text(encoding='utf-8')
    code = re.search(r'-c "([^"]+)" "%~dp0\."', cmd).group(1)
    result = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(core.root), '--download'],
                            input='', capture_output=True, text=True, timeout=30)
    assert result.returncode != 0, (result.stdout, result.stderr)
    assert not witness.exists()


def test_verified_reuse_writes_a_new_report_without_claiming_reinstallation(synthetic_native):
    fixture, core = synthetic_native, synthetic_native.core
    target = core.tmp / 'existing complete program'
    assert setup.main(install_arguments(fixture, target)) == 0
    report = core.tmp / 'verified-reuse.json'
    assert setup.main(['--bundle', str(core.root), '--download', '--output', str(target),
                       '--report', str(report)]) == 0
    result = json.loads(report.read_bytes())
    assert result['status'] == 'PASS' and result['already_installed'] is True
    assert result['installed_root'] == str(target)
    assert result['base_manifest_sha256'] == sha(core.raw)
    assert result['derived_manifest_sha256'] == sha((target / 'bundle-manifest.json').read_bytes())
    assert result['native_preparation'] == result['offline_install'] == 'NOT_RUN_EXISTING_INSTALL'
    assert result['launch_probe'] == result['nvda'] == 'NOT_RUN'
    assert len(fixture.commands) == 2
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw


def test_reuse_never_substitutes_an_existing_program_for_a_different_explicit_output(synthetic_native):
    fixture, core = synthetic_native, synthetic_native.core
    target, requested = core.tmp / 'existing program', core.tmp / 'explicit different program'
    assert setup.main(install_arguments(fixture, target)) == 0
    original_receipt = setup._state_path(core.raw).read_bytes()
    report = core.tmp / 'must-not-claim-fresh-install.json'
    assert setup.main(install_arguments(fixture, requested, report)) == 1
    assert not requested.exists() and not report.exists()
    assert setup._state_path(core.raw).read_bytes() == original_receipt
    assert len(fixture.commands) == 2


@pytest.fixture
def shortcut_job(tmp_path, monkeypatch):
    """Public synthetic link bytes and explicit process double; no COM claim."""
    target, work = tmp_path / 'Target Україна', tmp_path / 'shortcut logs'
    target.mkdir()
    work.mkdir()
    (target / 'ResearchLibrary.exe').write_bytes(b'PUBLIC NONEXECUTABLE LAUNCHER FIXTURE')
    monkeypatch.setenv('APPDATA', str(tmp_path / 'roaming'))
    monkeypatch.setenv('SystemRoot', str(tmp_path / 'synthetic Windows'))
    value = {'source_commit': 'c' * 40}
    folder = tmp_path / 'roaming/Microsoft/Windows/Start Menu/Programs'
    raw = b'\x4c\0\0\0' + bytes.fromhex('0114020000000000c000000000000046') + b'\0' * 56
    calls = []

    def run(command, *, cwd, log, timeout):
        path = Path(cwd) / 'Resonance.lnk'
        assert not path.exists(), 'COM must receive a nonexistent private shortcut path.'
        calls.append((list(command), Path(cwd)))
        path.write_bytes(raw)
        log.write_text('Source-only synthetic shortcut producer; actual COM is a separate Windows gate.\n')

    monkeypatch.setattr(setup, '_run_owned', run)
    return SimpleNamespace(target=target, work=work, value=value, folder=folder,
                           raw=raw, calls=calls, run=run)


def test_shortcut_stages_a_new_link_and_preserves_a_preexisting_user_shortcut(shortcut_job):
    fixture = shortcut_job
    fixture.folder.mkdir(parents=True)
    foreign = fixture.folder / ('Резонанс — Resonance (' + 'c' * 12 + ').lnk')
    foreign.write_bytes(b'preexisting user shortcut')
    result = setup._shortcut(fixture.target, fixture.value, fixture.work, verifier)
    assert result is not None and result != foreign
    assert result.read_bytes() == fixture.raw
    assert foreign.read_bytes() == b'preexisting user shortcut'
    assert len(fixture.calls) == 1
    assert not list(fixture.folder.glob('.resonance-shortcut-*'))
    assert set(fixture.folder.iterdir()) == {result, foreign}


def test_shortcut_publication_race_never_replaces_the_competing_link(shortcut_job, monkeypatch, capsys):
    fixture = shortcut_job
    final = fixture.folder / ('Резонанс — Resonance (' + 'c' * 12 + ').lnk')

    def raced(*args, **kwargs):
        fixture.run(*args, **kwargs)
        final.write_bytes(b'competing user shortcut')

    monkeypatch.setattr(setup, '_run_owned', raced)
    assert setup._shortcut(fixture.target, fixture.value, fixture.work, verifier) is None
    assert final.read_bytes() == b'competing user shortcut'
    assert set(fixture.folder.iterdir()) == {final}
    assert 'Start menu shortcut was not created' in capsys.readouterr().err


def test_failed_shortcut_creation_leaves_no_empty_final_link(shortcut_job, monkeypatch, capsys):
    fixture = shortcut_job

    def failed(*args, **kwargs):
        raise RuntimeError('synthetic COM failure')

    monkeypatch.setattr(setup, '_run_owned', failed)
    assert setup._shortcut(fixture.target, fixture.value, fixture.work, verifier) is None
    assert not list(fixture.folder.iterdir())
    assert 'synthetic COM failure' in capsys.readouterr().err


def test_shortcut_producer_rejects_an_empty_or_wrong_class_link(tmp_path):
    path = tmp_path / 'bad.lnk'
    for raw in (b'', b'x' * 76):
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            setup._shortcut_bytes(path, verifier)


@pytest.mark.parametrize('field,value', [
    ('target', 'another-program.exe'),
    ('working_directory', 'another-program-folder'),
    ('arguments', '--unexpected'),
    ('window_style', 7),
    ('window_style', True),
])
def test_native_shortcut_probe_rejects_wrong_target_context_or_activation(tmp_path, field, value):
    probe = load('windows_shortcut_smoke', ROOT / 'scripts')
    record = dict(target=str(tmp_path / 'ResearchLibrary.exe'), working_directory=str(tmp_path),
                  arguments='', window_style=1)
    assert probe.admit_readback(record, tmp_path) == record
    record[field] = value
    with pytest.raises(ValueError):
        probe.admit_readback(record, tmp_path)


def test_native_shortcut_probe_report_publication_preserves_foreign_report(tmp_path):
    probe = load('windows_shortcut_smoke', ROOT / 'scripts')
    path = tmp_path / 'existing-shortcut-report.json'
    path.write_bytes(b'foreign evidence')
    with pytest.raises(FileExistsError):
        probe.write_report(path, {'status': 'PASS'}, verifier)
    assert path.read_bytes() == b'foreign evidence'
    assert list(tmp_path.iterdir()) == [path]


def test_failed_shortcut_is_not_ready_and_default_retry_uses_a_fresh_preserved_program(
        synthetic_native, monkeypatch, capsys):
    fixture, core = synthetic_native, synthetic_native.core
    data = core.local / 'Universal Research Library'
    data.mkdir()
    (data / 'keep.txt').write_bytes(b'owned research data must remain unchanged')
    successful_shortcut = setup._shortcut
    monkeypatch.setattr(setup, '_shortcut', lambda *args: None)
    report = core.tmp / 'setup-after-retry.json'
    arguments = ['--bundle', str(core.root), '--download',
                 '--native-archive', str(fixture.archive), '--decoder-wheel', str(fixture.decoder),
                 '--report', str(report)]
    assert setup.main(arguments) == 1
    assert 'Start menu shortcut failed' in capsys.readouterr().err
    assert not setup._state_path(core.raw).exists() and not report.exists()
    assert setup._installed(core.root, core.raw, core.value, verifier) is None
    programs = core.local / 'Programs/Resonance'
    first, = programs.iterdir()
    first_manifest = (first / 'bundle-manifest.json').read_bytes()
    assert (first / '.venv/.installation-complete').is_file()
    assert setup.main(['--bundle', str(core.root), '--native-launcher', 'launcher-check']) == 10
    assert len(fixture.commands) == 2

    monkeypatch.setattr(setup, '_shortcut', successful_shortcut)
    assert setup.main(arguments) == 0
    target = setup._installed(core.root, core.raw, core.value, verifier)
    assert target is not None and target != first
    assert set(programs.iterdir()) == {first, target}
    assert (first / 'bundle-manifest.json').read_bytes() == first_manifest
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw
    assert (data / 'keep.txt').read_bytes() == b'owned research data must remain unchanged'
    result = json.loads(report.read_bytes())
    assert result['status'] == result['shortcut_status'] == 'PASS'
    assert result['shortcut_created'] is True and result.get('already_installed') is not True
    assert result['installed_root'] == str(target)
    assert result['native_preparation'] == result['offline_install'] == 'PASS'
    assert len(fixture.commands) == 4


@pytest.fixture
def unicode_com(monkeypatch):
    """Public synthetic COM vtables exercise ctypes signatures, not Windows."""
    import ctypes
    native = load('windows_shortcuts', ROOT / 'src/carr_library')
    state = SimpleNamespace(native=native, events=[], failures=[], objects=[], callbacks=[],
                            saved={}, fail_at=None, override={}, initialized_result=0)
    invalid = -2147467259  # E_FAIL, a signed 32-bit HRESULT.

    class Interface(ctypes.Structure):
        _fields_ = [('vtable', ctypes.POINTER(ctypes.c_void_p))]

    def event(name, action):
        def call(*args):
            state.events.append(name)
            if state.fail_at == name:
                return invalid
            try:
                return action(*args)
            except BaseException as error:
                state.failures.append(error)
                return invalid
        return call

    def guid(pointer):
        return bytes(ctypes.cast(pointer, ctypes.POINTER(native.GUID)).contents)

    def new_object():
        shell_table, persist_table = (ctypes.c_void_p * 21)(), (ctypes.c_void_p * 9)()
        shell, persist = Interface(shell_table), Interface(persist_table)
        record = {'target': '', 'working_directory': '', 'arguments': '', 'window_style': 0}
        owned = SimpleNamespace(shell=shell, persist=persist, tables=(shell_table, persist_table),
                                shell_releases=0, persist_releases=0, record=record)
        state.objects.append(owned)

        def bind(table, slot, name, arguments, action, result=native.HRESULT):
            callback = native.CALL(result, ctypes.c_void_p, *arguments)(event(name, action))
            state.callbacks.append(callback)
            table[slot] = ctypes.cast(callback, ctypes.c_void_p).value

        def query(this, interface, output):
            assert this == ctypes.addressof(shell)
            assert guid(interface) == bytes(native.IID_PERSIST_FILE)
            output[0] = ctypes.addressof(persist)
            return 0

        def release_shell(this):
            assert this == ctypes.addressof(shell)
            owned.shell_releases += 1
            return 0

        def release_persist(this):
            assert this == ctypes.addressof(persist)
            owned.persist_releases += 1
            return 0

        bind(shell_table, 0, 'QueryInterface',
             [ctypes.POINTER(native.GUID), ctypes.POINTER(ctypes.c_void_p)], query)
        bind(shell_table, 2, 'ReleaseShell', [], release_shell, native.DWORD)
        bind(persist_table, 2, 'ReleasePersist', [], release_persist, native.DWORD)

        def setter(field):
            def set_value(this, value):
                assert this == ctypes.addressof(shell)
                record[field] = value
                return 0
            return set_value

        for slot, name, field in [(20, 'SetPath', 'target'),
                                  (9, 'SetWorkingDirectory', 'working_directory'),
                                  (11, 'SetArguments', 'arguments'),
                                  (7, 'SetDescription', 'description')]:
            bind(shell_table, slot, name, [ctypes.c_wchar_p], setter(field))
        bind(shell_table, 15, 'SetShowCmd', [ctypes.c_int32], setter('window_style'))

        def save(this, name, remember):
            assert this == ctypes.addressof(persist) and remember == 1
            assert not os.path.lexists(name)
            state.saved[name] = {k: v for k, v in record.items() if k != 'description'}
            Path(name).write_bytes(b'SYNTHETIC NON-WINDOWS COM PERSISTENCE FIXTURE')
            return 0

        def read(this, name, mode):
            assert this == ctypes.addressof(persist) and mode == 0x20
            assert Path(name).read_bytes() == b'SYNTHETIC NON-WINDOWS COM PERSISTENCE FIXTURE'
            record.update(state.saved[name])
            record.update(state.override)
            return 0

        bind(persist_table, 6, 'Save', [ctypes.c_wchar_p, native.BOOL], save)
        bind(persist_table, 5, 'Load', [ctypes.c_wchar_p, native.DWORD], read)

        def getter(field):
            def get_value(this, output, length, *extra):
                assert this == ctypes.addressof(shell) and length == native.TEXT_LIMIT
                if field == 'target':
                    assert extra == (None, 4)
                for index, char in enumerate(record[field] + '\0'):
                    output[index] = char
                return 0
            return get_value

        for slot, name, field in [(3, 'GetPath', 'target'),
                                  (8, 'GetWorkingDirectory', 'working_directory'),
                                  (10, 'GetArguments', 'arguments')]:
            arguments = [ctypes.POINTER(ctypes.c_wchar), ctypes.c_int32]
            if field == 'target':
                arguments += [ctypes.c_void_p, native.DWORD]
            bind(shell_table, slot, name, arguments, getter(field))

        def get_style(this, output):
            assert this == ctypes.addressof(shell)
            output[0] = record['window_style']
            return 0

        bind(shell_table, 14, 'GetShowCmd', [ctypes.POINTER(ctypes.c_int32)], get_style)
        return owned

    def initialize(reserved, mode):
        assert reserved is None and mode == 2
        return state.initialized_result

    def create(clsid, outer, flags, interface, output):
        assert guid(clsid) == bytes(native.CLSID_SHELL_LINK)
        assert outer is None and flags == 1 and guid(interface) == bytes(native.IID_SHELL_LINK_W)
        owned = new_object()
        ctypes.cast(output, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(owned.shell)
        return 0

    api = SimpleNamespace(CoInitializeEx=event('Initialize', initialize),
                          CoCreateInstance=event('Create', create),
                          CoUninitialize=lambda: state.events.append('Uninitialize'))
    monkeypatch.setattr(native, '_ole32', lambda: api)
    yield state
    assert not state.failures, 'The synthetic ABI callbacks rejected their ctypes arguments.'


def unicode_shortcut_paths(tmp_path):
    installed = tmp_path / 'Installed Resonance Україна'
    installed.mkdir()
    target = installed / 'ResearchLibrary.exe'
    target.write_bytes(b'PUBLIC NONEXECUTABLE TARGET')
    return tmp_path / 'Резонанс.lnk', target, installed


def test_unicode_com_preserves_the_persisted_paths_and_balances_s_false_initialization(
        unicode_com, tmp_path):
    state = unicode_com
    state.initialized_result = 1  # COM already initialized in the same apartment.
    link, target, installed = unicode_shortcut_paths(tmp_path)
    expected = dict(target=str(target), working_directory=str(installed), arguments='', window_style=1)
    assert state.native.create(link, target, installed) == expected
    assert len(state.objects) == 2, 'A fresh native object must load the persisted link.'
    assert state.saved[str(link)] == expected
    assert state.events.count('Initialize') == state.events.count('Uninitialize') == 2
    assert all(obj.shell_releases == obj.persist_releases == 1 for obj in state.objects)
    assert state.events.index('ReleaseShell') < state.events.index('Load')
    before = link.read_bytes()
    state.events.clear()
    assert state.native.read(link) == expected and link.read_bytes() == before
    assert not {'SetPath', 'SetWorkingDirectory', 'SetArguments', 'Save'} & set(state.events)


@pytest.mark.parametrize('failure', ['SetPath', 'Save', 'Load'])
def test_unicode_com_hresult_failure_releases_every_acquired_interface(
        unicode_com, tmp_path, failure):
    state = unicode_com
    state.fail_at = failure
    with pytest.raises(OSError, match='0x80004005'):
        state.native.create(*unicode_shortcut_paths(tmp_path))
    assert state.events.count('Initialize') == state.events.count('Uninitialize')
    assert all(obj.shell_releases == obj.persist_releases == 1 for obj in state.objects)


@pytest.mark.parametrize('failure,uninitializations,releases', [
    ('Initialize', 0, 0), ('Create', 1, 0), ('QueryInterface', 1, 1),
])
def test_unicode_com_partial_acquisition_releases_only_owned_interfaces(
        unicode_com, tmp_path, failure, uninitializations, releases):
    state = unicode_com
    state.fail_at = failure
    with pytest.raises(OSError, match='0x80004005'):
        state.native.create(*unicode_shortcut_paths(tmp_path))
    assert state.events.count('Uninitialize') == uninitializations
    assert sum(obj.shell_releases for obj in state.objects) == releases
    assert sum(obj.persist_releases for obj in state.objects) == 0


@pytest.mark.parametrize('field,altered', [
    ('target', 'foreign.exe'), ('working_directory', 'foreign-folder'),
    ('arguments', '--foreign-option'), ('window_style', 7),
])
def test_unicode_com_rejects_successful_save_with_wrong_persisted_fields(
        unicode_com, tmp_path, field, altered):
    state = unicode_com
    state.override[field] = altered
    with pytest.raises(ValueError, match='persisted Unicode Shell Link'):
        state.native.create(*unicode_shortcut_paths(tmp_path))
    assert len(state.objects) == 2
    assert all(obj.shell_releases == obj.persist_releases == 1 for obj in state.objects)


def test_unicode_com_existing_private_destination_is_preserved_without_native_calls(unicode_com, tmp_path):
    link, target, installed = unicode_shortcut_paths(tmp_path)
    link.write_bytes(b'preexisting link belongs to another operation')
    with pytest.raises(FileExistsError):
        unicode_com.native.create(link, target, installed)
    assert link.read_bytes() == b'preexisting link belongs to another operation'
    assert not unicode_com.events


def test_shortcut_probe_uses_the_installed_unicode_reader_and_rejects_its_failure(
        tmp_path, monkeypatch):
    probe = load('windows_shortcut_smoke', ROOT / 'scripts')
    installed = tmp_path / 'Installed Resonance Україна'
    link = tmp_path / 'Резонанс.lnk'
    expected = dict(target=str(installed / 'ResearchLibrary.exe'),
                    working_directory=str(installed), arguments='', window_style=1)
    calls = []
    failed = False

    def run(command, **kwargs):
        calls.append((command, kwargs))
        assert command == [str(installed / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
                           '-m', 'carr_library.windows_shortcuts', 'read', '--link', str(link)]
        assert kwargs['cwd'] == installed and kwargs['timeout'] == 30
        assert kwargs['stdin'] == subprocess.DEVNULL and kwargs['capture_output'] is True
        return SimpleNamespace(returncode=1 if failed else 0,
                               stdout=json.dumps(expected, ensure_ascii=False).encode('utf-8'),
                               stderr=b'native HRESULT failure' if failed else b'')

    monkeypatch.setattr(probe.subprocess, 'run', run)
    assert probe.native_readback(link, installed) == expected
    failed = True
    with pytest.raises(ValueError, match='native HRESULT failure'):
        probe.native_readback(link, installed)
    assert len(calls) == 2
