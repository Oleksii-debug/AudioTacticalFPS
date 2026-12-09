"""Development-only execution of the already completed selected cohort.

No new cohort is accepted. Defaults and all metrics remain unchanged; allocator
and native batch limits are explicitly retained as diagnostic overrides.
"""
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from carr_library.offline_policy import disable_native_telemetry
disable_native_telemetry()
from fastembed import TextEmbedding
from evaluate_retrieval import evaluate
from verify_retrieval_receipt import verify


ROOT = Path('/workspace/scratch/37269e3e0ee9/resonance-d12-selected/carr-library')
QA = Path('/workspace/scratch/37269e3e0ee9/res11-local-qa')
raw = (ROOT / 'tests/search/fixtures/plan6_independent_selected_20261209.json').read_bytes()
selection = (ROOT / 'tests/search/fixtures/plan6_independent_selection_20261209.json').read_bytes()
assert sha256(raw).hexdigest() == '80f4534634c4cfe9bb11865f8a581fb71f03941922b8d1e6829868efbdcf6450'
assert sha256(selection).hexdigest() == '7c390c44df46301322098299fc6de29597ea7e25bc014c315486d0aab2715657'
profiles = []


def bounded_engine(*args, **kwargs):
    kwargs['enable_cpu_mem_arena'] = False
    result = TextEmbedding(*args, **kwargs)
    options = result.model.model.get_session_options()
    profiles.append({'enable_cpu_mem_arena': options.enable_cpu_mem_arena,
                     'intra_op_num_threads': options.intra_op_num_threads,
                     'providers': result.model.model.get_providers()})
    original = result.embed
    result.embed = lambda texts, batch_size: original(texts, batch_size=min(8, batch_size))
    return result


with patch('fastembed.TextEmbedding', side_effect=bounded_engine):
    report = evaluate(raw, Path('/workspace/scratch/37269e3e0ee9/res11-local-model-20261209'),
                      5, selection_raw=selection, ranking='diverse')
assert profiles == [{'enable_cpu_mem_arena': False, 'intra_op_num_threads': 2,
                     'providers': ['CPUExecutionProvider']}]
report['development_memory_overrides'] = {'native_session_options': profiles[0],
                                         'native_embedding_batch_max': 8}
report['qualification'] = 'DIAGNOSTIC_ONLY'
with (QA / 'selected-p3-exposed-v1-development.json').open('x', encoding='utf-8') as stream:
    json.dump(report, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
    stream.write('\n')
audit = verify(raw, report, selection_raw=selection)
with (QA / 'selected-p3-exposed-v1-development-audit.json').open('x', encoding='utf-8') as stream:
    json.dump(audit, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
    stream.write('\n')
print(json.dumps({'overall': report['modes']['semantic']['overall'],
                  'by_language': report['modes']['semantic']['by_language'],
                  'source_evidence': report['source_evidence'],
                  'qualification': report['qualification']}, ensure_ascii=False))
