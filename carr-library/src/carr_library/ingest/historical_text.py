"""Passive exact-form-feed reader for released strict-utf8-v1 originals.

This is historical source proof, not a new ingestion profile or permission to
resume an old request. Current request/profile codecs deliberately do not accept
this type. Retention and complete-backup copying may carry its verified bytes.
"""
from dataclasses import dataclass
from hashlib import sha256
import os

from ..audio.jobs import file_identity, regular_file, verified_reader
from .streamed_text import _decoded, _original_fragments, check_cancelled

CONFIG = '{"adapter":"strict-utf8-v1","kind":"logical_segment"}'
MAXIMUM_BYTES = 4 * 1024**3
MAXIMUM_SEGMENT_BYTES = 64 * 1024**2
MAXIMUM_SEGMENTS = 2**31 - 1


@dataclass(frozen=True)
class HistoricalTextProfile:
    maximum_bytes: int

    mime = 'text/plain'
    suffix = '.txt'
    maximum_segment_bytes = MAXIMUM_SEGMENT_BYTES
    maximum_segments = MAXIMUM_SEGMENTS

    def __post_init__(self):
        if type(self.maximum_bytes) is not int or not 1 <= self.maximum_bytes <= MAXIMUM_BYTES:
            raise ValueError('Historical TXT recovery supports a finite original through 4 GiB.')


def retained_profile(value):
    """Validate only this exact passive type; no dictionary is launch authority."""
    if type(value) is not HistoricalTextProfile:
        raise TypeError('An exact historical TXT retention profile is required.')
    return HistoricalTextProfile(value.maximum_bytes)


def prove_segment(path, *, expected_digest, expected_size, expected_count, ordinal,
                  raw_sha256, cancelled=lambda: False):
    """Read every original byte and segment before returning one digest proof.

    Empty fields retain their actual ordinals. Only one bounded field is held;
    even a very large historical field-count never creates an index in memory.
    The current shared held-descriptor/change-time reader owns the complete read.
    """
    profile = HistoricalTextProfile(expected_size)
    if (type(expected_count) is not int or not 1 <= expected_count <= MAXIMUM_SEGMENTS
            or type(ordinal) is not int or not 1 <= ordinal <= expected_count):
        return False
    check_cancelled(cancelled)
    before = regular_file(path)
    if before.st_nlink != 1 or before.st_size != expected_size:
        raise ValueError('The historical original differs from its catalog size or owner.')
    identity = file_identity(before)
    hashed, count, selected = sha256(), 0, None
    with verified_reader(path, expected_identity=identity) as stream:
        chunks = _decoded(stream, profile, hashed, cancelled)
        for fragment in _original_fragments(chunks, profile, cancelled):
            check_cancelled(cancelled)
            count += 1
            if count > expected_count:
                return False
            if count == ordinal:
                selected = sha256(fragment.text.encode('utf-8')).hexdigest()
        if stream.tell() != expected_size or os.fstat(stream.fileno()).st_nlink != 1:
            raise ValueError('The historical original changed during its complete read.')
        check_cancelled(cancelled)
        if hashed.hexdigest() != expected_digest:
            raise ValueError('The historical original checksum differs from its catalog.')
    # The last caller callback ran while verified_reader still held and
    # rechecked this exact descriptor. Do not admit another callback after it.
    return count == expected_count and selected == raw_sha256
