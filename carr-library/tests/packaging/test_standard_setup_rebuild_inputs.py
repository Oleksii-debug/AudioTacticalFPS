"""Four bounded original-authority, three-download and refusal contracts."""
from contextlib import contextmanager
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def loaded(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


q = loaded("_setup_rebuild_inputs_contracts", "scripts/read_standard_setup_rebuild_inputs.py")
original = loaded("_setup_rebuild_original_materializer", "scripts/read_standard_setup_owner_assets.py")
reader = loaded("_setup_rebuild_original_downloader", "scripts/read_setup_asset_bytes.py")
stock = loaded("_setup_rebuild_original_publisher", "scripts/publish_owner_draft.py")


class SetupRebuildInputsContracts(unittest.TestCase):
    def original_authority(self):
        raw = (ROOT.parent / original.CONTRACT).read_bytes()
        admitted, contract_sha = q.rebuild_contract(original, raw)
        return raw, admitted, contract_sha

    def test_original_two_asset_authority_is_unchanged_and_three_asset_copy_is_fresh(self):
        raw, admitted, contract_sha = self.original_authority()
        prior, prior_sha = original.contract(raw)
        self.assertEqual(contract_sha, prior_sha)
        self.assertEqual(contract_sha, "dcf455a7702ef41ccfc949467fedf0a6f74ac41caf6d6ea16dee27ee6ed9c4ee")
        self.assertEqual(set(prior["files"]), {"setup", "qualification"})
        self.assertEqual(set(admitted["files"]), {"setup", "qualification", "sources"})
        self.assertEqual(admitted["release"], prior["release"])
        self.assertIsNot(admitted["release"], prior["release"])
        self.assertEqual(admitted["files"]["sources"], {
            "id": 830706798,
            "name": "Universal-Research-Library-Sources-6556e370c7b1.zip",
            "bytes": 311594934,
            "sha256": "65ae1363e5f264887121f64ac7d64e659a720fd96678c5a6bd9fc89e857ce243",
        })
        expected = copy.deepcopy(admitted)
        admitted["release"]["tag"] = "changed"
        admitted["files"]["setup"]["sha256"] = "0" * 64
        admitted["files"]["sources"]["bytes"] = 0
        again, again_sha = q.rebuild_contract(original, raw)
        self.assertEqual(again, expected)
        self.assertEqual(again_sha, contract_sha)
        self.assertEqual(original.contract(raw), (prior, prior_sha))
        self.assertEqual(q.SOURCES_ASSET, expected["files"]["sources"])

    def test_real_guard_checks_all_three_members_and_refuses_sources_metadata_tamper(self):
        _, admitted, _ = self.original_authority()
        assets = [{"id": row["id"], "name": row["name"], "size": row["bytes"],
                   "state": "uploaded", "digest": "sha256:" + row["sha256"]}
                  for row in admitted["files"].values()]
        assets += [{"id": 991, "name": "synthetic-guide-one", "state": "uploaded"},
                   {"id": 992, "name": "synthetic-guide-two", "state": "uploaded"}]
        release = {"id": admitted["release"]["id"], "draft": True, "published_at": None,
                   "tag_name": admitted["release"]["tag"],
                   "target_commitish": admitted["release"]["container_commit"], "assets": assets}
        checked, hidden = [], []
        def verify(value, row):
            checked.append(row["id"])
            return stock.verify_asset(value, row)
        publisher = SimpleNamespace(draft_identity=stock.draft_identity, verify_asset=verify)
        api = SimpleNamespace(get=lambda path: copy.deepcopy(release),
                              hidden=lambda path: hidden.append(path))
        reader.guard(api, publisher, admitted)
        self.assertEqual(checked, [row["id"] for row in admitted["files"].values()])
        self.assertEqual(hidden, ["/releases/" + str(admitted["release"]["id"])])
        source = next(row for row in assets if row["id"] == q.SOURCES_ASSET["id"])
        for field, value in (("id", 993), ("name", "../sources.zip"), ("size", source["size"] + 1),
                             ("digest", "sha256:" + "0" * 64), ("duplicate", None)):
            with self.subTest(field=field):
                changed = copy.deepcopy(release)
                row = next(item for item in changed["assets"] if item["id"] == q.SOURCES_ASSET["id"])
                if field == "duplicate":
                    changed["assets"][-1] = dict(row)
                else:
                    row[field] = value
                hidden.clear()
                api.get = lambda path, changed=changed: copy.deepcopy(changed)
                with self.assertRaises((ValueError, stock.DeliveryError)):
                    reader.guard(api, publisher, admitted)
                self.assertEqual(hidden, [])

    def real_downloads(self, root, cost, *, tamper_sources=False):
        clock = SimpleNamespace(now=100.0)
        clock.monotonic = lambda: clock.now
        report = {"records": [], "waits": []}
        payloads = {21: b"synthetic exact retained Setup",
                    22: b"synthetic exact original qualification",
                    23: b"synthetic exact original Sources capsule"}
        rows = {key: {"id": asset, "name": name, "bytes": len(payloads[asset]),
                      "sha256": hashlib.sha256(payloads[asset]).hexdigest()}
                for key, asset, name in (("setup", 21, "retained.exe"),
                                         ("qualification", 22, "qualification.zip"),
                                         ("sources", 23, "sources.zip"))}
        metadata = {row["id"]: {"id": row["id"], "name": row["name"], "size": row["bytes"],
                    "state": "uploaded", "digest": "sha256:" + row["sha256"]}
                    for row in rows.values()}
        admitted = {"release": {"id": 31, "tag": "synthetic-private-owner",
                    "container_commit": "a" * 40, "asset_count": 5}, "files": rows}
        release = {"id": 31, "draft": True, "published_at": None,
                   "tag_name": admitted["release"]["tag"],
                   "target_commitish": admitted["release"]["container_commit"],
                   "assets": [*metadata.values(), {"id": 24}, {"id": 25}]}
        state = SimpleNamespace(connections=[], deadlines=[], stages=[], context=[], guards=[],
                                hidden=[], initial_waited=False, clock=clock, report=report,
                                rows=rows, payloads=payloads)
        self.last_download_state = state
        tester = self
        class Api:
            base = "/repos/owner/repo"
            token = "TOKEN_NEVER_RETAINED"
            def get(self, path):
                if path == "/releases/31":
                    return copy.deepcopy(release)
                return copy.deepcopy(metadata[int(path.rsplit("/", 1)[1])])
            def hidden(self, path, binary=False):
                state.hidden.append((path, binary))
                if path == "/releases/31" and not state.initial_waited:
                    state.initial_waited = True
                    clock.now += 102
                    report["cumulative_wait_seconds"] += 102
                elif "/assets/" in path and not binary:
                    clock.now += 51
                    report["cumulative_wait_seconds"] += 51
        api = Api()
        class Connection:
            def __init__(self, host, timeout, context):
                tester.assertEqual(host, "api.github.com")
                tester.assertGreater(timeout, 0)
                tester.assertLessEqual(timeout, 45)
                self.closed, self.sent, self.payload = False, False, b""
                state.connections.append(self)
            def request(self, method, path, headers):
                tester.assertEqual(method, "GET")
                tester.assertEqual(headers["Authorization"], "Bearer " + api.token)
                asset = int(path.rsplit("/", 1)[1])
                self.payload = payloads[asset]
                if tamper_sources and asset == 23:
                    self.payload = b"X" + self.payload[1:]
            def getresponse(self):
                return self
            status = 200
            def getheader(self, name):
                return str(len(self.payload)) if name == "Content-Length" else None
            def read(self, amount):
                if self.sent:
                    return b""
                self.sent = True
                tester.assertGreaterEqual(amount, len(self.payload))
                clock.now += cost
                return self.payload
            def close(self):
                self.closed = True
        @contextmanager
        def waiting(publisher, observer, output, changed):
            tester.assertIs(output, report)
            report["cumulative_wait_seconds"] = 0
            state.context.append("entered")
            try:
                yield
            finally:
                state.context.append("restored")
        publisher = SimpleNamespace(GitHub=lambda repository, token: api,
            draft_identity=stock.draft_identity, verify_asset=stock.verify_asset,
            DeliveryError=stock.DeliveryError)
        def guard(api_value, publisher_value, selected):
            tester.assertIs(api_value, api)
            tester.assertEqual(set(selected["files"]), {"setup", "qualification", "sources"})
            state.guards.append(tuple(selected["files"]))
            clock.now += 10
            reader.guard(api_value, publisher_value, selected)
        def download(api_value, publisher_value, row, destination, deadline):
            state.deadlines.append(deadline)
            return reader.download(api_value, publisher_value, row, destination, deadline)
        with patch.object(reader, "http", SimpleNamespace(client=SimpleNamespace(HTTPSConnection=Connection))), \
                patch.object(reader, "time", clock):
            result = q.transfer(SimpleNamespace(guard=guard, download=download), publisher,
                SimpleNamespace(rate_waiting_publisher=waiting), object(), admitted, api.token, root,
                report, lambda: None, state.stages.append, clock=clock)
        return result, state

    def test_three_real_downloads_share_one_measured_wait_budget_and_exact_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result, state = self.real_downloads(root, 100)
            self.assertEqual(set(result), {"setup", "qualification", "sources"})
            self.assertEqual(state.stages, ["PRIVATE_RELEASE", "SETUP", "QUALIFICATION", "SOURCES"])
            self.assertEqual(len(state.guards), 7)
            self.assertEqual(len(state.deadlines), 3)
            self.assertTrue(all(value is state.deadlines[0] for value in state.deadlines))
            self.assertEqual(state.deadlines[0].initial_wait, 102)
            self.assertEqual(state.report["cumulative_wait_seconds"], 255)
            self.assertEqual(state.deadlines[0] - state.clock.monotonic(), 540)
            self.assertEqual(state.context, ["entered", "restored"])
            self.assertEqual(len(state.connections), 3)
            self.assertTrue(all(value.closed for value in state.connections))
            for key, row in state.rows.items():
                self.assertEqual((root / row["name"]).read_bytes(), state.payloads[row["id"]])
                self.assertEqual(result[key]["bytes"], row["bytes"])
                self.assertEqual(result[key]["sha256"], row["sha256"])
                self.assertIn(("/releases/assets/" + str(row["id"]), False), state.hidden)
                self.assertIn(("/releases/assets/" + str(row["id"]), True), state.hidden)
            self.assertFalse(any(root.glob("*.partial")))

    def test_third_asset_tamper_and_exhausted_active_budget_refuse_without_partial(self):
        for tamper, cost, code, connection_count in ((True, 100, "input_identity", 3),
                                                    (False, 430, "input_deadline", 2)):
            with self.subTest(tamper=tamper), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                with self.assertRaisesRegex(ValueError, code):
                    self.real_downloads(root, cost, tamper_sources=tamper)
                state = self.last_download_state
                self.assertEqual(state.stages, ["PRIVATE_RELEASE", "SETUP", "QUALIFICATION", "SOURCES"])
                self.assertTrue((root / "retained.exe").is_file())
                self.assertTrue((root / "qualification.zip").is_file())
                self.assertFalse((root / "sources.zip").exists())
                self.assertFalse(any(root.glob("*.partial")))
                self.assertEqual(state.context, ["entered", "restored"])
                self.assertEqual(len(state.connections), connection_count)
                self.assertTrue(all(value.closed for value in state.connections))
                self.assertTrue(all(value is state.deadlines[0] for value in state.deadlines))


if __name__ == "__main__":
    unittest.main()
