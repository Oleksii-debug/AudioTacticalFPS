"""Optional, offline language identification for bounded reading utterances."""
from functools import lru_cache
from math import isfinite
from numbers import Real
import re
import unicodedata


# Same upper bound as the live reader source. LangID is not a document importer.
MAX_TEXT_CHARACTERS = 2_000_000
_INVALID_RANKING = ('The local language identifier returned an invalid ranking. '
                    'Use an explicitly selected voice to continue reading.')


def language_base(locale):
    return locale.lower().replace('_', '-').split('-', 1)[0]


@lru_cache(maxsize=1)
def _ranker():
    try:
        from langid.langid import LanguageIdentifier, model
    except ModuleNotFoundError as exc:
        # Only an absent legacy package permits selecting the reviewed FULL
        # runtime. Never mask a broken installed classifier or its dependency.
        if exc.name == 'langid':
            try:
                from ..extract import language_detection
                rank = language_detection.reader_raw_ranker()
            except Exception as fallback_exc:
                from importlib.metadata import PackageNotFoundError
                if isinstance(fallback_exc.__cause__, PackageNotFoundError):
                    raise ValueError('Automatic language switching needs the local LangID component. '
                                     'Use an explicitly selected voice to continue reading.') from fallback_exc
                raise ValueError('The local language identifier could not initialize. '
                                 'Use an explicitly selected voice to continue reading.') from fallback_exc
        elif exc.name is None:
            raise ValueError('Automatic language switching needs the local LangID component. '
                             'Use an explicitly selected voice to continue reading.') from exc
        else:
            raise ValueError('The local language identifier could not initialize. '
                             'Use an explicitly selected voice to continue reading.') from exc
    except ImportError as exc:
        raise ValueError('The local language identifier could not initialize. '
                         'Use an explicitly selected voice to continue reading.') from exc
    except Exception as exc:
        raise ValueError('The local language identifier could not initialize. '
                         'Use an explicitly selected voice to continue reading.') from exc
    else:
        try:
            rank = LanguageIdentifier.from_modelstring(model).rank
        except Exception as exc:
            raise ValueError('The local language identifier could not initialize. '
                             'Use an explicitly selected voice to continue reading.') from exc
    try:
        if not callable(rank):
            raise TypeError('Invalid local language identifier rank method.')
    except Exception as exc:
        raise ValueError('The local language identifier could not initialize. '
                         'Use an explicitly selected voice to continue reading.') from exc
    def rank_with_recovery(text):
        try:
            return rank(text)
        except Exception:
            # A constructed classifier can also fail during execution. Do not
            # retain a poisoned instance across subsequent reading requests.
            # The caller still reports the original error without auto-retry.
            _ranker.cache_clear()
            raise

    return rank_with_recovery


# Keep eviction independent of the classifier-call test seam.
_clear_ranker_cache = _ranker.cache_clear

def _rank_entry(entry):
    if not isinstance(entry, (tuple, list)) or len(entry) != 2:
        raise ValueError(_INVALID_RANKING)
    code, score = entry
    # LangID returns lowercase ISO 639 codes and real-valued log scores,
    # including NumPy floating scalars. A boolean is not a score.
    if (not isinstance(code, str) or re.fullmatch('[a-z]{2,3}', code) is None
            or isinstance(score, bool) or not isinstance(score, Real)):
        raise ValueError(_INVALID_RANKING)
    try:
        score = float(score)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(_INVALID_RANKING) from exc
    if not isfinite(score):
        raise ValueError(_INVALID_RANKING)
    return code, score


def detect_language(text):
    """Return a language for a clear sample; ambiguity alone permits fallback."""
    if (not isinstance(text, str) or len(text) > MAX_TEXT_CHARACTERS
            or '\x00' in text or re.search('[\ud800-\udfff]', text)):
        raise ValueError('Automatic language switching requires valid bounded Unicode reading text.')
    if sum(char.isalpha() for char in text) < 20:
        return None
    rank = _ranker()  # Preserve the specific missing-component message.
    try:
        ranked = rank(text)
    except Exception as exc:
        raise ValueError('The local language identifier could not analyze the reading text. '
                         'Use an explicitly selected voice to continue reading.') from exc
    try:
        return _validated_language(ranked)
    except ValueError:
        # Invalid protocol data is also a failed classifier instance, not
        # ambiguity. Retry only on a later explicit reading request.
        _clear_ranker_cache()
        raise


def _validated_language(ranked):
    # The unfiltered local classifier always has multiple candidate languages.
    # A missing/invalid ranking is a component failure, not linguistic ambiguity.
    # There are only 26**2 + 26**3 distinct admitted language codes.
    if not isinstance(ranked, (list, tuple)) or not 2 <= len(ranked) <= 26**2 + 26**3:
        raise ValueError(_INVALID_RANKING)
    language, best = _rank_entry(ranked[0])
    second_language, runner_up = _rank_entry(ranked[1])
    margin = best - runner_up
    if language == second_language or not isfinite(margin) or margin < 0:
        raise ValueError(_INVALID_RANKING)
    # A malformed tail can hide a better candidate or repeat a language.
    # Validate the full ordered ranking before selecting any voice.
    seen, previous = {language, second_language}, runner_up
    for entry in ranked[2:]:
        code, score = _rank_entry(entry)
        if code in seen or score > previous:
            raise ValueError(_INVALID_RANKING)
        seen.add(code)
        previous = score
    # The upstream classifier reports log scores, not calibrated probabilities.
    return language if margin >= 10 else None


def resolve_language(text, default_locale, routes):
    """Return an explicit additional route, or None for the default voice."""
    return resolve_detected_language(detect_language(text), default_locale, routes)


def resolve_detected_language(language, default_locale, routes):
    """Resolve a validated detection; a confident unassigned language must stop."""
    if language is None or language == language_base(default_locale):
        return None
    if language not in routes:
        raise ValueError(f'No automatic reading voice is selected for language {language}. '
                         'Choose a voice for it or turn off automatic language switching.')
    return language

def mixed_language_prefix(text):
    """Return (exclusive source offset, language) for a clear EN/UK clause prefix.

    Only explicit clause separators (colon, semicolon, spaced en/em dash) are
    considered. Script alone cannot establish language. All script groups must
    independently pass the existing offline classifier's confidence threshold.
    Ambiguous clauses retain the ordinary whole-utterance routing policy.
    The live-reader 1200-character and eight-group bounds limit model work.
    """
    if not isinstance(text, str) or not 1 <= len(text) <= 1200:
        return None
    cuts = [match.end() for match in re.finditer(r'(?:[;:]|(?<=\s)[–—])(?=\s)', text)]
    if not cuts:
        return None
    groups = []
    start = 0
    for end in (*cuts, len(text)):
        # U+02BC is a normal Ukrainian apostrophe, despite Unicode's Lm
        # category. Treat it like ASCII/right-curly apostrophes for script
        # geometry only; never strip it from the original classifier input.
        letters = [char for char in text[start:end]
                   if char.isalpha() and char != '\u02bc']
        scripts = set()
        for char in letters:
            name = unicodedata.name(char, '')
            if name.startswith('LATIN '):
                scripts.add('en')
            elif name.startswith('CYRILLIC '):
                scripts.add('uk')
            else:
                return None
        if len(scripts) != 1:
            return None
        code = scripts.pop()
        if groups and groups[-1][2] == code:
            groups[-1] = (groups[-1][0], end, code, groups[-1][3] + len(letters))
        else:
            groups.append((start, end, code, len(letters)))
        if len(groups) > 8:
            return None
        start = end
    if len(groups) < 2 or any(count < 20 for _, _, _, count in groups):
        return None
    for start, end, code, _ in groups:
        if detect_language(text[start:end].strip()) != code:
            return None
    return groups[0][1], groups[0][2]

