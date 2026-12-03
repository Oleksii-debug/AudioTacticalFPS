"""Versioned bibliographic metadata carried through generic reference formats.

Only edition and volume belong to this envelope. It never contains research
notes, source identities, quotations or publication-type assertions. Returned
values remain unverified candidates; callers retain their normal field checks.
"""
from html import unescape
import json
import unicodedata

PREFIX = "CARR-Metadata-v1: "
MAX_NOTE_CHARS = 16384
MAX_VALUE_CHARS = 4000
_FIELDS = frozenset(("edition", "volume"))


def _export_value(value):
    if (type(value) is not str or len(value) > MAX_VALUE_CHARS
            or "\x00" in value):
        raise ValueError("Invalid bibliographic metadata value.")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError as error:
        raise ValueError("Invalid bibliographic metadata Unicode.") from error
    return value


def encode_metadata(edition=None, volume=None):
    """Return one exact, single-line envelope, or None when both facts are absent.

    JSON escaping retains catalog text, including line breaks. Preview admission
    separately rejects control characters, as it does for explicit fields.
    """
    fields = {key: _export_value(value) for key, value in
              (("edition", edition), ("volume", volume)) if value is not None}
    if not fields:
        return None
    encoded = json.dumps(fields, ensure_ascii=False, separators=(",", ":"))
    # Keep the carrier on one physical RIS line and make literal HTML text
    # unambiguous. These escapes change representation, never metadata values.
    encoded = "".join(
        json.dumps(char, ensure_ascii=True)[1:-1]
        if unicodedata.category(char).startswith("C") or char in "\u2028\u2029"
        else {"<": r"\u003c", ">": r"\u003e", "&": r"\u0026"}.get(char, char)
        for char in encoded)
    result = PREFIX + encoded
    if len(result) > MAX_NOTE_CHARS:
        raise ValueError("Bibliographic metadata envelope is too long.")
    return result


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate bibliographic metadata field.")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Invalid bibliographic metadata JSON constant.")


def _check_shape(raw):
    """Bound JSON nesting before parsing; the profile is one flat text object."""
    quoted = escaped = False
    depth = 0
    for char in raw:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "[":
            raise ValueError("Bibliographic metadata cannot contain arrays.")
        elif char == "{":
            depth += 1
            if depth > 1:
                raise ValueError("Bibliographic metadata cannot contain nested objects.")
        elif char == "}":
            depth -= 1


def decode_metadata(note, *, allow_html=False):
    """Read only our whole envelope; ordinary notes return an empty dictionary.

    With allow_html=True, accept Zotero's one plain paragraph and its exact
    line-break tags. Attributes, nested markup, links and arbitrary HTML are
    never interpreted. HTML entities are decoded once, after checking markup.
    Recognized malformed envelopes fail the whole preview.
    """
    if type(note) is not str or len(note) > MAX_NOTE_CHARS:
        raise ValueError("Invalid bibliographic metadata note.")
    raw = note.strip()
    if allow_html and raw.startswith("<p>") and raw.endswith("</p>"):
        body = raw[3:-4]
        for tag in ("<br/>", "<br />", "<br>"):
            body = body.replace(tag, "\n")
        if "<" in body or ">" in body:
            if PREFIX in body:
                raise ValueError("Unsupported bibliographic metadata note markup.")
            return {}
        raw = unescape(body).strip()
    if not raw.startswith(PREFIX):
        return {}
    raw = raw[len(PREFIX):]
    _check_shape(raw)
    try:
        fields = json.loads(raw, object_pairs_hook=_unique_object,
                            parse_constant=_reject_constant)
    except (RecursionError, UnicodeError) as error:
        raise ValueError("Invalid bibliographic metadata JSON.") from error
    if type(fields) is not dict or not fields or set(fields) - _FIELDS:
        raise ValueError("Unsupported bibliographic metadata fields.")
    for value in fields.values():
        _export_value(value)
        if any(ord(char) < 32 or 127 <= ord(char) <= 159
               or char in "\u2028\u2029" for char in value):
            raise ValueError("Bibliographic metadata contains unsupported controls.")
    return fields
