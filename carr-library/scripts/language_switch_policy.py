"""Conservative language-switch selection, diagnostic only; no reference-based decision."""
import math

MIN_CONFIDENCE = 0.8
MIN_SPAN_FRAMES = 16000

def select_switch(baseline, split):
    """Choose split receipt only for verified distinct confident speech languages.

    Inputs have already passed the existing PCM/decoder receipt validator.
    Manual requests and uncertain, empty, single-language or overrunning
    split outputs retain the exact baseline, without a second stochastic decode.
    """
    if (baseline['audio_sha256'] != split['audio_sha256']
            or baseline['selected_language'] != split['selected_language']
            or baseline['case'] != split['case']):
        raise ValueError('Different source or selection.')
    if baseline['selected_language'] != 'auto':
        return False
    if split.get('chunk_boundary_check') != 'PASS' or split.get('boundary_check') != 'PASS':
        return False
    spans = split.get('speech_spans', [])
    if len(spans) < 2:
        return False
    languages = set()
    for span in spans:
        prob = span['language_probability']
        if (type(prob) not in (int, float) or not math.isfinite(prob)
                or not MIN_CONFIDENCE <= prob <= 1
                or span['end'] - span['start'] < MIN_SPAN_FRAMES
                or not any(s['text'].strip() for s in span['segments'])):
            return False
        languages.add(span['language'])
    return len(languages) > 1
