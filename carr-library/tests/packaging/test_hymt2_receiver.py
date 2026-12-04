"""All six original and four parent-transport oracles; ordinary finite source fixtures only."""
from contextlib import redirect_stdout
from copy import deepcopy
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('hymt2_receiver_under_test',
    ROOT / 'scripts/qualify_res09_hymt2_receiver.py')
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


def encoded(value):
    return json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False).encode('utf-8') + b'\n'


def result_for(ids):
    return {'selected_ids': list(ids), 'nodes': [
        {'id': node, 'status': 'PASS', 'events': ['PASS']} for node in ids],
        'tests_run': len(ids), 'failures': 0, 'errors': 0, 'skips': 0,
        'expected_failures': 0, 'unexpected_successes': 0, 'seconds': .125}


def completed_sources(folder, manifest):
    identity = {'synthetic_identity': 'receiver fixture only'}
    (folder / 'identity.json').write_bytes(encoded({'schema': 'res09-hymt2-receiver/1',
        'phase': 'identity', 'status': 'PASS', 'identity_before': identity, 'identity_after': identity}))
    for group in subject.GROUPS:
        rows = []
        for index, relative in enumerate(manifest['groups'][group]):
            child = folder / (group + '-' + str(index).zfill(2))
            child.mkdir()
            child_report = {'schema': 'res09-hymt2-receiver/1', 'phase': 'child', 'status': 'PASS',
                'identity_before': identity, 'identity_after': identity, 'module': relative,
                'network_scope': 'numeric-loopback' if group == 'loopback' else 'offline',
                'result': result_for(manifest['modules'][relative]['ids'])}
            (child / 'child.json').write_bytes(encoded(child_report))
            process = {'status': 'PASS', 'returncode': 0, 'pid': 41, 'owned_family_settled': True}
            for kind in ('stdout', 'stderr'):
                raw = ('Explicit inert original ' + group + ' ' + kind + '\n').encode('ascii')
                (child / ('required.' + kind + '.log')).write_bytes(raw)
                process[kind] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
            (child / 'required.process.json').write_bytes(encoded(process))
            rows.append(subject.check_child(child, relative, group, manifest, identity))
        (folder / (group + '.json')).write_bytes(encoded({'schema': 'res09-hymt2-receiver/1',
            'phase': group, 'status': 'PASS', 'identity_before': identity, 'identity_after': identity,
            'module_results': rows, 'passed': subject.COUNTS[group]}))
    return {'identity_before': identity}


def native_fixture():
    lock = json.loads((ROOT / 'packaging/hymt2-qualification/source-lock.json').read_bytes())
    recipe = subject.expected_recipe()
    original_roles = {'bos': {'id': 127958, 'piece': '<|startoftext|>'},
                      'eos': {'id': 3, 'piece': '$'},
                      'eot': {'id': 127960, 'piece': '<|eos|>'}}
    roles = {'bos': {'id': 127958, 'piece': '<|startoftext|>'},
             'eos': {'id': 127967, 'piece': '<|extra_5|>'},
             'eot': {'id': 127960, 'piece': '<|eos|>'}, 'eom': None}
    eog = [{'id': 127957, 'piece': '<|endoftext|>'},
           {'id': 127960, 'piece': '<|eos|>'}, {'id': 127967, 'piece': '<|extra_5|>'}]
    observed = {'roles': {key: value for key, value in roles.items() if value is not None},
                'eog': eog, 'original_log_bytes': 25, 'original_log_sha256': '1' * 64}
    qualification = {'schema': 'res09-hymt2-source-qualification/1',
        'status': 'SOURCE_NATIVE_PROTOCOL_PASS', 'native_protocol': 'PASS',
        'quality_acceptance': 'NOT_ACCEPTED', 'linguistic_quality': 'NOT_REVIEWED',
        'source': dict(commit=subject.PRODUCT, tree=subject.PRODUCT_TREE, clean=True,
                       application_installed=False, application_source_tree=subject.SOURCE_TREE,
                       base_product='0c5c8fa6a22f7456a960084a8d4980a20575bb2d'),
        'model': lock['model'], 'sampling': recipe['sampling'], 'prompt': lock['prompt'],
        'evaluation_recipe': deepcopy(recipe),
        'runtime': {'release': lock['runtime']['release'], 'source_commit': lock['runtime']['revision'],
                    'archive': lock['runtime']['archive'], 'files': lock['runtime']['files']},
        'original_metadata_and_notices': lock['originals'], 'accepted_metadata_proof': lock['inspection'],
        'retained_inputs_reverified_after_family_settlement': True,
        'original_pair_frames': dict(frozen64=64, previous16=16, fresh16=16),
        'frozen_cases': 64, 'previous_cases': 16, 'fresh_cases': 16,
        'server_process': {'pid': 41, 'owned_family_settled': True},
        'probe_process': {'pid': 42, 'owned_family_settled': True, 'status': 'PASS', 'returncode': 0},
        'effective_native_token_plan': {'header_rewritten': False,
            'argv_overrides': ['tokenizer.ggml.eos_token_id=int:127967'],
            'original_declared_roles': original_roles,
            'native_eog_before_override': [
                {'id': 3, 'piece': '$'}, {'id': 127957, 'piece': '<|endoftext|>'},
                {'id': 127960, 'piece': '<|eos|>'}],
            'role_correction': {'key': 'tokenizer.ggml.eos_token_id',
                'original_eos': {'id': 3, 'piece': '$'},
                'effective_eos': {'id': 127967, 'piece': '<|extra_5|>'},
                'preserved_eot': {'id': 127960, 'piece': '<|eos|>'},
                'base_config_eos_id': 127960, 'generation_config_eos_ids': [127960, 127967]},
            'effective_roles': roles, 'effective_eog': eog},
        'server': {'effective_loaded_tokens': deepcopy(observed)},
        'effective_loaded_tokens_after_settlement': deepcopy(observed)}
    rows = []
    for direction in ('en-uk', 'uk-en'):
        for prefix, count in (('Q', 32), ('H', 8), ('T', 8)):
            for i in range(1, count + 1):
                rows.append({'direction': direction, 'id': prefix + str(i).zfill(3),
                    'source': 'public fixture', 'derivative': 'synthetic output',
                    'source_sha256': hashlib.sha256(b'public fixture').hexdigest(),
                    'derivative_sha256': hashlib.sha256(b'synthetic output').hexdigest(),
                    'response_admitted': True, 'quality_acceptance': 'NOT_ACCEPTED',
                    'recipe_id': subject.RECIPE_ID, 'requested_sampling': deepcopy(recipe['sampling']),
                    'observed_sampling': deepcopy(recipe['sampling'])})
    probe = {'status': 'NATIVE_PROTOCOL_PASS', 'source_commit': subject.PRODUCT,
             'quality_acceptance': 'NOT_ACCEPTED', 'evaluation_recipe': deepcopy(recipe), 'cases': rows}
    files = {'fixture.json': {'bytes': 2, 'sha256': hashlib.sha256(b'{}').hexdigest()},
             'evaluation-recipe-input.json': {key: recipe['input'][key] for key in ('bytes', 'sha256')}}
    # These are consumer-shape fixtures. No actual header/server bytes or native
    # tokenization are asserted by this ordinary source oracle.
    return qualification, {'qualification': qualification, 'files': files}, files, probe, lock



def selected_owner():
    owner = sys.modules.get('_hymt2_selected_owner')
    if owner is None:
        import qualify_res09_hymt2_source as owner
    manifest, _ = subject.inventory()
    expected = manifest['product_files']['carr-library/scripts/qualify_res09_hymt2_source.py']
    subject.require(subject.gitblob(subject.read(Path(owner.__file__))) == expected,
                    'The transport fixture must use the exact selected owner source.')
    return owner


def native_retention_fixture(owner, evidence, destination, argv, process=None):
    """Inert closed files matching the real producer/consumer API, no native work."""
    destination.mkdir()
    (destination / 'probe').mkdir()
    (destination / 'probe/original.txt').write_bytes(b'\x00\xfforiginal public bytes\r\n')
    qualification = {'schema': 'res09-hymt2-source-qualification/1', 'status': 'FAIL',
        'source': subject.expected_native_source(), 'native_protocol': 'NOT_RUN',
        'quality_acceptance': 'NOT_ACCEPTED', 'linguistic_quality': 'NOT_REVIEWED',
        'original_pair_frames': dict(frozen64=0, previous16=0, fresh16=0)}
    owner.save(destination / 'qualification.json', qualification)
    lock = {'originals': {}}
    files = owner.collect_evidence(destination, lock)
    provenance = {'qualification': qualification, 'files': files}
    owner.save(destination / 'provenance.json', provenance)
    compact = io.StringIO()
    with redirect_stdout(compact):
        authority = owner.publish_original_output(destination, provenance, parent_owned=True)
    evidence.mkdir(exist_ok=True)
    (evidence / 'native-command.stdout.log').write_bytes(compact.getvalue().encode('ascii'))
    (evidence / 'native-command.stderr.log').write_bytes(b'Explicit inert original child stderr\n')
    row = {} if process is None else process
    row.update(command=list(argv), pid=41, returncode=7, owned_family_settled=True, status='FAIL')
    for kind in ('stdout', 'stderr'):
        row[kind] = subject.file_row(evidence / ('native-command.' + kind + '.log'))[1]
    owner.save(evidence / 'native-command.process.json', row)
    return row, lock, authority


def primary_output():
    return io.TextIOWrapper(io.BytesIO(), encoding='utf-8', newline='\n', write_through=True)


def native_frames(output):
    output.flush()
    return [json.loads(line.split(' ', 1)[1]) for line in output.buffer.getvalue().decode('utf-8').splitlines()
            if line.startswith('RES09_HYMT2_NATIVE_ORIGINAL ')]


class ReceiverOracles(unittest.TestCase):
    def test_exact_manifest_retains_all_56_product_and_six_receiver_methods(self):
        manifest, _ = subject.inventory()
        self.assertEqual([sum(len(manifest['modules'][p]['ids']) for p in manifest['groups'][group])
                          for group in subject.GROUPS], [10, 60, 11])
        self.assertEqual(len(manifest['compiled_product']), 13)
        self.assertEqual(manifest['evaluation_recipe'], subject.expected_recipe())
        self.assertEqual(manifest['runtime']['dependency'], 'filelock==3.29.0')
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve() / 'cases.json'
            for field in ('commit', 'tree', 'source_tree', 'ci_check_blob'):
                changed = deepcopy(manifest)
                changed['product'][field] = '0' * 40
                path.write_bytes(encoded(changed))
                with patch.object(subject, 'MANIFEST', path), self.assertRaises(AssertionError):
                    subject.inventory()
            changed = deepcopy(manifest)
            changed['evaluation_recipe']['id'] = subject.BASELINE_RECIPE
            path.write_bytes(encoded(changed))
            with patch.object(subject, 'MANIFEST', path), self.assertRaises(AssertionError):
                subject.inventory()
            changed = deepcopy(manifest)
            changed['modules'][manifest['groups']['common'][0]]['ids'].pop()
            path.write_bytes(encoded(changed))
            with patch.object(subject, 'MANIFEST', path), self.assertRaises(AssertionError):
                subject.inventory()

    def test_real_whole_unittest_adapter_refuses_failure_skip_xfail_xpass_and_subtest(self):
        variants = {
            'pass': '    def test_case(self):\n        self.assertEqual(2 + 2, 4)\n',
            'failure': '    def test_case(self):\n        self.fail("finite ordinary assertion")\n',
            'skip': '    @unittest.skip("explicit inert fixture")\n    def test_case(self):\n        pass\n',
            'xfail': '    @unittest.expectedFailure\n    def test_case(self):\n        self.fail("expected fixture")\n',
            'xpass': '    @unittest.expectedFailure\n    def test_case(self):\n        pass\n',
            'subtest': '    def test_case(self):\n        with self.subTest(row=1):\n            self.fail("finite subtest")\n',
        }
        # Explicit normal Python source; no timers, unsafe memory or subprocess.
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve() / 'ordinary_fixture.py'
            for name, body in variants.items():
                with self.subTest(name=name):
                    path.write_text('import unittest\nclass Boundary(unittest.TestCase):\n' + body,
                                    encoding='utf-8')
                    observed = subject.execute_module(path, ['Boundary.test_case'], stream=io.StringIO())
                    self.assertEqual(observed['tests_run'], 1)
                    if name == 'pass':
                        subject.verify_result(observed, ['Boundary.test_case'])
                    else:
                        with self.assertRaises(AssertionError):
                            subject.verify_result(observed, ['Boundary.test_case'])
            path.write_text('import unittest\nclass Boundary(unittest.TestCase):\n' + variants['pass'],
                            encoding='utf-8')
            for wrong in ([], ['Boundary.test_other'], ['Boundary.test_case'] * 2):
                with self.assertRaises(AssertionError):
                    subject.execute_module(path, wrong, stream=io.StringIO())

    def test_finalization_reopens_original_nodes_logs_process_and_source_identity(self):
        manifest, _ = subject.inventory()
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            report = completed_sources(folder, manifest)
            subject.finalize(folder, manifest, report)
            self.assertEqual(report['totals']['passed'], 81)
            self.assertEqual(report['totals']['product_methods'], 71)
            target = folder / 'common-00/required.stderr.log'
            original = target.read_bytes()
            target.write_bytes(original + b'changed after execution')
            with self.assertRaises(AssertionError):
                subject.finalize(folder, manifest, report)
            target.write_bytes(original)
            child_path = folder / 'loopback-00/child.json'
            original_child = child_path.read_bytes()
            for change in (lambda row: row.update(identity_after={'wrong': True}),
                           lambda row: row['result']['nodes'].pop(),
                           lambda row: row['result'].update(skips=1)):
                row = json.loads(original_child)
                change(row)
                child_path.write_bytes(encoded(row))
                with self.assertRaises(AssertionError):
                    subject.finalize(folder, manifest, report)
            child_path.write_bytes(original_child)
            process_path = folder / 'common-00/required.process.json'
            process = json.loads(process_path.read_bytes())
            process['owned_family_settled'] = False
            process_path.write_bytes(encoded(process))
            with self.assertRaises(AssertionError):
                subject.finalize(folder, manifest, report)

    def test_direct_native_selection_cannot_bypass_any_original_source_receipt(self):
        manifest, _ = subject.inventory()
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            with patch.object(subject, 'runtime') as runtime:
                with self.assertRaises(FileNotFoundError):
                    subject.run_native(folder / 'not-product', folder, folder / 'native',
                                       manifest, SimpleNamespace(), {'identity_before': {}})
            runtime.assert_not_called()
            self.assertFalse((folder / 'native').exists())

    def test_native_requires_actual_source_runtime_owners_and_effective_loaded_eog(self):
        values = native_fixture()
        subject.native_contract(*values)
        changes = [
            lambda v: v[0]['server_process'].update(owned_family_settled=False),
            lambda v: v[0]['probe_process'].update(pid=True),
            lambda v: v[0]['probe_process'].update(returncode=1),
            lambda v: v[0]['source'].update(commit='0' * 40),
            lambda v: v[0].update(model={'other_family': True}),
            lambda v: v[0].update(retained_inputs_reverified_after_family_settlement=False),
            lambda v: v[1].update(files={}),
            lambda v: v[0]['runtime'].update(files={}),
            lambda v: v[0].update(original_metadata_and_notices={}),
            lambda v: v[0]['effective_native_token_plan'].update(header_rewritten=True),
            lambda v: v[0]['effective_native_token_plan'].update(argv_overrides=['tokenizer.ggml.eot_token_id=int:42']),
            lambda v: v[0]['effective_native_token_plan'].update(argv_overrides=[]),
            lambda v: v[0]['effective_native_token_plan'].update(argv_overrides=['tokenizer.ggml.eot_token_id=int:127967']),
            lambda v: v[0]['effective_native_token_plan']['original_declared_roles']['eos'].update(id=127960, piece='<|eos|>'),
            lambda v: v[0]['effective_native_token_plan']['original_declared_roles'].update(eom={'id': 127967, 'piece': '<|extra_5|>'}),
            lambda v: v[0]['effective_native_token_plan']['native_eog_before_override'].pop(0),
            lambda v: v[0]['effective_native_token_plan']['role_correction'].update(preserved_eot={'id': 127967, 'piece': '<|extra_5|>'}),
            lambda v: v[0]['effective_native_token_plan']['role_correction'].update(generation_config_eos_ids=[127960]),
            lambda v: v[0]['server']['effective_loaded_tokens']['eog'].pop(),
            lambda v: v[0]['effective_loaded_tokens_after_settlement']['roles'].pop('eos'),
        ]
        def change_every_loaded_eot(candidate):
            plan = candidate[0]['effective_native_token_plan']
            plan['effective_roles']['eot'] = {'id': 127967, 'piece': '<|extra_5|>'}
            for observed in (candidate[0]['server']['effective_loaded_tokens'],
                             candidate[0]['effective_loaded_tokens_after_settlement']):
                observed['roles']['eot'] = {'id': 127967, 'piece': '<|extra_5|>'}
        changes.append(change_every_loaded_eot)
        for change in changes:
            candidate = deepcopy(values)
            change(candidate)
            with self.subTest(change=repr(change)), self.assertRaises(AssertionError):
                subject.native_contract(*candidate)

    def test_native_cannot_drop_original_case_hide_refusal_or_promote_quality(self):
        changes = [
            lambda v: v[3]['cases'].pop(),
            lambda v: v[3]['cases'].__setitem__(0, deepcopy(v[3]['cases'][1])),
            lambda v: v[3]['cases'][0].update(response_admitted=False),
            lambda v: v[3]['cases'][0].update(derivative_sha256='0' * 64),
            lambda v: v[3]['cases'][0].update(quality_acceptance='PASS'),
            lambda v: v[0].update(linguistic_quality='PASS'),
            lambda v: v[0].update(quality_acceptance='ACCEPTED'),
            lambda v: v[0].pop('evaluation_recipe'),
            lambda v: v[0]['evaluation_recipe'].update(id=subject.BASELINE_RECIPE),
            lambda v: v[0]['sampling'].update(temperature=0.7),
            lambda v: v[2].pop('evaluation-recipe-input.json'),
            lambda v: v[3].pop('evaluation_recipe'),
            lambda v: v[3]['cases'][0].update(recipe_id=subject.BASELINE_RECIPE),
            lambda v: v[3]['cases'][0]['requested_sampling'].update(temperature=0.7),
            lambda v: v[3]['cases'][0]['observed_sampling'].update(temperature=0.7),
            lambda v: v[3]['cases'][0]['observed_sampling'].update(temperature=False),
            lambda v: v[3]['cases'][0]['observed_sampling'].update(seed=42.0),
            lambda v: v[3]['cases'][0].pop('observed_sampling'),
        ]
        for change in changes:
            candidate = deepcopy(native_fixture())
            change(candidate)
            with self.subTest(change=repr(change)), self.assertRaises(AssertionError):
                subject.native_contract(*candidate)



    def test_parent_frames_complete_source_bound_files_after_exact_settled_owner(self):
        owner = selected_owner()
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            evidence, destination = root / 'source-evidence', root / 'native-originals'
            argv = ['explicit-inert-command', '--parent-evidence']
            process, lock, authority = native_retention_fixture(owner, evidence, destination, argv)
            report, output = {}, primary_output()
            before = {p.relative_to(destination).as_posix(): p.read_bytes()
                      for p in destination.rglob('*') if p.is_file()}
            try:
                with redirect_stdout(output):
                    retained = subject.retain_native_originals(
                        owner, evidence, destination, argv, deepcopy(process), lock, report)
                self.assertEqual(retained['status'], 'ORIGINALS_FRAMED')
                self.assertEqual(retained['mode'], 'closed-child-authority')
                self.assertEqual(retained['authority'], authority)
                self.assertEqual(retained['quality_acceptance'], 'NOT_ACCEPTED')
                self.assertIs(report['original_evidence_transport'], retained)
                frames = native_frames(output)
                self.assertEqual(frames[-1]['kind'], 'evidence-complete')
                self.assertEqual(frames[-1]['status'], 'FAIL')
                self.assertEqual(frames[-1]['source'], subject.expected_native_source())
                for name, original in before.items():
                    reproduced = b''.join(base64.b64decode(row['base64'], validate=True) for row in frames
                        if row['kind'] == 'data' and row['path'] == name)
                    self.assertEqual(reproduced, original)
                    self.assertEqual((destination / name).read_bytes(), original)
            finally:
                output.close()

    def test_parent_reopened_provenance_and_mutated_inventory_are_retained_without_admission(self):
        owner = selected_owner()
        changes = ('provenance-bytes', 'qualification', 'original-file', 'wrong-source',
                   'missing-authority', 'duplicate-authority', 'oversize-authority')
        for change in changes:
            with self.subTest(change=change), TemporaryDirectory() as temporary:
                root = Path(temporary).resolve()
                evidence, destination = root / 'source-evidence', root / 'native-originals'
                argv = ['explicit-inert-command', '--parent-evidence']
                process, lock, authority = native_retention_fixture(owner, evidence, destination, argv)
                if change == 'provenance-bytes':
                    path = destination / 'provenance.json'
                    path.write_bytes(path.read_bytes() + b' ')
                elif change == 'qualification':
                    path = destination / 'qualification.json'
                    row = json.loads(path.read_bytes())
                    row['source']['commit'] = '0' * 40
                    path.write_bytes(encoded(row))
                elif change == 'original-file':
                    (destination / 'probe/original.txt').write_bytes(b'changed closed original')
                else:
                    path = evidence / 'native-command.stdout.log'
                    if change == 'wrong-source':
                        authority['source']['commit'] = '0' * 40
                        raw = (owner.EVIDENCE_AUTHORITY_PREFIX + json.dumps(authority) + '\n').encode('ascii')
                    elif change == 'missing-authority':
                        raw = b''
                    elif change == 'duplicate-authority':
                        raw = path.read_bytes() * 2
                    else:
                        raw = owner.EVIDENCE_AUTHORITY_PREFIX.encode('ascii') + b' ' * 16384 + b'{}\n'
                    path.write_bytes(raw)
                    process['stdout'] = subject.file_row(path)[1]
                    (evidence / 'native-command.process.json').write_bytes(encoded(process))
                report, output = {}, primary_output()
                try:
                    with redirect_stdout(output), self.assertRaises((AssertionError, ValueError)):
                        subject.retain_native_originals(
                            owner, evidence, destination, argv, deepcopy(process), lock, report)
                    retained = report['original_evidence_transport']
                    self.assertEqual(retained['status'], 'FAIL')
                    self.assertEqual(retained['mode'], 'partial-parent-retention')
                    self.assertEqual(retained['quality_acceptance'], 'NOT_ACCEPTED')
                    frames = native_frames(output)
                    self.assertEqual(frames[-1]['kind'], 'evidence-complete')
                    self.assertEqual(frames[-1]['status'], 'PARTIAL_ORIGINALS_NOT_ACCEPTED')
                    for name in ('provenance.json', 'qualification.json', 'probe/original.txt'):
                        reproduced = b''.join(base64.b64decode(row['base64'], validate=True) for row in frames
                            if row['kind'] == 'data' and row['path'] == name)
                        self.assertEqual(reproduced, (destination / name).read_bytes())
                finally:
                    output.close()

    def test_parent_requires_positive_exact_owner_before_any_evidence(self):
        owner = selected_owner()
        for change in ('unsettled', 'changed-pid', 'changed-command', 'boolean-pid', 'missing'):
            with self.subTest(change=change), TemporaryDirectory() as temporary:
                root = Path(temporary).resolve()
                evidence, destination = root / 'source-evidence', root / 'native-originals'
                argv = ['explicit-inert-command', '--parent-evidence']
                process, lock, _ = native_retention_fixture(owner, evidence, destination, argv)
                expected = deepcopy(process)
                if change == 'unsettled':
                    process['owned_family_settled'] = False
                    expected['owned_family_settled'] = False
                elif change == 'changed-pid':
                    process['pid'] += 1
                elif change == 'changed-command':
                    process['command'] = ['another-command']
                elif change == 'boolean-pid':
                    process['pid'] = expected['pid'] = True
                path = evidence / 'native-command.process.json'
                path.write_bytes(encoded(process))
                if change == 'missing':
                    path.unlink()
                output = primary_output()
                try:
                    with patch.object(owner, 'collect_evidence') as collect, redirect_stdout(output):
                        with self.assertRaises((AssertionError, FileNotFoundError)):
                            subject.retain_native_originals(
                                owner, evidence, destination, argv, expected, lock, {})
                    collect.assert_not_called()
                    output.flush()
                    self.assertEqual(output.buffer.getvalue(), b'')
                finally:
                    output.close()

    def test_native_command_failure_stays_primary_after_parent_framing_failure(self):
        owner = selected_owner()
        product = Path(owner.__file__).resolve().parents[2]
        original, later = RuntimeError('original owned command exit 7'), OSError('later parent frame write')
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            evidence, destination = root / 'source-evidence', root / 'native-originals'
            evidence.mkdir()
            report, output = {}, primary_output()
            def failed(argv, folder, label, seconds, *, env, record):
                self.assertEqual(folder, evidence)
                self.assertEqual(label, 'native-command')
                self.assertEqual(seconds, owner.TOTAL_SECONDS + 60)
                self.assertEqual(argv[-3:], ['--recipe', subject.RECIPE_ID, '--parent-evidence'])
                self.assertEqual(record, {})
                native_retention_fixture(owner, evidence, destination, argv, process=record)
                raise original
            try:
                with patch.object(subject, 'finalize'), patch.object(subject, 'runtime', return_value={}), \
                        patch.object(subject, 'os', SimpleNamespace(name='nt')), \
                        patch.object(owner, 'run_command', side_effect=failed), \
                        patch.object(owner, 'emit_original_evidence', side_effect=later), redirect_stdout(output):
                    with self.assertRaises(RuntimeError) as caught:
                        subject.run_native(product, evidence, destination, {}, owner, report)
                self.assertIs(caught.exception, original)
                self.assertTrue(report['native_process']['owned_family_settled'])
                self.assertEqual(report['native_process']['returncode'], 7)
                self.assertEqual(report['status'], 'FAIL')
                self.assertEqual(report['original_evidence_transport']['status'], 'FAIL')
                self.assertTrue(any('later parent frame write' in note for note in original.__notes__))
                self.assertIn(b'Explicit inert original child stderr', output.buffer.getvalue())
                self.assertEqual((destination / 'probe/original.txt').read_bytes(),
                                 b'\x00\xfforiginal public bytes\r\n')
            finally:
                output.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
