"""Decode one FFmpeg loudnorm input report without inventing measurements."""
import json
import math
import re


def parse_loudnorm_input(log):
    """Only negative infinity in input level/peak denotes an undefined value."""
    # FFmpeg prints user-controlled metadata in the same diagnostic stream.
    # Only an unindented loudnorm filter header introduces its native report.
    # Windows printf may omit the 0x prefix; progress uses carriage returns.
    headers = list(re.finditer(
        r'(?<![^\r\n])\[Parsed_loudnorm_\d+ @ (?:0x)?[0-9a-fA-F]+\][ \t]*\r?\n', log))
    native = bool(headers or re.search(r'(?:^|[\r\n])(?:Input|Output) #\d+,', log))
    if native:
        if len(headers) != 1:
            raise RuntimeError('FFmpeg did not return one loudness measurement.')
        report = log[headers[0].end():].lstrip(' \t\r\n')
    else:
        # Retain strict support for standalone report fixtures; order of
        # JSON members is immaterial and a second partial report is invalid.
        matches = [block for block in re.findall(r'\{[^{}]*\}', log)
                   if re.search(r'"input_(?:i|tp|lra)"\s*:', block)]
        if len(matches) != 1:
            raise RuntimeError('FFmpeg did not return one loudness measurement.')
        report = matches[0]

    def unique(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError('Duplicate loudness field.')
            data[key] = value
        return data

    def measured(key):
        raw = data[key]
        if type(raw) not in (str, int, float):
            raise ValueError('Invalid loudness field type.')
        if raw == '-inf' and key != 'input_lra':
            return None
        value = float(raw)
        if not math.isfinite(value) or (key == 'input_lra' and value < 0):
            raise ValueError('Invalid loudness field value.')
        return value

    try:
        data, end = json.JSONDecoder(object_pairs_hook=unique).raw_decode(report)
        # A native report may be followed by the normal FFmpeg summary, but
        # another adjacent JSON object (including a truncated one) is not a
        # settled single measurement. Do not silently use the first result.
        if native and report[end:].lstrip(' \t\r\n').startswith('{'):
            raise ValueError('More than one native loudness report.')
        if not isinstance(data, dict):
            raise ValueError('Invalid loudness report type.')
        return {'integrated_lufs': measured('input_i'),
                'true_peak_dbfs': measured('input_tp'),
                'loudness_range_lu': measured('input_lra')}
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise RuntimeError('Invalid FFmpeg loudness measurement.') from exc
