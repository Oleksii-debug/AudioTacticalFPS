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
