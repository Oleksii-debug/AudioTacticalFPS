"""Local component authority, ownership and reviewed-input regression contracts.

Fixtures never execute a downloaded interpreter or claim dictionary quality.
The native qualification separately uses the complete fixed upstream assets.
"""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import zipfile

import pytest

from carr_library.reader import language_setup as setup
from carr_library.reader import spell_worker
from carr_library.assistant import translation_setup


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def archive_bytes(name='module.py', raw=b'original reviewed input'):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
        archive.writestr(name, raw)
    return stream.getvalue()


@pytest.fixture
def component(tmp_path, monkeypatch):
    from carr_library import native_runtime, preferences
    settings = tmp_path / 'machine-preferences' / 'settings.json'
    monkeypatch.setattr(preferences, 'preference_file', lambda: settings)
    monkeypatch.setattr(native_runtime, '_discover', lambda: None)
    payloads = {'en_US.aff': b'SET UTF-8\n', 'en_US.dic': b'2\nbook\nword\n',
                'README_en_US.txt': b'Original fixture notices, retained exactly.\n'}
    rows = [{'path': name, 'url': 'https://raw.githubusercontent.com/unit/fixture/' + name,
             'bytes': len(raw), 'max_bytes': len(raw), 'sha256': checksum(raw)}
            for name, raw in payloads.items()]
    monkeypatch.setitem(setup.COMPONENTS, 'en-dictionary', {
        'label': 'English spelling dictionary', 'licenses': 'fixture source notices', 'files': rows})
    library = tmp_path / 'library'
    library.mkdir()
    (library / 'library.sqlite').write_bytes(b'captured database identity; no application execution')
    reservations, downloads = [], []
    class Broker:
        @contextmanager
        def reserve(self, request, **kwargs):
            reservations.append(request)
            yield
    monkeypatch.setattr(setup.ResourceBroker, 'for_app', lambda *a, **kw: Broker())
    def download(row, path, *, cancelled, progress):
        setup._stop(cancelled)
        downloads.append(row['path'])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(payloads[row['path']])
    monkeypatch.setattr(setup, '_download', download)
    return SimpleNamespace(library=library, destination=tmp_path / 'component',
                           payloads=payloads, plan=setup.plan('en-dictionary'),
                           downloads=downloads, reservations=reservations, download=download, settings=settings)


def install_fixture(component, **kwargs):
    return setup.install(component.library, component.destination, component.plan,
                         approved=True, **kwargs)


def test_declined_installation_does_not_download_or_write(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, '_download', lambda *a, **kw: pytest.fail('Download before consent'))
    with pytest.raises(PermissionError):
        setup.install(tmp_path / 'absent-library', tmp_path / 'output', {}, approved=False)
    assert not list(tmp_path.iterdir())


def test_changed_reviewed_plan_cannot_authorize_another_input(component):
    component.plan['files'][0]['url'] = 'https://other.example/data'
    with pytest.raises(ValueError, match='plan changed'):
        install_fixture(component)
    assert not component.downloads and not component.destination.exists()


def test_complete_fixed_component_retains_notices_and_does_not_change_library(component):
    database = (component.library / 'library.sqlite').read_bytes()
    root = install_fixture(component)
    proof = setup.verify_component(root, 'en-dictionary')
    assert root == component.destination and proof['files'] == 4
    assert all((root / name).read_bytes() == raw for name, raw in component.payloads.items())
    assert (component.library / 'library.sqlite').read_bytes() == database
    assert list(component.library.iterdir()) == [component.library / 'library.sqlite']
    assert len(component.reservations) == 1
    assert component.reservations[0].cpu_slots == 1
    assert component.reservations[0].memory_bytes == 128 * 1024 ** 2
    assert not list(root.parent.glob('.language-*'))
    from carr_library.preferences import selected_spelling_dictionary
    assert selected_spelling_dictionary(component.settings) == root / 'en_US.aff'
    assert not component.settings.is_relative_to(component.library)


def test_existing_destination_and_neighbor_are_preserved(component):
    component.destination.mkdir()
    note = component.destination / 'owner.txt'
    note.write_text('retained owner file', encoding='utf-8')
    with pytest.raises(FileExistsError):
        install_fixture(component)
    assert note.read_text(encoding='utf-8') == 'retained owner file'
    assert not component.downloads


@pytest.mark.parametrize('inside', ['library', 'source'])
def test_installation_cannot_mutate_library_or_application(component, inside):
    base = component.library if inside == 'library' else Path(setup.__file__).absolute().parents[2]
    component.destination = base / 'new-language-component'
    with pytest.raises(ValueError, match='outside the library and application'):
        install_fixture(component)
    assert not component.downloads and not component.destination.exists()


def test_late_download_cancellation_removes_only_owned_stage(component, monkeypatch):
    cancelled = Event()
    neighbor = component.destination.parent / 'other-operation'
    neighbor.mkdir()
    (neighbor / 'keep').write_text('untouched', encoding='utf-8')
    def download(*args, **kwargs):
        component.download(*args, **kwargs)
        cancelled.set()
    monkeypatch.setattr(setup, '_download', download)
    with pytest.raises(InterruptedError):
        install_fixture(component, cancelled=cancelled.is_set)
    assert not component.destination.exists()
    assert (neighbor / 'keep').read_text(encoding='utf-8') == 'untouched'
    assert not list(component.destination.parent.glob('.language-*'))


@pytest.mark.parametrize('change', ['restore-marker', 'database-replacement'])
def test_changed_library_refuses_publication_after_download(component, monkeypatch, change):
    def download(*args, **kwargs):
        component.download(*args, **kwargs)
        if change == 'restore-marker':
            (component.library / '.restore-incomplete').write_text('in progress', encoding='utf-8')
        else:
            database = component.library / 'library.sqlite'
            if not (component.library / 'retained.sqlite').exists():
                database.rename(component.library / 'retained.sqlite')
                database.write_bytes(b'different library')
    monkeypatch.setattr(setup, '_download', download)
    with pytest.raises(ValueError, match='selected library changed'):
        install_fixture(component)
    assert not component.destination.exists()
    assert not list(component.destination.parent.glob('.language-*'))


def test_self_consistent_local_sidecar_cannot_replace_upstream_authority(component):
    root = install_fixture(component)
    path = root / 'en_US.dic'
    path.write_bytes(b'2\nfake\nword\n')
    manifest = root / setup.MANIFEST
    doc = json.loads(manifest.read_text(encoding='utf-8'))
    doc['files']['en_US.dic'] = checksum(path.read_bytes())
    manifest.write_text(json.dumps(doc), encoding='utf-8')
    with pytest.raises(ValueError, match='pinned upstream'):
        setup.verify_component(root, 'en-dictionary')


def test_unlisted_code_is_not_accepted_as_part_of_managed_component(component):
    root = install_fixture(component)
    (root / 'sitecustomize.py').write_text('raise RuntimeError("unreviewed")', encoding='utf-8')
    with pytest.raises(ValueError, match='unlisted'):
        setup.verify_component(root, 'en-dictionary')


def test_archive_replacement_between_input_check_and_extraction_is_rejected(tmp_path):
    original = archive_bytes(raw=b'original reviewed input')
    replacement = archive_bytes(raw=b'unreviewed replacement')
    path = tmp_path / 'component.whl'
    path.write_bytes(original)
    row = {'sha256': checksum(original), 'max_bytes': max(len(original), len(replacement)),
           'max_unpacked_bytes': 100, 'extract': 'site'}
    # This is the real former gap: the first file admission has completed,
    # then the path names different bytes before the package reader opens it.
    assert setup._file(path, maximum=row['max_bytes'], cancelled=lambda: False)[1] == row['sha256']
    path.write_bytes(replacement)
    output = tmp_path / 'site'
    with pytest.raises(ValueError, match='fixed upstream SHA-256'):
        setup._archive(path, row, cancelled=lambda: False, extract=output)
    assert not output.exists()


def test_fixed_archive_inventory_and_extraction_share_the_held_input(tmp_path, monkeypatch):
    import os
    original = archive_bytes(raw=b'original approved module')
    replacement = archive_bytes(raw=b'unapproved replacement')
    path, changed = tmp_path / 'component.whl', tmp_path / 'changed.whl'
    path.write_bytes(original)
    changed.write_bytes(replacement)
    real_zip = translation_setup.zipfile.ZipFile
    attempted = []
    def replace_after_hash(stream, *args, **kwargs):
        assert hasattr(stream, 'read')  # Exact admission stream, never a fresh filename.
        try:
            os.replace(changed, path)
            attempted.append('replaced')
        except PermissionError:
            attempted.append('native-deny-write-delete')
        return real_zip(stream, *args, **kwargs)
    monkeypatch.setattr(translation_setup.zipfile, 'ZipFile', replace_after_hash)
    output = tmp_path / 'site'
    try:
        entries = translation_setup.wheel_inventory(path, extract=output,
            expected_sha256=checksum(original), max_archive_bytes=len(original),
            max_entries=1, max_unpacked=100)
    except (OSError, ValueError, RuntimeError):
        # Platforms that allow rename of an open file must reject the changed
        # pathname when the original verified-reader identity is released.
        assert attempted == ['replaced']
    else:
        assert attempted == ['native-deny-write-delete']
        assert entries == {'site/module.py': checksum(b'original approved module')}
    if (output / 'module.py').exists():
        assert (output / 'module.py').read_bytes() == b'original approved module'


@pytest.mark.parametrize('limit', ['compressed', 'unpacked', 'entries'])
def test_component_archive_envelope_remains_bounded(tmp_path, limit):
    raw = archive_bytes(raw=b'bounded fixture')
    path = tmp_path / 'component.whl'
    path.write_bytes(raw)
    kwargs = dict(expected_sha256=checksum(raw), max_archive_bytes=len(raw),
                  max_unpacked=100, max_entries=1)
    if limit == 'compressed':
        kwargs['max_archive_bytes'] -= 1
    elif limit == 'unpacked':
        kwargs['max_unpacked'] = 1
    else:
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            archive.writestr('one.py', b'1')
            archive.writestr('two.py', b'2')
        raw = stream.getvalue()
        path.write_bytes(raw)
        kwargs.update(expected_sha256=checksum(raw), max_archive_bytes=len(raw))
    with pytest.raises(ValueError):
        translation_setup.wheel_inventory(path, extract=tmp_path / 'site', **kwargs)


@pytest.mark.parametrize('header', [200001, 350658])
def test_unreviewed_dictionary_cannot_claim_the_full_ukrainian_entry_allowance(tmp_path, header):
    aff, dic = b'SET UTF-8\n', (str(header) + '\nword\n').encode()
    (tmp_path / 'dictionary.aff').write_bytes(aff)
    (tmp_path / 'dictionary.dic').write_bytes(dic)
    with pytest.raises(ValueError, match='bounded Hunspell entry count'):
        spell_worker._pair(tmp_path, {'aff_sha256': checksum(aff), 'dic_sha256': checksum(dic)})


def test_claiming_pinned_pair_hashes_does_not_skip_the_real_byte_check(tmp_path):
    (tmp_path / 'dictionary.aff').write_bytes(b'SET UTF-8\n')
    (tmp_path / 'dictionary.dic').write_bytes(b'350658\nfake\n')
    from carr_library.reader.language_assets import COMPONENTS
    rows = {row['path']: row for row in COMPONENTS['uk-dictionary']['files']}
    with pytest.raises(ValueError, match='snapshot is invalid'):
        spell_worker._pair(tmp_path, {'aff_sha256': rows['uk_UA.aff']['sha256'],
                                     'dic_sha256': rows['uk_UA.dic']['sha256']})


@pytest.mark.parametrize('failure', ['cancelled', 'download-failed'])
def test_unfinished_setup_preserves_the_previous_machine_selection(component, monkeypatch, failure):
    from carr_library import preferences
    previous = component.destination.parent / 'previous-verified-selection'
    preferences.remember_language_component('en-dictionary', previous, component.settings)
    before = component.settings.read_bytes()
    def fail(*args, **kwargs):
        if failure == 'cancelled':
            raise InterruptedError('Language component setup was cancelled.')
        raise OSError('Download connection ended before completing the reviewed input.')
    monkeypatch.setattr(setup, '_download', fail)
    with pytest.raises((InterruptedError, OSError)):
        install_fixture(component)
    assert component.settings.read_bytes() == before
    assert preferences.selected_spelling_dictionary(component.settings) == previous / 'en_US.aff'
    assert not component.destination.exists()
    assert not list(component.destination.parent.glob('.language-*'))


def test_settings_write_failure_keeps_completed_component_usable_and_previous_choice(component, monkeypatch):
    from carr_library import preferences
    previous = component.destination.parent / 'previous-verified-selection'
    preferences.remember_language_component('en-dictionary', previous, component.settings)
    before = component.settings.read_bytes()
    monkeypatch.setattr(preferences, '_publish',
        lambda *a: (_ for _ in ()).throw(OSError('Synthetic settings disk failure')))
    with pytest.raises(RuntimeError, match='verified language component is installed at') as error:
        install_fixture(component)
    assert str(component.destination) in str(error.value) and 'selection could not be saved' in str(error.value)
    assert setup.verify_component(component.destination, 'en-dictionary')['files'] == 4
    assert component.settings.read_bytes() == before
    assert preferences.selected_spelling_dictionary(component.settings) == previous / 'en_US.aff'
    assert not list(component.destination.parent.glob('.language-*'))


def test_saved_managed_stress_cannot_fall_back_to_legacy_when_manifest_is_missing(tmp_path, monkeypatch):
    from carr_library.reader import ukrainian_stress as stress
    from carr_library.reader.speech_normalization import prepare_ukrainian_stress
    root = tmp_path / 'existing-local-stress'
    scripts = root / '.venv-host' / 'Scripts'
    packages = root / '.venv-host' / 'Lib' / 'site-packages'
    scripts.mkdir(parents=True)
    (packages / stress.PACKAGE).mkdir(parents=True)
    (scripts / 'python.exe').write_bytes(b'Inert fixture; no interpreter is executed.')
    python_source, native_source = b'old reviewed fixture', b'old reviewed native fixture'
    (packages / stress.PACKAGE / '__init__.py').write_bytes(python_source)
    (packages / 'fixture.pyd').write_bytes(native_source)
    monkeypatch.setattr(stress, 'FILES', {'__init__.py': checksum(python_source)})
    monkeypatch.setattr(stress, 'NATIVE', 'fixture.pyd')
    monkeypatch.setattr(stress, 'NATIVE_SHA256', checksum(native_source))
    calls = []
    monkeypatch.setattr(stress, '_run',
        lambda *a, **k: (calls.append('explicit-legacy-worker') or
                        json.dumps('Украї́на', ensure_ascii=False).encode('utf-8')))
    assert not (root / setup.MANIFEST).exists()
    # Manual legacy selection keeps its prior exact package admission.
    assert prepare_ukrainian_stress('Україна', root).text == 'Украї́на'
    assert calls == ['explicit-legacy-worker']
    # The saved managed selection must still require its complete upstream
    # inventory; absence of its manifest may not silently downgrade it.
    with pytest.raises((OSError, ValueError)):
        prepare_ukrainian_stress('Україна', root, require_managed=True)
    assert calls == ['explicit-legacy-worker']
