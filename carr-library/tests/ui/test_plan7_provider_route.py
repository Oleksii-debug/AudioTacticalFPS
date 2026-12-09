"""Real loopback protocol and restored-permission admission for the native probe.

These tests never claim Windows controls or NVDA. Those require the owned
Windows journey and its actual speech/PCM receipts.
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import socket
import threading
from types import SimpleNamespace

import pytest

from carr_library.providers import (BudgetLedger, JobApproval, ProviderError,
                                    ProviderGateway, ProviderProfile, ProviderRequest)


_SPEC = importlib.util.spec_from_file_location("plan7_provider_probe", Path(__file__).with_name(
    "native_plan7_provider_route.py"))
probe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe)


def test_actual_loopback_cancel_preserves_uncertain_operation_and_reviewed_retry(tmp_path):
    with probe.ControlledLocalService() as service:
        profile = ProviderProfile("native-local", probe.PROFILE_NAME, "openai-compatible",
                                  service.endpoint, probe.MODEL, ("llm",), local=True)
        request = ProviderRequest("llm", probe.TASK)
        approval = JobApproval("first-review", profile.fingerprint,
                               (request.fingerprint(profile),), allow_loopback=True)
        ledger = BudgetLedger(tmp_path / "ledger.sqlite")
        gateway = ProviderGateway(ledger)
        cancel = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            run = pool.submit(gateway.perform, profile, request, approval=approval,
                              operation_id="first-call", estimated_micros=0, cancelled=cancel.is_set)
            assert service.received_first.wait(4)
            cancel.set()
            with pytest.raises(ProviderError, match="uncertain charge status"):
                run.result(timeout=4)
        service.release_first.set()
        assert len(service.requests) == 1
        assert ledger.report("first-review")[0]["state"] == "uncertain"
        with pytest.raises(ProviderError, match="already recorded"):
            gateway.perform(profile, request, approval=approval,
                            operation_id="first-call", estimated_micros=0)
        second = JobApproval("second-review", profile.fingerprint,
                             (request.fingerprint(profile),), allow_loopback=True)
        raw = gateway.perform(profile, request, approval=second,
                              operation_id="second-call", estimated_micros=0)
        assert json.loads(raw)["choices"][0]["message"]["content"] == probe.RESULT
        assert json.loads(raw)["choices"][0]["finish_reason"] == "stop"
        assert len(service.requests) == 2 and not service.errors
        assert ledger.report("first-review")[0]["state"] == "uncertain"
        assert ledger.report("second-review")[0]["state"] == "complete"
    with pytest.raises(OSError):
        socket.create_connection(service.server.server_address, timeout=1)


def test_actual_loopback_declines_missing_approval_before_any_transmission(tmp_path):
    from carr_library.ui.api_connections import ConnectionsController
    with probe.ControlledLocalService() as service:
        profile = ProviderProfile("local", probe.PROFILE_NAME, "openai-compatible",
                                  service.endpoint, probe.MODEL, ("llm",), local=True)
        controller = ConnectionsController(tmp_path)
        controller.store.save(profile)
        with pytest.raises(ProviderError, match="Review and approve"):
            controller.run(profile, ProviderRequest("llm", probe.TASK),
                           tmp_path / "result.txt", estimate_micros=0)
        assert not service.requests and not service.errors
        assert not (tmp_path / "api-operations.sqlite").exists()


@pytest.mark.parametrize("name", ["api-connections.json", "api-operations.sqlite"])
def test_restored_route_refuses_any_reactivated_profile_or_ledger(tmp_path, name):
    fixture = {"source_root": str(tmp_path / "original"), "source_request_count": 0,
               "source_operation_state": "cancelled_before_send"}
    root = tmp_path / "restored"
    root.mkdir()
    (root / name).write_bytes(b"not admitted")
    with pytest.raises(AssertionError, match="activated provider"):
        probe.restored_permission_state(SimpleNamespace(root=root), fixture)


def test_restored_route_accepts_fresh_root_but_rejects_source_and_sent_fixture(tmp_path):
    root = tmp_path / "restored"
    root.mkdir()
    fixture = {"source_root": str(tmp_path / "original"), "source_request_count": 0,
               "source_operation_state": "cancelled_before_send"}
    actual = probe.restored_permission_state(SimpleNamespace(root=root), fixture)
    assert actual["restored_profiles"] == actual["restored_active_permissions"] == 0
    with pytest.raises(AssertionError, match="different restored root"):
        probe.restored_permission_state(SimpleNamespace(root=root), {**fixture, "source_root": str(root)})
    with pytest.raises(AssertionError, match="unsent operation"):
        probe.restored_permission_state(SimpleNamespace(root=root), {**fixture, "source_request_count": 1})


def native_button_receipt(caption="&No", identifier=0):
    # Admission only: actual Windows observations are required by the journey.
    return {"dialog_hwnd": 700, "dialog_pid": probe.os.getpid(), "focus_hwnd": 701,
            "buttons": [{"hwnd": 701, "id": identifier, "caption": caption,
                "class": "Button", "owned": True, "visible": True, "enabled": True}]}


@pytest.mark.parametrize("label,caption,decision", [
    (("No", "Ні"), "&No", 7), (("Yes", "Так"), "&Yes", 6),
    ("Open later", "Open later", 7), ("Відкрити пізніше", "Відкрити пізніше", 7),
])
@pytest.mark.parametrize("zero_id", [False, True])
def test_observed_zero_button_id_needs_the_exact_owned_focused_decision(label, caption, decision, zero_id):
    receipt = native_button_receipt(caption, 0 if zero_id else decision)
    admitted = probe._admit_focused_native_button(receipt, label, decision)
    assert admitted is not None
    assert admitted["caption"] == caption and admitted["id"] == receipt["buttons"][0]["id"]
    assert admitted["hwnd"] == admitted["focus_hwnd"] == 701


@pytest.mark.parametrize("change", [
    "other-focus", "wrong-decision", "wrong-caption", "wrong-class", "unowned",
    "hidden", "disabled", "foreign-dialog", "no-dialog", "ambiguous",
])
def test_zero_id_never_substitutes_for_exact_native_button_authority(change):
    receipt = native_button_receipt()
    row = receipt["buttons"][0]
    if change == "other-focus":
        receipt["focus_hwnd"] = 702
    elif change == "wrong-decision":
        row["id"] = 6
    elif change == "wrong-caption":
        row["caption"] = "&Yes"
    elif change == "wrong-class":
        row["class"] = "Static"
    elif change in ("unowned", "hidden", "disabled"):
        row[{"unowned": "owned", "hidden": "visible", "disabled": "enabled"}[change]] = False
    elif change == "foreign-dialog":
        receipt["dialog_pid"] += 1
    elif change == "no-dialog":
        receipt["dialog_hwnd"] = 0
    else:
        receipt["buttons"].append({**row, "hwnd": 702})
    assert probe._admit_focused_native_button(receipt, ("No", "Ні"), 7) is None
