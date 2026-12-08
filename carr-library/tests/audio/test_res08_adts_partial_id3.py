"""Recognized ID3 magic with an incomplete header must not bypass ADTS extent checks."""
import shutil
import subprocess
import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def _tag(version=4):
    return b'ID3' + bytes((version, 0, 0, 0, 0, 0, 3)) + b'\0' * 3


def _frame():
    return bytes((0xff, 0xf1, 0x4c, 0x40, 2, 31, 0xfc)) + b'\0' * 9


@pytest.mark.parametrize('length', range(3, 10))
@pytest.mark.parametrize('prefix', [b'', _frame()], ids=['start', 'after-frame'])
def test_recognized_partial_id3_header(tmp_path, length, prefix):
    path = tmp_path / 'незавершений.aac'
    data = prefix + _tag()[:length]
    path.write_bytes(data)
    with path.open('rb') as stream:
        stream.seek(1)
        with pytest.raises(AudioError, match='declared ADTS frame or tag'):
            worker.check_adts_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1
    assert path.read_bytes() == data


@pytest.mark.parametrize('version', [2, 3, 4])
def test_complete_tag_and_unknown_suffix_are_preserved(tmp_path, version):
    path = tmp_path / 'повний.aac'
    path.write_bytes(_frame() + _tag(version) + _frame() + b'unknown')
    with path.open('rb') as stream:
        stream.seek(2)
        worker.check_adts_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 2


def test_real_adts_partial_tag(tmp_path):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path / 'джерело.aac'
    subprocess.run([binary, '-v', 'error', '-f', 'lavfi', '-i',
                    'sine=sample_rate=48000:duration=1', '-c:a', 'aac',
                    '-f', 'adts', str(path)], check=True, capture_output=True, timeout=30)
    original = path.read_bytes()
    with path.open('rb') as stream:
        worker.check_adts_extent(stream, cancelled=lambda: False)
    for length in range(3, 10):
        damaged = tmp_path / 'обрізано.aac'
        damaged.write_bytes(original + _tag()[:length])
        with damaged.open('rb') as stream:
            with pytest.raises(AudioError, match='declared ADTS frame or tag'):
                worker.check_adts_extent(stream, cancelled=lambda: False)
    assert path.read_bytes() == original
