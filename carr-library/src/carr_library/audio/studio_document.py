"""Shared document structure for opening and backing up Audio Studio projects."""
from .models import FORMATS, SAMPLE_RATES


_STUDIO_KEYS = {'kind', 'version', 'mode', 'project_id', 'title', 'voice', 'language',
                'output_dir', 'source_reference', 'draft'}


def is_book_part(reference):
    return isinstance(reference, dict) and reference.get('kind') == 'book-audio-part'


def validate_output_settings(value, *, source_reference=None):
    """Validate the explicit overrides of the existing production plan."""
    if (type(value) is not dict or set(value) - {'output_format', 'export_stems', 'sample_rate', 'disk_budget_bytes'}
            or ('output_format' in value and value['output_format'] not in FORMATS)
            or ('export_stems' in value and type(value['export_stems']) is not bool)):
        raise ValueError('Choose a supported audio format and stem setting.')
    if 'sample_rate' in value and (type(value['sample_rate']) is not int or value['sample_rate'] not in SAMPLE_RATES):
        raise ValueError('Choose a supported production sample rate.')
    if 'disk_budget_bytes' in value and (type(value['disk_budget_bytes']) is not int
                                       or value['disk_budget_bytes'] < 1024 ** 2):
        raise ValueError('Provide a working disk budget of at least one MiB.')
    if value and is_book_part(source_reference):
        raise ValueError('Review a new book plan to change output for this saved book part.')
    return dict(value)


def document_output_settings(payload, *, invalid_message):
    """Validate the versioned fields and return any explicit overrides."""
    version = payload.get('version') if type(payload) is dict else None
    if type(version) is not int or version not in (1, 2, 3):
        raise ValueError(invalid_message)
    keys = _STUDIO_KEYS.copy()
    if version >= 2:
        keys.add('input_kind')
    if version == 3:
        keys.add('output_settings')
    if (set(payload) != keys or payload['kind'] != 'research-audio-studio'
            or payload['mode'] != 'LOCAL ONLY'):
        raise ValueError(invalid_message)
    if version >= 2 and payload['input_kind'] not in ('narration', 'script'):
        raise ValueError('The saved narration or script mode is invalid.')
    if version < 3:
        return {}
    settings = validate_output_settings(payload['output_settings'], source_reference=payload['source_reference'])
    if not settings:
        raise ValueError('The saved Audio Studio output settings are empty.')
    return settings
