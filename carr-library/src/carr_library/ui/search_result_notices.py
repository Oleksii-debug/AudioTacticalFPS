"""Presentation only: source integrity is not factual entailment."""

def factual_support_notice(language='en'):
    if language == 'uk':
        return ('Підтвердження твердження: не оцінювалося. Збіг пошуку або перевірена '
                'цитата не доводять, що джерело відповідає на запит чи його твердження правильні.')
    return ('Factual support: not assessed. A search match or verified quotation '
            'does not establish that the source answers the query or that its claims are correct.')


def source_verification_notice(verified, language='en'):
    if language == 'uk':
        if verified is True:
            return 'Текст джерела перевірено. Дії з цитатою повторно перевіряють оригінал.'
        if verified is False:
            return ('НЕПЕРЕВІРЕНЕ ВИЛУЧЕННЯ — потрібна незалежна перевірка. '
                    'Копіювання і збереження перевіреної цитати недоступні.')
        return 'Статус перевірки джерела не надано.'
    if verified is True:
        return 'Verified source text. Quote and citation actions recheck the original.'
    if verified is False:
        return ('UNVERIFIED EXTRACTION — independent review required. '
                'Verified quotation copying and saving are unavailable.')
    return 'Source verification status not supplied.'


def edition_display(value, language='en'):
    """Keep actual metadata verbatim; visibly label missing or blank editions."""
    if isinstance(value, str) and value.strip():
        return value
    return 'Невідоме видання' if language == 'uk' else 'Unknown edition'


_RETRIEVAL_UK = {
    'literal source match': 'Дослівний збіг із джерелом',
    'lexical BM25 with controlled variants; not semantic verification':
        'Лексичний BM25 із визначеними варіантами написання; семантичну відповідність не перевірено.',
    'hybrid RRF rank; not semantic verification':
        'Спільне ранжування лексичного й семантичного пошуку RRF; семантичну відповідність не перевірено.',
    'Local multilingual MiniLM and BM25 (RRF); quotation verification is separate.':
        'Локальна багатомовна MiniLM і BM25 (RRF); перевірка цитати виконується окремо.',
    'Semantic model unavailable; using lexical thematic search.':
        'Семантична модель недоступна; використано лексичний тематичний пошук.',
    'Local model unavailable; this page uses keyword ranking.':
        'Локальна модель недоступна; на цій сторінці використано ранжування за ключовими словами.',
    'The local model window budget was reached; this page uses keyword ranking.':
        'Досягнуто ліміту вікна локальної моделі; на цій сторінці використано ранжування за ключовими словами.',
    'More than 500 active source pages.': 'Понад 500 активних сторінок джерела.',
    'query exceeds model token budget; lexical fallback required':
        'Запит перевищує ліміт токенів моделі; потрібен лексичний пошук.',
    'source exceeds semantic window character budget':
        'Джерело перевищує ліміт символів семантичного вікна.',
    'source cannot fit semantic window budget':
        'Джерело не вміщується в ліміт семантичних вікон.',
    'scope exceeds semantic window budget':
        'Обсяг вибраних джерел перевищує ліміт семантичних вікон.',
    'expanded scope exceeds hybrid budget':
        'Розгорнутий обсяг джерел перевищує ліміт спільного пошуку.',
}

_RETRIEVAL_PREFIXES_UK = {
    'Semantic model unavailable; using lexical thematic search. ':
        'Семантична модель недоступна; використано лексичний тематичний пошук. ',
    'Semantic window limit reached; using lexical thematic search. ':
        'Досягнуто ліміту вікна моделі; використано лексичний тематичний пошук. ',
    'Local model unavailable; this page uses keyword ranking. ':
        'Локальна модель недоступна; на цій сторінці використано ранжування за ключовими словами. ',
    'The local model window budget was reached; this page uses keyword ranking. ':
        'Досягнуто ліміту вікна локальної моделі; на цій сторінці використано ранжування за ключовими словами. ',
}


def retrieval_reason_notice(reason, language='en'):
    """Translate known retrieval messages, never source text or query terms.

    Advanced-query evidence and unrecognized reasons remain verbatim. Prefixes
    are composed only around an entirely recognized reason, so a source value
    that merely contains a familiar phrase is never rewritten.
    """
    from ..search.question_terms import QUESTION_FALLBACK_REASON
    if language != 'uk' or not isinstance(reason, str):
        return reason
    messages = dict(_RETRIEVAL_UK)
    messages[QUESTION_FALLBACK_REASON] = (
        'Лексичний BM25: частковий збіг ключових слів запитання; '
        'семантичну відповідність не перевірено.')
    if reason in messages:
        return messages[reason]
    for prefix, translated in _RETRIEVAL_PREFIXES_UK.items():
        if reason.startswith(prefix) and reason[len(prefix):] in messages:
            return translated + messages[reason[len(prefix):]]
    return reason
