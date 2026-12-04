"""Four real successor Setup input, shared-deadline and refusal contracts."""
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


q = loaded("_successor_setup_wait_contracts", "scripts/read_successor_setup_with_wait.py")
target = loaded("_successor_setup_target_contracts", "scripts/read_successor_setup_owner_assets.py")
original = loaded("_setup_rebuild_original_materializer", "scripts/read_standard_setup_owner_assets.py")
reader = loaded("_setup_rebuild_original_downloader", "scripts/read_setup_asset_bytes.py")
stock = loaded("_setup_rebuild_original_publisher", "scripts/publish_owner_draft.py")


class SuccessorSetupInputContracts(unittest.TestCase):
    def original_authority(self):
        value = {"schema": 1, "repository": q.REPOSITORY,
            "application_commit": q.APPLICATION, "application_tree": q.TREE,
            "release": {"id": 31, "tag": "resonance-owner-123-1-abcdef12",
                "container_commit": "a" * 40, "asset_count": 5},
            "files": {key: {"id": asset, "name": {"setup": "ResonanceSetup-" + target.APPLICATION[:12] + ".exe",
                         "qualification": "ResonanceSetup-Qualification-" + target.APPLICATION[:12] + ".zip"}[key],
                "bytes": 80, "sha256": ("a" if key == "setup" else "b") * 64}
                for key, asset in (("setup", 21), ("qualification", 22))}}
        raw = json.dumps(value, sort_keys=True).encode("utf-8")
        admitted, checksum = target.contract(raw)
        return raw, admitted, checksum

    def test_exact_successor_two_asset_contract_and_original_authority_remain_distinct(self):
        raw, admitted, checksum = self.original_authority()
        self.assertEqual(checksum, hashlib.sha256(raw).hexdigest())
        self.assertEqual(set(admitted["files"]), {"setup", "qualification"})
        self.assertEqual(admitted["application_commit"], "016373a0dbb7270d5f2da8ba45112a91b4d784fa")
        self.assertEqual(admitted["application_tree"], "a3f2de3c828f153484be9fb28efb37d6c1051203")
        prior_raw = (ROOT.parent / original.CONTRACT).read_bytes()
        prior, prior_sha = original.contract(prior_raw)
        self.assertEqual(prior_sha, "4c452f34c15b9e5312079261bb4b6f789d9a4c106e4993202c76326fe1dda08b")
        self.assertEqual(prior["application_commit"], original.APPLICATION)
        with self.assertRaises(ValueError):
            target.contract(prior_raw)
        mutations = [
            lambda x: x.update(application_commit=original.APPLICATION),
            lambda x: x.update(application_tree=original.TREE),
            lambda x: x.update(schema=True),
            lambda x: x["release"].update(asset_count=2),
            lambda x: x["files"]["setup"].update(name="../changed.whl"),
            lambda x: x["files"]["qualification"].update(id=x["files"]["setup"]["id"]),
            lambda x: x["files"]["setup"].update(bytes=1900 * 1024**2 + 1),
            lambda x: x["files"]["qualification"].update(bytes=130 * 1024**2 + 1),
            lambda x: x["files"]["qualification"].update(sha256="0" * 63),
            lambda x: x["files"].update(extra={}),
        ]
        for mutate in mutations:
            changed = copy.deepcopy(admitted); mutate(changed)
            with self.subTest(value=repr(changed)[:100]), self.assertRaises(ValueError):
                target.contract(json.dumps(changed).encode())
        for bad in (b'{"schema":1,"schema":1}', b'{"schema":NaN}', b"\xff", b"", b"x" * 16385):
            with self.subTest(raw=bad[:40]), self.assertRaises((ValueError, UnicodeError)):
                target.contract(bad)
        admitted["release"]["tag"] = "changed"
        self.assertEqual(target.contract(raw)[1], checksum)
        self.assertEqual(original.contract(prior_raw), (prior, prior_sha))

    def test_real_guard_checks_target_members_and_refuses_qualification_metadata_tamper(self):
        _, admitted, _ = self.original_authority()
        assets = [{"id": row["id"], "name": row["name"], "size": row["bytes"],
                   "state": "uploaded", "digest": "sha256:" + row["sha256"]}
                  for row in admitted["files"].values()]
        release = {"id": admitted["release"]["id"], "draft": True, "published_at": None,
                   "tag_name": admitted["release"]["tag"],
                   "target_commitish": admitted["release"]["container_commit"], "assets": assets}
        assets.extend({"id": 40 + i, "name": "unselected-" + str(i), "size": 1,
                       "state": "uploaded", "digest": "sha256:" + "c" * 64} for i in range(3))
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
        source = next(row for row in assets if row["id"] == admitted["files"]["qualification"]["id"])
        for field, value in (("id", 993), ("name", "../sources.zip"), ("size", source["size"] + 1),
                             ("digest", "sha256:" + "0" * 64), ("duplicate", None)):
            with self.subTest(field=field):
                changed = copy.deepcopy(release)
                row = next(item for item in changed["assets"] if item["id"] == admitted["files"]["qualification"]["id"])
                if field == "duplicate":
                    other = next(index for index, item in enumerate(changed["assets"])
                                 if item["id"] == admitted["files"]["setup"]["id"])
                    changed["assets"][other] = dict(row)
                    self.assertEqual(sum(item["id"] == row["id"] for item in changed["assets"]), 2)
                else:
                    row[field] = value
                self.assertNotEqual(changed, release)
                hidden.clear()
                api.get = lambda path, changed=changed: copy.deepcopy(changed)
                with self.assertRaises((ValueError, stock.DeliveryError)):
                    reader.guard(api, publisher, admitted)
                self.assertEqual(hidden, [])

    def real_downloads(self, root, cost, *, tamper_receipt=False):
        clock = SimpleNamespace(now=100.0)
        clock.monotonic = lambda: clock.now
        report = {"records": [], "waits": []}
        payloads = {21: b"synthetic exact successor Setup binary",
                    22: b"synthetic exact successor qualification"}
        rows = {key: {"id": asset, "name": name, "bytes": len(payloads[asset]),
                      "sha256": hashlib.sha256(payloads[asset]).hexdigest()}
                for key, asset, name in (("setup", 21, "successor.exe"),
                                         ("qualification", 22, "qualification.zip"))}
        metadata = {row["id"]: {"id": row["id"], "name": row["name"], "size": row["bytes"],
                    "state": "uploaded", "digest": "sha256:" + row["sha256"]}
                    for row in rows.values()}
        admitted = {"release": {"id": 31, "tag": "synthetic-private-owner",
                    "container_commit": "a" * 40, "asset_count": 5}, "files": rows}
        release = {"id": 31, "draft": True, "published_at": None,
                   "tag_name": admitted["release"]["tag"],
                   "target_commitish": admitted["release"]["container_commit"],
                   "assets": [*metadata.values(), *[{"id": 40 + i, "name": "unselected-" + str(i),
                       "size": 1, "state": "uploaded", "digest": "sha256:" + "c" * 64}
                       for i in range(3)]]}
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
                if tamper_receipt and asset == 22:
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
            tester.assertEqual(set(selected["files"]), {"setup", "qualification"})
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

    def test_two_real_downloads_share_one_measured_wait_budget_and_exact_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result, state = self.real_downloads(root, 100)
            self.assertEqual(set(result), {"setup", "qualification"})
            self.assertEqual(state.stages, ["PRIVATE_RELEASE", "SETUP", "QUALIFICATION"])
            self.assertEqual(len(state.guards), 5)
            self.assertEqual(len(state.deadlines), 2)
            self.assertTrue(all(value is state.deadlines[0] for value in state.deadlines))
            self.assertEqual(state.deadlines[0].initial_wait, 102)
            self.assertEqual(state.report["cumulative_wait_seconds"], 204)
            self.assertEqual(state.deadlines[0] - state.clock.monotonic(), 660)
            self.assertEqual(state.context, ["entered", "restored"])
            self.assertEqual(len(state.connections), 2)
            self.assertTrue(all(value.closed for value in state.connections))
            for key, row in state.rows.items():
                self.assertEqual((root / row["name"]).read_bytes(), state.payloads[row["id"]])
                self.assertEqual(result[key]["bytes"], row["bytes"])
                self.assertEqual(result[key]["sha256"], row["sha256"])
                self.assertIn(("/releases/assets/" + str(row["id"]), False), state.hidden)
                self.assertIn(("/releases/assets/" + str(row["id"]), True), state.hidden)
            self.assertFalse(any(root.glob("*.partial")))

    def test_second_asset_tamper_and_exhausted_active_budget_refuse_without_partial(self):
        for tamper, cost, code, connection_count in ((True, 100, "input_identity", 2),
                                                    (False, 450, "input_deadline", 2)):
            with self.subTest(tamper=tamper), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                with self.assertRaisesRegex(ValueError, code):
                    self.real_downloads(root, cost, tamper_receipt=tamper)
                state = self.last_download_state
                self.assertEqual(state.stages, ["PRIVATE_RELEASE", "SETUP", "QUALIFICATION"])
                self.assertTrue((root / "successor.exe").is_file())
                self.assertFalse((root / "qualification.zip").exists())
                self.assertFalse(any(root.glob("*.partial")))
                self.assertEqual(state.context, ["entered", "restored"])
                self.assertEqual(len(state.connections), connection_count)
                self.assertTrue(all(value.closed for value in state.connections))
                self.assertTrue(all(value is state.deadlines[0] for value in state.deadlines))


if __name__ == "__main__":
    unittest.main()
