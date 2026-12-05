from __future__ import annotations

import ast
import copy
import hashlib
import json
import platform
from pathlib import Path


ROOT = Path('/tmp/resonance-final-inputidentity-fix-764ac38')
RECEIPT = Path('/tmp/resonance-completion26-764ac38/originals/execution/assets.json')
MESSAGE = 'An acquired owner asset differs from its immutable authority.'


def identity(raw):
    return {'blob': hashlib.sha1(b'blob ' + str(len(raw)).encode() + bytes([0]) + raw).hexdigest(),
            'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def pinned(path, blob):
    raw = path.read_bytes()
    assert identity(raw)['blob'] == blob
    return raw


def predicate_program(raw):
    text = raw.decode('utf-8')
    module = ast.parse(text)
    require = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == 'require')
    function = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == 'verified_inputs')
    statements = [n for n in ast.walk(function) if isinstance(n, ast.Expr)
                  and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name)
                  and n.value.func.id == 'require' and len(n.value.args) == 2
                  and isinstance(n.value.args[1], ast.Constant) and n.value.args[1].value == MESSAGE]
    assert len(statements) == 1
    selected = statements[0]
    program = ast.Module(body=[copy.deepcopy(require), copy.deepcopy(selected)], type_ignores=[])
    ast.fix_missing_locations(program)
    return compile(program, '<extracted-current-production-receipt-predicate>', 'exec'), {
        'require_source': ast.get_source_segment(text, require),
        'predicate_source': ast.get_source_segment(text, selected),
        'predicate_ast_sha256': hashlib.sha256(ast.dump(selected, include_attributes=False).encode()).hexdigest()}


def outcome(program, row, expected):
    namespace = {'__builtins__': {'type': type, 'dict': dict, 'set': set, 'ValueError': ValueError},
                 'row': copy.deepcopy(row), 'expected': copy.deepcopy(expected)}
    try:
        exec(program, namespace)
    except ValueError as error:
        assert str(error) == MESSAGE
        return {'accepted': False, 'error_type': type(error).__name__, 'message': str(error)}
    return {'accepted': True, 'error_type': None, 'message': None}


def main():
    old = pinned(ROOT / 'baseline-helper.py', '04ee1ef3e02e3a775f2e32ef225ed6e21e98a9a1')
    new = pinned(ROOT / 'finalize_successor_setup.py', 'd39ada53e0d59d1087b5100ed29ff3b983d8aec0')
    contract_raw = pinned(ROOT / 'immutable-input-contract.json', '1d49b650b129946041f3ee7607eb57edf30ab382')
    reader_raw = pinned(ROOT / 'immutable-finalization-reader.py', 'c076c08ade8a123759138534e7339348abc760ec')
    downloader_raw = pinned(ROOT / 'immutable-downloader.py', '267df4222b79fc6e9e975a62bb308dc1348e3445')
    receipt_raw = pinned(RECEIPT, '283b3c12d2a257fbd8b2be1a24fce2ceeedabfca')
    assert len(receipt_raw) == 2991
    assert hashlib.sha256(receipt_raw).hexdigest() == 'bbe2eccd8e2bd95671a031a68d06a340f10cd81718991a516b6e48083ebd4bb1'
    contract = json.loads(contract_raw)
    receipt = json.loads(receipt_raw)
    assert receipt['status'] == 'PASS' and receipt['qualification_commit'] == '58ca0c8ac613b58e220acfed9dc8a154d515390b'
    assignments = [n for n in ast.parse(reader_raw).body if isinstance(n, ast.Assign)
                   and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                   and n.targets[0].id == 'EXTRA_ASSETS']
    assert len(assignments) == 1
    expected = {**contract['files'], **ast.literal_eval(assignments[0].value)}
    assert set(expected) == set(receipt['inputs']) == {'setup', 'qualification', 'sources', 'guide_uk', 'guide_en'}
    old_program, old_source = predicate_program(old)
    new_program, new_source = predicate_program(new)
    results = []
    for key in ('setup', 'qualification', 'sources', 'guide_uk', 'guide_en'):
        authority, genuine = expected[key], receipt['inputs'][key]
        assert set(authority) == {'id', 'name', 'bytes', 'sha256'}
        assert set(genuine) == {'path', 'id', 'name', 'bytes', 'sha256'}
        assert {name: genuine[name] for name in authority} == authority
        rejected = outcome(old_program, genuine, authority)
        accepted = outcome(new_program, genuine, authority)
        assert rejected['accepted'] is False and accepted['accepted'] is True
        results.extend([{'asset': key, 'case': 'genuine_row_old_predicate', **rejected},
                        {'asset': key, 'case': 'genuine_row_new_predicate', **accepted}])
        mutations = []
        for field in ('id', 'name', 'bytes', 'sha256'):
            row = copy.deepcopy(genuine)
            if field in ('id', 'bytes'):
                row[field] += 1
            elif field == 'name':
                row[field] += '.changed'
            else:
                row[field] = ('0' if row[field][0] != '0' else '1') + row[field][1:]
            mutations.append(('changed_' + field, row))
        row = copy.deepcopy(genuine)
        row['unreviewed_extra'] = True
        mutations.append(('extra_field', row))
        for field in ('path', 'id', 'name', 'bytes', 'sha256'):
            row = copy.deepcopy(genuine)
            del row[field]
            mutations.append(('missing_' + field, row))
        assert len(mutations) == 10
        for case, row in mutations:
            result = outcome(new_program, row, authority)
            assert result['accepted'] is False
            results.append({'asset': key, 'case': case, 'mutated_row': row, **result})
    assert len(results) == 60
    assert sum(r['accepted'] for r in results) == 5
    assert RECEIPT.read_bytes() == receipt_raw
    assert (ROOT / 'baseline-helper.py').read_bytes() == old
    assert (ROOT / 'finalize_successor_setup.py').read_bytes() == new
    report = {
        'schema': 'resonance-finalizer-real-receipt-predicate-controls/1',
        'status': 'PASS_FOCUSED_REAL_RECEIPT_SCHEMA_CONTROLS',
        'scope': 'EXTRACTED_PRODUCTION_PREDICATE_ONLY_DATA_NO_NETWORK',
        'python': platform.python_version(),
        'actual_failure': {'run_id': 47533966224, 'job_id': 145717147462,
                           'qualifier': receipt['qualification_commit'], 'receipt': identity(receipt_raw)},
        'sources': {'old_helper': identity(old), 'new_helper': identity(new),
                    'immutable_contract': identity(contract_raw), 'immutable_reader': identity(reader_raw),
                    'immutable_downloader': identity(downloader_raw), 'control_program': identity(Path(__file__).read_bytes())},
        'extracted_production_source': {'before': old_source, 'after': new_source},
        'genuine_rows': receipt['inputs'], 'independent_immutable_expected_authority': expected,
        'counts': {'old_genuine_rejections': 5, 'new_genuine_acceptances': 5,
                   'new_mutation_rejections': 50, 'total_predicate_executions': 60},
        'results': results,
        'unchanged_inputs': True,
        'limits': ['The original receipt remains PASS only for its completed acquisition stage; its enclosing finalization run remains FAILURE.',
                   'These controls do not execute the Windows path checks or hash the absent original large assets; those unchanged checks remain mandatory in actual finalization.',
                   'No network, source12 rerun, model, native, Setup, finalizer main, or private publication is executed. The old source12 proof does not claim to test this new predicate.']}
    data = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + '\n').encode('ascii')
    (ROOT / 'data-only-regression.json').write_bytes(data)
    print(json.dumps({'status': report['status'], 'counts': report['counts'], 'report': identity(data)}, sort_keys=True))


if __name__ == '__main__':
    main()
