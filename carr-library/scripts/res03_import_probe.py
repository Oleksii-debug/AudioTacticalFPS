"""Exercise the existing Studio text-import handler with controlled dialogs.

The controller, file admission, draft and save/reopen are real in the source
qualification. File selection, confirmation and UI messages are controlled;
this is not native keyboard or NVDA evidence.
"""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace


def invoke_import(handler, studio, path, *, unsaved=True, stop=True, busy=False):
    calls = []
    errors = []

    def select_file(*args, **kwargs):
        calls.append('select')
        return path

    def confirm():
        calls.append('unsaved')
        return unsaved

    def stop_playback():
        calls.append('stop')
        return stop

    dialog = SimpleNamespace(
        controller=studio, busy=busy, parent=SimpleNamespace(ui_language='en'),
        _file=select_file, _unsaved=confirm, _stop_for_project_change=stop_playback,
        _refresh_text=lambda: calls.append('refresh'),
        _message=lambda *args, **kwargs: calls.append('message'),
        _error=errors.append,
    )
    handler(dialog)
    return calls, errors


def probe_imports(controller_factory, root, source, original_text):
    from carr_library.ui.audio_studio import AudioStudioDialog

    root = Path(root)
    root.mkdir(exist_ok=False)
    handler = AudioStudioDialog.import_text
    results = []
    text = 'Розділ 1\r\nПам’я́ть — voice.\r\n'
    expected_text_hash = sha256(text.encode('utf-8')).hexdigest()
    accepted = ('utf-8', 'utf-8-sig', 'utf-16-le', 'utf-16-be', 'utf-32-le', 'utf-32-be')
    for encoding in accepted:
        payload = text.encode(encoding)
        if encoding == 'utf-16-le':
            payload = b'\xff\xfe' + payload
        elif encoding == 'utf-16-be':
            payload = b'\xfe\xff' + payload
        elif encoding == 'utf-32-le':
            payload = b'\xff\xfe\x00\x00' + payload
        elif encoding == 'utf-32-be':
            payload = b'\x00\x00\xfe\xff' + payload
        path = root / ('Оригінал-' + encoding + '.txt')
        path.write_bytes(payload)
        studio = controller_factory()
        calls, errors = invoke_import(handler, studio, path)
        assert calls == ['unsaved', 'select', 'stop', 'refresh', 'message'] and not errors
        assert studio.input_kind == 'narration'
        assert studio.draft.source_text == studio.script == text
        assert studio.draft.source_id == 'text-file:' + expected_text_hash
        expected_reference = {'kind': 'local-text', 'filename': path.name,
                              'original_path': str(path.absolute()),
                              'bytes_sha256': sha256(payload).hexdigest()}
        assert studio.source_reference == expected_reference
        results.append({'case': encoding, 'status': 'PASS', 'bytes_sha256': expected_reference['bytes_sha256']})

        edited = text.replace('voice', 'голос')
        assert studio.edit_script(edited)
        saved = studio.save(root / (encoding + '.json'))
        reopened = controller_factory().open(saved)
        assert reopened.draft.source_text == text and reopened.script == edited
        assert reopened.source_reference == expected_reference
        # An imported file must never be treated as an overwriteable output.
        try:
            reopened.export_reading_copy(path, overwrite=True)
        except ValueError:
            pass
        else:
            raise AssertionError('The immutable original was admitted as an export destination.')
        assert path.read_bytes() == payload
        results.append({'case': encoding + '-edit-save-reopen-protect', 'status': 'PASS'})

    invalid = root / 'invalid-utf8.txt'
    invalid.write_bytes(b'\xffinvalid')
    oversized = root / 'oversized.txt'
    oversized.write_bytes(b'123456789')
    invalid32 = root / 'invalid-utf32.txt'
    invalid32.write_bytes(b'\xff\xfe\x00\x00A')
    nul = root / 'embedded-nul.txt'
    nul.write_bytes(b'\xff\xfe\x00\x00' + 'First\x00Second'.encode('utf-32-le'))
    missing = root / 'absent.txt'
    cases = (
        ('busy', source, {'busy': True}, [], False),
        ('unsaved-refused', source, {'unsaved': False}, ['unsaved'], False),
        ('file-selection-cancelled', None, {}, ['unsaved', 'select'], False),
        ('playback-stop-refused', source, {'stop': False}, ['unsaved', 'select', 'stop'], False),
        ('invalid-encoding', invalid, {}, ['unsaved', 'select'], True),
        ('invalid-utf32', invalid32, {}, ['unsaved', 'select'], True),
        ('embedded-nul-utf32', nul, {}, ['unsaved', 'select'], True),
        ('missing-file', missing, {}, ['unsaved', 'select'], True),
        ('loading-budget', oversized, {}, ['unsaved', 'select'], True),
    )
    for name, selected, options, expected_calls, error_expected in cases:
        studio = controller_factory()
        studio.new('Existing project — keep me')
        if name == 'loading-budget':
            studio.loading_budget = 8
        before = studio.to_dict()
        calls, errors = invoke_import(handler, studio, selected, **options)
        assert calls == expected_calls, (name, calls)
        assert len(errors) == int(error_expected), (name, errors)
        assert studio.to_dict() == before, name
        results.append({'case': name, 'status': 'PASS'})

    studio = controller_factory()
    calls, errors = invoke_import(handler, studio, source)
    assert calls == ['unsaved', 'select', 'stop', 'refresh', 'message'] and not errors
    assert studio.draft.source_text == studio.script == original_text
    assert studio.source_reference['bytes_sha256'] == sha256(source.read_bytes()).hexdigest()
    assert studio.input_kind == 'narration'
    results.append({'case': 'actual-episode-file-import', 'status': 'PASS'})
    return studio, results
