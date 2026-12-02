"""Optional, offline language identification for bounded reading utterances."""
from functools import lru_cache
from math import isfinite


def language_base(locale):
    return locale.lower().replace('_', '-').split('-', 1)[0]


@lru_cache(maxsize=1)
def _ranker():
    try:
        from langid.langid import LanguageIdentifier, model
    except ImportError as exc:
        raise ValueError('Automatic language switching needs the local LangID component. '
                         'Use an explicitly selected voice to continue reading.') from exc
    return LanguageIdentifier.from_modelstring(model).rank


def detect_language(text):
    """Return a language for clear samples, or leave routing to the default voice."""
    if sum(char.isalpha() for char in text) < 20:
        return None
    ranked = _ranker()(text)
    if len(ranked) < 2:
        return None
    (language, best), (_, runner_up) = ranked[:2]
    margin = best - runner_up
    # The upstream classifier reports log scores, not calibrated probabilities.
    return language if isfinite(margin) and margin >= 10 else None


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
