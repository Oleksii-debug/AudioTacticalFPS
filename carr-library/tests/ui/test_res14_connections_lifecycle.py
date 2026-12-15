"""Keep the chosen account and readable feedback throughout API settings.

Reuses the complete dialog harness: persistence, approval, gateway and result
publication remain real. Native keyboard/NVDA is qualified separately.
"""
from dataclasses import replace
import json

import pytest

from carr_library.providers import ProviderProfile
from carr_library.research import export_file
from carr_library.ui import api_connections
from tests.ui.test_api_connections_locale import settings


FIRST = ProviderProfile('first', 'First local account', 'openai-compatible',
                        'http://127.0.0.1:8080/v1', 'first-model', ('llm',), local=True)
SECOND = replace(FIRST, id='second', name='Другий account', model='second-model')
THIRD = replace(FIRST, id='third', name='Third account', model='third-model')


def caption(language, en, uk):
    return en if language == 'en' else uk


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('edit', [False, True])
def test_saved_account_remains_selected_for_the_next_explicit_task(settings, language, edit):
    name = 'Збережений другий account'
    model = 'selected-model'

    def inspect(view):
        if edit:
            view.controller.store.save(SECOND)
            view.dialog.refresh()
            view.dialog.profiles.SetSelection(1)
        view.click(caption(language, 'Edit profile', 'Змінити профіль') if edit else
                   caption(language, 'Add profile', 'Додати профіль'))
        saved = next(p for p in view.controller.store.profiles() if p.name == name)
        if edit:
            assert saved.id == SECOND.id
        else:
            assert saved.id != FIRST.id
        assert view.dialog.selected() == saved
        assert view.dialog.profiles.GetSelection() == 1
        assert view.dialog.status.focused
        assert not view.transport.calls and not view.questions and not view.frame.jobs
        view.click(caption(language, 'Run a reviewed task', 'Виконати погоджене завдання'))
        assert len(view.questions) == 1 and name in view.questions[0][0]
        assert model in view.questions[0][0]
        assert len(view.transport.calls) == 1
        profile, _, body, headers = view.transport.calls[0]
        assert profile == saved and body['model'] == model and not headers
        assert body['messages'][-1]['content'] == 'Only this approved text.'
        assert view.output.read_text(encoding='utf-8') == 'Synthetic derivative'

    settings(language, inspect, profile=FIRST, choices=[0, 0, 0],
             answers=[name, FIRST.endpoint, model, '', 'Only this approved text.', '0'],
             approved=True)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_refresh_preserves_account_identity_after_store_order_changes(settings, language):
    def inspect(view):
        view.controller.store.save(SECOND)
        view.controller.store.save(THIRD)
        view.dialog.refresh()
        view.dialog.profiles.SetSelection(2)
        view.controller.store.remove(FIRST.id)
        view.controller.store.save(FIRST)
        view.dialog.refresh()
        assert view.dialog.selected() == THIRD
        assert view.dialog.profiles.GetSelection() == 1
        assert THIRD.name in view.dialog.status.value
        assert not view.transport.calls and not view.questions
    settings(language, inspect, profile=FIRST)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approved', [False, True])
def test_remove_keeps_nearest_remaining_account_or_leaves_cancelled_selection(
        settings, language, approved):
    def inspect(view):
        view.controller.store.save(SECOND)
        view.controller.store.save(THIRD)
        view.dialog.refresh()
        view.dialog.profiles.SetSelection(1)
        before = view.controller.store.path.read_bytes()
        view.click(caption(language, 'Remove profile and key', 'Видалити профіль і ключ'))
        assert len(view.questions) == 1 and SECOND.name in view.questions[0][0]
        assert view.questions[0][2] & view.wx.NO_DEFAULT
        if approved:
            assert view.controller.store.profiles() == (FIRST, THIRD)
            assert view.dialog.selected() == THIRD
            assert view.dialog.profiles.GetSelection() == 1
            assert view.dialog.status.focused
        else:
            assert view.controller.store.path.read_bytes() == before
            assert view.dialog.selected() == SECOND
        assert not view.transport.calls and not view.frame.jobs
    settings(language, inspect, profile=FIRST, approved=approved)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['add', 'edit', 'remove', 'export'])
def test_failed_settings_actions_focus_readable_status_without_sending_requests(
        settings, monkeypatch, language, action):
    diagnostic = 'Exact failure: {literal} & Ґрунт.'

    def refuse(*args, **kwargs):
        raise RuntimeError(diagnostic)

    def inspect(view):
        before = view.controller.store.path.read_bytes()
        method = 'remove' if action == 'remove' else 'export_profiles' if action == 'export' else 'save'
        monkeypatch.setattr(view.controller.store, method, refuse)
        labels = {
            'add': ('Add profile', 'Додати профіль'),
            'edit': ('Edit profile', 'Змінити профіль'),
            'remove': ('Remove profile and key', 'Видалити профіль і ключ'),
            'export': ('Export profiles', 'Експортувати профілі'),
        }
        view.click(caption(language, *labels[action]))
        assert view.dialog.status.value == diagnostic
        assert getattr(view.dialog.status, 'focused', False)
        assert view.controller.store.path.read_bytes() == before
        assert not view.transport.calls and not view.frame.jobs
        if action == 'export':
            assert not view.output.exists()
    settings(language, inspect, profile=FIRST,
             choices=[0, 0] if action in ('add', 'edit') else [],
             answers=[SECOND.name, FIRST.endpoint, SECOND.model, '']
             if action in ('add', 'edit') else [], approved=True)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_export_success_focuses_confirmation_and_preserves_selection(settings, language):
    def inspect(view):
        view.controller.store.save(SECOND)
        view.dialog.refresh()
        view.dialog.profiles.SetSelection(1)
        view.click(caption(language, 'Export profiles', 'Експортувати профілі'))
        assert view.output.exists()
        assert view.output.read_text(encoding='utf-8') == json.dumps(
            view.controller.store.export_profiles(), ensure_ascii=False, indent=2)
        assert getattr(view.dialog.status, 'focused', False)
        assert view.dialog.selected() == SECOND
        assert not view.transport.calls and not view.questions
    settings(language, inspect, profile=FIRST)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('failure', ['serialization', 'write', 'flush'])
def test_export_prepublication_failure_leaves_no_target_or_stage(
        settings, monkeypatch, language, failure):
    def inspect(view):
        before = set(view.output.parent.iterdir())
        source = view.controller.store.path.read_bytes()
        if failure == 'serialization':
            monkeypatch.setattr(view.controller.store, 'export_profiles', lambda: {'bad': object()})
        elif failure == 'write':
            create = export_file.NamedTemporaryFile
            class InterruptedFile:
                def __init__(self, *args, **kwargs):
                    self.stream = create(*args, **kwargs)
                    self.name = self.stream.name
                def write(self, payload):
                    self.stream.write(payload[:7])
                    self.stream.flush()
                    raise OSError('Synthetic interrupted export write')
                def close(self):
                    self.stream.close()
            monkeypatch.setattr(export_file, 'NamedTemporaryFile', InterruptedFile)
        else:
            def refuse(*args):
                raise OSError('Synthetic export synchronization failure')
            monkeypatch.setattr(export_file.os, 'fsync', refuse)
        view.click(caption(language, 'Export profiles', 'Експортувати профілі'))
        assert not view.output.exists()
        assert set(view.output.parent.iterdir()) == before
        assert view.controller.store.path.read_bytes() == source
        assert getattr(view.dialog.status, 'focused', False)
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, inspect, profile=FIRST)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['existing', 'private'])
def test_export_keeps_existing_files_and_private_library_unchanged(
        settings, monkeypatch, language, boundary):
    def inspect(view):
        if boundary == 'existing':
            target = view.output
            target.write_bytes(b'Existing export; preserve these bytes.\r\n')
            original = target.read_bytes()
        else:
            target = view.controller.root / 'requested-profiles.json'
            original = None
            monkeypatch.setattr(view.wx.FileDialog, 'GetPath', lambda self: str(target))
        source = view.controller.store.path.read_bytes()
        view.click(caption(language, 'Export profiles', 'Експортувати профілі'))
        if original is not None:
            assert target.read_bytes() == original
        else:
            assert not target.exists()
        assert view.controller.store.path.read_bytes() == source
        assert getattr(view.dialog.status, 'focused', False)
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, inspect, profile=FIRST)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_export_success_keeps_the_shared_publisher_cleanup_notice(settings, monkeypatch, language):
    notice = 'The file is saved; cleanup still needs attention.'
    def inspect(view):
        write = export_file.write_export
        def retained_notice(*args, **kwargs):
            receipt = write(*args, **kwargs)
            return replace(receipt, cleanup_warning=notice)
        monkeypatch.setattr(api_connections, 'write_export', retained_notice, raising=False)
        view.click(caption(language, 'Export profiles', 'Експортувати профілі'))
        assert view.output.read_text(encoding='utf-8') == json.dumps(
            view.controller.store.export_profiles(), ensure_ascii=False, indent=2)
        assert view.dialog.status.value.startswith(
            'Profiles exported' if language == 'en' else 'Профілі експортовано')
        assert notice in view.dialog.status.value
        assert getattr(view.dialog.status, 'focused', False)
        assert not view.transport.calls and not view.questions
    settings(language, inspect, profile=FIRST)
