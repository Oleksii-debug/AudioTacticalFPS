"""Project/controller lifecycle; audio-quality acceptance belongs to real renders."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from carr_library.ui.audio_studio import StudioController, AudioStudioActions, plan_description


@dataclass
class Plan:
    text: str
    title: str
    voice: str
    language: str

    def to_dict(self):
        return vars(self)


def parser(text, **kwargs):
    return Plan(text, **kwargs)


class Registry:
    def voices(self):
        return (SimpleNamespace(id='test:local', name='Local fixture', languages=('uk', 'sk'), engine='test', available=True),)

    def capabilities(self):
        return ({'engine': 'test', 'available': True},)


@pytest.fixture
def controller(tmp_path):
    ffmpeg = tmp_path / 'ffmpeg-test-placeholder'
    ffmpeg.write_text('No subprocess is launched in controller tests.', encoding='utf-8')
    return StudioController(private_root=tmp_path / 'private', registry=Registry(), parser=parser, ffmpeg=ffmpeg)


def test_untouched_new_studio_project_has_no_unsaved_changes(controller):
    assert not controller.dirty
    controller.edit_script('A new line.')
    assert controller.dirty
    controller.new()
    assert not controller.dirty
    controller.new('Imported source.')
    assert controller.dirty


def test_save_open_preserves_immutable_source_and_derivative_and_dirty_state(controller, tmp_path):
    source = 'Привіт.\r\nDobrý deň!'
    controller.new(source, title='Дві мови')
    controller.configure(voice='test:local', language='uk', output_dir=tmp_path)
    controller.draft.replace_literal('Привіт', 'Приві́т')
    path = tmp_path / 'проєкт.json'
    assert controller.dirty
    controller.save(path)
    assert not controller.dirty
    controller.edit_script(controller.script + '\nNew line.')
    assert controller.dirty
    controller.open(path)
    assert controller.draft.source_text == source
    assert controller.script == 'Приві́т.\r\nDobrý deň!'
    assert not controller.dirty
    assert controller.voice == 'test:local' and controller.output_dir == tmp_path
    assert controller.draft.can_undo


def test_project_never_imports_an_executable_or_remote_mode(controller, tmp_path):
    path = tmp_path / 'project.json'
    controller.new('Text.')
    controller.save(path)
    original = controller.to_dict()
    for key, value in [('ffmpeg', '/tmp/untrusted-helper'), ('mode', 'APPROVED REMOTE'), ('credential', 'secret')]:
        forged = dict(original)
        forged[key] = value
        path.write_text(json.dumps(forged), encoding='utf-8')
        with pytest.raises(ValueError):
            controller.open(path)
        assert controller.to_dict() == original


def test_save_conflict_disk_failure_cancel_preserve_old_project(controller, tmp_path, monkeypatch):
    path = tmp_path / 'project.json'
    controller.new('Original')
    controller.save(path)
    original = path.read_bytes()
    controller.edit_script('Edited')
    with pytest.raises(TimeoutError):
        controller.save(cancelled=lambda: True)
    assert path.read_bytes() == original and controller.dirty
    path.write_text('External modification', encoding='utf-8')
    with pytest.raises(ValueError, match='changed outside'):
        controller.save()
    assert path.read_text() == 'External modification'
    before = controller.project_path
    def disk_full(*args, **kwargs):
        raise OSError('Disk full')
    monkeypatch.setattr('carr_library.ui.audio_studio.write_export', disk_full)
    with pytest.raises(OSError):
        controller.save(tmp_path / 'another.json')
    assert controller.project_path == before and controller.dirty


def test_recovery_is_bound_to_exact_saved_base_and_does_not_claim_commit(controller, tmp_path):
    path = tmp_path / 'project.json'
    controller.new('First version')
    controller.save(path)
    original = path.read_bytes()
    controller.edit_script('Recovered version')
    recovery = controller.save_recovery()
    assert recovery.is_file() and path.read_bytes() == original and controller.dirty
    controller.open(path)
    controller.recover()
    assert controller.script == 'Recovered version' and controller.dirty
    controller.save()
    assert not controller.dirty
    with pytest.raises(ValueError, match='different saved project revision'):
        controller.recover()


def test_recovery_refuses_unrelated_file_and_external_changes(controller, tmp_path):
    path = tmp_path / 'project.json'
    controller.new('Source')
    controller.save(path)
    recovery = path.with_name(path.name + '.recovery.json')
    recovery.write_text('{"kind":"other-document"}', encoding='utf-8')
    with pytest.raises(ValueError, match='another document'):
        controller.save_recovery()
    recovery.unlink()
    controller.save_recovery()
    recovery.write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='changed outside'):
        controller.save_recovery()


def test_private_outputs_and_network_destinations_fail_before_renderer(controller, tmp_path):
    controller.private_root.mkdir()
    controller.new('Read this.')
    for target in (controller.private_root, '//server/share', 'https://example.test/output'):
        with pytest.raises(ValueError):
            controller.configure(output_dir=target)
    calls = []
    controller.renderer = lambda *args, **kwargs: calls.append(True)
    controller.configure(output_dir=tmp_path)
    with pytest.raises(InterruptedError):
        controller.render(cancelled=lambda: True)
    assert calls == []


def test_controller_passes_cancel_and_progress_and_checks_real_output_path(controller, tmp_path):
    controller.new('First role: Text.')
    controller.configure(voice='test:local', output_dir=tmp_path)
    output = tmp_path / 'render.wav'
    statuses, seen = [], []
    def render(plan, folder, *, engine, ffmpeg, cancelled, on_status):
        seen.append((plan.text, folder, engine, ffmpeg, cancelled()))
        on_status('Rendering first chunk')
        with wave.open(str(output), 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(8000)
            wav.writeframes(b'\0\0' * 800)
        return {'status': 'complete', 'output': str(output), 'duration_seconds': 0.1}
    controller.renderer = render
    result = controller.render(on_status=statuses.append)
    assert result == controller.result and result['output'] == str(output)
    assert statuses == ['Rendering first chunk']
    assert seen[0][:2] == ('First role: Text.', tmp_path)
    assert seen[0][-1] is False
    assert controller.draft.source_text == 'First role: Text.'
    controller.renderer = lambda *args, **kwargs: {'status': 'complete', 'output': str(tmp_path / 'missing.wav')}
    with pytest.raises(ValueError, match='expected file'):
        controller.render()


def test_controller_rejects_incomplete_service_and_concurrent_render(controller, tmp_path):
    controller.new('Script.')
    controller.configure(output_dir=tmp_path)
    controller.renderer = lambda *args, **kwargs: {'status': 'cancelled'}
    with pytest.raises(ValueError, match='complete audio render'):
        controller.render()
    controller._render_lock.acquire()
    try:
        with pytest.raises(ValueError, match='already running'):
            controller.render()
    finally:
        controller._render_lock.release()


def test_readable_preview_and_voice_choices_no_wx_dependency(controller):
    controller.new('Narrator: Exact spoken line.', title='Book')
    summary = controller.preview()
    assert 'Exact spoken line.' in summary and 'Book' in summary and 'Local production plan' in summary
    assert controller.voices()[0]['id'] == 'test:local'
    assert controller.voice_status() == 'test: available'


def test_literal_mode_preserves_source_that_looks_like_script(tmp_path):
    from carr_library.audio.models import Line
    controller = StudioController(private_root=tmp_path / 'private')
    source = 'Date: 2026-11-26\n[pause 2]\n# A heading\fSecond source segment.'
    controller.new(source)
    plan = controller.plan()
    assert controller.input_kind == 'narration'
    assert plan.original_script == source
    assert len(plan.roles) == 1 and len(plan.scenes) == 2
    assert all(isinstance(event, Line) for scene in plan.scenes for event in scene.events)
    assert '\f'.join(''.join(event.text for event in scene.events) for scene in plan.scenes) == source
    assert controller.draft.source_text == source


def test_saved_interpretation_and_legacy_projects_are_unambiguous(controller, tmp_path):
    path = tmp_path / 'project.json'
    controller.new('Label: unchanged source')
    controller.save(path)
    controller.configure(input_kind='script')
    assert controller.dirty
    controller.open(path)
    assert controller.input_kind == 'narration' and not controller.dirty
    saved = controller.to_dict()
    legacy = {key: value for key, value in saved.items() if key != 'input_kind'}
    legacy['version'] = 1
    path.write_text(json.dumps(legacy), encoding='utf-8')
    controller.open(path)
    assert controller.input_kind == 'script'
    legacy['source_reference'] = {'kind': 'library-source-reading-copy'}
    path.write_text(json.dumps(legacy), encoding='utf-8')
    controller.open(path)
    assert controller.input_kind == 'narration'
    invalid = {**saved, 'input_kind': 'execute'}
    path.write_text(json.dumps(invalid), encoding='utf-8')
    before = controller.to_dict()
    with pytest.raises(ValueError, match='mode'):
        controller.open(path)
    assert controller.to_dict() == before


@pytest.mark.parametrize('input_kind', ('narration', 'script'))
def test_output_options_preserve_the_script_and_recover_on_reopen(tmp_path, input_kind):
    from carr_library.audio.backup import _studio

    studio = StudioController(private_root=tmp_path / 'library')
    source = '[output format=flac sample_rate=24000 stems=true]\nNarrator: Exact words.'
    studio.new(source, input_kind=input_kind)
    initial = studio.plan()
    saved = studio.save(tmp_path / 'project.json')
    studio.result = object()
    studio.configure(output_options={'output_format': 'mp3', 'export_stems': False})
    changed = studio.plan()
    assert studio.dirty and studio.result is None
    assert changed.output_format == 'mp3' and changed.export_stems is False
    assert changed.original_script == initial.original_script == studio.draft.source_text
    assert changed.roles == initial.roles and changed.scenes == initial.scenes
    assert changed.sample_rate == initial.sample_rate
    assert _studio(studio.to_dict())['version'] == 3
    before = studio.to_dict()
    with pytest.raises(ValueError, match='supported audio format'):
        studio.configure(title='Invalid edit', output_options={'output_format': 'external'})
    assert studio.to_dict() == before
    with pytest.raises(ValueError, match='stem setting'):
        _studio({**before, 'output_settings': {'export_stems': 0}})
    with pytest.raises(ValueError, match='new book plan'):
        _studio({**before, 'source_reference': {'kind': 'book-audio-part'}})
    studio.save_recovery()
    studio.open(saved)
    assert studio.plan() == initial
    studio.recover()
    assert studio.plan() == changed
    studio.save()
    studio.open(saved)
    assert studio.plan() == changed and not studio.dirty
    studio.configure(output_options={})
    assert studio.plan() == initial and studio.to_dict()['version'] == 2


def test_original_imported_file_cannot_be_replaced_by_project_or_reading_export(controller, tmp_path):
    original = tmp_path / 'source.txt'
    original.write_text('Original source', encoding='utf-8')
    controller.new('Original source', source_reference={'kind': 'local-text', 'original_path': str(original),
                   'filename': original.name, 'bytes_sha256': hashlib.sha256(original.read_bytes()).hexdigest()})
    controller.edit_script('Reading derivative')
    with pytest.raises(ValueError, match='immutable'):
        controller.save(original, overwrite=True)
    with pytest.raises(ValueError, match='immutable'):
        controller.export_reading_copy(original, overwrite=True)
    assert original.read_text(encoding='utf-8') == 'Original source'


def test_saved_reading_copy_requires_its_exact_save_digest_before_studio_mutation(controller):
    from carr_library.reader.narration import encode_project, new_project
    project = new_project('New original')
    controller.new('Existing studio text', title='Keep this project')
    before = controller.to_dict()
    with pytest.raises(ValueError, match='Save this exact'):
        controller.from_reading_project(project, saved_digest='0' * 64)
    assert controller.to_dict() == before
    digest = hashlib.sha256(encode_project(project)).hexdigest()
    controller.from_reading_project(project, saved_digest=digest)
    assert controller.script == controller.draft.source_text == 'New original'
    assert controller.source_reference['project_sha256'] == digest


def test_recovery_filename_cannot_replace_an_imported_original(tmp_path):
    from carr_library.reader.narration import NarrationStore, import_text
    from carr_library.ui.narration_editor import NarrationController
    private = tmp_path / 'private'
    private.mkdir()
    source = tmp_path / 'studio.json.recovery.json'
    source.write_text('Original source text', encoding='utf-8')
    reading = NarrationController(NarrationStore(private), import_text(source))
    studio = reading.prepare_audio_studio()
    studio.save(tmp_path / 'studio.json')
    studio.edit_script('Changed derivative')
    with pytest.raises(ValueError, match='original source file is immutable'):
        studio.save_recovery()
    assert source.read_text(encoding='utf-8') == 'Original source text'


def test_selected_book_import_uses_exact_pages_and_retains_revision(tmp_path):
    from carr_library.application import LibraryApp
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('My research')
    raw = 'Перший текст.\fSecond exact source page.'
    book = app.add_text(workspace, 'Book', raw, authors=('Author',))
    panel = SimpleNamespace(workspace=workspace, ready=True, _selection=lambda: (None, None, book['edition']))
    captured, reports = [], []
    frame = SimpleNamespace(library=app, active=(workspace, None), working=False, busy=False,
        _workspace=lambda: workspace, book=SimpleNamespace(GetPage=lambda index: panel),
        cancel_event=SimpleNamespace(is_set=lambda: False), report=reports.append)
    frame.run_job = lambda label, action, done, failed=None: done(action())
    class Studio:
        def __init__(self, parent, controller):
            captured.append(controller)
        def show(self):
            pass
    AudioStudioActions(frame, studio_factory=Studio).from_selected_book()
    assert not reports
    controller = captured[0]
    assert controller.script == raw
    assert controller.input_kind == 'narration'
    assert controller.plan().original_script == raw
    assert controller.source_reference['edition'] == book['edition']
    assert len(controller.source_reference['pages']) == 2
    assert controller.source_reference['pages'][0]['location']['text_sha256'] == hashlib.sha256(raw.split('\f')[0].encode()).hexdigest()
    controller.draft.replace_literal('Перший', 'Змінений')
    assert controller.draft.source_text == raw
    assert app._selections == {}


@pytest.mark.parametrize('operation', ['save', 'save_as', 'recovery', 'reading_copy'])
def test_late_writer_before_export_preflight_is_preserved(controller, tmp_path, monkeypatch, operation):
    import carr_library.ui.audio_studio as module
    controller.new('Original source')
    project = tmp_path / 'project.json'
    controller.save(project)
    controller.edit_script('My pending edits')
    if operation == 'save':
        destination = project
        action = controller.save
    elif operation == 'save_as':
        destination = tmp_path / 'new-project.json'
        action = lambda: controller.save(destination)
    elif operation == 'recovery':
        destination = controller.save_recovery()
        controller.edit_script('More pending edits')
        action = controller.save_recovery
    else:
        destination = tmp_path / 'reading.txt'
        destination.write_text('Previous reading copy', encoding='utf-8')
        action = lambda: controller.export_reading_copy(destination, overwrite=True)
    previous_hash, previous_path = controller._file_hash, controller.project_path
    original = module.write_export
    def interleaved(path, text, **kwargs):
        destination.write_text('Another session saved these bytes', encoding='utf-8')
        return original(path, text, **kwargs)
    monkeypatch.setattr(module, 'write_export', interleaved)
    with pytest.raises((ValueError, FileExistsError)):
        action()
    assert destination.read_text(encoding='utf-8') == 'Another session saved these bytes'
    assert controller._file_hash == previous_hash and controller.project_path == previous_path
    assert controller.dirty


def test_invalid_new_project_does_not_replace_current_draft(controller):
    controller.new('Keep this original', title='Existing')
    controller.edit_script('Keep this reading copy')
    before = controller.to_dict()
    with pytest.raises(ValueError):
        controller.new('Replacement', title='\x00invalid')
    assert controller.to_dict() == before


def test_selecting_ffmpeg_refreshes_only_owned_runtime_registry(tmp_path, monkeypatch):
    import carr_library.audio.engines as engines
    binaries = [tmp_path / 'ffmpeg-a', tmp_path / 'ffmpeg-b']
    for binary in binaries:
        binary.write_bytes(b'Explicit fixture runtime; no subprocess requested')
    selected = []
    def registry(**settings):
        selected.append(settings['ffmpeg'])
        return Registry()
    monkeypatch.setattr(engines, 'default_registry', registry)
    studio = StudioController(private_root=tmp_path / 'private')
    studio.configure(ffmpeg=binaries[0])
    studio.voices()
    studio.configure(ffmpeg=binaries[1])
    studio.voices()
    assert selected == binaries
    injected = Registry()
    studio = StudioController(private_root=tmp_path / 'private', registry=injected)
    studio.configure(ffmpeg=binaries[0])
    assert studio._registry() is injected


def test_controller_voice_discovery_forwards_cancel_to_local_registry(tmp_path):
    class CancellableRegistry(Registry):
        def voices(self, *, cancelled=lambda: False):
            if cancelled():
                raise InterruptedError('Local voice discovery cancelled')
            return super().voices()
    studio = StudioController(private_root=tmp_path / 'private', registry=CancellableRegistry())
    with pytest.raises(InterruptedError, match='discovery cancelled'):
        studio.voices(cancelled=lambda: True)
    assert studio.voices(cancelled=lambda: False)[0]['id'] == 'test:local'


def test_output_folder_uses_shared_local_drive_guard_before_accepting(controller, tmp_path, monkeypatch):
    calls = []
    def remote_drive(path):
        calls.append(path)
        raise ValueError('Mapped network drives are not local audio destinations')
    monkeypatch.setattr('carr_library.ui.audio_studio.checked_directory', remote_drive)
    with pytest.raises(ValueError, match='Mapped network'):
        controller.configure(output_dir=tmp_path)
    assert calls == [tmp_path] and controller.output_dir is None


@pytest.mark.parametrize('operation', ['save_as', 'recovery', 'reading_copy'])
def test_final_new_destination_publication_never_overwrites_a_late_writer(
        controller, tmp_path, monkeypatch, operation):
    import carr_library.ui.audio_studio as module
    controller.new('Immutable original')
    controller.save(tmp_path / 'project.json')
    controller.edit_script('Pending reading edit')
    if operation == 'save_as':
        destination = tmp_path / 'new.json'
        action = lambda: controller.save(destination)
    elif operation == 'recovery':
        destination = controller.project_path.with_name(controller.project_path.name + '.recovery.json')
        action = controller.save_recovery
    else:
        destination = tmp_path / 'reading.txt'
        action = lambda: controller.export_reading_copy(destination)
    before = controller._file_hash, controller.project_path, controller._recovery_hash
    if operation == 'reading_copy':
        # Captured reading exports use the shared export publisher's actual
        # final no-replace primitive, rather than the project save stage.
        from carr_library.research import export_file
        owner = export_file.os
        primitive = 'rename' if owner.name == 'nt' else 'link'
    else:
        owner, primitive = module, 'publish_noreplace'
    original = getattr(owner, primitive)
    def writer_at_publication(stage, target, *args, **kwargs):
        assert Path(target) == destination and not destination.exists()
        destination.write_bytes(b'Another writer owns this destination')
        return original(stage, target, *args, **kwargs)
    monkeypatch.setattr(owner, primitive, writer_at_publication)
    with pytest.raises(FileExistsError):
        action()
    assert destination.read_bytes() == b'Another writer owns this destination'
    assert (controller._file_hash, controller.project_path, controller._recovery_hash) == before
    assert controller.dirty and not list(tmp_path.glob('.audio-save-*'))


@pytest.mark.parametrize('name', ['CON.json', 'project.json:stream', 'project.json.'])
def test_new_studio_file_keeps_export_filename_guards(controller, tmp_path, name):
    controller.new('Source')
    # Windows device aliases exist without a directory entry or created file.
    before = set(tmp_path.iterdir())
    existed = (tmp_path / name).exists()
    with pytest.raises(ValueError, match='filename'):
        controller.save(tmp_path / name)
    assert controller.project_path is None
    assert set(tmp_path.iterdir()) == before
    assert (tmp_path / name).exists() == existed


def _destination_dialog(controller, destination):
    """Exercise the real handlers with only native picker/message adapters."""
    messages, errors = [], []
    dialog = SimpleNamespace(
        busy=False, dialog=object(), controller=controller,
        _capture=lambda: None,
        _file=lambda *args, **kwargs: destination,
        _refresh_text=lambda: None,
        _message=lambda text, **kwargs: messages.append(text),
        _error=errors.append)
    return dialog, messages, errors


@pytest.mark.parametrize('operation', ['save_as', 'export_copy'])
@pytest.mark.parametrize('accepted', [False, True], ids=['declined', 'confirmed'])
def test_studio_native_replacement_requires_separate_bound_consent(
        controller, tmp_path, monkeypatch, operation, accepted):
    import carr_library.ui.audio_studio as module
    from carr_library.ui.export_destination import approve_export_destination
    controller.new('Immutable source')
    controller.edit_script('Explicit reading derivative')
    destination = tmp_path / ('project.json' if operation == 'save_as' else 'reading.txt')
    destination.write_text('Existing destination', encoding='utf-8')
    dialog, messages, errors = _destination_dialog(controller, destination)
    questions = []
    def confirm(parent, target):
        questions.append((parent, target))
        return accepted
    monkeypatch.setattr(module, 'approve_export_destination',
        lambda parent, path, **kwargs: approve_export_destination(
            parent, path, confirm=confirm, **kwargs))
    result = getattr(module.AudioStudioDialog, operation)(dialog)
    assert questions == [(dialog.dialog, destination)]
    assert not errors and controller.draft.source_text == 'Immutable source'
    if not accepted:
        assert destination.read_text(encoding='utf-8') == 'Existing destination'
        assert not messages and controller.project_path is None and controller.dirty
        if operation == 'save_as':
            assert result is False
    elif operation == 'save_as':
        assert result is True and controller.project_path == destination
        reopened = StudioController(private_root=controller.private_root).open(destination)
        assert reopened.to_dict() == controller.to_dict()
        assert reopened.script == 'Explicit reading derivative'
        assert messages and not controller.dirty
    else:
        assert destination.read_text(encoding='utf-8') == 'Explicit reading derivative'
        assert messages and controller.project_path is None and controller.dirty


@pytest.mark.parametrize('operation', ['save_as', 'export_copy'])
def test_studio_native_confirmation_cannot_approve_another_writers_new_bytes(
        controller, tmp_path, monkeypatch, operation):
    import carr_library.ui.audio_studio as module
    from carr_library.ui.export_destination import approve_export_destination
    controller.new('Immutable source')
    controller.edit_script('Pending reading derivative')
    destination = tmp_path / ('project.json' if operation == 'save_as' else 'reading.txt')
    destination.write_text('Previously displayed destination', encoding='utf-8')
    dialog, messages, errors = _destination_dialog(controller, destination)
    before = controller.to_dict(), controller.project_path, controller._file_hash
    def confirm(parent, target):
        target.write_text('Another writer changed the destination during confirmation.', encoding='utf-8')
        return True
    monkeypatch.setattr(module, 'approve_export_destination',
        lambda parent, path, **kwargs: approve_export_destination(
            parent, path, confirm=confirm, **kwargs))
    result = getattr(module.AudioStudioDialog, operation)(dialog)
    assert destination.read_text(encoding='utf-8') == 'Another writer changed the destination during confirmation.'
    assert not messages and len(errors) == 1 and isinstance(errors[0], ValueError)
    assert (controller.to_dict(), controller.project_path, controller._file_hash) == before
    assert controller.dirty
    if operation == 'save_as':
        assert result is False


@pytest.mark.parametrize('operation', ['save_as', 'export_copy'])
def test_studio_new_destination_remains_absent_bound_after_picker(
        controller, tmp_path, monkeypatch, operation):
    import carr_library.ui.audio_studio as module
    from carr_library.ui.export_destination import approve_export_destination
    controller.new('Immutable source')
    controller.edit_script('Pending derivative')
    destination = tmp_path / ('project.json' if operation == 'save_as' else 'reading.txt')
    dialog, messages, errors = _destination_dialog(controller, destination)
    before = controller.to_dict(), controller.project_path, controller._file_hash
    def do_not_ask(parent, target):
        raise AssertionError('A new path does not need replacement confirmation.')
    def approve_then_external_write(parent, path, **kwargs):
        approval = approve_export_destination(parent, path, confirm=do_not_ask, **kwargs)
        assert approval.require_absent
        destination.write_text('Another writer appeared after selection.', encoding='utf-8')
        return approval
    monkeypatch.setattr(module, 'approve_export_destination', approve_then_external_write)
    getattr(module.AudioStudioDialog, operation)(dialog)
    assert destination.read_text(encoding='utf-8') == 'Another writer appeared after selection.'
    assert not messages and len(errors) == 1 and isinstance(errors[0], (ValueError, FileExistsError))
    assert (controller.to_dict(), controller.project_path, controller._file_hash) == before
    assert controller.dirty


def test_reading_copy_captures_before_hashing_an_existing_destination(
        controller, tmp_path, monkeypatch):
    import carr_library.ui.audio_studio as module
    controller.new('Immutable source')
    controller.edit_script('Pending derivative')
    destination = tmp_path / 'reading.txt'
    destination.write_text('Earlier destination', encoding='utf-8')
    original = module._path_digest
    def changed_before_hash(path, **kwargs):
        assert path == destination
        destination.write_text('Changed before the controller hashes the selected file.', encoding='utf-8')
        return original(path, **kwargs)
    monkeypatch.setattr(module, '_path_digest', changed_before_hash)
    with pytest.raises(ValueError, match='destination changed'):
        controller.export_reading_copy(destination, overwrite=True)
    assert destination.read_text(encoding='utf-8') == 'Changed before the controller hashes the selected file.'
    assert controller.draft.source_text == 'Immutable source' and controller.dirty


@pytest.mark.parametrize('operation', ['save_as', 'reading_copy'])
def test_studio_destination_approval_keeps_selected_parent_identity(
        controller, tmp_path, operation):
    from carr_library.research.export_file import capture_export_destination
    controller.new('Immutable source')
    controller.edit_script('Pending derivative')
    parent = tmp_path / 'chosen'
    parent.mkdir()
    destination = parent / ('project.json' if operation == 'save_as' else 'reading.txt')
    approval = capture_export_destination(destination, private_root=controller.private_root)
    parent.rename(tmp_path / 'original-chosen')
    parent.mkdir()
    action = controller.save if operation == 'save_as' else controller.export_reading_copy
    with pytest.raises(ValueError, match='destination changed'):
        action(destination, overwrite=True, approval=approval)
    assert not destination.exists()
    assert not (tmp_path / 'original-chosen' / destination.name).exists()
    assert controller.project_path is None and controller.dirty


@pytest.mark.parametrize(('save', 'text', 'expected_style'), [
    (True, True, 1), (True, False, 1), (False, True, 12),
], ids=['reading-copy', 'project-save-as', 'text-open'])
def test_studio_picker_only_selects_path_before_separate_replacement_question(
        tmp_path, save, text, expected_style):
    from carr_library.ui.audio_studio import AudioStudioDialog
    selected = tmp_path / ('reading.txt' if text else 'project.json')
    seen, destroyed = [], []
    class Picker:
        def __init__(self, *args, **kwargs):
            seen.append(kwargs)
        def ShowModal(self):
            return 100
        def GetPath(self):
            return str(selected)
        def Destroy(self):
            destroyed.append(True)
    wx = SimpleNamespace(
        FileDialog=Picker, FD_SAVE=1, FD_OVERWRITE_PROMPT=2,
        FD_OPEN=4, FD_FILE_MUST_EXIST=8, ID_OK=100)
    dialog = SimpleNamespace(wx=wx, dialog=object())
    assert AudioStudioDialog._file(dialog, 'Choose destination', save=save, text=text) == selected
    assert seen[0]['style'] == expected_style and destroyed == [True]
def test_assistant_plan_opens_as_an_exact_editable_studio_project(tmp_path):
    from dataclasses import replace
    from carr_library.audio.production import parse_script

    script = '[output sample_rate=24000]\n[role Guest voice=local:guest language=uk]\nGuest: Привіт!'
    plan = replace(parse_script(script), output_format='mp3', export_stems=False, disk_budget_bytes=64 * 1024 ** 2)
    root = tmp_path / 'library'
    root.mkdir()
    editable = StudioController.from_production_plan(root, plan)
    assert editable.plan() == plan and editable.dirty
    assert editable.draft.source_text == script
    assert editable.project_path is None and editable.output_dir is None
    saved = editable.save(tmp_path / 'draft.json')
    reopened = StudioController(private_root=root)
    reopened.open(saved)
    assert reopened.plan() == plan
    reopened.edit_script(script.replace('Привіт!', 'Вітаю!'))
    assert reopened.draft.source_text == plan.original_script == script
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(root, replace(plan, roles=(
            plan.roles[0], replace(plan.roles[1], voice='another:voice'))))


# RES-03: exact text-import decoding and no-mutation boundary.


def _res03_import_dialog(controller, source):
    from carr_library.ui.audio_studio import AudioStudioDialog

    calls, errors = [], []

    def record(name, value=None):
        calls.append(name)
        return value

    dialog = SimpleNamespace(
        controller=controller, busy=False, parent=SimpleNamespace(ui_language='uk'),
        _unsaved=lambda: record('unsaved', True),
        _file=lambda *args, **kwargs: record('file', source),
        _stop_for_project_change=lambda: record('stop', True),
        _refresh_text=lambda: record('refresh'),
        _message=lambda *args, **kwargs: record('message'),
        _error=errors.append,
    )
    AudioStudioDialog.import_text(dialog)
    return calls, errors


_RES03_TEXT_ENCODINGS = (
    ('utf-8', b''), ('utf-8', b'\xef\xbb\xbf'),
    ('utf-16-le', b'\xff\xfe'), ('utf-16-be', b'\xfe\xff'),
    ('utf-32-le', b'\xff\xfe\x00\x00'), ('utf-32-be', b'\x00\x00\xfe\xff'),
)


@pytest.mark.parametrize('encoding,bom', _RES03_TEXT_ENCODINGS)
def test_res03_file_import_preserves_exact_unicode(controller, tmp_path, encoding, bom):
    text = 'Пам’я́ть — voice 𝄞.\r\nНаступний рядок.\r\n'
    payload = bom + text.encode(encoding)
    source = tmp_path / 'Оригінал.txt'
    source.write_bytes(payload)
    calls, errors = _res03_import_dialog(controller, source)
    assert calls == ['unsaved', 'file', 'stop', 'refresh', 'message'] and not errors
    assert controller.draft.source_text == controller.script == text
    assert controller.draft.source_id == 'text-file:' + hashlib.sha256(text.encode('utf-8')).hexdigest()
    assert controller.source_reference['bytes_sha256'] == hashlib.sha256(payload).hexdigest()
    assert source.read_bytes() == payload


@pytest.mark.parametrize('encoding,bom', _RES03_TEXT_ENCODINGS)
def test_res03_file_import_rejects_embedded_nul(controller, tmp_path, encoding, bom):
    source = tmp_path / 'invalid.txt'
    source.write_bytes(bom + 'First\x00Second'.encode(encoding))
    controller.new('Existing project')
    before = controller.to_dict()
    calls, errors = _res03_import_dialog(controller, source)
    assert calls == ['unsaved', 'file']
    assert len(errors) == 1 and str(errors[0]) == 'Imported text contains a NUL character. Choose a plain Unicode text file.'
    assert controller.to_dict() == before


@pytest.mark.parametrize('payload', (
    b'\xffbad', b'\xff\xfeA', b'\xfe\xffA',
    b'\xff\xfe\x00\x00A', b'\x00\x00\xfe\xffA',
    b'\xff\xfe\x00\x00\x00\x00\x11\x00',
    b'\x00\x00\xfe\xff\x00\x00\xd8\x00',
))
def test_res03_file_import_rejects_malformed_unicode(controller, tmp_path, payload):
    source = tmp_path / 'invalid.txt'
    source.write_bytes(payload)
    controller.new('Existing project')
    before = controller.to_dict()
    calls, errors = _res03_import_dialog(controller, source)
    assert calls == ['unsaved', 'file']
    assert len(errors) == 1 and str(errors[0]) == 'Choose valid UTF-8, UTF-16 or UTF-32 text.'
    assert controller.to_dict() == before


@pytest.mark.parametrize('boundary,old_fails', [
    ('enable', False), ('enable', True), ('cancel_disable', False),
    ('progress_finish', False), ('progress_tick', False), ('close', False),
    ('ordinary', False), ('ordinary', True), ('chain', False),
])
def test_studio_terminal_delivery_does_not_overwrite_reentrant_job(boundary, old_fails):
    from concurrent.futures import Future
    from contextlib import nullcontext
    import threading
    from carr_library.ui.audio_studio import AudioStudioDialog

    queued, old_done, old_failed, new_done, errors, progress_errors, closes = ([] for _ in range(7))
    armed, fired = [False], [False]
    enabled = {'first': True, 'second': True, 'cancel': False}

    def submit(action):
        future = Future()
        queued.append((action, future))
        return future

    def settle(index):
        action, future = queued[index]
        try:
            value = action()
        except Exception as exc:
            future.set_exception(exc)
        else:
            future.set_result(value)

    def replace_job():
        if not armed[0] or fired[0]:
            return
        fired[0] = True
        assert AudioStudioDialog._run(view, 'Replacement', lambda: 'new',
                                     new_done.append, stop_playback=False, quiet=True)

    def enable(name, value=True):
        enabled[name] = value
        if name == 'first' and boundary == 'enable':
            replace_job()
        if name == 'first' and boundary == 'close' and armed[0]:
            view.closed = True
            view.cancelled.set()

    def control(name):
        def disable():
            enabled[name] = False
            if name == 'cancel' and boundary == 'cancel_disable':
                replace_job()
        return SimpleNamespace(Enable=lambda value=True: enable(name, value), Disable=disable)

    def finish_progress(*args, **kwargs):
        if boundary == 'progress_finish':
            replace_job()

    def tick():
        if boundary == 'progress_tick':
            replace_job()

    def close():
        closes.append(True)
        view.closed = True

    progress = SimpleNamespace(
        start=lambda *a, **k: SimpleNamespace(token='old-progress'),
        bind=lambda *a: nullcontext(), finish_result=finish_progress, tick=tick,
        fail=lambda *a, **k: progress_errors.append('fail'),
        cancel=lambda *a, **k: progress_errors.append('cancel'))
    view = SimpleNamespace(
        busy=False, closed=False, close_pending=False, cancelled=threading.Event(),
        controls=[control('first'), control('second')], cancel_button=control('cancel'),
        windows_playback_controls=(), playback=SimpleNamespace(native=object()),
        executor=SimpleNamespace(submit=submit), wx=SimpleNamespace(CallAfter=lambda f: f()),
        operation_progress=progress, _message=lambda *a, **k: None,
        _error=errors.append, close=close)

    def action():
        if old_fails:
            raise ValueError('old worker failure')
        return 'old'

    def done(value):
        old_done.append(value)
        if boundary == 'chain':
            replace_job()
            # A pending close of the newer job belongs to its own settlement.
            view.close_pending = True

    assert AudioStudioDialog._run(view, 'Original', action, done,
                                 failed=old_failed.append, stop_playback=False)
    armed[0] = True
    settle(0)

    if boundary in {'enable', 'cancel_disable', 'progress_finish', 'progress_tick'}:
        assert old_done == []
        assert len(old_failed) == 1 and isinstance(old_failed[0], InterruptedError)
        assert errors == [] and progress_errors == []
        assert len(queued) == 2 and view.busy
        assert enabled == {'first': False, 'second': False, 'cancel': True}
        settle(1)
        assert new_done == ['new'] and not view.busy
    elif boundary == 'close':
        assert view.closed and old_done == [] and len(old_failed) == 1
        assert isinstance(old_failed[0], InterruptedError)
        assert errors == [] and progress_errors == []
    elif boundary == 'chain':
        assert old_done == ['old'] and old_failed == []
        assert view.busy and view.close_pending and closes == []
        settle(1)
        assert new_done == ['new'] and closes == [True]
    elif old_fails:
        assert old_done == [] and len(old_failed) == 1
        assert isinstance(old_failed[0], ValueError)
        assert errors == old_failed and progress_errors == ['fail']
    else:
        assert old_done == ['old'] and old_failed == [] and errors == []


@pytest.mark.parametrize('boundary,mode', [
    ('observe', 'replace'), ('content_close', 'replace'), ('stop', 'replace'),
    ('observe', 'closed'), ('content_close', 'closed'), ('stop', 'closed'),
    ('stop', 'replace_then_raise'), ('stop', 'settled'), ('stop', 'ordinary'),
    ('stop', 'ordinary_error'),
])
def test_studio_playback_preflight_preserves_new_operation_authority(boundary, mode):
    from concurrent.futures import Future
    import threading
    from carr_library.ui.audio_studio import AudioStudioDialog

    calls, queued, old_done, old_failed, new_done, errors = ([] for _ in range(6))
    enabled = {'work': True, 'cancel': False}
    def submit(action):
        future = Future()
        queued.append((action, future))
        return future

    def settle(index):
        action, future = queued[index]
        future.set_result(action())

    def control(name):
        return SimpleNamespace(
            Enable=lambda value=True: enabled.__setitem__(name, value),
            Disable=lambda: enabled.__setitem__(name, False))

    def preflight(name):
        calls.append(name)
        if name != boundary:
            return
        if mode == 'closed':
            view.closed = True
            return
        if mode == 'ordinary_error':
            raise ValueError('ordinary playback failure')
        if mode == 'ordinary':
            return
        assert AudioStudioDialog._run(view, 'Replacement', lambda: 'new',
                                     new_done.append, stop_playback=False, quiet=True)
        if mode == 'settled':
            settle(0)
        if mode == 'replace_then_raise':
            raise ValueError('abandoned playback failure')

    view = SimpleNamespace(
        busy=False, closed=False, close_pending=False, cancelled=threading.Event(),
        controls=[control('work')], cancel_button=control('cancel'),
        windows_playback_controls=(), queue_state=SimpleNamespace(
            observe=lambda: preflight('observe')),
        playback=SimpleNamespace(native=object(), stop=lambda: preflight('stop')),
        _cancel_content_request=lambda: preflight('content_close'),
        executor=SimpleNamespace(submit=submit), wx=SimpleNamespace(CallAfter=lambda f: f()),
        _message=lambda *a, **k: None, _error=errors.append)
    admitted = AudioStudioDialog._run(view, 'Original', lambda: 'old', old_done.append,
                                     failed=old_failed.append, quiet=True)
    order = ['observe', 'content_close', 'stop']
    assert calls == order[:order.index(boundary) + 1]
    if mode == 'ordinary':
        assert admitted and len(queued) == 1 and not old_failed
        settle(0)
        assert old_done == ['old'] and not view.busy and not errors
    else:
        assert not admitted and not old_done and len(old_failed) == 1
        if mode == 'ordinary_error':
            assert errors == old_failed and not queued and not view.busy
        else:
            assert not errors
            if mode != 'replace_then_raise':
                assert isinstance(old_failed[0], InterruptedError)
            if mode == 'closed':
                assert view.closed and not queued and not view.busy
            elif mode == 'settled':
                assert len(queued) == 1 and new_done == ['new'] and not view.busy
            else:
                assert len(queued) == 1 and view.busy
                assert enabled == {'work': False, 'cancel': True}
                settle(0)
                assert new_done == ['new'] and not view.busy

@pytest.mark.parametrize('remaining', [0, 2])
def test_kx47_menu_exposes_explicit_private_scratch_cleanup_retry(monkeypatch, remaining):
    from threading import Event
    from carr_library.audio import cleanup
    from carr_library.ui import audio_studio, research_actions

    dialogs, calls = [], {}

    class Choice:
        def __init__(self, _window, _prompt, _title, choices):
            self.choices = choices
            self.destroyed = False
        def ShowModal(self):
            return 1
        def GetSelection(self):
            return 6
        def Destroy(self):
            self.destroyed = True

    def choice(*args):
        dialog = Choice(*args)
        dialogs.append(dialog)
        return dialog

    monkeypatch.setattr(audio_studio, '_studio_text',
                        lambda _studio, message, **values: message.format(**values))
    monkeypatch.setattr(research_actions, 'localize_dialog_buttons', lambda *args: None)
    monkeypatch.setattr(cleanup, 'retry_retained_private_cleanup', lambda: remaining)

    studio = audio_studio.AudioStudioDialog.__new__(audio_studio.AudioStudioDialog)
    studio.busy = False
    studio.closed = False
    studio.close_pending = False
    studio._omnivoice_setup_active = False
    studio.wx = SimpleNamespace(ID_OK=1, SingleChoiceDialog=choice)
    studio.dialog = object()
    studio.parent = object()
    studio.controller = object()
    studio._job_token = None
    studio.cancelled = Event()
    studio._message = lambda message, focus=False: calls.update(message=message, focus=focus)

    def run(label, action, done, **kwargs):
        calls['label'] = label
        calls['stop_playback'] = kwargs.get('stop_playback', True)
        calls['result'] = action()
        done(calls['result'])
        return True

    studio._run = run
    studio.kx47_voice()

    assert dialogs[0].choices[-1] == 'Retry retained KX-47 private scratch cleanup'
    assert dialogs[0].destroyed
    assert calls['label'] == 'Retrying retained KX-47 private scratch cleanup'
    assert calls['stop_playback'] is False
    assert calls['result'] == remaining
    assert calls['message'] == (
        'KX-47 private scratch cleanup retry finished. Remaining cleanup owners: '
        f'{remaining}.'
    )
    assert calls['focus'] is True
    assert not studio.cancelled.is_set()
