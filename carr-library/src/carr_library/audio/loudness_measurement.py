"""Decode one FFmpeg loudnorm input report without inventing measurements."""
import json
import math
import re


def parse_loudnorm_input(log):
    """Only negative infinity in input level/peak denotes an undefined value."""
    # JSON object members have no required order. Count even incomplete input
    # reports so a second diagnostic cannot be hidden behind another first key.
    matches = [block for block in re.findall(r'\{[^{}]*\}', log)
               if re.search(r'"input_(?:i|tp|lra)"\s*:', block)]
    if len(matches) != 1:
        raise RuntimeError('FFmpeg did not return one loudness measurement.')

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
        data = json.loads(matches[0], object_pairs_hook=unique)
        return {'integrated_lufs': measured('input_i'),
                'true_peak_dbfs': measured('input_tp'),
                'loudness_range_lu': measured('input_lra')}
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise RuntimeError('Invalid FFmpeg loudness measurement.') from exc
