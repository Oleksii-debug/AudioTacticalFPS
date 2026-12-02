"""Maintenance uses the same path and JSON contracts as the sealed bootstrap.

Real temporary files, ownership receipts and cooperating leases; no native setup,
production keys, private libraries or Windows installation are exercised here.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'res14_maintenance_admission', ROOT / 'packaging/windows_installer/maintenance.py')
service = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(service)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def publish_owner(root, value, *, raw=None):
    raw = json.dumps(value, ensure_ascii=True).encode('utf-8') if raw is None else raw
    (root / service.OWNER).write_bytes(raw)
    marker = service.marker(root)
    service.set_marker(root, 'complete', marker['bundle_sha256'], marker['setup_sha256'], sha(raw))
    return raw


@pytest.fixture
def owned_installation(tmp_path):
    root = tmp_path / 'Resonance Україна'
    expected = 'a' * 64
    setup_bytes = b'Synthetic setup, never executable'
    setup = sha(setup_bytes)
    service.preflight(root, expected, setup)
    tools = root / 'maintenance'
    tools.mkdir()
    for name, source in service.HELPERS.items():
        (tools / name).write_bytes(source.read_bytes())
    (tools / 'ResonanceSetup.exe').write_bytes(setup_bytes)
    program = root / 'app'
    (program / '資料').mkdir(parents=True)
    (program / 'Документ.txt').write_bytes('Retain these exact bytes. Україна.'.encode())
    (program / '資料/日本語.txt').write_bytes('Real source fixture.'.encode())
    files, directories = service.inventory(program)
    value = dict(schema=1, product=service.PRODUCT, bundle_sha256=expected,
                 files=files, directories=directories,
                 maintenance={name: service.sha(tools / name) for name in service.MAINTENANCE})
    publish_owner(root, value)
    return root, expected, setup, value


INVALID_PATHS = [
    'CONIN$.txt', 'CONOUT$.txt', 'COM¹.txt', 'LPT².log', 'NUL .txt',
    'control\x7f.txt', 'control\x80.txt', 'surrogate\ud800.txt',
    'a' * 241, '😀' * 121, '/'.join(['part'] * 65),
    '/'.join(['😀' * 100] * 6),
]


@pytest.mark.parametrize('name', INVALID_PATHS)
def test_owned_paths_refuse_uninstallable_windows_names(name):
    with pytest.raises(ValueError):
        service.relative(name)


@pytest.mark.parametrize('name', INVALID_PATHS)
def test_owned_receipts_refuse_the_same_uninstallable_names(owned_installation, name):
    root, expected, setup, value = owned_installation
    value['files'][name] = 'b' * 64
    publish_owner(root, value)
    with pytest.raises(ValueError):
        service.owned(root, expected, setup)
    assert (root / 'app/Документ.txt').read_bytes().startswith(b'Retain these exact bytes.')


@pytest.mark.parametrize('name', [
    'Папка/Звіт.txt', '資料/日本語.txt', 'cafe\u0301.txt', '😀' * 120,
    '/'.join(['part'] * 64), 'a' * 240,
])
def test_supported_paths_keep_exact_authored_spelling(name):
    assert service.relative(name).as_posix() == name


@pytest.mark.parametrize('directories', [False, True])
def test_real_inventory_refuses_canonical_unicode_aliases_without_changing_files(tmp_path, directories):
    root = tmp_path / 'inventory'
    root.mkdir()
    names = ('café', 'cafe\u0301')
    paths = []
    for index, name in enumerate(names):
        path = root / name
        if directories:
            path.mkdir()
            path /= 'item.txt'
        path.write_bytes(bytes([65 + index]))
        paths.append(path)
    with pytest.raises(ValueError):
        service.inventory(root)
    assert [path.read_bytes() for path in paths] == [b'A', b'B']


@pytest.mark.parametrize('directories', [False, True])
def test_owned_receipts_refuse_unicode_aliases(owned_installation, directories):
    root, expected, setup, value = owned_installation
    if directories:
        value['directories'].extend(['café', 'cafe\u0301'])
    else:
        value['files'].update({'café.txt': 'b' * 64, 'cafe\u0301.txt': 'c' * 64})
    publish_owner(root, value)
    with pytest.raises(ValueError):
        service.owned(root, expected, setup)


@pytest.mark.parametrize('fault', ['case-prefix', 'unicode-prefix', 'file-parent',
                                 'unicode-file-parent', 'missing-parent', 'missing-directory-parent',
                                 'unsorted-directories'])
def test_owned_receipt_rejects_ambiguous_or_incomplete_parent_inventory(owned_installation, fault):
    root, expected, setup, value = owned_installation
    extras = {
        'case-prefix': {'Notes/a.txt': 'b' * 64, 'notes/b.txt': 'c' * 64},
        'unicode-prefix': {'data/é/a.txt': 'b' * 64, 'data/e\u0301/b.txt': 'c' * 64},
        'file-parent': {'data': 'b' * 64, 'data/child.txt': 'c' * 64},
        'unicode-file-parent': {'café': 'b' * 64, 'cafe\u0301/child.txt': 'c' * 64},
        'missing-parent': {'missing/child.txt': 'b' * 64},
    }
    value['files'].update(extras.get(fault, {}))
    if fault == 'missing-directory-parent':
        value['directories'] = sorted([*value['directories'], 'empty/nested'])
    elif fault == 'unsorted-directories':
        value['directories'].extend(['first', 'last'])
    publish_owner(root, value)
    with pytest.raises(ValueError):
        service.owned(root, expected, setup)
    assert (root / 'app/Документ.txt').is_file()


def test_explicit_parent_directories_empty_directories_and_owned_manifest_are_supported(owned_installation):
    root, expected, setup, value = owned_installation
    (root / 'app/empty/nested').mkdir(parents=True)
    (root / 'app/bundle-manifest.json').write_bytes(b'Synthetic sealed payload manifest')
    value['files'], value['directories'] = service.inventory(root / 'app')
    publish_owner(root, value)
    assert service.owned(root, expected, setup) == value
    assert service.uninstall(root, expected, setup)['status'] == 'PASS'
    assert not (root / 'app').exists()


def test_real_inventory_budget_counts_empty_directories(owned_installation, monkeypatch):
    root, expected, setup, value = owned_installation
    count = len(value['files']) + len(value['directories'])
    monkeypatch.setattr(service, 'MAX_PATHS', count, raising=False)
    assert service.inventory(root / 'app') == (value['files'], value['directories'])
    (root / 'app/empty').mkdir()
    with pytest.raises(ValueError, match='budget'):
        service.inventory(root / 'app')
    assert (root / 'app/empty').is_dir()
    assert (root / 'app/Документ.txt').is_file()


def test_owned_directory_count_is_bounded_before_helper_reads(owned_installation, monkeypatch):
    root, expected, setup, value = owned_installation
    count = len(value['files']) + len(value['directories'])
    monkeypatch.setattr(service, 'MAX_PATHS', count, raising=False)
    assert service.owned(root, expected, setup) == value
    value['directories'] = sorted([*value['directories'], 'empty'])
    publish_owner(root, value)
    with pytest.raises(ValueError, match='budget'):
        service.owned(root, expected, setup)


def test_implied_prefix_budget_is_bounded_too(owned_installation, monkeypatch):
    root, expected, setup, value = owned_installation
    value['files']['a/b/c/d/e/f/item.txt'] = 'b' * 64
    publish_owner(root, value)
    monkeypatch.setattr(service, 'MAX_PATHS', 5, raising=False)
    with pytest.raises(ValueError, match='budget'):
        service.owned(root, expected, setup)


@pytest.mark.parametrize('schema', [True, 1.0])
def test_wrong_typed_schema_is_refused_before_any_owned_file_is_removed(owned_installation, schema):
    root, expected, setup, value = owned_installation
    before = service.inventory(root / 'app')
    value['schema'] = schema
    publish_owner(root, value)
    with pytest.raises(ValueError):
        service.uninstall(root, expected, setup)
    assert service.inventory(root / 'app') == before
    assert service.marker(root)['state'] == 'complete'


@pytest.mark.parametrize('raw', [b'null', b'1', b'false', b'[[{}]]', b'"ownership"',
                               b'[' * 1200 + b'0' + b']' * 1200],
                         ids=['null', 'integer', 'boolean', 'nested-list', 'string', 'excessive-depth'])
def test_malformed_owned_metadata_has_a_controlled_error_and_keeps_program(owned_installation, raw):
    root, expected, setup, value = owned_installation
    before = service.inventory(root / 'app')
    publish_owner(root, value, raw=raw)
    with pytest.raises(ValueError):
        service.uninstall(root, expected, setup)
    assert service.inventory(root / 'app') == before


@pytest.mark.parametrize('raw', [b'null', b'[]', b'[[{}]]', b'1', b'false',
                               b'{"bundled_python":true,"bundled_launcher":true}',
                               b'[' * 1200 + b'0' + b']' * 1200],
                         ids=['null', 'empty-list', 'nested-list', 'integer', 'boolean',
                              'missing-inventory', 'excessive-depth'])
def test_malformed_bundle_metadata_fails_before_payload_traversal(tmp_path, raw):
    root = tmp_path / 'malformed bundle'
    root.mkdir()
    (root / 'bundle-manifest.json').write_bytes(raw)
    with pytest.raises(ValueError):
        service.bundle(root, sha(raw))
    assert (root / 'bundle-manifest.json').read_bytes() == raw
    assert set(root.iterdir()) == {root / 'bundle-manifest.json'}


@pytest.mark.parametrize('legacy', [False, True])
def test_valid_receipts_and_legacy_helper_inventory_still_uninstall(owned_installation, legacy):
    root, expected, setup, value = owned_installation
    if legacy:
        value['maintenance'].pop('managed_installation.py')
        publish_owner(root, value)
    assert service.owned(root, expected, setup) == value
    result = service.uninstall(root, expected, setup)
    assert result['status'] == 'PASS'
    assert not (root / 'app').exists()
    assert service.marker(root)['state'] == 'uninstalled'


@pytest.mark.parametrize('fault', ['typed-schema', 'aliased-inventory', 'wrong-shape', 'excessive-depth',
                                 'aliased-prefixes', 'file-parent', 'missing-directory', 'unsorted-directories'])
def test_restore_refuses_malformed_retained_receipt_before_moving_either_tree(owned_installation, fault):
    root, expected, setup, value = owned_installation
    previous = root.parent / ('.resonance-previous-' + 'd' * 32)
    previous.mkdir()
    if fault == 'typed-schema':
        value['schema'] = True
    elif fault == 'aliased-inventory':
        value['files'].update({'café.txt': 'b' * 64, 'cafe\u0301.txt': 'c' * 64})
    elif fault == 'aliased-prefixes':
        value['files'].update({'data/é/a.txt': 'b' * 64, 'data/e\u0301/b.txt': 'c' * 64})
    elif fault == 'file-parent':
        value['files'].update({'data': 'b' * 64, 'data/child.txt': 'c' * 64})
    elif fault == 'missing-directory':
        value['directories'] = []
    elif fault == 'unsorted-directories':
        value['directories'].extend(['first', 'last'])
    raw = json.dumps(value, ensure_ascii=True).encode()
    if fault == 'wrong-shape':
        raw = b'[[{}]]'
    elif fault == 'excessive-depth':
        raw = b'[' * 1200 + b'0' + b']' * 1200
    (previous / service.OWNER).write_bytes(raw)
    service.set_marker(previous, 'complete', expected, setup, sha(raw))
    (root / 'app').rename(previous / 'app')
    (root / 'maintenance').rename(previous / 'maintenance')
    for name in ('app', 'maintenance'):
        (root / name).mkdir()
        (root / name / 'retain-B.txt').write_bytes(b'Retain incomplete B')
    service.set_marker(root, 'updating', 'b' * 64, 'c' * 64)
    proof = dict(schema=service.upgrade_protocol.PROOF_SCHEMA, transaction='d' * 32,
                 root=str(root), old=dict(bundle_sha256=expected, setup_sha256=setup, owner_sha256=sha(raw)),
                 new=dict(bundle_sha256='b' * 64, setup_sha256='c' * 64,
                          source_commit='e' * 40, version='3.2.0'))
    proof_raw = service.upgrade_protocol.encode_proof(proof)
    proof_file = previous / service.upgrade_protocol.PROOF_FILE
    proof_file.write_bytes(proof_raw)
    old_files = service.inventory(previous / 'app')

    def restore_wrapper():
        pytest.fail('A malformed retained receipt must stop before wrapper restoration.')

    with service.installation_lease(root, exclusive=True) as owner:
        with pytest.raises(ValueError):
            service.restore_upgrade(root, proof_file=proof_file, proof_sha256=sha(proof_raw),
                                    owner=owner, restore_wrapper=restore_wrapper)
    assert service.inventory(previous / 'app') == old_files
    for name in ('app', 'maintenance'):
        assert (root / name / 'retain-B.txt').read_bytes() == b'Retain incomplete B'
        assert (previous / name).is_dir()
    assert not service.upgrade_protocol.failed_path(proof).exists()

