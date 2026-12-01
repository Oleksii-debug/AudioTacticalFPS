"""Real authenticated archive roundtrip; synthetic graph, not library restore."""
from hashlib import sha256
from pathlib import Path
import sqlite3
import struct
import wave

import pytest

from carr_library.sync import archive, crypto


PASSWORD = 'Synthetic test only, Україна Ω 2026'


def files(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def graph(root):
    root.mkdir()
    backup = root / 'backup'
    backup.mkdir()
    original = backup / 'Оригінал.txt'
    original.write_bytes(('Точна цитата.\r\n' * 110000).encode('utf-8'))
    asset = backup / 'Синтетичний-дубль.wav'
    with wave.open(str(asset), 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(struct.pack('<h', 1234) * 8000)
    with sqlite3.connect(backup / 'synthetic.sqlite') as db:
        db.executescript('''
            CREATE TABLE originals(id INTEGER PRIMARY KEY, digest TEXT NOT NULL);
            CREATE TABLE revisions(id INTEGER PRIMARY KEY, original INTEGER REFERENCES originals(id));
            CREATE TABLE quotations(id INTEGER PRIMARY KEY, revision INTEGER REFERENCES revisions(id), start INTEGER, stop INTEGER, text TEXT);
            CREATE TABLE bookmarks(id INTEGER PRIMARY KEY, revision INTEGER REFERENCES revisions(id), position INTEGER);
            CREATE TABLE takes(id INTEGER PRIMARY KEY, digest TEXT NOT NULL);
            CREATE TABLE jobs(id INTEGER PRIMARY KEY, take INTEGER REFERENCES takes(id), status TEXT);
            INSERT INTO revisions VALUES(2, 1);
            INSERT INTO quotations VALUES(3, 2, 0, 13, 'Точна цитата.');
            INSERT INTO bookmarks VALUES(4, 2, 13);
            INSERT INTO jobs VALUES(6, 5, 'paused');
        ''')
        db.execute('INSERT INTO originals VALUES(1, ?)', (sha256(original.read_bytes()).hexdigest(),))
        db.execute('INSERT INTO takes VALUES(5, ?)', (sha256(asset.read_bytes()).hexdigest(),))
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    archive.write_json(root / archive.INVENTORY, {'kind': 'synthetic-protected-archive-test', 'version': 1})
    return files(root)


@pytest.fixture(scope='module')
def sealed(tmp_path_factory):
    pytest.importorskip('cryptography')
    root = tmp_path_factory.mktemp('res12-protected')
    source = root / 'source'
    expected = graph(source)
    plain = root / 'snapshot.zip'
    packed = archive.pack_directory(source, plain)
    target = root / 'snapshot.carr'
    receipt = crypto.encrypt_file(plain, target, PASSWORD)
    assert receipt.sha256 == archive.hash_file(target)
    assert receipt.plaintext_size == plain.stat().st_size
    assert receipt.plaintext_size > 2 * crypto.CHUNK_SIZE
    assert 'Точна цитата.'.encode() not in target.read_bytes()
    assert 'Оригінал.txt'.encode() not in target.read_bytes()
    assert files(source) == expected
    return source, expected, target, packed['sha256']


def test_protected_graph_roundtrip(sealed, tmp_path, capsys):
    source, expected, target, digest = sealed
    restored_archive = tmp_path / 'decrypted.zip'
    receipt = crypto.decrypt_file(target, restored_archive, PASSWORD)
    assert receipt.sha256 == digest == archive.hash_file(restored_archive)
    restored = archive.unpack_archive(restored_archive, tmp_path / 'restored')
    assert files(restored) == expected == files(source)
    backup = restored / 'backup'
    with sqlite3.connect(backup / 'synthetic.sqlite') as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        row = db.execute('SELECT q.start,q.stop,q.text,o.digest FROM quotations q JOIN revisions r ON r.id=q.revision JOIN originals o ON o.id=r.original').fetchone()
        original = (backup / 'Оригінал.txt').read_bytes()
        assert original.decode('utf-8')[row[0]:row[1]] == row[2]
        assert sha256(original).hexdigest() == row[3]
        assert db.execute('SELECT position FROM bookmarks').fetchone() == (13,)
        take = db.execute('SELECT t.digest,j.status FROM takes t JOIN jobs j ON j.take=t.id').fetchone()
        assert take == (sha256((backup / 'Синтетичний-дубль.wav').read_bytes()).hexdigest(), 'paused')
    assert PASSWORD not in repr(receipt)
    assert capsys.readouterr() == ('', '')
    assert not list(tmp_path.glob('.carr-crypto-*'))


@pytest.mark.parametrize('kind', ['header', 'chunk', 'final', 'truncate', 'append', 'password'])
def test_authentication_failure_never_publishes(sealed, tmp_path, kind):
    source, expected, target, digest = sealed
    raw = bytearray(target.read_bytes())
    password = PASSWORD
    if kind == 'header':
        raw[crypto._HEADER.size] ^= 1
    elif kind == 'chunk':
        raw[crypto._HEADER.size + crypto._TAG_SIZE + crypto.CHUNK_SIZE] ^= 1
    elif kind == 'final':
        raw[-1] ^= 1
    elif kind == 'truncate':
        raw = raw[:-1]
    elif kind == 'append':
        raw += b'x'
    else:
        password += ' changed'
    tampered = tmp_path / 'tampered.carr'
    tampered.write_bytes(raw)
    output = tmp_path / 'should-not-exist.zip'
    with pytest.raises(crypto.CryptoError) as error:
        crypto.decrypt_file(tampered, output, password)
    assert PASSWORD not in str(error.value)
    assert not output.exists()
    assert not list(tmp_path.glob('.carr-crypto-*'))
    assert files(source) == expected


def test_cancel_decryption_preserves_original_envelope_and_retry(sealed, tmp_path):
    source, expected, target, digest = sealed
    original_digest = archive.hash_file(target)
    stopped = False
    output = tmp_path / 'retry.zip'

    def progress(done, total):
        nonlocal stopped
        if 0 < done < total:
            stopped = True

    with pytest.raises(InterruptedError):
        crypto.decrypt_file(target, output, PASSWORD, cancelled=lambda: stopped, on_progress=progress)
    assert not output.exists()
    assert not list(tmp_path.glob('.carr-crypto-*'))
    assert archive.hash_file(target) == original_digest
    receipt = crypto.decrypt_file(target, output, PASSWORD)
    assert receipt.sha256 == digest
    restored = archive.unpack_archive(output, tmp_path / 'restored')
    assert files(restored) == expected == files(source)


def test_existing_plaintext_destination_remains_unchanged(sealed, tmp_path):
    _, _, target, _ = sealed
    output = tmp_path / 'existing.zip'
    output.write_bytes(b'owner file')
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_file(target, output, PASSWORD)
    assert output.read_bytes() == b'owner file'
    assert not list(tmp_path.glob('.carr-crypto-*'))
