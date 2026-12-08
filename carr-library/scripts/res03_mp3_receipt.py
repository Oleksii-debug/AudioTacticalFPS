"""Final exact MP3 timing verdict, independent of PCM production checks."""
import json


def require_exact_mp3_geometry(rows, expected_stages):
    if not rows or tuple(row['stage'] for row in rows) != tuple(expected_stages):
        raise AssertionError('Missing, duplicate or reordered MP3 geometry evidence.')
    mismatches = [row for row in rows if (
        row['expected_rate'], row['expected_channels'], row['master_frames']
    ) != (row['decoded_rate'], row['decoded_channels'], row['decoded_frames'])]
    if mismatches:
        raise AssertionError('MP3 gapless geometry mismatch: ' + json.dumps(mismatches))
