"""Optional, offline language identification for bounded reading utterances."""
from functools import lru_cache
from math import isfinite
from numbers import Real
import re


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
    except ImportError as exc:
        raise ValueError('Automatic language switching needs the local LangID component. '
                         'Use an explicitly selected voice to continue reading.') from exc
    except Exception as exc:
        raise ValueError('The local language identifier could not initialize. '
                         'Use an explicitly selected voice to continue reading.') from exc
    try:
        rank = LanguageIdentifier.from_modelstring(model).rank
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
    """Return an explicit additional route, or None for the default voice.

    A confidently identified, unassigned language is not an ambiguous sample.
    Stop before synthesis instead of silently reading it with another language.
    """
    language = detect_language(text)
    if language is None or language == language_base(default_locale):
        return None
    if language not in routes:
        raise ValueError(f'No automatic reading voice is selected for language {language}. '
                         'Choose a voice for it or turn off automatic language switching.')
    return language
