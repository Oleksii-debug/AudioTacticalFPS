"""Compare normalized observations from the two actual qualification paths."""
import json
import re


def _same_json(left, right):
    """Python equality conflates booleans, integers and floats."""
    try:
        return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
            right, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError):
        return False


def _same_der_result(left, right, duration):
    # The current review_speaker_timing contract always returns these core
    # fields. Matching a truncated result is not component parity.
    fields = ('duration_ms', 'reference_speaker_ms', 'hypothesis_speaker_ms',
              'reference_overlap_ms', 'missed_speaker_ms', 'false_alarm_speaker_ms',
              'confusion_speaker_ms', 'correct_speaker_ms', 'error_speaker_ms',
              'reference_speakers', 'hypothesis_speakers', 'collar_ms')
    if (type(left) is not dict or type(right) is not dict
            or any(type(left.get(key)) is not int or left[key] < 0 for key in fields)
            or not {'der', 'hypothesis_to_reference', 'overlap_scored'} <= left.keys()
            or not _same_json(left, right)):
        return False
    if (type(duration) is not int or duration <= 0 or left['duration_ms'] != duration
            or left['collar_ms'] != 0 or left['overlap_scored'] is not True):
        return False
    ref, hyp = left['reference_speaker_ms'], left['hypothesis_speaker_ms']
    missed, false_alarm = left['missed_speaker_ms'], left['false_alarm_speaker_ms']
    confusion, correct = left['confusion_speaker_ms'], left['correct_speaker_ms']
    error, der = left['error_speaker_ms'], left['der']
    nr, nh = left['reference_speakers'], left['hypothesis_speakers']
    mapping = left['hypothesis_to_reference']
    if (nr > 12 or nh > 12 or ref > nr * duration or hyp > nh * duration
            or left['reference_overlap_ms'] > min(duration, ref // 2)
            or ref != missed + confusion + correct
            or hyp != false_alarm + confusion + correct
            or error != missed + false_alarm + confusion
            or type(mapping) is not dict or len(mapping) > min(nr, nh)
            or any(type(k) is not str or not k or type(v) is not str or not v
                   for k, v in mapping.items())
            or len(set(mapping.values())) != len(mapping)):
        return False
    # DER is undefined on reference silence and may legitimately exceed 1.
    return der is None if not ref else type(der) is float and der == error / ref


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
        and type(standalone.get('child_exit_code')) is int and standalone['child_exit_code'] == 0,
        'source_and_pack': standalone.get('source_commit') == source_commit
        and same_digest(standalone.get('manifest_sha256'), manifest_sha256),
        'fixture_and_duration': _same_json(standalone.get('fixture'), fixture)
        and type(fixture.get('duration_ms')) is int and fixture['duration_ms'] > 0
        and all(type(row.get('duration_ms')) is int and row['duration_ms'] == fixture['duration_ms']
                for row in (standalone, score, case)),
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
        and _same_der_result(native_der.get('result'), product_der.get('result'), fixture.get('duration_ms')),
    }
    return {'status': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks,
            'scope': 'Normalized observation parity only; not acoustic quality acceptance.'}
