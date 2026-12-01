"""Use the desktop's selected interface language in nested Studio dialogs."""


def dialog_translator(parent, translations):
    """Capture the owning frame's language without changing any saved setting."""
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

    def translate(message, **values):
        caption = translations.get(message, message) if language == 'uk' else message
        return caption.format(**values) if values else caption
    return translate


def accessible_caption(label):
    """Strip mnemonic syntax but retain literal ampersands escaped as ``&&``."""
    # Our Ukrainian labels keep the original Latin shortcut as a final suffix.
    if (len(label) >= 5 and label[-5:-2] == ' (&' and label[-1] == ')'
            and label[-2].isalnum()):
        label = label[:-5]
    result = []
    index = 0
    while index < len(label):
        character = label[index]
        if character == '&' and index + 1 < len(label):
            index += 1
            # A double ampersand is literal; a single one marks the next
            # character, which is still part of the readable label.
            result.append(label[index])
        else:
            result.append(character)
        index += 1
    return ''.join(result)
