"""Prepared source binding with real files and an explicit compiler double.

No Inno, executable payload, or native Windows installation runs here. The
double writes a labelled byte fixture and exposes changes at the compiler
boundary; all payload, helper, template and receipt admission remains real.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

# Reuse the existing synthetic sealed-bundle fixture without depending on
# pytest's prepend mode; installed checks deliberately use importlib mode.
_fixture_spec = importlib.util.spec_from_file_location(
    'standard_installer_compile_fixtures', Path(__file__).with_name('test_standard_installer.py'))
_fixtures = importlib.util.module_from_spec(_fixture_spec)
_fixture_spec.loader.exec_module(_fixtures)
build, payload = _fixtures.build, _fixtures.payload


@pytest.fixture
def prepared(tmp_path, payload, monkeypatch):
    bundle, manifest_hash = payload
    output = tmp_path / 'prepared source Україна Ω'
    original = build.prepare(bundle, output, manifest_sha256=manifest_hash)
    compiler = tmp_path / 'ISCC.exe'
    compiler.write_bytes(b'Explicit compiler byte fixture; never executed.')
    lock = json.loads((build.HERE / 'toolchain.lock.json').read_bytes())
    toolchain = tmp_path / 'toolchain.json'
    toolchain.write_text(json.dumps({
        'schema': 1, 'version': lock['version'],
        'archive_sha256': lock['sha256'],
        'iscc_sha256': hashlib.sha256(compiler.read_bytes()).hexdigest(),
    }), encoding='utf-8')
    # Select only the builder's platform branch. Path and the actual filesystem
    # validators continue using the real host, including on Linux.
    monkeypatch.setattr(build, 'os', SimpleNamespace(name='nt', path=os.path, fstat=os.fstat))
    state = SimpleNamespace(output=output, original=original, compiler=compiler,
                            toolchain=toolchain, calls=[], after_compile=lambda: None)

    def compiler_double(command, *, check, cwd, timeout, stdin):
        assert command == [str(compiler), '/Qp', str(output / 'ResonanceSetup.iss')]
        assert check is True and cwd == output and timeout == 900
        assert stdin == build.subprocess.DEVNULL
        state.calls.append(command)
        compiled = output / 'compiled'
        compiled.mkdir(exist_ok=True)
        # Record actual input bytes so this double cannot conceal a stale
        # prepared digest by always emitting the same fixture.
        observed = b''.join((output / name).read_bytes() for name in (
            'ResonanceSetup.iss', 'payload/README.txt', 'helpers/maintenance.py'))
        (compiled / 'ResonanceSetup.exe').write_bytes(
            b'NOT AN EXECUTABLE: compiler boundary fixture\n' +
            hashlib.sha256(observed).hexdigest().encode('ascii'))
        state.after_compile()
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(build.subprocess, 'run', compiler_double)
    return state


def compile_prepared(state):
    return build.compile_setup(state.output, iscc=state.compiler,
                               toolchain_receipt=state.toolchain)


def damage(state, kind):
    output = state.output
    if kind == 'template':
        path = output / 'ResonanceSetup.iss'
        path.write_bytes(path.read_bytes() + b'\n; changed after preparation\n')
    elif kind == 'helper':
        (output / 'helpers/maintenance.py').write_bytes(b'changed helper\n')
    elif kind == 'missing-helper':
        (output / 'helpers/cleanup.py').unlink()
    elif kind == 'extra-helper':
        (output / 'helpers/unreviewed.py').write_bytes(b'unreviewed helper\n')
    elif kind == 'payload':
        (output / 'payload/README.txt').write_bytes(b'changed payload\n')
    elif kind == 'missing-payload':
        (output / 'payload/runtime/Lib/os.py').unlink()
    elif kind == 'extra-payload':
        (output / 'payload/unreviewed.txt').write_bytes(b'unreviewed payload\n')
    elif kind == 'manifest':
        path = output / 'payload/bundle-manifest.json'
        path.write_bytes(path.read_bytes() + b' ')
    elif kind in ('source', 'version', 'receipt'):
        path = output / 'setup-build.json'
        record = json.loads(path.read_bytes())
        key, value = {'source': ('source_commit', 'b' * 40),
                      'version': ('application_version', '9.9.9'),
                      'receipt': ('nvda_verified', True)}[kind]
        record[key] = value
        path.write_text(json.dumps(record), encoding='utf-8')
    elif kind == 'compiler':
        state.compiler.write_bytes(b'changed compiler\n')
    elif kind == 'toolchain':
        state.toolchain.write_bytes(b'{}\n')
    else:
        raise AssertionError('Unknown mutation: ' + kind)


def test_unchanged_preparation_binds_actual_output_without_native_acceptance(prepared):
    result = compile_prepared(prepared)
    emitted = json.loads((prepared.output / 'setup-build.json').read_bytes())
    artifact = (prepared.output / 'compiled/ResonanceSetup.exe').read_bytes()
    assert len(prepared.calls) == 1
    assert result == emitted
    assert result['status'] == 'BUILT_NOT_INSTALLED'
    assert result['setup_sha256'] == hashlib.sha256(artifact).hexdigest()
    assert result['setup_bytes'] == len(artifact)
    for key in ('source_commit', 'bundle_manifest_sha256', 'application_version',
                'template_sha256', 'maintenance_sha256', 'managed_upgrade_protocol'):
        assert result[key] == prepared.original[key]
    assert result['authenticode_verified'] is False
    assert result['windows_installation_verified'] is False
    assert result['nvda_verified'] is False


@pytest.mark.parametrize('kind', [
    'template', 'helper', 'missing-helper', 'extra-helper', 'payload',
    'missing-payload', 'extra-payload', 'manifest', 'source', 'version', 'receipt',
])
def test_changed_preparation_refuses_compiler_before_execution(prepared, kind):
    damage(prepared, kind)
    receipt = (prepared.output / 'setup-build.json').read_bytes()
    with pytest.raises((ValueError, FileNotFoundError)):
        compile_prepared(prepared)
    assert prepared.calls == []
    assert not (prepared.output / 'compiled').exists()
    assert (prepared.output / 'setup-build.json').read_bytes() == receipt


@pytest.mark.parametrize('kind', [
    'template', 'helper', 'extra-helper', 'payload', 'extra-payload', 'manifest',
    'receipt', 'compiler', 'toolchain',
])
def test_changes_during_compilation_never_publish_success(prepared, kind):
    def mutate():
        damage(prepared, kind)
        prepared.before_publication = (prepared.output / 'setup-build.json').read_bytes()

    prepared.after_compile = mutate
    with pytest.raises((ValueError, FileNotFoundError)):
        compile_prepared(prepared)
    assert len(prepared.calls) == 1
    assert (prepared.output / 'setup-build.json').read_bytes() == prepared.before_publication
    assert json.loads(prepared.before_publication)['status'] == 'SOURCE_PREPARED'


def test_existing_compiler_output_is_retained_and_never_relabelled(prepared):
    target = prepared.output / 'compiled/ResonanceSetup.exe'
    target.parent.mkdir()
    target.write_bytes(b'existing output from another invocation')
    before = target.read_bytes()
    receipt = (prepared.output / 'setup-build.json').read_bytes()
    with pytest.raises(FileExistsError):
        compile_prepared(prepared)
    assert prepared.calls == []
    assert target.read_bytes() == before
    assert (prepared.output / 'setup-build.json').read_bytes() == receipt


def test_empty_compiler_output_does_not_get_a_built_receipt(prepared):
    prepared.after_compile = lambda: (prepared.output / 'compiled/ResonanceSetup.exe').write_bytes(b'')
    receipt = (prepared.output / 'setup-build.json').read_bytes()
    with pytest.raises(ValueError):
        compile_prepared(prepared)
    assert len(prepared.calls) == 1
    assert (prepared.output / 'setup-build.json').read_bytes() == receipt


@pytest.mark.parametrize('kind', ['overwrite', 'replacement'])
def test_output_changed_during_postcompile_source_checks_has_no_success_receipt(prepared, monkeypatch, kind):
    actual = build._prepared_inputs
    target = prepared.output / 'compiled/ResonanceSetup.exe'
    attempts = []
    receipt = (prepared.output / 'setup-build.json').read_bytes()

    def checked_then_changed(output, raw):
        value = actual(output, raw)
        if target.exists():
            attempts.append(kind)
            changed = b'X' + target.read_bytes()[1:]
            if kind == 'overwrite':
                target.write_bytes(changed)
            else:
                replacement = target.with_name('replacement.bin')
                replacement.write_bytes(changed)
                replacement.replace(target)
        return value

    monkeypatch.setattr(build, '_prepared_inputs', checked_then_changed)
    # Windows refuses the mutation through the held native reader; POSIX
    # detects its changed bytes/identity before allowing receipt publication.
    with pytest.raises((ValueError, PermissionError)):
        compile_prepared(prepared)
    assert attempts == [kind]
    assert len(prepared.calls) == 1
    assert (prepared.output / 'setup-build.json').read_bytes() == receipt
