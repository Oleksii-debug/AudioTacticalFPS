"""Finite, explicit speech preparation of a separate reading-copy passage.

This is a deterministic two-locale proposal, not linguistic inference, a
translator or a speech engine. Every accepted edit carries its original span.
"""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import math
import re
import unicodedata
from time import perf_counter_ns

from ..assistant.translation_literals import LINE_BREAK_CHARACTERS, backtick_run_links

MAX_TEXT_CHARACTERS = 200_000
MAX_STRESS_PREVIEW_CHARACTERS = 24_000
MAX_OUTPUT_CHARACTERS = 1_000_000
MAX_EDITS = 5_000
MAX_TOKENS = 50_000
LOCALES = ('uk-UA', 'en-US')
ACTIONS = ('keep', 'read', 'skip')


@dataclass(frozen=True)
class SpeechOptions:
    mode: str = 'verbatim'
    locale: str = ''
    numbers: bool = False
    dates: bool = False
    units: bool = False
    abbreviations: bool = False
    math: bool = False
    symbols: bool = False
    date_format: str = 'iso'
    decimal_mark: str = 'locale'
    number_style: str = 'cardinal'
    headings: str = 'keep'
    tables: str = 'keep'
    footnotes: str = 'keep'
    code: str = 'keep'

    def __post_init__(self):
        if any(type(getattr(self, name)) is not str for name in ('mode', 'locale', 'date_format',
                'decimal_mark', 'number_style', 'headings', 'tables', 'footnotes', 'code')):
            raise ValueError('Speech profile names and choices must be plain text.')
        if (self.mode not in ('verbatim', 'speech', 'stress') or self.locale not in ('', *LOCALES)
                or self.mode == 'speech' and self.locale not in LOCALES
                or self.mode == 'stress' and self.locale != 'uk-UA'
                or self.date_format not in ('iso', 'locale')
                or self.decimal_mark not in ('locale', '.', ',')
                or self.number_style not in ('cardinal', 'digits')):
            raise ValueError('Choose verbatim or an explicit supported speech locale and format.')
        for name in ('numbers', 'dates', 'units', 'abbreviations', 'math', 'symbols'):
            if type(getattr(self, name)) is not bool:
                raise ValueError('Speech expansion choices must be booleans.')
        if any(getattr(self, name) not in ACTIONS for name in ('headings', 'tables', 'footnotes', 'code')):
            raise ValueError('Choose keep, read or skip for each supported structure.')
        if self.mode != 'speech' and (any(getattr(self, name) for name in
                ('numbers', 'dates', 'units', 'abbreviations', 'math', 'symbols'))
                or any(getattr(self, name) != 'keep' for name in ('headings', 'tables', 'footnotes', 'code'))):
            if self.mode == 'verbatim':
                raise ValueError('Verbatim mode keeps all source text and structure exactly.')
            raise ValueError('Use the explicit speech rules mode for expansions and structure changes.')


@dataclass(frozen=True)
class SpeechEdit:
    start: int
    end: int
    before: str
    after: str
    kind: str


@dataclass(frozen=True)
class SpeechPreview:
    source_sha256: str
    output_sha256: str
    source: str
    text: str
    options: SpeechOptions
    edits: tuple[SpeechEdit, ...]
    notices: tuple[str, ...]

    @property
    def changed(self):
        return self.text != self.source


def _text(value, maximum):
    if (type(value) is not str or len(value) > maximum or '\x00' in value
            or any(0xD800 <= ord(character) <= 0xDFFF for character in value)):
        raise ValueError('Choose a bounded Unicode reading passage without NUL or unpaired surrogates.')
    return value


def _edit_enabled(edit, options):
    """Reject edits whose category was not selected in the reviewed profile."""
    if options.mode == 'stress':
        return edit.kind == 'stress'
    if options.mode != 'speech':
        return False
    if edit.kind == 'unit':
        match = _QUANTITY.fullmatch(edit.before)
        return bool(match and (options.numbers or options.units
                               or options.symbols and match.group(3) == '%'))
    structural = {'heading': options.headings, 'table': options.tables,
                  'footnote': options.footnotes, 'code': options.code}
    if edit.kind in structural:
        return structural[edit.kind] != 'keep'
    return {'number': options.numbers, 'date': options.dates,
            'abbreviation': options.abbreviations, 'math': options.math,
            'symbol': options.symbols}.get(edit.kind, False)


def validate_preview(preview):
    """Admit only the exact deterministic proposal for the reviewed profile.

    Digests bind bytes, not the meaning of the selected locale, number style
    or read/skip controls. Replay finite speech rules at admission; stress
    remains separately validated against its original lexical characters.
    """
    _validate_preview_structure(preview)
    if preview.options.mode == 'speech':
        expected = prepare_speech(preview.source, preview.options)
        if (preview.text, preview.edits, preview.notices) != (
                expected.text, expected.edits, expected.notices):
            raise ValueError('The speech proposal no longer matches the selected rules. Preview it again.')
    return preview


def _validate_preview_structure(preview):
    """Check exact spans, bounds and digests without recursively replaying rules."""
    if not isinstance(preview, SpeechPreview) or not isinstance(preview.options, SpeechOptions):
        raise ValueError('Preview the current speech preparation before applying it.')
    _text(preview.source, MAX_STRESS_PREVIEW_CHARACTERS
          if preview.options.mode == 'stress' else MAX_TEXT_CHARACTERS)
    _text(preview.text, MAX_OUTPUT_CHARACTERS)
    if (type(preview.edits) is not tuple or len(preview.edits) > MAX_EDITS
            or type(preview.notices) is not tuple or len(preview.notices) > 32
            or any(type(value) is not str or len(value) > 300 for value in preview.notices)):
        raise ValueError('The speech proposal exceeds its review limits.')
    pieces, offset, reconstructed_length = [], 0, 0
    for edit in preview.edits:
        if (not isinstance(edit, SpeechEdit) or type(edit.start) is not int or type(edit.end) is not int
                or not offset <= edit.start < edit.end <= len(preview.source)
                or edit.kind not in ('number', 'date', 'unit', 'abbreviation', 'math', 'symbol',
                                     'heading', 'table', 'footnote', 'code', 'stress')
                or (edit.kind == 'stress') != (preview.options.mode == 'stress')
                or preview.source[edit.start:edit.end] != edit.before
                or type(edit.after) is not str or edit.before == edit.after):
            raise ValueError('The reviewed speech spans no longer match their source.')
        if not _edit_enabled(edit, preview.options):
            raise ValueError('The reviewed speech edit was not enabled in the selected profile.')
        reconstructed_length += edit.start - offset + len(edit.after)
        if reconstructed_length > MAX_OUTPUT_CHARACTERS:
            raise ValueError('The reviewed speech exceeds its output allowance.')
        _text(edit.after, MAX_OUTPUT_CHARACTERS)
        if edit.kind == 'stress':
            # Lexical review needs the complete token context, not a slice
            # which can hide an existing stress mark outside its boundaries.
            if edit.start != 0 or edit.end != len(preview.source):
                raise ValueError('Review Ukrainian stress over the complete source passage.')
            from .ukrainian_stress import validate_stress_result
            validate_stress_result(edit.before, edit.after)
        pieces.extend((preview.source[offset:edit.start], edit.after))
        offset = edit.end
    if reconstructed_length + len(preview.source) - offset > MAX_OUTPUT_CHARACTERS:
        raise ValueError('The reviewed speech exceeds its output allowance.')
    pieces.append(preview.source[offset:])
    if (''.join(pieces) != preview.text
            or sha256(preview.source.encode('utf-8')).hexdigest() != preview.source_sha256
            or sha256(preview.text.encode('utf-8')).hexdigest() != preview.output_sha256
            or preview.options.mode == 'verbatim' and (preview.edits or preview.changed)):
        raise ValueError('The speech proposal is not bound to these exact source and output bytes.')
    return preview


def prepare_ukrainian_stress(text, root, *, cancelled=lambda: False):
    if not callable(cancelled):
        raise ValueError('Use a callable speech-preparation cancellation check.')
    _text(text, MAX_STRESS_PREVIEW_CHARACTERS)
    if cancelled():
        raise InterruptedError('Speech preparation cancelled; no reading text was applied.')
    from .ukrainian_stress import suggest_ukrainian_stress

    proposed = suggest_ukrainian_stress(root, text, cancelled=cancelled)
    if cancelled():
        raise InterruptedError('Speech preparation cancelled; no reading text was applied.')
    _text(proposed, MAX_OUTPUT_CHARACTERS)
    edits = () if proposed == text else (SpeechEdit(0, len(text), text, proposed, 'stress'),)
    preview = validate_preview(SpeechPreview(sha256(text.encode('utf-8')).hexdigest(),
        sha256(proposed.encode('utf-8')).hexdigest(), text, proposed, SpeechOptions(mode='stress', locale='uk-UA'),
        edits, ('Unambiguous dictionary stress suggestions. Review before applying.',)))
    if cancelled():
        raise InterruptedError('Speech preparation cancelled; no reading text was applied.')
    return preview


_EN_SMALL = ('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen '
             'fifteen sixteen seventeen eighteen nineteen').split()
_EN_TENS = ('', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety')
_UK_SMALL = ("нуль один два три чотири п'ять шість сім вісім дев'ять десять одинадцять дванадцять "
             "тринадцять чотирнадцять п'ятнадцять шістнадцять сімнадцять вісімнадцять дев'ятнадцять").split()
_UK_TENS = ('', '', 'двадцять', 'тридцять', 'сорок', "п'ятдесят", 'шістдесят', 'сімдесят', 'вісімдесят', "дев'яносто")
_UK_HUNDREDS = ('', 'сто', 'двісті', 'триста', 'чотириста', "п'ятсот", 'шістсот', 'сімсот', 'вісімсот', "дев'ятсот")


def _plural(value):
    if value % 10 == 1 and value % 100 != 11:
        return 0
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return 1
    return 2


def _cardinal(value, locale, feminine=False):
    if locale == 'en-US':
        if value < 20:
            return _EN_SMALL[value]
        if value < 100:
            return _EN_TENS[value // 10] + ('-' + _EN_SMALL[value % 10] if value % 10 else '')
        for scale, label in ((1_000_000, 'million'), (1000, 'thousand'), (100, 'hundred')):
            if value >= scale:
                result = _cardinal(value // scale, locale) + ' ' + label
                return result + (' ' + _cardinal(value % scale, locale) if value % scale else '')
    if value < 20:
        return ('одна' if value == 1 else 'дві') if feminine and value in (1, 2) else _UK_SMALL[value]
    if value < 100:
        return _UK_TENS[value // 10] + (' ' + _cardinal(value % 10, locale, feminine) if value % 10 else '')
    if value < 1000:
        return _UK_HUNDREDS[value // 100] + (' ' + _cardinal(value % 100, locale, feminine) if value % 100 else '')
    for scale, nouns, female in ((1_000_000, ('мільйон', 'мільйони', 'мільйонів'), False),
                                 (1000, ('тисяча', 'тисячі', 'тисяч'), True)):
        if value >= scale:
            count, rest = divmod(value, scale)
            result = _cardinal(count, locale, female) + ' ' + nouns[_plural(count)]
            return result + (' ' + _cardinal(rest, locale, feminine) if rest else '')
    raise ValueError('This number is outside the finite cardinal profile.')


_FRACTIONS = (('десята', 'десятих'), ('сота', 'сотих'), ('тисячна', 'тисячних'),
              ('десятитисячна', 'десятитисячних'), ('стотисячна', 'стотисячних'),
              ('мільйонна', 'мільйонних'))


def _number(token, options, *, feminine=False):
    sign = ''
    if token[:1] in ('+', '-', '−'):
        sign, token = token[0], token[1:]
    marker = options.decimal_mark
    if marker == 'locale':
        marker = ',' if options.locale == 'uk-UA' else '.'
    if not re.fullmatch(_UNSIGNED_NUM, token):
        return None
    if (',' in token or '.' in token) and marker not in token:
        return None
    parts = token.split(marker)
    integer, fraction = parts[0], parts[1] if len(parts) == 2 else None
    if any(separator in integer for separator in _GROUP_SEPARATORS):
        if not re.fullmatch(_GROUPED_INTEGER, integer):
            return None
        integer = integer.translate(_REMOVE_GROUP_SEPARATORS)
    if fraction is not None and not re.fullmatch(r'[0-9]+', fraction):
        return None
    if len(integer) > (18 if options.number_style == 'digits' else 9):
        return None
    if options.number_style == 'cardinal' and len(integer) > 1 and integer.startswith('0'):
        return None
    if fraction is not None and (len(fraction) > 6 or options.number_style == 'digits' and len(integer + fraction) > 18):
        return None
    locale = options.locale
    digits = _UK_SMALL if locale == 'uk-UA' else _EN_SMALL
    if options.number_style == 'digits':
        spoken = ' '.join(digits[int(character)] for character in integer)
        if fraction is not None:
            spoken += (' кома ' if marker == ',' else ' крапка ') if locale == 'uk-UA' else ' point '
            spoken += ' '.join(digits[int(character)] for character in fraction)
    elif fraction is None:
        spoken = _cardinal(int(integer), locale, feminine)
    elif locale == 'en-US':
        spoken = _cardinal(int(integer), locale) + ' point ' + ' '.join(digits[int(character)] for character in fraction)
    else:
        whole, part = int(integer), int(fraction)
        spoken = (_cardinal(whole, locale, True) + (' ціла ' if _plural(whole) == 0 else ' цілих ')
                  + _cardinal(part, locale, True) + ' ' + _FRACTIONS[len(fraction) - 1][0 if _plural(part) == 0 else 1])
    if sign:
        spoken = (('плюс ' if sign == '+' else 'мінус ') if locale == 'uk-UA'
                  else ('plus ' if sign == '+' else 'minus ')) + spoken
    return spoken


# Explicit case-sensitive codes and nominative quantity labels; no magnitude,
# currency, locale or grammatical sentence-case inference.
_UNITS = {
    'm': ('meter', 'meters', 'метр', 'метри', 'метрів', 'метра', False),
    'cm': ('centimeter', 'centimeters', 'сантиметр', 'сантиметри', 'сантиметрів', 'сантиметра', False),
    'mm': ('millimeter', 'millimeters', 'міліметр', 'міліметри', 'міліметрів', 'міліметра', False),
    'km': ('kilometer', 'kilometers', 'кілометр', 'кілометри', 'кілометрів', 'кілометра', False),
    'kg': ('kilogram', 'kilograms', 'кілограм', 'кілограми', 'кілограмів', 'кілограма', False),
    'g': ('gram', 'grams', 'грам', 'грами', 'грамів', 'грама', False),
    'mg': ('milligram', 'milligrams', 'міліграм', 'міліграми', 'міліграмів', 'міліграма', False),
    's': ('second', 'seconds', 'секунда', 'секунди', 'секунд', 'секунди', True),
    'ms': ('millisecond', 'milliseconds', 'мілісекунда', 'мілісекунди', 'мілісекунд', 'мілісекунди', True),
    'min': ('minute', 'minutes', 'хвилина', 'хвилини', 'хвилин', 'хвилини', True),
    'h': ('hour', 'hours', 'година', 'години', 'годин', 'години', True),
    'Hz': ('hertz', 'hertz', 'герц', 'герци', 'герців', 'герца', False),
    'kHz': ('kilohertz', 'kilohertz', 'кілогерц', 'кілогерци', 'кілогерців', 'кілогерца', False),
    'MB': ('megabyte', 'megabytes', 'мегабайт', 'мегабайти', 'мегабайтів', 'мегабайта', False),
    'GB': ('gigabyte', 'gigabytes', 'гігабайт', 'гігабайти', 'гігабайтів', 'гігабайта', False),
    'l': ('liter', 'liters', 'літр', 'літри', 'літрів', 'літра', False),
    'ml': ('milliliter', 'milliliters', 'мілілітр', 'мілілітри', 'мілілітрів', 'мілілітра', False),
    '%': ('percent', 'percent', 'відсоток', 'відсотки', 'відсотків', 'відсотка', False),
    '°C': ('degree Celsius', 'degrees Celsius', 'градус Цельсія', 'градуси Цельсія', 'градусів Цельсія', 'градуса Цельсія', False),
    '°F': ('degree Fahrenheit', 'degrees Fahrenheit', 'градус Фаренгейта', 'градуси Фаренгейта', 'градусів Фаренгейта', 'градуса Фаренгейта', False),
    'km/h': ('kilometer per hour', 'kilometers per hour', 'кілометр за годину', 'кілометри за годину', 'кілометрів за годину', 'кілометра за годину', False),
    'm/s': ('meter per second', 'meters per second', 'метр за секунду', 'метри за секунду', 'метрів за секунду', 'метра за секунду', False),
    'm²': ('square meter', 'square meters', 'квадратний метр', 'квадратні метри', 'квадратних метрів', 'квадратного метра', False),
    'm³': ('cubic meter', 'cubic meters', 'кубічний метр', 'кубічні метри', 'кубічних метрів', 'кубічного метра', False),
}
_UK_UNIT_ALIASES = dict(zip(
    ('м', 'см', 'мм', 'км', 'кг', 'г', 'мг', 'с', 'мс', 'хв', 'год', 'Гц', 'кГц', 'МБ', 'ГБ', 'л', 'мл', 'км/год', 'м/с', 'м²', 'м³'),
    ('m', 'cm', 'mm', 'km', 'kg', 'g', 'mg', 's', 'ms', 'min', 'h', 'Hz', 'kHz', 'MB', 'GB', 'l', 'ml', 'km/h', 'm/s', 'm²', 'm³')))
_UNITS.update({alias: _UNITS[key] for alias, key in _UK_UNIT_ALIASES.items()})
_UNIT_PATTERN = '|'.join(re.escape(key) for key in sorted(_UNITS, key=len, reverse=True))
# Only nonbreaking spaces explicitly bind digit groups; ordinary spaces
# remain independent values. The scanner consumes malformed groups whole
# so the finite numeric validator can refuse rather than speak a fragment.
_GROUP_SEPARATORS = '\u00a0\u202f'
_REMOVE_GROUP_SEPARATORS = str.maketrans('', '', _GROUP_SEPARATORS)
_GROUPED_INTEGER = r'[0-9]{1,3}([\u00a0\u202f])[0-9]{3}(?:\1[0-9]{3})*'
_DIGIT_RUN = r'[0-9]+(?:[\u00a0\u202f]+[0-9]+)*'
_UNSIGNED_NUM = _DIGIT_RUN + r'(?:[.,]' + _DIGIT_RUN + r')?'
_NUM = r'[+−-]?' + _UNSIGNED_NUM
_UNIT_SPACE = r'[ \t\u00a0\u202f]*'
# Consume contiguous composite-unit continuations before trying an exact
# finite unit lookup. An unknown denominator or exponent must not turn a
# familiar prefix into a different spoken physical quantity. Atomic matching
# avoids repartitioning long continuations during scanner backtracking.
# Symbolic, decimal and compact parenthesized exponents remain unsupported whole.
# Degree-prefixed temperature units are also possible compound operands.
# Compact parenthesized operands are protected as unsupported compound
# quantities too; do not expand just the familiar numerator.
_UNIT_CONTINUATION = (r'(?>(?:[/·⋅*]\(°?[^\W\d_][\w°/·⋅*^+−⁺⁻-]*\)'
                      r'|[/·⋅*]°?[^\W\d_]\w*|\^(?:\([\w.,/+−*×÷^\-]+\)|[+−-]?[^\W\d_]\w*|[+−-]?[0-9]+(?:[.,][0-9]+)?)|[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)*)')
# Preserve numeric-looking identifiers or malformed punctuation across a
# nonbreaking group boundary instead of converting just their first digits.
_GROUPED_LEXEME = (r'(?:[^\W\d_][\w.-]*-[\w.-]*[0-9]|[+−-]?(?:\w+[.,])*\w*[0-9])'
                   r'(?:[\u00a0\u202f]+[0-9]\w*(?:[.,]\w+)*)+')
_NUMBER_END = r'(?![\w]|[.,][0-9]|[\u00a0\u202f]+[0-9])'
# Scientific notation is outside the finite spoken-math profile. Consume
# the complete numeric expression before ordinary token handling can edit
# only one side of it. Atomic operands prevent repartitioning digit runs.
_SCIENTIFIC_NUM = _NUM + r'[eE][+−-]?' + _DIGIT_RUN
_MATH_JOIN = r'[ \t]*[+\-−×÷*/=<>≤≥^][ \t]*'
_SCIENTIFIC_EXPRESSION = (r'(?<![\w.,])' + r'(?:(?>' + _NUM + r')' + _MATH_JOIN + r')*'
                          + _SCIENTIFIC_NUM + r'(?:' + _MATH_JOIN + r'(?>'
                          + _SCIENTIFIC_NUM + r'|' + _NUM + r'))*' + _NUMBER_END)
_QUANTITY = re.compile(r'(' + _NUM + r')(' + _UNIT_SPACE + r')(' + _UNIT_PATTERN + r')')
_EN_ABBREVIATIONS = {'e.g.': 'for example', 'i.e.': 'that is', 'etc.': 'et cetera', 'approx.': 'approximately'}
_UK_ABBREVIATIONS = {'напр.': 'наприклад', 'прибл.': 'приблизно', 'і т. д.': 'і так далі', 'і т. ін.': 'і таке інше'}
_ABBREVIATIONS = '|'.join(re.escape(key) for key in sorted(
    {*_EN_ABBREVIATIONS, *_UK_ABBREVIATIONS}, key=len, reverse=True))
_ABBREVIATION_TOKEN = r'(?<!\w)(?i:' + _ABBREVIATIONS + r')(?!\w)'
MAX_ABBREVIATION_CHARACTERS = max(map(len, (*_EN_ABBREVIATIONS, *_UK_ABBREVIATIONS)))


def _combining_boundary(match):
    value = match.string
    return ((match.start() > 0 and unicodedata.category(value[match.start() - 1]).startswith('M'))
            or (match.end() < len(value) and unicodedata.category(value[match.end()]).startswith('M')))


def abbreviation_ranges(text):
    """Exact spans of the finite pronunciation-profile abbreviations."""
    return (match.span() for match in re.finditer(_ABBREVIATION_TOKEN, text)
            if (not _combining_boundary(match)
                and (match.group().casefold() in _EN_ABBREVIATIONS
                     or match.group().casefold() in _UK_ABBREVIATIONS)))
_OPERATORS = {
    '+': ('plus', 'плюс'), '-': ('minus', 'мінус'), '−': ('minus', 'мінус'),
    '*': ('times', 'помножити на'), '×': ('times', 'помножити на'),
    '/': ('divided by', 'поділити на'), '÷': ('divided by', 'поділити на'),
    '=': ('equals', 'дорівнює'), '<': ('less than', 'менше ніж'), '>': ('greater than', 'більше ніж'),
    '≤': ('less than or equal to', 'менше або дорівнює'), '≥': ('greater than or equal to', 'більше або дорівнює'),
    '^': ('to the power of', 'у степені'),
}
_SYMBOLS = {
    '&': ('ampersand', 'амперсанд'), '%': ('percent sign', 'знак відсотка'),
    '@': ('at sign', 'знак ет'), '#': ('hash sign', 'знак решітки'), '$': ('dollar sign', 'знак долара'),
    '€': ('euro sign', 'знак євро'), '£': ('pound sign', 'знак фунта'),
    '±': ('plus or minus', 'плюс або мінус'), '∞': ('infinity', 'нескінченність'),
    '√': ('square root sign', 'знак квадратного кореня'), '∑': ('summation sign', 'знак суми'),
    '∫': ('integral sign', 'знак інтеграла'),
}
# Whole nonselected/invalid dates are never partially reinterpreted as math.
# Preserve common ASCII dot-atom punctuation in mailbox local parts. Keep
# backticks outside this class: the reader's existing inline-code scanner
# retains their delimiter authority. This is not an address validator.
_MAILBOX_LOCAL = r"[\w.!#$%&'*+/=?^{}|~\-\u0300-\u036f]"
_TOKEN = re.compile(
    # Protect common Unicode mailbox/domain spellings and case-insensitive
    # explicit web/mailto prefixes, including query parameters.
    # This is a reading-copy guard, not an email deliverability check.
    r'(?P<protected>(?i:https?://|www\.|mailto:)[^\s<>]+'
    r'|(?<!' + _MAILBOX_LOCAL + r')' + _MAILBOX_LOCAL + r'+'
    r'@(?:[^\W_]|[.\-\u0300-\u036f])+\.'
    r'(?:(?i:xn--)[A-Za-z0-9-]+|(?:[^\W\d_][\u0300-\u036f]*){2,})'
    r'(?![\w\-\u0300-\u036f])'
    r'|' + _SCIENTIFIC_EXPRESSION
    + r'|(?<![\w])' + _SCIENTIFIC_NUM + r'(?!\w)'
    r')|(?P<inline_ticks>`+)'
    r'|(?P<footnote>\[\^[A-Za-z0-9_-]{1,64}\])'
    r'|(?P<date>(?<!\w)[0-9]+(?:[-/.][0-9]+){2,}(?!\w))'
    r'|(?P<unit>(?<![\w.,])' + _NUM + _UNIT_SPACE + r'(?:' + _UNIT_PATTERN + r')' + _UNIT_CONTINUATION + r'(?!\w))'
    r'|(?P<grouped_literal>(?<![\w.,])(?!' + _NUM + _NUMBER_END + r')' + _GROUPED_LEXEME + r')'
    r'|(?P<identifier>(?<![\w.-])(?=[\w.-]*[0-9])(?:[^\W\d_][\w.-]*|[0-9][\w.-]*[^\W\d_][\w.-]*)(?!\w)'
    r'|(?<!\w)[0-9]+(?:,[0-9]+){2,}(?!\w))'
    r'|(?P<math>(?<![\w.,])' + _NUM + r'(?:[ \t]*[+\-−×÷*/=<>≤≥^][ \t]*(?>' + _GROUPED_LEXEME + r'|' + _NUM + r'))+' + _NUMBER_END + r')'
    r'|(?P<abbreviation>' + _ABBREVIATION_TOKEN + r')'
    r'|(?P<number>(?<![\w.,])' + _NUM + _NUMBER_END + r')'
    r'|(?P<symbol>[' + re.escape(''.join(_SYMBOLS)) + r'])'
)
_EN_MONTHS = 'January February March April May June July August September October November December'.split()
_UK_MONTHS = 'січня лютого березня квітня травня червня липня серпня вересня жовтня листопада грудня'.split()
_EN_ORDINALS = ('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth '
    'thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth '
    'twenty-first twenty-second twenty-third twenty-fourth twenty-fifth twenty-sixth twenty-seventh '
    'twenty-eighth twenty-ninth thirtieth thirty-first').split()
_UK_ORDINALS = ('першого другого третього четвертого п’ятого шостого сьомого восьмого дев’ятого десятого '
    'одинадцятого дванадцятого тринадцятого чотирнадцятого п’ятнадцятого шістнадцятого сімнадцятого '
    'вісімнадцятого дев’ятнадцятого двадцятого').split() + [
    'двадцять ' + word for word in ('першого', 'другого', 'третього', 'четвертого', 'п’ятого',
        'шостого', 'сьомого', 'восьмого', 'дев’ятого')] + ['тридцятого', 'тридцять першого']


def _date(token, options):
    try:
        if options.date_format == 'iso':
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', token):
                return None
            year, month, day = map(int, token.split('-'))
        elif options.locale == 'uk-UA':
            if not re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}', token):
                return None
            day, month, year = map(int, token.split('.'))
        else:
            if not re.fullmatch(r'[0-9]{2}/[0-9]{2}/[0-9]{4}', token):
                return None
            month, day, year = map(int, token.split('/'))
        date(year, month, day)
        if options.locale == 'uk-UA':
            return f'{_UK_ORDINALS[day - 1]} {_UK_MONTHS[month - 1]}, рік {_cardinal(year, options.locale)}'
        return f'{_EN_MONTHS[month - 1]} {_EN_ORDINALS[day - 1]}, year {_cardinal(year, options.locale)}'
    except ValueError:
        return None


def _ending(text):
    return '\r\n' if text.endswith('\r\n') else text[-1:] if text and text[-1] in LINE_BREAK_CHARACTERS else ''


def _line_content(line):
    ending = _ending(line)
    return line[:-len(ending)] if ending else line


def _table_cells(line):
    value = _line_content(line).strip()
    if '\\|' in value or '`' in value:
        raise ValueError('Escaped pipes or inline code in a table need manual reading-copy review.')
    if value.startswith('|'):
        value = value[1:]
    if value.endswith('|'):
        value = value[:-1]
    return [cell.strip() for cell in value.split('|')]


def prepare_speech(text, options=SpeechOptions(), *, cancelled=lambda: False, timeout=2.0):
    """Produce one complete bounded proposal, or raise without a partial edit."""
    _text(text, MAX_TEXT_CHARACTERS)
    if not isinstance(options, SpeechOptions):
        raise TypeError('Use explicit SpeechOptions.')
    if options.mode == 'stress':
        raise ValueError('Choose the existing local KX-47 dictionary for stress suggestions.')
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not .001 <= timeout <= 10 or not math.isfinite(timeout)):
        raise ValueError('Choose a speech-preview deadline between 0.001 and 10 seconds.')
    if not callable(cancelled):
        raise ValueError('Use a callable speech-preparation cancellation check.')
    numerator, denominator = float(timeout).as_integer_ratio()
    deadline = perf_counter_ns() + numerator * 1_000_000_000 // denominator
    edits, notices, tokens = [], set(), 0
    emitted_length, emitted_end = 0, 0

    def check():
        if cancelled():
            raise InterruptedError('Speech preparation cancelled; no reading text was applied.')
        if perf_counter_ns() >= deadline:
            raise TimeoutError('Speech preparation reached its deadline. Select a smaller passage.')

    def add(start, end, replacement, kind):
        nonlocal emitted_length, emitted_end
        check()
        if replacement == text[start:end]:
            return
        if len(edits) >= MAX_EDITS:
            raise ValueError('Speech preparation exceeds 5,000 edits. Select a smaller passage.')
        # Edits are produced in source order. Charge the already determined
        # output prefix before retaining another replacement, but do not charge
        # the unprocessed suffix: a later explicit skip may shorten it.
        if start < emitted_end:
            raise ValueError('The prepared speech edits overlap.')
        length = emitted_length + start - emitted_end + len(replacement)
        if length > MAX_OUTPUT_CHARACTERS:
            raise ValueError('The prepared speech exceeds its output allowance.')
        edits.append(SpeechEdit(start, end, text[start:end], replacement, kind))
        emitted_length, emitted_end = length, end

    uk = options.locale == 'uk-UA'
    def label(english, ukrainian):
        return ukrainian if uk else english

    def convert(match, following):
        kind, token = match.lastgroup, match.group()
        if kind in ('protected', 'identifier', 'grouped_literal'):
            return token, kind
        # A regex word boundary is not a Unicode combining boundary. Keep
        # keycap emoji, marked numerals and adjacent decomposed identifiers
        # literal rather than moving their marks onto expanded speech words.
        if _combining_boundary(match):
            return token, kind
        if kind == 'footnote':
            if options.footnotes == 'skip':
                return '', kind
            if options.footnotes == 'read':
                before = match.string[:match.start()]
                prefix = ' ' if before and not before[-1].isspace() else ''
                suffix = ' ' if following and following[0].isalnum() else ''
                return prefix + label('Footnote ', 'Примітка ') + token[2:-1] + suffix, kind
            return token, kind
        if kind == 'date':
            if not options.dates:
                return token, kind
            value = _date(token, options)
            if value is None:
                notices.add('A date-like token was kept because it is invalid or does not match the selected exact date format.')
            return value if value is not None else token, kind
        if kind == 'unit':
            quantity = _QUANTITY.fullmatch(token)
            if quantity is None:
                if options.numbers or options.units or options.math:
                    notices.add('An unsupported compound quantity was kept literally.')
                return token, kind
            number, space, unit = quantity.groups()
            if unit in _UK_UNIT_ALIASES and not uk:
                return token, kind
            forms = _UNITS[unit]
            if not (options.numbers or options.units or options.symbols and unit == '%'):
                return token, kind
            checked = _number(number, options, feminine=forms[-1])
            if checked is None:
                notices.add('An ambiguous, leading-zero or out-of-range quantity was kept literally.')
                return token, kind
            spoken = checked if options.numbers else number
            if options.units:
                unsigned = number.lstrip('+-−').translate(_REMOVE_GROUP_SEPARATORS)
                decimal = '.' in unsigned or ',' in unsigned
                integer = int(re.split('[.,]', unsigned)[0])
                noun = forms[5 if decimal else 2 + _plural(integer)] if uk else forms[0 if not decimal and integer == 1 else 1]
                return spoken + ' ' + noun, kind
            if options.symbols and unit == '%':
                return spoken + ' ' + _SYMBOLS['%'][int(uk)], kind
            return spoken + space + unit, kind
        if kind == 'math':
            if not options.math:
                return token, kind
            result, cursor, expecting_number = [], 0, True
            operand = re.compile(_NUM)
            while cursor < len(token):
                check()
                if token[cursor] in ' \t':
                    cursor += 1
                    continue
                if expecting_number:
                    found = operand.match(token, cursor)
                    if found is None:
                        return token, kind
                    value = _number(found.group(), options) if options.numbers else found.group()
                    if value is None:
                        notices.add('An ambiguous numeric expression was kept literally.')
                        return token, kind
                    result.append(value)
                    cursor = found.end()
                else:
                    operator = token[cursor]
                    if operator not in _OPERATORS:
                        return token, kind
                    result.append(_OPERATORS[operator][int(uk)])
                    cursor += 1
                expecting_number = not expecting_number
                if len(result) > 33:
                    notices.add('An expression with more than 16 operators was kept literally.')
                    return token, kind
            return (' '.join(result), kind) if not expecting_number else (token, kind)
        if kind == 'abbreviation':
            mapping = _UK_ABBREVIATIONS if uk else _EN_ABBREVIATIONS
            replacement = mapping.get(token.casefold()) if options.abbreviations else None
            if replacement is None:
                return token, kind
            if token[0].isupper():
                replacement = replacement[0].upper() + replacement[1:]
            if not following.strip() or following.lstrip(' \t').startswith(tuple(LINE_BREAK_CHARACTERS)):
                replacement += '.'
            return replacement, kind
        if kind == 'number':
            replacement = _number(token, options) if options.numbers else token
            if replacement is None:
                notices.add('An ambiguous, leading-zero or out-of-range number was kept literally.')
            return token if replacement is None else replacement, kind
        if not options.symbols:
            return token, kind
        before = match.string[:match.start()]
        left = ' ' if before and not before[-1].isspace() else ''
        right = ' ' if following and not following[0].isspace() and following[0] not in ',.;:!?)]}' else ''
        return left + _SYMBOLS[token][int(uk)] + right, kind

    def plain(value, offset=None):
        nonlocal tokens
        linked_ends = {}
        if '`' in value:
            runs, following = backtick_run_links(value, check=check,
                run_limit=MAX_TEXT_CHARACTERS, single_line=True)
            for index, closing in enumerate(following):
                check()
                if closing is not None:
                    linked_ends[runs[index][0]] = runs[closing][1]
        parts, end, position, length = [], 0, 0, 0
        while (match := _TOKEN.search(value, position)) is not None:
            check()
            position = match.end()
            if match.lastgroup == 'inline_ticks':
                closing = linked_ends.get(match.start())
                if closing is None:
                    continue
            tokens += 1
            if tokens > MAX_TOKENS:
                raise ValueError('The speech token allowance is exhausted. Select a smaller passage.')
            if match.lastgroup == 'inline_ticks':
                # Search ordinary tokens only after the literal closing run.
                # A URL beginning earlier still consumes its own backticks.
                length += closing - end
                if length > MAX_OUTPUT_CHARACTERS:
                    raise ValueError('The prepared speech exceeds its output allowance.')
                parts.extend((value[end:match.start()], value[match.start():closing]))
                end = position = closing
                continue
            replacement, kind = convert(match, value[match.end():])
            length += match.start() - end + len(replacement)
            if length > MAX_OUTPUT_CHARACTERS:
                raise ValueError('The prepared speech exceeds its output allowance.')
            parts.extend((value[end:match.start()], replacement))
            if offset is not None and replacement != match.group():
                add(offset + match.start(), offset + match.end(), replacement, kind)
            end = match.end()
        if length + len(value) - end > MAX_OUTPUT_CHARACTERS:
            raise ValueError('The prepared speech exceeds its output allowance.')
        parts.append(value[end:])
        return ''.join(parts)

    check()
    if options.mode != 'verbatim':
        lines, offsets, position = text.splitlines(keepends=True), [], 0
        for line in lines:
            offsets.append(position)
            position += len(line)
        index = 0
        while index < len(lines):
            check()
            line, first = lines[index], index
            content = _line_content(line)
            fence = re.fullmatch(r'[ \t]{0,3}(`{3,}|~{3,})(.*)', content)
            if fence:
                marker = fence.group(1)
                index += 1
                while index < len(lines):
                    check()
                    if re.fullmatch(r'[ \t]{0,3}' + re.escape(marker[0]) + '{' + str(len(marker)) + r',}[ \t]*', _line_content(lines[index])):
                        break
                    index += 1
                closed = index < len(lines)
                if not closed and options.code != 'keep':
                    raise ValueError('An unclosed code fence must be reviewed manually before reading or skipping it.')
                last = index + 1 if closed else index
                raw = ''.join(lines[first:last])
                if options.code != 'keep':
                    replacement = _ending(raw)
                    if options.code == 'read':
                        ending = _ending(lines[first]) or '\n'
                        body = ''.join(lines[first + 1:index])
                        replacement = label('Code.', 'Код.') + ending + body + (
                            '' if not body or _ending(body) else ending) + label('End code.', 'Кінець коду.') + _ending(raw)
                    add(offsets[first], offsets[first] + len(raw), replacement, 'code')
                index = last
                continue
            is_table = False
            if '|' in line and index + 1 < len(lines) and '|' in lines[index + 1]:
                separator = _line_content(lines[index + 1]).strip().strip('|')
                is_table = len(separator.split('|')) >= 2 and all(re.fullmatch(r'[ \t]*:?-{3,}:?[ \t]*', cell)
                                                                    for cell in separator.split('|'))
            if is_table:
                index += 2
                while index < len(lines) and '|' in lines[index] and lines[index].strip():
                    check()
                    index += 1
                raw = ''.join(lines[first:index])
                if options.tables != 'keep':
                    header = _table_cells(line)
                    width = len(header)
                    separator_cells = _table_cells(lines[first + 1])
                    table_error = 'Only simple consistent pipe tables of at most 32 columns and 2,000 rows can be prepared.'
                    if (not 2 <= width <= 32 or index - first - 1 > 2000
                            or len(separator_cells) != width
                            or any(re.fullmatch(r'[ \t]*:?-{3,}:?[ \t]*', cell) is None for cell in separator_cells)):
                        raise ValueError(table_error)
                    cells = [header]
                    for row_index in range(first + 2, index):
                        check()
                        row = _table_cells(lines[row_index])
                        if len(row) != width:
                            raise ValueError(table_error)
                        cells.append(row)
                    replacement = _ending(raw)
                    if options.tables == 'read':
                        ending = _ending(line) or '\n'
                        rows = []
                        title = label('Table.', 'Таблиця.')
                        length = len(title) + len(_ending(raw))
                        for row_index, row in enumerate(cells, 1):
                            check()
                            row_label = label('Row ', 'Рядок ') + _cardinal(row_index, options.locale) + '. '
                            length += len(ending) + len(row_label)
                            columns = []
                            for column, cell in enumerate(row, 1):
                                check()
                                value = label('Column ', 'Стовпець ') + _cardinal(column, options.locale) + ': ' + plain(cell)
                                length += len(value) + (2 if columns else 0)
                                if length > MAX_OUTPUT_CHARACTERS:
                                    raise ValueError('The prepared speech exceeds its output allowance.')
                                columns.append(value)
                            rows.append(row_label + '; '.join(columns))
                        replacement = title + ending + ending.join(rows) + _ending(raw)
                    add(offsets[first], offsets[first] + len(raw), replacement, 'table')
                continue
            footnote = re.fullmatch(r'[ \t]{0,3}\[\^([A-Za-z0-9_-]{1,64})\]:[ \t]*(.*?)', content)
            if footnote:
                index += 1
                while index < len(lines) and (lines[index].startswith('    ') or lines[index].startswith('\t')):
                    check()
                    index += 1
                raw = ''.join(lines[first:index])
                if options.footnotes != 'keep':
                    replacement = _ending(raw)
                    if options.footnotes == 'read':
                        body = footnote.group(2) + _ending(line) + ''.join(
                            row[4:] if row.startswith('    ') else row[1:] for row in lines[first + 1:index])
                        replacement = label('Footnote ', 'Примітка ') + footnote.group(1) + ': ' + plain(body)
                    add(offsets[first], offsets[first] + len(raw), replacement, 'footnote')
                continue
            heading = re.fullmatch(r'[ \t]{0,3}(#{1,6})[ \t]+(.*?)', content)
            if heading:
                if options.headings != 'keep':
                    replacement = _ending(line)
                    if options.headings == 'read':
                        replacement = label('Heading level ', 'Заголовок рівня ') + _cardinal(
                            len(heading.group(1)), options.locale) + ': ' + plain(heading.group(2)) + _ending(line)
                    add(offsets[index], offsets[index] + len(line), replacement, 'heading')
            else:
                plain(line, offsets[index])
            index += 1
    check()
    if emitted_length + len(text) - emitted_end > MAX_OUTPUT_CHARACTERS:
        raise ValueError('The prepared speech exceeds its output allowance.')
    pieces, offset = [], 0
    for edit in edits:
        pieces.extend((text[offset:edit.start], edit.after))
        offset = edit.end
    pieces.append(text[offset:])
    result = ''.join(pieces)
    check()
    preview = SpeechPreview(sha256(text.encode('utf-8')).hexdigest(), sha256(result.encode('utf-8')).hexdigest(),
                            text, result, options, tuple(edits), tuple(sorted(notices)))
    validated = _validate_preview_structure(preview)
    check()
    return validated
