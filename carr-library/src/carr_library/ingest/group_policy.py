"""Explicit bounded atomic groups for the current original-text importer.

This policy selects one catalog transaction and one existing native worker.
It does not change the default per-request import, any source decoder, or the
full catalog validation required before a real commit.
"""
from dataclasses import dataclass

SCHEMA = 'carr-atomic-import-group/1'
MAX_REQUESTS = 1000
MAX_SOURCE_BYTES = 64 * 1024**2
MAX_FRAGMENTS = 262144
MAX_CHECKPOINT_BYTES = 512 * 1024**2
MAX_IDENTITY_BYTES = 16 * 1024**2
MAX_GROUP_MESSAGE = 256 * 1024
MAX_GROUP_SECONDS = 600


@dataclass(frozen=True)
class AtomicImportGroup:
    maximum_requests: int = MAX_REQUESTS
    maximum_source_bytes: int = MAX_SOURCE_BYTES
    maximum_fragments: int = MAX_FRAGMENTS
    maximum_checkpoint_bytes: int = MAX_CHECKPOINT_BYTES

    def __post_init__(self):
        for value, maximum in (
                (self.maximum_requests, MAX_REQUESTS),
                (self.maximum_source_bytes, MAX_SOURCE_BYTES),
                (self.maximum_fragments, MAX_FRAGMENTS),
                (self.maximum_checkpoint_bytes, MAX_CHECKPOINT_BYTES)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError('Choose finite atomic import group allowances.')

    def to_dict(self):
        return dict(schema=SCHEMA, maximum_requests=self.maximum_requests,
                    maximum_source_bytes=self.maximum_source_bytes,
                    maximum_fragments=self.maximum_fragments,
                    maximum_checkpoint_bytes=self.maximum_checkpoint_bytes)

    def check_usage(self, *, requests=0, source_bytes=0, fragments=0,
                    checkpoint_bytes=0, identity_bytes=0):
        """Check actual or conservative declared counts; never infer authority."""
        for value, maximum in (
                (requests, self.maximum_requests),
                (source_bytes, self.maximum_source_bytes),
                (fragments, self.maximum_fragments),
                (checkpoint_bytes, self.maximum_checkpoint_bytes),
                (identity_bytes, MAX_IDENTITY_BYTES)):
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError('The atomic import group exceeds its selected allowance.')


def group_policy_from_value(value):
    if type(value) is AtomicImportGroup:
        return value
    fields = {'schema', 'maximum_requests', 'maximum_source_bytes',
              'maximum_fragments', 'maximum_checkpoint_bytes'}
    if type(value) is not dict or set(value) != fields or value['schema'] != SCHEMA:
        raise ValueError('Invalid atomic import group policy.')
    return AtomicImportGroup(value['maximum_requests'], value['maximum_source_bytes'],
                             value['maximum_fragments'], value['maximum_checkpoint_bytes'])
