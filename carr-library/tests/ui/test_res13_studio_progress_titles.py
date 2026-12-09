"""RES-13 literal Studio progress captions remain bilingual without mutating job keys."""
import ast
import inspect
from types import SimpleNamespace

import pytest

from carr_library.ui.audio_studio import AudioStudioDialog
from carr_library.ui.progress_labels import caption, progress_text
from carr_library.ui.studio_labels import studio_text


@pytest.mark.parametrize("key,uk", [
    ("Discovering installed local voices", "Пошук установлених локальних голосів"),
    ("Reviewing Ukrainian word stress", "Перевірка наголосів в українських словах"),
    ("Preparing local KX-47 voice processing", "Підготовка локальної обробки голосу KX-47"),
    ("Verifying saved audiobook bytes and provenance", "Перевірка байтів і походження збереженої аудіокнижки"),
    ("Loading saved audiobook receipts", "Завантаження квитанцій збережених аудіокнижок"),
    ("Rendering locally. Completed chunks can be reused after cancellation or restart.", "Локальний рендеринг. Завершені фрагменти можна повторно використати після скасування або перезапуску."),
])
def test_literal_studio_progress_caption(key, uk):
    assert studio_text("en", key) == caption("en", key) == key
    assert studio_text("uk", key) == caption("uk", key) == uk
    event = SimpleNamespace(title=key, state="running", percent=None, unit="steps",
                            completed=0, total=None, phase="", message="External {A}&",
                            total_changed_reason="", eta_seconds=None, text=key)
    assert progress_text(event, "uk").startswith(uk + ";")
    assert "External {A}&" in progress_text(event, "uk")
    assert progress_text(event, "en") == key
    assert event.title == key and event.unit == "steps"


def test_all_literal_studio_job_titles_have_both_presentations():
    tree = ast.parse(inspect.getsource(AudioStudioDialog))
    keys = [node.args[0].value for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "_run" and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "self" and node.args
            and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)]
    assert keys, "No actual literal Studio job titles found"
    missing = [key for key in keys if studio_text("uk", key) == key
               or caption("uk", key) != studio_text("uk", key)]
    assert not missing, missing
