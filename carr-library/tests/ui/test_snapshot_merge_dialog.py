"""Real merge service behind native action orchestration; no native/NVDA claim."""
from pathlib import Path
import json
import sys
from threading import Event
from types import SimpleNamespace
import pytest
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup
from carr_library.ui import snapshot_merge as ui

class Frame:
    def __init__(self, library, workspace):
        self.library, self.workspace = library, workspace
        self.ui_language = 'en'
        self._closing, self.working = False, False
        self.cancel_event = Event()
        self.queued, self.messages, self.outputs, self.opened = [], [], [], []
    def report(self, text):
        self.messages.append(text)
    def run_job(self, title, operation, done):
        self.queued.append((title, operation, done))
        return self.queued[-1]

@pytest.fixture
def prepared(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'current')
    ws = app.create_workspace('Reviewed merge')
    topic = app.create_topic(ws, 'Retained evidence')
    app.add_text(ws, 'Exact source', 'Railway unchanged quotation.')
    hit, = app.search(ws, 'Railway')
    evidence = app.save_hit(ws, topic, hit.ref, hit.revision, 'First note')
    first = tmp_path / 'first-snapshot'
    first_hash = create_backup(app, first)
    other = LibraryApp(restore_backup(first, tmp_path / 'other', first_hash))
    with other.write(ws) as db:
        db.execute('UPDATE research_evidence SET note=? WHERE workspace=? AND topic=? AND id=?',
                   ('Explicitly chosen second note', ws, topic, evidence))
    other.add_text(ws, 'Additional', 'Independent addition.')
    second = tmp_path / 'second-snapshot'
    second_hash = create_backup(other, second)
    frame = Frame(app, ws)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app',
        SimpleNamespace(show_text=lambda parent, title, text: frame.outputs.append((title, text))))
    folders, codes = iter((first, second)), iter((first_hash, second_hash))
    monkeypatch.setattr(ui, '_directory', lambda *args: next(folders))
    monkeypatch.setattr(ui, '_text', lambda *args: next(codes))
    destination = tmp_path / 'merged'
    monkeypatch.setattr(ui, '_destination', lambda *args: destination)
    monkeypatch.setattr(ui, '_review', lambda frame, plan: {row.identity: 'second' for row in plan.conflicts})
    monkeypatch.setattr(ui, '_confirm', lambda *args: True)
    return frame, destination, topic, evidence

def execute(frame):
    _, operation, done = frame.queued.pop(0)
    value = operation()
    done(value)
    return value

def test_conflict_review_reads_exact_changed_note_before_frozen_payload(prepared):
    frame, *_ = prepared
    ui.show_snapshot_merge(frame)
    _, operation, _ = frame.queued.pop(0)
    plan = operation()
    row = next(item for item in plan.conflicts if item.kind == 'research_evidence')
    text = ui.conflict_details(row)
    assert 'Note: First note' in text and 'Note: Explicitly chosen second note' in text
    assert 'Unchanged quotation:\nRailway' in text
    assert '"payload"' not in text and '"checksum"' not in text
    assert json.loads(row.first)['payload'] == json.loads(row.second)['payload']
    assert len(text) < 400

def test_truncated_conflict_preview_retains_its_explicit_digest_marker():
    from carr_library.snapshot_merge import Conflict
    row = Conflict('evidence:id', 'research_evidence', ('id',),
                   '{"note":"bounded…\n… SHA256: retained-first',
                   '{"note":"bounded…\n… SHA256: retained-second')
    text = ui.conflict_details(row)
    assert row.first in text and row.second in text

def test_frozen_conflict_keeps_full_identity_comparison_and_refusal():
    from carr_library.snapshot_merge import Conflict
    row = Conflict('revision:id', 'revision', ('id',),
                   '{"raw":"first immutable"}', '{"raw":"second immutable"}', True)
    text = ui.conflict_details(row)
    assert text.startswith('Incompatible immutable identity — merge refused')
    assert row.first in text and row.second in text

def test_action_previews_then_requires_review_and_creates_reopenable_library(prepared):
    frame, destination, topic, evidence = prepared
    original = frame.library
    ui.show_snapshot_merge(frame)
    assert len(frame.queued) == 1 and not destination.exists()
    plan = execute(frame)
    assert plan.conflicts and len(frame.queued) == 1 and not destination.exists()
    receipt = execute(frame)
    assert receipt['restored'] and destination.is_dir()
    assert frame.library is original and not frame.opened
    after = LibraryApp(destination).evidence(frame.workspace, topic)[0]
    assert after.evidence_id == evidence and after.note == 'Explicitly chosen second note'
    assert frame.outputs and 'Open it explicitly' in frame.outputs[-1][1]
    assert receipt['decision_sha256'] in frame.outputs[-1][1]

@pytest.mark.parametrize('point', ['folder', 'checksum', 'review', 'destination', 'confirmation'])
def test_cancel_each_user_decision_never_publishes(prepared, monkeypatch, point):
    frame, destination, *_ = prepared
    if point == 'folder':
        monkeypatch.setattr(ui, '_directory', lambda *args: None)
    if point == 'checksum':
        monkeypatch.setattr(ui, '_text', lambda *args: None)
    if point == 'review':
        monkeypatch.setattr(ui, '_review', lambda *args: None)
    if point == 'destination':
        monkeypatch.setattr(ui, '_destination', lambda *args: None)
    if point == 'confirmation':
        monkeypatch.setattr(ui, '_confirm', lambda *args: False)
    ui.show_snapshot_merge(frame)
    if frame.queued:
        execute(frame)
    assert not frame.queued and not destination.exists()

@pytest.mark.parametrize('change', ['closing', 'root', 'library', 'cancel'])
def test_scope_and_stop_are_read_again_when_worker_starts(prepared, tmp_path, change):
    frame, destination, *_ = prepared
    ui.show_snapshot_merge(frame)
    if change == 'closing':
        frame._closing = True
    if change == 'root':
        frame.library.root = tmp_path / 'changed-root'
    if change == 'library':
        frame.library = LibraryApp(tmp_path / 'replacement')
    if change == 'cancel':
        frame.cancel_event.set()
    with pytest.raises(InterruptedError):
        execute(frame)
    assert not destination.exists() and not frame.outputs

def test_scope_switch_after_preview_does_not_accept_old_review(prepared, tmp_path):
    frame, destination, *_ = prepared
    ui.show_snapshot_merge(frame)
    _, operation, done = frame.queued.pop(0)
    plan = operation()
    frame.library = LibraryApp(tmp_path / 'new-current')
    done(plan)
    assert not frame.queued and not destination.exists()

def test_explicit_preview_cannot_bypass_service_conflict_choices(prepared, monkeypatch):
    frame, destination, *_ = prepared
    monkeypatch.setattr(ui, '_review', lambda *args: {})
    ui.show_snapshot_merge(frame)
    execute(frame)
    with pytest.raises(ValueError, match='Resolve every'):
        execute(frame)
    assert not destination.exists()

def test_active_library_cannot_contain_merge_destination(prepared, monkeypatch):
    frame, _, *_ = prepared
    nested = frame.library.root / 'nested'
    monkeypatch.setattr(ui, '_destination', lambda *args: nested)
    ui.show_snapshot_merge(frame)
    execute(frame)
    assert not frame.queued and not nested.exists()
    assert any('outside' in text for text in frame.messages)

def test_late_cancel_preserves_completed_receipt(prepared):
    frame, destination, *_ = prepared
    ui.show_snapshot_merge(frame)
    execute(frame)
    _, operation, done = frame.queued.pop(0)
    receipt = operation()
    frame.cancel_event.set()
    done(receipt)
    assert destination.exists() and frame.outputs

def test_busy_frame_does_not_open_another_prompt(prepared, monkeypatch):
    frame, destination, *_ = prepared
    frame.working = True
    monkeypatch.setattr(ui, '_directory', lambda *args: pytest.fail('A busy frame opened a prompt'))
    ui.show_snapshot_merge(frame)
    assert not frame.queued and frame.messages and not destination.exists()

def test_labels_and_readable_summary_match_the_selected_interface(prepared):
    frame, _, *_ = prepared
    ui.show_snapshot_merge(frame)
    plan = execute(frame)
    frame.ui_language = 'uk'
    tr = ui.translator(frame)
    assert tr('Review snapshot merge') == 'Перегляд об’єднання знімків'
    text = ui.summary(plan, tr)
    assert 'Відсутні записи додаються' in text and 'Обидві вхідні копії' in text
    assert plan.first.manifest_sha256 in text and plan.second.manifest_sha256 in text
