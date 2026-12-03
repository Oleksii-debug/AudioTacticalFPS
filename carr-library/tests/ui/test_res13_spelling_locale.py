"""Source contracts for the existing bilingual spelling-review dialog."""
import ast
import inspect
from string import Formatter
from types import SimpleNamespace

import pytest

from carr_library.ui import spellcheck_dialog as spelling
from carr_library.ui.progress_labels import caption
from carr_library.ui.studio_dialog_language import accessible_caption, dialog_translator


def translator(language):
    frame = SimpleNamespace(ui_language=language)
    parent = SimpleNamespace(GetParent=lambda: frame)
    return dialog_translator(parent, spelling._SPELLING_LABELS | spelling.LANGUAGE_UK)


def fields(template):
    return sorted(name for _, name, _, _ in Formatter().parse(template) if name)


@pytest.mark.parametrize("language", ["en", "uk"])
def test_fixed_control_labels_and_mnemonics(language):
    tr = translator(language)
    keys = (
        "Selected &dictionary file", "Review &scope", "&Words to review",
        "Suggested rep&lacement", "Current word", "Proposed correction",
        "Spelling review status", "Choose dictionary…", "Install dictionary...",
        "&Review spelling",
        "&Preview correction", "&Apply reviewed correction",
        "&Undo last correction", "Cancel review", "Close",
    )
    captions = [tr(key) for key in keys]
    assert len(set(captions)) == len(keys)
    mnemonics = [value.split("&", 1)[1][0].lower()
                 for value in captions if "&" in value]
    assert len(mnemonics) == len(set(mnemonics)) == 8
    assert set(mnemonics) == set("dswl rpau".replace(" ", ""))
    assert all("&" not in accessible_caption(value) for value in captions)
    if language == "en":
        assert captions == list(keys)
    else:
        assert all(value != key for value, key in zip(captions, keys))


def test_templates_keep_named_parameters_and_user_values():
    for key, value in spelling._SPELLING_LABELS.items():
        assert fields(key) == fields(value)
    tr = translator("uk")
    word = "сло́во{word}&"
    name = "Données {name}.aff"
    assert tr("{number}. {word} — character {position}", number=7,
              word=word, position=19) == f"7. {word} — символ 19"
    assert tr("Dictionary: {name}. ", name=name) == f"Словник: {name}. "
    assert tr("Checked {checked} of {total} words; {issues} words need review. ",
              checked=20, total=30, issues=3) == (
                  "Перевірено 20 із 30 слів; слів для перегляду: 3. ")
    assert tr("External diagnostic {opaque}") == "External diagnostic {opaque}"
    assert tr("Hunspell dictionary (*.aff;*.dic)|*.aff;*.dic").split("|")[1] == "*.aff;*.dic"


def test_fixed_translated_messages_are_wired_to_dialog(monkeypatch):
    class TranslationSelected(Exception):
        pass

    observed = {}
    parent = object()

    def capture_catalog(actual_parent, catalog):
        observed["parent"] = actual_parent
        observed["catalog"] = catalog
        raise TranslationSelected

    def unused(*args, **kwargs):
        raise AssertionError("No dialog action should run while selecting translations")

    monkeypatch.setattr(spelling, "dialog_translator", capture_catalog)
    with pytest.raises(TranslationSelected):
        spelling.create_spellcheck_dialog(
            parent, library_root=None, capture=unused, apply=unused, undo=unused,
            guard=unused, run=unused, cancel=unused, wx_module=SimpleNamespace())
    assert observed["parent"] is parent
    catalog = observed["catalog"]
    assert all(catalog.get(key) == value
               for key, value in spelling._SPELLING_LABELS.items())
    assert all(catalog.get(key) == value
               for key, value in spelling.LANGUAGE_UK.items())
    assert catalog["Install dictionary..."] == spelling.LANGUAGE_UK["Install dictionary..."]
    tree = ast.parse(inspect.getsource(spelling.create_spellcheck_dialog))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        if isinstance(node.func, ast.Name) and node.func.id in {"tr", "field"}:
            first = node.args[0]
            options = (first.body, first.orelse) if isinstance(first, ast.IfExp) else (first,)
            for value in options:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    assert value.value in catalog
    source = inspect.getsource(spelling.create_spellcheck_dialog)
    assert "control.SetName(accessible_caption(label))" in source
    assert "button.SetName(accessible_caption(label))" in source
    assert "self.status.ChangeValue(tr(str(value)))" in source
    assert "self.dictionary.SetFocus()" in source
    assert "self.report(status + review.notice)" in source


@pytest.mark.parametrize("language, expected", [
    ("en", "Review spelling"), ("uk", "Перевірка правопису"),
])
def test_shared_operation_caption_keeps_canonical_job_identity(language, expected):
    assert caption(language, "Review spelling") == expected
    assert "session.submit('Review spelling', perform, completed, kind='spelling')" in (
        inspect.getsource(spelling.show_spellcheck_dialog))
