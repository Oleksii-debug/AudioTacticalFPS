"""Typed voice graph preservation with real PCM, catalog and native lock.

This copies only the producer's admitted paths to a separate directory; the
complete LibraryApp backup/restore pipeline has its own integration suite.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import wave

from filelock import FileLock
import pytest

from carr_library.audio import voice_profile_backup as backup
from carr_library.audio.voice_profiles import VoiceProfileStore


TIME = '2026-01-01T00:00:00+00:00'
ACTIVE, REVOKED, DELETED = ('1' * 32, '2' * 32, '3' * 32)


def write_wav(path, sample):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(struct.pack('<h', sample) * 24000)


def write_catalog(store, catalog):
    store.path.write_text(json.dumps(catalog, ensure_ascii=False), encoding='utf-8')


def version(store, name, number, sample):
    path = store.root / (name * 32 + '.wav')
    write_wav(path, sample)
    review = store.inspect_reference(path)
    return {'version': number, 'name': 'Голос тестовий', 'speaker': 'Синтетичний зразок',
            'languages': ['uk', 'en'],
            'reference': {'filename': path.name, 'sha256': review.sha256,
                          'size_bytes': review.size_bytes},
            'audio': review.audio, 'source': {'kind': 'file', 'name': 'Зразок.wav'},
            'consent': {'authority': 'self', 'statement': 'Synthetic fixture only',
                        'local_synthesis': True, 'protected_export': False},
            'listened': True, 'accepted_warnings': list(review.warnings), 'created_utc': TIME}


@pytest.fixture
def graph(tmp_path):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    store = VoiceProfileStore(root)
    store.root.mkdir(parents=True)
    first = version(store, 'a', 1, 2000)
    second = version(store, 'b', 2, 3000)
    revoked = version(store, 'c', 1, 4000)
    deleted = version(store, 'd', 1, 5000)['reference']
    orphan = store.root / ('e' * 32 + '.wav')
    orphan.write_bytes(b'Inert unreviewed crash copy')
    catalog = {'kind': 'managed-voice-references', 'schema': 1, 'revision': 4,
               'profiles': [
        {'id': ACTIVE, 'state': 'prepared', 'versions': [first, second], 'last_version': 2,
         'revocation': None, 'pending_delete': []},
        {'id': REVOKED, 'state': 'revoked', 'versions': [revoked], 'last_version': 1,
         'revocation': {'reason': 'Synthetic revocation', 'created_utc': TIME}, 'pending_delete': []},
        {'id': DELETED, 'state': 'deleted', 'versions': [], 'last_version': 1,
         'revocation': None, 'pending_delete': [deleted]},
    ]}
    write_catalog(store, catalog)
    store.activation_path.parent.mkdir(parents=True)
    store.activation_path.write_text(json.dumps({'schema': 1,
        'library_root': str(store.library_root), 'library_identity': list(store.root_identity),
        'bindings': {ACTIVE: {'version': 2, 'record_sha256': 'a' * 64,
            'voice_id': 'synthetic:local', 'engine_sha256': 'b' * 64,
            'languages': ['uk', 'en'], 'reviewed_utc': TIME}}}), encoding='utf-8')
    assert store._bindings()[ACTIVE]['version'] == 2
    return store, catalog


def test_typed_graph_copy_preserves_versions_and_inert_tombstones(graph, tmp_path):
    source, catalog = graph
    initial = source.snapshot()
    with backup.snapshot_guard(source.library_root):
        paths = backup.state_paths(source.library_root)
        backup.validate_state_tree(None, source.library_root)
        hashes = {p.relative_to(source.library_root): sha256(p.read_bytes()).hexdigest() for p in paths}
        target = tmp_path / 'Відновлено'
        target.mkdir()
        for path in paths:
            dest = target / path.relative_to(source.library_root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    restored = VoiceProfileStore(target)
    backup.validate_state_tree(None, target)
    assert restored.snapshot() == initial
    assert {p.relative_to(target): sha256(p.read_bytes()).hexdigest()
            for p in backup.state_paths(target)} == hashes
    assert len(hashes) == 5
    assert restored.reference(ACTIVE, version=1).sha256 == catalog['profiles'][0]['versions'][0]['reference']['sha256']
    assert restored.reference(ACTIVE).sha256 == catalog['profiles'][0]['versions'][1]['reference']['sha256']
    assert restored.snapshot().profile(REVOKED)['state'] == 'revoked'
    assert restored.snapshot().profile(DELETED)['pending_delete'] == catalog['profiles'][2]['pending_delete']
    assert not (restored.root / ('d' * 32 + '.wav')).exists()
    assert (source.root / ('d' * 32 + '.wav')).exists()
    assert (restored.root / ('e' * 32 + '.wav')).read_bytes() == b'Inert unreviewed crash copy'
    assert not restored.activation_path.exists() and restored._bindings() == {}
    with pytest.raises(ValueError, match='deleted'):
        restored.reference(DELETED)


def test_actual_catalog_mutation_during_inventory_rejected(graph, monkeypatch):
    store, catalog = graph
    original = backup._regular
    changed = False
    def mutate(path):
        nonlocal changed
        if path.name == 'a' * 32 + '.wav' and not changed:
            changed = True
            updated = deepcopy(catalog)
            updated['revision'] += 1
            active = updated['profiles'][0]
            active['state'] = 'deleted'
            active['pending_delete'] = [v['reference'] for v in active['versions']]
            active['versions'] = []
            write_catalog(store, updated)
        return original(path)
    monkeypatch.setattr(backup, '_regular', mutate)
    with pytest.raises(ValueError, match='catalog changed'):
        backup.state_paths(store.library_root)
    assert changed and store.snapshot().revision == 5
    assert 'a' * 32 + '.wav' not in {p.name for p in backup.state_paths(store.library_root)}


def test_real_pcm_replacement_rejected(graph):
    store, _ = graph
    write_wav(store.root / ('b' * 32 + '.wav'), 3001)
    with pytest.raises(ValueError, match='differs'):
        backup.validate_state_tree(None, store.library_root)


def test_native_guard_conflict_and_reacquire(graph):
    store, _ = graph
    with FileLock(store.root / '.profiles.lock', timeout=0):
        with pytest.raises(RuntimeError, match='active'):
            with backup.snapshot_guard(store.library_root):
                pytest.fail('Snapshot admitted while writer held native lock')
    with backup.snapshot_guard(store.library_root):
        backup.validate_state_tree(None, store.library_root)


def test_explicit_foreign_binding_cannot_activate_relocated_root(graph, tmp_path):
    source, _ = graph
    target = tmp_path / 'foreign'
    target.mkdir()
    store = VoiceProfileStore(target)
    store.activation_path.parent.mkdir(parents=True)
    shutil.copyfile(source.activation_path, store.activation_path)
    with pytest.raises(ValueError, match='another local library'):
        store._bindings()
