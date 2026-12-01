"""Cross-component transport of real typed state, not a full LibraryApp restore."""
from contextlib import ExitStack, closing
from hashlib import sha256
import json
import shutil
import sqlite3
import wave

import pytest

from carr_library import evidence_drafts as drafts
from carr_library.audio import media_backup, media_conversion, voice_profile_backup
from carr_library.audio.media_types import (
    AudioStream, ConversionAllowance, ConversionPreset, digest, output_name,
)
from carr_library.audio.voice_profiles import VoiceProfileStore
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.sync import archive, crypto

STAMP = '2026-01-01T00:00:00+00:00'
VOICE = '1' * 32
DELETED = '2' * 32
JOB = 'a' * 32
RUN = 'b' * 32
SECRET = 'Synthetic portable graph, Україна 2026'


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def pcm(path, sample, frames=80):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(sample.to_bytes(2, 'little', signed=True) * frames)
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}


def files(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def voice_fixture(root):
    store = VoiceProfileStore(root)
    store.root.mkdir(parents=True)
    versions = []
    for number, name, sample in [(1, 'a', 2000), (2, 'b', 3000), (1, 'c', 4000)]:
        path = store.root / (name * 32 + '.wav')
        pcm(path, sample, frames=24000)
        review = store.inspect_reference(path)
        versions.append(dict(version=number, name='Синтетичний голос', speaker='Тест',
            languages=['uk', 'en'], reference=dict(filename=path.name, sha256=review.sha256,
                size_bytes=review.size_bytes), audio=review.audio,
            source=dict(kind='file', name='Зразок.wav'), consent=dict(authority='self',
                statement='Synthetic fixture', local_synthesis=True, protected_export=False),
            listened=True, accepted_warnings=list(review.warnings), created_utc=STAMP))
    write_json(store.path, dict(kind='managed-voice-references', schema=1, revision=3, profiles=[
        dict(id=VOICE, state='prepared', versions=versions[:2], last_version=2,
             revocation=None, pending_delete=[]),
        dict(id=DELETED, state='deleted', versions=[], last_version=1,
             revocation=None, pending_delete=[versions[2]['reference']]),
    ]))
    write_json(store.activation_path, dict(schema=1, library_root=str(store.library_root),
        library_identity=list(store.root_identity), bindings={VOICE: dict(version=2,
            record_sha256='1'*64, voice_id='synthetic:local', engine_sha256='2'*64,
            languages=['uk', 'en'], reviewed_utc=STAMP)}))
    assert store._bindings()[VOICE]['version'] == 2
    return store


def media_fixture(root, committed, acknowledged, status):
    directory = root / media_backup.DIRECTORY
    job = directory / JOB
    preset = ConversionPreset(sample_rate=8000, channels=1, title='Синтетичний тест').to_dict()
    definition = dict(schema='carr-media-conversion/1', id=JOB, title='Три джерела',
        created=STAMP, processor={'ffmpeg_sha256': '1'*64, 'ffprobe_sha256': '2'*64},
        allowance=ConversionAllowance(disk_bytes=1024**2).to_dict(), inputs=[])
    for index in range(1, 4):
        retained = f'inputs/{index:06d}.media'
        definition['inputs'].append(dict(index=index, name='Одна назва.wav',
            origin=str(root / 'missing' / str(index) / 'Одна назва.wav'), retained=retained,
            **pcm(job / retained, index), container='wav', has_video=False,
            streams=[AudioStream(0, 'pcm_s16le', 8000, 1, .01, pcm_bits=16).to_dict()],
            stream_index=0, preset=preset))
    write_json(job / 'definition.json', definition)
    write_json(job / 'job.json', dict(schema='carr-media-job/1', id=JOB,
        definition_sha256=digest(definition), status=status, completed=acknowledged, total=3,
        updated=STAMP, run_id=RUN, message='Тест'))
    write_json(job / 'control.json', dict(schema='carr-media-control/1', id=JOB, run_id=RUN, action='pause'))
    write_json(directory / 'presets.json', dict(schema='carr-media-presets/1', presets={'Українська':preset}))
    for row in definition['inputs'][:committed]:
        name = output_name(row)
        result = job / 'results' / f"{row['index']:06d}"
        write_json(result / 'receipt.json', dict(schema='carr-media-output/1', job=JOB,
            definition_sha256=digest(definition), index=row['index'],
            source={key: row[key] for key in ('name', 'bytes', 'sha256')}, stream_index=0,
            preset=preset, processor=definition['processor'], output=dict(path=name,
                **pcm(result / name, -row['index']), codec='pcm_s16le', sample_rate=8000,
                channels=1, pcm_bits=16, decoded_frames=80)))
    (job / '.work-abcdefgh').mkdir()
    (job / '.work-abcdefgh' / 'partial.wav').write_bytes(b'incomplete')
    return definition


def prepare(root, committed=2, acknowledged=1, status='running'):
    source = root / 'Бібліотека'
    source.mkdir()
    voice = voice_fixture(source)
    definition = media_fixture(source, committed, acknowledged, status)
    draft = drafts.EvidenceDraft('бібліотека', 'тема', 'доказ', '1'*64, '2'*64,
        'Чернетка — не затверджена цитата', 'd'*32, '2026-01-01T00:00:00.000000Z')
    store = drafts.EvidenceDrafts(source)
    with exclusive_writer(source):
        _, prior = store._read()
        store._publish({draft.key: draft}, prior)
    stage = root / 'stage'
    backup = stage / 'backup'
    backup.mkdir(parents=True)
    with ExitStack() as guard:
        guard.enter_context(voice_profile_backup.snapshot_guard(source))
        guard.enter_context(media_backup.snapshot_guard(source))
        voice_profile_backup.validate_state_tree(None, source)
        media_backup.validate_state_tree(None, source)
        paths = (*voice_profile_backup.state_paths(source), *media_backup.state_paths(source), store.path)
        for path in paths:
            target = backup / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    original = backup / 'Оригінал.txt'
    original.write_text('Цитата.\n' * 200000, encoding='utf-8')
    with closing(sqlite3.connect(backup / 'synthetic.sqlite')) as db:
        db.executescript('''CREATE TABLE original(id INTEGER PRIMARY KEY, digest TEXT NOT NULL);
            CREATE TABLE revision(id INTEGER PRIMARY KEY, original INTEGER REFERENCES original(id));
            CREATE TABLE citation(id INTEGER PRIMARY KEY, revision INTEGER REFERENCES revision(id), text TEXT);
            CREATE TABLE bookmark(id INTEGER PRIMARY KEY, revision INTEGER REFERENCES revision(id), position INTEGER);
            CREATE TABLE voice(id TEXT PRIMARY KEY, version INTEGER, digest TEXT);
            CREATE TABLE job(id TEXT PRIMARY KEY, voice TEXT REFERENCES voice(id), acknowledged INTEGER);
            INSERT INTO revision VALUES(2, 1); INSERT INTO citation VALUES(3, 2, 'Цитата.');
            INSERT INTO bookmark VALUES(4, 2, 7);''')
        db.execute('INSERT INTO original VALUES(1, ?)', (sha256(original.read_bytes()).hexdigest(),))
        db.execute('INSERT INTO voice VALUES(?, 2, ?)', (VOICE, voice.reference(VOICE).sha256))
        db.execute('INSERT INTO job VALUES(?, ?, ?)', (JOB, VOICE, acknowledged))
        db.commit()
    expected = files(backup)
    archive.write_json(stage / archive.INVENTORY, dict(kind='synthetic-typed-portable-test', files=expected))
    return source, stage, expected, definition, draft


def validate(root, expected, definition, draft, committed, acknowledged):
    assert files(root) == expected
    voice_profile_backup.validate_state_tree(None, root)
    media_backup.validate_state_tree(None, root)
    voice = VoiceProfileStore(root)
    assert voice.reference(VOICE, version=1).sha256 != voice.reference(VOICE, version=2).sha256
    assert voice.snapshot().profile(DELETED)['state'] == 'deleted'
    assert not (voice.root / ('c'*32 + '.wav')).exists()
    assert not voice.activation_path.exists() and voice._bindings() == {}
    assert drafts.EvidenceDrafts(root).get(*draft.key) == draft
    job = root / media_backup.DIRECTORY / JOB
    assert not (job / '.work-abcdefgh').exists()
    assert media_conversion.read_definition(job) == definition
    receipts = media_conversion.verified_results(job, definition)
    assert [row['index'] for row in receipts] == list(range(1, committed + 1))
    assert json.loads((job / 'job.json').read_text(encoding='utf-8'))['completed'] == acknowledged
    with closing(sqlite3.connect(root / 'synthetic.sqlite')) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        row = db.execute('SELECT c.text,b.position,o.digest FROM citation c JOIN revision r ON c.revision=r.id JOIN original o ON r.original=o.id JOIN bookmark b ON b.revision=r.id').fetchone()
        assert row == ('Цитата.', 7, sha256((root / 'Оригінал.txt').read_bytes()).hexdigest())
        assert db.execute('SELECT j.id,v.version,v.digest,j.acknowledged FROM job j JOIN voice v ON j.voice=v.id').fetchone() == (JOB, 2, voice.reference(VOICE).sha256, acknowledged)


@pytest.mark.parametrize('encrypted', [False, True])
@pytest.mark.parametrize('committed,acknowledged,status', [(0,0,'prepared'), (2,1,'running'), (3,3,'complete')])
def test_typed_components_cross_portable_boundary(tmp_path, encrypted, committed, acknowledged, status):
    if encrypted:
        pytest.importorskip('cryptography')
    source, stage, expected, definition, draft = prepare(tmp_path, committed, acknowledged, status)
    packed = tmp_path / 'snapshot.zip'
    packed_receipt = archive.pack_directory(stage, packed)
    before = files(source)
    if encrypted:
        envelope = tmp_path / 'protected.carr'
        receipt = crypto.encrypt_file(packed, envelope, SECRET)
        assert receipt.sha256 == archive.hash_file(envelope)
        assert draft.text.encode() not in envelope.read_bytes()
        packed = tmp_path / 'decrypted.zip'
        assert crypto.decrypt_file(envelope, packed, SECRET).sha256 == packed_receipt['sha256']
    restored = archive.unpack_archive(packed, tmp_path / 'Відновлено')
    assert archive.read_json(restored / archive.INVENTORY)['files'] == expected
    validate(restored / 'backup', expected, definition, draft, committed, acknowledged)
    # Native verification may use lock files; the source itself was not restored or edited.
    assert files(source) == before
    assert VoiceProfileStore(source)._bindings()[VOICE]['version'] == 2


@pytest.mark.parametrize('encrypted', [False, True])
@pytest.mark.parametrize('component', ['voice', 'media-input', 'media-output', 'draft'])
def test_valid_zip_cannot_authorize_corrupted_typed_component(tmp_path, component, encrypted):
    if encrypted:
        pytest.importorskip('cryptography')
    _, stage, expected, definition, draft = prepare(tmp_path)
    root = stage / 'backup'
    job = root / media_backup.DIRECTORY / JOB
    if component == 'voice':
        path = VoiceProfileStore(root).root / ('b'*32 + '.wav')
        pcm(path, 3001, frames=24000)
        check = lambda r: voice_profile_backup.validate_state_tree(None, r)
    elif component == 'media-input':
        pcm(job / 'inputs' / '000001.media', 55)
        check = lambda r: media_backup.validate_state_tree(None, r)
    elif component == 'media-output':
        pcm(job / 'results' / '000001' / output_name(definition['inputs'][0]), 55)
        check = lambda r: media_backup.validate_state_tree(None, r)
    else:
        (root / drafts.FILENAME).write_bytes(b'{invalid')
        check = lambda r: drafts.EvidenceDrafts(r).get(*draft.key)
    packed = tmp_path / 'changed.zip'
    packed_receipt = archive.pack_directory(stage, packed)
    if encrypted:
        envelope = tmp_path / 'changed.carr'
        crypto.encrypt_file(packed, envelope, SECRET)
        packed = tmp_path / 'authenticated.zip'
        assert crypto.decrypt_file(envelope, packed, SECRET).sha256 == packed_receipt['sha256']
    restored = archive.unpack_archive(packed, tmp_path / 'private') / 'backup'
    assert files(restored) != expected
    with pytest.raises(ValueError):
        check(restored)


@pytest.mark.parametrize('boundary', ['pack', 'encrypt', 'decrypt', 'unpack'])
def test_cancelled_transport_can_retry_without_mutating_sources(tmp_path, boundary):
    if boundary in ('encrypt', 'decrypt'):
        pytest.importorskip('cryptography')
    source, stage, expected, definition, draft = prepare(tmp_path)
    before = files(source)
    staged = files(stage)
    stopped = False

    def progress(*args):
        nonlocal stopped
        stopped = True

    def cancelled():
        return stopped

    packed = tmp_path / 'snapshot.zip'
    if boundary == 'pack':
        with pytest.raises(InterruptedError):
            archive.pack_directory(stage, packed, cancelled=cancelled, on_status=progress)
        assert stopped and not packed.exists()
        stopped = False
    packed_receipt = archive.pack_directory(stage, packed)
    if boundary in ('encrypt', 'decrypt'):
        envelope = tmp_path / 'protected.carr'
        if boundary == 'encrypt':
            with pytest.raises(InterruptedError):
                crypto.encrypt_file(packed, envelope, SECRET, cancelled=cancelled, on_progress=progress)
            assert stopped and not envelope.exists()
            stopped = False
        envelope_receipt = crypto.encrypt_file(packed, envelope, SECRET)
        decrypted = tmp_path / 'decrypted.zip'
        if boundary == 'decrypt':
            with pytest.raises(InterruptedError):
                crypto.decrypt_file(envelope, decrypted, SECRET, cancelled=cancelled, on_progress=progress)
            assert stopped and not decrypted.exists()
            assert archive.hash_file(envelope) == envelope_receipt.sha256
            stopped = False
        assert crypto.decrypt_file(envelope, decrypted, SECRET).sha256 == packed_receipt['sha256']
        packed = decrypted
    if boundary == 'unpack':
        with pytest.raises(InterruptedError):
            archive.unpack_archive(packed, tmp_path / 'private-incomplete', cancelled=cancelled, on_status=progress)
        assert stopped
        # A partial unpack is caller-owned private staging, not published state.
        stopped = False
    restored = archive.unpack_archive(packed, tmp_path / 'retry') / 'backup'
    validate(restored, expected, definition, draft, 2, 1)
    assert files(source) == before and files(stage) == staged
