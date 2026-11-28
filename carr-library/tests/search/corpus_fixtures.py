"""Actual SQLite/retained-source fixtures with an explicit model test boundary.

These deterministic vectors test coverage and orchestration, never MiniLM
quality. Real pinned-model and native-vector evaluations are separate gates.
"""
from contextlib import closing
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

from carr_library.application import LibraryApp
from carr_library.catalog.membership import Catalog
from carr_library.catalog.registration import Registration, register_batch
from carr_library.citations.text_attestation import CONFIG
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits
from carr_library.semantic import OfflineSemanticRanker
from carr_library.semantic_corpus import CorpusBudget
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION, Page, Storage
from tests.search.test_semantic_cache import CoverageTokenizer


TEST_BUDGET = CorpusBudget(max_entries=10_000, max_bytes=16 * 1024**2,
                          max_results=512, max_result_characters=2_000_000)


class CorpusTestEngine:
    def __init__(self):
        self.model = SimpleNamespace(tokenizer=CoverageTokenizer())
        self.calls = []

    def embed(self, texts, batch_size):
        self.calls.append(tuple(texts))
        for text in texts:
            relevant = any(word in text.casefold() for word in ('railway', 'rare', 'залізниц'))
            yield ((1.0, 0.0) if relevant else (0.0, 1.0)) + (0.0,) * 382


def make_app(tmp_path):
    ranker = object.__new__(OfflineSemanticRanker)
    ranker.tokenizer = CoverageTokenizer()
    ranker.engine = CorpusTestEngine()
    ranker.minimum_similarity = 0.3
    ranker.cache = None
    ranker.cache_statistics = {}
    app = LibraryApp(tmp_path / 'library', semantic_ranker=ranker)
    ResourceBroker.for_app(app.root).configure(ResourceLimits(
        cpu_slots=2, memory_bytes=2 * 1024**3, disk_bytes=2 * 1024**3,
        min_free_disk_bytes=8 * 1024**2))
    return app, ranker


def seed(app, workspace, texts, collection=None):
    """Publish real immutable revisions and retained bytes in input order."""
    editions = []
    prefix = uuid4().hex
    with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
        with storage.transaction():
            for number, raw in enumerate(texts):
                data = raw.encode('utf-8')
                digest = sha256(data).hexdigest()
                app.assets.retain(data, 'text/plain', digest)
                edition = prefix + '-' + str(number).zfill(8)
                revision, work = uuid4().hex, uuid4().hex
                title = 'Corpus source ' + str(number).zfill(8)
                register_batch(Catalog(storage.db, workspace), (Registration(work, edition,
                    dict(sha256=digest, size=len(data), mime='text/plain'), title=title,
                    authors=('Corpus fixture author',), language='uk',
                    collections=(collection,) if collection else ()),))
                storage.stage_revision(workspace, edition, revision, digest, CONFIG,
                                       tuple(Page(part) for part in raw.split('\f')))
                storage.db.execute('INSERT INTO source_metadata '
                    '(workspace,edition,revision,author,title,volume,edition_label) VALUES(?,?,?,?,?,?,?)',
                    (workspace, edition, revision, 'Corpus fixture author', title, None, None))
                editions.append(edition)
    return editions
