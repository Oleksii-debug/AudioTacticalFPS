"""Measured PCM archive admission and source receipt cancellation."""
from copy import deepcopy
from io import BytesIO
import struct
import zipfile

import pytest
from carr_library.audio.measured_audio import _bounded_directory, source_proof


def archive_bytes(count=6, *, zip64=False):
    out = BytesIO()
    original = zipfile.ZIP64_LIMIT
    try:
        if zip64:
            zipfile.ZIP64_LIMIT = 1
        with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_STORED) as archive:
            for i in range(count):
                archive.writestr(f'аудіо/{i}.wav', bytes(range(20)))
    finally:
        zipfile.ZIP64_LIMIT = original
    return out.getvalue()


def check_directory(raw):
    stream = BytesIO(raw)
    _bounded_directory(stream, len(raw))
    assert stream.tell() == 0


@pytest.mark.parametrize('count', [5, 6, 260])
@pytest.mark.parametrize('zip64', [False, True])
def test_real_central_directories(count, zip64):
    raw = archive_bytes(count, zip64=zip64)
    check_directory(raw)
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        assert len(archive.infolist()) == count
        assert all(archive.read(info) == bytes(range(20)) for info in archive.infolist())


@pytest.mark.parametrize('claimed', [5, 7, 260])
@pytest.mark.parametrize('zip64', [False, True])
def test_reject_false_central_record_count(claimed, zip64):
    raw = bytearray(archive_bytes(zip64=zip64))
    if zip64:
        position = struct.unpack_from('<Q', raw, len(raw) - 42 + 8)[0]
        struct.pack_into('<2Q', raw, position + 24, claimed, claimed)
    else:
        struct.pack_into('<2H', raw, len(raw) - 22 + 8, claimed, claimed)
    # The ordinary reader trusts the directory byte length, not these counts.
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        assert len(archive.infolist()) == 6
    with pytest.raises(ValueError, match='central'):
        check_directory(raw)


@pytest.mark.parametrize('corruption', ['signature', 'name_length', 'extra_length', 'comment_length'])
def test_reject_invalid_central_record_before_zipfile(corruption):
    raw = bytearray(archive_bytes())
    offset = struct.unpack_from('<I', raw, len(raw) - 22 + 16)[0]
    if corruption == 'signature':
        raw[offset] = 0
    else:
        index = ['name_length', 'extra_length', 'comment_length'].index(corruption)
        struct.pack_into('<H', raw, offset + 28 + index * 2, 65535)
    with pytest.raises(ValueError, match='central'):
        check_directory(raw)


def receipt(count=3):
    digest = 'a' * 64
    names = ['master.wav', 'timeline.json', 'subtitles.srt']
    names.extend(f'part-{i}.wav' for i in range(count-3))
    return dict(job_id=digest, job_sha256=digest, project_sha256=digest,
                plan_file_sha256=digest, source_script_sha256=digest,
                artifacts=[dict(name=name, size=1, sha256=digest) for name in names],
                book=dict(plan='a'*32, plan_sha256=digest,
                          part=dict(index=1, start=0, end=2, text_sha256=digest)))


@pytest.mark.parametrize('stop_at', [1, 2, 100, 1002])
def test_source_receipt_cancellation_at_admission_each_row_and_completion(stop_at):
    value = receipt(1000)
    original = deepcopy(value)
    calls = 0
    def check():
        nonlocal calls
        calls += 1
        if calls == stop_at:
            raise InterruptedError('cancelled')
    with pytest.raises(InterruptedError, match='cancelled'):
        source_proof(value, check)
    assert calls == stop_at
    assert value == original


def test_source_receipt_unchanged_and_case_sensitive_required_artifacts():
    value = receipt(1000)
    original = deepcopy(value)
    assert source_proof(value) is value
    assert value == original
    value['artifacts'][0]['name'] = 'MASTER.WAV'
    with pytest.raises(ValueError, match='original master'):
        source_proof(value)
