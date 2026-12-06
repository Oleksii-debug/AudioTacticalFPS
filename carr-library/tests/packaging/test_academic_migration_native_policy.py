"""Admission checks for the native academic probe; no native PASS is inferred."""
import ast
from hashlib import sha256
import importlib.util
import inspect
from pathlib import Path
import sqlite3
import sys
import time
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('academic_migration_native_probe',
    ROOT / 'scripts/windows_managed_academic_migration_smoke.py')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


@pytest.mark.parametrize('platform,isolated,source', (
    ('posix', True, native.SOURCE_A),
    ('nt', False, native.SOURCE_A),
    ('nt', True, '0' * 40),
))
def test_unavailable_or_unreviewed_native_host_refuses_before_loading(tmp_path, monkeypatch,
                                                                    platform, isolated, source):
    # These are source admission values, never a substitute Windows runtime.
    monkeypatch.setattr(native, 'os', SimpleNamespace(name=platform))
    monkeypatch.setattr(native, 'sys', SimpleNamespace(flags=SimpleNamespace(isolated=isolated)))
    monkeypatch.setattr(native, '_load', lambda *args: pytest.fail('Refused input loaded a native helper.'))
    with pytest.raises(RuntimeError, match='isolated Windows host'):
        native.probe(None, None, None, source, '1' * 40, None,
                     tmp_path / 'work', tmp_path / 'report')
    assert not tuple(tmp_path.iterdir())


def test_read_only_native_schema_observation_cannot_create_missing_data(tmp_path):
    database = tmp_path / 'absent.sqlite'
    with pytest.raises(sqlite3.OperationalError):
        native._schema(database)
    assert not database.exists()


def test_installed_child_is_complete_python_before_any_native_launch():
    compile(native.INSTALLED_DATA, 'owned-installed-academic-data', 'exec')


def probe_fragment(nodes, values):
    """Exercise the probe's actual boundary statements, without inventing Inno."""
    definition = ast.parse('def boundary():\n    pass\n').body[0]
    definition.args.args = [ast.arg(arg=name) for name in values]
    definition.body = nodes
    module = ast.fix_missing_locations(ast.Module(body=[definition], type_ignores=[]))
    namespace = dict(vars(native), **values)
    exec(compile(module, str(ROOT / 'scripts/windows_managed_academic_migration_smoke.py'),
                 'exec'), namespace)
    return namespace['boundary'](**values)


@pytest.mark.parametrize('now,maximum,expected', (
    (500, 20, 20), (988, 300, 2), (989, 300, None), (995, 300, None),
))
def test_actual_child_admission_retains_finalization_time(monkeypatch, now, maximum, expected):
    body = ast.parse(inspect.getsource(native.probe)).body[0].body
    remaining = next(node for node in body if isinstance(node, ast.FunctionDef)
                     and node.name == 'remaining')
    call = ast.parse('return remaining(maximum)').body
    monkeypatch.setattr(native, 'time', SimpleNamespace(monotonic=lambda: now))
    if expected is None:
        with pytest.raises(TimeoutError):
            probe_fragment([remaining, *call], dict(deadline=1000, maximum=maximum))
    else:
        assert probe_fragment([remaining, *call], dict(deadline=1000, maximum=maximum)) == expected


@pytest.mark.parametrize('start,host_seconds,cleanup_seconds,accepted', (
    (655, 1, 2, True), (658, 1, 1, True), (658, 1, 3, False),
    (661.938, 0, 0, False),
))
def test_actual_finalization_never_reports_late_pass(
        tmp_path, monkeypatch, start, host_seconds, cleanup_seconds, accepted):
    # Model only entry to the existing finally after all15 native criteria.
    # Run its real host/cleanup ordering and real JSON writes with a controlled
    # clock; this is a source-policy regression, never a Windows qualification.
    clock, events = [start], []
    monkeypatch.setattr(native, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    payload, bootstrap = tmp_path / 'payload.json', tmp_path / 'bootstrap.json'
    payload.write_bytes(b'actual retained payload bytes')
    bootstrap.write_bytes(b'actual retained bootstrap bytes')
    digest = lambda path: sha256(path.read_bytes()).hexdigest()
    host = {'package': {'actual-helper.py': 'reviewed identity'}}
    paths = {'helper': tmp_path / 'actual-helper.py'}
    def inventory(_owners):
        events.append('host')
        clock[0] += host_seconds
        return tmp_path, paths, host
    def delete(reference, binding):
        assert (reference, binding) == ('owned-reference', 'owned-binding')
        events.append('cleanup')
        clock[0] += cleanup_seconds
    anchor = SimpleNamespace(vault=SimpleNamespace(delete=delete),
                             vault_reference='owned-reference', vault_binding='owned-binding')
    values = dict(
        deadline=660, completed=list(native.CRITERIA), completed_operations=True,
        original_error=None, provisioned=True, owners=(), package=tmp_path,
        host_paths=paths, host_before=host, host_digest='verified-host', anchor=anchor,
        wrapper=SimpleNamespace(_host=inventory, _loaded_origins=lambda *args: None),
        managed=SimpleNamespace(sha_file=digest), a_payload=payload, a_digest=digest(payload),
        bootstrap=bootstrap, bootstrap_digest=digest(bootstrap), report=tmp_path,
        source_a=native.SOURCE_A, source_b='b' * 40, record_a={'setup_sha256': 'a'},
        target_report={'setup_sha256': 'b'}, target_digest='target', a_source={}, b_source={},
        source_data={}, before_catalog={}, external_proofs=[])
    body = ast.parse(inspect.getsource(native.probe)).body[0].body
    index = next(i for i, node in enumerate(body) if isinstance(node, ast.Try)
                 and node.finalbody and any(isinstance(item, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == 'identity_error'
                             for target in item.targets) for item in node.finalbody))
    statements = [*body[index].finalbody, *body[index + 1:]]
    if accepted:
        result = probe_fragment(statements, values)
        assert result['status'] == 'PASS' and result['elapsed_seconds'] == clock[0] <= 660
        assert native._json(tmp_path / 'managed-academic-migration.json') == result
    else:
        with pytest.raises(TimeoutError, match='finite owned deadline'):
            probe_fragment(statements, values)
        assert not (tmp_path / 'managed-academic-migration.json').exists()
    assert events == ['host', 'cleanup']
    assert native._json(tmp_path / 'external-host-identity.json')['status'] == 'PASS'
    assert payload.read_bytes() == b'actual retained payload bytes'
    assert bootstrap.read_bytes() == b'actual retained bootstrap bytes'


@pytest.fixture
def actual_source_wheel(tmp_path):
    # Reuse the existing real Git/two-commit/wheel fixture, not a projected
    # verifier or stand-in objects. The fixture package is inert and not run.
    spec = importlib.util.spec_from_file_location('managed_source_wheel_fixture',
        ROOT / 'tests/packaging/test_source_wheel.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    repo, first, second, payload = module.source.__wrapped__(tmp_path)
    return module, repo, first, second, module.wheel(tmp_path, payload)


def test_batched_wheel_retains_exact_historical_source_and_reduces_git_launches(
        actual_source_wheel, tmp_path, monkeypatch):
    module, repo, first, second, wheel = actual_source_wheel
    verifier = module.verifier
    original_git, original_blob = verifier._git, verifier._blob
    expected = verifier.verify_application_wheel(wheel, repo, first)
    commands, actual = [], native._git_read
    def recorded(repository, arguments, *args):
        commands.append(arguments)
        return actual(repository, arguments, *args)
    monkeypatch.setattr(native, '_git_read', recorded)
    result = native._verify_source_wheel(wheel, repo, first, verifier,
                                         time.monotonic() + 60, tmp_path)
    assert result == expected and module.git(repo, 'rev-parse', 'HEAD') == second
    assert sum(args == ('cat-file', '--batch-check') for args in commands) == 1
    assert sum(args == ('cat-file', '--batch') for args in commands) == 1
    # Only the project is read individually; every package/data/license source
    # comparison still runs in the unchanged complete verifier.
    assert sum(args[:2] == ('cat-file', 'blob') for args in commands) == 1
    assert verifier._git is original_git and verifier._blob is original_blob


def test_batch_does_not_relabel_a_stale_wheel_and_restores_verifier(
        actual_source_wheel, tmp_path):
    module, repo, first, second, wheel = actual_source_wheel
    verifier = module.verifier
    original = verifier._git, verifier._blob
    with pytest.raises(ValueError, match='differs from committed source'):
        native._verify_source_wheel(wheel, repo, second, verifier,
                                    time.monotonic() + 60, tmp_path)
    assert (verifier._git, verifier._blob) == original
    assert verifier.verify_application_wheel(wheel, repo, first)['source_commit'] == first


@pytest.mark.parametrize('damage', (
    'missing', 'wrong-kind', 'wrong-identity', 'oversized', 'truncated', 'changed-bytes', 'extra',
))
def test_fresh_git_batch_refuses_incomplete_or_changed_objects(
        actual_source_wheel, tmp_path, monkeypatch, damage):
    module, repo, first, _, _ = actual_source_wheel
    entries = module.verifier._tree(repo, first)
    identity = entries['carr-library/LICENSE'][2]
    original = native._git_read
    def damaged(repository, arguments, *args):
        raw = original(repository, arguments, *args)
        if arguments == ('cat-file', '--batch-check'):
            if damage == 'missing': return b''
            if damage == 'wrong-kind': return raw.replace(b' blob ', b' tree ', 1)
            if damage == 'wrong-identity': return b'0' * 40 + raw[40:]
            if damage == 'oversized': return identity.encode() + b' blob 1048577\n'
        if arguments == ('cat-file', '--batch'):
            if damage == 'truncated': return raw[:-2]
            if damage == 'changed-bytes':
                boundary = raw.index(b'\n') + 1
                return raw[:boundary] + bytes([raw[boundary] ^ 1]) + raw[boundary + 1:]
            if damage == 'extra': return raw + b'not another requested object\n'
        return raw
    monkeypatch.setattr(native, '_git_read', damaged)
    with pytest.raises(ValueError, match='source|Source'):
        native._source_objects(repo, [identity], 1024**2, time.monotonic() + 60, tmp_path)


@pytest.mark.parametrize('failure', ('output-limit', 'deadline'))
def test_git_reader_settles_its_actual_child_on_limit_or_timeout(tmp_path, monkeypatch, failure):
    processes, actual = [], native.start_owned_process
    program = ('import os,time;os.write(1,b"x"*65536);time.sleep(60)'
               if failure == 'output-limit' else 'import time;time.sleep(60)')
    def launched(_command, **kwargs):
        process = actual([sys.executable, '-I', '-B', '-c', program], **kwargs)
        processes.append(process)
        return process
    monkeypatch.setattr(native, 'start_owned_process', launched)
    deadline = time.monotonic() + (30 if failure == 'output-limit' else 11.2)
    expected = ValueError if failure == 'output-limit' else TimeoutError
    with pytest.raises(expected, match='byte bound|finite deadline'):
        native._git_read(tmp_path, ('unused-test-argument',), b'', 128, deadline, tmp_path)
    assert len(processes) == 1 and processes[0].poll() is not None
    assert processes[0]._carr_family_quiescent is True
    assert not list(tmp_path.iterdir())
