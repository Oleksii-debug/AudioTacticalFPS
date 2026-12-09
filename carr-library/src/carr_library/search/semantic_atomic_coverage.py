"""Unactivated P4 content-atom coverage; no labels, model loading or source mutation."""
from hashlib import sha256
import json
import re
from .question_terms import _WORD, _STOP
from .semantic_coverage import phrases
from .semantic_windows import SemanticCapacityExceeded

MAX_QUERY_TERMS = 25
MAX_SOURCE_SUPPORTS = 259
MATRIX_ROWS = 24
MATRIX_COLUMNS = 384
_HARD = frozenset(".?!;:\r\n")

def _content(text, *, source, check):
    if type(text) is not str or not text or len(text) > 200_000:
        raise ValueError("Invalid atomic coverage text.")
    phrases(text, source=source, check=check)
    result = []
    for match in re.finditer(_WORD, text):
        check()
        if match.group().casefold() not in _STOP or match.group().isupper():
            result.append(match)
    return result

def _hard_boundary(text, start, end):
    for i in range(start, end):
        char = text[i]
        if char in _HARD:
            if char in ".:" and 0 < i < len(text)-1 and text[i-1].isdecimal() and text[i+1].isdecimal():
                continue
            return True
    return False

def query_terms(text, *, check=lambda: None):
    result = tuple(dict.fromkeys(m.group() for m in _content(text, source=False, check=check)))
    if len(result) > MAX_QUERY_TERMS:
        raise SemanticCapacityExceeded("Atomic query term budget exceeded.")
    return result

def source_supports(text, *, check=lambda: None):
    words = _content(text, source=True, check=check)
    result, seen = [], set()
    def add(value):
        check()
        if value not in seen:
            seen.add(value)
            result.append(value)
        if len(result) > MAX_SOURCE_SUPPORTS:
            raise SemanticCapacityExceeded("Atomic source support budget exceeded.")
    for word in words:
        add(word.group())
    for first, second in zip(words, words[1:]):
        check()
        if not _hard_boundary(text, first.end(), second.start()):
            add(text[first.start():second.end()])
    return tuple(result)

def descriptor():
    return {"schema": "carr-semantic-atomic-coverage/1",
            "id": "exact-content-atoms-same-window-v1",
            "query": "all distinct exact existing content tokens",
            "source": "exact content unigrams and same-hard-clause adjacent-content bigrams",
            "hard_boundaries": sorted(_HARD), "decimal_period_colon_exception": True,
            "query_terms_max": MAX_QUERY_TERMS, "source_supports_max": MAX_SOURCE_SUPPORTS,
            "matrix_rows_max": MATRIX_ROWS, "matrix_columns_max": MATRIX_COLUMNS,
            "similarity_reduction": "numpy-einsum-f64-without-blas",
            "function_words_sha256": sha256(json.dumps([_WORD, sorted(_STOP)], ensure_ascii=False,
                separators=(",", ":")).encode()).hexdigest(),
            "production_activation": False}

def minimum_coverage(query_vectors, source_vectors, *, check=lambda: None):
    """Complete min/max coverage, including the legitimate25th query term."""
    if not query_vectors or not source_vectors:
        return None
    if len(query_vectors) > MAX_QUERY_TERMS or len(source_vectors) > MAX_SOURCE_SUPPORTS:
        raise SemanticCapacityExceeded("Atomic coverage matrix budget exceeded.")
    import numpy as np
    check()
    query = np.asarray(query_vectors, dtype=np.float64)
    source = np.asarray(source_vectors, dtype=np.float64)
    if (query.shape != (len(query_vectors),384) or source.shape != (len(source_vectors),384)
            or not np.isfinite(query).all() or not np.isfinite(source).all()):
        raise ValueError("Invalid atomic coverage vectors.")
    for array in (query, source):
        if not np.allclose(np.einsum("ij,ij->i",array,array,optimize=False),1.,rtol=1e-6,atol=1e-6):
            raise ValueError("Atomic vectors must already be unit normalized.")
    minima = []
    for offset in range(0,len(query_vectors),MATRIX_ROWS):
        check()
        matrix = np.einsum("ij,kj->ik",query[offset:offset+MATRIX_ROWS],source,optimize=False)
        minima.append(float(np.min(np.max(matrix,axis=1))))
        check()
    return min(minima)
