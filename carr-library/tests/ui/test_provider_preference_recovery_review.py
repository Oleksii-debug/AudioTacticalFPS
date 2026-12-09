"""Real restored preferences and recovery handler; native Windows is separate.

Only the widget decisions are controlled here. The canonical backup, restored
record, profile store, current-root admission and final publication are real.
"""
from dataclasses import replace
from hashlib import sha256
import sys
from types import ModuleType, SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.provider_preferences import (
    FILENAME, SCOPE_FILENAME, ProviderPreferences, ProviderPreferenceStore,
)
from carr_library.provider_preference_transfer import review_restored_preferences
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderError, ProviderGateway,
                                    WindowsCredentialVault)
from carr_library.ui.api_connection_labels import UK
from carr_library.ui.provider_preference_recovery import review_restored_choices
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.storage.test_provider_preference_transfer import (
    archived_preferences, offline, saved_choices, restored_choices, reconnect,
)


@pytest.fixture
def context(restored_choices, monkeypatch):
    original, project, local, remote, backup, root = restored_choices
    _, current_local, current_remote = reconnect(root, project, local, remote)
    store = ProviderPreferenceStore(root)
    frame = SimpleNamespace(library=LibraryApp(root), _closing=False, ui_language='en')
    original_library = frame.library
    raw = (root / FILENAME).read_bytes()
    profile_raw = (root / 'api-connections.json').read_bytes()

    def prohibited(*args, **kwargs):
        pytest.fail('A preference review attempted credential, request or budget authority.')

    monkeypatch.setattr(BudgetLedger, 'reserve', prohibited)
    monkeypatch.setattr(ProviderGateway, 'perform', prohibited)
    for method in ('get', 'put', 'delete'):
        monkeypatch.setattr(WindowsCredentialVault, method, prohibited)
    return SimpleNamespace(original=original, project=project, backup=backup, root=root,
        store=store, frame=frame, source_library=original_library, raw=raw,
        profile_raw=profile_raw, current_local=current_local, current_remote=current_remote)


class NativeDecisions:
    """The real handler receives selected values from controlled wx widgets."""
    def __init__(self, value, monkeypatch, *, language='en', halt=None, at_question=None):
        self.value, self.halt, self.at_question = value, halt, at_question
        self.questions, self.choices, self.pickers = [], [], []
        value.frame.ui_language = language
        self.tr = dialog_translator(value.frame, UK)
        self.review = review_restored_preferences(value.root)
        assert len(self.review.projects) == 2
        assert all(len(settings.defaults) == 1 for _, settings in self.review.projects)
        wx = self.wx = ModuleType('wx')
        wx.YES, wx.NO, wx.ID_OK, wx.ID_CANCEL = 2, 8, 5100, 5101
        wx.YES_NO, wx.NO_DEFAULT, wx.ICON_QUESTION = 10, 128, 2048

        def question(message, title, flags, parent):
            number = len(self.questions)
            self.questions.append((message, title, flags, parent))
            if self.at_question is not None:
                self.at_question(number)
            declined = (self.halt == 'initial-no' and number == 0
                        or self.halt == 'final-no' and number == 1)
            return wx.NO if declined else wx.YES

        driver = self

        class Picker:
            def __init__(self, parent, message, title, rows):
                self.parent, self.message, self.title, self.rows = parent, message, title, rows
                self.name, self.initial, self.destroyed = None, None, False
                self.number = len(driver.pickers)
                driver.pickers.append(self)

            def SetName(self, value):
                self.name = value

            def SetSelections(self, values):
                self.initial = tuple(values)

            def ShowModal(self):
                return (wx.ID_CANCEL if driver.halt == 'allowed-cancel' and self.number == 0
                        else wx.ID_OK)

            def GetSelections(self):
                # All selected records are real currently reconnected profiles.
                return tuple(range(len(self.rows)))

            def Destroy(self):
                self.destroyed = True

        wx.MessageBox, wx.MultiChoiceDialog = question, Picker
        monkeypatch.setitem(sys.modules, 'wx', wx)

    def choose(self, title, rows, selected=None):
        number = len(self.choices)
        self.choices.append((title, tuple(rows), selected))
        project, _ = self.review.projects[number // 2]
        if number % 2 == 0:
            if (self.halt == 'first-mode-cancel' and number == 0
                    or self.halt == 'second-mode-cancel' and number == 2):
                return None
            return 0 if project == 'library' else 2
        if self.halt == 'default-cancel' and number == 1:
            return None
        if self.halt == 'default-keep' and number == 1:
            return 0
        if self.halt == 'clear-defaults':
            return 1
        assert len(rows) == 3  # Keep, clear, one current capability-compatible account.
        return 2

    def run(self):
        return review_restored_choices(self.value.frame, self.value.frame,
            self.value.store, source_library=self.value.source_library,
            choose=self.choose, translate=self.tr)


def assert_inert(value, *, expected=None, profiles_unchanged=True):
    assert (value.root / FILENAME).read_bytes() == (value.raw if expected is None else expected)
    assert (value.original.root / FILENAME).read_bytes() == value.raw
    assert archived_preferences(value.backup).read_bytes() == value.raw
    if profiles_unchanged:
        assert (value.root / 'api-connections.json').read_bytes() == value.profile_raw
    assert not (value.root / 'api-task-reviews').exists()
    assert not (value.root / 'api-operations.sqlite').exists()
    assert not (value.root / SCOPE_FILENAME).exists()
    assert not list(value.backup.rglob(SCOPE_FILENAME))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_recovery_requires_two_default_no_reviews_and_current_accounts(context, monkeypatch, language):
    driver = NativeDecisions(context, monkeypatch, language=language)
    result = driver.run()
    assert result.path == context.root / FILENAME
    assert result.sha256 == sha256(result.path.read_bytes()).hexdigest()
    assert len(driver.questions) == 2 and len(driver.choices) == 4
    assert all(flags & driver.wx.NO_DEFAULT for _, _, flags, _ in driver.questions)
    assert driver.questions[0][1] == driver.tr('Review restored connection choices')
    assert driver.questions[1][1] == driver.tr('Apply reviewed connection choices')
    assert str(context.original.root) in driver.questions[0][0]
    assert all(picker.initial == () and picker.destroyed for picker in driver.pickers)
    assert all(picker.name == driver.tr('Allowed accounts') for picker in driver.pickers)
    assert all(selected == 0 for _, _, selected in driver.choices[::2])
    reopened = ProviderPreferenceStore(context.root)
    local, local_policy = reopened.task('translation')
    remote, remote_policy = reopened.task('llm', project=context.project)
    assert local == context.current_local and local_policy.mode == 'LOCAL_ONLY'
    assert remote == context.current_remote and remote_policy.mode == 'HYBRID'
    assert context.current_local.name in driver.questions[1][0]
    assert context.current_remote.name in driver.questions[1][0]
    assert (context.root / 'api-connections.json').read_bytes() == context.profile_raw
    assert (context.original.root / FILENAME).read_bytes() == context.raw
    assert archived_preferences(context.backup).read_bytes() == context.raw
    assert (context.root / SCOPE_FILENAME).read_bytes() != (context.original.root / SCOPE_FILENAME).read_bytes()
    assert not list(context.backup.rglob(SCOPE_FILENAME))
    assert not (context.root / 'api-task-reviews').exists()
    assert not (context.root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('halt', ['initial-no', 'first-mode-cancel', 'allowed-cancel',
    'default-cancel', 'default-keep', 'second-mode-cancel', 'final-no'])
def test_each_cancel_keeps_all_restored_scopes_exact(context, monkeypatch, halt):
    driver = NativeDecisions(context, monkeypatch, halt=halt)
    assert driver.run() is None
    assert_inert(context)
    assert all(picker.destroyed for picker in driver.pickers)
    restored = context.store.load()
    assert restored.restored_inactive and restored.preferences == ProviderPreferences()
    assert restored.library_scope is None and restored.token == sha256(context.raw).hexdigest()
    with pytest.raises(ProviderError, match='No default account'):
        context.store.task('translation')


@pytest.mark.parametrize('when', [0, 1])
@pytest.mark.parametrize('change', ['closing', 'library', 'root'])
def test_nested_review_refuses_changed_owner_before_any_publication(context, monkeypatch, when, change):
    def mutate(number):
        if number != when:
            return
        if change == 'closing':
            context.frame._closing = True
        elif change == 'library':
            context.frame.library = LibraryApp(context.root)
        else:
            context.frame.library.root = context.root.with_name('different-root')
    driver = NativeDecisions(context, monkeypatch, at_question=mutate)
    with pytest.raises(ProviderError, match='selected library changed'):
        driver.run()
    assert_inert(context)


def test_changed_current_account_after_visible_review_refuses_without_rebinding(context, monkeypatch):
    def mutate(number):
        if number == 1:
            ProfileStore(context.root / 'api-connections.json').save(
                replace(context.current_remote, model='changed-after-review'))
    driver = NativeDecisions(context, monkeypatch, at_question=mutate)
    with pytest.raises(ProviderError, match='changed or was removed'):
        driver.run()
    assert_inert(context, profiles_unchanged=False)
    current = ProfileStore(context.root / 'api-connections.json').profiles()
    assert next(row for row in current if row.id == context.current_remote.id).model == 'changed-after-review'


def test_changed_retained_bytes_after_visible_review_are_not_overwritten(context, monkeypatch):
    changed = context.raw + b'\n'
    def mutate(number):
        if number == 1:
            (context.root / FILENAME).write_bytes(changed)
    driver = NativeDecisions(context, monkeypatch, at_question=mutate)
    with pytest.raises(ProviderError, match='changed; review them again'):
        driver.run()
    assert_inert(context, expected=changed)


def test_explicit_clearing_does_not_invent_new_defaults_or_activate_a_provider(context, monkeypatch):
    driver = NativeDecisions(context, monkeypatch, halt='clear-defaults')
    result = driver.run()
    assert result.path == context.root / FILENAME
    current = ProviderPreferenceStore(context.root)
    for project, _ in driver.review.projects:
        assert current.load(project).preferences.defaults == ()
    with pytest.raises(ProviderError, match='No default account'):
        current.task('translation')
    assert not (context.root / 'api-task-reviews').exists()
    assert not (context.root / 'api-operations.sqlite').exists()
