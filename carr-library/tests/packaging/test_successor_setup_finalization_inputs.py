"""Four bounded exact-authority, five-download and refusal contracts."""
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


q = loaded("_setup_successor_finalization_inputs_contracts", "scripts/read_successor_setup_finalization_inputs.py")
original = loaded("_setup_successor_original_materializer", "scripts/read_successor_setup_owner_assets.py")
reader = loaded("_setup_rebuild_original_downloader", "scripts/read_setup_asset_bytes.py")
stock = loaded("_setup_rebuild_original_publisher", "scripts/publish_owner_draft.py")


class SetupFinalizationInputsContracts(unittest.TestCase):
    def original_authority(self):
        raw = (ROOT.parent / original.CONTRACT).read_bytes()
        admitted, contract_sha = q.finalization_contract(original, raw)
        return raw, admitted, contract_sha

    def test_original_two_asset_authority_is_unchanged_and_five_asset_copy_is_fresh(self):
        raw, admitted, contract_sha = self.original_authority()
        prior, prior_sha = original.contract(raw)
        self.assertEqual(contract_sha, prior_sha)
        self.assertEqual(contract_sha, "5baf54793c5f743836a9d055db50c90dd56c48cb67c468baff46e3609d3d7380")
        self.assertEqual(set(prior["files"]), {"setup", "qualification"})
        self.assertEqual(set(admitted["files"]), {"setup", "qualification", "sources", "guide_uk", "guide_en"})
        self.assertEqual(admitted["release"], prior["release"])
        self.assertIsNot(admitted["release"], prior["release"])
        expected_extras = {
            "sources": {
                "id": 833840316,
                "name": "Resonance-Sources-016373a0dbb7-setup-0a11ef212be7.zip",
                "bytes": 329320838,
                "sha256": "761cb88fbee54608c14d44686a738870c9e9715b9a496771d7eb0188b72679eb"
            },
            "guide_uk": {
                "id": 833841157,
                "name": "START_SETUP_UK.txt",
                "bytes": 998,
                "sha256": "3d69ed9d7e791ee6c31fa274c3a8ae50757123187cdee93dd7f27bcb7f5c4910"
            },
            "guide_en": {
                "id": 833841382,
                "name": "START_SETUP_EN.txt",
                "bytes": 659,
                "sha256": "ec6bbe7ca7123f63a6b3cea32e1b6007ecc1da305c1a844c156c0272fd35755c"
            }
        }
        self.assertEqual({key: admitted["files"][key] for key in expected_extras}, expected_extras)
        expected = copy.deepcopy(admitted)
        admitted["release"]["tag"] = "changed"
        admitted["files"]["setup"]["sha256"] = "0" * 64
        for key in expected_extras:
            admitted["files"][key]["bytes"] = 0
        again, again_sha = q.finalization_contract(original, raw)
        self.assertEqual(again, expected)
        self.assertEqual(again_sha, contract_sha)
        self.assertEqual(original.contract(raw), (prior, prior_sha))
        self.assertEqual(q.EXTRA_ASSETS, expected_extras)

    def test_real_guard_checks_all_five_members_and_refuses_extra_metadata_tamper(self):
        _, admitted, _ = self.original_authority()
        assets = [{"id": row["id"], "name": row["name"], "size": row["bytes"],
                   "state": "uploaded", "digest": "sha256:" + row["sha256"]}
                  for row in admitted["files"].values()]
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
        for key, expected in q.EXTRA_ASSETS.items():
            selected = next(row for row in assets if row["id"] == expected["id"])
            for field, value in (("id", 993), ("name", "../foreign.txt"), ("size", selected["size"] + 1),
                                 ("digest", "sha256:" + "0" * 64), ("duplicate", None)):
                with self.subTest(key=key, field=field):
                    changed = copy.deepcopy(release)
                    row = next(item for item in changed["assets"] if item["id"] == expected["id"])
                    if field == "duplicate":
                        changed["assets"][0] = dict(row)
                    else:
                        row[field] = value
                    hidden.clear()
                    api.get = lambda path, changed=changed: copy.deepcopy(changed)
                    with self.assertRaises((ValueError, stock.DeliveryError)):
                        reader.guard(api, publisher, admitted)
                    self.assertEqual(hidden, [])

    def real_downloads(self, root, cost, *, tamper_asset=None):
        clock = SimpleNamespace(now=100.0)
        clock.monotonic = lambda: clock.now
        report = {"records": [], "waits": []}
        payloads = {21: b"synthetic exact retained Setup",
                    22: b"synthetic exact original qualification",
                    23: b"synthetic exact original Sources capsule",
                    24: b"synthetic exact original Ukrainian guide",
                    25: b"synthetic exact original English guide"}
        rows = {key: {"id": asset, "name": name, "bytes": len(payloads[asset]),
                      "sha256": hashlib.sha256(payloads[asset]).hexdigest()}
                for key, asset, name in (("setup", 21, "retained.exe"),
                                         ("qualification", 22, "qualification.zip"),
                                         ("sources", 23, "sources.zip"),
                                         ("guide_uk", 24, "guide-uk.txt"),
                                         ("guide_en", 25, "guide-en.txt"))}
        metadata = {row["id"]: {"id": row["id"], "name": row["name"], "size": row["bytes"],
                    "state": "uploaded", "digest": "sha256:" + row["sha256"]}
                    for row in rows.values()}
        admitted = {"release": {"id": 31, "tag": "synthetic-private-owner",
                    "container_commit": "a" * 40, "asset_count": 5}, "files": rows}
        release = {"id": 31, "draft": True, "published_at": None,
                   "tag_name": admitted["release"]["tag"],
                   "target_commitish": admitted["release"]["container_commit"],
                   "assets": list(metadata.values())}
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
                if asset == tamper_asset:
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
            tester.assertEqual(set(selected["files"]), {"setup", "qualification", "sources", "guide_uk", "guide_en"})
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

    def test_five_real_downloads_share_one_measured_wait_budget_and_exact_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result, state = self.real_downloads(root, 100)
            self.assertEqual(set(result), {"setup", "qualification", "sources", "guide_uk", "guide_en"})
            self.assertEqual(state.stages, ["PRIVATE_RELEASE", "SETUP", "QUALIFICATION", "SOURCES", "GUIDE_UK", "GUIDE_EN"])
            self.assertEqual(len(state.guards), 11)
            self.assertEqual(len(state.deadlines), 5)
            self.assertTrue(all(value is state.deadlines[0] for value in state.deadlines))
            self.assertEqual(state.deadlines[0].initial_wait, 102)
            self.assertEqual(state.report["cumulative_wait_seconds"], 357)
            self.assertEqual(state.deadlines[0] - state.clock.monotonic(), 300)
            self.assertEqual(state.context, ["entered", "restored"])
            self.assertEqual(len(state.connections), 5)
            self.assertTrue(all(value.closed for value in state.connections))
            for key, row in state.rows.items():
                self.assertEqual((root / row["name"]).read_bytes(), state.payloads[row["id"]])
                self.assertEqual(result[key]["bytes"], row["bytes"])
                self.assertEqual(result[key]["sha256"], row["sha256"])
                self.assertIn(("/releases/assets/" + str(row["id"]), False), state.hidden)
                self.assertIn(("/releases/assets/" + str(row["id"]), True), state.hidden)
            self.assertFalse(any(root.glob("*.partial")))

    def test_each_extra_asset_tamper_and_exhausted_active_budget_refuse_without_partial(self):
        cases = ((23, 100, "input_identity", 3), (24, 100, "input_identity", 4),
                 (25, 100, "input_identity", 5), (None, 205, "input_deadline", 4))
        for tamper, cost, code, connection_count in cases:
            with self.subTest(tamper=tamper), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                with self.assertRaisesRegex(ValueError, code):
                    self.real_downloads(root, cost, tamper_asset=tamper)
                state = self.last_download_state
                failed_index = 4 if tamper is None else tamper - 21
                names = ["retained.exe", "qualification.zip", "sources.zip", "guide-uk.txt", "guide-en.txt"]
                stages = ["PRIVATE_RELEASE", "SETUP", "QUALIFICATION", "SOURCES", "GUIDE_UK", "GUIDE_EN"]
                self.assertEqual(state.stages, stages[:failed_index + 2])
                for index, name in enumerate(names):
                    self.assertEqual((root / name).is_file(), index < failed_index)
                self.assertFalse(any(root.glob("*.partial")))
                self.assertEqual(state.context, ["entered", "restored"])
                self.assertEqual(len(state.connections), connection_count)
                self.assertTrue(all(value.closed for value in state.connections))
                self.assertTrue(all(value is state.deadlines[0] for value in state.deadlines))


if __name__ == "__main__":
    unittest.main()
