"""Stop must preserve a complete retained prefix before terminal settlement."""
from copy import deepcopy
from threading import Event

import pytest

from carr_library.assistant.translation import translation_approval
from carr_library.assistant import translation
from carr_library.assistant.translation_structure import capture_text
from tests.assistant.test_translation import ready, text_calls


@pytest.mark.parametrize("structured", [False, True])
@pytest.mark.parametrize("stop_at", ["entry", "last_receipt"])
def test_stop_before_terminal_settlement_keeps_retained_receipts_paused(
        ready, structured, stop_at, monkeypatch):
    service, profile, _, transport = ready
    source = "# Heading\n\nRetained translated paragraph.\n"
    document = capture_text(source, markdown=True) if structured else None
    approval = translation_approval(profile, source, "en", "uk", 2_000_000,
                                    structure=document)
    identity = service.submit(profile, source, "en", "uk", approval=approval,
                              structure=document)
    assert service.resume(identity)["status"] == "complete"
    job = service.jobs.load(identity)
    # A previous execution retained its last accepted receipt, then stopped
    # before the terminal status was durably acknowledged.
    job["status"] = "paused"
    service.jobs.save(job)
    retained = deepcopy(job["receipts"])
    calls = deepcopy(text_calls(transport))
    stop = Event()
    if stop_at == "entry":
        stop.set()
    else:
        increment = translation.output_increment

        def request_stop_after_final_increment(parts, receipts, index, result, boundaries):
            size = increment(parts, receipts, index, result, boundaries)
            if index == len(receipts) - 1:
                stop.set()
            return size

        monkeypatch.setattr(translation, "output_increment", request_stop_after_final_increment)

    result = service.resume(identity, cancelled=stop.is_set)

    assert stop.is_set()
    assert result["status"] == "paused"
    current = service.jobs.load(identity)
    assert current["status"] == "paused"
    assert current["receipts"] == retained
    assert current["pending"] is None
    assert text_calls(transport) == calls
