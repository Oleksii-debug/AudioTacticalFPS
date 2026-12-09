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


def _valid_label(label):
    # Match the label domain of transcription_timing._intervals.
    return (type(label) is str and bool(label.strip()) and len(label) <= 128
            and not any(ord(c) < 32 or 127 <= ord(c) < 160
                        or 0xD800 <= ord(c) <= 0xDFFF for c in label))


def _valid_der_diagnostics(result, duration):
    """Validate the existing scorer's optional overlap and speaker receipts."""
    if 'diagnostics' not in result:
        return True  # Retain historical core-only observations.
    diagnostics = result['diagnostics']
    if type(diagnostics) is not dict:
        return False
    strata = diagnostics.get('reference_strata')
    speakers = diagnostics.get('per_reference_speaker')
    if (type(strata) is not dict or set(strata) != {'silence', 'single', 'overlap'}
            or type(speakers) is not dict or len(speakers) != result['reference_speakers']):
        return False
    nr, nh = result['reference_speakers'], result['hypothesis_speakers']
    components = ('reference_speaker_ms', 'hypothesis_speaker_ms', 'missed_speaker_ms',
                  'false_alarm_speaker_ms', 'confusion_speaker_ms', 'correct_speaker_ms',
                  'error_speaker_ms')
    totals = dict.fromkeys(('wall_ms', *components), 0)

    def rate(value, numerator, denominator):
        if not denominator:
            return value is None
        return type(value) in (int, float) and value == numerator / denominator

    for name, row in strata.items():
        if (type(row) is not dict or 'der' not in row
                or any(type(row.get(key)) is not int or row[key] < 0 for key in totals)):
            return False
        wall, ref, hyp = row['wall_ms'], row['reference_speaker_ms'], row['hypothesis_speaker_ms']
        missed, false_alarm = row['missed_speaker_ms'], row['false_alarm_speaker_ms']
        confusion, correct, error = (row[key] for key in
            ('confusion_speaker_ms', 'correct_speaker_ms', 'error_speaker_ms'))
        minimum, maximum = {'silence': (0, 0), 'single': (wall, wall),
                            'overlap': (2 * wall, nr * wall)}[name]
        if (wall > duration or not minimum <= ref <= maximum or hyp > nh * wall
                or correct > len(result['hypothesis_to_reference']) * wall
                or ref != missed + confusion + correct or hyp != false_alarm + confusion + correct
                or error != missed + false_alarm + confusion or not rate(row['der'], error, ref)):
            return False
        for key in totals:
            totals[key] += row[key]
    if (totals['wall_ms'] != duration or strata['overlap']['wall_ms'] != result['reference_overlap_ms']
            or any(totals[key] != result[key] for key in components)):
        return False

    assigned = {r: h for h, r in result['hypothesis_to_reference'].items()}
    if not assigned.keys() <= speakers.keys():
        return False
    ref_total = correct_total = 0
    for label, row in speakers.items():
        if (not _valid_label(label) or type(row) is not dict
                or not {'reference_ms', 'correct_ms', 'recall', 'hypothesis_label'} <= row.keys()):
            return False
        ref, correct = row['reference_ms'], row['correct_ms']
        if (type(ref) is not int or type(correct) is not int or not 0 < ref <= duration
                or not 0 <= correct <= ref or row['hypothesis_label'] != assigned.get(label)
                or (correct > 0) != (label in assigned) or not rate(row['recall'], correct, ref)):
            return False
        ref_total += ref
        correct_total += correct
    return ref_total == result['reference_speaker_ms'] and correct_total == result['correct_speaker_ms']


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
    if (type(duration) is not int or not 1 <= duration <= 7 * 24 * 3600 * 1000
            or left['duration_ms'] != duration
            or left['collar_ms'] != 0 or left['overlap_scored'] is not True):
        return False
    ref, hyp = left['reference_speaker_ms'], left['hypothesis_speaker_ms']
    missed, false_alarm = left['missed_speaker_ms'], left['false_alarm_speaker_ms']
    confusion, correct = left['confusion_speaker_ms'], left['correct_speaker_ms']
    error, der = left['error_speaker_ms'], left['der']
    nr, nh = left['reference_speakers'], left['hypothesis_speakers']
    mapping = left['hypothesis_to_reference']
    overlap = left['reference_overlap_ms']
    if (nr > 12 or nh > 12 or not nr <= ref <= nr * duration
            or not nh <= hyp <= nh * duration
            or overlap > min(duration, ref // 2)
            or (nr < 2 and overlap != 0)
            or ref > duration + max(nr - 1, 0) * overlap
            or ref != missed + confusion + correct
            or hyp != false_alarm + confusion + correct
            or error != missed + false_alarm + confusion
            or type(mapping) is not dict or len(mapping) > min(nr, nh)
            or any(not _valid_label(k) or not _valid_label(v) for k, v in mapping.items())
            or len(set(mapping.values())) != len(mapping)
            or not len(mapping) <= correct <= len(mapping) * duration
            or (not mapping and confusion != 0)):
        return False
    # Averaging all assignments of the padded square overlap matrix yields
    # sum(pair overlaps) / max(nr, nh). The sum is at least the potential
    # matched speaker-time, so a maximum-weight assignment cannot fall below
    # this bound (in particular, one speaker on each side has no confusion).
    if correct + confusion > max(nr, nh) * correct:
        return False
    # DER is undefined on reference silence and may legitimately exceed 1.
    return (der is None if not ref else type(der) is float and der == error / ref) \
        and _valid_der_diagnostics(left, duration)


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
