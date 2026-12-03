"""Source contracts for the native GUI qualifier; no Windows/model claim."""
from dataclasses import replace
from pathlib import Path
import runpy
import sqlite3

import pytest

from carr_library.providers import BudgetLedger, ProviderProfile, LOCAL_TRANSLATION_PROVIDER
from carr_library import local_translation_runtime, local_planner_runtime

PROBE = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                          "scripts/windows_local_companion_gui_smoke.py"))
CHECKSUM = "a" * 64
OWNERS = {mode: runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts" / filename))
          for mode, filename in (("translation", "madlad_companion.py"),
                                 ("planner", "qwen_companion.py"))}


def retained():
    return ProviderProfile("untouched", "Existing connection", "openai-compatible",
        "http://127.0.0.1:1/v1", "synthetic-unrequested", ("llm",), local=True)


def local_profile(mode):
    if mode == "translation":
        api = local_translation_runtime
        return ProviderProfile("new-local", "Qualified local model", LOCAL_TRANSLATION_PROVIDER,
            api.ORIGIN, api.MODEL + "@" + api.REVISION + "#" + CHECKSUM,
            ("translation",), local=True)
    api = local_planner_runtime
    return ProviderProfile("new-local", "Qualified local model", "openai-compatible",
        api.ORIGIN, api.MODEL, ("llm",), local=True)


def ready(mode):
    runtime = local_translation_runtime if mode == "translation" else local_planner_runtime
    row = dict(status="READY", manifest_sha256=CHECKSUM, pid=123,
               origin=runtime.ORIGIN, api_loaded_weight_attestation="NOT_ATTESTED")
    if mode == "translation":
        row.update(languages=[dict(item) for item in OWNERS[mode]["CATALOG"]],
                   professional_linguistic_acceptance="FAIL")
    else:
        row.update(model_id=OWNERS[mode]["MODEL_ID"], semantic_acceptance="NOT_ATTESTED")
    return row


@pytest.mark.parametrize("mode", ("translation", "planner"))
def test_exact_real_profile_and_existing_account_are_required(mode):
    before, expected = retained(), local_profile(mode)
    assert PROBE["require_profile"]((before, expected), (before,), mode, CHECKSUM) == expected
    assert before == retained()


@pytest.mark.parametrize("mode", ("translation", "planner"))
@pytest.mark.parametrize("change", ("existing", "missing", "duplicate", "extra", "model", "endpoint"))
def test_profile_oracle_rejects_different_accounts_and_qualifications(mode, change):
    before, expected = retained(), local_profile(mode)
    profiles = [before, expected]
    if change == "existing":
        profiles[0] = replace(before, name="Unexpected overwrite")
    elif change == "missing":
        profiles.pop()
    elif change == "duplicate":
        profiles.append(expected)
    elif change == "extra":
        profiles.append(replace(expected, id="extra-local"))
    elif change == "model":
        profiles[1] = replace(expected, model="a-different-valid-model")
    elif change == "endpoint":
        profiles[1] = replace(expected, endpoint="http://127.0.0.1:5999" +
                              ("/v1" if mode == "planner" else ""))
    with pytest.raises(AssertionError):
        PROBE["require_profile"](profiles, (before,), mode, CHECKSUM)


@pytest.mark.parametrize("mode", ("translation", "planner"))
def test_ready_receipt_preserves_original_native_limits(mode):
    row = ready(mode)
    assert PROBE["require_ready"](row, mode, CHECKSUM) == 123


@pytest.mark.parametrize("mode", ("translation", "planner"))
@pytest.mark.parametrize("key,value", (
    ("status", "VERIFIED"), ("manifest_sha256", "b" * 64), ("pid", True),
    ("pid", 0), ("pid", "123"), ("origin", "http://127.0.0.1:19999"),
    ("api_loaded_weight_attestation", "PASS"),
))
def test_ready_oracle_refuses_another_scope_or_an_invented_attestation(mode, key, value):
    row = ready(mode)
    row[key] = value
    with pytest.raises(AssertionError):
        PROBE["require_ready"](row, mode, CHECKSUM)


@pytest.mark.parametrize("change", ("catalog", "quality", "reordered"))
def test_translation_oracle_does_not_turn_existing_linguistic_failure_into_pass(change):
    row = ready("translation")
    if change == "quality":
        row["professional_linguistic_acceptance"] = "PASS"
    elif change == "reordered":
        row["languages"] = list(reversed(row["languages"]))
    else:
        row["languages"] = [{"code": "en", "name": "English", "targets": ["en"]}]
    with pytest.raises(AssertionError):
        PROBE["require_ready"](row, "translation", CHECKSUM)


@pytest.mark.parametrize("field,value", (("model_id", "a-different-model"),
                                         ("semantic_acceptance", "PASS")))
def test_planner_oracle_requires_actual_model_and_separate_semantic_evidence(field, value):
    row = ready("planner")
    row[field] = value
    with pytest.raises(AssertionError):
        PROBE["require_ready"](row, "planner", CHECKSUM)


def test_normal_stop_requires_same_pid_and_exact_family_receipt():
    expected = {"status": "STOPPED", "pid": 123, "family_quiescent": True}
    PROBE["require_stopped"](expected, 123)
    for changed in ({**expected, "pid": 456}, {**expected, "family_quiescent": False},
                    {**expected, "status": "READY"}, {**expected, "unexpected": True}):
        with pytest.raises(AssertionError):
            PROBE["require_stopped"](changed, 123)


def test_process_identity_requires_both_real_ancestry_edges():
    PROBE["require_direct_family"]({123: 45, 45: 6}, 123, 45, 6)
    for parents, child, controller, current in (
            ({123: 45, 45: 99}, 123, 45, 6),
            ({123: 99, 45: 6}, 123, 45, 6),
            ({123: 45}, 123, 45, 6),
            ({123: 45, 45: 6}, 123, None, 6),
            ({123: 45, 45: 6}, True, 45, 6),
            ({123: 45, 45: 6}, 123, 45, 45)):
        with pytest.raises(AssertionError):
            PROBE["require_direct_family"](parents, child, controller, current)


def test_actual_readonly_ledger_oracle_does_not_create_or_hide_missing_data(tmp_path):
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        PROBE["read_ledger"](missing)
    assert not missing.exists()
    ledger = BudgetLedger(tmp_path / "api-operations.sqlite")
    assert PROBE["read_ledger"](ledger.path) == {"approval": 0, "operation": 0}
    connection = sqlite3.connect(ledger.path)
    try:
        with connection:
            connection.execute("INSERT INTO approval VALUES (?, ?)", ("synthetic-task", "d" * 64))
            connection.execute("INSERT INTO operation VALUES (?, ?, ?, ?, ?, ?)",
                ("synthetic-operation", "synthetic-task", "e" * 64, 0, "reserved", None))
    finally:
        connection.close()
    before = ledger.path.read_bytes()
    assert PROBE["read_ledger"](ledger.path) == {"approval": 1, "operation": 1}
    assert ledger.path.read_bytes() == before
