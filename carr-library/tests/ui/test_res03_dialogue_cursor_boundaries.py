"""Dialogue selection uses the same physical line boundaries as the parser."""
from itertools import product
from types import SimpleNamespace

import pytest

from carr_library.ui import dialogue_take


@pytest.mark.parametrize(
    "sep,tail,header",
    list(product(("\n", "\r", "\r\n", "\x85", "\u2028", "\u2029"), ("", "\t"), ("", "# Chapter"))),
)
def test_current_line_physical_boundaries(monkeypatch, sep, tail, header):
    lines = ([header] if header else []) + ["Guide: Питання?", "Guest: Відповідь." + tail]
    plain = sep.join(lines)
    script = plain + sep
    guest = plain.index("Guest:")

    def current(value, start, end):
        controller = SimpleNamespace(
            input_kind="script",
            draft=SimpleNamespace(assert_source=lambda: None),
            script=value,
            voice="sapi5:default",
            language="uk",
        )
        studio = SimpleNamespace(_capture=lambda: None, controller=controller, script=object())
        monkeypatch.setattr(dialogue_take, "selected_source_offsets", lambda control, source: (start, end))
        return dialogue_take._current_line(studio)

    with pytest.raises(ValueError, match="Place the cursor"):
        current(script, len(script), len(script))

    for value, start, end in (
        (plain, len(plain), len(plain)),
        (script, len(plain), len(plain)),
        (script, guest, guest),
        (script, guest + 7, guest + 12),
    ):
        result = current(value, start, end)
        assert result[2] == len(lines)
        assert result[3].role == "Guest"
        assert result[3].text == "Відповідь."

    with pytest.raises(ValueError, match="Select only one spoken line"):
        current(script, plain.index("Guide:"), guest + 10)
