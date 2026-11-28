"""Long multilingual sources retain exact cluster boundaries without dict fanout."""
from hashlib import sha256
import random
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.search import literal
from carr_library.search.presentation import _reverse_offsets


def test_long_unicode_native_trigram_preserves_source_exact_spans():
    raw = 'Українська історія. Straße\t  архів.\n' * 3000 + 'Київський архів.'
    folded, starts, ends = literal._mapped(raw)
    assert isinstance(starts, literal._CompactOffsets)
    assert isinstance(ends, literal._CompactOffsets)
    # Bound offset storage itself independently of allocator/runtime RSS.
    assert starts.values.itemsize * len(starts.values) <= 4 * (len(folded) + 1)
    db = sqlite3.connect(':memory:')
    try:
        db.execute("CREATE VIRTUAL TABLE source USING fts5(text, tokenize='trigram case_sensitive 1')")
        db.execute('INSERT INTO source VALUES (?)', (folded,))
        for query, expected, count in [('STRASSE архів', 'Straße\t  архів', 3000),
                                       ('КИЇВСЬКИЙ АРХІВ', 'Київський архів', 1)]:
            needle = literal._fold(query)
            assert db.execute('SELECT rowid FROM source WHERE source MATCH ?',
                              ('"' + needle + '"',)).fetchall() == [(1,)]
            spans = list(literal._spans(folded, starts, ends, needle))
            assert len(spans) == count
            assert all(raw[a:b] == expected for a, b in spans)
    finally:
        db.close()


def test_compact_unicode_mapping_matches_existing_cluster_oracle(monkeypatch):
    rng = random.Random(762413)
    pieces = ['ї', 'і\u0308', 'é', 'e\u0301', 'ß', 'İ', '\r\n\t ', 'Ж',
              '中', '한', 'a\u0301\u0323', 'word', ' ', '👩\u200d🔬', '.']
    for _ in range(250):
        raw = 'Ж' + ''.join(rng.choice(pieces) for _ in range(rng.randrange(1, 90)))
        monkeypatch.setattr(literal, '_LONG_ASCII', len(raw) + 1)
        expected, starts, ends = literal._mapped(raw)
        monkeypatch.setattr(literal, '_LONG_ASCII', 1)
        actual, compact_starts, compact_ends = literal._mapped(raw)
        assert actual == expected
        assert dict(compact_starts.items()) == starts
        assert dict(compact_ends.items()) == ends
        for boundary in range(len(actual) + 1):
            assert (boundary in compact_starts) == (boundary in starts)
            assert (boundary in compact_ends) == (boundary in ends)


@pytest.mark.parametrize('query', ['s', 'i', '\u0308'])
def test_compact_mapping_does_not_accept_partial_casefold_or_combining_cluster(query):
    raw = 'Українська. ' * 6000 + 'ß İ ї.'
    folded, starts, ends = literal._mapped(raw)
    assert not list(literal._spans(folded, starts, ends, literal._fold(query)))


def test_long_unicode_mapping_cancels_during_cluster_scan():
    count = 0

    def check():
        nonlocal count
        count += 1
        if count == 8:
            raise TimeoutError('cancelled')

    with pytest.raises(TimeoutError, match='cancelled'):
        literal._mapped('Українська історія. ' * 10000, check)
    assert count == 8


def test_excerpt_reverse_map_keeps_compact_boundaries_and_cancellation():
    raw = 'Українська e\u0301 Straße. ' * 4000
    _, starts, ends = literal._mapped(raw)
    for offsets in (starts, ends):
        reverse = _reverse_offsets(offsets, len(raw), lambda: None)
        assert isinstance(reverse, literal._CompactOffsets)
        assert dict(reverse.items()) == {value: key for key, value in offsets.items()}
    with pytest.raises(TimeoutError, match='cancelled'):
        _reverse_offsets(starts, len(raw), lambda: (_ for _ in ()).throw(TimeoutError('cancelled')))


@pytest.mark.parametrize('result_mode', ['short', 'thematic'])
def test_real_app_long_unicode_copy_context_and_scope(tmp_path, result_mode):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Українські джерела')
    other = app.create_workspace('Окрема бібліотека')
    raw = 'Давній архів містив важливі документи.\n' * 2000 + 'Унікальний Київський запис.'
    imported = app.add_text(workspace, 'Український архів', raw, authors=('Тестовий автор',))
    assert imported['state'] == 'complete'
    hits = app.search(workspace, 'Унікальний Київський запис', result_mode=result_mode)
    assert len(hits) == 1
    hit = hits[0]
    assert 'Унікальний Київський запис' in hit.quote
    assert hit.quote in raw
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote
    context = app.context(workspace, hit.ref, hit.revision)
    assert context.page(0).quote == hit.quote
    assert context.page(0).raw_text == raw
    assert not app.search(other, 'Унікальний Київський запис')
    with pytest.raises(ValueError):
        app.copy(other, hit.ref, hit.revision, 'quote')
    # Searching and presenting a derivative must not rewrite retained originals.
    source = next((app.root / 'originals').iterdir())
    assert sha256(source.read_bytes()).digest() == sha256(raw.encode('utf-8')).digest()


# Exact current-owner mapper controls; no historical pagination API is used.
def _canonical_cluster_oracle(raw, check=lambda: None):
    """Independent token grouping and canonical boundary oracle."""
    import re
    import unicodedata

    def canonical(value):
        return re.sub(r"\s+", " ", unicodedata.normalize(
            "NFD", unicodedata.normalize("NFD", value).casefold()))

    check()
    clusters = []
    for match in re.finditer(r"\s+|[^\s]", raw):
        value = match.group()
        if (len(value) == 1 and unicodedata.category(value).startswith("M")
                and clusters and not clusters[-1][2].isspace()):
            start, _, previous = clusters[-1]
            clusters[-1] = (start, match.end(), previous + value)
        else:
            clusters.append((match.start(), match.end(), value))
    parts, starts, ends = [], {}, {}
    position = 0
    for start, end, value in clusters:
        folded = canonical(value)
        starts[position] = start
        parts.append(folded)
        position += len(folded)
        ends[position] = end
    check()
    folded = "".join(parts)
    assert folded == canonical(raw)
    return folded, starts, ends


def test_bulk_ascii_runs_match_all_boundaries():
    for code in range(128):
        assert bool(literal._ASCII_NONSPACE_RUN.fullmatch(chr(code))) == (not chr(code).isspace())
        raw = ("Ω" + ("AB" + chr(code) + "xy") * 3
               + " e\u0301\u0323 " + chr(code) + "\u0903 Ελληνικά")
        expected, starts, ends = _canonical_cluster_oracle(raw)
        actual, actual_starts, actual_ends = literal._mapped(raw)
        assert actual == expected
        assert dict(actual_starts.items()) == starts
        assert dict(actual_ends.items()) == ends
        for needle in ("ab", "xy", literal._fold("e\u0301\u0323")):
            assert tuple(literal._spans(actual, actual_starts, actual_ends, needle)) == tuple(
                literal._spans(expected, starts, ends, needle))


@pytest.mark.parametrize("length", [256, 65535, 65536, 65537])
def test_bulk_ascii_runs_keep_checkpoints_and_bounded_work(monkeypatch, length):
    import sys

    raw = "Ω" + "A" * (length - 1)
    expected, starts, ends = _canonical_cluster_oracle(raw)
    original_category = literal.ud.category
    category_calls = 0
    positions, part_counts = [], []

    def category(value):
        nonlocal category_calls
        category_calls += 1
        return original_category(value)

    def checked():
        # Observe actual production checkpoints. Compact pre-fold checks occur
        # before i exists; ordinary checkpoints keep their original raw offset.
        state = sys._getframe(1).f_locals
        positions.append(state.get("i"))
        if state.get("i") == length:
            part_counts.append(None if state["parts"] is None else len(state["parts"]))

    with monkeypatch.context() as patch:
        patch.setattr(literal.ud, "category", category)
        actual, actual_starts, actual_ends = literal._mapped(raw, checked)
    assert actual == expected
    assert dict(actual_starts.items()) == starts
    assert dict(actual_ends.items()) == ends
    initial = [None, None] if length >= 65536 else []
    assert positions == initial + list(range(0, length, 1024)) + [length]
    # Actual Unicode classification work grows with bounded runs, not every
    # ASCII letter. This is independent of platform speed or profiler overhead.
    assert category_calls <= (length + 1023) // 1024 + 2
    if length >= 65536:
        assert part_counts == [None]
    else:
        assert len(part_counts) == 1 and part_counts[0] <= (length + 1023) // 1024 + 1


@pytest.mark.parametrize("offset", [1022, 1023, 1024, 65534, 65535, 65536])
def test_bulk_ascii_runs_keep_mark_cluster_edges(offset):
    for mark in ("\u0301", "\u0903", "\u20dd"):
        raw = "Ω" + "A" * (offset - 1) + "e" + mark + " Tail."
        expected, starts, ends = _canonical_cluster_oracle(raw)
        actual, actual_starts, actual_ends = literal._mapped(raw)
        assert actual == expected
        assert dict(actual_starts.items()) == starts
        assert dict(actual_ends.items()) == ends
        position = len(literal._fold(raw[:offset]))
        assert actual_starts[position] == offset
        assert actual_ends[position + 2] == offset + 2
        assert position + 1 not in actual_starts
        assert position + 1 not in actual_ends


@pytest.mark.parametrize("length", [4096, 65537])
@pytest.mark.parametrize("fault", ["whole-fold", "interrupted", "timeout"])
def test_bulk_ascii_runs_keep_validation_and_stop(monkeypatch, length, fault):
    raw = "Ω" + "A" * (length - 3) + "e\u0301"
    assert len(raw) == length
    expected = _canonical_cluster_oracle(raw)[0]
    calls = 0
    original = (InterruptedError("exact bounded-run interruption") if fault == "interrupted"
                else TimeoutError("exact bounded-run deadline"))

    def checked():
        nonlocal calls
        calls += 1
        if calls == 4:
            raise original

    if fault == "whole-fold":
        actual_fold = literal._fold
        def changed(value):
            folded = actual_fold(value)
            return folded.replace("a", "b", 1) if value == raw else folded
        with monkeypatch.context() as patch:
            patch.setattr(literal, "_fold", changed)
            with pytest.raises(ValueError, match="unsupported normalization mapping"):
                literal._mapped(raw)
    else:
        with pytest.raises(type(original)) as caught:
            literal._mapped(raw, checked)
        assert caught.value is original and calls == 4
    # Refusal/cancellation does not retain a partial map for a later request.
    assert literal._mapped(raw)[0] == expected

@pytest.mark.parametrize('action', ['complete', 'source_mutation', 'cancelled', 'other_workspace'])
def test_ascii_runs_keep_current_pagination_source_authority_and_cleanup(tmp_path, monkeypatch, action):
    from contextlib import contextmanager

    app = LibraryApp(tmp_path / 'mapped-library')
    workspace = app.create_workspace('Exact current source')
    other = app.create_workspace('Outside this source')
    raws = ['A' * 1050 + f' UniqueNeedle segment {number:02d}. Ω e\u0301.\r\n'
            for number in range(1, 41)]
    text = '\f'.join(raws)
    imported = app.add_text(workspace, 'Mixed source', text)
    assert imported['state'] == 'complete'
    originals = list(app.assets_dir.glob('*.txt'))
    assert len(originals) == 1
    original = originals[0]
    data = original.read_bytes()
    assert data == text.encode('utf-8')
    readers, mapped_texts = [], []
    state = {'phase': 'first', 'armed': False, 'checks': 0}
    actual_read, actual_mapped = LibraryApp._search_read, literal._mapped

    @contextmanager
    def observed_read(self, *args, **kwargs):
        with actual_read(self, *args, **kwargs) as value:
            readers.append(value[0])
            yield value

    def observed_mapping(raw, check=lambda: None):
        mapped_texts.append(raw)
        if action == 'cancelled' and state['phase'] == 'second':
            state['armed'] = True
        return actual_mapped(raw, check)

    def stopped():
        state['checks'] += 1
        return state['armed']

    monkeypatch.setattr(LibraryApp, '_search_read', observed_read)
    monkeypatch.setattr(literal, '_mapped', observed_mapping)
    first = app.search_page(workspace, 'UniqueNeedle', limit=37, page_budget=41,
                            cancelled=stopped)
    assert len(first.results) == 37 and first.next_cursor
    assert first.scope_editions == 1 and first.scanned_segments <= 41
    assert all(row.quote == 'UniqueNeedle' and row.verified for row in first.results)
    before = dict(app._selections)
    assert [app._selections[row.ref].ordinal for row in first.results] == list(range(1, 38))
    state['phase'] = 'second'
    options = dict(cursor=first.next_cursor, limit=37, page_budget=41, cancelled=stopped)
    tail = None
    if action == 'source_mutation':
        changed = data.replace(b'UniqueNeedle', b'AlterdNeedle', 1)
        assert changed != data and len(changed) == len(data)
        original.write_bytes(changed)
        with pytest.raises(ValueError):
            app.search_page(workspace, 'UniqueNeedle', **options)
        assert original.read_bytes() == changed
        assert app._selections == before
    elif action == 'cancelled':
        with pytest.raises(TimeoutError, match='cancelled'):
            app.search_page(workspace, 'UniqueNeedle', **options)
        assert state['armed'] and state['checks'] > 0
        assert app._selections == before
        state.update(phase='recovery', armed=False)
        tail = app.search_page(workspace, 'UniqueNeedle', **options)
    elif action == 'other_workspace':
        with pytest.raises(ValueError):
            app.search_page(other, 'UniqueNeedle', **options)
        assert app._selections == before
    else:
        tail = app.search_page(workspace, 'UniqueNeedle', **options)
    if tail is not None:
        rows = first.results + tail.results
        assert len(tail.results) == 3 and tail.next_cursor is None
        assert tail.scope_editions == 1 and tail.scanned_segments <= 41
        assert all(row.quote == 'UniqueNeedle' and row.verified for row in tail.results)
        assert [app._selections[row.ref].ordinal for row in rows] == list(range(1, 41))
        assert len({(app._selections[row.ref].ordinal,
                     app._selections[row.ref].start,
                     app._selections[row.ref].end) for row in rows}) == 40
        assert app.copy(workspace, rows[-1].ref, rows[-1].revision, 'quote') == 'UniqueNeedle'
    if action != 'source_mutation':
        selected = first.results[0]
        assert app.copy(workspace, selected.ref, selected.revision, 'quote') == 'UniqueNeedle'
        assert app.context(workspace, selected.ref, selected.revision).page(0).raw_text == raws[0]
        with pytest.raises(ValueError):
            app.copy(other, selected.ref, selected.revision, 'quote')
        assert original.read_bytes() == data
    assert mapped_texts and all(raw in raws for raw in mapped_texts)
    assert len(readers) >= 2
    for db in readers:
        with pytest.raises(sqlite3.ProgrammingError, match='closed'):
            db.execute('SELECT 1')
