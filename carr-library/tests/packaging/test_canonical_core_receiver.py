"""Finite current receiver checks using real ZIP bytes, without any native execution."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[3]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


receiver = load('current_core_receiver_tests', ROOT / '.github/scripts/receive_canonical_core.py')
publisher = load('current_core_delivery_tests', ROOT / 'carr-library/packaging/create_delivery.py')
transport, offline = receiver.reused_sources()


def raw(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def row(value):
    return {'bytes': len(value), 'sha256': sha(value)}


@pytest.fixture
def candidate(tmp_path):
    source = tmp_path / 'fixture bundle'
    source.mkdir()
    fake_wheel = b'Synthetic non-executable wheel fixture only.\n'
    proof = {'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
             'wheel_sha256': sha(fake_wheel), 'project_name': 'universal-research-library',
             'project_version': '0.2.0.dev3', 'payload_files': 561, 'required_runtime_files': 489}
    files = {
        'wheelhouse/' + receiver.WHEEL: fake_wheel,
        'application-source.json': raw(proof),
        'install_windows.py': b"raise AssertionError('SUPPLIED INSTALLER MUST NEVER EXECUTE')\n",
        'runtime/python.exe': b'Non-executable interpreter fixture',
        'ResearchLibrary.exe': b'Non-executable launcher fixture',
        'ocr-corresponding-source.tar': b'Non-executable source fixture',
    }
    for name, body in files.items():
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    manifest = {'schema': 1, 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
                'target': 'Windows x64 / CPython 3.11',
                'bundled_python': True, 'bundled_launcher': True, 'bundled_model': True,
                'bundled_ocr': True, 'bundled_audio_runtime': False, 'bundled_native_runtime': False,
                'files': {name: sha(body) for name, body in files.items()}}
    manifest_raw = raw(manifest)
    (source / 'bundle-manifest.json').write_bytes(manifest_raw)
    core = sha(manifest_raw)
    containers = tmp_path / 'producer ZIPs'
    containers.mkdir()
    publisher._write_archive(containers / receiver.APP, source,
        (set(files) - {publisher.SOURCES}) | {publisher.MANIFEST}, manifest['files'], manifest_raw, lambda: False)
    publisher._write_archive(containers / receiver.SOURCES, source,
        {publisher.SOURCES}, manifest['files'], manifest_raw, lambda: False)
    archives = publisher.verify_archives(containers / receiver.APP, containers / receiver.SOURCES,
                                         manifest_raw, receiver.SOURCE)
    for name, filename in (('application', receiver.APP), ('sources', receiver.SOURCES)):
        archives[name].pop('_verified_stamp')
        archives[name].update(path=filename, reused=False)
    exe = b'MZ non-executable fixture for byte identity only\n'
    native = {'schema': 1, 'status': 'PASS', 'source_commit': receiver.SOURCE,
              'setup_sha256': sha(exe), 'bundle_manifest_sha256': core,
              **{name: True for name in receiver.LIFECYCLE},
              'authenticode_verified': False, 'nvda_verified': False,
              'unprivileged_account_qualification': 'NOT_RUN', 'native_network_trace': 'NOT_RUN'}
    toolchain = {'schema': 1, 'fixture': 'not an actual native build'}
    build = {'schema': 1, 'status': 'BUILT_NOT_INSTALLED', 'source_commit': receiver.SOURCE,
             'setup_sha256': sha(exe), 'setup_bytes': len(exe), 'bundle_manifest_sha256': core,
             'toolchain': toolchain}
    owner = {'schema': 1, 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
             'status': 'PASS', 'installation': 'PASS', 'audio': 'PASS', 'process_cleanup': 'CONFIRMED',
             'source_manifest_sha256': core, 'installed_manifest_sha256': 'a' * 64,
             'wheel_sha256': sha(fake_wheel),
             'steps': [{'name': name, 'status': 'PASS', 'exit_code': 0} for name in receiver.OWNER_PHASES]}
    checks = {'schema': 'resonance.canonical-owner-local-native/1', 'status': 'PASS',
              'supplemental_payload_transfer': False, 'native_gui': 'NOT_RUN', 'audio_generation': 'NOT_RUN',
              'native_checks': {'status': 'PASS', 'windows_execution': 'PASS'}}
    qualified = {'schema': 'resonance.canonical-owner-local-qualification/1', 'status': 'PASS',
                 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE, 'source_manifest_sha256': core,
                 'local_manifest_sha256': 'a' * 64, 'receipt_sha256': sha(raw(owner)),
                 'native_checks_sha256': sha(raw(checks)), 'transferred_files_unchanged': True,
                 'process_cleanup': 'CONFIRMED', 'native_extension_checks': 'PASS', 'local_audio_inventory': 'PASS',
                 'local_only_native_file_count': 2, 'interactive_consent_UI': 'NOT_RUN',
                 'native_gui': 'NOT_RUN', 'audio_generation': 'NOT_RUN',
                 'actual_phases': {name: {'bytes': 1, 'sha256': 'b' * 64} for name in receiver.OWNER_PHASES}}
    relationship = {'schema': 'resonance.canonical-core-relationship/1', 'status': 'PASS',
                    'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
                    'actual_full_manifest_sha256': 'c' * 64, 'transferable_manifest_sha256': core,
                    'transferred_file_count': len(files), 'all_transferred_files_identical_to_tested_full_bundle': True,
                    'standard_lifecycle_sha256': sha(raw(native)), 'supplemental_native_transfer': False,
                    'ffmpeg_transfer': False, 'excluded_local_only_files': {'native-runtime/msvcp140.dll': 'd' * 64},
                    'owner_local_setup': qualified, 'application_wheel': proof}
    delivery = {'schema': 1, 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
                'manifest_sha256': core, 'manifest_bytes': len(manifest_raw), 'manifest_payload_files': len(files),
                'archives': archives}
    bodies = {'ResonanceSetup.exe': exe, receiver.APP: (containers / receiver.APP).read_bytes(),
              receiver.SOURCES: (containers / receiver.SOURCES).read_bytes(),
              'bundle-manifest.json': manifest_raw, 'START_HERE_UK.txt': b'Fixture instructions only\n',
              'INSTALLER_SCOPE.txt': b'No real Windows execution in this test\n',
              'setup-build.json': raw(build), 'standard-installer-qualification.json': raw(native),
              'toolchain-receipt.json': raw(toolchain), 'core-relationship.json': raw(relationship),
              'owner-local-install-receipt.json': raw(owner), 'owner-local-native-checks.json': raw(checks),
              'owner-local-qualification.json': raw(qualified), 'delivery-verification.json': raw(delivery)}
    retained = {'schema': 'resonance.canonical-transferable-candidate/1', 'status': 'PASS_RETAINED_CANDIDATE',
                'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE, 'bundle_manifest_sha256': core,
                'files': {name: row(body) for name, body in bodies.items()},
                'actual_standard_install_repair_uninstall': 'PASS', 'same_source_full_bundle_checks': 'PASS',
                'complete_archive_inverse': 'PASS', 'ordinary_setup_on_this_pc_with_audio': 'PASS',
                'owner_local_native_checks': 'PASS', 'owner_local_process_cleanup': 'CONFIRMED',
                'authenticode_verified': False, 'installed_nvda': 'NOT_RUN',
                'native_prerequisite_bootstrap_in_installer': 'NOT_RUN', 'supplemental_native_payload': 'NOT_INCLUDED',
                'ffmpeg_payload': 'NOT_INCLUDED',
                'whole_product_qualification': 'PENDING_OTHER_CANONICAL_WORKFLOWS_AND_FINAL_RECEIVER',
                'separate_voice_translation_music_components': 'NOT_QUALIFIED_BY_THIS_LIFECYCLE',
                'setup_sha256': sha(exe), 'setup_bytes': len(exe)}
    bodies['canonical-delivery.json'] = raw(retained)
    selected = receiver.profile(require_artifact=False)
    selected['core_manifest_sha256'] = core
    return {'bodies': bodies, 'selected': selected, 'containers': containers, 'manifest': manifest,
            'proof': proof, 'source': source, 'observed': {name: row(body) for name, body in bodies.items()}}


def seal(tmp_path, candidate, *, members=None, linked=False):
    path = tmp_path / 'received.zip'
    rows = list(candidate['bodies'].items()) if members is None else members
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for index, (name, body) in enumerate(rows):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = ((stat.S_IFLNK if linked and index == 0 else stat.S_IFREG) | 0o644) << 16
            archive.writestr(info, body)
    candidate['selected']['artifact'] = {'id': 42, **row(path.read_bytes())}
    copied = tmp_path / 'copied ZIPs'
    copied.mkdir()
    return path, copied


def reseal_receipt(candidate, name, mutate):
    value = json.loads(candidate['bodies'][name])
    mutate(value)
    candidate['bodies'][name] = raw(value)
    candidate['observed'][name] = row(candidate['bodies'][name])
    if name != 'canonical-delivery.json':
        retained = json.loads(candidate['bodies']['canonical-delivery.json'])
        retained['files'][name] = candidate['observed'][name]
        candidate['bodies']['canonical-delivery.json'] = raw(retained)
        candidate['observed']['canonical-delivery.json'] = row(candidate['bodies']['canonical-delivery.json'])


def test_current_profile_refuses_unbound_actual_artifact_before_transport(monkeypatch, tmp_path):
    # Keep this refusal meaningful after the real produced artifact is pinned.
    selected = receiver.profile(require_artifact=False)
    selected.update(artifact=None, core_manifest_sha256=None)
    path = tmp_path / 'unbound-profile.json'
    path.write_bytes(raw(selected))
    original_profile = receiver.profile
    monkeypatch.setattr(receiver, 'profile', lambda **kwargs: original_profile(path, **kwargs))
    monkeypatch.setattr(receiver, 'reused_sources', lambda: pytest.fail('Transport initialized'))
    with pytest.raises(ValueError, match='not yet bound'):
        receiver.execute(tmp_path / 'unused', tmp_path)
    assert not (tmp_path / 'unused').exists()


@pytest.mark.parametrize('bound', [False, True])
def test_default_cli_is_a_plan_with_no_payload_or_network(capsys, monkeypatch, tmp_path, bound):
    selected = receiver.profile(require_artifact=False)
    selected['artifact'] = {'id': 42, 'bytes': 4096, 'sha256': 'c' * 64} if bound else None
    selected['core_manifest_sha256'] = 'a' * 64 if bound else None
    path = tmp_path / 'plan-profile.json'
    path.write_bytes(raw(selected))
    original_profile = receiver.profile
    monkeypatch.setattr(receiver, 'profile', lambda **kwargs: original_profile(path, **kwargs))
    monkeypatch.setattr(receiver, 'reused_sources', lambda: pytest.fail('Transport initialized'))
    assert receiver.main([]) == 0
    observed = json.loads(capsys.readouterr().out)
    assert observed['status'] == 'PLAN_ONLY_NO_NETWORK' and observed['artifact'] == selected['artifact']
    assert len(observed['expected_members']) == 15 and observed['application_execution'] == 'NOT_RUN'


def test_qualified_sources_are_verbatim_original_git_blobs():
    for name, expected in receiver.REUSED.items():
        assert receiver.blob((receiver.HERE / 'receiver_sources' / name).read_bytes()) == expected
    assert offline.PRIVATE_JOIN_APPROVAL is None


def test_real_fifteen_member_stream_and_two_zip_inverse(candidate, tmp_path):
    artifact, copied = seal(tmp_path, candidate)
    observed, bodies = receiver.read_artifact(artifact, copied, candidate['selected'], offline)
    assert observed == candidate['observed']
    assert {path.name for path in copied.iterdir()} == {receiver.APP, receiver.SOURCES}
    assert not (copied / 'ResonanceSetup.exe').exists()
    manifest, parsed = receiver.verify_receipts(observed, bodies, candidate['selected'], publisher)
    assert manifest == candidate['manifest']
    verified = receiver.verify_zip_union(copied, bodies, parsed, publisher)
    assert verified['sources']['entries'] == 1
    assert verified['application']['entries'] == len(manifest['files'])
    assert not (copied / 'Universal-Research-Library').exists()


@pytest.mark.parametrize('which', ['bytes', 'sha256'])
def test_wrong_actual_outer_identity_refuses_before_copy(candidate, tmp_path, which):
    artifact, copied = seal(tmp_path, candidate)
    candidate['selected']['artifact'][which] = 1 if which == 'bytes' else '0' * 64
    with pytest.raises(ValueError, match='outer artifact bytes changed'):
        receiver.read_artifact(artifact, copied, candidate['selected'], offline)
    assert not list(copied.iterdir())


@pytest.mark.parametrize('change', ['missing', 'extra', 'duplicate', 'alias', 'linked'])
def test_real_invalid_outer_members_refuse(candidate, tmp_path, change):
    members = list(candidate['bodies'].items())
    if change == 'missing': members.pop()
    elif change == 'extra': members.append(('unexpected.py', b'raise AssertionError()'))
    elif change == 'duplicate': members.append(members[0])
    elif change == 'alias': members[0] = ('../ResonanceSetup.exe', members[0][1])
    artifact, copied = seal(tmp_path, candidate, members=members, linked=change == 'linked')
    with pytest.raises(ValueError):
        receiver.read_artifact(artifact, copied, candidate['selected'], offline)
    assert not (tmp_path / 'ResonanceSetup.exe').exists()


@pytest.mark.parametrize('name,key,value', [
    ('canonical-delivery.json', 'source_commit', '0' * 40),
    ('canonical-delivery.json', 'bundle_manifest_sha256', '0' * 64),
    ('canonical-delivery.json', 'whole_product_qualification', 'PASS'),
    ('canonical-delivery.json', 'installed_nvda', 'PASS'),
    ('standard-installer-qualification.json', 'actual_repair', False),
    ('standard-installer-qualification.json', 'source_commit', '0' * 40),
    ('standard-installer-qualification.json', 'setup_sha256', '0' * 64),
    ('core-relationship.json', 'all_transferred_files_identical_to_tested_full_bundle', False),
    ('core-relationship.json', 'transferable_manifest_sha256', '0' * 64),
    ('owner-local-qualification.json', 'receipt_sha256', '0' * 64),
    ('owner-local-install-receipt.json', 'process_cleanup', 'NOT_RUN'),
    ('delivery-verification.json', 'manifest_bytes', 1),
])
def test_resealed_wrong_receipts_do_not_transfer_prior_pass(candidate, name, key, value):
    reseal_receipt(candidate, name, lambda item: item.__setitem__(key, value))
    with pytest.raises(ValueError):
        receiver.verify_receipts(candidate['observed'], candidate['bodies'], candidate['selected'], publisher)


def test_source_companion_substitution_fails_existing_exact_inverse(candidate, tmp_path):
    manifest, parsed = receiver.verify_receipts(candidate['observed'], candidate['bodies'], candidate['selected'], publisher)
    target = candidate['containers'] / receiver.SOURCES
    changed = target.read_bytes() + b'not part of the accepted archive'
    target.write_bytes(changed)
    with pytest.raises(ValueError):
        receiver.verify_zip_union(candidate['containers'], candidate['bodies'], parsed, publisher)


def test_selected_firstparty_copy_reuses_validator_and_matches_original_seal(candidate, tmp_path):
    manifest, parsed = receiver.verify_receipts(candidate['observed'], candidate['bodies'], candidate['selected'], publisher)
    class SourceVerifier:
        def verify_application_wheel(self, path, source_root, source):
            assert source == receiver.SOURCE and source_root == ROOT
            assert sha(path.read_bytes()) == candidate['proof']['wheel_sha256']
            return candidate['proof']
    handoff = tmp_path / 'firstparty'
    proof = receiver.retain_firstparty(candidate['containers'], handoff, candidate['bodies'], manifest, parsed,
                                      publisher, SourceVerifier(), ROOT)
    assert proof == candidate['proof']
    assert {path.name for path in handoff.iterdir()} == {receiver.WHEEL, 'application-source.json', 'bundle-manifest.json'}
    assert (handoff / 'bundle-manifest.json').read_bytes() == candidate['bodies']['bundle-manifest.json']


class SavedAPI:
    def __init__(self, selected):
        base = 'https://api.github.com/repos/' + receiver.REPOSITORY
        paths = [{'path': name, 'sha': value, 'type': 'blob'} for name, value in selected['source_pins'].items()]
        paths.append({'path': 'carr-library', 'sha': receiver.PRODUCT_TREE, 'type': 'tree'})
        self.data = {
            'source-commit': {'sha': receiver.SOURCE, 'tree': {'sha': receiver.TREE},
                              'url': base + '/git/commits/' + receiver.SOURCE},
            'source-tree': {'sha': receiver.TREE, 'truncated': False, 'tree': paths,
                            'url': base + '/git/trees/' + receiver.TREE},
        }
        for role in ('producer', 'completion'):
            chosen = selected[role]
            run = {'id': chosen['run_id'], 'run_attempt': 1, 'event': 'push', 'head_branch': chosen['branch'],
                   'head_sha': receiver.SOURCE, 'path': chosen['path'], 'status': 'completed', 'conclusion': 'success',
                   'repository': {'full_name': receiver.REPOSITORY},
                   'html_url': 'https://github.com/' + receiver.REPOSITORY + '/actions/runs/' + str(chosen['run_id'])}
            jobs = [{'id': 100 + index, 'run_id': chosen['run_id'], 'run_attempt': 1, 'head_sha': receiver.SOURCE,
                     'name': name, 'status': 'completed', 'conclusion': 'success', 'runner_id': 123,
                     'runner_name': 'Synthetic fixture only', 'started_at': '2026-12-04T22:00:00Z',
                     'completed_at': '2026-12-04T22:01:00Z',
                     'steps': [{'name': step, 'status': 'completed', 'conclusion': 'success'}
                               for step in chosen.get('required_steps', [])]}
                    for index, name in enumerate(chosen['job_names'])]
            self.data[role + '-run'] = run
            self.data[role + '-jobs'] = {'total_count': len(jobs), 'jobs': jobs}
        expected = selected['artifact']
        self.data['artifact'] = {'id': expected['id'], 'expired': False,
            'name': 'Resonance-canonical-core-candidate-' + receiver.SOURCE,
            'size_in_bytes': expected['bytes'], 'digest': 'sha256:' + expected['sha256'],
            'workflow_run': {'id': receiver.PRODUCER_RUN, 'head_sha': receiver.SOURCE}}

    def get(self, path, label):
        assert path.startswith('/repos/' + receiver.REPOSITORY + '/')
        return copy.deepcopy(self.data[label])


def test_actual_api_profile_requires_both_current_runs_and_all_original_steps(candidate, tmp_path):
    seal(tmp_path, candidate)
    api = SavedAPI(candidate['selected'])
    gates = receiver.admit_api(api, candidate['selected'], offline)
    assert set(gates) == {'producer', 'completion'}
    assert all(gate['status'] == 'PASS' for gate in gates.values())


@pytest.mark.parametrize('change', ['source', 'branch', 'attempt', 'failed', 'skipped-step',
                                  'missing-step', 'no-runner', 'artifact-source', 'artifact-hash', 'expired'])
def test_stale_or_incomplete_api_evidence_never_admits_current_artifact(candidate, tmp_path, change):
    seal(tmp_path, candidate)
    api = SavedAPI(candidate['selected'])
    if change == 'source': api.data['producer-run']['head_sha'] = '0' * 40
    elif change == 'branch': api.data['producer-run']['head_branch'] = 'some-other-branch'
    elif change == 'attempt': api.data['producer-run']['run_attempt'] = 2
    elif change == 'failed': api.data['completion-run']['conclusion'] = 'failure'
    elif change == 'skipped-step': api.data['producer-jobs']['jobs'][0]['steps'][2]['conclusion'] = 'skipped'
    elif change == 'missing-step': api.data['producer-jobs']['jobs'][0]['steps'].pop()
    elif change == 'no-runner': api.data['producer-jobs']['jobs'][0]['runner_id'] = 0
    elif change == 'artifact-source': api.data['artifact']['workflow_run']['head_sha'] = '0' * 40
    elif change == 'artifact-hash': api.data['artifact']['digest'] = 'sha256:' + '0' * 64
    elif change == 'expired': api.data['artifact']['expired'] = True
    with pytest.raises(ValueError):
        receiver.admit_api(api, candidate['selected'], offline)
