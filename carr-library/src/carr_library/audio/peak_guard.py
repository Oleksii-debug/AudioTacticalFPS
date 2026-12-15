"""Bounded listening-copy peak correction using the existing local encoder.

The PCM programme, chapters and stems are never rewritten. Only an encoded
lossy listening copy that measures above full scale is attenuated. Lossless
exports are measured and reported, never modified. The caller must report
unmeasurable peaks as unknown rather than safe.
"""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import math

from ..native_file_metadata import stream_change_time
from . import ffmpeg as audio
from .export_measurement import measure_encoded_output
from .jobs import (check_cancelled, file_identity, regular_file, sha256_file,
                   verified_reader, publish_noreplace)

LOSSY = frozenset(('mp3', 'opus', 'm4a', 'm4b', 'ogg', 'aac', 'wma'))
LOSSLESS = frozenset(('flac', 'aiff'))
MAX_ATTEMPTS = 3
MAX_ATTENUATION_DB = 6.0
TARGET_DBTP = -1.0


def encode_peak_guard(source, output, *, ffmpeg, format, metadata=None,
                      cancelled=lambda: False, on_status=lambda text: None):
    check_cancelled(cancelled)
    if not isinstance(format, str) or format not in LOSSY | LOSSLESS:
        raise ValueError('Choose a supported encoded audio format.')
    output = audio._destination(output).absolute()
    if output.suffix.lower() != '.' + format:
        raise ValueError('The listening-copy extension does not match the encoder.')
    source = Path(source).absolute()
    if metadata is not None:
        metadata = Path(metadata).absolute()
    with tempfile.TemporaryDirectory(prefix='.peak-guard-', dir=output.parent) as temp:
        candidate = Path(temp) / output.name
        gain_db = 0.0
        attempts = 0
        initial_peak = None
        with ExitStack() as readers:
            for path in (source, metadata):
                if path is not None:
                    readers.enter_context(verified_reader(path, expected_identity=file_identity(regular_file(path))))
            while True:
                check_cancelled(cancelled)
                attempts += 1
                audio.transcode(source, candidate, ffmpeg=ffmpeg, format=format,
                                metadata=metadata, gain_db=gain_db, cancelled=cancelled)
                # Bind the encoder result before dispatching the status callback.
                # The measurement lease alone would admit a replacement made by it.
                with verified_reader(candidate, expected_identity=file_identity(regular_file(candidate))):
                    on_status('Measuring the decoded listening copy.')
                    check_cancelled(cancelled)
                    report = measure_encoded_output(candidate, format=format, ffmpeg=ffmpeg, cancelled=cancelled)
                check_cancelled(cancelled)
                peak = report['true_peak_dbfs']
                if attempts == 1:
                    initial_peak = peak
                if format in LOSSLESS or (attempts == 1 and (peak is None or peak <= 0)):
                    break
                if peak is not None and peak <= 0:
                    break
                if peak is None or attempts >= MAX_ATTEMPTS:
                    raise RuntimeError('The encoded listening copy could not be verified below full scale.')
                gain_db = round(gain_db - max(0.1, peak - TARGET_DBTP), 8)
                if gain_db < -MAX_ATTENUATION_DB:
                    raise RuntimeError('The encoded listening copy needs more than the permitted peak correction.')
                candidate.unlink()
                on_status('Reducing listening-copy gain and encoding again from the original PCM master.')
        # The source/metadata leases have completed before any final publication.
        check_cancelled(cancelled)
        identity = file_identity(regular_file(candidate))
        with verified_reader(candidate, expected_identity=identity) as stream:
            change_time = stream_change_time(stream)
            if sha256_file(candidate, expected_identity=identity, cancelled=cancelled) != report['sha256']:
                raise RuntimeError('The encoded listening copy changed after peak measurement.')

        def publication_cancelled():
            if cancelled():
                return True
            # The existing publisher calls this again after its writable fsync
            # and before rename. Release the read lease before its native move.
            with verified_reader(candidate, expected_identity=identity) as stream:
                if stream_change_time(stream) != change_time:
                    raise RuntimeError('The encoded listening copy changed before publication.')
            return False

        publish_noreplace(candidate, output, cancelled=publication_cancelled)
    return report, {'attempts': attempts, 'gain_db': gain_db, 'initial_true_peak_dbfs': initial_peak,
                    'status': ('unknown' if peak is None else 'over_full_scale' if peak > 0 else
                               'corrected' if gain_db else 'within_full_scale')}


def peak_guard_matches(decision, report):
    """Validate the decision associated with an already verified measurement."""
    if not isinstance(decision, dict) or not isinstance(report, dict):
        return False
    if not all(key in decision for key in ('attempts', 'gain_db', 'initial_true_peak_dbfs', 'status')):
        return False
    attempts, gain, initial = (decision[key] for key in ('attempts', 'gain_db', 'initial_true_peak_dbfs'))
    peak = report.get('true_peak_dbfs')
    format = report.get('format')
    if not isinstance(format, str) or format not in LOSSY | LOSSLESS or 'true_peak_dbfs' not in report:
        return False
    def finite(value):
        try:
            return type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            return False
    if (type(attempts) is not int or not 1 <= attempts <= MAX_ATTEMPTS
            or not finite(gain) or not -MAX_ATTENUATION_DB <= gain <= 0
            or (initial is not None and not finite(initial))
            or (peak is not None and not finite(peak))):
        return False
    status = decision['status']
    if attempts == 1:
        expected = 'unknown' if peak is None else 'over_full_scale' if peak > 0 else 'within_full_scale'
        return (gain == 0 and initial == peak and status == expected
                and (format in LOSSLESS or peak is None or peak <= 0))
    if not (format in LOSSY and gain < 0 and initial is not None and initial > 0
            and peak is not None and peak <= 0 and status == 'corrected'):
        return False
    first_gain = round(-max(0.1, initial - TARGET_DBTP), 8)
    return gain == first_gain if attempts == 2 else gain < first_gain - 1.0
