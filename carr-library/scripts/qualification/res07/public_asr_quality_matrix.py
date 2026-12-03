"""Matched public ASR decode profiles; no engine or acceptance claims."""
import math

PROFILES = {'beam1': 1, 'beam5': 5}
LANGUAGES = ('uk', 'auto')


def _finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate_observations(cases, observations):
    """Require one observation per pinned row, language and decode profile."""
    expected = {(case['row_index'], language, profile): case
                for case in cases for language in LANGUAGES for profile in PROFILES}
    if len(cases) != 3 or len(expected) != 12 or type(observations) is not list:
        raise ValueError('Invalid public ASR comparison matrix.')
    seen = set()
    for row in observations:
        if (type(row) is not dict or type(row.get('row_index')) is not int
                or type(row.get('selected_language')) is not str
                or type(row.get('decode_profile')) is not str):
            raise ValueError('Invalid public ASR observation identity.')
        key = (row['row_index'], row['selected_language'], row['decode_profile'])
        if key not in expected or key in seen:
            raise ValueError('Unexpected or duplicate public ASR observation.')
        seen.add(key)
        case = expected[key]
        if any(row.get(field) != case[field] for field in ('id', 'audio_sha256', 'reference')):
            raise ValueError('Public ASR observation differs from its pinned case.')
        if (row.get('inference_completed') is not True
                or type(row.get('beam_size')) is not int
                or row['beam_size'] != PROFILES[key[2]]
                or row.get('vad_filter') is not False
                or row.get('condition_on_previous_text') is not False):
            raise ValueError('Public ASR decode profile differs from its contract.')
        if (not _finite(row.get('duration')) or row['duration'] <= 0
                or not _finite(row.get('elapsed_seconds')) or row['elapsed_seconds'] < 0
                or not _finite(row.get('language_probability'))
                or not 0 <= row['language_probability'] <= 1
                or type(row.get('detected_language')) is not str or not row['detected_language']):
            raise ValueError('Invalid public ASR observation metadata.')
        segments = row.get('segments')
        if type(segments) is not list:
            raise ValueError('Invalid public ASR segments.')
        previous = 0
        for segment in segments:
            if (type(segment) is not dict or not _finite(segment.get('start'))
                    or not _finite(segment.get('end')) or segment['start'] < previous
                    or segment['end'] < segment['start'] or type(segment.get('text')) is not str):
                raise ValueError('Invalid public ASR segment boundaries or text.')
            previous = segment['start']
        transcript = ' '.join(segment['text'].strip() for segment in segments).strip()
        if row.get('transcript') != transcript:
            raise ValueError('Public ASR transcript differs from its segments.')
    if seen != set(expected):
        raise ValueError('Incomplete public ASR comparison matrix.')


def aggregate(scored):
    """Micro-average WER by profile and language; keep inference time separate."""
    result = {}
    for profile in PROFILES:
        result[profile] = {}
        for language in LANGUAGES:
            group = [row for row in scored if row['selected_language'] == language
                     and row['decode_profile'] == profile]
            metrics = {key: sum(row['word_review'][key] for row in group)
                       for key in ('reference_words', 'recognized_words', 'word_errors',
                                   'substitutions', 'deletions', 'insertions')}
            if len(group) != 3 or not metrics['reference_words']:
                raise ValueError('Cannot aggregate incomplete public ASR scores.')
            metrics['word_error_rate'] = metrics['word_errors'] / metrics['reference_words']
            metrics['all_detected_uk'] = all(row['detected_language'] == 'uk' for row in group)
            metrics['elapsed_seconds'] = sum(row['elapsed_seconds'] for row in group)
            metrics['empty_transcripts'] = sum(not row['transcript'] for row in group)
            result[profile][language] = metrics
    return result
