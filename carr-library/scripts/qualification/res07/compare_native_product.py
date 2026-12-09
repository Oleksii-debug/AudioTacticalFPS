"""Compare normalized observations from the two actual qualification paths."""
import re


def compare(standalone, score, case, *, fixture, source_commit, manifest_sha256, inference_mode):
    runtime = case['runtime']
    def same_digest(left, right):
        return isinstance(left, str) and re.fullmatch('[0-9a-f]{64}', left) is not None and left == right

    native_der = standalone.get('metrics', {}).get('der', {})
    product_der = score.get('metrics', {}).get('der', {})
    checks = {
        'standalone_execution': standalone.get('schema') == 'res07-native-diarization-run-v1'
        and standalone.get('status') == 'PASS' and standalone.get('phase') == 'complete'
        and standalone.get('inference') == 'NATIVE_PIPELINE_RETURNED'
        and standalone.get('child_exit_code') == 0,
        'source_and_pack': standalone.get('source_commit') == source_commit
        and same_digest(standalone.get('manifest_sha256'), manifest_sha256),
        'fixture_and_duration': standalone.get('fixture') == fixture
        and standalone.get('duration_ms') == score.get('duration_ms') == case.get('duration_ms') == fixture['duration_ms'],
        'mode_and_profile': standalone.get('inference_mode') == inference_mode
        and standalone.get('segmentation_profile') == 'default'
        and runtime.get('inference_mode', 'streaming') == inference_mode,
        'model_identity': same_digest(standalone.get('model', {}).get('sha256'), runtime.get('model_sha256'))
        and standalone.get('model', {}).get('revision') == runtime.get('model_revision')
        and bool(runtime.get('model_revision')),
        'pcm_identity': same_digest(standalone.get('media_sha256'), score.get('media_sha256'))
        and score.get('media_sha256') == case.get('media_sha256') == runtime.get('decoded_sha256'),
        'reference_identity': same_digest(standalone.get('reference_sha256'), score.get('reference_sha256')),
        'normalized_hypothesis_identity': same_digest(standalone.get('hypothesis_sha256'), score.get('hypothesis_sha256')),
        'der_components': native_der.get('status') == product_der.get('status') == 'MEASURED'
        and isinstance(native_der.get('result'), dict) and bool(native_der['result'])
        and native_der['result'] == product_der.get('result'),
    }
    return {'status': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks,
            'scope': 'Normalized observation parity only; not acoustic quality acceptance.'}
