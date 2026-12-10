"""Replay unchanged actual stdout JSON objects through the exact new helper."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

OUT = Path(__file__).resolve().parent
REPO = OUT.parent / 'res07-parity2199-review'
HELPER = REPO / 'carr-library/scripts/qualification/res07/compare_native_product.py'
SOURCE = '78c3ab209c67707643d9fa3f5546f9c01b7e2a0d'
MANIFEST = 'd4b2e81f3ff9484070cef5fe24b7665259b9946d7724a6a16e8be780783624d2'
helper_bytes = HELPER.read_bytes()
helper_blob = hashlib.sha1(b'blob ' + str(len(helper_bytes)).encode() + b'\0' + helper_bytes).hexdigest()
assert helper_blob == '8097b5df544405377e1c0a9be6af957f2021503f'
assert subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], text=True).strip() == 'a3a68eb38f245eca6740d7b2aab3e4ab04cfbb91'
spec = importlib.util.spec_from_file_location('exact_new_compare', HELPER)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
native = json.loads((OUT / 'standalone-report.json').read_text())
product = json.loads((OUT / 'product-report.json').read_text())
score, case = product['public_pcm_score'], product['cases'][0]
logged = (OUT / 'logged-arguments.log').read_text()
assert f'RES07_SOURCE_SHA: {SOURCE}' in logged
assert f'RES07_MANIFEST_SHA: {MANIFEST}' in logged
assert 'RES07_INFERENCE_MODE: streaming' in logged and 'RES07_FIXTURE: full-recording' in logged
assert native['source_commit'] == product['source_commit'] == SOURCE
assert native['manifest_sha256'] == MANIFEST
assert native['fixture'] == product['fixture'] and native['fixture']['duration_ms'] == 60000
assert native['inference_mode'] == product['inference_mode'] == 'streaming'
assert case['name'] == 'ami-public' and native['fixture']['crop_ms'] == [0, 60000]
left, right = native['metrics']['der']['result'], score['metrics']['der']['result']
component_result = module._same_der_result(left, right, 60000)
result = module.compare(native, score, case, fixture=product['fixture'], source_commit=SOURCE,
                        manifest_sha256=MANIFEST, inference_mode='streaming')
assert component_result is True and result['status'] == 'PASS'
assert len(result['checks']) == 9 and all(v is True for v in result['checks'].values())
assert left == right and left['der'] == 0.23731471535982815
assert left['hypothesis_speakers'] == 3 and left['reference_speakers'] == 4
assert left['diagnostics']['per_reference_speaker']['FEO072']['recall'] == 0
receipt = {
    'status': 'PASS', 'helper_blob': helper_blob,
    'candidate_head': 'a3a68eb38f245eca6740d7b2aab3e4ab04cfbb91',
    'historical_run': 47419011128, 'historical_job': 145342301892,
    'historical_source': SOURCE,
    'input_provenance': 'Complete original native and product JSON objects emitted in the decoded actual GitHub job stdout. JSON fields were not reconstructed. Timestamp prefixes removed; CRLF normalized to LF when retaining the original lines.',
    'downloaded_artifact_files': False,
    'actual_arguments': {'fixture': product['fixture'], 'source_commit': SOURCE,
                         'manifest_sha256': MANIFEST, 'inference_mode': 'streaming'},
    'der_component_check': component_result, 'actual_compare_result': result,
    'inputs': {name: {'bytes': (OUT / name).stat().st_size,
                     'sha256': hashlib.sha256((OUT / name).read_bytes()).hexdigest()}
              for name in ('standalone-report.json', 'product-report.json',
                           'original-json-lines.log', 'logged-arguments.log')},
    'preserved_quality_result': {'der': left['der'], 'reference_speakers': 4,
                                'hypothesis_speakers': 3, 'FEO072_recall': 0},
    'new_model_execution': False, 'new_native_job': False,
    'scope': 'Compatibility of the stricter report helper with existing actual native/product evidence; no new acoustic acceptance.'
}
(OUT / 'receipt.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
print(json.dumps({'der_component_check': component_result, 'actual_compare_result': result,
                  'preserved_quality_result': receipt['preserved_quality_result']}, indent=2))
