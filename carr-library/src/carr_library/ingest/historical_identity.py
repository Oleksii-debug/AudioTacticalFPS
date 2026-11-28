"""Exact passive codec for released import budgets and adoption provenance.

These values describe historical evidence. They never select current resource
admission, source profiles, OCR reviews, publication attempts or execution.
"""
from dataclasses import asdict, dataclass
import math
import re

SCHEMA = 'carr-import-budget/1'
MIB = 1024 ** 2
MAX_COUNT = 2 ** 63 - 1
MAX_SEGMENT_BYTES = 64 * MIB
MAX_CHECKPOINT_BYTES = 16 * MIB


def _positive(value, name, maximum=MAX_COUNT):
    if type(value) is not int or not 0 < value <= maximum:
        raise ValueError(f'{name} must be a positive bounded integer.')
    return value


@dataclass(frozen=True)
class HistoricalImportBudget:
    """Frozen released fields; no current execution policy is constructed."""
    source_bytes: int = 64 * MIB
    segment_bytes: int = 64 * MIB
    segments: int = 1000
    steps: int = 1001
    seconds: float = 120.0
    memory_bytes: int = 3 * 1024 ** 3
    library_bytes: int = 256 * MIB
    temporary_bytes: int = 256 * MIB

    def __post_init__(self):
        for name in ('source_bytes', 'segment_bytes', 'segments', 'steps',
                     'memory_bytes', 'library_bytes', 'temporary_bytes'):
            _positive(getattr(self, name), name)
        if self.segment_bytes > MAX_SEGMENT_BYTES:
            raise ValueError('One source segment must remain within the existing 64 MiB record allowance.')
        if self.segments > 2 ** 31 - 1 or self.steps > self.segments + 1:
            raise ValueError('Choose a finite segment count and at most one publication step beyond it.')
        if (type(self.seconds) not in (int, float) or not math.isfinite(self.seconds)
                or not 0.1 <= self.seconds <= 86400):
            raise ValueError('Choose a finite import work-slice allowance between 0.1 and 86400 seconds.')
        # The source index uses two unsigned 64-bit integers per segment.
        # Text decoding/JSON have a separate record-sized working allowance.
        required_memory = 64 * MIB + 4 * self.segment_bytes + 16 * self.segments
        if self.memory_bytes < required_memory:
            raise ValueError('The memory allowance does not cover the selected segment/index budgets.')
        if self.library_bytes < self.source_bytes or self.temporary_bytes < self.source_bytes:
            raise ValueError('Both selected disk allowances must cover one complete source copy.')
        object.__setattr__(self, 'seconds', float(self.seconds))

    def to_dict(self):
        return dict(schema=SCHEMA, **asdict(self))

    @classmethod
    def from_dict(cls, value):
        fields = {'schema', 'source_bytes', 'segment_bytes', 'segments', 'steps',
                  'seconds', 'memory_bytes', 'library_bytes', 'temporary_bytes'}
        if type(value) is not dict or set(value) != fields or value['schema'] != SCHEMA:
            raise ValueError('Unsupported import resource budget.')
        result = cls(**{key: item for key, item in value.items() if key != 'schema'})
        if result.to_dict() != value:
            raise ValueError('Noncanonical import resource budget.')
        return result


def record_budget(record):
    """The released request-v2 shape is disjoint from current source profiles."""
    if type(record) is not dict or type(record.get('version')) is not int:
        raise ValueError('Invalid historical import request.')
    if record['version'] == 1 and 'import_budget' not in record:
        return None
    if record['version'] == 2 and 'import_budget' in record:
        return HistoricalImportBudget.from_dict(record['import_budget'])
    raise ValueError('Unsupported historical import request budget.')


def source_limit(mime, budget):
    maximum = (budget or HistoricalImportBudget()).source_bytes
    return min(maximum, 4 * 1024**3 if mime in ('text/plain', 'application/pdf') else 64 * MIB)


ORIGIN_SCHEMA = 'carr-historical-import-origin/1'
_ORIGIN_FIELDS = {'schema', 'archive_sha256', 'record_sha256', 'request_id',
                  'job', 'checkpoints', 'source_sha256', 'review_sha256', 'record', 'row_id'}


def origin_value(value):
    """Validate a provenance link; the current owner still proves every input."""
    if type(value) is not dict or set(value) != _ORIGIN_FIELDS or value['schema'] != ORIGIN_SCHEMA:
        raise ValueError('Invalid historical import provenance.')
    for key in ('archive_sha256', 'record_sha256', 'source_sha256', 'review_sha256'):
        if type(value[key]) is not str or not re.fullmatch('[0-9a-f]{64}', value[key]):
            raise ValueError('Invalid historical import provenance digest.')
    if type(value['request_id']) is not str or not re.fullmatch('[0-9a-f]{32}', value['request_id']):
        raise ValueError('Invalid historical import request identity.')
    record = value['record']
    request_record = type(record) is str and re.fullmatch(r'import-requests/[0-9a-f]{32}\.json', record)
    batch_record = type(record) is str and re.fullmatch(r'import-batches/[0-9a-f]{32}\.json', record)
    if not request_record and not batch_record:
        raise ValueError('Invalid historical import record name.')
    if request_record:
        if value['row_id'] is not None or record != 'import-requests/' + value['request_id'] + '.json':
            raise ValueError('Historical request provenance names a different record.')
    elif type(value['row_id']) is not str or not re.fullmatch('[0-9a-f]{32}', value['row_id']):
        raise ValueError('Historical batch provenance requires its exact row.')
    if value['job'] is not None and (type(value['job']) is not str
            or not re.fullmatch('[0-9a-f]{64}', value['job'])):
        raise ValueError('Invalid historical import journal identity.')
    if type(value['checkpoints']) is not int or not 0 <= value['checkpoints'] <= 100_000:
        raise ValueError('Invalid historical checkpoint count.')
    if value['job'] is None and value['checkpoints']:
        raise ValueError('Historical checkpoints require their original job.')
    return dict(value)

def request_origin(value, expected_manifest, pinned_asset=None):
    """A link must describe the very original owned by the current request."""
    result = origin_value(value)
    if (type(expected_manifest) is not dict
            or type(expected_manifest.get('sha256')) is not str
            or not re.fullmatch('[0-9a-f]{64}', expected_manifest['sha256'])
            or result['source_sha256'] != expected_manifest['sha256']
            or pinned_asset is not None and pinned_asset != result['source_sha256']):
        raise ValueError('Historical provenance differs from the current original source.')
    return result
