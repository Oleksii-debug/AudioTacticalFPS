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
