"""Qualification-only independent language detection for local VAD speech spans.

No reference text or known source language is supplied to the decoder.
Coordinates are sample indices of the original PCM, not compressed VAD time.
"""
import math

RATE = 16000
MAX_SPANS = 512
TOLERANCE = 0.020000001
TAIL_CONTEXT_MS = 120
SINGLE_SPAN_HEAD_CONTEXT_MS = 120
FINAL_MULTI_SPAN_TAIL_CONTEXT_MS = 320


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def validate_spans(spans, frames):
    if type(frames) is not int or frames <= 0 or type(spans) is not list or len(spans) > MAX_SPANS:
        raise ValueError('Invalid bounded VAD span inventory.')
    end = 0
    for span in spans:
        if (type(span) is not dict or set(span) != {'start', 'end'}
                or type(span['start']) is not int or type(span['end']) is not int
                or not end <= span['start'] < span['end'] <= frames):
            raise ValueError('VAD spans must be ordered, disjoint, and within the original PCM.')
        end = span['end']
    return spans


def extend_span_tails(spans, frames, *, single_span_head_context=False):
    """Use bounded real PCM; optionally restore leading context for a single span."""
    validate_spans(spans, frames)
    if type(single_span_head_context) is not bool:
        raise ValueError('Invalid single-span head context mode.')
    head = RATE * SINGLE_SPAN_HEAD_CONTEXT_MS // 1000 if single_span_head_context and len(spans) == 1 else 0
    tail = RATE * TAIL_CONTEXT_MS // 1000
    return [{'start': max(0, span['start'] - head), 'end': min(span['end'] + (RATE * FINAL_MULTI_SPAN_TAIL_CONTEXT_MS // 1000
             if len(spans) > 1 and i == len(spans) - 1 else tail),
             spans[i + 1]['start'] if i + 1 < len(spans) else frames)}
            for i, span in enumerate(spans)]


def decode_spans(audio, spans, transcribe, *, beam_size):
    """Use the same model with an independent automatic-language call per span."""
    validate_spans(spans, len(audio))
    if type(beam_size) is not int or beam_size <= 0:
        raise ValueError('Invalid independent decoding beam size.')
    observations = []
    for span in spans:
        start, end = span['start'], span['end']
        generated, info = transcribe(audio[start:end], language=None, task='transcribe',
            beam_size=beam_size, vad_filter=False, multilingual=False, condition_on_previous_text=False)
        duration = (end - start) / RATE
        if (info.transcription_options.multilingual is not False
                or info.transcription_options.condition_on_previous_text is not False
                or type(info.transcription_options.beam_size) is not int
                or info.transcription_options.beam_size != beam_size or info.vad_options is not None
                or not _finite(info.duration) or info.duration <= 0
                or abs(info.duration - duration) > TOLERANCE
                or not _finite(info.duration_after_vad) or info.duration_after_vad != info.duration
                or type(info.language) is not str or not info.language
                or not _finite(info.language_probability) or not 0 <= info.language_probability <= 1):
            raise ValueError('The runtime did not apply independent speech-span decoding options.')
        segments = []
        previous = 0.
        for item in generated:
            segment = {name: getattr(item, name, None) for name in ('start', 'end', 'text')}
            previous = _validate_segment(segment, previous)
            segments.append(segment)
        observation = {**span, 'duration': info.duration, 'language': info.language,
                       'language_probability': info.language_probability, 'segments': segments}
        # Fail before another model call for malformed data, but retain real overrun evidence.
        summarize_spans([observation], len(audio))
        observations.append(observation)
    return observations


def _validate_segment(segment, previous):
    if (type(segment) is not dict or not _finite(segment.get('start')) or not _finite(segment.get('end'))
            or not previous <= segment['start'] <= segment['end'] or type(segment.get('text')) is not str):
        raise ValueError('Invalid speech-span segment metadata.')
    return segment['start']


def summarize_spans(spans, frames):
    """Validate receipt and restore absolute timestamps without clipping them."""
    if type(spans) is not list or len(spans) > MAX_SPANS or any(type(s) is not dict for s in spans):
        raise ValueError('Invalid VAD decoding receipt.')
    validate_spans([{'start': s.get('start'), 'end': s.get('end')} for s in spans], frames)
    result, languages, probabilities = [], set(), []
    overrun = 0.
    for span in spans:
        duration = (span['end'] - span['start']) / RATE
        language, probability = span.get('language'), span.get('language_probability')
        if (not _finite(span.get('duration')) or span['duration'] <= 0 or abs(span['duration'] - duration) > TOLERANCE
                or type(language) is not str or not language or not _finite(probability)
                or not 0 <= probability <= 1 or type(span.get('segments')) is not list):
            raise ValueError('Invalid speech-span inference metadata.')
        languages.add(language)
        probabilities.append(probability)
        previous = 0.
        for segment in span['segments']:
            previous = _validate_segment(segment, previous)
            overrun = max(overrun, segment['end'] - duration)
            offset = span['start'] / RATE
            result.append({'start': offset + segment['start'], 'end': offset + segment['end'], 'text': segment['text']})
    return {'segments': result, 'duration': frames / RATE, 'detected_language': (
        next(iter(languages)) if len(languages) == 1 else 'mul' if languages else 'und'),
        'language_probability': min(probabilities, default=0.), 'decoder_calls': len(spans),
        'inference_completed': bool(spans), 'max_chunk_overrun_seconds': overrun,
        'chunk_boundary_check': 'PASS' if overrun <= TOLERANCE else 'FAIL'}
