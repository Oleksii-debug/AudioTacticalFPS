from pathlib import Path
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
import sys

base = Path('/workspace/scratch/37269e3e0ee9')
runtime = base / 'p5-runtime/carr-library'
root_work = base / 'p5-regression-work/carr-library'
sys.path[:0] = [str(runtime / 'scripts'), str(runtime / 'src')]
spec = importlib.util.spec_from_file_location('root_qualification_review', root_work / 'scripts/qualify_p5_regressions.py')
qualification = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qualification)
from carr_library import semantic, semantic_p5 as joint, semantic_p5_registry as registry
from carr_library.semantic_cache import model_identity

def forbidden(*args, **kwargs):
    raise AssertionError('The pure boundary must not construct a model.')
semantic.OfflineSemanticRanker.__init__ = forbidden
joint.P5PairScorer.__init__ = forbidden
features = json.loads((base / 'first13ebb/development/features.json').read_bytes())
record = {
    'model': deepcopy(semantic.APPROVED_MANIFEST),
    'model_identity': model_identity(semantic.APPROVED_MANIFEST),
    'model_after_verified': True,
    'pair_model': registry.manifest(),
    'pair_model_identity': registry.manifest_identity(),
    'pair_model_after_verified': True,
    'pair_graph_contract': deepcopy(features['graph_contract']),
    'model_resource_paths': {'whole_query': 'C:/review/whole-query', 'joint_pair': 'C:/review/joint-pair'},
    'versions': {'fastembed': '0.9.1', **joint.RUNTIME_VERSIONS},
}
primary = {name: deepcopy(record) for name in qualification.PRIMARY_REPORTS}
ordinary = deepcopy(record)
checks = []
result = qualification.bind_all_p5_resources(primary, ordinary)
assert result['status'] == 'MATCH' and result['primary_report_count'] == 19 and result['ordinary_replay_count'] == 1
assert set(result['identity']) == set(qualification.RESOURCE_IDENTITY_FIELDS)
checks.append({'name': 'real pure helper accepts the two exact manifests and all20 records', 'status': 'PASS'})
for field in qualification.RESOURCE_IDENTITY_FIELDS:
    changed = deepcopy(record)
    changed[field] = None
    try:
        qualification.bind_all_p5_resources(primary, changed)
    except (ValueError, TypeError):
        checks.append({'name': 'ordinary resource field rejected: ' + field, 'status': 'PASS'})
    else:
        raise AssertionError('Ordinary mutation accepted: ' + field)
for field in ('model', 'pair_model'):
    all_bad = deepcopy(primary)
    bad_ordinary = deepcopy(record)
    for value in [*all_bad.values(), bad_ordinary]:
        value[field] = {'forged': 'same across every report'}
    try:
        qualification.bind_all_p5_resources(all_bad, bad_ordinary)
    except ValueError:
        checks.append({'name': 'unanimously substituted manifest rejected: ' + field, 'status': 'PASS'})
    else:
        raise AssertionError('Matching but substituted resources accepted: ' + field)
assert not {'onnxruntime', 'fastembed', 'tokenizers', 'numpy'}.intersection(sys.modules)
checks.append({'name': 'no inference package imported and constructors blocked', 'status': 'PASS'})
reviewed = [root_work / 'scripts/qualify_p5_regressions.py', runtime / 'scripts/verify_retrieval_receipt.py', runtime / 'src/carr_library/semantic_p5.py', runtime / 'src/carr_library/semantic_p5_registry.py']
report = {'schema': 'res11-p5-qualifier-pure-interface-review/1', 'status': 'PASS', 'checks': checks,
          'model_calls': 0, 'quality_acceptance': 'NOT_ASSESSED', 'synthetic_resource_paths': True,
          'actual_graph_source': 'first13ebb/development/features.json',
          'source_sha256': {str(p.relative_to(base)): sha256(p.read_bytes()).hexdigest() for p in reviewed}}
output = Path('/tmp/p5-root-qualifier-review/pure-interface-review-final.json')
output.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
print(json.dumps({'status': 'PASS', 'checks': len(checks), 'report': str(output), 'sha256': sha256(output.read_bytes()).hexdigest()}))
