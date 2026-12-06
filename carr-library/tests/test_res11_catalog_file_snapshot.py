"""Exercise the actual read-only catalog entry point on synthetic SQLite sources."""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search.literal import search_catalog_file, search_file


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def library(tmp_path):
    path = tmp_path / "synthetic.sqlite"
    with sqlite3.connect(path) as db:
        # Minimal production read-view columns; omit write-side constraints so
        # deliberately corrupt source identity can also be exercised.
        db.executescript("""
            CREATE TABLE workspace(id TEXT PRIMARY KEY);
            CREATE TABLE catalog_work(workspace TEXT,id TEXT,title TEXT);
            CREATE TABLE catalog_author(workspace TEXT,work TEXT,position INTEGER,name TEXT);
            CREATE TABLE catalog_edition(workspace TEXT,id TEXT,work TEXT,asset TEXT,
                language TEXT,edition TEXT,volume TEXT);
            CREATE TABLE catalog_collection(workspace TEXT,id TEXT,name TEXT,archived INTEGER);
            CREATE TABLE catalog_membership(workspace TEXT,collection TEXT,edition TEXT);
            CREATE TABLE active_page(id INTEGER PRIMARY KEY,workspace TEXT,edition TEXT,
                revision TEXT,asset TEXT,ordinal INTEGER,physical INTEGER,printed TEXT,
                verified INTEGER,raw TEXT,digest TEXT);
            INSERT INTO workspace VALUES('local'),('foreign');
            INSERT INTO catalog_collection VALUES
                ('local','chosen','Selected',0),('local','archived','Old',1),
                ('foreign','chosen','Foreign',0);
        """)
        for i in range(1, 521):
            eid = f"e{i:04d}"
            target = i == 520
            text = "common; До́каз archive." if target else "common distractor."
            asset = digest("asset " + eid)
            db.execute("INSERT INTO catalog_work VALUES(?,?,?)",
                       ("local", eid, "Selected history" if target else "Other"))
            db.execute("INSERT INTO catalog_author VALUES(?,?,?,?)",
                       ("local", eid, 0, "Автор" if target else "Other"))
            db.execute("INSERT INTO catalog_edition VALUES(?,?,?,?,?,?,?)",
                       ("local", eid, eid, asset, "uk" if target else "en",
                        "second" if target else "first", None))
            db.execute("INSERT INTO active_page VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (i, "local", eid, "r1", asset, 1, None, None, 0, text, digest(text)))
        db.execute("INSERT INTO catalog_membership VALUES('local','chosen','e0520')")
        db.execute("INSERT INTO catalog_work VALUES('foreign','e0520','Selected history')")
        db.execute("INSERT INTO catalog_edition VALUES(?,?,?,?,?,?,?)",
                   ("foreign", "e0520", "e0520", digest("foreign"), "uk", "second", None))
        db.execute("INSERT INTO catalog_membership VALUES('foreign','chosen','e0520')")
        text = "common; До́каз archive."
        db.execute("INSERT INTO active_page VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (521, "foreign", "e0520", "other", digest("foreign"),
                    1, None, None, 0, text, digest(text)))
    return path


@pytest.mark.parametrize("mode,query,expected", [
    ("phrase", "до́каз archive", ("До́каз archive",)),
    ("word", "archive", ("archive",)),
    ("terms", "archive common", ("common", "archive")),
    ("advanced", "archive AND common NOT distractor", ("common", "archive")),
    ("advanced", "До́каз NEAR/0 archive", ("До́каз", "archive")),
])
def test_large_catalog_file_search(library, mode, query, expected):
    before = library.read_bytes()
    hits = search_catalog_file(library, "local", query, mode=mode)
    assert len(hits) == 1
    hit = hits[0]
    assert (hit["workspace_id"], hit["edition_id"], hit["revision_id"]) == (
        "local", "e0520", "r1")
    raw = "common; До́каз archive."
    assert hit["raw_text_sha256"] == digest(raw)
    assert hit["asset_sha256"] == digest("asset e0520")
    assert hit["raw_quote"] == raw[hit["start"]:hit["end"]] == expected[0]
    assert tuple(raw[a:b] for a, b in hit["match_spans"]) == expected
    assert hit["locator_kind"] == "logical_segment"
    assert library.read_bytes() == before


@pytest.mark.parametrize("filters", [
    {"collection": "chosen"}, {"title": "Selected"}, {"author": "Автор"},
    {"language": "uk"}, {"edition": "second"}, {"edition_id": "e0520"},
    {"collection": "chosen", "title": "Selected", "author": "Автор",
     "language": "uk", "edition": "second", "edition_id": "e0520"},
])
def test_catalog_file_filters(library, filters):
    hits = search_catalog_file(library, "local", "common", **filters)
    assert [(h["workspace_id"], h["edition_id"]) for h in hits] == [("local", "e0520")]


def test_catalog_file_offset_preserves_global_order(library):
    hits = search_catalog_file(library, "local", "common", offset=515, limit=10)
    assert [h["edition_id"] for h in hits] == [f"e{i:04d}" for i in range(516, 521)]


@pytest.mark.parametrize("collection", [None, "chosen"])
def test_catalog_file_checks_asset_even_on_nonmatch(library, collection):
    with sqlite3.connect(library) as db:
        db.execute("UPDATE active_page SET asset=? WHERE id=1", (digest("wrong asset"),))
        # The small collection proves the integrity check independently of the
        # old 500-ID admission failure on the whole catalog.
        db.execute("INSERT INTO catalog_membership VALUES('local','chosen','e0001')")
    before = library.read_bytes()
    with pytest.raises(ValueError, match="asset differs"):
        search_catalog_file(library, "local", "archive", collection=collection)
    assert library.read_bytes() == before


@pytest.mark.parametrize("collection", ["unknown", "archived"])
def test_catalog_file_rejects_nonactive_collection(library, collection):
    with pytest.raises(ValueError, match="unknown or archived collection"):
        search_catalog_file(library, "local", "common", collection=collection)


def test_incompatible_filters_do_not_broaden_scope(library):
    assert search_catalog_file(library, "local", "common",
                               collection="chosen", language="en") == []


def test_explicit_id_route_remains_bounded(library):
    with pytest.raises(ValueError, match="invalid edition filter"):
        search_file(library, "local", "common",
                    edition_ids=[f"e{i:04d}" for i in range(1, 521)])
    with pytest.raises(ValueError, match="own snapshot"):
        search_catalog_file(library, "local", "common", edition_ids=["e0520"])
