"""Use the desktop's selected interface language in nested Studio dialogs."""

from .progress_labels import media_handoff_caption


def dialog_language(parent):
    """Read the nearest supported interface language without changing settings."""
    seen = set()
    while parent is not None and id(parent) not in seen:
        seen.add(id(parent))
        language = getattr(parent, 'ui_language', None)
        if language in ('en', 'uk'):
            break
        getter = getattr(parent, 'GetParent', None)
        parent = getter() if callable(getter) else None
    else:
        language = 'en'
    return language


def dialog_translator(parent, translations):
    """Capture the owning frame's language without changing any saved setting."""
    language = dialog_language(parent)

    def translate(message, **values):
        caption = translations.get(message, media_handoff_caption(language, message)) if language == 'uk' else message
        return caption.format(**values) if values else caption
    return translate


def accessible_caption(label):
    """Remove a fixed native mnemonic from a translated control's spoken name."""
    if len(label) >= 5 and label[-5:-2] == ' (&' and label[-1] == ')':
        return label[:-5]
    return label.replace('&', '')
