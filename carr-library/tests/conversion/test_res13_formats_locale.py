"""Source contracts for the conversion help dialog; no native/NVDA claim."""
from types import SimpleNamespace
import sys

from carr_library.ui import document_conversion as ui
from carr_library.extract.document_formats import format_help_translations
from carr_library.conversion.capabilities import capabilities


def test_all_actual_capability_limits_have_shared_ukrainian_captions():
    rows = capabilities()
    for row in rows:
        limitation = row["limitation"]
        assert limitation in ui._CONVERSION_FORMATS_UK, row["extension"]
        assert ui._CONVERSION_FORMATS_UK[limitation] != limitation
    en = ui.formats_text()
    uk = ui.formats_text(SimpleNamespace(ui_language="uk"))
    for row in rows:
        assert row["extension"] + ": " in en
        assert row["extension"] + ": " in uk
        assert row["limitation"] in en
        assert ui._CONVERSION_FORMATS_UK[row["limitation"]] in uk
        assert row["limitation"] not in uk


def test_capability_states_and_literal_dependency_diagnostics(monkeypatch):
    diagnostic = "python-docx==1.2.0 (installed 0.8.11)"
    limitation = "Static text only. Scripts, embedded content and remote resources are not run or loaded. Stylesheet visibility and generated content are not evaluated; text hidden only by a stylesheet may appear."
    monkeypatch.setattr(ui, "capabilities", lambda: [
        dict(extension=".docx", available=False, qualification="dependencies_missing", limitation=limitation, missing=[diagnostic, "defusedxml"]),
        dict(extension=".html", available=True, qualification="dependencies_present", limitation=limitation, missing=[]),
        dict(extension=".rtf", available=False, qualification="explicit_selection_required", limitation=limitation, missing=[]),
    ])
    en = ui.formats_text()
    uk = ui.formats_text(SimpleNamespace(ui_language="uk"))
    assert ".docx: Unavailable" in en
    assert ".docx: Недоступно" in uk
    assert ".html: Залежності засобу читання наявні" in uk
    assert ".rtf: Потрібно явно вибрати локальний засіб або модель" in uk
    assert "Required: " + diagnostic + ", defusedxml" in en
    assert "Потрібно: " + diagnostic + ", defusedxml" in uk


def test_help_uses_current_frame_language_and_preserves_numbers(monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, "carr_library.ui.desktop_app",
                        SimpleNamespace(show_text=lambda *args: calls.append(args)))
    frame = SimpleNamespace(ui_language="uk")
    ui.show_formats(frame)
    frame.ui_language = "en"
    ui.show_formats(frame)
    assert calls[0][0] is frame and calls[1][0] is frame
    assert calls[0][1] == "Формати документів для читання"
    assert calls[1][1] == "Reading document formats"
    for _, _, body in calls:
        for literal in ("64 MiB", "32 MiB", "120", "--sandbox", "Calibre", "DRM"):
            assert literal in body
    assert "10 000" in calls[0][2]
    assert "10,000" in calls[1][2]


def test_shared_translations_are_not_mutable_by_callers():
    captions = format_help_translations()
    key = "Document formats"
    expected = captions[key]
    captions[key] = "changed"
    assert format_help_translations()[key] == expected
