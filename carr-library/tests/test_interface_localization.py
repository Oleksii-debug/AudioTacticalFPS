"""Real English message, local-file/CAS and complete-backup boundaries.

Synthetic foreign catalogs prove structural admission only. They are never
claimed as translated UI, reviewed language quality, native wx or NVDA.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess

import pytest

from carr_library import interface_localization as module
from carr_library.application import LibraryApp
from carr_library.ingest.writer_guard import WriterBusy, exclusive_writer
from carr_library.library_backup import create_backup, restore_backup, verify_backup


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':')) + '\n').encode('utf-8')


def candidate(locale='uk'):
    value = json.loads(module.english_pack().raw)
    label = 'Українська' if locale == 'uk' else 'Словацька'
    entry = next(row for row in module.load_catalog().entries if row.label_uk == label)
    value.update(locale=locale, language_id=entry.id,
                 provenance='Synthetic structural candidate, not reviewed translations.')
    value['messages']['locale.title'] = 'Синтетична назва' if locale == 'uk' else 'Syntetický názov'
    return value



def unavailable_preference(locale='uk'):
    pack = module.validate_pack(encode(candidate(locale)))
    return replace(module.InterfacePreference(), locale=locale,
                   language_id=pack.language_id, pack_sha256=pack.sha256)


def selected_store(tmp_path):
    root = tmp_path / 'selected'
    root.mkdir()
    store = module.InterfacePreferenceStore(root)
    assert store.load() == module.InterfacePreference()
    return store


@pytest.mark.parametrize('text', [
    'A literal {quoted} value, &not a command.',
    'Незмінний оригінал українською — шлях C:\\Джерела\\книга.txt',
    'Pôvodná slovenská citácia; {value.__class__} stays literal.',
])
def test_stdlib_english_boundary_substitutes_user_data_after_message_selection(text):
    import gettext
    assert isinstance(module.MESSAGES, gettext.NullTranslations)
    assert module.load_catalog().get(module.ENGLISH_LANGUAGE_ID).label_uk == 'Англійська'
    pack = module.english_pack()
    assert len(pack.messages) == 82
    assert module.preference_for_pack(pack) == module.InterfacePreference()
    active, notice = module.resolve_preference(module.InterfacePreference())
    assert active is module.MESSAGES and notice == ''
    assert active.text('keyboard.row', label=text, shortcut='Ctrl+J') == text + ' — Ctrl+J'
    assert active.text('keyboard.save_failed', error=text) == 'Shortcuts were not saved. ' + text
    with pytest.raises(ValueError, match='Unknown'):
        active.text(text)
    with pytest.raises(ValueError, match='named fields'):
        active.text('keyboard.row', label=text)
    with pytest.raises(ValueError, match='plain finite'):
        active.text('keyboard.row', label=object(), shortcut='Ctrl+J')


@pytest.mark.parametrize('locale', ['uk', 'sk'])
def test_complete_candidate_cannot_claim_application_activation_or_change_saved_choice(tmp_path, locale):
    store = selected_store(tmp_path)
    store.save(module.english_pack())
    before = store.path.read_bytes()
    pack = module.validate_pack(encode(candidate(locale)))
    assert len(pack.messages) == 82 and pack.locale == locale
    assert module.UNCONVERTED_SURFACES
    with pytest.raises(ValueError, match='migration is incomplete'):
        store.save(pack)
    assert store.path.read_bytes() == before
    requested = replace(module.InterfacePreference(), locale=locale,
                        language_id=pack.language_id, pack_sha256=pack.sha256)
    active, notice = module.resolve_preference(requested)
    assert active is module.MESSAGES and 'English is active for the entire interface' in notice
    assert active.text('locale.title') == 'Interface language'
    assert requested.locale == locale


@pytest.mark.parametrize('damage', [
    'missing', 'unknown', 'schema', 'inventory', 'missing-field', 'attribute',
    'nested-format', 'conversion', 'language', 'empty-name', 'control',
    'mnemonic', 'nonfinite', 'duplicate',
])
def test_incomplete_or_ambiguous_pack_is_refused_before_any_activation(damage):
    value = candidate()
    messages = value['messages']
    if damage == 'missing':
        del messages['launcher.status_name']
    elif damage == 'unknown':
        messages['unreviewed.execute'] = 'never'
    elif damage == 'schema':
        value['schema'] = 'carr-interface-pack/999'
    elif damage == 'inventory':
        value['inventory_sha256'] = '0' * 64
    elif damage == 'missing-field':
        messages['keyboard.row'] = '{label}'
    elif damage == 'attribute':
        messages['keyboard.row'] = '{label.__class__} {shortcut}'
    elif damage == 'nested-format':
        messages['keyboard.row'] = '{label:{shortcut}}'
    elif damage == 'conversion':
        messages['keyboard.row'] = '{label!r} {shortcut}'
    elif damage == 'language':
        value['language_id'] = 'selected-' + '0' * 24
    elif damage == 'empty-name':
        messages['keyboard.filter_name'] = ''
    elif damage == 'control':
        messages['locale.title'] = 'bad\x00label'
    elif damage == 'mnemonic':
        messages['keyboard.reset_all'] = '&Again'
    if damage == 'nonfinite':
        raw = encode(value).replace(b'"locale":"uk"', b'"locale":NaN')
    elif damage == 'duplicate':
        raw = encode(value).replace(b'"locale":"uk"', b'"locale":"uk","locale":"sk"')
    else:
        raw = encode(value)
    with pytest.raises(ValueError):
        module.validate_pack(raw)
    assert module.MESSAGES.text('locale.title') == 'Interface language'


@pytest.mark.parametrize('shape', ['ordinary', 'hardlink', 'oversized'])
def test_candidate_admission_uses_actual_bounded_plain_file(tmp_path, shape):
    path = tmp_path / 'candidate.json'
    raw = encode(candidate())
    path.write_bytes(raw)
    if shape == 'hardlink':
        alias = tmp_path / 'alias.json'
        os.link(path, alias)
        with pytest.raises(ValueError, match='bounded regular'):
            module.read_pack(alias)
        assert path.read_bytes() == raw and alias.read_bytes() == raw
    elif shape == 'oversized':
        path.write_bytes(b' ' * (module.MAX_PACK_BYTES + 1))
        with pytest.raises(ValueError, match='bounded regular'):
            module.read_pack(path)
        assert path.stat().st_size == module.MAX_PACK_BYTES + 1
    else:
        pack = module.read_pack(path)
        assert pack.raw == raw and pack.sha256 == sha256(raw).hexdigest()
        assert path.read_bytes() == raw


def test_actual_preference_first_read_save_reopen_and_noop(tmp_path):
    store = selected_store(tmp_path)
    assert not store.path.exists() and list(store.root.iterdir()) == []
    result = store.save(module.english_pack())
    before, info = store.path.read_bytes(), store.path.stat()
    assert json.loads(before) == result.to_dict()
    reopened = module.InterfacePreferenceStore(store.root)
    assert reopened.load() == result
    assert reopened.save(module.english_pack()) == result
    assert store.path.read_bytes() == before
    assert store.path.stat().st_mtime_ns == info.st_mtime_ns
    assert not list(store.root.glob('.interface-language-*.tmp'))


@pytest.mark.parametrize('change', ['different', 'same-bytes-replacement', 'deletion'])
def test_actual_competing_file_change_cannot_be_overwritten(tmp_path, change):
    store = selected_store(tmp_path)
    store.save(module.english_pack())
    old = store.path.read_bytes()
    store.load()
    if change == 'different':
        current = encode(unavailable_preference().to_dict())
        store.path.write_bytes(current)
    elif change == 'same-bytes-replacement':
        stage = store.root / 'other-window.json'
        stage.write_bytes(old)
        old_info = store.path.stat()
        os.replace(stage, store.path)
        assert (store.path.stat().st_dev, store.path.stat().st_ino) != (old_info.st_dev, old_info.st_ino)
        current = old
    else:
        store.path.unlink()
        current = None
    with pytest.raises(module.InterfaceLanguageChanged, match='another window'):
        store.save(module.english_pack())
    assert (store.path.read_bytes() if store.path.exists() else None) == current
    assert not list(store.root.glob('.interface-language-*.tmp'))


@pytest.mark.parametrize('stage,raises', [('early', False), ('early', True), ('late', False), ('late', True)])
def test_original_cancellation_before_publication_preserves_file_and_owned_stage(tmp_path, stage, raises):
    store = selected_store(tmp_path)
    original = RuntimeError('Original locale cancellation')
    observations = []
    def cancelled():
        staged = bool(list(store.root.glob('.interface-language-*.tmp')))
        observations.append(staged)
        if stage == 'late' and not staged:
            return False
        if raises:
            raise original
        return True
    with pytest.raises(RuntimeError if raises else module.InterfaceLanguageCancelled) as error:
        store.save(module.english_pack(), cancelled=cancelled)
    if raises:
        assert error.value is original
    assert observations and (stage != 'late' or any(observations))
    assert not store.path.exists()
    assert not list(store.root.glob('.interface-language-*.tmp'))


def test_real_root_replacement_or_native_denial_retains_ownership(tmp_path):
    store = selected_store(tmp_path)
    moved = tmp_path / 'original-root'
    original_identity = store.root_identity
    denial, attempted = [], []
    def changed():
        if not attempted and list(store.root.glob('.interface-language-*.tmp')):
            attempted.append(True)
            try:
                store.root.rename(moved)
            except PermissionError as error:
                assert os.name == 'nt' and error.winerror == 5
                denial.append(error)
                raise
            store.root.mkdir()
            (store.root / 'new-owner.txt').write_text('Keep new owner', encoding='utf-8')
        return False
    with pytest.raises((module.InterfaceLanguageChanged, PermissionError)) as error:
        store.save(module.english_pack(), cancelled=changed)
    assert attempted
    if denial:
        assert error.value is denial[0]
        assert store.root_identity == original_identity
        assert module._root_identity(store.root) == original_identity
        assert not moved.exists() and not store.path.exists()
        assert not list(store.root.glob('.interface-language-*.tmp'))
    else:
        assert isinstance(error.value, module.InterfaceLanguageChanged)
        assert (store.root / 'new-owner.txt').read_text(encoding='utf-8') == 'Keep new owner'
        assert not store.path.exists()
        assert not (moved / module.PREFERENCE_FILENAME).exists()
        assert len(list(moved.glob('.interface-language-*.tmp'))) == 1


@pytest.mark.parametrize('shape', ['directory', 'hardlink'])
def test_preference_load_rejects_actual_unsafe_shape_without_modification(tmp_path, shape):
    store = selected_store(tmp_path)
    if shape == 'directory':
        store.path.mkdir()
        original = None
    else:
        original = store.root / 'original.json'
        original.write_bytes(encode(module.InterfacePreference().to_dict()))
        os.link(original, store.path)
    with pytest.raises(ValueError):
        store.load()
    assert store.path.is_dir() if shape == 'directory' else store.path.read_bytes() == original.read_bytes()


def test_existing_library_writer_blocks_preference_save(tmp_path):
    store = selected_store(tmp_path)
    with exclusive_writer(store.root):
        with pytest.raises(WriterBusy):
            store.save(module.english_pack())
    assert not store.path.exists()


@pytest.mark.parametrize('after_publication', [False, True])
def test_original_publication_error_reports_actual_committed_state(tmp_path, monkeypatch, after_publication):
    store = selected_store(tmp_path)
    previous = encode(unavailable_preference().to_dict())
    store.path.write_bytes(previous)
    store.load()
    original = OSError('Actual publication boundary control')
    real = module._files.replace_json_file
    def fail(stage, destination):
        if after_publication:
            real(stage, destination)
        raise original
    monkeypatch.setattr(module._files, 'replace_json_file', fail)
    with pytest.raises(OSError) as error:
        store.save(module.english_pack())
    assert error.value is original
    assert bool(getattr(original, 'interface_preference_committed', False)) is after_publication
    if after_publication:
        assert module.validate_preference(store.path.read_bytes()) == module.InterfacePreference()
    else:
        assert store.path.read_bytes() == previous
    assert not list(store.root.glob('.interface-language-*.tmp'))


def library(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Locale preservation')
    text = 'Незмінний оригінал. Pôvodný slovenský text. {literal}'
    assert app.add_text(workspace, 'Unchanged user title', text, edition_id='original')['state'] == 'complete'
    return app, workspace, text


def backup_path(directory, manifest):
    field, prefix = ('filename', directory) if manifest['version'] == 3 else ('path', directory / 'sidecars')
    row = next(row for row in manifest['sidecars'] if row[field] == module.PREFERENCE_FILENAME)
    return prefix / module.PREFERENCE_FILENAME, row


@pytest.mark.parametrize('route', ['standard', 'large-source-v1'])
@pytest.mark.parametrize('requested', ['en', 'uk'])
def test_actual_complete_backup_and_restore_preserve_passive_request_and_originals(tmp_path, monkeypatch, route, requested):
    app, workspace, text = library(tmp_path)
    store = module.InterfacePreferenceStore(app.root)
    store.load()
    store.save(module.english_pack())
    if requested == 'uk':
        store.path.write_bytes(encode(unavailable_preference().to_dict()))
    raw = store.path.read_bytes()
    original_hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.glob('*.txt')}
    forbidden = lambda *a, **k: pytest.fail('Passive locale backup activated an external runtime.')
    monkeypatch.setattr(subprocess.Popen, '__init__', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    destination = tmp_path / 'backup'
    digest = create_backup(app, destination, **(
        {'capacity_profile': route} if route != 'standard' else {}))
    manifest = verify_backup(destination, digest)
    assert manifest['version'] == (5 if route == 'standard' else 6)
    path, _ = backup_path(destination, manifest)
    assert path.read_bytes() == raw
    backup_before = (destination / 'manifest.json').read_bytes()
    restored = restore_backup(destination, tmp_path / 'restored', digest)
    restored_store = module.InterfacePreferenceStore(restored)
    preference = restored_store.load()
    assert preference.locale == requested and restored_store.path.read_bytes() == raw
    active, notice = module.resolve_preference(preference)
    assert active is module.MESSAGES
    assert bool(notice) is (requested != 'en')
    other = LibraryApp(restored)
    assert other.edition_metadata(workspace, 'original').title == 'Unchanged user title'
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in other.assets_dir.glob('*.txt')} == original_hashes
    assert (destination / 'manifest.json').read_bytes() == backup_before
    assert path.read_bytes() == raw and store.path.read_bytes() == raw


@pytest.mark.parametrize('route', ['standard', 'large-source-v1'])
@pytest.mark.parametrize('damage', ['unknown', 'digest', 'locale', 'language'])
def test_resigned_invalid_locale_sidecar_is_refused_by_actual_restore(tmp_path, route, damage):
    app, _, _ = library(tmp_path)
    store = module.InterfacePreferenceStore(app.root)
    store.load()
    store.save(module.english_pack())
    directory = tmp_path / 'backup'
    create_backup(app, directory, **({'capacity_profile': route} if route != 'standard' else {}))
    manifest = json.loads((directory / 'manifest.json').read_bytes())
    path, row = backup_path(directory, manifest)
    value = json.loads(path.read_bytes())
    if damage == 'unknown':
        value['execute'] = 'never'
    elif damage == 'digest':
        value['pack_sha256'] = 'invalid'
    elif damage == 'language':
        value['language_id'] = 'selected-' + '0' * 24
    else:
        value['locale'] = True
    raw = encode(value)
    path.write_bytes(raw)
    row.update(size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    encoded_manifest = encode(manifest)
    (directory / 'manifest.json').write_bytes(encoded_manifest)
    destination = tmp_path / 'refused'
    with pytest.raises(ValueError):
        restore_backup(directory, destination, sha256(encoded_manifest).hexdigest())
    assert not destination.exists() and path.read_bytes() == raw
    assert module.validate_preference(store.path.read_bytes()) == module.InterfacePreference()


def test_actual_backup_blocks_first_preference_save_and_retains_absence(tmp_path, monkeypatch):
    from carr_library import library_backup
    app, _, _ = library(tmp_path)
    store = module.InterfacePreferenceStore(app.root)
    store.load()
    real = library_backup._sidecar_inventory
    observed = []
    def inventory(*args, **kwargs):
        if not observed:
            with pytest.raises(WriterBusy):
                store.save(module.english_pack())
            observed.append(True)
            assert not store.path.exists()
        return real(*args, **kwargs)
    monkeypatch.setattr(library_backup, '_sidecar_inventory', inventory)
    digest = create_backup(app, tmp_path / 'snapshot')
    restored = restore_backup(tmp_path / 'snapshot', tmp_path / 'restored', digest)
    assert observed and not (restored / module.PREFERENCE_FILENAME).exists()
    store.save(module.english_pack())
    assert module.validate_preference(store.path.read_bytes()) == module.InterfacePreference()


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('mutation', ['in-place', 'replacement', 'same-byte-replacement'])
def test_returning_observer_cannot_publish_changed_stage_or_remove_a_new_owner(tmp_path, existing, mutation):
    store = selected_store(tmp_path)
    previous = encode(unavailable_preference().to_dict()) if existing else None
    if previous is not None:
        store.path.write_bytes(previous)
        store.load()
    observed, injected = [], []
    def cancelled():
        stages = list(store.root.glob('.interface-language-*.tmp'))
        if stages and not observed:
            stage = stages[0]
            original = stage.read_bytes()
            changed = original.replace(b'"locale":"en"', b'"locale":"uk"')
            assert changed != original
            payload = original if mutation == 'same-byte-replacement' else changed
            if mutation == 'in-place':
                stage.write_bytes(payload)
            else:
                other = store.root / 'replacement-stage.json'
                other.write_bytes(payload)
                old = stage.stat()
                os.replace(other, stage)
                assert (stage.stat().st_dev, stage.stat().st_ino) != (old.st_dev, old.st_ino)
            observed.append(stage)
            injected.append(payload)
        return False
    with pytest.raises(module.InterfaceLanguageChanged, match='stage|bytes'):
        store.save(module.english_pack(), cancelled=cancelled)
    assert observed
    assert (store.path.read_bytes() if store.path.exists() else None) == previous
    if mutation == 'in-place':
        assert not observed[0].exists()
    else:
        assert observed[0].read_bytes() == injected[0]


@pytest.mark.parametrize('field', ['pack_sha256', 'inventory_sha256'])
def test_unavailable_pack_identity_is_passive_but_fabricated_catalog_identity_is_refused(field):
    value = module.InterfacePreference().to_dict()
    value[field] = '0' * 64
    preference = module.validate_preference(encode(value))
    active, notice = module.resolve_preference(preference)
    assert active is module.MESSAGES and 'English is active for the entire interface' in notice
    assert preference.to_dict() == value
    value['language_id'] = 'selected-' + '0' * 24
    with pytest.raises(ValueError, match='canonical catalog'):
        module.validate_preference(encode(value))
