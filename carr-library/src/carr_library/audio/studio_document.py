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
    if type(version) is not int or version not in (1, 2, 3, 4, 5):
        raise ValueError(invalid_message)
    keys = _STUDIO_KEYS.copy()
    if version >= 2:
        keys.add('input_kind')
    if version >= 3:
        keys.add('output_settings')
    if version >= 4:
        keys.add('asset_favorites')
    if version == 5:
        keys.add('span_voices')
    if (set(payload) != keys or payload['kind'] != 'research-audio-studio'
            or payload['mode'] != 'LOCAL ONLY'):
        raise ValueError(invalid_message)
    if version >= 2 and payload['input_kind'] not in ('narration', 'script'):
        raise ValueError('The saved narration or script mode is invalid.')
    if version < 3:
        return {}
    settings = validate_output_settings(payload['output_settings'], source_reference=payload['source_reference'])
    if version == 3 and not settings:
        raise ValueError('The saved Audio Studio output settings are empty.')
    if version >= 4:
        from .asset_favorites import validate_favorites
        validate_favorites(payload['asset_favorites'])
    if version == 5:
        from .span_voices import SpanVoices
        from ..reader.narration_text import NarrationDraft
        if payload['input_kind'] != 'narration' or is_book_part(payload['source_reference']):
            raise ValueError('Selected-span voices require an independent literal narration.')
        record = SpanVoices.from_dict(payload['span_voices'], NarrationDraft.from_dict(payload['draft']))
        if not record.selections:
            raise ValueError('The saved selected-span voice record is empty.')
    return settings


def studio_plain(value, label, *, limit=2048, empty=False):
    """The native editor's field contract, also used before assistant handoff."""
    if (not isinstance(value, str) or (not empty and not value.strip()) or len(value) > limit
            or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value)):
        raise ValueError(f'Enter a valid {label}.')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Text contains an invalid Unicode surrogate.') from exc
    return value


def reconstruct_studio_settings(plan, *, studio_defaults=None, cancelled=lambda: False):
    """Return parser defaults and overrides only when all typed edits are editable.

    This is a pure source-level contract: no registry, filesystem, rendering,
    or native window. It is shared by review, execution, and the Studio.
    """
    from dataclasses import replace
    from .models import ProductionPlan
    from .production import parse_script, plan_narration

    def check():
        if cancelled():
            raise InterruptedError('Studio plan reconstruction stopped.')

    check()
    if not isinstance(plan, ProductionPlan):
        raise ValueError('Choose a verified production plan to open in Audio Studio.')
    narrator = next((role for role in plan.roles if role.name == 'Narrator'), None)
    if narrator is None:
        raise ValueError('The plan needs an explicit script with the default Narrator role.')
    title = studio_plain(plan.title, 'project title', limit=256)
    if not plan.original_script.strip():
        raise ValueError('Enter or import a script before previewing or rendering.')
    try:
        plan.original_script.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Text contains an invalid Unicode surrogate.') from exc
    if studio_defaults is None:
        voice, language = narrator.voice, narrator.language
    else:
        if type(studio_defaults) is not dict or set(studio_defaults) != {'voice', 'language'}:
            raise ValueError('Invalid Studio parser defaults.')
        voice, language = studio_defaults['voice'], studio_defaults['language']
    parser = plan_narration if plan.input_kind == 'narration' else parse_script

    def reparse(voice, language):
        check()
        voice = studio_plain(voice, 'local voice', limit=2048)
        language = studio_plain(language, 'language code', limit=80)
        candidate = parser(plan.original_script, title=title, voice=voice, language=language)
        check()
        return candidate

    initial = reparse(voice, language)
    settings = validate_output_settings({key: getattr(plan, key) for key in
                    ('output_format', 'export_stems', 'sample_rate', 'disk_budget_bytes')
                    if getattr(plan, key) != getattr(initial, key)})
    reconstructed = replace(initial, **settings) if settings else initial
    check()
    if reconstructed == plan:
        return voice, language, settings
    # Legacy structured results omit the original parser defaults. Infer at
    # most one alternative from mismatched role fields; never from the live
    # registry, and never accept only a partial match.
    actual = {role.name: role for role in reconstructed.roles}
    if studio_defaults is None and set(actual) == {role.name for role in plan.roles}:
        voices = {role.voice for role in plan.roles if role.voice != actual[role.name].voice}
        languages = {role.language for role in plan.roles if role.language != actual[role.name].language}
        if (voices or languages) and len(voices) <= 1 and len(languages) <= 1:
            voice = next(iter(voices), voice)
            language = next(iter(languages), language)
            alternative = reparse(voice, language)
            if settings:
                alternative = replace(alternative, **settings)
            check()
            if alternative == plan:
                return voice, language, settings
    raise ValueError('The source script does not reconstruct all typed plan edits. '
                     'Include the edits in the structured script before opening it in Studio.')
