"""Final exact MP3 timing verdict, independent of PCM production checks."""
import json


_GEOMETRY_FIELDS = ('expected_rate', 'expected_channels', 'master_frames',
                    'decoded_rate', 'decoded_channels', 'decoded_frames')


def require_exact_mp3_geometry(rows, expected_stages, *, expected_run_keys=None):
    stages = tuple(expected_stages)
    rows = tuple(rows)
    if (not stages or any(type(stage) is not str or not stage for stage in stages)
            or len(set(stages)) != len(stages)
            or any(not isinstance(row, dict) for row in rows)
            or tuple(row.get('stage') for row in rows) != stages):
        raise AssertionError('Missing, duplicate or reordered MP3 geometry evidence.')
    if any(type(row.get(field)) is not int or row[field] <= 0
           for row in rows for field in _GEOMETRY_FIELDS):
        raise AssertionError('MP3 geometry requires positive integer measurements.')
    mismatches = [row for row in rows if (
        row['expected_rate'], row['expected_channels'], row['master_frames']
    ) != (row['decoded_rate'], row['decoded_channels'], row['decoded_frames'])]
    if mismatches:
        raise AssertionError('MP3 gapless geometry mismatch: ' + json.dumps(mismatches))
    if any(row.get('exact') is not True or type(row.get('frame_delta')) is not int
           or row['frame_delta'] != 0 for row in rows):
        raise AssertionError('Inconsistent MP3 geometry verdict or frame delta.')
    if expected_run_keys is not None:
        keys = tuple(expected_run_keys)
        if (len(keys) != len(stages) or any(type(key) is not str or not key for key in keys)
                or tuple(row.get('run_key') for row in rows) != keys):
            raise AssertionError('MP3 geometry does not belong to the measured render runs.')
