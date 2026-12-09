"""Portable preflight for the controlled endpoint used by the native journey."""
import importlib.util
from pathlib import Path
import sqlite3

import pytest

from carr_library.providers import ProviderProfile, ProviderRequest, ProviderError
from carr_library.ui.api_connections import ConnectionsController


spec = importlib.util.spec_from_file_location(
    "controlled_native_provider_probe", Path(__file__).with_name("native_nvda_provider_flow.py"))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class VaultFixture:
    def __init__(self):
        self.values = {}

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


def test_native_fixture_accepts_only_one_explicit_production_request(tmp_path):
    root = tmp_path / "library"
    root.mkdir()
    controller = ConnectionsController(root, vault=VaultFixture())
    with probe.controlled_endpoint() as (endpoint, calls):
        profile = ProviderProfile("native-fixture", probe.PROFILE, "openai-compatible",
                                  endpoint, probe.MODEL, ("llm",), local=True)
        profile = controller.store.save(profile, secret=probe.SECRET)
        request = ProviderRequest("llm", probe.TASK)
        output = tmp_path / "result.txt"
        with pytest.raises(ProviderError, match="Review and approve"):
            controller.run(profile, request, output, estimate_micros=0)
        assert not calls and not output.exists()
        receipt = controller.run(profile, request, output, approved=True, estimate_micros=0)
        assert output.read_text(encoding="utf-8") == probe.RESULT
        assert len(calls) == 1 and calls[0]["synthetic_credential_matched"]
        assert receipt["estimated_micros"] == 0
        with sqlite3.connect(root / "api-operations.sqlite") as db:
            assert db.execute("SELECT state, estimate_micros FROM operation").fetchall() == [("complete", 0)]
        with pytest.raises(FileExistsError):
            controller.run(profile, request, output, approved=True, estimate_micros=0)
        assert len(calls) == 1
        assert probe.SECRET not in controller.store.path.read_text(encoding="utf-8")


@pytest.mark.parametrize("changed", ["text", "model", "key"])
def test_native_fixture_refuses_mismatched_submitted_identity(tmp_path, changed):
    root = tmp_path / "library"
    root.mkdir()
    controller = ConnectionsController(root, vault=VaultFixture())
    with probe.controlled_endpoint() as (endpoint, calls):
        profile = ProviderProfile("native-fixture", probe.PROFILE, "openai-compatible",
                                  endpoint, "different" if changed == "model" else probe.MODEL,
                                  ("llm",), local=True)
        profile = controller.store.save(profile, secret="different" if changed == "key" else probe.SECRET)
        request = ProviderRequest("llm", "different" if changed == "text" else probe.TASK)
        output = tmp_path / "result.txt"
        with pytest.raises(ProviderError):
            controller.run(profile, request, output, approved=True, estimate_micros=0)
        assert len(calls) == 1 and not calls[0]["synthetic_credential_matched"]
        assert not output.exists()
