"""Local integration probe: actual typed media/voice components + cache +
whole-tree receipt + portable archive/crypto, with a synthetic SQLite graph.
This deliberately does not instantiate LibraryApp or claim its schema validated.
"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import shutil
import sqlite3

import pytest
from carr_library.audio import jobs, media_backup, media_conversion, voice_profile_backup
from carr_library.audio.voice_profiles import VoiceProfileStore
from carr_library.assistant.backup_receipt import capture_backup_receipt, verify_backup_receipt
from carr_library.sync import archive, crypto
from carr_library.backup_files import publish_tree
from runpy import run_path
from types import SimpleNamespace

TESTS = Path(__file__).resolve().parents[1]
media_fixture = SimpleNamespace(**run_path(str(TESTS / 'audio' / 'test_res12_media_graph.py')))
voice_fixture = SimpleNamespace(**run_path(str(TESTS / 'storage' / 'test_voice_backup_native_graph.py')))

PASS = 'Синтетичний пароль 2026!'
BUDGET = dict(max_files=1000, max_bytes=32 * 1024**2)
KEY = sha256(b'synthetic accepted take').hexdigest()


def digest_tree(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def copy_paths(root, stage, paths):
    for path in paths:
        target = stage / path.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def create_database(path):
    # A connection context commits/rolls back but does not close its handle.
    # The protected receipt must be able to deny active writers on Windows.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript('''
        CREATE TABLE original(id TEXT PRIMARY KEY, digest TEXT NOT NULL);
        CREATE TABLE revision(id TEXT PRIMARY KEY, original TEXT REFERENCES original(id), body TEXT);
        CREATE TABLE citation(id TEXT PRIMARY KEY, revision TEXT REFERENCES revision(id), start INTEGER, end INTEGER);
        CREATE TABLE bookmark(id TEXT PRIMARY KEY, revision TEXT REFERENCES revision(id), position INTEGER);
        CREATE TABLE take(id TEXT PRIMARY KEY, revision TEXT REFERENCES revision(id), cache_key TEXT, voice_id TEXT);
        CREATE TABLE asset(id TEXT PRIMARY KEY, take TEXT REFERENCES take(id), digest TEXT);
        ''')
        db.execute('INSERT INTO original VALUES (?,?)', ('orig-1', sha256('Первинний текст'.encode()).hexdigest()))
        db.executemany('INSERT INTO revision VALUES (?,?,?)', [('rev-1','orig-1','Первинний текст'),('rev-2','orig-1','Виправлений текст')])
        db.execute('INSERT INTO citation VALUES (?,?,?,?)', ('cit-1','rev-1',0,8))
        db.execute('INSERT INTO bookmark VALUES (?,?,?)', ('bm-1','rev-2',4))
        db.execute('INSERT INTO take VALUES (?,?,?,?)', ('take-1','rev-2',KEY,voice_fixture.ACTIVE))
        db.execute('INSERT INTO asset VALUES (?,?,?)', ('asset-1','take-1','f'*64))


def sql_graph(path):
    # Read-only: do not mutate a verified backup by opening its database.
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        return {name: db.execute('SELECT * FROM '+name+' ORDER BY id').fetchall()
                for name in ('original','revision','citation','bookmark','take','asset')}



@pytest.mark.parametrize('case', ['roundtrip', 'write-error', 'read-error'])
def test_fixture_closes_sqlite_connections(tmp_path, monkeypatch, case):
    path = tmp_path / 'library.sqlite'
    real_connect = sqlite3.connect
    connections = []

    def connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        connections.append(connection)
        return connection

    monkeypatch.setattr(sqlite3, 'connect', connect)
    if case == 'roundtrip':
        create_database(path)
        graph = sql_graph(path)
        assert graph['revision'] == [('rev-1', 'orig-1', 'Первинний текст'),
                                     ('rev-2', 'orig-1', 'Виправлений текст')]
        assert graph['take'] == [('take-1', 'rev-2', KEY, voice_fixture.ACTIVE)]
        assert len(connections) == 2
    elif case == 'write-error':
        create_database(path)
        with pytest.raises(sqlite3.OperationalError, match='already exists'):
            create_database(path)
        assert len(connections) == 2
    else:
        with closing(real_connect(path)) as db:
            db.execute('CREATE TABLE unrelated (id INTEGER)')
        with pytest.raises(sqlite3.OperationalError, match='no such table'):
            sql_graph(path)
        assert len(connections) == 1
    try:
        for connection in connections:
            with pytest.raises(sqlite3.ProgrammingError, match='closed database'):
                connection.execute('SELECT 1')
    finally:
        for connection in connections:
            connection.close()


def prepare(tmp_path, state=(2,1,'running')):
    media_root=tmp_path/'media-original'; job, definition=media_fixture.fixture(media_root, committed=state[0], acknowledged=state[1], status=state[2])
    store, catalog=voice_fixture.graph.__wrapped__(tmp_path)
    stage=tmp_path/'stage'; stage.mkdir()
    with media_backup.snapshot_guard(media_root):
        media_backup.validate_state_tree(None, media_root)
        copy_paths(media_root, stage, media_backup.state_paths(media_root))
    with voice_profile_backup.snapshot_guard(store.library_root):
        voice_profile_backup.validate_state_tree(None, store.library_root)
        copy_paths(store.library_root, stage, voice_profile_backup.state_paths(store.library_root))
    cache=jobs.ChunkCache(stage/'cache')
    pcm=tmp_path/'synthetic.wav'; media_fixture.write_pcm(pcm, 123)
    cache.seal(KEY, pcm)
    create_database(stage/'library.sqlite')
    (stage/'originals').mkdir()
    (stage/'originals'/'Книга.txt').write_text('Первинний текст', encoding='utf-8')
    (stage/'empty').mkdir()
    manifest=archive.write_json(stage/'manifest.json', {'synthetic':True,'graph':'fixture-not-product-schema','voice':voice_fixture.ACTIVE,'cache_key':KEY})
    archive.write_json(stage/archive.INVENTORY, {'fixture':'component-only','manifest_sha256':manifest})
    receipt=capture_backup_receipt(stage, manifest, **BUDGET)
    return stage, receipt, store, media_root, definition


def restore(stage, tmp_path, *, encrypted=False):
    packed=tmp_path/'portable.zip'; result=archive.pack_directory(stage, packed)
    assert archive.hash_file(packed)==result['sha256']
    if encrypted:
        envelope=tmp_path/'protected.carr'; decoded=tmp_path/'decoded.zip'
        signed=crypto.encrypt_file(packed, envelope, PASS)
        assert signed.sha256==archive.hash_file(envelope)
        assert signed.plaintext_size==packed.stat().st_size
        clear=crypto.decrypt_file(envelope, decoded, PASS)
        assert clear.sha256==result['sha256']
        assert decoded.read_bytes()==packed.read_bytes()
        packed=decoded
    return archive.unpack_archive(packed, tmp_path/'unpacked')


@pytest.mark.parametrize('encrypted',[False,True])
@pytest.mark.parametrize('state',[(0,0,'prepared'),(2,1,'running'),(3,3,'complete')])
def test_component_graph_protected_roundtrip(tmp_path, encrypted, state):
    stage, receipt, source_voice, media_root, definition=prepare(tmp_path,state)
    before=digest_tree(stage); source_before=digest_tree(source_voice.library_root); media_before=digest_tree(media_root)
    unpacked=restore(stage,tmp_path,encrypted=encrypted)
    assert verify_backup_receipt(unpacked, receipt, **BUDGET)==receipt
    final=tmp_path/'Відновлено'; publish_tree(unpacked,final)
    assert verify_backup_receipt(final,receipt,**BUDGET)==receipt
    assert digest_tree(final)==before
    assert sql_graph(final/'library.sqlite')==sql_graph(stage/'library.sqlite')
    assert (final/'empty').is_dir()
    media_backup.validate_state_tree(None,final); voice_profile_backup.validate_state_tree(None,final)
    j=final/media_backup.DIRECTORY/media_fixture.JOB
    assert [r['index'] for r in media_conversion.verified_results(j,definition)]==list(range(1,state[0]+1))
    state_record = json.loads((j/'job.json').read_text(encoding='utf-8'))
    assert state_record['completed'] == state[1]
    assert state_record['message'] == 'Тест'
    assert not (j/'.work-abcdefgh').exists()
    voice=VoiceProfileStore(final)
    assert voice.snapshot()==source_voice.snapshot()
    assert voice._bindings()=={} and not voice.activation_path.exists()
    assert not (voice.root/('d'*32+'.wav')).exists()
    assert (voice.root/('e'*32+'.wav')).read_bytes()==b'Inert unreviewed crash copy'
    # A resumed synthetic renderer uses admitted chunks without rewriting them.
    c=jobs.ChunkCache(final/'cache'); generation_count=0
    for _ in range(3):
        if c.get(KEY) is None:
            generation_count+=1
    assert generation_count==0
    assert digest_tree(final)==before
    assert digest_tree(stage)==before and digest_tree(source_voice.library_root)==source_before and digest_tree(media_root)==media_before


@pytest.mark.parametrize('point',['sqlite','original','manifest','inventory','cache-wav','cache-receipt','voice-wav','voice-catalog','media-input','media-receipt','extra-file','empty-dir','remove-dir'])
def test_receipt_rejects_restored_graph_mutation(tmp_path,point):
    stage,receipt,source_voice,media_root,definition=prepare(tmp_path)
    before=digest_tree(stage)
    dest=restore(stage,tmp_path)
    paths={'sqlite':dest/'library.sqlite','original':dest/'originals'/'Книга.txt',
           'manifest':dest/'manifest.json','inventory':dest/archive.INVENTORY,
           'cache-wav':dest/'cache'/(KEY+'.wav'),'cache-receipt':dest/'cache'/(KEY+'.json'),
           'voice-wav':VoiceProfileStore(dest).root/('b'*32+'.wav'),
           'voice-catalog':VoiceProfileStore(dest).path,
           'media-input':dest/media_backup.DIRECTORY/media_fixture.JOB/'inputs'/'000001.media',
           'media-receipt':dest/media_backup.DIRECTORY/media_fixture.JOB/'results'/'000001'/'receipt.json'}
    if point in paths:
        p=paths[point]; raw=p.read_bytes(); p.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    elif point=='extra-file': (dest/'extra').write_bytes(b'foreign')
    elif point=='empty-dir': (dest/'foreign-empty').mkdir()
    else: (dest/'empty').rmdir()
    with pytest.raises(ValueError): verify_backup_receipt(dest,receipt,**BUDGET)
    assert digest_tree(stage)==before
    # Never publish an unverified staging root.
    assert not (tmp_path/'Відновлено').exists()


@pytest.mark.parametrize('operation',['pack','encrypt','decrypt','unpack','publish'])
def test_conflicting_destination_keeps_foreign_bytes(tmp_path,operation):
    stage,receipt,*_=prepare(tmp_path); before=digest_tree(stage)
    packed=tmp_path/'portable.zip'; archive.pack_directory(stage,packed)
    envelope=tmp_path/'envelope'; target=tmp_path/'foreign'
    target.write_bytes(b'FOREIGN')
    if operation=='decrypt': crypto.encrypt_file(packed,envelope,PASS)
    with pytest.raises((ValueError,FileExistsError,OSError)):
        if operation=='pack': archive.pack_directory(stage,target)
        elif operation=='encrypt': crypto.encrypt_file(packed,target,PASS)
        elif operation=='decrypt': crypto.decrypt_file(envelope,target,PASS)
        elif operation=='unpack': archive.unpack_archive(packed,target)
        else: publish_tree(stage,target)
    assert target.read_bytes()==b'FOREIGN' and digest_tree(stage)==before


@pytest.mark.parametrize('operation',['pack','encrypt','decrypt','unpack','verify'])
def test_early_stop_keeps_committed_materials(tmp_path,operation):
    stage,receipt,*_=prepare(tmp_path); before=digest_tree(stage)
    packed=tmp_path/'portable.zip'; archive.pack_directory(stage,packed)
    envelope=tmp_path/'envelope'; target=tmp_path/'cancelled'
    if operation=='decrypt': crypto.encrypt_file(packed,envelope,PASS)
    with pytest.raises(InterruptedError):
        if operation=='pack': archive.pack_directory(stage,target,cancelled=lambda:True)
        elif operation=='encrypt': crypto.encrypt_file(packed,target,PASS,cancelled=lambda:True)
        elif operation=='decrypt': crypto.decrypt_file(envelope,target,PASS,cancelled=lambda:True)
        elif operation=='unpack': archive.unpack_archive(packed,target,cancelled=lambda:True)
        else: verify_backup_receipt(stage,receipt,**BUDGET,cancelled=lambda:True)
    assert not target.exists() and digest_tree(stage)==before
    assert verify_backup_receipt(stage,receipt,**BUDGET)==receipt


@pytest.mark.parametrize('point',['header','payload','final','truncation','wrong-password'])
def test_envelope_failure_cannot_publish_plaintext(tmp_path,point):
    stage,receipt,*_=prepare(tmp_path); before=digest_tree(stage)
    packed=tmp_path/'portable.zip'; archive.pack_directory(stage,packed)
    envelope=tmp_path/'envelope'; crypto.encrypt_file(packed,envelope,PASS)
    if point!='wrong-password':
        raw=bytearray(envelope.read_bytes())
        if point=='truncation': raw=raw[:-1]
        else: raw[{'header':20,'payload':len(raw)//2,'final':len(raw)-1}[point]]^=1
        envelope.write_bytes(raw)
    target=tmp_path/'plaintext'
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_file(envelope,target,PASS if point!='wrong-password' else 'Wrong synthetic password')
    assert not target.exists() and digest_tree(stage)==before
