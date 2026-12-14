"""Bounded post-master gain correction for an explicit terminal loudness effect."""
from __future__ import annotations

import math
from pathlib import Path
import shutil

from . import ffmpeg as audio
from .jobs import check_cancelled, file_identity, regular_file, verified_reader
from .models import EFFECT_CONTROLS


TOLERANCE_LU = 0.1
PEAK_MARGIN_DB = 0.1
MAX_CORRECTION_DB = 12.0


def master_loudness_target(effects, mix):
    """Never override partial dry/wet or a later deliberately selected effect."""
    active = tuple(effect for effect in effects if effect.enabled)
    if mix != 1 or not active or active[-1].kind != 'loudness':
        return None
    params = dict(active[-1].parameters)
    defaults = EFFECT_CONTROLS['loudness']
    return (params.get('target_lufs', defaults['target_lufs'][0]),
            params.get('peak_db', defaults['peak_db'][0]))


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _within_loudness(actual, target):
    # FFmpeg reports decimal hundredths; binary float subtraction must not
    # reject an exact 0.10 LU boundary as 0.1000000000000014.
    return math.isclose(actual, target, rel_tol=0.0, abs_tol=TOLERANCE_LU + 1e-9)


def master_loudness_report(effects, mix, measured):
    target = master_loudness_target(effects, mix)
    if target is None:
        return None
    level, peak_limit = target
    actual = measured['integrated_lufs']
    peak = measured['true_peak_dbfs']
    finite = _finite(actual) and _finite(peak)
    return {'target_lufs': level, 'peak_limit_dbtp': peak_limit,
            'tolerance_lu': TOLERANCE_LU,
            'measured_lufs': actual if _finite(actual) else None,
            'measured_true_peak_dbtp': peak if _finite(peak) else None,
            'status': ('outside_target' if _finite(peak) and peak > peak_limit
                       else 'unmeasurable' if not finite else 'within_target'
                       if _within_loudness(actual, level) and peak <= peak_limit
                       else 'outside_target')}


def correct_master_loudness(stage, info, *, ffmpeg, effects, mix, reserve=None,
                            cancelled=lambda: False):
    """Return the original private stage or one verified same-timeline trial.

    No compressor or extra limiter is applied. An explicit full-wet terminal
    peak limit takes priority over an infeasible loudness target; report the
    measured loudness rather than silently trading dynamics for a numeric
    target. A native, disk or cancellation failure propagates; the outer
    private directory owns cleanup.
    """
    check_cancelled(cancelled)
    stage = Path(stage).absolute()
    target = master_loudness_target(effects, mix)
    if target is None:
        return stage
    level, peak_limit = target
    ceiling = min(peak_limit, 20 * math.log10(0.95)) - PEAK_MARGIN_DB
    identity = file_identity(regular_file(stage))
    with verified_reader(stage, expected_identity=identity):
        measured = audio.measure_loudness(stage, ffmpeg=ffmpeg, cancelled=cancelled)
        check_cancelled(cancelled)
        actual, peak = measured['integrated_lufs'], measured['true_peak_dbfs']
        peak_miss = _finite(peak) and peak > peak_limit
        if peak_miss:
            # Downsampling after loudnorm can recreate intersample overshoot.
            # Correct only an explicitly requested full-wet terminal limit,
            # including short signals whose integrated LUFS is undefined.
            delta = ceiling - peak
            if _finite(actual) and -MAX_CORRECTION_DB <= level - actual < delta:
                delta = level - actual
            if abs(delta) > MAX_CORRECTION_DB:
                raise RuntimeError('The explicit master true-peak limit requires excessive attenuation.')
        else:
            if not (_finite(actual) and _finite(peak)):
                return stage
            delta = level - actual
            if (_within_loudness(actual, level) or abs(delta) > MAX_CORRECTION_DB
                    or peak + delta > ceiling):
                return stage
        required = info.frames * 4 + 65536
        if reserve is not None:
            reserve(required)
            check_cancelled(cancelled)
        free = shutil.disk_usage(stage.parent).free
        check_cancelled(cancelled)
        if free < required + 16 * 1024**2:
            raise OSError('There is not enough free space for master loudness correction.')
        check_cancelled(cancelled)
        trial = audio._destination(stage.with_name('loudness-trial.wav'))
        audio.run_ffmpeg(ffmpeg, ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(stage),
            '-map', '0:a:0', '-af', f'volume={delta:.8f}dB:precision=double',
            *audio._wav_arguments(trial, info.rate)], cancelled=cancelled)
        check_cancelled(cancelled)
        trial_identity = file_identity(regular_file(trial))
        with verified_reader(trial, expected_identity=trial_identity):
            result = audio.wav_info(trial)
            check_cancelled(cancelled)
            if (result.frames, result.rate, result.channels) != (info.frames, info.rate, 2):
                raise RuntimeError('Master loudness correction changed the measured programme timeline.')
            after = audio.measure_loudness(trial, ffmpeg=ffmpeg, cancelled=cancelled)
            check_cancelled(cancelled)
            corrected, corrected_peak = after['integrated_lufs'], after['true_peak_dbfs']
            if peak_miss:
                if _finite(corrected_peak) and corrected_peak <= peak_limit:
                    return trial
                raise RuntimeError('The explicit master true-peak limit could not be verified.')
            if (_finite(corrected) and _finite(corrected_peak)
                    and _within_loudness(corrected, level)
                    and abs(corrected - level) < abs(delta)
                    and corrected_peak <= ceiling):
                return trial
    check_cancelled(cancelled)
    return stage
