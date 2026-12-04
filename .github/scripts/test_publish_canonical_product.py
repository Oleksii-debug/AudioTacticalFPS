"""Finite regression tests for publication boundaries; no GitHub writes or product inference."""
from __future__ import annotations
from contextlib import contextmanager
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import pytest

SPEC = importlib.util.spec_from_file_location("_publication_under_test",
    Path(__file__).with_name("publish_canonical_product.py"))
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)
SOURCE = "1" * 40
PLAN = {"source_commit": SOURCE, "source_tree": "2" * 40, "tag": "resonance-windows-" + SOURCE[:12],
        "title": "Exact accepted product", "prerelease": False}
BODY = "Original reviewed release body.\n"

def exact_release():
    return {"id": 41, "tag_name": PLAN["tag"], "target_commitish": SOURCE,
            "name": PLAN["title"], "body": BODY, "draft": True, "prerelease": False, "assets": [],
            "html_url": "https://github.com/" + M.REPOSITORY + "/releases/tag/" + PLAN["tag"]}

class ReadOnly:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def json(self, method, path, body=None, *, status=200):
        self.calls.append((method, path))
        assert method == "GET" and body is None
        code, value = self.routes[path]
        allowed = status if isinstance(status, tuple) else (status,)
        M.require(code in allowed, "Fixture HTTP " + str(code))
        return copy.deepcopy(value)

def test_real_same_file_rewrite_is_detected_even_with_frozen_metadata(tmp_path, monkeypatch):
    path = tmp_path / "declaration.json"
    path.write_bytes(b'{"value":1}')
    frozen = path.stat()
    real_path = Path

    class Held:
        def __init__(self):
            self.stream = path.open("rb", buffering=0)
            self.first = True
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def fileno(self):
            return self.stream.fileno()
        def seek(self, *args):
            return self.stream.seek(*args)
        def read(self, size):
            value = self.stream.read(size)
            if self.first:
                self.first = False
                path.write_bytes(b'{"value":2}')
            return value

    class Admission:
        def lstat(self):
            return frozen
        def open(self, *args, **kwargs):
            return Held()

    monkeypatch.setattr(M, "Path", lambda value: Admission() if real_path(value) == path else real_path(value))
    monkeypatch.setattr(M, "os", SimpleNamespace(fstat=lambda fd: frozen))
    with pytest.raises(ValueError, match="same-file readback"):
        M.small(path)
    assert path.read_bytes() == b'{"value":2}'

def test_real_second_hardlink_is_refused_without_changing_either(tmp_path):
    path, alias = tmp_path / "original.json", tmp_path / "alias.json"
    path.write_bytes(b"original")
    os.link(path, alias)
    with pytest.raises(ValueError, match="ordinary bounded"):
        M.small(path)
    assert path.read_bytes() == alias.read_bytes() == b"original"

@pytest.mark.parametrize("existing", ("draft", "tag", "none"))
def test_destination_checks_authenticated_drafts_and_exact_ref(existing):
    base = M.API
    first = [{"id": i + 100, "tag_name": "old-" + str(i)} for i in range(100)]
    second = [{"id": 1, "tag_name": PLAN["tag"]}] if existing == "draft" else []
    routes = {
        base + "/releases/tags/" + PLAN["tag"]: (404, None),
        base + "/releases?per_page=100&page=1": (200, first),
        base + "/releases?per_page=100&page=2": (200, second),
        base + "/git/ref/tags/" + PLAN["tag"]: (
            (200, {"ref": "refs/tags/" + PLAN["tag"], "object": {"type": "commit", "sha": SOURCE}})
            if existing == "tag" else (404, None)),
    }
    client = ReadOnly(routes)
    if existing == "none":
        M.absent_destination(client, PLAN)
        assert len(client.calls) == 4
    else:
        with pytest.raises(ValueError):
            M.absent_destination(client, PLAN)
    assert all(method == "GET" for method, _ in client.calls)

@pytest.mark.parametrize("kind", ("wrong-commit", "annotated", "cycle"))
def test_tag_must_resolve_to_the_exact_accepted_commit(kind):
    oid = "3" * 40
    target = {"type": "commit", "sha": "4" * 40} if kind == "wrong-commit" else {"type": "tag", "sha": oid}
    routes = {M.API + "/git/ref/tags/" + PLAN["tag"]:
              (200, {"ref": "refs/tags/" + PLAN["tag"], "object": target})}
    if kind != "wrong-commit":
        routes[M.API + "/git/tags/" + oid] = (200, {"sha": oid, "tag": PLAN["tag"], "object":
            {"type": "commit", "sha": SOURCE} if kind == "annotated" else {"type": "tag", "sha": oid}})
    client = ReadOnly(routes)
    if kind == "annotated":
        actual = M.tag_source(client, PLAN, allow_missing=False)
        assert actual["commit"] == SOURCE and actual["annotated_depth"] == 1
    else:
        with pytest.raises(ValueError):
            M.tag_source(client, PLAN, allow_missing=False)

@pytest.mark.parametrize("field", ("id", "target_commitish", "name", "body", "prerelease", "draft", None))
def test_release_identity_rejects_independent_remote_changes(field):
    value = exact_release()
    if field is not None:
        value[field] = {"id": 42, "target_commitish": "5" * 40, "name": "changed",
                        "body": "changed", "prerelease": True, "draft": False}[field]
        with pytest.raises(ValueError):
            M.release_identity(value, 41, PLAN, BODY, draft=True)
    else:
        M.release_identity(value, 41, PLAN, BODY, draft=True)

@pytest.mark.parametrize("change", ("id", "size", "digest", "state", "duplicate", "missing", None))
def test_release_assets_reject_missing_or_replaced_remote_originals(change):
    digest = hashlib.sha256(b"fixed").hexdigest()
    rows = {"original.zip": {"bytes": 5, "sha256": digest}}
    admitted = {"original.zip": {"id": 101}}
    value = {"assets": [{"id": 101, "name": "original.zip", "size": 5,
                         "state": "uploaded", "digest": "sha256:" + digest}]}
    if change in ("id", "size", "digest", "state"):
        value["assets"][0][change] = {"id": 102, "size": 6, "digest": "sha256:" + "0" * 64,
                                      "state": "new"}[change]
    elif change == "duplicate":
        value["assets"].append(copy.deepcopy(value["assets"][0]))
    elif change == "missing":
        value["assets"].clear()
    if change is None:
        M.release_assets(value, rows, admitted)
    else:
        with pytest.raises(ValueError):
            M.release_assets(value, rows, admitted)

@pytest.mark.parametrize("failure", ("none", "final-read", "receipt", "stdout"))
def test_publication_intent_and_public_outcome_survive_late_failures(tmp_path, monkeypatch, failure):
    # This fixture tests only publication state handling with real local files.
    # Product admission and remote responses are explicit inert inputs.
    work = tmp_path / "work"
    assets = work / "assets"
    assets.mkdir(parents=True)
    payloads = {"original-" + str(i) + ".bin": ("original " + str(i)).encode() for i in range(17)}
    payloads.update({"START_RESONANCE_UK.txt": b"fixed instructions\n",
                     "qualification-index.json": b'{"scope":"inert-state-fixture"}\n'})
    for name, raw in payloads.items():
        (assets / name).write_bytes(raw)
    rows = {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            for name, raw in payloads.items()}
    declarations = {".github/inputs/final-product-release-body.md": BODY.encode()}
    observations = {"fixture": "NO_PRODUCT_INFERENCE"}
    primary = RuntimeError("original late publication failure")

    class Receiver:
        @staticmethod
        def write(path, value):
            if failure == "receipt" and path.name == "published.json":
                raise primary
            with path.open("x", encoding="utf-8") as stream:
                json.dump(value, stream)
                stream.flush()
                os.fsync(stream.fileno())

    class Remote:
        def __init__(self):
            self.reader = self
            self.value = None
            self.calls = []
            self.uploaded_paths = {}
            self.failed_read = False
        def json(self, method, path, body=None, *, status=200):
            self.calls.append((method, path))
            if method == "POST":
                assert path == M.API + "/releases"
                assert (work / "draft-creation-intent.json").is_file()
                self.value = exact_release()
                return copy.deepcopy(self.value)
            if method == "PATCH":
                assert path == M.API + "/releases/41" and body == {"draft": False, "prerelease": False}
                intent = json.loads((work / "publication-intent.json").read_bytes())
                assert intent["status"] == "PUBLICATION_REQUEST_PREPARED"
                assert len(intent["assets"]) == 19
                assert self.value["draft"] is True
                self.value["draft"] = False
                return copy.deepcopy(self.value)
            assert method == "GET"
            if path == M.API + "/releases/41":
                if self.value["draft"] is False and failure in ("final-read", "stdout") and not self.failed_read:
                    self.failed_read = True
                    raise primary
                return copy.deepcopy(self.value)
            if path.startswith(M.API + "/git/ref/tags/"):
                if self.value is not None and self.value["draft"] is False:
                    return {"ref": "refs/tags/" + PLAN["tag"], "object": {"type": "commit", "sha": SOURCE}}
                assert 404 in (status if isinstance(status, tuple) else (status,))
                return None
            if path.startswith(M.API + "/releases?"):
                return []
            assert path == M.API + "/releases/tags/" + PLAN["tag"] and status == 404
            return None
        def upload(self, release_id, name, path, expected):
            assert release_id == 41
            row = {"id": 1000 + len(self.value["assets"]), "name": name, "size": expected["bytes"],
                   "state": "uploaded", "digest": "sha256:" + expected["sha256"],
                   "browser_download_url": "https://github.com/" + M.REPOSITORY +
                       "/releases/download/" + PLAN["tag"] + "/" + name}
            self.value["assets"].append(row)
            self.uploaded_paths[row["id"]] = path
            return copy.deepcopy(row)
        def download(self, route, destination, expected):
            source = self.uploaded_paths[int(route.rsplit("/", 1)[1])]
            destination.write_bytes(source.read_bytes())

    remote = Remote()
    monkeypatch.setattr(M, "Release", lambda *args: remote)
    monkeypatch.setattr(M, "gates", lambda *args: observations)
    monkeypatch.setattr(M, "core_inverse", lambda *args: observations)
    monkeypatch.setattr(M, "expected_assets", lambda *args:
        (rows, payloads["START_RESONANCE_UK.txt"], payloads["qualification-index.json"]))
    monkeypatch.setattr(M, "declarations_unchanged", lambda *args: None)
    def real_hash(publisher, path):
        raw = path.read_bytes()
        return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    monkeypatch.setattr(M, "hash_file", real_hash)
    if failure == "stdout":
        def broken_print(*args, **kwargs):
            raise BrokenPipeError("secondary stdout failure")
        monkeypatch.setattr(M, "print", broken_print, raising=False)
    control = SimpleNamespace(source_snapshot=lambda *args: observations)
    loaded = (PLAN, Receiver, control, object(), tmp_path, observations, declarations)
    args = SimpleNamespace(work=work)
    if failure == "none":
        assert M.publish(args, loaded, "explicit-inert-token") == 0
        assert json.loads((work / "published.json").read_bytes())["status"] == "PUBLISHED_EXACT_READBACK"
    else:
        with pytest.raises(RuntimeError) as raised:
            M.publish(args, loaded, "explicit-inert-token")
        assert raised.value is primary
        outcome = json.loads((work / "publication-outcome.json").read_bytes())
        assert outcome["observed_visibility"] == "PUBLIC"
        assert outcome["status"] != "DRAFT"
        assert not (work / "published.json").exists()
        if failure == "stdout":
            assert any("Could not print publication outcome" in note for note in primary.__notes__)
    assert sum(method == "POST" for method, _ in remote.calls) == 1
    assert sum(method == "PATCH" for method, _ in remote.calls) == 1
    assert all(method in ("GET", "POST", "PATCH") for method, _ in remote.calls)
