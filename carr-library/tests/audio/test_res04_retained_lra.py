"""Retained export receipts must obey the same LRA domain as live measurements."""
import pytest
from carr_library.audio.export_measurement import encoded_measurement_matches


@pytest.mark.parametrize('level,peak', [(-18.0, -1.0), (None, -3.0), (None, None)])
@pytest.mark.parametrize('lra,accepted', [
    (None, False), (-0.01, False), (-1000, False), (True, False),
    (float('nan'), False), (float('inf'), False), ('0', False), (10**400, False),
    (0, True), (0.0, True), (-0.0, True), (0.125, True), (22.0, True),
])
def test_retained_lra_domain(level, peak, lra, accepted):
    artifact = 'master.flac'
    checksum = 'a' * 64
    receipt = {'artifact': artifact, 'format': 'flac', 'sha256': checksum,
               'integrated_lufs': level, 'true_peak_dbfs': peak, 'loudness_range_lu': lra,
               'status': 'measured' if level is not None and peak is not None else 'unmeasurable',
               'true_peak_over_full_scale': None if peak is None else peak > 0,
               'measurement': 'FFmpeg loudnorm decoded input measurements'}
    files = [{'name': artifact, 'sha256': checksum}]
    assert encoded_measurement_matches(receipt, artifact, files) is accepted
