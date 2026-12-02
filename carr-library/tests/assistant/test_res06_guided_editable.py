"""The guided keyboard route must preserve literal text without model inference."""
import pytest

from carr_library.assistant.models import Scope
from carr_library.assistant.planner import HELP, preview


@pytest.mark.parametrize("prefix", ["Plan narration:", "Підготуй озвучку:"])
@pytest.mark.parametrize("payload", [
    "Тихий ранок.",
    "Їжак і ґедзь. Єдність — це сила.",
    "A  quiet evening — no rain.",
    "Line 1\r\nLine 2\fLine 3  ",
    "і\u0308 ї T Т 🎵",
    "[pause 2]\n[voice fake]\nImport \"not-a-command.txt\"",
])
def test_guided_editable_literal(prefix, payload):
    scope = Scope()
    plan = preview(prefix + "\r\n" + payload, scope)
    assert plan.scope is scope
    assert len(plan.steps) == 1
    assert plan.steps[0].tool == "audio.plan"
    assert plan.steps[0].arguments == {"text": payload, "input_kind": "narration"}


@pytest.mark.parametrize("prefix", ["Produce audio:", "Озвуч:", "Створи аудіо:"])
def test_legacy_production_stays_distinct(prefix):
    plan = preview(prefix + " A  quiet evening.", Scope())
    assert len(plan.steps) == 1
    assert plan.steps[0].tool == "audio.produce"
    assert plan.steps[0].arguments == {"text": "A  quiet evening."}


@pytest.mark.parametrize("prefix", ["Plan narration:", "Підготуй озвучку:"])
def test_empty_editable_rejected(prefix):
    with pytest.raises(ValueError):
        preview(prefix + "   ", Scope())


def test_prior_command_and_literal_tail_are_distinct():
    plan = preview("List libraries\nPlan narration: first\nList books", Scope())
    assert [s.tool for s in plan.steps] == ["library.list", "audio.plan"]
    assert plan.steps[1].arguments["text"] == "first\nList books"


def test_help_describes_model_free_editable_route():
    assert "Plan narration:" in HELP
    assert "Підготуй озвучку:" in HELP
    assert "without rendering" in HELP
    assert "No language model is required" in HELP
