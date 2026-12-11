"""Source-bound selected-span voices for literal narration.

The selection is a performance annotation, never a text edit. The persisted
record binds the immutable source identity and both source and reading-copy
digests. A stale or approximate selection must be reviewed again.
"""
from bisect import bisect_right
from dataclasses import dataclass, asdict, replace
import hashlib
import json
import unicodedata

from .models import Role, ProductionPlan, speech_language
from .production import plan_narration
from ..reader.narration_text import NarrationDraft, text_digest

MAX_OVERRIDES = 1024
MAX_VOICES = 63


@dataclass(frozen=True)
class SpanVoice:
    start: int
    end: int
    source_start: int
    source_end: int
    voice: str
    # None retains the v1 project-language inheritance contract.
    language: str | None = None
    rate: int = 0
    pitch: int = 0
    volume: float = 1.0

    def __post_init__(self):
        Role('Span voice', voice=self.voice, rate=self.rate, pitch=self.pitch, volume=self.volume)
        # Equivalent controls must retain one request/plan/cache identity after
        # save/reopen or an explicit reset (JSON 1 and 1.0 are the same volume).
        object.__setattr__(self, 'volume', float(self.volume))

    @property
    def speech_key(self):
        return self.voice, self.language, self.rate, self.pitch, self.volume

    def effective_key(self, language):
        return (self.voice, self.language if self.language is not None else language,
                self.rate, self.pitch, self.volume)

    @property
    def has_speech_settings(self):
        return (self.rate, self.pitch, self.volume) != (0, 0, 1.0)


@dataclass(frozen=True)
class SpanVoices:
    source_id: str
    source_sha256: str
    reading_sha256: str
    selections: tuple[SpanVoice, ...]

    def to_dict(self):
        # Preserve v1 voice-only and v2 language records byte for byte. Native
        # speech settings need v3; every row then retains language and controls.
        version = (3 if any(item.has_speech_settings for item in self.selections)
                   else 2 if any(item.language is not None for item in self.selections) else 1)
        selections = [asdict(item) for item in self.selections]
        for item in selections:
            if version < 3:
                for key in ('rate', 'pitch', 'volume'):
                    del item[key]
            if version == 1:
                del item['language']
        return {'kind': 'narration-span-voices', 'version': version,
                'source_id': self.source_id, 'source_sha256': self.source_sha256,
                'reading_sha256': self.reading_sha256,
                'selections': selections}

    @classmethod
    def from_dict(cls, value, draft):
        keys = {'kind', 'version', 'source_id', 'source_sha256',
                'reading_sha256', 'selections'}
        if (type(value) is not dict or set(value) != keys
                or value['kind'] != 'narration-span-voices'
                or type(value['version']) is not int or value['version'] not in (1, 2, 3)
                or type(value['selections']) is not list
                or len(value['selections']) > MAX_OVERRIDES):
            raise ValueError('Invalid selected-span voice record.')
        selections = []
        fields = {'start', 'end', 'source_start', 'source_end', 'voice'}
        if value['version'] >= 2:
            fields.add('language')
        if value['version'] == 3:
            fields |= {'rate', 'pitch', 'volume'}
        for item in value['selections']:
            if type(item) is not dict or set(item) != fields:
                raise ValueError('Invalid selected-span voice record.')
            selections.append(SpanVoice(**item))
        record = cls(value['source_id'], value['source_sha256'],
                     value['reading_sha256'], tuple(selections))
        record.validate(draft)
        return record

    @classmethod
    def empty(cls, draft):
        draft.assert_source()
        return cls(draft.source_id, draft.source_sha256, text_digest(draft.text), ())

    def validate(self, draft):
        if not isinstance(draft, NarrationDraft):
            raise ValueError('Choose a source-bound narration draft.')
        draft.assert_source()
        reading = draft.text
        if (self.source_id != draft.source_id
                or self.source_sha256 != draft.source_sha256
                or self.reading_sha256 != text_digest(reading)):
            raise ValueError('The narration source or reading copy changed. Review selected voices again.')
        if type(self.selections) is not tuple or len(self.selections) > MAX_OVERRIDES:
            raise ValueError('Too many selected-span voice overrides.')
        cursor = 0
        for item in self.selections:
            if type(item) is not SpanVoice or any(type(n) is not int for n in (
                    item.start, item.end, item.source_start, item.source_end)):
                raise ValueError('Invalid selected-span voice offsets.')
            if not cursor <= item.start < item.end <= len(reading):
                raise ValueError('Selected-span voices must be ordered and cannot overlap.')
            selected = reading[item.start:item.end]
            if not selected.strip() or '\f' in selected:
                raise ValueError('Select spoken text within one source segment.')
            for boundary in (item.start, item.end):
                if 0 < boundary < len(reading) and (
                        reading[boundary - 1:boundary + 1] == '\r\n'
                        or unicodedata.category(reading[boundary]).startswith('M')
                        or '\u200d' in reading[boundary - 1:boundary + 1]):
                    raise ValueError('Select complete characters and line breaks for a voice override.')
            first, last, exact = draft.source_range(item.start, item.end)
            if (not exact or (first, last) != (item.source_start, item.source_end)
                    or draft.source_text[first:last] != selected):
                raise ValueError('Select text with exact original-source offsets.')
            if (type(item.voice) is not str or item.voice != item.voice.strip()
                    or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in item.voice)):
                raise ValueError('Choose a valid local voice.')
            if item.language is not None:
                speech_language(item.language)
            Role('Span voice', voice=item.voice, language=item.language or 'en',
                 rate=item.rate, pitch=item.pitch, volume=item.volume)
            text_digest(item.voice)
            cursor = item.end
        if len({item.speech_key for item in self.selections}) > MAX_VOICES:
            raise ValueError('Too many distinct selected-span voice settings.')
        return self

    def assign(self, draft, start, end, voice, *, language=None, rate=None, pitch=None, volume=None):
        self.validate(draft)
        if voice is None and language is not None:
            raise ValueError('Choose a language only with a selected-span voice.')
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(draft.text):
            raise ValueError('Choose a nonempty selected-span range.')
        first, last, exact = draft.source_range(start, end)
        if not exact:
            raise ValueError('Select text with exact original-source offsets.')
        # Only the identical range may be replaced; partial overlap requires
        # explicit removal/review, not an implicit change of adjacent voices.
        previous = next((item for item in self.selections
                         if (item.start, item.end) == (start, end)), None)
        items = tuple(item for item in self.selections if (item.start, item.end) != (start, end))
        if voice is not None:
            item = (replace(previous, voice=voice, language=language) if previous is not None
                    else SpanVoice(start, end, first, last, voice, language))
            settings = {key: value for key, value in
                        (('rate', rate), ('pitch', pitch), ('volume', volume)) if value is not None}
            items += (replace(item, **settings),)
        revised = replace(self, selections=tuple(sorted(items, key=lambda item: item.start)))
        return revised.validate(draft)


def plan_with_span_voices(draft, record, *, title='Narration',
                         voice='sapi5:default', language='en'):
    """Keep the original narration partition except at explicitly selected edges.

    Untouched lines retain their complete identity, text and synthesis settings.
    The existing renderer's text/voice/engine cache keys therefore remain valid.
    This does not claim that splitting a line preserves its original prosody.
    """
    if type(record) is not SpanVoices:
        raise ValueError('Choose a validated selected-span voice record.')
    record.validate(draft)
    plan = plan_narration(draft.text, title=title, voice=voice, language=language)
    if not record.selections:
        return plan
    narrator = plan.roles[0]
    roles = {(voice, language, narrator.rate, narrator.pitch, narrator.volume): narrator}
    for item in record.selections:
        key = item.effective_key(language)
        selected_language = key[1]
        if key not in roles:
            identity = item.voice if selected_language == language else item.voice + '\0' + selected_language
            if item.has_speech_settings:
                identity = 'span-speech-v3\0' + json.dumps(
                    [item.voice, selected_language, item.rate, item.pitch, float(item.volume)],
                    ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            name = 'Span voice ' + hashlib.sha256(identity.encode('utf-8')).hexdigest()
            roles[key] = replace(narrator, name=name, voice=item.voice, language=selected_language,
                                 rate=item.rate, pitch=item.pitch, volume=item.volume)
    selections = record.selections
    ends = tuple(item.end for item in selections)
    scenes = []
    for scene in plan.scenes:
        events = []
        for event in scene.events:
            start, end = event.source_start, event.source_end
            index = bisect_right(ends, start)
            if index == len(selections) or selections[index].start >= end:
                events.append(event)
                continue
            cursor = start
            pieces = []
            while index < len(selections) and selections[index].start < end:
                item = selections[index]
                first, last = max(start, item.start), min(end, item.end)
                if cursor < first:
                    pieces.append((cursor, first, narrator.name))
                pieces.append((first, last, roles[item.effective_key(language)].name))
                cursor = last
                index += 1
            if cursor < end:
                pieces.append((cursor, end, narrator.name))
            # Merge only adjacent parts of this same original line with equal
            # settings. Never coalesce neighboring original cache chunks.
            merged = []
            for first, last, role in pieces:
                if merged and merged[-1][2] == role:
                    merged[-1] = (merged[-1][0], last, role)
                else:
                    merged.append((first, last, role))
            for first, last, role in merged:
                identity = event.id if (first, last) == (start, end) else f'{event.id}-{first}-{last}'
                events.append(replace(event, id=identity, role=role,
                                      text=plan.original_script[first:last],
                                      source_start=first, source_end=last))
        scenes.append(replace(scene, events=tuple(events)))
    return replace(plan, roles=tuple(roles.values()), scenes=tuple(scenes))
