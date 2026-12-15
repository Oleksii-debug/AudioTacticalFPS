"""Independent b09/5a history review with real local SQLite and authored data.

No provider, vault or transport is invoked. Corruption cases change only this
test's owned ledger to check whether a retained review still names the row that
will actually be reconciled. These are regression expectations, not accepted CI.
"""
from contextlib import closing
from dataclasses import asdict
import shutil
import sqlite3
from types import ModuleType, SimpleNamespace

import pytest

from carr_library.provider_history import ProviderHistory
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderProfile, ProviderRequest, _digest
from carr_library.ui.provider_history_dialog import history_details
from carr_library.ui.provider_job_labels import UK
from carr_library.ui.studio_dialog_language import dialog_translator


@pytest.fixture
def operation(tmp_path):
    def create(currency='USD'):
        root = tmp_path / 'original'
        root.mkdir()
        ledger = BudgetLedger(root / 'api-operations.sqlite')
        history = ProviderHistory(root, ledger=ledger)
        profile = ProviderProfile('account', 'Authored synthetic account', 'elevenlabs',
            'https://api.elevenlabs.io/v1', 'eleven_multilingual_v2', ('tts',))
        request = ProviderRequest('tts', 'Authored synthetic text', voice='synthetic-voice')
        approval = JobApproval('reviewed-job', profile.fingerprint, (request.fingerprint(profile),),
            budget_micros=150, max_calls=1, currency=currency, mode='APPROVED_REMOTE')
        op = 'reviewed-operation'
        digest = history.prepare(profile, request, approval, op, 100, tmp_path / 'output.mp3')
        ledger.reserve(op, approval, request.fingerprint(profile), 100)
        ledger.finish(op)
        history.observe(op)
        return SimpleNamespace(root=root, ledger=ledger, history=history, operation=op,
            approval=approval, context_sha256=digest, request_hash=request.fingerprint(profile))
    return create


def current(case):
    with closing(sqlite3.connect(case.ledger.path)) as db:
        row = db.execute('SELECT job,request_hash,estimate_micros,state FROM operation WHERE id=?',
                         (case.operation,)).fetchone()
    assert row is not None
    return row


@pytest.mark.parametrize('currency', ['USD', 'EUR'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_history_names_the_currency_of_the_exact_retained_approval(operation, currency, language):
    case = operation(currency)
    row, = case.history.records()
    assert row['context']['approval']['currency'] == currency
    text = history_details(row, dialog_translator(SimpleNamespace(ui_language=language), UK))
    estimate_line, = [line for line in text.splitlines() if '0.000100' in line]
    assert currency in estimate_line, estimate_line
    if currency != 'USD':
        assert 'USD' not in estimate_line, estimate_line


@pytest.mark.parametrize('field', ['job', 'request_hash', 'estimate_micros', 'approval_digest'])
def test_reconciliation_refuses_current_row_that_disagrees_with_retained_review(operation, field):
    case = operation()
    inode = case.ledger.path.stat().st_ino
    with closing(sqlite3.connect(case.ledger.path)) as db:
        with db:
            if field == 'approval_digest':
                db.execute('UPDATE approval SET digest=? WHERE id=?', ('d' * 64, case.approval.job_id))
            elif field == 'job':
                other = JobApproval('other-job', case.approval.profile_fingerprint,
                    case.approval.request_hashes, budget_micros=150, mode='APPROVED_REMOTE')
                db.execute('INSERT INTO approval(id,digest) VALUES(?,?)', (other.job_id, _digest(asdict(other))))
                db.execute('UPDATE operation SET job=? WHERE id=?', (other.job_id, case.operation))
            elif field == 'request_hash':
                db.execute('UPDATE operation SET request_hash=? WHERE id=?', ('b' * 64, case.operation))
            else:
                db.execute('UPDATE operation SET estimate_micros=? WHERE id=?', (120, case.operation))
    assert case.ledger.path.stat().st_ino == inode
    before = current(case)
    refused = False
    try:
        case.history.reconcile_no_charge(case.operation, confirmed=True,
            expected_context_sha256=case.context_sha256)
    except ProviderError:
        refused = True
    after = current(case)
    assert refused and after == before, f'{field}: refused={refused}, before={before!r}, after={after!r}'


@pytest.mark.parametrize('confirmation', [False, None, 1])
def test_default_no_and_non_boolean_confirmation_do_not_mutate(operation, confirmation):
    case = operation()
    before = current(case)
    with pytest.raises(ProviderError):
        case.history.reconcile_no_charge(case.operation, confirmed=confirmation,
            expected_context_sha256=case.context_sha256)
    assert current(case) == before


def test_exact_original_review_can_reconcile_without_sending(operation):
    case = operation()
    case.history.reconcile_no_charge(case.operation, confirmed=True,
        expected_context_sha256=case.context_sha256)
    assert current(case) == (case.approval.job_id, case.request_hash, 100, 'reconciled_no_charge')
    row, = case.history.records()
    assert row['recorded_state'] == 'reconciled_no_charge'
    assert row['reconciled_at'] and row['receipt'] is None
    assert row['can_reconcile'] is False


def test_changed_review_digest_does_not_mutate(operation):
    case = operation()
    before = current(case)
    with pytest.raises(ProviderError):
        case.history.reconcile_no_charge(case.operation, confirmed=True, expected_context_sha256='e' * 64)
    assert current(case) == before


def test_active_operation_lock_does_not_mutate(operation):
    case = operation()
    before = current(case)
    with case.ledger._operation_guard(case.operation):
        with pytest.raises(ProviderError):
            case.history.reconcile_no_charge(case.operation, confirmed=True,
                expected_context_sha256=case.context_sha256)
    assert current(case) == before


def test_copy_is_inspectable_but_has_no_reconciliation_authority(operation):
    case = operation()
    copied = case.root.parent / 'copied'
    shutil.copytree(case.root, copied)
    history = ProviderHistory(copied)
    row, = history.records()
    assert row['state'] == 'uncertain'
    assert row['original_ledger'] is False and row['can_reconcile'] is False
    with pytest.raises(ProviderError):
        history.reconcile_no_charge(case.operation, confirmed=True,
            expected_context_sha256=case.context_sha256)
    assert current(case)[-1] == 'uncertain'
    with closing(sqlite3.connect(copied / 'api-operations.sqlite')) as db:
        assert db.execute('SELECT state FROM operation').fetchall() == [('uncertain',)]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('replacement', ['library_object', 'same_object_root'])
def test_actual_history_dialog_rechecks_selected_root_after_confirmation(operation, monkeypatch, language, replacement):
    """Use actual handlers/SQLite, with presentation-only widgets (not native proof)."""
    from carr_library.ui import provider_history_dialog as ui
    case = operation()
    other_root = case.root.parent / 'other-library'
    other_root.mkdir()
    frame = SimpleNamespace(library=SimpleNamespace(root=case.root), _closing=False, ui_language=language)
    wx = ModuleType('wx')
    for index, name in enumerate(('VERTICAL', 'HORIZONTAL', 'ALL', 'LEFT', 'EXPAND',
            'TE_MULTILINE', 'TE_READONLY', 'EVT_LISTBOX', 'EVT_BUTTON', 'ID_CLOSE',
            'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'YES')):
        setattr(wx, name, 1 << index)
    dialogs, questions = [], []

    class Widget:
        def __init__(self, parent=None, *args, **kwargs):
            self.parent, self.items, self.selection, self.value = parent, [], -1, ''
            self.enabled, self.destroyed, self.focused = True, False, False
        def SetName(self, value): self.name = value
        def Bind(self, *args, **kwargs): pass
        def Add(self, *args, **kwargs): pass
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): pass
        def SetItems(self, value): self.items = list(value)
        def GetSelection(self): return self.selection
        def SetSelection(self, value): self.selection = value
        def ChangeValue(self, value): self.value = value
        def SetValue(self, value): self.value = value
        def SetFocus(self): self.focused = True
        def Enable(self, value): self.enabled = value
        def Destroy(self): self.destroyed = True
        def ShowModal(self):
            dialogs.append(self)
            assert self.reconcile_button.enabled
            self.reconcile(None)
            return wx.ID_CLOSE

    for name in ('Dialog', 'BoxSizer', 'StaticText', 'ListBox', 'TextCtrl', 'WrapSizer', 'Button'):
        setattr(wx, name, Widget)

    def confirmation(message, title, style, parent):
        assert style & wx.NO_DEFAULT
        questions.append((message, title))
        if replacement == 'library_object':
            frame.library = SimpleNamespace(root=other_root)
        else:
            frame.library.root = other_root
        return wx.YES

    wx.MessageBox = confirmation
    monkeypatch.setitem(__import__('sys').modules, 'wx', wx)
    before = current(case)
    ui.show_provider_history(frame)
    assert len(questions) == 1 and len(dialogs) == 1 and dialogs[0].destroyed
    after = current(case)
    assert after == before, f'{replacement}: stale root reconciled: {before!r} -> {after!r}'
    assert dialogs[0].details.focused
    expected = 'The selected library changed.' if language == 'en' else 'Вибрана бібліотека змінилася.'
    assert expected in dialogs[0].details.value
