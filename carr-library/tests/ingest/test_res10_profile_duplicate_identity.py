"""Large-source admission must not interpret ambiguous JSON as a sealed identity."""
from contextlib import closing
import json
import sqlite3

import pytest

from carr_library.ingest import source_profiles as profiles, streamed_text as text
from carr_library.catalog.intake import MAX_BYTES


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


@pytest.mark.parametrize('reader', [profiles.profile_from_config, text.profile_from_config])
@pytest.mark.parametrize('profile', [text.TextProfile(), profiles.LargeTextProfile()])
@pytest.mark.parametrize('prefix', [
    '"maximum_bytes":1,',
    '"maximum_bytes":true,',
    '"maximum_bytes":null,',
    '"maximum\\u005fbytes":1,',
    '"adapter":"unknown",',
])
def test_text_identity_rejects_duplicate_members(reader, profile, prefix):
    raw = _json(profile.configuration())
    ambiguous = '{' + prefix + raw[1:]
    with pytest.raises(ValueError, match='Duplicate member'):
        reader(ambiguous)


@pytest.mark.parametrize('reader', [profiles.profile_from_config, text.profile_from_config])
@pytest.mark.parametrize('profile', [text.TextProfile(), profiles.LargeTextProfile()])
def test_valid_text_identity_keeps_legacy_and_current_profiles(reader, profile):
    assert reader(_json(profile.configuration())) == profile
    assert reader(json.dumps(profile.configuration(), indent=2)) == profile
    assert reader(profile.configuration()) == profile
    assert reader('{"adapter":"historical"}') is None


@pytest.mark.parametrize('field', ['source_profile', 'runtime_identity', 'config'])
def test_nested_pdf_identity_rejects_duplicate_members(monkeypatch, field):
    # The OCR settings validator has its own suite. Isolate JSON identity here.
    from carr_library.ingest import publication_identity
    monkeypatch.setattr(publication_identity, 'validate_configuration', lambda value: None)
    profile = profiles.PdfProfile()
    value = dict(adapter=profiles.PDF_ADAPTER, kind='physical_page',
                 source_profile=profile.to_dict(), config={'dpi': 300},
                 runtime_identity={'engine': 'ukr+eng'}, pypdf='5.9.0', pdfium='5.8.0')
    assert profiles.profile_from_config(_json(value)) == profile
    key, expected = next(iter(value[field].items()))
    original = _json(value[field])
    ambiguous = '{' + _json(key) + ':' + _json(expected) + ',' + original[1:]
    raw = _json(value).replace(_json(field) + ':' + original,
                               _json(field) + ':' + ambiguous, 1)
    with pytest.raises(ValueError, match='Duplicate member'):
        profiles.profile_from_config(raw)


def _catalog(db):
    # Only the actual columns queried by catalog_profile are needed here.
    db.executescript('CREATE TABLE revision(id TEXT PRIMARY KEY, asset TEXT, config TEXT);'
                     'CREATE TABLE sealed(revision TEXT PRIMARY KEY REFERENCES revision(id));')


def test_ambiguous_sealed_identity_cannot_authorize_large_original(tmp_path):
    path = tmp_path / 'Бібліотека-ľšč.sqlite'
    profile = profiles.LargeTextProfile()
    raw = '{"maximum_bytes":1,' + _json(profile.configuration())[1:]
    with closing(sqlite3.connect(path)) as db:
        _catalog(db)
        db.execute('INSERT INTO revision VALUES(?,?,?)', ('r1', 'asset', raw))
        db.execute('INSERT INTO sealed VALUES(?)', ('r1',))
        db.commit()
    # Reopen the real SQLite database to exercise persisted identities.
    with closing(sqlite3.connect(path)) as db:
        with pytest.raises(ValueError, match='Duplicate member'):
            profiles.catalog_profile(db, 'asset', 'text/plain', MAX_BYTES + 1)
        assert db.execute('SELECT config FROM revision').fetchone()[0] == raw
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_sealed_profile_still_required_and_correctly_scoped(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'інша.sqlite')) as db:
        _catalog(db)
        first = text.TextProfile()
        largest = profiles.LargeTextProfile()
        db.executemany('INSERT INTO revision VALUES(?,?,?)', [
            ('r1', 'asset', _json(first.configuration())),
            ('r2', 'asset', _json(largest.configuration())),
            ('r3', 'other', _json(largest.configuration())),
        ])
        db.executemany('INSERT INTO sealed VALUES(?)', [('r1',), ('r3',)])
        assert profiles.catalog_profile(db, 'asset', 'text/plain', MAX_BYTES + 1) == first
        with pytest.raises(ValueError, match='no exact sealed'):
            profiles.catalog_profile(db, 'asset', 'text/plain', first.maximum_bytes + 1)
        db.execute('INSERT INTO sealed VALUES(?)', ('r2',))
        assert profiles.catalog_profile(db, 'asset', 'text/plain', first.maximum_bytes + 1) == largest
