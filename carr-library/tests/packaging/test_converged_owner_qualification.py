"""Finite successor admission uses real Git identity and frozen case populations."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess

import pytest


REPOSITORY = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    'converged_owner_qualification', REPOSITORY / '.github/scripts/run_converged_owner_cohort.py')
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)
H = M.load_historical()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def finite_plan():
    modules = dict.fromkeys(H.MODULES, blob(b'pass\n'))
    nodes = {module: [module + '::test_current_contract'] for module in modules}
    for node in H.EXPECTED_SKIPS:
        nodes[node.split('::')[0]].append(node)
    nodes = {module: sorted(values) for module, values in nodes.items()}
    production = {path: {'blob': blob(b'pass\n'), 'bytes': 5,
                         'sha256': hashlib.sha256(b'pass\n').hexdigest()}
                  for path in ('carr-library/src/carr_library/__init__.py',
                               'carr-library/bootstrap/__init__.py')}
    pins = {path: row['blob'] for path, row in production.items()}
    pins.update({'carr-library/' + module: digest for module, digest in modules.items()})
    pins.update(dict.fromkeys((M.SELF, M.HISTORICAL, 'carr-library/scripts/ci_check.py',
                              '.github/workflows/resonance-owner-install.yml',
                              'carr-library/packaging/install_windows.py',
                              'carr-library/packaging/source_wheel.py'), blob(b'pass\n')))
    return {
        'schema': 'resonance.converged-owner-inventory/1', 'platform': 'win32', 'python': '3.11',
        'parents': [M.RECEIVER, M.CANONICAL], 'module_blobs': modules, 'module_nodes': nodes,
        'cohort_cases': sum(map(len, nodes.values())), 'expected_skips': H.EXPECTED_SKIPS,
        'production_count': 2, 'production_python_count': 2, 'installed_python_files': 2,
        'wheel_payload_files': 2, 'production_files': production, 'source_pins': pins,
        'collection': {'platform': 'linux', 'acceptance': 'NOT_RUN'},
    }


def validate(plan):
    configuration = M.SuccessorConfiguration.__new__(M.SuccessorConfiguration)
    configuration.plan = plan
    configuration.historical = H
    configuration.validate()
    return configuration


def test_complete_frozen_successor_keeps_all_canonical_modules_and_exact_cases():
    plan = finite_plan()
    configuration = validate(plan)
    assert set(configuration.modules) == set(H.MODULES)
    assert len(configuration.modules) == 69
    assert configuration.nodes == sorted(node for nodes in plan['module_nodes'].values() for node in nodes)
    assert configuration.cohort_cases == 75


@pytest.mark.parametrize('change', ['missing-module', 'extra-module', 'duplicate-node', 'foreign-node',
                                  'new-skip', 'missing-skip', 'count', 'parents', 'pin', 'execution-claim'])
def test_successor_inventory_cannot_replace_or_shrink_its_reviewed_population(change):
    plan = copy.deepcopy(finite_plan())
    first = next(iter(plan['module_blobs']))
    if change == 'missing-module':
        plan['module_blobs'].pop(first)
    elif change == 'extra-module':
        plan['module_blobs']['tests/unreviewed.py'] = '0' * 40
    elif change == 'duplicate-node':
        plan['module_nodes'][first] *= 2
    elif change == 'foreign-node':
        plan['module_nodes'][first] = ['tests/unreviewed.py::test_other']
    elif change == 'new-skip':
        plan['expected_skips']['tests/unreviewed.py::test_other'] = 'not implemented'
    elif change == 'missing-skip':
        plan['expected_skips'].pop(next(iter(plan['expected_skips'])))
    elif change == 'count':
        plan['cohort_cases'] -= 1
    elif change == 'parents':
        plan['parents'].reverse()
    elif change == 'pin':
        plan['source_pins']['carr-library/' + first] = '0' * 40
    else:
        plan['collection']['acceptance'] = 'PASS'
    with pytest.raises(AssertionError):
        validate(plan)


@pytest.fixture
def committed_successor(tmp_path, monkeypatch):
    root = tmp_path / 'synthetic-repository'
    root.mkdir()
    project = root / 'carr-library'
    plan = finite_plan()
    for relative in plan['source_pins']:
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'pass\n')
    inventory = root / M.INVENTORY
    inventory.write_bytes(H.json_bytes(plan))
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    # Share only read-only object lookup; this tiny repository owns its refs/index.
    common = subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=REPOSITORY,
                                     text=True).strip()
    common = (REPOSITORY / common).resolve()
    (root / '.git/objects/info/alternates').write_text((common / 'objects').as_posix() + '\n', encoding='utf-8')
    # The fixture needs these two exact objects, not the partial clone's older history.
    (root / '.git/shallow').write_text('\n'.join(plan['parents']) + '\n', encoding='ascii')
    environment = dict(os.environ, GIT_AUTHOR_NAME='Qualification Fixture',
                       GIT_AUTHOR_EMAIL='fixture@example.invalid', GIT_COMMITTER_NAME='Qualification Fixture',
                       GIT_COMMITTER_EMAIL='fixture@example.invalid')

    def commit(parents=None):
        subprocess.run(['git', 'add', '--all'], cwd=root, env=environment, check=True)
        tree = subprocess.check_output(['git', 'write-tree'], cwd=root, env=environment, text=True).strip()
        command = ['git', 'commit-tree', tree, '-m', 'Synthetic source inventory']
        for parent in (plan['parents'] if parents is None else parents):
            command.extend(('-p', parent))
        head = subprocess.check_output(command, cwd=root, env=environment, text=True).strip()
        subprocess.run(['git', 'update-ref', 'HEAD', head], cwd=root, env=environment, check=True)
        monkeypatch.setenv('GITHUB_SHA', head)
        return head

    commit()
    return root, project, M.SuccessorConfiguration(project, H), commit


def test_exact_source_binding_is_retained_and_rechecked_from_real_git(committed_successor):
    root, project, configuration, _ = committed_successor
    record = configuration.bind(project, require_receipt=False)
    assert record['producer_parents'] == [M.RECEIVER, M.CANONICAL]
    assert record['source_execution'] == record['installed_execution'] == 'NOT_RUN'
    destination = project / H.EVIDENCE_DIRECTORY / 'focused-source-binding.json'
    destination.parent.mkdir()
    H.write_new(destination, H.json_bytes(record), M.MAX_INVENTORY)
    assert configuration.bind(project) == record
    with pytest.raises(FileExistsError):
        H.write_new(destination, H.json_bytes(record), M.MAX_INVENTORY)


@pytest.mark.parametrize('change', ['working-source', 'committed-extra-production',
                                  'untracked-production', 'linked-production',
                                  'directory-in-place-of-source', 'cache-source',
                                  'wrong-parent', 'uncommitted-plan'])
def test_source_binding_refuses_changed_bytes_or_commit_identity(committed_successor, change):
    root, project, configuration, commit = committed_successor
    if change == 'working-source':
        (project / 'bootstrap/__init__.py').write_bytes(b'CHANGED = True\n')
    elif change == 'committed-extra-production':
        (project / 'bootstrap/unreviewed.py').write_bytes(b'pass\n')
        commit()
    elif change == 'untracked-production':
        (project / 'bootstrap/unreviewed.py').write_bytes(b'pass\n')
    elif change == 'linked-production':
        # A hard link is also refused on Windows without a symlink privilege.
        os.link(project / 'bootstrap/__init__.py', project / 'bootstrap/unreviewed.py')
    elif change == 'directory-in-place-of-source':
        path = project / 'bootstrap/__init__.py'
        path.unlink()
        path.mkdir()
    elif change == 'cache-source':
        cache = project / 'bootstrap/__pycache__'
        cache.mkdir()
        (cache / 'unreviewed.py').write_bytes(b'pass\n')
    elif change == 'wrong-parent':
        commit([M.RECEIVER])
    else:
        with (root / M.INVENTORY).open('ab') as stream:
            stream.write(b'\n')
    with pytest.raises(AssertionError):
        configuration.bind(project, require_receipt=False)


def test_ordinary_bytecode_cache_does_not_change_frozen_production_inventory(committed_successor):
    _, project, configuration, _ = committed_successor
    original = configuration.bind(project, require_receipt=False)
    cache = project / 'bootstrap/__pycache__'
    cache.mkdir()
    (cache / '__init__.cpython-311.pyc').write_bytes(b'ordinary synthetic cache')
    assert configuration.bind(project, require_receipt=False) == original


def test_successor_driver_uses_current_exact_ci_policy_without_replacing_historical_pin():
    from types import SimpleNamespace
    raw = (REPOSITORY / 'carr-library/scripts/ci_check.py').read_bytes()
    historical_pin = H.DRIVER_BLOB
    driver = H.load_driver(REPOSITORY / 'carr-library', SimpleNamespace(driver_blob=blob(raw)))
    assert driver.SUITE_TIMEOUT_SECONDS == 600
    assert H.DRIVER_BLOB == historical_pin
    compile(H.focused_pytest_child(driver, 'tests/audio/test_res12_audio_snapshot_reads.py'),
            '<unchanged exact Windows skip policy>', 'exec')
    with pytest.raises(AssertionError):
        H.load_driver(REPOSITORY / 'carr-library', SimpleNamespace(driver_blob='0' * 40))


@pytest.mark.parametrize('expected', ['exact', 'missing', 'extra'])
def test_actual_owned_pytest_requires_the_complete_frozen_case_identity(tmp_path, expected):
    from types import SimpleNamespace
    project = tmp_path / 'carr-library'
    selected = 'tests/audio/test_clip_crossfade.py'
    path = project / selected
    path.parent.mkdir(parents=True)
    raw = b'def test_current_contract():\n    assert 2 + 2 == 4\n'
    path.write_bytes(raw)
    output = tmp_path / 'receipt'
    output.mkdir()
    audio = tmp_path / 'audio'
    audio.mkdir()
    actual = selected + '::test_current_contract'
    nodes = [actual] if expected == 'exact' else ([selected + '::test_absent'] if expected == 'missing'
                                                else sorted((actual, selected + '::test_absent')))
    configuration = SimpleNamespace(modules={selected: blob(raw)}, module_nodes={selected: nodes})
    policy_raw = (REPOSITORY / 'carr-library/scripts/ci_check.py').read_bytes()
    driver = H.load_driver(REPOSITORY / 'carr-library', SimpleNamespace(driver_blob=blob(policy_raw)))
    result = H.run_module(0, selected, project, output, 'source', driver, None, audio, configuration)
    assert result['status'] == ('PASS' if expected == 'exact' else 'FAIL')
    assert result['cases'] == [{'nodeid': actual, 'outcome': 'PASSED', 'skip': None}]
    assert json.loads((output / '00.json').read_bytes()) == result
    assert (output / '00.xml').is_file()
