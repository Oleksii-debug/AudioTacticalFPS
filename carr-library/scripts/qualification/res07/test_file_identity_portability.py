"""Simulate differing lstat/fstat ctime views without claiming Windows execution."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import os
import wave

import pytest
from score_observation import read_bound
from verify_pcm_observation import verify_pcm_observation


@pytest.fixture
def media(tmp_path):
    path = tmp_path / 'голос.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(32000))
    return path, sha256(path.read_bytes()).hexdigest()


def read(reader, media):
    path, digest = media
    if reader == 'bytes':
        actual, raw = read_bound(path, 1024**2, lambda: False, retain=True)
        assert actual == digest and sha256(raw).hexdigest() == digest
    else:
        assert verify_pcm_observation(path, digest, 1000)['frames'] == 16000


def changed_stamp(info, **overrides):
    values = {key: getattr(info, key) for key in ('st_dev', 'st_ino', 'st_mode', 'st_nlink',
                                                  'st_size', 'st_mtime_ns', 'st_ctime_ns')}
    values['st_file_attributes'] = getattr(info, 'st_file_attributes', 0)
    values.update(overrides)
    return SimpleNamespace(**values)


def simulate(monkeypatch, path, *, offset=1000000000, fstat_change=None, lstat_change=None,
             opening_change=None):
    original_fstat, original_lstat = os.fstat, Path.lstat
    target = original_lstat(path)
    calls = {'fstat': 0, 'lstat': 0}

    def fstat(fd):
        info = original_fstat(fd)
        if (info.st_dev, info.st_ino) != (target.st_dev, target.st_ino):
            return info
        calls['fstat'] += 1
        overrides = {'st_ctime_ns': info.st_ctime_ns + offset}
        if calls['fstat'] == 1 and opening_change:
            overrides.update(opening_change(info))
        if calls['fstat'] > 1 and fstat_change:
            overrides.update(fstat_change(info))
        return changed_stamp(info, **overrides)

    def lstat(candidate, *args, **kwargs):
        info = original_lstat(candidate, *args, **kwargs)
        if candidate != path:
            return info
        calls['lstat'] += 1
        if calls['lstat'] > 1 and lstat_change:
            return changed_stamp(info, **lstat_change(info))
        return info

    monkeypatch.setattr(os, 'fstat', fstat)
    monkeypatch.setattr(Path, 'lstat', lstat)
    return calls


@pytest.mark.parametrize('reader', ['bytes', 'pcm'])
@pytest.mark.parametrize('offset', [-1000000000, 1, 1000000000])
def test_stable_cross_api_ctime_difference(reader, offset, media, monkeypatch):
    calls = simulate(monkeypatch, media[0], offset=offset)
    read(reader, media)
    assert calls == {'fstat': 2, 'lstat': 2}


@pytest.mark.parametrize('reader', ['bytes', 'pcm'])
@pytest.mark.parametrize('api', ['fstat', 'lstat'])
def test_same_api_ctime_change_is_still_rejected(reader, api, media, monkeypatch):
    def change(info):
        return {'st_ctime_ns': info.st_ctime_ns + 9999999999}
    calls = simulate(monkeypatch, media[0], **{api + '_change': change})
    with pytest.raises(ValueError, match='changed during reading'):
        read(reader, media)
    assert calls['fstat'] == 2 and calls['lstat'] == 2


@pytest.mark.parametrize('reader', ['bytes', 'pcm'])
@pytest.mark.parametrize('field', ['st_dev', 'st_ino', 'st_size', 'st_mtime_ns'])
@pytest.mark.parametrize('phase', ['opening', 'fstat', 'lstat'])
def test_cross_api_identity_or_later_stamp_change_rejected(reader, field, phase, media, monkeypatch):
    def change(info):
        return {field: getattr(info, field) + 1}
    simulate(monkeypatch, media[0], **{phase + '_change': change})
    with pytest.raises(ValueError, match='changed (before|during) reading'):
        read(reader, media)
