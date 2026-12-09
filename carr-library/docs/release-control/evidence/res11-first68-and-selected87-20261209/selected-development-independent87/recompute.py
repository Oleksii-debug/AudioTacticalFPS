"""Independent, standard-library-only arithmetic over existing development receipts.

No production imports, selector invocation, inference, model acquisition or tests.
The immutable actual receipt has one observed window in each of 384 scopes. The
set algebra below is deliberately separate from the published selector's loops.
"""
from __future__ import annotations

import ast
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
INPUT = HERE.parent / 'selected-development-first87'
REPO = HERE.parent / 'selected-scope-development'
COMMIT = '87db720a2f28e6bc245813608f9ad3bb3e1a7cec'


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON member: ' + key)
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(raw):
    return sha256(raw).hexdigest()


def git_files(paths):
    process = subprocess.run(['git', 'cat-file', '--batch'], cwd=REPO,
        input=''.join(COMMIT + ':' + p + '\n' for p in paths).encode(),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    reader = io.BytesIO(process.stdout)
    result = {}
    for path in paths:
        header = reader.readline().decode().strip().split()
        assert len(header) == 3 and header[1] == 'blob', (path, header)
        result[path] = reader.read(int(header[2]))
        assert reader.read(1) == b'\n'
    assert reader.read() == b''
    return result


def write(name, value):
    path = HERE / name
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return {'path': str(path), 'bytes': path.stat().st_size, 'sha256': digest(path.read_bytes())}


feature_path = INPUT / 'files/features.json'
features = load(feature_path)
projection = load(INPUT / 'files/projection.json')
protocol = load(INPUT / 'files/frozen-protocol.json')
before = load(INPUT / 'files/source-before.json')
after = load(INPUT / 'files/source-after.json')
selection = load(INPUT / 'selection.json')
assert digest((INPUT / 'original.zip').read_bytes()) == '30f7bc2550f8d0b640e8a164defbaa896ce58abcb8e9450c05d3d5385000c3ed'
assert digest((INPUT / 'selection.json').read_bytes()) == 'd74e682403cfe630c10a360d360fa38c370133b8d399d270fbbcc76fcfd5b4b4'
with zipfile.ZipFile(INPUT / 'original.zip') as archive:
    assert archive.testzip() is None
    for path in (INPUT / 'files').iterdir():
        if path.is_file():
            assert archive.read(path.name) == path.read_bytes(), path.name

assert before == after and len(before) == 1095
assert features['source_sha256'] == features['source_after_sha256']
assert features['source_commit'] == COMMIT
assert features['source_unchanged'] is True and features['model_after_verified'] is True
assert features['production_activation'] is False
assert features['independent_cohort'] == 'NOT_READ_NOT_RUN'
assert features['status'] == 'COMPLETE' and features['qualification'] == 'NOT_DECIDED'
assert features['python_socket_policy'] == 'BLOCKED'

paths = {}
for path in before:
    paths[path] = path[3:] if path.startswith('../') else 'carr-library/' + path
fixture_path = 'carr-library/tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
protocol_path = 'carr-library/docs/acceptance/res11-selected-development-20261209/PROTOCOL.json'
git = git_files(sorted(set(paths.values()) | {fixture_path, protocol_path}))
variants = []
for path, expected in before.items():
    raw = git[paths[path]]
    if digest(raw) != expected:
        assert path == '../.github/workflows/res11-selected-development.yml'
        assert b'\r\n' not in raw and digest(raw.replace(b'\n', b'\r\n')) == expected
        variants.append({'path': path, 'git_lf_sha256': digest(raw),
                         'observed_crlf_sha256': expected})
for path, expected in features['source_sha256'].items():
    assert before[path] == expected == digest(git[paths[path]]), path
assert git[protocol_path] == (INPUT / 'files/frozen-protocol.json').read_bytes()
assert digest(git[protocol_path]) == features['protocol_sha256'] == selection['protocol_sha256']
assert features['protocol'] == protocol
assert digest(git[fixture_path]) == features['fixture_sha256'] == projection['master_fixture_sha256'] == protocol['master_fixture_sha256']
master = json.loads(git[fixture_path], object_pairs_hook=unique)
assert master == projection['master']
assert digest(canonical(projection)) == features['projection_sha256']
assert digest(canonical(features)) == selection['feature_receipt_sha256']

tree = ast.parse(git['carr-library/src/carr_library/semantic.py'])
manifest = next(ast.literal_eval(n.value) for n in tree.body
    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'APPROVED_MANIFEST' for t in n.targets))
assert manifest == features['model_manifest'] == load(INPUT / 'files/model-acquisition.json')
model_identity = digest(json.dumps([manifest, 'fastembed/0.9.1', 'minilm-128-unit-f64-v1'],
    sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode('ascii'))
assert model_identity == features['model_identity']
assert features['versions'] == {'fastembed': '0.9.1', 'numpy': '2.3.5', 'onnxruntime': '1.32.0', 'tokenizers': '0.23.3'}
installed = {r['name']: r['version'] for r in load(INPUT / 'files/dependencies.json')}
assert all(installed.get(k) == v for k, v in features['versions'].items())
firewall_before = load(INPUT / 'files/firewall-before.json')
firewall_after = load(INPUT / 'files/firewall-after.json')
for name in ['programs', 'rules']:
    assert len(firewall_before[name]) == len(firewall_after[name]) == 2
    assert set(firewall_before[name]) == set(firewall_after[name])
assert firewall_before['status'] == firewall_after['status'] == 'PASS'
assert firewall_before['attempt_measurement'] == firewall_after['attempt_measurement'] == 'NOT_MEASURED'
assert load(INPUT / 'files/firewall-cleanup.json')['status'] == 'PASS'

docs, queries = master['documents'], master['queries']
assert len(docs) == 16 and len(queries) == 24
expected_projection = []
for qi, query in enumerate(queries, 1):
    for di, document in enumerate(docs, 1):
        positive = document['id'] in query['relevant']
        expected_projection.append({
            'ordinal': len(expected_projection) + 1, 'query_ordinal': qi,
            'language': query['language'], 'document_ordinal': di,
            'document_id': document['id'], 'query_sha256': digest(query['text'].encode()),
            'source_sha256': digest(document['text'].encode()), 'positive': positive,
            'scoped_relevant': [document['id']] if positive else [],
            'subgroup': 'positive' if positive else ('wrong-edition' if query['relevant'] else 'original-negative')})
assert expected_projection == projection['scopes']
rows = features['scopes']
assert len(rows) == len(expected_projection) == 384
edition_bindings = {}
for row, expected in zip(rows, expected_projection):
    assert all(type(row.get(k)) is type(v) and row[k] == v for k, v in expected.items())
    assert row['status'] == 'COMPLETE' and len(row['windows']) == 1
    window = row['windows'][0]
    key = [row['workspace_id'], row['edition_id'], row['revision_id']]
    assert window['key'][:3] == key
    assert row['edition_id'] == digest(('res11-gold-edition\0' + row['document_id']).encode())[:32]
    assert edition_bindings.setdefault(row['document_id'], key) == key
    assert window['text'] in docs[row['document_ordinal'] - 1]['text']
    assert digest(window['text'].encode()) == window['source_sha256']
    assert row['ordinary_inputs'] == [{'key': window['key'], 'source_sha256': window['source_sha256']}]
    cosine = Decimal(str(window['cosine']))
    assert cosine.is_finite() and Decimal('-1.000001') <= cosine <= Decimal('1.000001')
    if cosine < Decimal('.25'):
        assert window['coverage_state'] == 'below-hit-floor' and window['coverage'] is None
        assert row['extra_rank_calls'] == 0
        base_semantic = False
    else:
        assert window['coverage_state'] == 'observed' and window['paired_cosine_exact'] is True
        assert 1 <= window['query_phrases'] <= 24 and 1 <= window['source_phrases'] <= 384
        coverage = Decimal(str(window['coverage']))
        assert coverage.is_finite() and Decimal('-1.000001') <= coverage <= Decimal('1.000001')
        assert row['extra_rank_calls'] == 1
        base_semantic = coverage >= 0
    assert row['ordinary_returned_keys'] == ([window['key']] if base_semantic else [])
    assert 0 <= row['extra_embedded_texts'] <= row['extra_rank_calls'] * 410
    for channel in ['thematic', 'semantic']:
        ids = row[channel]['returned_document_ids']
        assert all(x == row['document_id'] for x in ids)
        assert row[channel]['source_verified_hits'] == len(ids)
    assert bool(row['semantic']['returned_document_ids']) == (base_semantic or bool(row['thematic']['returned_document_ids']))
assert len({r['workspace_id'] for r in rows}) == 1
assert Counter(r['subgroup'] for r in rows) == {'positive': 36, 'wrong-edition': 156, 'original-negative': 192}
assert Counter(r['windows'][0]['coverage_state'] for r in rows) == {'observed': 95, 'below-hit-floor': 289}

# Independent per-cell decisions: direct set intersections over the actual single
# window in every scope. No production function, predictor or selector is called.
universe = set(range(1, 385))
positive = {r['ordinal'] for r in rows if r['positive']}
negative = universe - positive
thematic = {r['ordinal'] for r in rows if r['thematic']['returned_document_ids']}
languages = {lang: {r['ordinal'] for r in rows if r['language'] == lang} for lang in ['uk', 'en', 'sk']}
groups = {name: {r['ordinal'] for r in rows if r['subgroup'] == name}
          for name in ['original-negative', 'wrong-edition']}
original_query_denominator = len({r['query_ordinal'] for r in rows if r['subgroup'] == 'original-negative'})
recomputed, decisions = [], []
for q in protocol['query_grid']:
    qdecimal = Decimal(str(q))
    query_pass = {r['ordinal'] for r in rows if Decimal(str(r['windows'][0]['cosine'])) >= qdecimal}
    assert all(rows[i - 1]['windows'][0]['coverage_state'] == 'observed' for i in query_pass)
    for c in protocol['coverage_grid']:
        cdecimal = Decimal(str(c))
        coverage_pass = {r['ordinal'] for r in rows if r['windows'][0]['coverage'] is not None
                         and Decimal(str(r['windows'][0]['coverage'])) >= cdecimal}
        admitted = thematic | (query_pass & coverage_pass)
        counts = {name: {'positive': len(scope & positive), 'negative': len(scope & negative),
                        'retained_positive': len(scope & positive & admitted),
                        'admitted_negative': len(scope & negative & admitted)}
                  for name, scope in {'overall': universe, **languages}.items()}
        cell = {'query_floor': q, 'coverage_floor': c,
                'eligible': positive <= admitted and all((scope & positive) <= admitted and scope & positive for scope in languages.values()),
                'counts': counts,
                'negative_subgroups': {name: {'negative': len(scope), 'admitted_negative': len(scope & admitted)}
                                      for name, scope in groups.items()},
                'original_negative_queries_admitted_any_scope': len({rows[i - 1]['query_ordinal'] for i in admitted & groups['original-negative']}),
                'original_negative_query_denominator': original_query_denominator,
                'predicted_coverage_window_evaluations': len(query_pass)}
        cell['eligible'] = bool(cell['eligible'])
        recomputed.append(cell)
        decisions.append({'query_floor': q, 'coverage_floor': c,
                          'scope_ordinal_admission_bits': ''.join('1' if i in admitted else '0' for i in range(1, 385)),
                          'predicted_coverage_window_evaluations': len(query_pass)})
assert len(recomputed) == protocol['candidate_count'] == 140
grid_differences = [i + 1 for i, (actual, claimed) in enumerate(zip(recomputed, selection['grid'])) if actual != claimed]
assert len(selection['grid']) == 140 and not grid_differences, grid_differences
eligible = [cell for cell in recomputed if cell['eligible']]
objective = lambda cell: (cell['counts']['overall']['admitted_negative'],
    cell['predicted_coverage_window_evaluations'], Decimal(str(cell['query_floor'])), Decimal(str(cell['coverage_floor'])))
eligible.sort(key=objective)
chosen = eligible[0] if eligible else None
assert chosen == selection['selected']
assert selection['status'] == ('CANDIDATE_REQUIRES_ACTUAL_REPLAY' if chosen else 'NO_ADMISSIBLE_PROFILE')
assert selection['qualification'] == 'NOT_DECIDED'
assert selection['model_inference_performed_by_selector'] is selection['production_activation'] is False

matrix_file = write('recomputed-grid-and-decisions.json', {'schema': 'res11-independent-development-grid/1',
    'source_commit': COMMIT, 'feature_raw_sha256': digest(feature_path.read_bytes()),
    'grid': recomputed, 'decisions': decisions, 'eligible_in_frozen_objective_order': eligible,
    'selected': chosen})
first_negative = chosen['counts']['overall']['admitted_negative']
negative_ties = [r for r in eligible if r['counts']['overall']['admitted_negative'] == first_negative]
complexity_ties = [r for r in negative_ties if r['predicted_coverage_window_evaluations'] == chosen['predicted_coverage_window_evaluations']]
report = {'schema': 'res11-selected-development-independent-arithmetic/1',
    'status': 'EXACT_MATCH_ALL_140_PUBLISHED_CELLS', 'source_commit': COMMIT,
    'run': 48350811366, 'job': 148470521258, 'artifact': 16308493388,
    'artifact_sha256': digest((INPUT / 'original.zip').read_bytes()),
    'feature_raw_sha256': digest(feature_path.read_bytes()),
    'feature_canonical_json_sha256': digest(canonical(features)),
    'selection_sha256': digest((INPUT / 'selection.json').read_bytes()),
    'protocol_sha256': digest(git[protocol_path]), 'master_fixture_sha256': digest(git[fixture_path]),
    'projection_canonical_sha256': digest(canonical(projection)),
    'method': 'Standard-library-only independent Decimal threshold sets. Actual immutable data has exactly one window in each scope; admission is thematic union (query threshold set intersect coverage threshold set). Complexity counts eligible observed windows independently of lexical admission. No production or selector imports/calls.',
    'scope_decisions_recomputed': 140 * 384, 'cells_compared': 140,
    'all_cell_fields_match': not grid_differences, 'eligible_cells': len(eligible),
    'selected': chosen, 'selected_hit_floor': 0.25,
    'tie_break': {'fixed_order': protocol['objective'], 'best_negative_count_ties': len(negative_ties),
                  'best_complexity_ties': len(complexity_ties),
                  'selected_tuple': [first_negative, chosen['predicted_coverage_window_evaluations'], chosen['query_floor'], chosen['coverage_floor']]},
    'development_rates': {'overall': first_negative / len(negative),
        'original_negative': chosen['negative_subgroups']['original-negative']['admitted_negative'] / len(groups['original-negative']),
        'wrong_edition': chosen['negative_subgroups']['wrong-edition']['admitted_negative'] / len(groups['wrong-edition'])},
    'bindings': {'raw_zip_extracted_files_exact': True, 'projection_recomputed_from_frozen_master': True,
        'feature_source_files_exact_git': len(features['source_sha256']),
        'before_after_inventory_files': len(before), 'before_after_unchanged': True,
        'full_inventory_raw_git_exact': len(before) - len(variants), 'observed_line_ending_variants': variants,
        'approved_model_identity': model_identity, 'approved_manifest_and_acquisition_equal': True,
        'versions': features['versions'], 'same_unordered_firewall_program_and_rule_sets': True,
        'firewall_cleanup': 'PASS', 'native_egress_attempt_measurement': 'NOT_MEASURED'},
    'next_required_steps': protocol['required_next_step'],
    'qualification': 'NOT_DECIDED', 'independent_cohort': 'NOT_READ_NOT_RUN',
    'production_activation': False, 'model_inference_performed': False,
    'development_is_independent_acceptance': False,
    'acceptance_unchanged': protocol['acceptance_unchanged'],
    'matrix': matrix_file, 'audit_script_sha256': digest(Path(__file__).read_bytes())}
report_file = write('independent-review.json', report)
print(json.dumps({'report': report_file, 'matrix': matrix_file, 'eligible_cells': len(eligible),
                  'selected': chosen, 'tie_break': report['tie_break'], 'development_rates': report['development_rates']}, indent=2))
