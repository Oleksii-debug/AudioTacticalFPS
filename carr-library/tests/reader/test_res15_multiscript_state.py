"""Independent exact-source regression for canonical timestamps and state transfer."""
from dataclasses import replace
from datetime import datetime
import json
from pathlib import Path
import unicodedata
import pytest
from carr_library.reader import reading_state as rs

STAMP = '2026-12-01T10:00:00.123456Z'
# Cover each Unicode decimal alphabet in the executing Python's UCD; these
# are serialization checks, NOT a claim of language or TTS support.
ZEROES = [chr(cp) for cp in range(128, 0x110000)
          if unicodedata.decimal(chr(cp), None) == 0]

@pytest.mark.parametrize('zero', ZEROES, ids=lambda c: f'U+{ord(c):04X}')
@pytest.mark.parametrize('field', ['year', 'fraction'])
def test_nonascii_decimal_serialization_rejected(zero, field):
    start,end = {'year':(0,4),'fraction':(20,26)}[field]
    translation = {ord(str(i)): ord(zero)+i for i in range(10)}
    value = STAMP[:start] + STAMP[start:end].translate(translation) + STAMP[end:]
    assert value != STAMP
    with pytest.raises(ValueError):
        rs._timestamp(value)

@pytest.mark.parametrize('value', ['0000-01-01T00:00:00.000000Z','1900-02-29T00:00:00.000000Z',
    '2026-13-01T00:00:00.000000Z','2026-00-01T00:00:00.000000Z','2026-12-00T00:00:00.000000Z',
    '2026-04-31T00:00:00.000000Z','2026-12-01T24:00:00.000000Z','2026-12-01T10:60:00.000000Z',
    '2026-12-01T10:00:60.000000Z','2026-12-01T10:00:00.12345Z','2026-12-01T10:00:00.1234567Z',
    '2026-12-01T10:00:00.123456+00:00', '2026-12-01T10:00:00.123456z', STAMP+'\n', None, 123, b'2026-12-01T10:00:00.123456Z'])
def test_invalid_timestamp(value):
    with pytest.raises(ValueError): rs._timestamp(value)

@pytest.mark.parametrize('label', ['Українська: За́мок','English: source','Slovenský: Zámok','العربية','עברית','日本語','中文','한국어','हिन्दी','ไทย','Ελληνικά','😀 combining é'])
@pytest.mark.parametrize('kind', ['physical_page','logical_segment'])
def test_exact_state_transfer(tmp_path, label, kind):
    src = tmp_path / 'source'; dst = tmp_path / 'destination'; src.mkdir(); dst.mkdir()
    s,t = rs.ReadingState(src), rs.ReadingState(dst)
    original = rs.ReadingLocation('w','edition','revision1',kind,3,'a'*64,'b'*64)
    current = replace(original, revision='revision2',index=4,text_sha256='c'*64)
    unrelated = replace(original,workspace='other')
    s.remember(original); b=s.add_bookmark(original,label); s.remember(unrelated)
    t.remember(current)
    before=s.snapshot_bytes(); validated=[]
    export=s.export_state('w')
    assert t.import_state('w', export, validated.append)==1
    assert validated==[original]
    assert t.resume('w','edition')==current
    assert t.bookmarks('w','edition')==(b,)
    assert t.resume('other','edition') is None
    assert set(rs.snapshot_locations(t.snapshot_bytes()))=={current,original}
    target=t.snapshot_bytes()
    assert t.import_state('w',export,lambda x:None)==0
    assert t.snapshot_bytes()==target and s.snapshot_bytes()==before
    assert rs.ReadingState(dst).bookmarks('w','edition')==(b,)
