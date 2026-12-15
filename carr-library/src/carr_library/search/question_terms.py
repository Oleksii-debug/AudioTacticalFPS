"""Conservative lexical discovery for explicit natural-language questions.

No translation, stemming, inferred editions, or answer verification. The
caller uses this only when ordinary thematic matching returned nothing.
"""
import re
from unicodedata import normalize

QUESTION_FALLBACK_REASON = "lexical BM25 question keyword fallback (partial terms); not semantic verification"

_WORD = r"[^\W_]+(?:['’\-][^\W_]+)*"
_QUESTION = re.compile(rf"{_WORD}(?:\s+{_WORD})*\s*\?")
_OPENERS = frozenset('''what which who when where why how
    що хто коли де чому як який яка яке які якого якої якому якою скільки
    čo kto kedy kde prečo ako aký aká aké akého koľko ktorý ktorá ktoré'''.split())
# Explicit two-token interrogative openings. Recognize them only at the
# beginning; do not make their second word a global stop word or relax
# arbitrary preposition-led input. All later anchors retain their old rules.
_PREPOSITIONAL_OPENERS = frozenset(tuple(phrase.split()) for phrase in (
    'на скільки', 'на якій', 'на якому', 'на яку', 'на який',
    'у якому', 'в якому', 'у якій', 'в якій', 'з якого', 'із якого',
    'за яким', 'за якою', 'від якого', 'до якого',
    'at what', 'in what', 'in which', 'on what', 'on which',
    'for what', 'for which', 'from what', 'from which', 'by what',
    'v ktorom', 'v ktorej', 'v akom', 'na akej', 'na akom',
    'z ktorého', 'z akého', 'o koľko', 'do ktorého',
))
# Function words only. Content terms and literal numbers are never translated.
_STOP = _OPENERS | frozenset('''a an the is are was were be been being do does did
    has have had at in on of for from by to with as many much
    у в на до з із зі за від про по при та і й це був була було були є року році
    v vo z zo s so na do od o u pri pre sa je sú bol bola bolo boli roku roka'''.split())
# Unambiguous biomedical abbreviations retain their identity even when typed
# in lower or mixed case. This deliberately small literal vocabulary is not
# a synonym table, translation, language detector, or general acronym guess.
_SCIENTIFIC_ANCHORS = frozenset('dna rna mrna trna rrna hiv hpv atp gtp днк рнк атф гтф'.split())
# A lower-case single-letter label can coincide with a function word
# in this multilingual stop list (vitamin a, blood group o, factor v).
# Only recognized scientific heads trigger strict-only behavior; this is not
# language detection or a general grammar, and ambiguous phrasing stays strict.
_SCIENTIFIC_LABEL_HEADS = frozenset('''vitamin vitamins group protein gene chromosome factor subunit
    вітамін вітаміну вітамінів група групи групу білок білка ген гена хромосома
    хромосоми фактор фактора субодиниця субодиниці
    vitamín vitamínu vitamíny skupina skupiny skupinu proteín proteínu gén génu
    chromozóm chromozómu faktor faktora podjednotka podjednotky'''.split())
# Do not broaden Boolean expressions, explicit exclusions, quoted/prefixed
# queries or multi-question syntax. Ordinary keyword mode remains strict.
_EXCLUDE = frozenset('''and or nor not near without except excluding
    no none neither never nobody nothing nowhere cannot can't can’t
    не без ні або чи ані крім окрім нема немає ніколи ніхто нікого нічого
    жоден жодна жодне жодні жодного жодної жодному жодній жодним жодною жодних жодними
    nie bez alebo či ani okrem nikdy nikto nikoho nič nikde
    žiaden žiadny žiadna žiadne žiadni žiadneho žiadnej žiadnemu žiadnym žiadnou žiadnych žiadnymi'''.split())


def question_match(query, groups_for, quote):
    """Return (groups, FTS expression), or None for strict-only input.

    At least two distinct concepts must match in one source span; if a decimal number
    or digit-bearing identifier occurs, require it AND a textual concept. Explicit
    uppercase identifiers and recognized scientific abbreviations are mandatory as well. Multiple distinct numeric
    concepts are ambiguous and keep strict behavior. Bound expression size.
    """
    value = normalize('NFC', query).strip()
    if not _QUESTION.fullmatch(value):
        return None
    words = re.findall(_WORD, value)
    folded = [word.casefold() for word in words]
    # Hyphenated logical markers are explicit too (e.g. no-access, and-or).
    # Keep ordinary compounds and names eligible, but never drop a negation.
    logical_parts = [part for key in folded for part in key.split('-')]
    opener_size = (1 if folded and folded[0] in _OPENERS else
                   2 if tuple(folded[:2]) in _PREPOSITIONAL_OPENERS else 0)
    if (not opener_size or _EXCLUDE.intersection(logical_parts)
            or any(part.endswith(("n't", "n’t")) for part in logical_parts)
            or any(key.startswith('non-') for key in folded)):
        return None
    def token_identity(text):
        return re.sub(r"['’\-]", ' ', text.casefold())

    concepts = []
    seen = set()
    anchors = set()
    for index, (word, key) in enumerate(zip(words, folded)):
        if index < opener_size:
            continue
        # unicode61 treats apostrophes and hyphens as token separators.
        # Do not let two spellings of the same token sequence satisfy the
        # two-concept fallback with a single occurrence in the source.
        token_key = token_identity(word)
        # A scientific head followed by a single-letter label remains
        # ambiguous even across a hyphen or a possessive suffix. Preserve
        # the strict route, including labels inside a compound (vitamin-a,
        # blood-group-o) or immediately after a compound head. Greek and
        # Cyrillic labels are also meaningful; do not restrict to ASCII.
        label_parts = key.split('-')
        if index > opener_size:
            label_parts.insert(0, folded[index - 1].rsplit('-', 1)[-1])
        if any(head in _SCIENTIFIC_LABEL_HEADS
               and (len(label.removesuffix("'s").removesuffix("’s")) == 1
                    and label[0].isalpha())
               for head, label in zip(label_parts, label_parts[1:])):
            return None
        # A capital letter may be an identifier even when its lowercase form
        # is a function word (vitamin A, group O). Unsupported numeric forms
        # must not become optional text or disappear from the relaxed query.
        if ((len(word) == 1 and word.isupper())
                or any(c.isnumeric() and not c.isdecimal() for c in word)):
            return None
        # Explicit uppercase identifiers (DNA, ДНК, ISO-9001) cannot
        # disappear in partial-term discovery. The initial question opener
        # is never an identifier; later uppercase function words are ambiguous
        # and conservatively retained as anchors.
        # Keep a recognized identifier mandatory inside an exact hyphenated
        # or apostrophe-separated concept too (DNA-based, РНК-залежний).
        # Do not expand it into synonyms or discard the compound qualifier.
        scientific = _SCIENTIFIC_ANCHORS.intersection(token_key.split())
        if index and len(word) >= 2 and (word.isupper() or scientific):
            anchors.add(token_key)
        if (key in _STOP and token_key not in anchors) or token_key in seen:
            continue
        seen.add(token_key)
        # A compound made of digits/punctuation is not a disposable term.
        if any(c.isdecimal() for c in word) and not word.isdecimal() and not any(c.isalpha() for c in word):
            return None
        # A non-function single letter may identify a chromosome, protein or
        # variable. Do not silently drop it to admit an unrelated result.
        if not word.isdecimal() and (len(word) < 2 or not any(c.isalpha() for c in word)):
            return None
        concepts.append(word)
    if not 2 <= len(concepts) <= 12:
        return None
    groups = groups_for(' '.join(concepts))
    if len(groups) < 2:
        return None
    numbers = [g for g in groups if any(c.isdecimal() for v in g for c in v)]
    words = [g for g in groups if g not in numbers]
    if len(numbers) > 1 or not words:
        return None
    expr = lambda g: '(' + ' OR '.join(map(quote, g)) + ')'
    anchored = {g for g in groups if anchors.intersection(map(token_identity, g))}
    resolved = {token_identity(v) for g in anchored for v in g}
    if not anchors <= resolved:
        return None
    required = [g for g in groups if g in anchored or g in numbers]
    terms = [expr(g) for g in groups if g not in required]
    if len(required) >= 2:
        match = ' AND '.join(map(expr, required))
    elif required:
        if not terms:
            return None
        match = expr(required[0]) + ' AND (' + ' OR '.join(terms) + ')'
    else:
        if len(terms) < 2:
            return None
        match = ' OR '.join('(' + a + ' AND ' + b + ')' for i, a in enumerate(terms) for b in terms[i+1:])
    return groups, match
