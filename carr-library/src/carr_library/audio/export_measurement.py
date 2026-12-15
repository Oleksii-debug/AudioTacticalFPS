"""Measure the decoded listening copy without changing the PCM programme."""
from __future__ import annotations

import math
from pathlib import Path

from . import ffmpeg as audio
from .loudness_measurement import parse_loudnorm_input
from .jobs import check_cancelled, file_identity, regular_file, sha256_file, verified_reader


ENCODED_MEASUREMENT_REVISION = 2
_DEMUXERS = {'flac': 'flac', 'mp3': 'mp3', 'opus': 'ogg', 'm4a': 'mov',
             'm4b': 'mov', 'aiff': 'aiff', 'ogg': 'ogg', 'aac': 'aac', 'wma': 'asf'}


def measure_encoded_output(path, *, format, ffmpeg, cancelled=lambda: False):
    """Measure the actual decoder output, never a clipped PCM16 intermediate.

    This is for the private, just-encoded production artifact. The exact
    master.wav remains the timing and PCM measurement authority. No automatic
    gain changes, re-encoding or inferred frame counts are made here.
    """
    check_cancelled(cancelled)
    if not isinstance(format, str) or format not in _DEMUXERS:
        raise ValueError('Choose a supported encoded audio format.')
    path = Path(path).absolute()
    info = regular_file(path)
    check_cancelled(cancelled)
    if info.st_size == 0:
        raise ValueError('The encoded output is empty.')
    identity = file_identity(info)
    with verified_reader(path, expected_identity=identity):
        check_cancelled(cancelled)
        meter = 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json'
        def measure(filters):
            log = audio.run_ffmpeg(ffmpeg, ['-nostats', '-xerror', '-protocol_whitelist', 'file',
                '-f', _DEMUXERS[format], '-i', str(path), '-map', '0:a:0', '-vn', '-sn', '-dn',
                '-af', filters, '-f', 'null', '-'], cancelled=cancelled, loglevel='info')
            check_cancelled(cancelled)
            return parse_loudnorm_input(log)

        measured = measure(meter)
        method = 'FFmpeg loudnorm decoded input measurements'
        # Extremely short decoder output may not drain the oversampling meter.
        # Pad only in analysis; do not replace the original LUFS or LRA.
        # No sample-rate or duration inference from container metadata is needed.
        if measured['true_peak_dbfs'] is None:
            padded = measure('apad=whole_dur=1,' + meter)
            if padded['true_peak_dbfs'] is not None:
                measured['true_peak_dbfs'] = padded['true_peak_dbfs']
                method += '; true peak only uses zero padding to one second'
        level, peak, loudness_range = (measured[key] for key in
            ('integrated_lufs', 'true_peak_dbfs', 'loudness_range_lu'))
        checksum = sha256_file(path, cancelled=cancelled, expected_identity=identity)
        # Settle the final Stop probe before the verified reader checks identity.
        check_cancelled(cancelled)
    # Successful reader cleanup is part of the measurement boundary.
    check_cancelled(cancelled)
    return {'artifact': path.name, 'format': format, 'sha256': checksum, 'integrated_lufs': level,
            'true_peak_dbfs': peak, 'loudness_range_lu': loudness_range,
            'status': 'measured' if level is not None and peak is not None else 'unmeasurable',
            'true_peak_over_full_scale': None if peak is None else peak > 0,
            'measurement': method}


def encoded_measurement_matches(report, artifact, files):
    """Reject absent, malformed or differently bound retained export receipts."""
    if not isinstance(report, dict) or not isinstance(artifact, str):
        return False
    format = report.get('format')
    if (not isinstance(format, str) or format not in _DEMUXERS
            or artifact != 'master.' + format or report.get('artifact') != artifact):
        return False
    checksum = report.get('sha256')
    if (not isinstance(checksum, str) or len(checksum) != 64
            or any(c not in '0123456789abcdef' for c in checksum)):
        return False
    if not isinstance(files, list):
        return False
    matching = [r for r in files if isinstance(r, dict) and r.get('name') == artifact]
    if len(matching) != 1 or matching[0].get('sha256') != checksum:
        return False
    keys = ('integrated_lufs', 'true_peak_dbfs', 'loudness_range_lu')
    if any(key not in report for key in keys):
        return False
    for key in keys:
        value = report[key]
        try:
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                return False
        except OverflowError:
            return False
    # Unlike level and peak, FFmpeg always reports a finite nonnegative LRA.
    loudness_range = report['loudness_range_lu']
    if loudness_range is None or loudness_range < 0:
        return False
    level, peak = report['integrated_lufs'], report['true_peak_dbfs']
    status = 'measured' if level is not None and peak is not None else 'unmeasurable'
    over = None if peak is None else peak > 0
    return (report.get('status') == status and 'true_peak_over_full_scale' in report
            and report['true_peak_over_full_scale'] is over
            and (report.get('measurement') == 'FFmpeg loudnorm decoded input measurements'
                 or (peak is not None and report.get('measurement') ==
                     'FFmpeg loudnorm decoded input measurements; true peak only uses zero padding to one second')))
