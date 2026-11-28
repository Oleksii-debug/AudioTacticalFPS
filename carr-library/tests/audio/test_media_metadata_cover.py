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


