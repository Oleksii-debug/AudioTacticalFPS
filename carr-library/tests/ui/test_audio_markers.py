"""Real current draft/save boundaries and inert native marker form callbacks."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.markers import MarkerEditor
from carr_library.audio.models import Role, canonical
from carr_library.audio.production import parse_script
from carr_library.ui.audio_markers import marker_values, show_marker_editor
from carr_library.ui.audio_studio import AudioStudioDialog, StudioController


def studio(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    value = StudioController(private_root=app.root)
    value.new('# First\nExact source.\n# Second\nOther source.', input_kind='script')
    return app, value


def apply(value, request):
    editor = value.marker_editor(value.marker_snapshot())
    result = value.prepare_marker_edit(editor, request)
    changed = value.accept_marker_edit(result)
    return changed, result


def add(value, *, scene='scene-000001', label='Review', position=.125):
    return apply(value, {'action': 'add', 'scene_id': scene, 'position': position, 'label': label})


def test_marker_changes_use_one_actual_draft_history_and_unchanged_noop_saved_bytes(tmp_path):
    app, value = studio(tmp_path)
    original = value.script
    path = value.save_in_library()
    original_bytes = path.read_bytes()
    changed, added = add(value)
    assert changed and len(value.draft.edits) == 1
    assert value.draft.source_text == original and value.dirty
    value.save()
    committed = path.read_bytes()
    assert committed != original_bytes and not value.dirty
    stamp = path.stat()
    marker = value.plan().markers[0]
    before = value.draft.to_dict()
    changed, _ = apply(value, {'action': 'edit', 'marker_id': marker.id,
                              'position': marker.position, 'label': marker.label})
    assert not changed and value.draft.to_dict() == before and not value.dirty
    assert path.read_bytes() == committed
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (stamp.st_ino, stamp.st_mtime_ns)
    changed, _ = apply(value, {'action': 'edit', 'marker_id': marker.id,
                              'position': 1, 'label': 'Reviewed'})
    assert changed and len(value.draft.edits) == 2
    assert value.plan().markers[0].id == marker.id
    assert value.draft.undo() and value.plan().markers[0] == marker
    assert value.draft.redo() and value.plan().markers[0].label == 'Reviewed'
    changed, _ = apply(value, {'action': 'remove', 'marker_id': marker.id})
    assert changed and value.script == original and len(value.draft.edits) == 3
    assert value.plan().schema_version == 1
    value.save()
    reopened = StudioController(private_root=app.root).open(path)
    assert reopened.script == original and reopened.draft.source_text == original
    assert reopened.draft.to_dict() == value.draft.to_dict()


@pytest.mark.parametrize('mutation', ['text', 'title', 'voice', 'language', 'source-reference', 'project-id'])
def test_actual_pending_marker_result_cannot_cross_a_changed_draft_scope(tmp_path, mutation):
    _, value = studio(tmp_path)
    value.save_in_library()
    editor = value.marker_editor(value.marker_snapshot())
    pending = value.prepare_marker_edit(editor, {'action': 'add', 'scene_id': 'scene-000001',
                                                 'position': 0, 'label': 'Pending'})
    if mutation == 'text':
        value.edit_script(value.script + '\nNew words.')
    elif mutation == 'source-reference':
        value.source_reference = {'kind': 'local-text', 'original_path': str(tmp_path / 'different.txt')}
    elif mutation == 'project-id':
        value.project_id = 'a' * 32
    else:
        value.configure(**{mutation: 'Different'})
    before = value.draft.to_dict()
    with pytest.raises(ValueError, match='changed'):
        value.accept_marker_edit(pending)
    assert value.draft.to_dict() == before and not value.plan().markers


@pytest.mark.parametrize('stop', ['true', 'exception'])
def test_prepared_marker_cancellation_preserves_real_saved_project_and_history(tmp_path, stop):
    _, value = studio(tmp_path)
    path = value.save_in_library()
    before, history = path.read_bytes(), value.draft.to_dict()
    original = TimeoutError('Retain this exact marker control object')
    def cancelled():
        if stop == 'exception':
            raise original
        return True
    editor = value.marker_editor(value.marker_snapshot())
    with pytest.raises(RenderCancelled if stop == 'true' else TimeoutError) as caught:
        value.prepare_marker_edit(editor, {'action': 'add', 'scene_id': 'scene-000001',
                                           'position': 0, 'label': 'Stopped'}, cancelled=cancelled)
    if stop == 'exception':
        assert caught.value is original
    assert path.read_bytes() == before and value.draft.to_dict() == history
    assert value._render_lock.acquire(blocking=False)
    value._render_lock.release()


def test_marker_save_retains_current_cas_and_recovery_without_erasing_a_commit(tmp_path):
    app, value = studio(tmp_path)
    path = value.save_in_library()
    add(value)
    value.save()
    first = path.read_bytes()
    marker = value.plan().markers[0]
    apply(value, {'action': 'edit', 'marker_id': marker.id, 'position': .5, 'label': 'Recovery'})
    recovery = value.save_recovery()
    assert recovery.is_file() and path.read_bytes() == first
    reopened = StudioController(private_root=app.root).open(path)
    reopened.recover()
    assert reopened.plan().markers[0].label == 'Recovery' and reopened.dirty
    expected = reopened.draft.to_dict()
    with pytest.raises(TimeoutError):
        reopened.save(cancelled=lambda: True)
    assert path.read_bytes() == first and reopened.draft.to_dict() == expected
    competing = json.loads(first)
    competing['title'] = 'Another writer'
    competing_raw = json.dumps(competing, ensure_ascii=False).encode('utf-8')
    path.write_bytes(competing_raw)
    with pytest.raises(ValueError, match='changed outside'):
        reopened.save()
    assert path.read_bytes() == competing_raw and reopened.draft.to_dict() == expected
    assert not list(path.parent.glob('.studio-save-*'))


@pytest.mark.parametrize('change', ['rename', 'delete', 'duplicate-replace'])
def test_controller_and_literal_replace_refuse_marker_scene_retargeting(tmp_path, change):
    _, value = studio(tmp_path)
    if change == 'duplicate-replace':
        value.edit_script(value.script.replace('# Second', '# First'))
    add(value)
    before = value.draft.to_dict()
    if change == 'rename':
        operation = lambda: value.edit_script(value.script.replace('# First', '# Renamed'))
    elif change == 'delete':
        operation = lambda: value.edit_script(value.script.replace('# First\nExact source.\n', ''))
    else:
        operation = lambda: value.replace_literal('Exact', 'Changed')
    with pytest.raises(ValueError, match='scene|ambiguous'):
        operation()
    assert value.draft.to_dict() == before
    value.configure(title='Project title only')
    assert value.plan().markers[0].scene_id == 'scene-000001'


def test_actual_book_plan_and_literal_drafts_refuse_marker_metadata_without_changing_the_plan(tmp_path):
    from carr_library.audio.book_plan import BookPlan, SplitOptions, capture_plan
    from carr_library.audio.book_store import BookStore
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Original book')
    imported = app.add_text(workspace, 'Book', 'Exact original book words.')
    plan = capture_plan(app, workspace, imported['edition'], options=SplitOptions(),
                        role=Role('Narrator'))
    store = BookStore(app.root)
    store.save(plan)
    original = store.path(plan.id, 'plans').read_bytes()
    path = tmp_path / 'book-part.json'
    path.write_text(json.dumps(plan.document(1), ensure_ascii=False), encoding='utf-8')
    value = StudioController(private_root=app.root).open(path)
    before = value.draft.to_dict()
    with pytest.raises(ValueError, match='Structured'):
        value.marker_snapshot()
    value.configure(input_kind='script')
    with pytest.raises(ValueError, match='Book-plan'):
        value.marker_snapshot()
    with pytest.raises(ValueError, match='Book-plan'):
        value.edit_script('[marker id=m scene=scene-000001 position=0 label=One]\n' + value.script)
    with pytest.raises(ValueError, match='Book-plan'):
        value.replace_literal(value.script, '[marker id=m scene=scene-000001 position=0 label=One]\n' + value.script)
    assert value.draft.to_dict() == before and store.path(plan.id, 'plans').read_bytes() == original
    assert BookPlan.from_dict(plan.to_dict()) == store.load(plan.id)
    value.new('Literal [marker id=never] text.')
    literal = value.plan()
    with pytest.raises(ValueError, match='Structured'):
        value.marker_snapshot()
    assert value.plan() == literal and literal.markers == ()


@pytest.mark.parametrize('position,rate,expected', [
    ('0', 8000, 0), ('.0001', 8000, 1 / 8000), ('0.5', 48000, .5),
])
def test_ui_form_explicitly_quantizes_to_the_existing_sample_grid(position, rate, expected):
    assert marker_values(position, 'Сцена ďalej', sample_rate=rate) == {
        'position': expected, 'label': 'Сцена ďalej'}


@pytest.mark.parametrize('position,label', [
    ('nan', 'Bad'), ('inf', 'Bad'), ('-0.000001', 'Bad'), ('31536001', 'Bad'),
    ('words', 'Bad'), (True, 'Bad'), ('0', ''), ('0', 'x' * 257), ('0', 'two\nlines'),
])
def test_ui_form_never_clamps_invalid_values_or_passes_control_text(position, label):
    with pytest.raises(ValueError):
        marker_values(position, label, sample_rate=8000)


def native_fixture(monkeypatch, action, *, answer=None):
    """Inert controls execute the actual callback; no wx/native qualification."""
    nodes, dialogs, questions = {}, [], []
    class Node:
        def __init__(self, *args, **kwargs):
            self.value = kwargs.get('value', '')
            self.choices = list(kwargs.get('choices', ()))
            self.index, self.handlers, self.enabled = -1, {}, True
            self.destroyed, self.result = False, None
            self.title = kwargs.get('title')
        def SetName(self, name):
            self.name = name
            nodes[name] = self
        def SetSelection(self, index): self.index = index
        def GetSelection(self): return self.index
        def SetItems(self, items): self.choices = list(items)
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value
        def SetMaxLength(self, value): self.maximum = value
        def Bind(self, event, callback): self.handlers[event] = callback
        def Enable(self, value=True): self.enabled = value
        def SetFocus(self): self.focused = True
        def SetSizer(self, layout): pass
        def SetEscapeId(self, identity): self.escape = identity
        def EndModal(self, identity): self.result = identity
        def Destroy(self): self.destroyed = True
    class Dialog(Node):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            dialogs.append(self)
        def ShowModal(self):
            action(nodes, self)
            return self.result or wx.ID_CANCEL
    class Question(Node):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.style = args[3]
            questions.append(self)
        def ShowModal(self): return wx.ID_NO if answer is None else answer
    class Sizer:
        def __init__(self, *args, **kwargs): pass
        def Add(self, *args, **kwargs): pass
        def AddGrowableCol(self, *args): pass
    wx = SimpleNamespace(Dialog=Dialog, MessageDialog=Question, StaticText=Node,
        Choice=Node, TextCtrl=Node, Button=Node, BoxSizer=Sizer, FlexGridSizer=Sizer,
        VERTICAL=1, HORIZONTAL=2, EXPAND=4, ALL=8, ALIGN_CENTER_VERTICAL=16,
        DEFAULT_DIALOG_STYLE=32, RESIZE_BORDER=64, TE_READONLY=128, TE_MULTILINE=256,
        YES_NO=512, NO_DEFAULT=1024, ICON_QUESTION=2048,
        ID_OK=1, ID_CANCEL=2, ID_YES=3, ID_NO=4, EVT_CHOICE='choice', EVT_BUTTON='button')
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx, nodes, dialogs, questions


@pytest.mark.parametrize('mode', ['add', 'edit', 'remove-no', 'remove-yes'])
def test_actual_form_callback_binds_selected_identity_and_default_no(monkeypatch, mode):
    source = '[marker id=m scene=scene-000001 position=.125 label=Original]\n[pause 1]'
    plan = parse_script(source)
    def choose(nodes, dialog):
        if mode in ('add', 'edit'):
            nodes['Marker name'].ChangeValue('Live name')
            nodes['Position in scene, seconds'].ChangeValue('.25')
            key = 'Add scene marker' if mode == 'add' else 'Save marker settings'
        else:
            key = 'Remove scene marker'
        nodes[key].handlers['button'](None)
    wx, nodes, dialogs, questions = native_fixture(
        monkeypatch, choose, answer=3 if mode == 'remove-yes' else None)
    calls = []
    result = show_marker_editor(None, plan, selected_id='m', current=lambda: calls.append(True))
    assert dialogs[0].destroyed and len(calls) >= 4
    if mode == 'remove-no':
        assert result is None
    elif mode == 'remove-yes':
        assert result == {'action': 'remove', 'marker_id': 'm'}
    else:
        assert result == {'action': mode, ('scene_id' if mode == 'add' else 'marker_id'):
                          ('scene-000001' if mode == 'add' else 'm'),
                          'position': .25, 'label': 'Live name'}
    if mode.startswith('remove'):
        assert len(questions) == 1 and questions[0].destroyed
        assert questions[0].style & wx.NO_DEFAULT
    assert plan == parse_script(source)


@pytest.mark.parametrize('boundary', ['before-click', 'after-modal'])
def test_actual_modal_scope_checks_never_return_stale_marker_requests(monkeypatch, boundary):
    changed = [False]
    def choose(nodes, dialog):
        if boundary == 'before-click':
            changed[0] = True
        nodes['Marker name'].ChangeValue('Old selection')
        nodes['Add scene marker'].handlers['button'](None)
        if boundary == 'after-modal':
            changed[0] = True
    wx, nodes, dialogs, questions = native_fixture(monkeypatch, choose)
    original = InterruptedError('The actual draft owner changed')
    def current():
        if changed[0]:
            raise original
    if boundary == 'after-modal':
        with pytest.raises(InterruptedError) as caught:
            show_marker_editor(None, parse_script('[pause 1]'), current=current)
        assert caught.value is original
    else:
        assert show_marker_editor(None, parse_script('[pause 1]'), current=current) is None
        assert nodes['Scene marker editing status'].GetValue() == str(original)
    assert dialogs[0].destroyed and questions == []


@pytest.mark.parametrize('change', ['none', 'closed', 'controller', 'draft', 'late-result'])
def test_actual_studio_marker_callback_preserves_its_current_owner_through_delivery(tmp_path, monkeypatch, change):
    import threading
    import carr_library.ui.audio_markers as form
    from carr_library.reader.narration_text import NarrationDraft
    _, value = studio(tmp_path)
    path = value.save_in_library()
    saved = path.read_bytes()
    original_draft = value.draft
    errors, messages, stages = [], [], []
    dialog = SimpleNamespace(controller=value, closed=False, close_pending=False,
        cancelled=threading.Event(), dialog=object(), _capture=lambda: None,
        _error=errors.append, _refresh_text=lambda: None,
        script=SimpleNamespace(SetFocus=lambda: None),
        _message=lambda message, **kwargs: messages.append(message))
    request = {'action': 'add', 'scene_id': 'scene-000001', 'position': 0, 'label': 'Explicit'}
    def selected(parent, plan, **kwargs):
        kwargs['current']()
        return dict(request)
    monkeypatch.setattr(form, 'show_marker_editor', selected)
    def run(label, action, done):
        try:
            stages.append(label)
            result = action()
            if len(stages) == 1:
                if change == 'closed':
                    dialog.closed = True
                elif change == 'controller':
                    dialog.controller = StudioController(private_root=value.private_root)
                elif change == 'draft':
                    value.draft = NarrationDraft.from_dict(value.draft.to_dict())
            elif change == 'late-result':
                value.configure(title='Different title before delivery')
            done(result)
        except Exception as error:
            errors.append(error)
        return True
    dialog._run = run
    AudioStudioDialog.edit_markers(dialog)
    assert path.read_bytes() == saved
    if change == 'none':
        assert not errors and len(stages) == 2 and len(value.draft.edits) == 1
        assert value.plan().markers[0].label == 'Explicit'
        assert value.draft is original_draft and len(messages) == 1
    else:
        assert len(errors) == 1 and isinstance(errors[0], (ValueError, InterruptedError))
        assert value.draft.edits == () and not value.plan().markers
        assert messages == []


def test_actual_current_studio_lock_refuses_marker_work_until_render_releases_it(tmp_path):
    _, value = studio(tmp_path)
    editor = value.marker_editor(value.marker_snapshot())
    before = value.draft.to_dict()
    assert value._render_lock.acquire(blocking=False)
    try:
        with pytest.raises(ValueError, match='active Studio'):
            value.prepare_marker_edit(editor, {'action': 'add', 'scene_id': 'scene-000001',
                                               'position': 0, 'label': 'Busy'})
    finally:
        value._render_lock.release()
    assert value.draft.to_dict() == before
    changed, _ = add(value)
    assert changed and len(value.draft.edits) == 1


@pytest.mark.parametrize('malformed', ['pause-value', 'marker-value'])
def test_invalid_marked_text_roundtrips_real_recovery_and_undo_without_becoming_a_plan(
        tmp_path, malformed):
    app, value = studio(tmp_path)
    add(value)
    path = value.save_in_library()
    valid = value.script
    marker = value.plan().markers[0]
    committed = path.read_bytes()
    invalid = (valid + '\n[pause not-a-number]' if malformed == 'pause-value'
               else valid.replace('position=0.125', 'position=not-a-number'))
    assert invalid != valid
    assert value.edit_script(invalid)
    expected = value.draft.to_dict()
    assert value.draft.source_text == '# First\nExact source.\n# Second\nOther source.'
    recovery = value.save_recovery()
    assert recovery.is_file() and path.read_bytes() == committed

    calls = []
    reopened = StudioController(private_root=app.root,
        renderer=lambda *args, **kwargs: calls.append('rendered')).open(path)
    reopened.recover()
    assert reopened.script == invalid and reopened.draft.to_dict() == expected
    assert tuple(reopened.draft.previous_texts())[0] == valid
    with pytest.raises(ValueError):
        reopened.plan()
    with pytest.raises(ValueError):
        reopened.render()
    with pytest.raises(ValueError):
        reopened.marker_editor(reopened.marker_snapshot())
    assert calls == []
    assert reopened._render_lock.acquire(blocking=False)
    reopened._render_lock.release()

    prior = reopened.draft.previous_texts()
    assert reopened.draft.undo()
    assert reopened.plan().markers == (marker,) and reopened.script == valid
    assert next(prior) == valid
    assert reopened.draft.redo() and reopened.script == invalid
    reopened.save()
    saved = StudioController(private_root=app.root).open(path)
    assert saved.script == invalid and saved.draft.to_dict() == expected
    assert saved.edit_script(valid + '\nMore reviewed words.')
    assert saved.plan().markers == (marker,)
    assert saved.draft.source_text == value.draft.source_text
    assert saved.draft.edits[:-1] == value.draft.edits


@pytest.mark.parametrize('change', ['scene-id', 'reorder', 'rename'])
def test_invalid_saved_edits_cannot_erase_the_prior_marker_binding_before_a_valid_edit(
        tmp_path, change):
    app, value = studio(tmp_path)
    add(value)
    path = value.save_in_library()
    valid = value.script
    marker = value.plan().markers[0]
    assert value.edit_script(valid + '\n[pause bad]')
    assert value.edit_script(valid + '\n[pause still-bad]')
    value.save()
    reopened = StudioController(private_root=app.root).open(path)
    if change == 'scene-id':
        invalid_mapping = valid.replace('scene=scene-000001', 'scene=scene-000002')
    elif change == 'reorder':
        invalid_mapping = valid.replace(
            '# First\nExact source.\n# Second\nOther source.',
            '# Second\nOther source.\n# First\nExact source.')
    else:
        invalid_mapping = valid.replace('# First', '# Renamed')
    before = reopened.draft.to_dict()
    saved = path.read_bytes()
    with pytest.raises(ValueError, match='scene|ambiguous'):
        reopened.edit_script(invalid_mapping)
    assert reopened.draft.to_dict() == before and path.read_bytes() == saved
    assert tuple(reopened.draft.previous_texts())[1] == valid

    # Explicitly remove the old directives, fix the script, then use the same
    # marker editor to review a new binding. No marker is silently retargeted.
    repaired = '\n'.join(line for line in invalid_mapping.splitlines()
                         if not line.startswith('[marker '))
    assert reopened.edit_script(repaired) and reopened.plan().markers == ()
    changed, _ = add(reopened, scene='scene-000002', label='Reviewed new binding')
    assert changed and reopened.plan().markers[0].id != marker.id
    assert reopened.plan().markers[0].scene_id == 'scene-000002'
    assert reopened.draft.source_text == value.draft.source_text


def test_missing_valid_marker_baseline_preserves_raw_text_and_requires_explicit_repair(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    invalid = '[marker id=old scene=scene-000001 position=0 label=Unreviewed]\n[pause bad]'
    value = StudioController(private_root=app.root)
    value.new(invalid, input_kind='script')
    path = value.save_in_library()
    original = path.read_bytes()
    reopened = StudioController(private_root=app.root).open(path)
    assert reopened.script == invalid and reopened.draft.edits == ()
    before = reopened.draft.to_dict()
    with pytest.raises(ValueError, match='No valid marker binding baseline'):
        reopened.edit_script(invalid.replace('[pause bad]', '[pause .25]'))
    assert reopened.draft.to_dict() == before and path.read_bytes() == original
    with pytest.raises(ValueError):
        reopened.plan()
    assert reopened.edit_script('[pause .25]')
    changed, _ = add(reopened, position=0)
    assert changed and reopened.plan().markers[0].id != 'old'
    reopened.save()
    assert StudioController(private_root=app.root).open(path).plan().markers == reopened.plan().markers


def test_marker_baseline_budget_never_discards_history_or_blocks_inert_draft_edits(tmp_path):
    _, value = studio(tmp_path)
    add(value)
    value.save_in_library()
    valid = value.script
    invalid = valid + '\n[pause incomplete]'
    value.loading_budget = 1
    assert value.edit_script(invalid)
    before = value.draft.to_dict()
    with pytest.raises(ValueError, match='configured review budget'):
        value.edit_script(valid.replace('# First', '# Retargeted'))
    assert value.draft.to_dict() == before
    assert tuple(value.draft.previous_texts())[0] == valid
    # The explicit repair path needs no semantic scan of discarded bindings.
    repaired = '\n'.join(line for line in valid.splitlines() if not line.startswith('[marker '))
    assert value.edit_script(repaired) and value.plan().markers == ()
    assert value.draft.to_dict()['edits'][:-1] == before['edits']
    assert value.draft.source_text == before['source_text']


def test_actual_autosave_and_save_before_close_keep_invalid_marked_native_text(tmp_path):
    """Only inactive native controls/lifecycle are doubles; all saved state is real."""
    import threading
    app, value = studio(tmp_path)
    add(value)
    path = value.save_in_library()
    valid = value.script
    marker = value.plan().markers[0]
    committed = path.read_bytes()
    invalid = valid + '\n[pause unfinished]'
    messages, lifecycle, questions = [], [], []

    class Control:
        def __init__(self, text='', selected=-1):
            self.text, self.selected = text, selected
        def GetValue(self): return self.text
        def ChangeValue(self, text): self.text = text
        def GetSelection(self): return self.selected
        def SetSelection(self, selected): self.selected = selected
        def SetFocus(self): pass

    class Question:
        def __init__(self, *args):
            questions.append(self)
            self.destroyed = False
        def ShowModal(self): return wx.ID_YES
        def Destroy(self): self.destroyed = True

    wx = SimpleNamespace(MessageDialog=Question, ID_YES=1, ID_NO=2, ID_CANCEL=3,
                         YES_NO=4, CANCEL=8, CANCEL_DEFAULT=16, ICON_QUESTION=32,
                         NOT_FOUND=-1)
    dialog = SimpleNamespace(controller=value, wx=wx, busy=False, closed=False,
        editing_dirty=True, _script_dirty=True, _loading=False, voice_rows=[],
        title=Control(value.title), voice=Control(), language=Control(value.language),
        input_kind=Control(selected=1), output=Control(str(value.output_dir)),
        script=Control(invalid), differences=Control(),
        dialog=SimpleNamespace(SetTitle=lambda text: None, IsModal=lambda: False,
                               Hide=lambda: lifecycle.append('hidden')),
        cancelled=threading.Event(),
        playback=SimpleNamespace(close=lambda: lifecycle.append('playback-closed')),
        timer=SimpleNamespace(Stop=lambda: lifecycle.append('autosave-stopped')),
        playback_timer=SimpleNamespace(Stop=lambda: lifecycle.append('playback-timer-stopped')),
        executor=SimpleNamespace(shutdown=lambda **kwargs: lifecycle.append('executor-shutdown')),
        _cancel_content_request=lambda: lifecycle.append('content-cancelled'),
        _message=lambda message, **kwargs: messages.append(message),
        _error=lambda error: pytest.fail(str(error)))
    dialog._capture = lambda: AudioStudioDialog._capture(dialog)
    dialog._refresh_text = lambda: AudioStudioDialog._refresh_text(dialog)
    dialog.save = lambda: AudioStudioDialog.save(dialog)
    dialog._unsaved = lambda: AudioStudioDialog._unsaved(dialog)

    AudioStudioDialog.autosave(dialog)
    assert value.script == invalid and path.read_bytes() == committed
    recovered = StudioController(private_root=app.root).open(path)
    recovered.recover()
    assert recovered.script == invalid and recovered.draft.to_dict() == value.draft.to_dict()
    assert messages[-1] == 'Recovery draft saved. Ctrl+S commits the project.'

    second = invalid + '\n[pause also-unfinished]'
    dialog.script.ChangeValue(second)
    dialog._script_dirty = dialog.editing_dirty = True
    AudioStudioDialog.close(dialog)
    assert dialog.closed and dialog.cancelled.is_set()
    assert len(questions) == 1 and questions[0].destroyed
    assert lifecycle == ['content-cancelled', 'playback-closed', 'autosave-stopped',
                         'playback-timer-stopped', 'executor-shutdown', 'hidden']
    reopened = StudioController(private_root=app.root).open(path)
    assert reopened.script == second and reopened.draft.to_dict() == value.draft.to_dict()
    with pytest.raises(ValueError):
        reopened.plan()
    assert reopened.draft.undo() and reopened.script == invalid
    assert reopened.draft.undo() and reopened.script == valid
    assert reopened.plan().markers == (marker,)
