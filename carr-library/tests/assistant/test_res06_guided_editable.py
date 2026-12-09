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


@pytest.mark.parametrize("command, source", [
    ("Plan narration:", "A  quiet evening — no rain."),
    ("Підготуй озвучку:", "Їжак і ґедзь. Єдність — це сила."),
])
def test_guided_preview_refusal_then_explicit_studio_handoff(tmp_path, monkeypatch, command, source):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.ui.audio_studio import StudioController

    def forbidden(*args, **kwargs):
        pytest.fail("An editable plan may not initialize speech or render.")

    monkeypatch.setattr(LocalProduction, "_registry", forbidden)
    monkeypatch.setattr(StudioController, "_registry", forbidden)
    monkeypatch.setattr(StudioController, "render", forbidden)
    app = LibraryApp(tmp_path / "library")
    output = tmp_path / "output"
    output.mkdir()
    original = tmp_path / "source.txt"
    original.write_text(source, encoding="utf-8")
    initial_bytes = original.read_bytes()
    service = AssistantService(app, production=LocalProduction(app.root))
    scope = Scope(output_root=output, max_bytes=256 * 1024**2)
    # A rejected preview is not a job; a second review is explicit.
    rejected = service.preview(command + " Not approved.", scope)
    assert rejected.steps[0].tool == "audio.plan"
    assert service.store.identities() == () and not list(output.iterdir())
    accepted = service.preview(command + " " + source, scope)
    assert accepted.steps[0].arguments["text"] == source
    assert service.store.identities() == () and not list(output.iterdir())
    job = service.submit(accepted)
    result = service.run(job)
    assert result.status == "complete", result.message
    row = current_studio_result(service, studio_results(service.get(job)), 0)
    assert row["rendered"] is False
    plan = ProductionPlan.from_dict(row["production_plan"])
    studio = StudioController.from_production_plan(
        app.root, plan, studio_defaults=row.get("studio_defaults"))
    assert studio.plan() == plan
    assert studio.script == source
    assert studio.edit_script(source + " Edited.")
    saved = studio.save(tmp_path / "studio.json")
    reopened = StudioController(private_root=app.root).open(saved)
    assert reopened.plan() == studio.plan() and reopened.result is None
    assert original.read_bytes() == initial_bytes and not list(output.iterdir())
