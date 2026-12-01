"""Measure the decoded listening copy without changing the PCM programme."""
from __future__ import annotations

import json
import math
from pathlib import Path
import re

from . import ffmpeg as audio
from .jobs import check_cancelled, file_identity, regular_file, sha256_file, verified_reader


ENCODED_MEASUREMENT_REVISION = 1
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
    if info.st_size == 0:
        raise ValueError('The encoded output is empty.')
    identity = file_identity(info)
    with verified_reader(path, expected_identity=identity):
        check_cancelled(cancelled)
        log = audio.run_ffmpeg(ffmpeg, ['-nostats', '-xerror', '-protocol_whitelist', 'file',
            '-f', _DEMUXERS[format], '-i', str(path), '-map', '0:a:0', '-vn', '-sn', '-dn',
            '-af', 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json', '-f', 'null', '-'],
            cancelled=cancelled, loglevel='info')
        check_cancelled(cancelled)
        matches = re.findall(r'\{\s*"input_i".*?\}', log, re.DOTALL)
        if len(matches) != 1:
            raise RuntimeError('FFmpeg did not return one encoded-output loudness measurement.')
        try:
            data = json.loads(matches[0])
            def finite(key):
                value = float(data[key])
                return value if math.isfinite(value) else None
            level, peak, loudness_range = (finite(key) for key in ('input_i', 'input_tp', 'input_lra'))
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            raise RuntimeError('Invalid encoded-output loudness measurement.') from exc
        checksum = sha256_file(path, cancelled=cancelled, expected_identity=identity)
    check_cancelled(cancelled)
    return {'artifact': path.name, 'format': format, 'sha256': checksum, 'integrated_lufs': level,
            'true_peak_dbfs': peak, 'loudness_range_lu': loudness_range,
            'status': 'measured' if level is not None and peak is not None else 'unmeasurable',
            'true_peak_over_full_scale': None if peak is None else peak > 0,
            'measurement': 'FFmpeg loudnorm decoded input measurements'}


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
    level, peak = report['integrated_lufs'], report['true_peak_dbfs']
    status = 'measured' if level is not None and peak is not None else 'unmeasurable'
    over = None if peak is None else peak > 0
    return (report.get('status') == status and 'true_peak_over_full_scale' in report
            and report['true_peak_over_full_scale'] is over
            and report.get('measurement') == 'FFmpeg loudnorm decoded input measurements')
