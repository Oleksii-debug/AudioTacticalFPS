"""Full backup and source-bound recovery of completed live-reading cursors."""
from dataclasses import replace

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.reader.live_speech import SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.reader.reading_state import ReadingState


def test_live_reading_checkpoint_roundtrips_source_page_and_exact_text_cursor(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Exact live reading')
    book = app.add_text(workspace, 'Original', 'First page.\fДругий текст 😀. Still original.')
    page = ReadingDesk(app, workspace, book['edition']).page(2)
    session = SpeechSession(app.root, page.raw_text, SpeechSettings('fixture:voice', 'en'),
                            SpeechSelection(0, len(page.raw_text)), location=page.location)
    try:
        session.cursor = 14
        session.checkpoint()
    finally:
        session.close()
    before = SpeechPositionStore(app.root).path.read_bytes()
    backup = tmp_path / 'snapshot'
    digest = create_backup(app, backup)
    verify_backup(backup, digest)
    restored = LibraryApp(restore_backup(backup, tmp_path / 'restored', digest))
    store = SpeechPositionStore(restored.root)
    assert store.path.read_bytes() == before and store.path.stat().st_nlink == 1
    assert store.load(page.raw_text, page.location)['cursor'] == 14
    assert ReadingState(restored.root).resume(workspace, book['edition']) == page.location
    assert ReadingDesk(restored, workspace, book['edition']).validate(page.location) == page
    assert not (backup / 'carr-live-reading').exists()
    assert ReadingDesk(app, workspace, book['edition']).page(2) == page


@pytest.mark.parametrize('field,value', [('workspace', 'another-library'), ('edition', 'another-book'),
                                        ('revision', 'another-revision'), ('index', 999),
                                        ('asset_sha256', '0' * 64)])
def test_outer_backup_rejects_typed_but_foreign_live_reading_source_binding(tmp_path, field, value):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Exact live reading')
    book = app.add_text(workspace, 'Original', 'Exact source text.')
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    SpeechPositionStore(app.root).remember(page.raw_text, 1, SpeechSettings('fixture:voice', 'en'),
                                          replace(page.location, **{field: value}))
    with pytest.raises(ValueError, match='location disagrees'):
        create_backup(app, tmp_path / 'rejected')
    assert not (tmp_path / 'rejected' / 'manifest.json').exists()


def test_new_revision_does_not_retarget_a_restored_historical_cursor(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Exact live reading')
    book = app.add_text(workspace, 'Original', 'Exact source text.')
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    SpeechPositionStore(app.root).remember(page.raw_text, 5, SpeechSettings('fixture:voice', 'en'), page.location)
    app.update_metadata(workspace, book['edition'], title='Changed title')
    digest = create_backup(app, tmp_path / 'snapshot')
    restored = LibraryApp(restore_backup(tmp_path / 'snapshot', tmp_path / 'restored', digest))
    new_page = ReadingDesk(restored, workspace, book['edition']).page(1)
    assert new_page.location.revision != page.location.revision
    store = SpeechPositionStore(restored.root)
    assert store.load(new_page.raw_text, new_page.location) is None
    assert store.load(page.raw_text, page.location)['cursor'] == 5



def test_optional_pause_settings_roundtrip_passively_with_exact_source(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Paced source')
    original = 'One. Two.\n\nThree.\fFinal section.'
    book = app.add_text(workspace, 'Unchanged source', original)
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    settings = SpeechSettings('fixture:voice', 'en', sentence_pause_ms=125,
                              paragraph_pause_ms=250, section_pause_ms=375)
    store = SpeechPositionStore(app.root)
    store.remember(page.raw_text, 4, settings, page.location)
    before = store.path.read_bytes()
    archive = tmp_path / 'snapshot'
    digest = create_backup(app, archive)
    verify_backup(archive, digest)
    restored = LibraryApp(restore_backup(archive, tmp_path / 'restored', digest))
    recovered = SpeechPositionStore(restored.root)
    assert recovered.path.read_bytes() == before
    row = recovered.load(page.raw_text, page.location)
    assert SpeechSettings(**row['settings']) == settings and row['cursor'] == 4
    assert ReadingDesk(restored, workspace, book['edition']).page(1) == page
    assert store.path.read_bytes() == before
    assert not (restored.root / 'carr-live-reading').exists()


@pytest.mark.parametrize('name,value', [
    ('sentence_pause_ms', True), ('paragraph_pause_ms', -1),
    ('section_pause_ms', 30001), ('sentence_pause_ms', 1.5),
    ('unexpected_pause_mode', 2),
])
def test_malformed_pause_settings_are_rejected_before_backup_publication(tmp_path, name, value):
    import json
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Paced source')
    book = app.add_text(workspace, 'Unchanged source', 'One. Next.')
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    store = SpeechPositionStore(app.root)
    store.remember(page.raw_text, 0, SpeechSettings('fixture:voice', 'en'), page.location)
    value_json = json.loads(store.path.read_bytes())
    value_json['positions'][0]['settings'][name] = value
    malformed = json.dumps(value_json, ensure_ascii=False).encode('utf-8')
    store.path.write_bytes(malformed)
    archive = tmp_path / 'refused'
    with pytest.raises(ValueError):
        create_backup(app, archive)
    assert store.path.read_bytes() == malformed and not (archive / 'manifest.json').exists()
    assert ReadingDesk(app, workspace, book['edition']).page(1) == page


def test_explicit_voice_preferences_restore_passively_with_the_original_cursor(tmp_path, monkeypatch):
    from carr_library.audio.engines import Voice
    from carr_library.reader.live_speech import VoicePreferences
    import carr_library.runtime_settings as runtime_settings
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Saved local voice preferences')
    book = app.add_text(workspace, 'Original', 'Exact source 😀.')
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    store = SpeechPositionStore(app.root)
    store.remember(page.raw_text, 5, SpeechSettings('fixture:voice', 'en'), page.location)
    voice = Voice('fixture:voice', 'Reviewed local voice', ('en',), 'fixture', revision='one')
    preferences = VoicePreferences().favorite(voice.id).for_language('en', voice)
    store.save_preferences(preferences)
    before = store.path.read_bytes()
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry',
                        lambda *a, **k: pytest.fail('Backup or recovery activated a local voice.'))
    digest = create_backup(app, tmp_path / 'snapshot')
    verify_backup(tmp_path / 'snapshot', digest)
    restored = LibraryApp(restore_backup(tmp_path / 'snapshot', tmp_path / 'restored', digest))
    recovered = SpeechPositionStore(restored.root)
    assert recovered.path.read_bytes() == before
    assert recovered.preferences() == preferences
    assert recovered.preferences().selected('en', []) is None
    assert recovered.load(page.raw_text, page.location)['cursor'] == 5
    assert ReadingDesk(restored, workspace, book['edition']).validate(page.location) == page
    assert store.path.read_bytes() == before


def test_backup_refuses_malformed_voice_defaults_before_publication(tmp_path):
    import json
    from carr_library.audio.jobs import atomic_json
    from carr_library.audio.engines import Voice
    from carr_library.reader.live_speech import VoicePreferences
    app = LibraryApp(tmp_path / 'library')
    voice = Voice('fixture:voice', 'Reviewed local voice', ('en',), 'fixture', revision='one')
    store = SpeechPositionStore(app.root)
    store.save_preferences(VoicePreferences().for_language('en', voice))
    value = json.loads(store.path.read_bytes())
    value['voice_preferences']['defaults'][0]['signature'] = 'not-a-reviewed-identity'
    atomic_json(store.path, value)
    before = store.path.read_bytes()
    with pytest.raises(ValueError):
        create_backup(app, tmp_path / 'refused')
    assert store.path.read_bytes() == before
    assert not (tmp_path / 'refused' / 'manifest.json').exists()
