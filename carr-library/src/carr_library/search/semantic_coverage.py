"""Bounded same-window concept coverage for source discovery, never entailment.

A subject match cannot by itself substitute for every query concept. Existing
function words delimit overlapping content phrases; raw text inside each span
is retained. All query phrases must find a semantic neighbor in one candidate
window. Different windows cannot contribute different parts of a passing query.
Source phrases never cross explicit sentence or paragraph boundaries.
"""
from hashlib import sha256
import json
import re

from .question_terms import _STOP, _WORD
from .semantic_windows import SemanticCapacityExceeded


DEFAULT_CONCEPT_COVERAGE = .30
MAX_QUERY_PHRASES = 24
MAX_SOURCE_PHRASES = 384
MAX_CANDIDATE_WINDOWS = 4
PHRASE_BATCH_SIZE = 8
# Use search presentation's terminal-punctuation/blank-paragraph grammar, with
# CRLF blank paragraphs retained too. Single-letter initials are not terminal
# periods. This is not a language-aware sentence tokenizer: another spaced
# abbreviation can still end a source phrase. The
# source-only filter removes candidates; it never creates singleton substitutes
# or drops requirements from the query. A single wrapped newline stays internal.
_SOURCE_BREAK = re.compile(r'''[。！？\u2029]|(?:(?<!\b[^\W\d_])\.|[!?])["'”’»)]*(?:\s+|$)|\r?\n[ \t]*\r?\n''')


def validate_coverage(value):
    if value is not None and (type(value) not in (int, float) or not 0 <= value <= 1):
        raise ValueError('Invalid semantic concept coverage threshold.')


def protocol():
    return {'id': 'minilm-content-bigrams-source-boundaries-v2',
            'query_content_word_sizes': [2], 'source_content_word_sizes': [2, 3, 4],
            'single_content_word': 'retain the word',
            'internal_text': 'original contiguous substring; no reordered words',
            'source_phrase_boundary_pattern': _SOURCE_BREAK.pattern,
            'query_phrase_boundaries': 'unchanged; no query concept removed',
            'score': 'minimum query-phrase maximum source-phrase cosine in one window',
            'similarity_reduction': 'numpy-einsum-f64-without-blas',
            'max_query_phrases': MAX_QUERY_PHRASES,
            'max_source_phrases_per_window': MAX_SOURCE_PHRASES,
            'max_candidate_windows': MAX_CANDIDATE_WINDOWS,
            'phrase_batch_size': PHRASE_BATCH_SIZE,
            'function_words_sha256': sha256(json.dumps(
                [_WORD, sorted(_STOP)], ensure_ascii=False,
                separators=(',', ':')).encode('utf-8')).hexdigest()}


def phrases(text, *, source=False, check=lambda: None):
    if type(text) is not str or not text or len(text) > 200_000 or type(source) is not bool:
        raise ValueError('Invalid semantic coverage text.')
    words = []
    for match in re.finditer(_WORD, text):
        check()
        # Explicit uppercase labels are retained even if their spelling equals
        # a function word. Numbers and negations are absent from this stop list.
        if match.group().casefold() not in _STOP or match.group().isupper():
            words.append(match)
        if len(words) > (MAX_SOURCE_PHRASES if source else MAX_QUERY_PHRASES + 1):
            raise SemanticCapacityExceeded('Semantic concept phrase budget exceeded.')
    if not words:
        return ()
    if len(words) == 1:
        return (words[0].group(),)
    result, seen = [], set()
    for size in ((2, 3, 4) if source else (2,)):
        for i in range(len(words) - size + 1):
            check()
            phrase = text[words[i].start():words[i + size - 1].end()]
            if source and _SOURCE_BREAK.search(phrase):
                continue
            if phrase not in seen:
                seen.add(phrase)
                result.append(phrase)
            if len(result) > (MAX_SOURCE_PHRASES if source else MAX_QUERY_PHRASES):
                raise SemanticCapacityExceeded('Semantic concept phrase budget exceeded.')
    return tuple(result)


def covers(query_vectors, source_vectors, minimum, *, check=lambda: None):
    """Evaluate one window only, with bounded native linear algebra work."""
    validate_coverage(minimum)
    if minimum is None:
        raise ValueError('An explicit concept coverage threshold is required.')
    if not query_vectors or not source_vectors:
        return False
    if len(query_vectors) > MAX_QUERY_PHRASES or len(source_vectors) > MAX_SOURCE_PHRASES:
        raise SemanticCapacityExceeded('Semantic concept vector budget exceeded.')
    # Vectors have already passed the ordinary ranker's full token and unit
    # normalization/cache checks. Keep the matrix bounded to 24 by 384 scores.
    import numpy as np
    check()
    query = np.asarray(query_vectors, dtype=np.float64)
    source = np.asarray(source_vectors, dtype=np.float64)
    if (query.shape != (len(query_vectors), 384) or source.shape != (len(source_vectors), 384)
            or not np.isfinite(query).all() or not np.isfinite(source).all()):
        raise ValueError('Invalid semantic concept vectors.')
    # Avoid an unbounded BLAS thread pool for this small fixed matrix.
    scores = np.einsum('ij,kj->ik', query, source, optimize=False)
    check()
    return bool(np.all(np.max(scores, axis=1) >= minimum))
