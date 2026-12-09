"""Offline MiniLM runtime and the existing scoped BM25/RRF window adapters.

The nine hashes below were sealed by packaging/model_bundle.py against the
publisher's exact Hugging Face revision. Loading never downloads anything.
Model scores rank source slices; they do not verify quotations or citations.
"""
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import hashlib
import importlib.metadata
from itertools import islice
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
from time import monotonic

from .search.semantic_windows import TOKEN_LIMIT, SemanticCapacityExceeded, search_windowed
from .search.thematic import Passage, search_active, _source_id, _close_owned
from .search.semantic_coverage import DEFAULT_CONCEPT_COVERAGE, validate_coverage

MODEL_NAME = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
APPROVED_MANIFEST = {
    'repo': 'Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q',
    'revision': 'faf4aa4225822f3bc6376869cb1164e8e3feedd0',
    'license': 'Apache-2.0',
    'hashes': {
        '.gitattributes': 'f7dedb2d755f02ca56e95bd4eaa8bc5588742f97d8537dc5294aa995bade538f',
        'README.md': 'c96c17d91a9e83ec840da5a517277f5164315bd765e21da4216a568008c4f74e',
        'config.json': 'c8ec081fdad2df991bf5abbf18418fec7a5cdaa421f60ffb060a30040b8c376f',
        'model_optimized.onnx': '634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99',
        'ort_config.json': '99881c45e073696289224931dd48694398bc6bcd1fe7cb7018bca1e0cc00e1fc',
        'special_tokens_map.json': '8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835',
        'tokenizer.json': 'fa685fc160bbdbab64058d4fc91b60e62d207e8dc60b9af5c002c5ab946ded00',
        'tokenizer_config.json': '0666eebf692422757e1dddf3c9fb1ded73ba3dc726c5828671fc89e45bf3609f',
        'unigram.json': 'da145b5e7700ae40f16691ec32a0b1fdc1ee3298db22a31ea55f57a966c4a65d',
    },
}


def verify_model_bundle(directory, manifest=None):
    """Authenticate the pinned bundle, including caller-provided manifest bytes.

    A supplied manifest cannot approve arbitrary hashes. It must exactly match
    this application's independently sealed publisher revision. As with the
    build-time helper, the bundle must live in a private quiescent directory.
    """
    with _verified_model_bundle(directory, manifest) as root:
        return root


@contextmanager
def _verified_model_bundle(directory, manifest):
    from .audio.jobs import file_identity, read_json, verified_reader

    if manifest is not None:
        if isinstance(manifest, (str, Path)):
            # Reuse the bounded local JSON snapshot reader: reject linked or
            # nonregular inputs and ambiguous keys before admitting any model.
            manifest = read_json(manifest, limit=64_000)
        if manifest != APPROVED_MANIFEST:
            raise ValueError('The model manifest is not the approved MiniLM revision.')
    root = Path(directory).absolute()
    if '..' in root.parts:
        raise ValueError('Model directory must not contain parent traversal.')
    for path in (*reversed(root.parents), root):
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError('Model directories must be local and unlinked.')
    hashes = APPROVED_MANIFEST['hashes']
    if {path.name for path in root.iterdir()} != set(hashes):
        raise ValueError('Missing or unexpected model files.')
    with ExitStack() as readers:
        for name, expected in hashes.items():
            path = root / name
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError('Model files must be regular files without links.')
            stream = readers.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != expected:
                raise ValueError('Model file SHA256 mismatch: ' + name)
        yield root
        if {path.name for path in root.iterdir()} != set(hashes):
            raise ValueError('The model inventory changed during initialization.')


def _unit(vector):
    vector = tuple(float(value) for value in islice(vector, 385))
    if len(vector) != 384 or not all(map(math.isfinite, vector)):
        raise ValueError('Invalid MiniLM embedding.')
    norm = math.hypot(*vector)
    if not norm or not math.isfinite(norm):
        raise ValueError('Invalid MiniLM embedding norm.')
    return tuple(value / norm for value in vector)


def validate_query_similarity(value):
    """Validate an optional whole-query gate, separately from per-hit admission."""
    if value is not None and (type(value) not in (int, float)
                              or not 0 <= value <= 1):
        raise ValueError('Invalid query similarity threshold.')


# Selected before independent qualification from the frozen calibration corpus.
# Run 48309094676 established the coarse stage; the uniform refinement to 0.435
# is reproduced in docs/acceptance/evidence/res11-query-floor-refinement-20261209/.
# This profile is a retrieval candidate; it is not answerability verification.
DEFAULT_QUERY_SIMILARITY = 0.435


@dataclass(frozen=True)
class SemanticAdmissionProfile:
    """Immutable numeric policy for one rank call, separate from source authority."""
    scope: str
    minimum_similarity: float
    minimum_query_similarity: float | None
    minimum_concept_coverage: float | None
    selection_sha256: str | None = None
    protocol_sha256: str | None = None

    def as_dict(self):
        return dict(schema='carr-semantic-admission-profile/1', scope=self.scope,
                    minimum_similarity=self.minimum_similarity,
                    minimum_query_similarity=self.minimum_query_similarity,
                    minimum_concept_coverage=self.minimum_concept_coverage,
                    selection_sha256=self.selection_sha256,
                    protocol_sha256=self.protocol_sha256)

    @property
    def identity(self):
        raw = json.dumps(self.as_dict(), sort_keys=True, ensure_ascii=False,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
        return hashlib.sha256(raw).hexdigest()


CATALOG_ADMISSION_PROFILE = SemanticAdmissionProfile(
    'catalog', .25, DEFAULT_QUERY_SIMILARITY, DEFAULT_CONCEPT_COVERAGE)
# Represent the already-frozen cfd7 P3 selected-source behavior through this
# immutable API. At its fixed hit floor .25, query .25 is exactly P3's existing
# no-eligible-hit fastpath; it is not a separately fitted query threshold.
# This equivalence does not extend to old P3 diagnostic hit-floor overrides.
# The original fe0/ac72 development choice retains36/36 positives and admits
# 53/348 negatives. Ordinary replay and independent qualification are required.
SELECTED_EDITION_ADMISSION_PROFILE = SemanticAdmissionProfile(
    'selected_edition', .25, .25, .21,
    'ac72d67b4532d0af289e13c8d4df74f7ba04c1fef27f27bf381382bf979aae6b',
    'fe0cda91ed4770dca10691ac2839adabb6c2fcb32cd50a0470ba8ab068a0eda2')


def admission_policy_catalog():
    """Describe committed policies without constructing or loading a model."""
    return {profile.scope: {'identity': profile.identity, 'profile': profile.as_dict()}
            for profile in (CATALOG_ADMISSION_PROFILE, SELECTED_EDITION_ADMISSION_PROFILE)}


def cosine_scores(query_vector, keys, document_vectors):
    """The unchanged normalized dot product, separated for calibration observation."""
    return [(key, math.fsum(a * b for a, b in zip(query_vector, vector)))
            for key, vector in zip(keys, document_vectors)]


class OfflineSemanticRanker:
    """Pinned FastEmbed CPU inference, with complete token coverage checks."""
    def __init__(self, directory, manifest=None, *, minimum_similarity=0.25,
                 minimum_query_similarity=DEFAULT_QUERY_SIMILARITY,
                 minimum_concept_coverage=DEFAULT_CONCEPT_COVERAGE):
        if (type(minimum_similarity) not in (int, float)
                or not 0 <= minimum_similarity <= 1):
            raise ValueError('Invalid similarity threshold.')
        validate_query_similarity(minimum_query_similarity)
        validate_coverage(minimum_concept_coverage)
        with _verified_model_bundle(directory, manifest) as root:
            if importlib.metadata.version('fastembed') != '0.9.1':
                raise ValueError('This model runtime requires the pinned FastEmbed 0.9.1.')
            from .offline_policy import disable_native_telemetry
            disable_native_telemetry()
            from fastembed import TextEmbedding
            from fastembed.common.preprocessor_utils import load_tokenizer
            # Build the native graph before retaining the second, untruncated
            # tokenizer. This avoids holding both vocabulary tables during
            # ONNX graph-initialization peak allocations; inference is unchanged.
            self.engine = TextEmbedding(model_name=MODEL_NAME, specific_model_path=str(root),
                                        local_files_only=True, providers=['CPUExecutionProvider'],
                                        threads=2)
            self.tokenizer, _ = load_tokenizer(root)
            self.tokenizer.no_truncation()
            self.tokenizer.no_padding()
        self.minimum_similarity = float(minimum_similarity)
        self.minimum_query_similarity = minimum_query_similarity
        self.minimum_concept_coverage = minimum_concept_coverage
        self.directory = root
        self.cache = None
        self.cache_statistics = {}

    def bind_cache(self, library_directory, *, budget=None):
        """Bind a cache for a dedicated direct ranker, outside LibraryApp."""
        self.cache = self.cache_for(library_directory, budget=budget)

    def cache_for(self, library_directory, *, budget=None):
        """Create a private per-library cache without mutating a shared engine.

        Binding creates no files and changes no source authorization. Each rank
        still checks the current token coverage and only returns supplied keys.
        """
        from .semantic_cache import EmbeddingCache, model_identity
        return EmbeddingCache(Path(library_directory) / 'semantic-cache',
                              model_identity(APPROVED_MANIFEST), budget=budget)

    def __call__(self, query, candidates, *, selected_edition_id=None):
        selection = {} if selected_edition_id is None else {'selected_edition_id': selected_edition_id}
        return self.rank(query, candidates, **selection)

    def admission_profile(self, *, selected_edition_id=None):
        """Return this call's policy; an edition ID does not grant source access."""
        if selected_edition_id is not None:
            from .search.thematic import _validate_selected_edition
            _validate_selected_edition(selected_edition_id)
            return SELECTED_EDITION_ADMISSION_PROFILE
        hit_floor = self.minimum_similarity
        if type(hit_floor) not in (int, float) or not 0 <= hit_floor <= 1:
            raise ValueError('Invalid similarity threshold.')
        query_floor = getattr(self, 'minimum_query_similarity', None)
        coverage_floor = getattr(self, 'minimum_concept_coverage', None)
        validate_query_similarity(query_floor)
        validate_coverage(coverage_floor)
        return SemanticAdmissionProfile('catalog', float(hit_floor), query_floor, coverage_floor)

    def rank(self, query, candidates, *, cancelled=lambda: False, timeout=60.0, cache=None,
             selected_edition_id=None):
        if selected_edition_id is not None:
            from .search.thematic import _validate_selected_edition
            _validate_selected_edition(selected_edition_id)
        if not callable(cancelled) or type(timeout) not in (int, float) or not 0 < timeout <= 60:
            raise ValueError('Invalid semantic runtime budget.')
        query_floor = getattr(self, 'minimum_query_similarity', None)
        validate_query_similarity(query_floor)
        coverage_floor = getattr(self, 'minimum_concept_coverage', None)
        validate_coverage(coverage_floor)
        deadline = monotonic() + timeout
        latched = False

        def check():
            nonlocal latched
            latched = latched or cancelled() or monotonic() >= deadline
            if latched:
                raise TimeoutError('Semantic search cancelled or timed out.')

        check()
        bounded = []
        for candidate in candidates:
            check()
            if len(bounded) >= 500:
                raise SemanticCapacityExceeded('Semantic candidate budget exceeded.')
            bounded.append(candidate)
        candidates = tuple(bounded)
        check()
        keys = [key for key, _ in candidates]
        if selected_edition_id is not None:
            # Selection is per call and never inferred from candidate count.
            # Only canonical, same-workspace locators can carry this intent;
            # cache membership cannot supply or widen the selected authority.
            if any(not isinstance(key, tuple) or len(key) != 4
                   or any(not _source_id(value) or len(value) > 256 for value in key)
                   or key[1] != selected_edition_id or key[0] != keys[0][0] for key in keys):
                raise ValueError('Semantic locators differ from the selected edition scope.')
        if len(set(keys)) != len(keys):
            raise ValueError('Duplicate semantic locator.')
        if not candidates:
            return []
        # Resolve only after the explicit identity and every supplied locator
        # agree. The immutable call-local policy never changes a shared ranker.
        profile = self.admission_profile(selected_edition_id=selected_edition_id)
        query_floor, coverage_floor = profile.minimum_query_similarity, profile.minimum_concept_coverage
        hit_floor = profile.minimum_similarity
        texts = [query, *(text for _, text in candidates)]
        runtime_tokenizer = self.engine.model.tokenizer
        def validate_text(text):
            check()
            if not isinstance(text, str) or not text or len(text) > 200_000:
                raise ValueError('Invalid semantic source text.')
            if self.tokenizer.truncation is not None or self.tokenizer.padding is not None:
                raise ValueError('Untruncated semantic coverage tokenizer required.')
            complete = self.tokenizer.encode(text, add_special_tokens=True)
            if self.tokenizer.truncation is not None or self.tokenizer.padding is not None:
                raise ValueError('Untruncated semantic coverage tokenizer required.')
            complete_ids = complete.ids
            if complete.overflowing:
                raise ValueError('Semantic text exceeds complete token budget.')
            if len(complete_ids) > TOKEN_LIMIT:
                raise SemanticCapacityExceeded('Semantic text exceeds complete token budget.')
            if not complete_ids or any(type(token) is not int or token < 0 for token in complete_ids):
                raise ValueError('Invalid semantic coverage token IDs.')
            actual = runtime_tokenizer.encode(text, add_special_tokens=True)
            actual_ids, mask = actual.ids, actual.attention_mask
            # zip alone silently ignores surplus values. Only binary integer
            # attention masks and one contiguous active region are valid here.
            if (actual.overflowing or not len(actual_ids) == len(mask) <= TOKEN_LIMIT
                    or any(type(token) is not int or token < 0 for token in actual_ids)
                    or any(type(active) is not int or active not in (0, 1) for active in mask)):
                raise ValueError('Invalid runtime tokenizer encoding.')
            ids = [token for token, active in zip(actual_ids, mask) if active]
            if ids != complete_ids:
                raise ValueError('Runtime tokenizer changed or truncated source text.')
            first = mask.index(1)
            if mask[first:first + len(ids)] != [1] * len(ids):
                raise ValueError('Runtime attention mask splits active source tokens.')
        for text in texts:
            validate_text(text)
        # Cache keys include the exact model/preprocessor, current source text
        # and workspace/revision/window. Authorization and complete token checks
        # above are never replaced by cache membership.
        cache = cache if cache is not None else getattr(self, 'cache', None)
        identities = []
        cached = {}
        if cache is not None:
            from .semantic_cache import model_identity
            # Reuse donor #208: the selected cache cannot authorize a different
            # model/runtime/preprocessing namespace. Do not touch foreign data.
            if cache.model != model_identity(APPROVED_MANIFEST):
                cache = None
        if cache is not None:
            from .semantic_cache import content_identity
            identities = [content_identity(cache.model, query)]
            identities.extend(content_identity(cache.model, text, key) for key, text in candidates)
            check()
            cached = cache.get_many(identities)
            check()
        embeddings = [cached.get(identity) for identity in identities] if identities else [None] * len(texts)
        missing = [i for i, vector in enumerate(embeddings) if vector is None]
        self.cache_statistics = {'hits': len(texts) - len(missing), 'misses': len(missing),
                                 'embedded_texts': 0, 'available': bool(cache and cache.available)}
        # Native embedding batches remain bounded. Cancellation is checked on
        # both sides of each native batch; an in-flight CPU call is cooperative.
        for start in range(0, len(missing), 16):
            indices = missing[start:start + 16]
            check()
            batch = []
            for vector in self.engine.embed([texts[i] for i in indices], batch_size=16):
                check()
                if len(batch) >= len(indices):
                    raise ValueError('Semantic embedding count mismatch.')
                batch.append(vector)
            check()
            if len(batch) != len(indices):
                raise ValueError('Semantic embedding count mismatch.')
            normalized = tuple(_unit(vector) for vector in batch)
            for i, vector in zip(indices, normalized):
                embeddings[i] = vector
            self.cache_statistics['embedded_texts'] += len(indices)
            if cache is not None:
                check()
        if cache is not None and missing:
            # Keep native batches unchanged. These already-retained vectors form
            # at most 501 entries, below the 512-entry cache API bound. Persist one
            # complete group rather than opening a durable SQLite transaction
            # for each 16-vector native batch. Cancelled groups remain disposable.
            check()
            cache.put_many({identities[i]: embeddings[i] for i in missing})
            check()
            self.cache_statistics['available'] = cache.available
        query_vector, *document_vectors = embeddings
        scored = cosine_scores(query_vector, keys, document_vectors)
        check()
        # A low-scoring unrelated query can otherwise return many weak hits.
        # Require one anchor in this authorized source scope when an independently
        # calibrated floor is selected. Once admitted, retain the original
        # per-document cutoff and ordering, including weaker cross-language hits.
        # Unlike prominence, this does not depend on the median or number of
        # unrelated documents. It is still a retrieval heuristic, not entailment.
        if query_floor is not None and max(score for _, score in scored) < query_floor:
            check()
            return []
        if self._requires_admission(profile):
            from .search.semantic_coverage import (MAX_CANDIDATE_WINDOWS, PHRASE_BATCH_SIZE,
                                                   covers, phrases)

            def phrase_vectors(parts, locator=None):
                # The exact original window locator plus exact phrase text is a
                # separate cache key. Reuse never grants source authorization.
                for part in parts:
                    validate_text(part)
                identifiers = []
                existing = {}
                if cache is not None:
                    from .semantic_cache import content_identity
                    identifiers = [content_identity(cache.model, part, locator) for part in parts]
                    check()
                    existing = cache.get_many(identifiers)
                    check()
                vectors = ([existing.get(identity) for identity in identifiers]
                           if identifiers else [None] * len(parts))
                missing = [i for i, vector in enumerate(vectors) if vector is None]
                self.cache_statistics['hits'] += len(parts) - len(missing)
                self.cache_statistics['misses'] += len(missing)
                for start in range(0, len(missing), PHRASE_BATCH_SIZE):
                    indices = missing[start:start + PHRASE_BATCH_SIZE]
                    check()
                    batch = []
                    for vector in self.engine.embed([parts[i] for i in indices],
                                                    batch_size=PHRASE_BATCH_SIZE):
                        check()
                        if len(batch) >= len(indices):
                            raise ValueError('Semantic embedding count mismatch.')
                        batch.append(vector)
                    check()
                    if len(batch) != len(indices):
                        raise ValueError('Semantic embedding count mismatch.')
                    normalized = tuple(_unit(vector) for vector in batch)
                    for i, vector in zip(indices, normalized):
                        vectors[i] = vector
                    self.cache_statistics['embedded_texts'] += len(indices)
                    if cache is not None:
                        check()
                if cache is not None and missing:
                    # A query has at most 24 phrases and one source window 384.
                    # Flush this group before coverage or the next window; never
                    # retain a combined pool across the four candidate windows.
                    check()
                    cache.put_many({identifiers[i]: vectors[i] for i in missing})
                    check()
                    self.cache_statistics['available'] = cache.available
                return vectors

            admitted = self._admit_coverage(
                profile, query, scored, dict(zip(keys, texts[1:])), phrase_vectors, check=check)
            check()
            if not admitted:
                return []
        # Similarity is a retrieval heuristic, never a probability or source
        # verification. Existing BM25/RRF supplies the lexical fallback.
        prominence = getattr(self, 'minimum_prominence', None)
        if prominence is not None:
            from .search.semantic_prominence import passes_prominence
            if not passes_prominence((score for _, score in scored), prominence):
                check()
                return []
            check()
        return [key for key, score in sorted(scored, key=lambda pair: (-pair[1], pair[0]))
                if score >= hit_floor]


    def _requires_admission(self, profile):
        """Historical P3/P4 predicate; joint candidates declare their own gate."""
        return profile.minimum_concept_coverage is not None

    def _admit_coverage(self, profile, query, scored, by_key, phrase_vectors, *, check):
        """Historical P3 coverage; candidate subclasses supply a separate policy."""
        from .search.semantic_coverage import MAX_CANDIDATE_WINDOWS, covers, phrases

        query_parts = phrases(query, check=check)
        if not query_parts:
            return False
        query_concepts = phrase_vectors(query_parts)
        query_floor = profile.minimum_query_similarity
        anchor_floor = profile.minimum_similarity if query_floor is None else query_floor
        anchors = [(key, score) for key, score in sorted(scored, key=lambda pair: (-pair[1], pair[0]))
                   if score >= anchor_floor][:MAX_CANDIDATE_WINDOWS]
        admitted = False
        for key, _ in anchors:
            check()
            source_parts = phrases(by_key[key], source=True, check=check)
            if source_parts and covers(query_concepts, phrase_vectors(source_parts, key),
                                      profile.minimum_concept_coverage, check=check):
                admitted = True
                break
        return admitted


def search_snapshot(db, workspace, allowed, query, ranker, *, limit=100,
                    timeout=60.0, cancelled=lambda: False, on_status=None, cache=None,
                    ranking='diverse', selected_edition_id=None):
    """Read active pages and rank windows inside the caller's authorized snapshot."""
    from .search.ranking import validate_ranking
    validate_ranking(ranking)
    if (not db.in_transaction or db.execute('PRAGMA read_uncommitted').fetchone()[0]
            or not _source_id(workspace) or len(workspace) > 256
            or not isinstance(allowed, dict) or len(allowed) > 500
            or any(not _source_id(value) or len(value) > 256
                   for pair in allowed.items() for value in pair)
            or not isinstance(ranker, OfflineSemanticRanker)
            or type(limit) is not int or not 1 <= limit <= 100
            or type(timeout) not in (int, float) or not 0 < timeout <= 60
            or not callable(cancelled)
            or (on_status is not None and not callable(on_status))):
        raise ValueError('An authorized snapshot and bounded semantic scope are required.')
    from .citations.anchors import Locator

    # Keep the admitted scope fixed even when a progress/cancel callback changes
    # the caller's mapping during native search or lexical fallback.
    allowed = dict(allowed)
    if selected_edition_id is not None:
        from .search.thematic import _validate_selected_edition
        _validate_selected_edition(selected_edition_id, allowed)
    selection = {} if selected_edition_id is None else {'selected_edition_id': selected_edition_id}
    deadline = monotonic() + timeout
    latched = False

    def stopped():
        nonlocal latched
        latched = latched or cancelled() or monotonic() >= deadline
        return latched

    def check():
        if stopped():
            raise TimeoutError('Semantic search cancelled or timed out.')

    def remaining():
        check()
        value = deadline - monotonic()
        if value <= 0:
            raise TimeoutError('Semantic search cancelled or timed out.')
        # Repeated coarse clock ticks may round subtraction above the limit.
        return min(timeout, value)

    def fallback(reason):
        check()
        if on_status is not None:
            on_status('The local model\'s text limit was reached. Keyword search used. '
                      'Shorten the query or narrow the source filters to use the local model.')
        hits = search_active(db, workspace, allowed, query, limit=limit,
                             timeout=remaining(), cancelled=stopped, ranking=ranking, **selection)
        for hit in hits:
            hit['reason'] = 'Semantic window limit reached; using lexical thematic search. ' + reason
        check()
        return hits

    check()
    if not allowed:
        return []
    placeholders = ','.join('?' for _ in allowed)
    # Same aggregate character ceiling as the existing semantic-window and
    # thematic engines. Reject oversized SQLite values before Python transfer.
    max_chars = 10_000_000
    cursor = db.execute('SELECT id,workspace,edition,revision,asset,ordinal,physical,printed,'
                        "verified,CASE WHEN typeof(raw)='text' AND length(CAST(raw AS BLOB)) <= ? "
                        'THEN raw END,digest FROM active_page WHERE workspace=? AND edition IN ('
                        + placeholders + ') ORDER BY edition,ordinal,id', (max_chars * 4, workspace, *allowed))
    passages, metadata, seen_page_ids = [], {}, set()
    size = 0
    too_many = False
    primary = None
    try:
        for count, row in enumerate(cursor, 1):
            check()
            if count > 20000:
                raise ValueError('Active semantic source row budget exceeded.')
            page_id, ws, edition, revision, asset, ordinal, physical, printed, verified, raw, raw_hash = row
            if (ws != workspace or edition not in allowed
                    or not _source_id(revision) or len(revision) > 256
                    or type(page_id) is not int or page_id < 1
                    or type(ordinal) is not int or ordinal < 1 or type(verified) is not int
                    or verified not in (0, 1)
                    or (physical is not None and (type(physical) is not int or physical < 1))
                    or (physical is None and (printed is not None or verified))
                    or (verified and (not isinstance(printed, str) or not printed.strip()))
                    or not isinstance(asset, str) or not re.fullmatch('[0-9a-f]{64}', asset)
                    or not isinstance(raw, str) or '\x00' in raw):
                raise ValueError('Invalid active semantic source identity or digest.')
            locator = Locator.from_persisted('logical_segment' if physical is None else 'physical_page',
                    ordinal if physical is None else physical, printed, bool(verified))
            if page_id in seen_page_ids:
                raise ValueError('Duplicate active semantic page identity.')
            seen_page_ids.add(page_id)
            size += len(raw)
            if size > max_chars:
                raise ValueError('Active semantic source character budget exceeded.')
            if hashlib.sha256(raw.encode('utf-8')).hexdigest() != raw_hash:
                raise ValueError('Invalid active semantic source identity or digest.')
            if not raw:
                continue
            if len(passages) >= 500:
                too_many = True
                continue
            key = str(page_id)
            metadata[key] = (page_id, asset, printed if locator.has_verified_printed_label else None,
                             locator.has_verified_printed_label)
            passages.append(Passage(ws, allowed[edition], edition, revision, key, physical,
                                    0, len(raw), raw, raw_hash, ordinal if physical is None else None))
    except BaseException as exc:
        primary = exc
        raise
    finally:
        _close_owned(cursor, primary, 'semantic source cursor')
    check()
    if too_many:
        return fallback('More than 500 active source pages.')

    def rank(query, candidates, *, selected_edition_id=None):
        check()
        options = {'cache': cache} if cache is not None else {}
        if selected_edition_id is not None:
            options['selected_edition_id'] = selected_edition_id
        return ranker.rank(query, candidates, cancelled=stopped, timeout=remaining(), **options)

    try:
        hits = search_windowed(workspace, passages, query, tokenizer=ranker.tokenizer,
                               semantic_ranker=rank, limit=limit, timeout=remaining(),
                               cancelled=stopped, ranking=ranking, **selection)
    except SemanticCapacityExceeded as exc:
        return fallback(str(exc))
    except sqlite3.OperationalError as exc:
        # Do not call a potentially failing cancellation callback after a
        # native error. Translate only an interrupt of an already latched stop.
        if latched and getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_INTERRUPT:
            raise TimeoutError('Semantic search cancelled or timed out.') from exc
        raise
    # Diagnostic only, after fusion, source deduplication and diversification.
    # The prefix membership and exact source records remain unchanged. Do not
    # apply this to a lexical-only result or a model capacity fallback.
    numeric_cutoff = getattr(ranker, 'diagnostic_numeric_cutoff', None)
    if numeric_cutoff is not None and hits and hits[0]['reason'].startswith('hybrid'):
        from .search.semantic_numeric import prefer_numeric_evidence
        hits = prefer_numeric_evidence(query, hits, cutoff=numeric_cutoff, check=check)
    for hit in hits:
        page_id, asset, printed, verified = metadata[hit['parent_passage_id']]
        hit.update(workspace_id=workspace, page_id=page_id, asset_sha256=asset,
                   locator_kind='logical_segment' if hit['physical_index'] is None else 'physical_page',
                   segment_index=hit.get('segment_index'), printed_label=printed,
                   printed_label_verified=verified, raw_text_sha256=hit['page_sha256'])
        if hit['reason'].startswith('hybrid'):
            hit['reason'] = 'Local multilingual MiniLM and BM25 (RRF); quotation verification is separate.'
    check()
    return hits
