"""Offline native PDF renderer acknowledgments, not license clearance."""

CAPTION = 'PDF renderer credits'
CAPTION_UK = 'Авторство компонентів PDF'
_CREDITS = (
    'This software is based in part on the work of the FreeType Team.\n'
    'This software is based in part on the work of the Independent JPEG Group.'
)


def pdfium_credits(language):
    """Return the title and readable text without accessing network or storage."""
    if language == 'uk':
        return CAPTION_UK, (
            'PDFium використовує код FreeType та Independent JPEG Group (IJG).\n'
            'Програма частково базується на їхній роботі.\n\n'
            + _CREDITS + '\n\n'
            'Зберігайте повні оригінальні ліцензійні тексти з пакета pypdfium2. '
            'Ці повідомлення не є підтвердженням права розповсюджувати весь комплект.'
        )
    return CAPTION, (
        'PDFium uses code from FreeType and the Independent JPEG Group (IJG).\n\n'
        + _CREDITS + '\n\n'
        'Retain the complete original license notices supplied with pypdfium2. '
        'These acknowledgments do not establish redistribution clearance for the entire package.'
    )


def show_pdfium_credits(frame, show_text):
    """Reuse the accessible native read-only dialog and current interface language."""
    return show_text(frame, *pdfium_credits(getattr(frame, 'ui_language', 'en')))
