"""Offline synthetic admission checks; no API, download, install or native NVDA."""
from __future__ import annotations

import argparse
import ast
import copy
from contextlib import chdir
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import mock

import yaml


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def git(root, *args):
    return subprocess.check_output(['git', '-c', 'user.name=Synthetic admission review',
        '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgsign=false',
        '-C', str(root), *args], text=True, stderr=subprocess.PIPE).strip()


def load(raw, name):
    namespace = {'__name__': '_offline_consumer_review', '__file__': str(name)}
    exec(compile(raw, str(name), 'exec'), namespace)
    return namespace


def assignment(text, name, value):
    node = next(n for n in ast.parse(text).body if isinstance(n, ast.Assign)
                and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name)
    before = ast.get_source_segment(text, node)
    assert text.count(before) == 1
    return text.replace(before, name + ' = ' + repr(value), 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--helper', type=Path, required=True)
    parser.add_argument('--workflow', type=Path, required=True)
    parser.add_argument('--baseline-helper', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    helper_raw = args.helper.read_bytes()
    workflow_raw = args.workflow.read_bytes()
    ns = load(helper_raw, args.helper)
    baseline_raw = args.baseline_helper.read_bytes()
    baseline = load(baseline_raw, args.baseline_helper)
    workflow = yaml.safe_load(workflow_raw)
    assert workflow_raw.count(b'    needs: contracts\n') == 1
    ast.parse(helper_raw, feature_version=(3, 11))
    checks = []

    def passed(name):
        checks.append({'case': name, 'status': 'PASS'})

    def refuse(name, function, message=None):
        try:
            function()
        except (ValueError, AssertionError) as error:
            if message:
                assert message in str(error), (name, str(error))
            checks.append({'case': name, 'status': 'PASS', 'expected_refusal': type(error).__name__})
        else:
            raise AssertionError(name + ': unexpectedly accepted')

    assert ns['SOURCE_EXPECTATIONS'] is None
    assert ns['PROFILE']['source_commit'] == 'UNBOUND_FINAL_PRODUCER_SOURCE'
    assert ns['PROFILE']['source_tree'] == 'UNBOUND_FINAL_PRODUCER_TREE'
    assert all(type(ns['PROFILE'][key]) is int and ns['PROFILE'][key] == 0
               for key in ('run_id', 'run_attempt', 'job_id', 'workflow_id'))
    assert workflow['env'] == {
        'PRODUCT_SOURCE_SHA': 'UNBOUND_FINAL_PRODUCER_SOURCE',
        'PRODUCT_SOURCE_TREE': 'UNBOUND_FINAL_PRODUCER_TREE',
        'PRODUCT_PRODUCER_RUN': '0', 'PRODUCT_PRODUCER_ATTEMPT': '0',
        'PRODUCT_PRODUCER_JOB': '0', 'PRODUCT_PRODUCER_WORKFLOW': '0',
        'PRODUCT_SOURCE_COHORT_SHA256': ''}
    assert workflow['jobs']['actual-installed-nvda']['needs'] == 'contracts'
    passed('draft remains unbound in helper and all paired workflow inputs')
    for key in ('SELECTED', 'REFERENCES', 'WHEEL', 'MIB'):
        assert ns[key] == baseline[key]
    def bodies(raw):
        return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(raw).body
                if isinstance(n, ast.FunctionDef)}
    old, new = bodies(baseline_raw), bodies(helper_raw)
    for name in ('decoded', 'read', 'identity', 'write_raw', 'write_new',
                 'admit_artifact', 'api_admission', 'extract_inputs'):
        assert old[name] == new[name], name
    new_run = next(n for n in ast.parse(helper_raw).body if isinstance(n, ast.FunctionDef) and n.name == 'admit_run')
    calls = [node for node in new_run.body if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
             and isinstance(node.value.func, ast.Name) and node.value.func.id == 'admit_contract_steps']
    assert len(calls) == 1
    new_run.body.remove(calls[0])
    assert ast.dump(new_run, include_attributes=False) == old['admit_run']
    passed('existing bounded original-byte API artifact and extraction functions unchanged')
    paired = {'source_commit': 'PRODUCT_SOURCE_SHA', 'source_tree': 'PRODUCT_SOURCE_TREE',
        'run_id': 'PRODUCT_PRODUCER_RUN', 'run_attempt': 'PRODUCT_PRODUCER_ATTEMPT',
        'job_id': 'PRODUCT_PRODUCER_JOB', 'workflow_id': 'PRODUCT_PRODUCER_WORKFLOW'}
    bound_shape = dict(ns['PROFILE'], source_commit='1' * 40, source_tree='2' * 40,
        run_id=101, run_attempt=1, job_id=202, workflow_id=303)
    ns['PROFILE'] = bound_shape
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch(
            'urllib.request.build_opener', side_effect=AssertionError('Network must not be reached')) as network:
        refuse('unbound expectations fail before token access or networking',
               lambda: ns['api_admission'](args.output.parent / 'UNEXPECTED.json'),
               'Reviewed source expectations are unbound')
        assert network.call_count == 0
    precheck = workflow['jobs']['contracts']['steps'][0]['run'].splitlines()
    assert precheck[0] == "python - <<'PYBOUND'" and precheck[-1] == 'PYBOUND'
    precheck_code = compile('\n'.join(precheck[1:-1]), 'pre_checkout_guard', 'exec')
    shaped_env = {key: str(bound_shape[field]) for field, key in paired.items()}
    shaped_env['PRODUCT_SOURCE_COHORT_SHA256'] = ''
    with mock.patch.dict(os.environ, shaped_env, clear=True):
        refuse('unbound expectation hash fails the first step before checkout',
               lambda: exec(precheck_code, {}), 'Reviewed source expectations are unbound')

    with tempfile.TemporaryDirectory(prefix='nvda-source-first-offline-') as temporary:
        workspace = Path(temporary)
        product = workspace / 'product'
        control = workspace / 'qualification-control'
        product.mkdir()
        git(product, 'init', '--quiet')
        modules = list(ns['RETAINED_MODULES'])
        assert len(modules) == 69
        extra = 'tests/storage/test_source_final_addition.py'
        contract_modules = list(ns['MANDATORY_CONTRACT_MODULES']) + [extra]
        assert not set(contract_modules) & set(modules)
        nodes, module_rows, contract_blobs = {}, {}, {}
        skip_module = 'tests/audio/test_res12_audio_snapshot_reads.py'
        subject = 'tests/audio/test_clip_crossfade.py'
        for name in modules + contract_modules:
            text = 'def test_source_contract():\n    pass\n'
            selected = [name + '::test_source_contract']
            if name == subject:
                text += '\ndef test_cleanup_contract():\n    pass\n'
                selected.append(name + '::test_cleanup_contract')
            if name == skip_module:
                parameters = [node.split('[', 1)[1][:-1] for node in ns['EXACT_POSIX_SKIPS']]
                text += ('\nimport pytest\n@pytest.mark.parametrize("kind", ' + repr(parameters) + ')\n'
                         'def test_substituted_special_file_cannot_block(kind):\n    pass\n')
                selected += list(ns['EXACT_POSIX_SKIPS'])
            path = product / 'carr-library' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            if name in modules:
                nodes[name] = selected
                module_rows[name] = {'blob': blob(path.read_bytes()), 'case_count': len(selected),
                                    'nodeids_sha256': ns['nodes_digest'](selected)}
            else:
                contract_blobs[name] = blob(path.read_bytes())
        subsets = {}
        subset_modules = {'retained_audio': modules[:2], 'final_regression': [subject, modules[-1]]}
        for name, selected_modules in subset_modules.items():
            selected_nodes = [node for module in selected_modules for node in nodes[module]]
            subsets[name] = {'modules': selected_modules, 'case_count': len(selected_nodes),
                             'nodeids_sha256': ns['nodes_digest'](selected_nodes)}
        all_nodes = [node for selected in nodes.values() for node in selected]
        constants = {'MODULES': {name: row['blob'] for name, row in module_rows.items()},
            'KNOWN_COUNTS': {name: row['case_count'] for name, row in module_rows.items()},
            'EXPECTED_COHORT_CASES': len(all_nodes), 'EXPECTED_PRODUCTION_FILES': 3,
            'EXPECTED_PRODUCTION_PYTHON_FILES': 2, 'EXPECTED_INSTALLED_PYTHON_FILES': 2,
            'EXPECTED_SKIPS': ns['EXACT_POSIX_SKIPS'],
            'SEVEN_MODULES': subset_modules['retained_audio'],
            'RETAINED_AUDIO_NODE_SHA256': subsets['retained_audio']['nodeids_sha256'],
            'FINAL_REGRESSION_MODULES': subset_modules['final_regression'],
            'FINAL_REGRESSION_NODE_SHA256': subsets['final_regression']['nodeids_sha256']}
        source_files = {
            ns['CONTROLLER_PATH']: '\n'.join(key + ' = ' + repr(value) for key, value in constants.items()) + '\n',
            ns['DRIVER_PATH']: '"""Synthetic driver identity; never executed as a test runner."""\n',
            'carr-library/packaging/windows-semantic-cp311.lock': 'offline-fixture==1.0 --hash=sha256:' + '0' * 64 + '\n',
        }
        for rel in ('scripts/windows_nvda_smoke.py', 'scripts/nvda_speech_observer.py',
                    'scripts/nvda-runtime.json', 'scripts/windows_automatic_ocr_smoke.py',
                    'packaging/source_wheel.py', 'packaging/windows-python.json',
                    'scripts/prepare_nvda_portable.py'):
            source_files['carr-library/' + rel] = '{}\n' if rel.endswith('.json') else '# Synthetic input identity.\n'
        gate_names = {
            'source': 'Require current owner-setup and transfer contracts',
            'installed': 'Exercise installed native desktop and real local runtime with egress blocked'}
        gate_selectors = {'source': modules[:2] + contract_modules,
                          'installed': modules[:2] + contract_modules + [modules[-1]]}
        owner_workflow = "name: Synthetic owner\n'on': push\njobs:\n  owner-install:\n    steps:\n"
        for mode, name in gate_names.items():
            prefix = ('python -B scripts/ci_check.py ' if mode == 'source' else
                      '& $installed -I -B -X utf8 scripts/ci_check.py --installed --jobs 2 ')
            command = prefix + ' '.join(gate_selectors[mode])
            command += " 2>&1 | Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
            owner_workflow += ('      - name: ' + name + '\n        run: |\n'
                + "          $ErrorActionPreference = 'Stop'\n          " + command + '\n'
                + '          if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n')
        owner_workflow += '      - name: Preserve original evidence\n        run: Write-Output synthetic\n'
        source_files[profile_path := ns['PROFILE']['workflow_path']] = owner_workflow
        for name, text in source_files.items():
            path = product / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git(product, 'add', '--all')
        git(product, 'commit', '--quiet', '-m', 'Synthetic independently reviewed source fixture')
        source = git(product, 'rev-parse', 'HEAD')
        tree = git(product, 'rev-parse', 'HEAD^{tree}')
        profile = dict(bound_shape, source_commit=source, source_tree=tree)
        expected = {'source_commit': source, 'source_tree': tree,
            'controller_blob': blob((product / ns['CONTROLLER_PATH']).read_bytes()),
            'driver_blob': blob((product / ns['DRIVER_PATH']).read_bytes()),
            'collection_sha256': sha(encoded({'source': source, 'tree': tree, 'nodes': nodes})),
            'nodeids_sha256': ns['nodes_digest'](all_nodes), 'collected': len(all_nodes),
            'production_files': 3, 'production_python_files': 2, 'runtime_python_files': 2,
            'wheel_payload_files': 3, 'locked_dependencies': 1,
            'modules': module_rows, 'subsets': subsets}
        gates = {}
        for mode, name in gate_names.items():
            step = ns['owner_contract_step'](owner_workflow.encode(), name)
            selectors, command_sha256 = ns['owner_contract_command'](step, mode)
            assert selectors == gate_selectors[mode]
            gates[mode] = {'step_name': name, 'step_sha256': sha(step),
                           'command_sha256': command_sha256, 'selectors': selectors}
        expected['paired_contracts'] = {'workflow_blob': blob(owner_workflow.encode()),
                                        'module_blobs': contract_blobs, 'gates': gates}
        ns['PROFILE'] = profile
        ns['SOURCE_EXPECTATIONS'] = expected
        assert ns['binding']() == profile
        assert ns['verify_source_expectations'](product / 'carr-library') == expected
        passed('independent source map and Git module bytes admit the synthetic bound source')

        def cohort(mode):
            records = []
            for name in modules:
                cases = [{'nodeid': node,
                    'outcome': 'SKIPPED' if node in ns['EXACT_POSIX_SKIPS'] else 'PASSED',
                    'skip': {'type': 'pytest.skip', 'message': ns['EXACT_POSIX_SKIPS'][node]}
                            if node in ns['EXACT_POSIX_SKIPS'] else None} for node in nodes[name]]
                skipped = sum(case['outcome'] == 'SKIPPED' for case in cases)
                records.append({'module': name, 'blob': module_rows[name]['blob'], 'status': 'PASS',
                    'pytest_exit': 0, 'cases': cases, 'errors': [], 'failed': 0, 'case_errors': 0,
                    'collected': len(cases), 'passed': len(cases) - skipped, 'skipped': skipped})
            result = {'status': 'PASS', 'mode': mode, 'producer_commit': source, 'producer_tree': tree,
                'collected': len(all_nodes), 'passed': len(all_nodes) - 6, 'skipped': 6,
                'unchanged_production_files': 3, 'unchanged_production_python_files': 2,
                'records': records, 'errors': [], 'module_blobs': constants['MODULES']}
            for key, subset in subsets.items():
                result[key + '_cases'] = subset['case_count']
                result[key + '_node_sha256'] = subset['nodeids_sha256']
            return result
        clean = [cohort('source'), cohort('installed')]
        assert ns['admit_cohort'](clean[0], 'source', profile) == ns['admit_cohort'](clean[1], 'installed', profile)
        passed('both complete synthetic receipts independently match frozen source expectations')

        def owner_inputs(label, mutate=None):
            incoming = workspace / label
            incoming.mkdir()
            wheel = b'Synthetic original wheel bytes; no application is built or executed.\n'
            proof = {'source_commit': source, 'source_tree': tree,
                'payload_files': expected['wheel_payload_files'],
                'required_runtime_files': expected['runtime_python_files'], 'wheel_sha256': sha(wheel)}
            raw = {ns['WHEEL']: wheel, 'application-source.json': encoded(proof),
                   'source-wheel-proof.json': encoded(dict(status='PASS', **proof))}
            base = {'schema': 1, 'source_commit': source, 'source_tree': tree,
                'bundled_python': True, 'bundled_model': True, 'bundled_ocr': True,
                'bundled_launcher': True, 'bundled_audio_runtime': False,
                'bundled_native_runtime': False,
                'files': {'wheelhouse/' + Path(ns['WHEEL']).name: proof['wheel_sha256'],
                          'application-source.json': sha(raw['application-source.json'])}}
            installed = dict(base, bundled_native_runtime=True,
                files=dict(base['files'], **{'native-runtime/synthetic.dll': '3' * 64}))
            raw['transfer-base-manifest.json'] = encoded(base)
            raw['installed-bundle-manifest.json'] = encoded(installed)
            bsha, isha = sha(raw['transfer-base-manifest.json']), sha(raw['installed-bundle-manifest.json'])
            assembly = {'schema': 1, 'status': 'ASSEMBLED_NOT_QUALIFIED', 'source_commit': source,
                'manifest_sha256': bsha, 'installation_route': 'owner-local',
                'setup_entrypoint': 'SetupOnThisPC.cmd', 'local_native_runtime': 'NOT_TRANSFERRED',
                'local_audio_runtime': 'NOT_TRANSFERRED', 'bundle': r'C:\synthetic\base'}
            raw['assembly.json'] = encoded(assembly)
            local = {'schema': 1, 'status': 'PASS', 'installation': 'PASS', 'audio': 'PASS',
                'process_cleanup': 'CONFIRMED', 'source_commit': source, 'source_tree': tree,
                'source_manifest_sha256': bsha, 'installed_manifest_sha256': isha,
                'wheel_sha256': proof['wheel_sha256'], 'source_bundle': assembly['bundle'],
                'bundle': r'C:\synthetic\installed',
                'installed_python': r'C:\synthetic\installed\.venv\Scripts\python.exe',
                'steps': [{'name': name, 'status': 'PASS', 'exit_code': 0} for name in (
                    'helper-venv', 'helper-pip', 'helper-wheel-install', 'native-prepare',
                    'native-attach', 'offline-install', 'local-audio')]}
            raw['local-install-receipt.json'] = encoded(local)
            owner = {'scope': 'ORIGINAL_TRANSFER_B_TO_ACTUAL_OWNER_INSTALLED_I',
                'source_commit': source, 'source_tree': tree,
                'base_manifest': ns['identity'](raw['transfer-base-manifest.json']),
                'installed_manifest': ns['identity'](raw['installed-bundle-manifest.json']),
                'assembly_receipt_sha256': sha(raw['assembly.json']),
                'setup_receipt_sha256': sha(raw['local-install-receipt.json']),
                'application_wheel': {'path': 'wheelhouse/' + Path(ns['WHEEL']).name,
                                      'sha256': proof['wheel_sha256']}, 'bundle': local['bundle']}
            pair = copy.deepcopy(clean)
            for mode, record in zip(('source', 'installed'), pair):
                if mutate:
                    mutate(record)
                record.update(owner_before=owner, owner_after=owner)
                if mode == 'installed':
                    record.update(exact_source_installed_case_identity=True,
                        installed_package_and_original_complete_seal='UNCHANGED',
                        installed_identity={'declared_python_files': expected['runtime_python_files']})
                raw['focused-' + mode + '-cohort.json'] = encoded(record)
            raw['actual-owner-cmd/receipt.json'] = encoded({'schema': 'resonance.owner-command/1',
                'status': 'PASS', 'source_commit': source, 'source_tree': tree,
                'entrypoint': 'SetupOnThisPC.cmd', 'process_type': 'JobProcess', 'exit_code': 0,
                'process_cleanup': 'CONFIRMED', 'transfer_base_unchanged': True,
                'base_manifest_sha256': bsha, 'installed_manifest_sha256': isha,
                'local_install_receipt_sha256': sha(raw['local-install-receipt.json']), 'errors': []})
            tested = {'schema': 'resonance.owner-tested-wheel/1', 'status': 'PASS',
                'source_commit': source, 'source_tree': tree, 'source_run_id': profile['run_id'],
                'source_run_attempt': profile['run_attempt'], 'source_job': profile['job_key'],
                'source_job_name': profile['job_name'], 'source_workflow': profile['workflow_path'],
                'scope': 'ORIGINAL_WHEEL_FROM_UNCHANGED_TRANSFER_B_AND_ACTUAL_OWNER_INSTALLED_I',
                'consumer_admission': 'REQUIRES_FINAL_SUCCESS_OF_THIS_EXACT_OWNER_RUN_AND_JOB',
                'wheel_rebuilt_for_retention': False, 'transferred_supplemental_runtime': False,
                'transferred_ffmpeg': False, 'payload_files': expected['wheel_payload_files'],
                'required_runtime_files': expected['runtime_python_files'],
                'base_manifest_sha256': bsha, 'installed_manifest_sha256': isha}
            for key, name in ns['REFERENCES'].items():
                tested[key] = dict(relative_path=name, **ns['identity'](raw[name]))
            raw['tested-application-wheel.json'] = encoded(tested)
            assert set(raw) == set(ns['SELECTED'])
            for name, data in raw.items():
                path = incoming / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            return incoming, proof
        incoming, proof = owner_inputs('complete-synthetic-owner')
        admitted = ns['admit_owner_inputs'](incoming, proof, profile)
        assert admitted['status'] == 'EXACT_OWNER_TESTED_WHEEL_ADMITTED'
        assert admitted['source_expectations_sha256'] == ns['expectations_digest'](expected)
        passed('existing full eleven-input owner admission integrates source-first checks')
        bad, bad_proof = owner_inputs('paired-omitted-owner', lambda record: next(
            row for row in record['records'] if row['module'] == subject)['cases'].pop())
        refuse('both receipts omit same case despite internally correct original-byte references',
               lambda: ns['admit_owner_inputs'](bad, bad_proof, profile))
        manifest = incoming / 'transfer-base-manifest.json'
        manifest.write_bytes(b' ' + manifest.read_bytes())
        refuse('raw B manifest byte change is still refused before coherent-proof admission',
               lambda: ns['admit_owner_inputs'](incoming, proof, profile), 'Retained input hash differs')

        def pair_refused(name, mutate):
            pair = copy.deepcopy(clean)
            for record in pair:
                mutate(record)
            comparable = [{k: v for k, v in record.items() if k != 'mode'} for record in pair]
            assert comparable[0] == comparable[1], 'Negative must preserve misleading mutual parity'
            for mode, record in zip(('source', 'installed'), pair):
                try:
                    ns['admit_cohort'](record, mode, profile)
                except ValueError:
                    pass
                else:
                    raise AssertionError((name, mode, 'unexpectedly admitted'))
            passed(name + ' (source and installed each refuse)')
        def row(record, name=subject):
            return next(item for item in record['records'] if item['module'] == name)
        pair_refused('same primary case omitted in both otherwise matching receipts',
                     lambda record: row(record)['cases'].pop())
        pair_refused('same primary case substituted in both with unchanged counts',
                     lambda record: row(record)['cases'][0].__setitem__('nodeid', subject + '::test_substituted'))
        pair_refused('one required focused module omitted from both',
                     lambda record: record['records'].remove(row(record)))
        pair_refused('wrong module row blob in both',
                     lambda record: row(record).__setitem__('blob', '0' * 40))
        pair_refused('wrong per-module count in both',
                     lambda record: row(record).__setitem__('collected', row(record)['collected'] + 1))
        pair_refused('new POSIX skip reason in both',
                     lambda record: row(record, skip_module)['cases'][1]['skip'].__setitem__('message', 'New exception'))
        pair_refused('duplicate primary node in both with unchanged counts',
                     lambda record: row(record)['cases'][1].__setitem__('nodeid', row(record)['cases'][0]['nodeid']))
        for label, mutate, check in (
            ('wrong frozen per-module node fingerprint',
             lambda value: value['modules'][subject].__setitem__('nodeids_sha256', '0' * 64),
             lambda: ns['admit_cohort'](clean[0], 'source', profile)),
            ('wrong final controller blob', lambda value: value.__setitem__('controller_blob', '0' * 40),
             lambda: ns['verify_source_expectations'](product / 'carr-library')),
        ):
            ns['SOURCE_EXPECTATIONS'] = copy.deepcopy(expected)
            mutate(ns['SOURCE_EXPECTATIONS'])
            refuse(label, check)
        for missing in ns['MANDATORY_CONTRACT_MODULES']:
            candidate = copy.deepcopy(expected)
            candidate['paired_contracts']['module_blobs'].pop(missing)
            for gate in candidate['paired_contracts']['gates'].values():
                gate['selectors'].remove(missing)
            ns['SOURCE_EXPECTATIONS'] = candidate
            refuse('mandatory paired contract module omitted: ' + missing,
                   lambda: ns['binding'](), 'A mandatory paired whole module is absent.')
        for mode in ('source', 'installed'):
            candidate = copy.deepcopy(expected)
            candidate['paired_contracts']['gates'][mode]['selectors'].remove(ns['MANDATORY_CONTRACT_MODULES'][0])
            ns['SOURCE_EXPECTATIONS'] = candidate
            refuse(mode + ' gate omits a whole mandatory selector',
                   lambda: ns['binding'](), 'Paired whole-module selector coverage differs.')
        ns['SOURCE_EXPECTATIONS'] = expected
        changed = copy.deepcopy(expected)
        changed['paired_contracts']['module_blobs'][extra] = '0' * 40
        ns['SOURCE_EXPECTATIONS'] = changed
        refuse('an additional final-source module cannot use a different expected blob',
               lambda: ns['verify_source_expectations'](product / 'carr-library'))
        ns['SOURCE_EXPECTATIONS'] = expected

        run = {'id': profile['run_id'], 'workflow_id': profile['workflow_id'],
            'head_sha': source, 'head_branch': profile['branch'], 'path': profile['workflow_path'],
            'event': 'push', 'run_attempt': profile['run_attempt'], 'status': 'completed', 'conclusion': 'success'}
        job = {'id': profile['job_id'], 'run_id': profile['run_id'], 'head_sha': source,
            'name': profile['job_name'], 'status': 'completed', 'conclusion': 'success', 'runner_id': 7,
            'steps': [{'name': gate_names[mode], 'status': 'completed', 'conclusion': 'success'}
                      for mode in ('source', 'installed')]}
        jobs = {'total_count': 1, 'jobs': [job]}
        assert ns['admit_run'](run, jobs, profile)['status'] == 'SUCCESS'
        passed('actual-shape focused69 plus contract-only modules and successful paired provider steps admit')
        for mode in ('source', 'installed'):
            for state in ('skipped', 'failure', 'missing', 'duplicate'):
                variant = copy.deepcopy(jobs)
                steps = variant['jobs'][0]['steps']
                target = next(step for step in steps if step['name'] == gate_names[mode])
                if state == 'missing':
                    steps.remove(target)
                elif state == 'duplicate':
                    steps.append(copy.deepcopy(target))
                else:
                    target['conclusion'] = state
                refuse(mode + ' mandatory provider step ' + state + ' is refused',
                       lambda variant=variant: ns['admit_run'](run, variant, profile))
            step = ns['owner_contract_step'](owner_workflow.encode(), gate_names[mode])
            changed_step = (step.replace(b'python -B scripts/ci_check.py ',
                                         b'python -B scripts/ci_check.py --installed ', 1)
                            if mode == 'source' else step.replace(b' --installed --jobs 2 ', b' --jobs 2 ', 1))
            assert changed_step != step
            refuse(mode + ' contract invocation with wrong installed/source flag is refused',
                   lambda mode=mode, changed_step=changed_step: ns['owner_contract_command'](changed_step, mode))
        owner_path = product / profile_path
        owner_raw = owner_path.read_bytes()
        try:
            owner_path.write_bytes(owner_raw + b'\n# Unexpected raw workflow mutation.\n')
            refuse('raw owner workflow byte mutation is refused before receipt admission',
                   lambda: ns['verify_source_expectations'](product / 'carr-library'))
        finally:
            owner_path.write_bytes(owner_raw)

        git(product, 'worktree', 'add', '--quiet', '--detach', str(control), source)
        bound_helper = assignment(helper_raw.decode(), 'PROFILE', profile)
        bound_helper = assignment(bound_helper, 'SOURCE_EXPECTATIONS', expected)
        bound_env = {key: str(profile[field]) for field, key in paired.items()}
        bound_env['PRODUCT_SOURCE_COHORT_SHA256'] = ns['expectations_digest'](expected)
        bound_workflow = workflow_raw.decode()
        for key, value in bound_env.items():
            pattern = re.compile(r'^  ' + re.escape(key) + r': [^\n]*\n', re.M)
            assert len(pattern.findall(bound_workflow)) == 1
            bound_workflow = pattern.sub(lambda match: '  ' + key + ': ' + repr(value) + '\n', bound_workflow)
        for rel, text in (('.github/scripts/admit_owner_nvda_wheel.py', bound_helper),
                          ('.github/workflows/resonance-owner-wheel-nvda.yml', bound_workflow)):
            path = control / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git(control, 'add', '--all')
        git(control, 'commit', '--quiet', '-m', 'Synthetic bound two-control child')
        control_commit = git(control, 'rev-parse', 'HEAD')
        assert git(control, 'show', '-s', '--format=%P', 'HEAD').split() == [source]
        assert git(control, 'diff', '--name-only', source, 'HEAD').splitlines() == [
            '.github/scripts/admit_owner_nvda_wheel.py', '.github/workflows/resonance-owner-wheel-nvda.yml']
        bind_step = next(step['run'] for step in workflow['jobs']['actual-installed-nvda']['steps']
                         if step.get('name') == 'Bind the separate control and unchanged complete product source')
        env = dict(bound_env, GITHUB_WORKSPACE=str(workspace), GITHUB_SHA=control_commit)
        with mock.patch.dict(os.environ, env, clear=True), chdir(product / 'carr-library'):
            exec(precheck_code, {})
            # Suppress the synthetic SOURCE_BOUND receipt; preserve only its test verdict.
            with mock.patch('builtins.print'):
                exec(compile(bind_step, 'bound_control_source_guard', 'exec'), {})
        bound_receipt = json.loads((product / 'carr-library/ci-results/source-binding.json').read_bytes())
        assert bound_receipt['source_expectations_sha256'] == bound_env['PRODUCT_SOURCE_COHORT_SHA256']
        assert 'scripts/prepare_nvda_portable.py' in bound_receipt['preserved_inputs']
        passed('proper bound control positive: real Git single parent exact two paths source map and workflow guard')
        merge = subprocess.check_output(['git', '-c', 'user.name=Synthetic admission review',
            '-c', 'user.email=fixture@example.invalid', '-C', str(control), 'commit-tree',
            git(control, 'rev-parse', 'HEAD^{tree}'), '-p', source, '-p', control_commit],
            input='Synthetic forbidden second parent\n', text=True).strip()
        git(control, 'checkout', '--quiet', '--detach', merge)
        with mock.patch.dict(os.environ, dict(env, GITHUB_SHA=merge), clear=True), chdir(product / 'carr-library'):
            refuse('merge with first parent S and same two-file delta is refused',
                   lambda: exec(compile(bind_step, 'extra_parent_guard', 'exec'), {}))

    result = {'schema': 'resonance.offline-combined-consumer-review/1',
        'python': sys.version, 'helper_python_3_11_syntax': 'PASS',
        'baseline_inert_helper_sha256': sha(baseline_raw),
        'status': 'PASS_SYNTHETIC_OFFLINE_ADMISSION_ONLY', 'check_count': len(checks), 'checks': checks,
        'draft_helper': {'bytes': len(helper_raw), 'sha256': sha(helper_raw)},
        'draft_workflow': {'bytes': len(workflow_raw), 'sha256': sha(workflow_raw)},
        'mandatory_paired_contract_paths': list(ns['MANDATORY_CONTRACT_MODULES']),
        'independent_source_fixture': 'Temporary local Git repository with the original 69 focused modules; four mandatory modules and an additional source-specific module execute through separate paired contract steps. Synthetic case identities and receipts.',
        'final_source_bound': False, 'real_producer_receipts_admitted': False,
        'api_network': 'NOT_RUN', 'artifact_download': 'NOT_RUN', 'application_rebuild': 'NOT_RUN',
        'native_nvda': 'NOT_RUN', 'consumer_activation': 'NOT_RUN',
        'portable_nvda_extraction': 'PUBLIC_6B_INVOCATION_PRESERVED; NOT_EXECUTED'}
    args.output.write_bytes(encoded(result))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
