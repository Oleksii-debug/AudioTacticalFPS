"""Actual approved MiniLM plus selected native-index API integration.

The focused Windows job prepares the exact existing model and runtime first.
This one case measures no language quality, relevance benchmark or corpus scale.
"""
from contextlib import closing
from hashlib import sha256, file_digest
import math
import os
from pathlib import Path
import sqlite3
import struct

import pytest

from carr_library.application import LibraryApp, _SearchBudget
from carr_library.semantic import OfflineSemanticRanker, verify_model_bundle
from carr_library.search import vector_index


def test_actual_approved_model_resumes_native_index_and_keeps_fresh_copy_authority(tmp_path):
    directory = os.environ.get("CARR_TEST_MODEL_DIR")
    if not directory:
        pytest.skip("Prepare the existing verified offline MiniLM bundle for this actual-runtime case.")
    model = verify_model_bundle(directory)
    def model_hashes():
        values = {}
        for path in model.iterdir():
            with path.open("rb") as stream:
                values[path.name] = file_digest(stream, "sha256").hexdigest()
        return values

    model_before = model_hashes()
    ranker = OfflineSemanticRanker(model, minimum_similarity=0.0)
    app = LibraryApp(tmp_path / "library", semantic_ranker=ranker)
    workspace = app.create_workspace("Actual model and native index")
    foreign = app.create_workspace("Excluded library")
    selected = app.create_collection(workspace, "Explicit selected scope")
    texts = (
        "Railway archives describe trains linking industrial towns.",
        "Railway archives also catalogue botanical surveys of mountain flowers.",
        "Railway archives preserve measurements of ancient ceramic vessels.",
    )
    imported = tuple(app.add_text(workspace, "Actual retained source " + str(number), text,
                                  collections=(selected,))
                     for number, text in enumerate(texts))
    app.add_text(workspace, "Outside selected collection", "Railway outside this collection.")
    app.add_text(foreign, "Outside selected library", "Railway outside this library.")
    original_bytes = {path.name: path.read_bytes() for path in app.assets_dir.iterdir()
                      if path.is_file()}
    first = app.index_search_scope(workspace, semantic=True, collection=selected, page_budget=1)
    assert first.status == "partial" and not first.complete
    assert first.indexed_pages == first.indexed_windows == 1 and first.total_pages == 3
    with pytest.raises(ValueError, match="completed integrity seal"):
        app.search_indexed_page(workspace, "Railway", mode="semantic", collection=selected)

    reopened = LibraryApp(app.root, semantic_ranker=ranker)
    second = reopened.index_search_scope(workspace, semantic=True, collection=selected, page_budget=1,
                                         expected_generation=first.generation)
    final = reopened.index_search_scope(workspace, semantic=True, collection=selected, page_budget=1,
                                        expected_generation=first.generation)
    assert second.indexed_pages == second.indexed_windows == 2 and not second.complete
    assert final.complete and final.status == "complete"
    assert final.generation == first.generation
    assert final.indexed_pages == final.indexed_windows == final.total_pages == 3

    path = reopened.root / "search-index" / final.generation / "index.sqlite3"
    native = vector_index.runtime_identity()
    before_index = sha256(path.read_bytes()).hexdigest()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        vector_index.load_extension(db, expected=native)
        packed = tuple(db.execute("SELECT rowid,embedding FROM vectors ORDER BY rowid"))
        source_count = db.execute("SELECT count(*) FROM source").fetchone()[0]
    assert len(packed) == source_count == 3
    assert all(type(raw) is bytes and len(raw) == 384 * 4 for _, raw in packed)

    # This is actual approved-model query inference. The independent scalar
    # oracle uses the exact stored float32 document vectors and independently
    # rounded query values, not a fake ranker or the native distance function.
    query, = ranker.embed_current(query="Railway", cache=reopened.semantic_cache)
    query32 = struct.unpack("<384f", struct.pack("<384f", *query))
    query_norm = math.sqrt(math.fsum(value * value for value in query32))
    expected = []
    for identity, raw in packed:
        vector = struct.unpack("<384f", raw)
        norm = math.sqrt(math.fsum(value * value for value in vector))
        distance = 1.0 - math.fsum(a * b for a, b in zip(query32, vector)) / (query_norm * norm)
        expected.append((identity, distance))
    expected.sort(key=lambda row: (row[1], row[0]))
    actual, pool_digest = vector_index.query_native(path, generation=final.generation,
        native=native, vector=query, limit=3, budget=_SearchBudget(60.0, lambda: False))
    assert [row[0] for row in actual] == [row[0] for row in expected]
    assert [row[1] for row in actual] == pytest.approx([row[1] for row in expected], abs=5e-6)
    assert len(pool_digest) == 64 and sha256(path.read_bytes()).hexdigest() == before_index

    first_page = reopened.search_indexed_page(workspace, "Railway", mode="semantic",
        collection=selected, limit=2, candidate_limit=3)
    assert first_page.next_cursor is not None and not first_page.complete
    second_page = reopened.search_indexed_page(workspace, "Railway", mode="semantic",
        collection=selected, limit=2, candidate_limit=3, cursor=first_page.next_cursor)
    assert second_page.complete and second_page.next_cursor is None
    assert all(page.exhaustion == "candidate_pool" and page.candidate_limit == 3
               for page in (first_page, second_page))
    results = first_page.results + second_page.results
    assert len(results) == 3 and {row.quote for row in results} == set(texts)
    assert all(row.verified for row in results)
    for row in results:
        assert reopened.copy(workspace, row.ref, row.revision, "quote") == row.quote
    assert ranker.cache_statistics["embedded_texts"] == 0
    assert {path.name: path.read_bytes() for path in app.assets_dir.iterdir()
            if path.is_file()} == original_bytes

    revoked = next(row for row in results if row.quote == texts[0])
    with reopened.catalog_transaction(workspace) as catalog:
        assert catalog.remove(selected, imported[0]["edition"])
    with pytest.raises(ValueError):
        reopened.copy(workspace, revoked.ref, revoked.revision, "quote")
    with pytest.raises(ValueError):
        reopened.search_indexed_page(workspace, "Railway", mode="semantic",
            collection=selected, limit=2, candidate_limit=3, cursor=first_page.next_cursor)
    assert verify_model_bundle(model) == model
    assert model_hashes() == model_before
