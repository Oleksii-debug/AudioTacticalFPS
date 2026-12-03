"""Synthetic replays of the public CPU qualification; no model or render."""
import json
from types import SimpleNamespace

import pytest

from carr_library.assistant import llm
from carr_library.assistant.models import Scope
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.audio.models import Line


SAMPLES = (
    "A quiet morning.",
    "Тихий ранок.",
    "Їжак і ґедзь. Єдність — це сила.",
    "A  quiet evening — no rain.",
    "Narrator: literal text\n[pause 0.25]\n[clip example.wav]",
)


@pytest.fixture
def review_context(tmp_path):
    private = tmp_path / "library"
    output = tmp_path / "output"
    private.mkdir()
    output.mkdir()
    source = tmp_path / "original.txt"
    source.write_bytes(b"synthetic immutable original")

    def forbidden(*args, **kwargs):
        pytest.fail("A review-only draft must not enumerate voices or render.")

    producer = LocalProduction(private, registry=SimpleNamespace(voices=forbidden),
                               renderer=forbidden)
    service = AssistantService(SimpleNamespace(root=private), production=producer)
    scope = Scope(output_root=output, max_bytes=8 * 1024**2)
    return service, producer, scope, source, output


def proposal(text, mode):
    args = {"text": text}
    if mode is not None:
        args["input_kind"] = mode
    return json.dumps({"schema": "carr-assistant-plan/1", "summary": "Review only",
                       "steps": [{"tool": "audio.plan", "arguments": args}]},
                      ensure_ascii=False)


def unchanged(context):
    service, _, _, source, output = context
    assert service.store.identities() == ()
    assert not list(output.iterdir())
    assert source.read_bytes() == b"synthetic immutable original"


@pytest.mark.parametrize("text", SAMPLES)
@pytest.mark.parametrize("mode", ["narration", None])
def test_literal_mode_preserves_source_without_execution(review_context, text, mode):
    service, producer, scope, _, _ = review_context
    reviewed = service.review(llm.parse_local_proposal(proposal(text, mode), scope))
    plan = producer.plan(reviewed.steps[0].arguments, max_bytes=scope.max_bytes)
    assert plan.input_kind == "narration"
    assert plan.original_script == text
    events = [event for scene in plan.scenes for event in scene.events]
    assert all(isinstance(event, Line) and event.literal for event in events)
    unchanged(review_context)


@pytest.mark.parametrize("text", SAMPLES[:4])
def test_replay_invalid_text_mode_still_rejected(review_context, text):
    service, _, scope, _, _ = review_context
    with pytest.raises(ValueError):
        service.review(llm.parse_local_proposal(proposal(text, "text"), scope))
    unchanged(review_context)


def test_prompt_distinguishes_field_from_enum_and_preserves_exact_source():
    assert 'exactly one of the JSON strings "narration" or "script"' in llm.SYSTEM
    assert 'text is the field name, not a mode' in llm.SYSTEM
    assert 'repeated spaces' in llm.SYSTEM
    assert 'JSON escaping is permitted only when decoded text is identical.' in llm.SYSTEM
    assert 'The application copies the inclusive range exactly.' in llm.SYSTEM
    assert 'omit\ninput_kind when using that object' in llm.SYSTEM


@pytest.mark.parametrize("text", SAMPLES)
def test_instruction_payload_keeps_exact_codepoints(text):
    instruction = "Prepare only an editable draft: " + text
    request = llm.local_plan_request(instruction)
    payload = json.loads(request.text[len(llm.SYSTEM):])
    assert payload == {"instruction_lines": [
        [number, line] for number, line in enumerate(instruction.splitlines(keepends=True), 1)]}
    assert "".join(line for _, line in payload["instruction_lines"]) == instruction
