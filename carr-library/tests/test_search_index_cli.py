"""Real isolated installed-entrypoint processes for selected-scope index actions.

Every child binds the same already imported product and bootstrap origins.
Preparation, persistence, cursors, reset and original bytes are actual. No
native-vector, model-quality, GUI, or paid-provider result is simulated here.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import carr_library
from bootstrap.vendor.cairn_extractors import hasher
from carr_library.application import LibraryApp


CHILD = r"""
import json
from pathlib import Path
import runpy
import sys
contract = json.loads(sys.argv[1])
sys.path[:0] = contract['roots']
import carr_library
from bootstrap.vendor.cairn_extractors import hasher
from carr_library import search_index_cli
assert Path(carr_library.__file__).resolve() == Path(contract['product'])
assert Path(hasher.__file__).resolve() == Path(contract['hasher'])
assert Path(search_index_cli.__file__).resolve() == Path(contract['product']).parent / 'search_index_cli.py'
if contract['legacy_stdio']:
    sys.stdout.reconfigure(encoding='cp1252', errors='strict')
    sys.stderr.reconfigure(encoding='cp1252', errors='strict')
    assert sys.stdout.encoding == 'cp1252' and sys.stdout.errors == 'strict'
sys.argv = ['carr_library', 'search-index', *sys.argv[2:]]
runpy.run_module('carr_library', run_name='__main__')
"""


def invoke(root, *arguments, expected=0, legacy_stdio=False):
    product = Path(carr_library.__file__).resolve()
    extractor = Path(hasher.__file__).resolve()
    contract = dict(product=str(product), hasher=str(extractor), legacy_stdio=legacy_stdio,
        roots=list(dict.fromkeys((str(product.parent.parent), str(extractor.parents[3])))))
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", CHILD,
         json.dumps(contract, ensure_ascii=True), "--data-dir", str(root), *map(str, arguments)],
        cwd=root.parent, env=environment, capture_output=True, timeout=45)
    assert len(result.stdout) <= 2 * 1024**2 and len(result.stderr) <= 128 * 1024
    assert result.returncode == expected, (
        result.returncode, result.stdout[-4000:], result.stderr[-4000:])
    assert b"Traceback" not in result.stderr
    if legacy_stdio and expected == 0:
        assert result.stdout.decode("ascii"), "The exact JSON must survive a legacy console"
    return result


def report(root, workspace, operation, *arguments, **options):
    return json.loads(invoke(root, "--workspace", workspace, operation, *arguments, **options).stdout)


def finish(app, workspace, **options):
    for _ in range(20):
        status = app.index_search_scope(workspace, **options)
        if status.complete:
            return status
    raise AssertionError("Finite actual source preparation did not complete")


def originals(app):
    return {path.name: sha256(path.read_bytes()).hexdigest()
            for path in app.assets_dir.glob("*.txt")}


def seeded(tmp_path, *, pages=5):
    app = LibraryApp(tmp_path / "real CLI library")
    workspace = app.create_workspace("Selected CLI workspace")
    texts = tuple("Railway exact source segment " + str(i) + "." for i in range(pages))
    assert app.add_text(workspace, "Retained source", "\f".join(texts))["state"] == "complete"
    return app, workspace, texts


def test_actual_cli_checkpoints_reopen_and_query_every_selected_source(tmp_path):
    app, workspace, texts = seeded(tmp_path)
    other = app.create_workspace("Unselected CLI workspace")
    assert app.add_text(other, "Foreign source", "Railway must remain excluded.")["state"] == "complete"
    before = originals(app)
    checkpoints, generation = [], None
    for _ in range(4):
        arguments = ["--page-budget", "2"]
        if generation is not None:
            arguments.extend(("--generation", generation))
        value = report(app.root, workspace, "prepare", *arguments)
        assert value["operation"] == "prepare"
        if generation is not None:
            assert value["generation"] == generation
        generation = value["generation"]
        checkpoints.append(value)
        if value["complete"]:
            break
    assert [row["indexed_pages"] for row in checkpoints] == [2, 4, 5]
    assert [row["status"] for row in checkpoints] == ["partial", "partial", "complete"]
    assert all(row["total_pages"] == 5 for row in checkpoints)
    pages, cursor = [], None
    for _ in range(4):
        options = ["Railway", "--limit", "2", "--candidate-limit", "1"]
        if cursor is not None:
            options.extend(("--cursor", cursor))
        value = report(app.root, workspace, "query", *options)
        assert value["operation"] == "query" and value["workspace"] == workspace
        assert value["exhaustion"] == "matching_sources" and value["candidate_limit"] is None
        assert value["complete"] == (value["next_cursor"] is None)
        pages.append(value)
        cursor = value["next_cursor"]
        if cursor is None:
            break
    rows = [row for page in pages for row in page["results"]]
    assert len(rows) == 5 and {row["quote"] for row in rows} == set(texts)
    assert all(row["verified"] and row["workspace"] == workspace for row in rows)
    assert len(pages) == 3 and "Session-local" in pages[0]["quotation_handles"]
    assert originals(app) == before
    reopened = LibraryApp(app.root)
    assert reopened.search_indexed_page(workspace, "Railway").complete


def test_actual_cli_preserves_decoded_ukrainian_on_cp1252_redirected_stdout(tmp_path):
    app = LibraryApp(tmp_path / "library Україна")
    workspace = app.create_workspace("Джерела")
    raw = "Україна — точний збережений текст із незмінним оригіналом."
    assert app.add_text(workspace, "Українське джерело", raw)["state"] == "complete"
    before = originals(app)
    prepared = report(app.root, workspace, "prepare", legacy_stdio=True)
    assert prepared["complete"] and prepared["indexed_pages"] == 1
    process = invoke(app.root, "--workspace", workspace, "query", "Україна", legacy_stdio=True)
    assert b"\\u0423" in process.stdout and process.stdout.isascii()
    value = json.loads(process.stdout.decode("cp1252"))
    assert value["query"] == "Україна" and value["complete"]
    assert value["results"][0]["quote"] == raw
    assert value["results"][0]["title"] == "Українське джерело"
    assert value["results"][0]["verified"] and originals(app) == before


@pytest.mark.parametrize("change", ["query", "workspace", "collection", "presentation", "limit"])
def test_actual_cli_cursor_refuses_rebound_contract_without_partial_output(tmp_path, change):
    app, workspace, _ = seeded(tmp_path, pages=3)
    other = app.create_workspace("Other scope")
    collection = app.create_collection(workspace, "Different subset")
    finish(app, workspace)
    first = report(app.root, workspace, "query", "Railway", "--limit", "1")
    assert first["next_cursor"]
    chosen, query = (other if change == "workspace" else workspace), (
        "different" if change == "query" else "Railway")
    globals_ = ["--workspace", chosen]
    if change == "collection":
        globals_.extend(("--collection", collection))
    options = ["query", query, "--limit", "2" if change == "limit" else "1",
               "--cursor", first["next_cursor"]]
    if change == "presentation":
        options.extend(("--result-mode", "thematic"))
    result = invoke(app.root, *globals_, *options, expected=1)
    assert not result.stdout and result.stderr
    retried = report(app.root, workspace, "query", "Railway", "--limit", "1",
                     "--cursor", first["next_cursor"])
    assert len(retried["results"]) == 1 and retried["results"][0]["verified"]


def test_actual_cli_generation_binding_preserves_old_checkpoint_after_catalog_edit(tmp_path):
    app, workspace, _ = seeded(tmp_path)
    first = report(app.root, workspace, "prepare", "--page-budget", "2")
    path = app.root / "search-index" / first["generation"] / "index.sqlite3"
    original = path.read_bytes()
    with app.write(workspace) as db:
        db.execute("UPDATE catalog_work SET title=? WHERE workspace=?",
                   ("A genuinely different catalog selection", workspace))
    failed = invoke(app.root, "--workspace", workspace, "prepare", "--generation",
                    first["generation"], expected=1)
    assert not failed.stdout and b"between checkpoints" in failed.stderr
    assert path.read_bytes() == original
    assert len(tuple((app.root / "search-index").glob("*/index.sqlite3"))) == 1
    fresh = report(app.root, workspace, "prepare")
    assert fresh["complete"] and fresh["generation"] != first["generation"]


@pytest.mark.parametrize("globals_,options", [
    (("--timeout", "61"), ()),
    ((), ("--page-budget", "0")),
    ((), ("--character-budget", "5000001")),
    ((), ("--generation", "not-a-generation")),
])
def test_actual_cli_invalid_preparation_bounds_publish_no_index(tmp_path, globals_, options):
    app, workspace, _ = seeded(tmp_path)
    before = originals(app)
    result = invoke(app.root, "--workspace", workspace, *globals_, "prepare", *options, expected=1)
    assert not result.stdout and result.stderr
    assert not (app.root / "search-index").exists() and originals(app) == before


@pytest.mark.parametrize("missing", ["workspace", "library"])
def test_cli_refusals_never_create_an_implicit_library(tmp_path, missing):
    root = tmp_path / "must remain absent"
    args = [] if missing == "workspace" else ["--workspace", "not-created"]
    result = invoke(root, *args, "prepare", expected=2 if missing == "workspace" else 1)
    assert not root.exists() and not result.stdout
    assert result.stderr


def test_actual_cli_semantic_prepare_requires_explicit_model_without_lexical_substitution(tmp_path):
    app, workspace, _ = seeded(tmp_path)
    before = originals(app)
    result = invoke(app.root, "--workspace", workspace, "prepare", "--semantic", expected=1)
    assert not result.stdout and b"approved local semantic model" in result.stderr
    assert not (app.root / "search-index").exists() and originals(app) == before


@pytest.mark.parametrize("options", [
    ("reset",),
    ("--workspace", "not-a-reset-scope", "reset", "--confirm"),
    ("--title", "not-a-reset-filter", "reset", "--confirm"),
])
def test_cli_reset_requires_unambiguous_explicit_whole_folder_confirmation(tmp_path, options):
    app, workspace, _ = seeded(tmp_path)
    complete = finish(app, workspace)
    path = app.root / "search-index" / complete.generation / "index.sqlite3"
    before = path.read_bytes()
    result = invoke(app.root, *options, expected=2)
    assert not result.stdout and b"reset" in result.stderr
    assert path.read_bytes() == before


def test_actual_cli_reset_removes_only_known_derived_generations_then_rebuilds(tmp_path):
    app, workspace, texts = seeded(tmp_path)
    other = app.create_workspace("Second indexed scope")
    assert app.add_text(other, "Other source", "Railway second library.")["state"] == "complete"
    finish(app, workspace)
    finish(app, other)
    # A sentinel in the real cache namespace; this does not simulate embeddings.
    cache = app.root / "semantic-cache"
    cache.mkdir()
    separate = cache / "preserved.bin"
    separate.write_bytes(b"independent cache namespace sentinel")
    before, catalog = originals(app), app.database.read_bytes()
    result = json.loads(invoke(app.root, "reset", "--confirm").stdout)
    assert result["operation"] == "reset" and result["status"] == "complete"
    assert result["deleted_generations"] == 2 and result["deleted_files"] == 4
    assert result["deleted_bytes"] > 0
    assert not tuple((app.root / "search-index").glob("*/index.sqlite3"))
    assert originals(app) == before and app.database.read_bytes() == catalog
    assert separate.read_bytes() == b"independent cache namespace sentinel"
    unavailable = invoke(app.root, "--workspace", workspace, "query", "Railway", expected=1)
    assert not unavailable.stdout
    assert report(app.root, workspace, "prepare")["complete"]
    rows = report(app.root, workspace, "query", "Railway")["results"]
    assert {row["quote"] for row in rows} == set(texts)


def test_actual_cli_reset_preserves_unknown_content_and_original_generation(tmp_path):
    app, workspace, _ = seeded(tmp_path)
    complete = finish(app, workspace)
    generation = app.root / "search-index" / complete.generation
    unknown = generation / "user-file.txt"
    unknown.write_bytes(b"not an admitted derived artifact")
    before = (generation / "index.sqlite3").read_bytes()
    failed = invoke(app.root, "reset", "--confirm", expected=1)
    assert not failed.stdout and b"Unknown" in failed.stderr
    assert unknown.read_bytes() == b"not an admitted derived artifact"
    assert (generation / "index.sqlite3").read_bytes() == before
