"""Offline timing and speaker-label evaluation, not a diarization engine.

All intervals are half-open integer milliseconds in one explicitly scored
recording. Word accuracy remains the separate transcription_quality contract.
"""
from collections import defaultdict
from functools import lru_cache

_MAX_ROWS = 100_000
_MAX_DURATION = 7 * 24 * 3600 * 1000
_MAX_SPEAKERS = 12
_EVENT_POLL_ROWS = 256


def _duration(value):
    if type(value) is not int or not 1 <= value <= _MAX_DURATION:
        raise ValueError('Choose a positive recording duration in integer milliseconds (up to seven days).')
    return value


def _intervals(rows, key, duration, cancelled):
    if type(rows) not in (list, tuple) or len(rows) > _MAX_ROWS:
        raise ValueError('Choose a bounded interval list (up to 100,000 entries).')
    result = []
    for row in rows:
        if cancelled():
            raise InterruptedError('Transcription evaluation cancelled.')
        if type(row) is not dict or set(row) != {key, 'start_ms', 'end_ms'}:
            raise ValueError('An evaluation interval has missing or unknown fields.')
        label, start, end = row[key], row['start_ms'], row['end_ms']
        if (type(label) is not str or not label.strip() or len(label) > 128
                or any(ord(c) < 32 or 127 <= ord(c) < 160
                       or 0xD800 <= ord(c) <= 0xDFFF for c in label)):
            raise ValueError('An evaluation interval has an invalid label.')
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= duration:
            raise ValueError('An evaluation interval lies outside the recording or is empty.')
        result.append((label, start, end))
    return result


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Transcription evaluation cancelled.')


def review_cue_timing(reference, hypothesis, *, duration_ms, cancelled=lambda: False):
    """Compare explicitly aligned cue IDs, reporting missing/extra cues separately.

    No positional pairing or text alignment is inferred; a caller must align
    IDs against the reference before invoking this metric.
    """
    duration = _duration(duration_ms)
    _check(cancelled)

    def indexed(rows):
        entries = _intervals(rows, 'id', duration, cancelled)
        result = {label: (start, end) for label, start, end in entries}
        if len(result) != len(entries):
            raise ValueError('Cue IDs must be unique within each transcript.')
        return result

    ref, hyp = indexed(reference), indexed(hypothesis)
    differences = []
    for label in sorted(ref.keys() & hyp.keys()):
        _check(cancelled)
        start, end = ref[label]
        actual_start, actual_end = hyp[label]
        differences.append(dict(id=label, start_error_ms=actual_start - start,
                                end_error_ms=actual_end - end))
    errors = [abs(row[key]) for row in differences for key in ('start_error_ms', 'end_error_ms')]
    _check(cancelled)
    result = dict(reference_cues=len(ref), hypothesis_cues=len(hyp),
                matched_cues=len(differences), missing_ids=sorted(ref.keys() - hyp.keys()),
                extra_ids=sorted(hyp.keys() - ref.keys()), differences=differences,
                mean_absolute_boundary_error_ms=sum(errors) / len(errors) if errors else None,
                max_absolute_boundary_error_ms=max(errors) if errors else None)
    _check(cancelled)
    return result


def _events(rows, cancelled):
    result = defaultdict(list)
    for index, (label, start, end) in enumerate(rows):
        if index % _EVENT_POLL_ROWS == 0:
            _check(cancelled)
        result[start].append((label, 1))
        result[end].append((label, -1))
    _check(cancelled)
    return result


def _update(active, events, cancelled):
    for index, (label, delta) in enumerate(events):
        if index % _EVENT_POLL_ROWS == 0:
            _check(cancelled)
        active[label] = active.get(label, 0) + delta
        if active[label] == 0:
            del active[label]
    _check(cancelled)


def _mapping(reference_labels, hypothesis_labels, overlap, cancelled):
    # Exact maximum-weight one-to-one assignment, with unmatched labels allowed.
    # The explicit speaker cap keeps the bitmask state space bounded.
    @lru_cache(maxsize=None)
    def best(index, used):
        _check(cancelled)
        if index == len(hypothesis_labels):
            return 0, ()
        label = hypothesis_labels[index]
        score, tail = best(index + 1, used)
        choice = (score, (-1,) + tail)
        for i, ref in enumerate(reference_labels):
            weight = overlap.get((ref, label), 0)
            if not weight or used & (1 << i):
                continue
            score, tail = best(index + 1, used | (1 << i))
            if weight + score > choice[0]:
                choice = weight + score, (i,) + tail
        return choice

    score, assignment = best(0, 0)
    return score, {label: reference_labels[i] for label, i in zip(hypothesis_labels, assignment) if i >= 0}


def review_speaker_timing(reference, hypothesis, *, duration_ms, cancelled=lambda: False,
                          include_diagnostics=False):
    """Compute overlap-inclusive DER with no collar over the full recording.

    Labels are anonymous. A global one-to-one mapping maximizes correctly
    attributed speaker-time. Concurrent speakers each contribute their own
    time; duplicate/overlapping intervals of the same speaker count once.
    DER is undefined (None) without reference speech. It can exceed 100%.
    Optional diagnostics use the same global label assignment for every stratum;
    they do not remap speakers in overlapping or short intervals.
    """
    duration = _duration(duration_ms)
    _check(cancelled)
    ref = _intervals(reference, 'speaker', duration, cancelled)
    hyp = _intervals(hypothesis, 'speaker', duration, cancelled)
    labels_r = sorted({label for label, _, _ in ref})
    labels_h = sorted({label for label, _, _ in hyp})
    if max(len(labels_r), len(labels_h)) > _MAX_SPEAKERS:
        raise ValueError('This evaluation supports at most 12 speakers per annotation.')
    re, he = _events(ref, cancelled), _events(hyp, cancelled)
    active_r, active_h, overlap = {}, {}, defaultdict(int)
    reference_time = hypothesis_time = missed = false_alarm = overlap_time = potential = 0
    # Optional bounded aggregates reuse the event sweep and global assignment.
    # No per-millisecond allocation, second engine or per-stratum remapping.
    if include_diagnostics:
        strata = {name: dict(wall_ms=0, reference_speaker_ms=0,
                            hypothesis_speaker_ms=0, missed_speaker_ms=0,
                            false_alarm_speaker_ms=0, potential=0)
                  for name in ('silence', 'single', 'overlap')}
        stratum_overlap = defaultdict(int)
        speaker_time = defaultdict(int)
    previous = 0
    for end in sorted(set(re) | set(he) | {duration}):
        _check(cancelled)
        elapsed = end - previous
        nr, nh = len(active_r), len(active_h)
        reference_time += nr * elapsed
        hypothesis_time += nh * elapsed
        missed += max(nr - nh, 0) * elapsed
        false_alarm += max(nh - nr, 0) * elapsed
        potential += min(nr, nh) * elapsed
        if nr > 1:
            overlap_time += elapsed
        if elapsed:
            if include_diagnostics:
                name = 'silence' if not nr else 'single' if nr == 1 else 'overlap'
                row = strata[name]
                row['wall_ms'] += elapsed
                row['reference_speaker_ms'] += nr * elapsed
                row['hypothesis_speaker_ms'] += nh * elapsed
                row['missed_speaker_ms'] += max(nr - nh, 0) * elapsed
                row['false_alarm_speaker_ms'] += max(nh - nr, 0) * elapsed
                row['potential'] += min(nr, nh) * elapsed
            for r in active_r:
                if include_diagnostics:
                    speaker_time[r] += elapsed
                for h in active_h:
                    overlap[r, h] += elapsed
                    if include_diagnostics:
                        stratum_overlap[name, r, h] += elapsed
        _update(active_r, re.get(end, ()), cancelled)
        _update(active_h, he.get(end, ()), cancelled)
        previous = end
    correct, mapping = _mapping(labels_r, labels_h, overlap, cancelled)
    confusion = potential - correct
    total = missed + false_alarm + confusion
    _check(cancelled)
    result = dict(duration_ms=duration, reference_speaker_ms=reference_time,
                hypothesis_speaker_ms=hypothesis_time, reference_overlap_ms=overlap_time,
                missed_speaker_ms=missed, false_alarm_speaker_ms=false_alarm,
                confusion_speaker_ms=confusion, correct_speaker_ms=correct,
                error_speaker_ms=total, der=total / reference_time if reference_time else None,
                hypothesis_to_reference=mapping, reference_speakers=len(labels_r),
                hypothesis_speakers=len(labels_h), collar_ms=0, overlap_scored=True)
    if include_diagnostics:
        for name, row in strata.items():
            _check(cancelled)
            matched = sum(stratum_overlap[name, r, h] for h, r in mapping.items())
            row['correct_speaker_ms'] = matched
            row['confusion_speaker_ms'] = row.pop('potential') - matched
            row['error_speaker_ms'] = sum(row[key] for key in (
                'missed_speaker_ms', 'false_alarm_speaker_ms', 'confusion_speaker_ms'))
            row['der'] = (row['error_speaker_ms'] / row['reference_speaker_ms']
                          if row['reference_speaker_ms'] else None)
        assigned = {r: h for h, r in mapping.items()}
        per_speaker = {}
        for r in labels_r:
            _check(cancelled)
            h = assigned.get(r)
            matched = overlap[r, h] if h is not None else 0
            per_speaker[r] = dict(reference_ms=speaker_time[r], correct_ms=matched,
                                  recall=matched / speaker_time[r], hypothesis_label=h)
        result['diagnostics'] = dict(reference_strata=strata, per_reference_speaker=per_speaker)
    _check(cancelled)
    return result
