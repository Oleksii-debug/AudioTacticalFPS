"""Validate staged license notices without building or installing a product."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location('res14_bundle', ROOT / 'packaging/build_windows_bundle.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


@pytest.fixture
def notice_fixture(tmp_path):
    source = tmp_path / 'notices'
    source.mkdir()
    staged = tmp_path / 'stage'
    staged.mkdir()
    body = 'Fixture license: дозвіл'.encode()
    record = {'component': 'fixture', 'version': '1.0', 'file': 'fixture-LICENSE.txt',
              'sha256': hashlib.sha256(body).hexdigest(),
              'commit': 'a' * 40, 'source': 'https://example.invalid/repo/blob/' + 'a' * 40 + '/LICENSE'}
    (source / record['file']).write_bytes(body)
    return source, staged, record, body


def run(source, staged, records, selected=('fixture',)):
    (source / 'SOURCES.json').write_text(json.dumps(records), encoding='utf-8')
    builder.copy_wheel_notices(source, {name: "1.0" for name in selected}, staged)


def test_exact_notice_and_selection(notice_fixture):
    source, staged, record, body = notice_fixture
    excluded = dict(record, component='other', file='other-LICENSE.txt')
    run(source, staged, [record, excluded])
    target = staged / 'notices' / 'wheels'
    assert (target / record['file']).read_bytes() == body
    assert json.loads((target / 'SOURCES.json').read_text()) == [record]
    assert set(p.name for p in target.iterdir()) == {record['file'], 'SOURCES.json'}


def test_notice_hash_mismatch(notice_fixture):
    source, staged, record, _ = notice_fixture
    (source / record['file']).write_bytes(b'changed license')
    with pytest.raises(ValueError, match='checksum'):
        run(source, staged, [record])
    assert not (staged / 'notices' / 'wheels' / 'SOURCES.json').exists()


def test_tampering_during_copy(notice_fixture, monkeypatch):
    source, staged, record, _ = notice_fixture
    digest = builder.sha256
    def corrupt(path):
        Path(path).write_bytes(b'changed during staging')
        return digest(path)
    monkeypatch.setattr(builder, 'sha256', corrupt)
    with pytest.raises(ValueError, match='checksum'):
        run(source, staged, [record])


@pytest.mark.parametrize('bad_name', ['../escape-LICENSE.txt', 'x\\escape-LICENSE.txt',
                                     'C:escape-LICENSE.txt', 'SOURCES.json'])
def test_nonlocal_notice_path_rejected(notice_fixture, bad_name):
    source, staged, record, body = notice_fixture
    if bad_name == '../escape-LICENSE.txt':
        (source.parent / 'escape-LICENSE.txt').write_bytes(body)
    elif '\\' not in bad_name and ':' not in bad_name and bad_name != 'SOURCES.json':
        (source / bad_name).write_bytes(body)
    with pytest.raises(ValueError, match='identity'):
        run(source, staged, [dict(record, file=bad_name)])
    assert not (staged / 'notices').exists()


def test_case_alias_rejected(notice_fixture):
    source, staged, record, body = notice_fixture
    second = dict(record, file='FIXTURE-LICENSE.txt')
    (source / second['file']).write_bytes(body)
    with pytest.raises(ValueError, match='duplicate'):
        run(source, staged, [record, second])


@pytest.mark.parametrize('digest', ['', 'g' * 64, None])
def test_invalid_digest_rejected(notice_fixture, digest):
    source, staged, record, _ = notice_fixture
    with pytest.raises(ValueError, match='identity'):
        run(source, staged, [dict(record, sha256=digest)])


def test_oversized_inventory_rejected(notice_fixture):
    source, staged, record, _ = notice_fixture
    with pytest.raises(ValueError, match='byte bound'):
        run(source, staged, [dict(record, source='x' * (1024 * 1024))])


@pytest.mark.parametrize('field,value', [
    ('component', ''), ('component', 'Fixture'), ('component', 'fixture_'),
    ('component', 'fixture name'), ('commit', ''), ('commit', None),
    ('commit', 'a'*39), ('commit', 'A'*40), ('commit', 'g'*40),
    ('source', ''), ('source', None), ('source', 'http://example.invalid/'+'a'*40),
    ('source', 'https://example.invalid/latest/LICENSE'),
    ('source', 'https://user:token@example.invalid/'+'a'*40+'/LICENSE'),
    ('source', 'https://example.invalid/'+'a'*40+'/LICENSE?token=synthetic'),
    ('source', 'https://example.invalid/'+'a'*40+'/LICENSE#other'),
    ('source', 'https://example.invalid/'+'a'*40+'/LI CENSE'),
    ('source', 'https://example.invalid/'+'a'*40+'/LICENSE\n'),
    ('source', 'https:///missing-host/'+'a'*40+'/LICENSE'),
    ('source', 'https://[malformed/'+'a'*40+'/LICENSE'),
    ('source', 'https://example.invalid/'+'a'*41+'/LICENSE'),
])
def test_invalid_notice_provenance(notice_fixture, field, value):
    source, staged, record, _ = notice_fixture
    with pytest.raises(ValueError, match='identity|provenance'):
        run(source, staged, [dict(record, **{field:value})])
    assert not (staged / 'notices').exists()


@pytest.mark.parametrize('field', ['component','file','sha256','commit','source'])
def test_missing_required_notice_fields(notice_fixture, field):
    source, staged, record, _ = notice_fixture
    del record[field]
    with pytest.raises(ValueError, match='identity|provenance'):
        run(source, staged, [record])
    assert not (staged / 'notices').exists()


@pytest.mark.parametrize('field', ['component','file','sha256','commit','source'])
def test_duplicate_json_notice_fields(notice_fixture, field):
    source, staged, record, _ = notice_fixture
    duplicate=json.dumps(record)[:-1]+', '+json.dumps(field)+': '+json.dumps(record[field])+'}'
    (source/'SOURCES.json').write_text('['+duplicate+']', encoding='utf-8')
    with pytest.raises(ValueError, match='duplicate'):
        builder.copy_wheel_notices(source, {'fixture': '1.0'}, staged)
    assert not (staged / 'notices').exists()


@pytest.mark.parametrize('extra', [{'token':'synthetic'}, {'private_path':'synthetic'}, {'extra':float('nan')}, {'extra':float('inf')}])
def test_unknown_or_nonfinite_notice_fields(notice_fixture, extra):
    source, staged, record, _ = notice_fixture
    with pytest.raises(ValueError, match='identity|non-finite'):
        run(source, staged, [dict(record, **extra)])
    assert not (staged / 'notices').exists()


@pytest.mark.parametrize('body',[b'', b' ', b'\r\n\t', b'\x00', b'\x00\x00', b'\xef\xbb\xbf', '\u2003\u00a0'.encode(), b'\xff'])
def test_selected_blank_notice_is_not_distributable(notice_fixture, body):
    source, staged, record, _ = notice_fixture
    (source/record['file']).write_bytes(body)
    with pytest.raises(ValueError, match='blank|ordinary'):
        run(source, staged, [dict(record,sha256=hashlib.sha256(body).hexdigest())])
    assert not (staged / 'notices').exists()


def test_oversized_notice_is_rejected_before_publication(notice_fixture):
    source, staged, record, _ = notice_fixture
    body=b'x'*(4*1024*1024+1)
    (source/record['file']).write_bytes(body)
    with pytest.raises(ValueError, match='byte bound'):
        run(source, staged, [dict(record,sha256=hashlib.sha256(body).hexdigest())])
    assert not (staged / 'notices').exists()


def test_invalid_later_selected_notice_does_not_publish_earlier(notice_fixture):
    source, staged, record, _ = notice_fixture
    other=dict(record,component='other',file='other-LICENSE.txt')
    (source/other['file']).write_bytes(b'invalid digest')
    with pytest.raises(ValueError, match='checksum'):
        run(source, staged, [record,other], selected=('fixture','other'))
    assert not (staged / 'notices').exists()


def test_invalid_excluded_provenance_is_not_silently_discarded(notice_fixture):
    source, staged, record, _ = notice_fixture
    other=dict(record,component='other',file='other-LICENSE.txt',commit='untrusted')
    with pytest.raises(ValueError, match='identity|provenance'):
        run(source, staged, [record,other])
    assert not (staged / 'notices').exists()


@pytest.mark.parametrize('limit,valid', [(0,False),(1,True),(2,True)])
def test_notice_inventory_count_bound(notice_fixture,monkeypatch,limit,valid):
    source,staged,record,body=notice_fixture
    monkeypatch.setattr(builder,'MAX_WHEEL_NOTICE_RECORDS',limit,raising=False)
    if valid:
        run(source,staged,[record])
        assert (staged/'notices'/'wheels'/record['file']).read_bytes()==body
    else:
        with pytest.raises(ValueError,match='inventory'):
            run(source,staged,[record])
        assert not (staged/'notices').exists()


@pytest.mark.parametrize('delta,valid',[(-1,False),(0,True),(1,True)])
def test_notice_total_bound(notice_fixture,monkeypatch,delta,valid):
    source,staged,record,body=notice_fixture
    other=dict(record,component='other',file='other-LICENSE.txt')
    (source/other['file']).write_bytes(body)
    monkeypatch.setattr(builder,'MAX_WHEEL_NOTICE_TOTAL',2*len(body)+delta,raising=False)
    if valid:
        run(source,staged,[record,other],selected=('fixture','other'))
        assert (staged/'notices'/'wheels'/other['file']).read_bytes()==body
    else:
        with pytest.raises(ValueError,match='byte bound'):
            run(source,staged,[record,other],selected=('fixture','other'))
        assert not (staged/'notices').exists()


@pytest.mark.parametrize('body',[b'valid ASCII', 'дозвіл'.encode(), b'\xef\xbb\xbfLicense\n'])
def test_reviewed_utf8_notice_bytes_are_preserved(notice_fixture,body):
    source,staged,record,_=notice_fixture
    (source/record['file']).write_bytes(body)
    record['sha256']=hashlib.sha256(body).hexdigest()
    run(source,staged,[record])
    assert (staged/'notices'/'wheels'/record['file']).read_bytes()==body


@pytest.mark.parametrize("damage", ["short", "same-length", "extra-byte"])
def test_staged_notice_inventory_write_fault_refused(notice_fixture, monkeypatch, damage):
    source, staged, record, _ = notice_fixture
    manifest = staged / "notices" / "wheels" / "SOURCES.json"
    original = Path.open

    class CorruptWriter:
        def __init__(self, path, args, kwargs):
            self.stream = original(path, *args, **kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()

        def write(self, data):
            extra = b"x" if isinstance(data, bytes) else "x"
            if damage == "short":
                return self.stream.write(data[:-1])
            changed = extra + data[1:] if damage == "same-length" else data + extra
            self.stream.write(changed)
            return len(data)

    def patched(path, *args, **kwargs):
        if path == manifest and args and args[0] in ("x", "xb"):
            return CorruptWriter(path, args, kwargs)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", patched)
    with pytest.raises(OSError, match="notice inventory"):
        run(source, staged, [record])


def test_staged_notice_inventory_preserves_platform_bytes(notice_fixture):
    import os
    source, staged, record, _ = notice_fixture
    run(source, staged, [record])
    expected = (json.dumps([record], indent=2) + "\n").replace("\n", os.linesep).encode("utf-8")
    assert (staged / "notices/wheels/SOURCES.json").read_bytes() == expected


@pytest.mark.parametrize("damage", [
    "none", "body", "body-same-size", "body-missing", "manifest", "manifest-missing",
    "extra", "nested-extra", "none-selected", "injected-unselected", "case-alias", "root-file",
])
def test_final_bundle_notice_authority(notice_fixture, damage):
    source, staged, record, body = notice_fixture
    (staged / "wheelhouse").mkdir()
    lock = b"fixture lock\n"
    (staged / "install.lock").write_bytes(lock)
    (source / "SOURCES.json").write_text(json.dumps([record]), encoding="utf-8")
    selected = {} if damage in ("none-selected", "injected-unselected", "case-alias", "root-file") else {"fixture": "1.0"}
    approved, expected = builder.copy_wheel_notices(source, selected, staged)
    target = staged / "notices" / "wheels"
    file = target / record["file"]
    manifest = target / "SOURCES.json"
    assert approved == ([record] if selected else [])
    if selected:
        assert expected == {
            "notices/wheels/" + record["file"]: record["sha256"],
            "notices/wheels/SOURCES.json": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        }
    else:
        assert expected == {}
    if damage == "body":
        file.write_bytes(b"changed")
    elif damage == "body-same-size":
        file.write_bytes(b"X" + body[1:])
    elif damage == "body-missing":
        file.unlink()
    elif damage == "manifest":
        manifest.write_bytes(b"[]")
    elif damage == "manifest-missing":
        manifest.unlink()
    elif damage == "extra":
        (target / "unexpected.txt").write_bytes(b"extra")
    elif damage == "nested-extra":
        (target / "extra").mkdir()
        (target / "extra" / "notice.txt").write_bytes(b"extra")
    elif damage == "injected-unselected":
        target.mkdir(parents=True)
        manifest.write_bytes(b"[]")
    elif damage == "case-alias":
        alias = staged / "Notices" / "WHEELS"
        alias.mkdir(parents=True)
        (alias / "SOURCES.json").write_bytes(b"[]")
    elif damage == "root-file":
        target.parent.mkdir()
        target.write_bytes(b"unexpected non-directory")
    if damage in ("none", "none-selected"):
        files = builder.admitted_staged_inventory(staged, {}, lock, notice_inventory=expected)
        assert {k: v for k, v in files.items() if k.startswith("notices/wheels/")} == expected
    else:
        with pytest.raises(ValueError, match="notice inventory differs"):
            builder.admitted_staged_inventory(staged, {}, lock, notice_inventory=expected)
