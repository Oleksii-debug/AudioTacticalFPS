"""Actual current media-owner tag/cover exports, packet parity and publication."""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
from threading import Event
from types import SimpleNamespace
import wave
import zlib

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.capture_types import AudioBudget, AudioCancelled, AudioError
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio import media_metadata as metadata
from carr_library.audio import media_worker
from carr_library.audio.media_metadata import MetadataChanges

from tests.audio._media_metadata_fixture import (
    TAGS, actual, assert_complete, encoded, inspect, packet_hash, plan, png, run,
)


@pytest.mark.parametrize('suffix', ['.mp3', '.flac', '.m4a', '.m4b'])
@pytest.mark.parametrize('kind', ['png', 'jpeg'])
def test_real_current_remux_preserves_packets_chapters_and_exact_sources(actual, suffix, kind):
    cover = actual.cover
    if kind == 'jpeg':
        cover = cover.with_suffix('.jpg')
        run(actual, ['-f', 'png_pipe', '-i', actual.cover, '-frames:v', '1',
            '-c:v', 'mjpeg', '-threads:v', '1', '-f', 'image2', '-update', '1', cover])
    source = encoded(actual, suffix)
    before = inspect(actual, source)
    source_bytes, cover_bytes = source.read_bytes(), cover.read_bytes()
    reviewed = plan(actual, source, changes=MetadataChanges(TAGS, 'replace', str(cover)))
    assert not reviewed.destination.target.exists()
    result = actual.service.publish_metadata(reviewed)
    after = inspect(actual, result.output)
    assert dict(after.tags) == TAGS
    assert after.chapters == before.chapters
    assert (after.cover.width, after.cover.height, after.cover.sha256, after.cover.size) == (
        32, 24, sha256(cover_bytes).hexdigest(), len(cover_bytes))
    assert (after.audio.codec, after.audio.sample_rate, after.audio.channels) == (
        before.audio.codec, before.audio.sample_rate, before.audio.channels)
    assert packet_hash(actual, source) == packet_hash(actual, result.output) == result.receipt['audio_packet_sha256']
    assert source.read_bytes() == source_bytes and cover.read_bytes() == cover_bytes
    assert result.receipt['source']['sha256'] == sha256(source_bytes).hexdigest()
    assert result.receipt['cover'] == asdict(after.cover)
    assert result.warning == ''
    assert_complete(actual, result)


@pytest.mark.parametrize('suffix', ['.mp3', '.flac', '.m4b'])
@pytest.mark.parametrize('mode', ['keep', 'remove'])
def test_existing_cover_and_tag_removal_are_explicit(actual, suffix, mode):
    source = encoded(actual, suffix)
    first = actual.service.publish_metadata(plan(actual, source, 'first',
        MetadataChanges(TAGS, 'replace', str(actual.cover))))
    original = first.output.read_bytes()
    second = actual.service.publish_metadata(plan(actual, first.output, 'second',
        MetadataChanges({'title': 'Second explicit title', 'comment': ''}, mode)))
    after = inspect(actual, second.output)
    expected = {**TAGS, 'title': 'Second explicit title'}
    expected.pop('comment')
    assert dict(after.tags) == expected
    assert (after.cover is not None) == (mode == 'keep')
    assert second.receipt['audio_packet_sha256'] == packet_hash(actual, first.output)
    assert first.output.read_bytes() == original
    assert_complete(actual, second)


