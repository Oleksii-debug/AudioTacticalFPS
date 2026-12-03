"""Synthetic citations: strict identity/geometry and historical restore."""
from dataclasses import asdict, replace
import json
import sqlite3

import pytest
from carr_library.citations.anchors import Identity, Locator, Metadata, digest, make_anchor, resolve, resolve_span
from carr_library.research.span_snapshot import seal_span, restore_span

I = Identity('бібліотека-1', 'видання-1', 'a' * 64, 'ревізія-1')
M = Metadata('Štefan', 'Історія cafe\u0301', edition='II')
L = Locator('physical_page', 1, 'iv', True)


def anchor(raw='я', locator=L, identity=I):
    return make_anchor(identity, locator, raw, 0, len(raw), M, text_verified=True)


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


@pytest.mark.parametrize('field', ['workspace', 'edition_id', 'revision'])
@pytest.mark.parametrize('value', ['bad\x00id', 'bad\ud800id'])
def test_invalid_identity_is_rejected(field, value):
    with pytest.raises(ValueError):
        replace(I, **{field: value})


@pytest.mark.parametrize('bad_digest', [None, 42, b'a' * 64, ['a'] * 64])
def test_nontext_digest_is_value_error(bad_digest):
    with pytest.raises(ValueError):
        replace(I, asset_sha256=bad_digest)


@pytest.mark.parametrize('bad_length', [True, 1.0])
def test_equal_but_noninteger_length_rejected(bad_length):
    a = replace(anchor(), raw_length=bad_length)
    with pytest.raises(ValueError):
        resolve(a, I, L, 'я')


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('bad_length', [True, 1.0])
def test_saved_noninteger_length_never_reaches_historical_callbacks(legacy, bad_length):
    item = asdict(replace(anchor(), raw_length=bad_length))
    payload = canonical(item if legacy else {'version': 1, 'anchors': [item]})
    calls = []
    def load(i, p):
        calls.append('load')
        return i, p, 'я', True
    def attest(*_):
        calls.append('attest')
        return True
    with pytest.raises(ValueError):
        restore_span(I.workspace, payload, digest(payload), load, attest)
    assert calls == []


@pytest.mark.parametrize('changes', [{'start': False}, {'end': 1.0}, {'raw_length': 0}])
def test_span_geometry_checked_before_loading(changes):
    bad = replace(anchor(), **changes)
    calls = []
    def load(i, p):
        calls.append('load')
        return i, p, 'я', True
    with pytest.raises(ValueError):
        resolve_span([bad], load)
    assert calls == []


def test_noncontiguous_span_never_attests_metadata():
    calls = []
    a = anchor('first')
    b = anchor('second', Locator('physical_page', 3))
    def attest(*_):
        calls.append('attest')
        return True
    def load(i, p):
        calls.append('load')
        return i, p, 'first' if p.index == 1 else 'second', True
    with pytest.raises(ValueError):
        seal_span(I.workspace, [a, b], load, attest)
    assert calls == []


@pytest.mark.parametrize('raw', ['я', 'cafe\u0301', 'železnica', 'العربية', '🙂\nΚόσμος'])
def test_exact_unicode_source_and_integer_geometry(raw):
    a = anchor(raw)
    assert type(a.raw_length) is int
    assert a.raw_length == len(raw)
    assert resolve(a, I, L, raw) == raw


@pytest.mark.parametrize('legacy', [True, False])
def test_sqlite_historical_roundtrip_preserves_scope_labels_and_notes(tmp_path, legacy):
    path = tmp_path / 'бібліотека.db'
    old = anchor('Україна cafe\u0301 🙂')
    new_i = replace(I, revision='ревізія-2')
    new = anchor('New edition', identity=new_i, locator=Locator('physical_page', 1))
    foreign = anchor('Foreign collection', identity=replace(I, workspace='інша'))
    pages = {(a.identity, a.locator): a.quote for a in [old, new, foreign]}
    def load(i, p):
        return i, p, pages[i, p], True
    def attest(i, m):
        return i.workspace == I.workspace and m == M
    payload, check = seal_span(I.workspace, [old], load, attest)
    if legacy:
        payload = canonical(asdict(old))
        check = digest(payload)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE evidence(payload TEXT, checksum TEXT, note TEXT)')
        db.execute('INSERT INTO evidence VALUES(?,?,?)', (payload, check, 'нотатка'))
        db.execute('UPDATE evidence SET note=?', ('дослідницька нотатка',))
    db.close()
    with sqlite3.connect(path) as db:
        p, c, note = db.execute('SELECT * FROM evidence').fetchone()
        assert (p, c, note) == (payload, check, 'дослідницька нотатка')
    db.close()
    context = restore_span(I.workspace, p, c, load, attest)
    assert context.pages[0].anchor == old
    assert context.clipboard(I.workspace, 0, 'quote', load) == old.quote
    assert 'p. iv (PDF page 1)' in context.pages[0].citation
    assert 'printed page unverified' in restore_span(I.workspace, *seal_span(I.workspace, [new], load, attest), load, attest).pages[0].citation
    with pytest.raises(ValueError):
        restore_span(foreign.identity.workspace, p, c, load, attest)
    pages[old.identity, old.locator] += '!'
    with pytest.raises(ValueError):
        restore_span(I.workspace, p, c, load, attest)
