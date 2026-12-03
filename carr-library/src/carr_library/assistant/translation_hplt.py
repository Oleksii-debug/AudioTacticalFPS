"""Explicit client protocol for the separately selected HPLT EN/UK family.

The local API reports directions and text; it does not attest model bytes,
installed-runtime provenance, offline execution or linguistic quality.
"""
from . import translation_local as local

ADAPTER = 'hplt-local-translation'
MODEL = 'hplt-v2-opus-en-uk-ct2-float32-1'
PROTOCOL = 'hplt-v2-en-uk-direct/1'
DIRECTIONS = frozenset((('en', 'uk'), ('uk', 'en')))


def wire(text, source, target):
    if type(source) is not str or type(target) is not str or (source, target) not in DIRECTIONS:
        raise ValueError('HPLT requires explicit English and Ukrainian in opposite directions; detection is unavailable.')
    if type(text) is not str or not text.strip() or len(text) > 5000 or '\0' in text:
        raise ValueError('Choose a nonempty HPLT text chunk of at most 5000 characters.')
    text.encode('utf-8', errors='strict')
    _, body, _ = local.request('translation.text', dict(q=text, source=source, target=target))
    return body


def validate_languages(rows):
    local.validate_languages(rows)
    if (len(rows) != 2 or {row['language'] for row in rows} != {'en', 'uk'}
            or any(row['targets'] != ['uk' if row['language'] == 'en' else 'en'] for row in rows)):
        raise ValueError('The selected HPLT family requires only its exact EN/UK directional inventory.')
    return rows


def response(raw, *, operation, text='', source='auto', target='en'):
    if operation == 'languages':
        if (text, source, target) != ('', 'auto', 'en'):
            raise ValueError('HPLT discovery accepts no selected source text or direction.')
        result = local.response(raw, 'translation.languages', {}, maximum=200000)
        return {'languages': validate_languages(result['languages'])}
    if operation != 'text':
        raise ValueError('Unsupported HPLT translation operation.')
    body = wire(text, source, target)
    return local.response(raw, 'translation.text', body, maximum=200000)
