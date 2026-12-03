"""Assistant display localization with complete controller and fixed data contracts.

The existing controlled wx fixture runs the complete product function. These
are portable source tests, not native wx, model inference or NVDA evidence.
"""
import json
from string import Formatter
from types import SimpleNamespace

import pytest

from carr_library.assistant import AssistantService, HELP
from carr_library.ui.assistant_dialog_labels import UK, assistant_translator
from carr_library.ui.assistant_schedule import plan_text
from tests.assistant.test_planning_handlers import native_handlers


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_complete_assistant_localizes_controls_without_changing_reviewed_execution(native_handlers, language):
    env = native_handlers
    env.frame.ui_language = language
    tr = assistant_translator(env.frame)
    literal = 'Saved workflow templates {Україна}'
    def scenario(e):
        for key, source in (
                ('scope', '&Library scope'),
                ('instruction', '&Goal — guided English/Ukrainian commands or typed JSON plan'),
                ('review', 'Plan &preview and actual results'),
                ('preview', '&Preview plan'), ('model', 'Propose with local &model'),
                ('run', '&Run / resume'), ('pause', '&Pause'), ('jobs', 'Saved &jobs'),
                ('close', '&Close'), ('schedule', 'Schedule reviewed plan...'),
                ('templates', 'Workflow templates...')):
            assert source in UK and UK[source] != source
            assert e.controls[key].name == tr(source).replace('&', '')
        assert e.controls['scope'].choices[0] == tr('Create a new library / list libraries only')
        assert e.controls['review'].GetValue() == tr(
            'LOCAL ONLY. Nothing executes until you review the plan and choose Run.')
        e.controls['instruction'].ChangeValue('Create library "' + literal + '"')
        e.press('preview')
        assert not e.controls['run'].enabled and not e.app.workspaces()
        e.finish()
        displayed = e.controls['review'].GetValue()
        header = tr('LOCAL ONLY — no remote services or charges.\n\n')
        footer = tr('\n\nChoose Run to authorize these operations inside these directories.')
        assert displayed.startswith(header) and displayed.endswith(footer)
        document = json.loads(displayed[len(header):-len(footer)])
        assert document['schema'] == 'carr-assistant-plan/1'
        assert document['steps'][0]['tool'] == 'library.create'
        assert document['steps'][0]['arguments']['name'] == literal
        assert e.controls['instruction'].GetValue() == 'Create library "' + literal + '"'
        assert not AssistantService(e.app).jobs() and not e.app.workspaces()
        e.press('run')
        assert not e.app.workspaces()
        e.finish()
        assert [row.name for row in e.app.workspaces()] == [literal]
        jobs = AssistantService(e.app).jobs()
        assert len(jobs) == 1 and jobs[0].status == 'complete'
        assert tr('{status}: {completed} of {total} completed steps.\n',
                  status='complete', completed=1, total=1) in e.controls['review'].GetValue()
    env.show(scenario)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_model_consent_uses_localized_owned_text_and_keeps_exact_connection(native_handlers, language):
    env = native_handlers
    env.frame.ui_language = language
    env.approve = False
    tr = assistant_translator(env.frame)
    captured = []
    original = env.wx.MessageDialog
    def confirmation(*args, **kwargs):
        captured.append((args, kwargs))
        return original(*args, **kwargs)
    env.wx.MessageDialog = confirmation
    def scenario(e):
        goal = 'User literal {goal}: не змінювати.'
        e.controls['instruction'].ChangeValue(goal)
        e.press('model')
        assert len(captured) == 1
        args, kwargs = captured[0]
        assert args[1] == tr(
            'Send this goal to {endpoint} using {model}?\n\n'
            'Only the goal and fixed planning instructions are sent. No library or source document is attached. '
            'Returned steps remain unapproved until you preview and run them.',
            endpoint=e.profile.endpoint, model=e.profile.model)
        assert args[1].startswith('Надіслати це завдання до ' if language == 'uk' else 'Send this goal to ')
        assert args[2] == tr('Request a local proposal')
        assert args[3] == e.wx.YES_NO | e.wx.NO_DEFAULT | e.wx.ICON_QUESTION
        assert not kwargs and not e.calls and not e.executor.pending
        assert e.controls['instruction'].GetValue() == goal
        assert not e.controls['run'].enabled
        assert not AssistantService(e.app).jobs() and not e.app.workspaces()
    env.show(scenario)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_preview_cancellation_keeps_authority_closed_in_both_languages(native_handlers, language):
    env = native_handlers
    env.frame.ui_language = language
    tr = assistant_translator(env.frame)
    def scenario(e):
        e.press('preview')
        assert e.controls['pause'].name == tr('Cancel &preview').replace('&', '')
        e.press('pause')
        e.finish()
        assert not e.controls['run'].enabled and not e.calls
        assert tr('Preview cancelled or discarded because the goal, scope or library changed. Preview again.') in e.controls['review'].GetValue()
        assert not AssistantService(e.app).jobs() and not e.app.workspaces()
    env.show(scenario)


def test_every_owned_translation_keeps_the_exact_format_fields():
    formatter = Formatter()
    def fields(value):
        return [(field, spec, conversion) for _, field, spec, conversion in formatter.parse(value)
                if field is not None]
    for original, translated in UK.items():
        assert type(original) is type(translated) is str and translated.strip()
        assert any('А' <= char <= 'я' or char in 'ІіЇїЄєҐґ' for char in translated), original
        assert fields(translated) == fields(original), original


def test_english_fallback_and_unknown_literal_data_remain_exact():
    english = assistant_translator(SimpleNamespace(ui_language='en'))
    ukrainian = assistant_translator(SimpleNamespace(ui_language='uk'))
    for value in UK:
        assert english(value) == value
    for value in ('C:/Books/{scope}/my document.txt', '{"name":"Cancel","path":"C:/tmp"}',
                  'Unrecognized diagnostic with literal {name} and Україна'):
        assert ukrainian(value) == english(value) == value


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_nested_dialogs_inherit_the_owning_frame_language(language):
    frame = SimpleNamespace(ui_language=language)
    parent = SimpleNamespace(GetParent=lambda: frame)
    child = SimpleNamespace(GetParent=lambda: parent)
    tr = assistant_translator(child)
    for key in ('Assistant schedule time', 'Assistant local schedules',
                'Assistant workflow templates', 'Save time only', 'Close review',
                'The assistant or its library changed. Reopen the workflow templates.'):
        assert tr(key) == (UK[key] if language == 'uk' else key)


def test_ukrainian_help_preserves_every_guided_command_and_wire_identifier():
    tr = assistant_translator(SimpleNamespace(ui_language='uk'))
    translated = tr(HELP)
    assert translated != HELP
    examples = '\n'.join(HELP.splitlines()[1:11])
    assert examples in translated
    for token in ('reader.page', 'evidence.search', 'document.convert', 'voice.list',
                  'audio.plan', 'audio.effects', 'player.inspect', 'audio.transcribe',
                  'runtime_manifest', 'runtime_manifest_sha256', 'input_kind="script"'):
        assert token in translated
    assert '17' in translated and 'Видалення, команди оболонки та віддалені інструменти недоступні.' in translated


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_workflow_display_preserves_untranslated_user_name_and_revision(language):
    tr = assistant_translator(SimpleNamespace(ui_language=language))
    literal = 'Cancel {revision} / Власний шаблон'
    rendered = tr('{name}; revision {revision}; {steps} steps',
                  name=literal, revision=7, steps=3)
    assert rendered.startswith(literal + '; ')
    assert ('ревізія 7; кроків: 3' if language == 'uk' else 'revision 7; 3 steps') in rendered
    confirmation = tr('Remove the saved workflow "{name}"? Existing jobs and their outputs remain.',
                      name=literal)
    assert literal in confirmation


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_schedule_display_preserves_utc_hashes_states_and_exact_plan_json(language):
    tr = assistant_translator(SimpleNamespace(ui_language=language))
    document = {'schema': 'carr-assistant-plan/1', 'summary': 'Cancel {text}',
                'steps': [{'tool': 'library.create', 'arguments': {'name': 'Україна'}}]}
    serialized = plan_text(document)
    assert json.loads(serialized) == document
    values = dict(identity='a' * 32, state='pending', job_status='queued',
                  due='2026-12-03T12:00:00+00:00', expires='2026-12-03T12:01:00+00:00',
                  plan_sha256='b' * 64, schedule_sha256='c' * 64)
    header = tr(
        'Job: {identity}\nState: {state}; journal: {job_status}\n'
        'Due UTC: {due}\nExpires UTC: {expires}\n'
        'Plan SHA256: {plan_sha256}\nSchedule SHA256: {schedule_sha256}\n', **values)
    assert header.startswith('Завдання: ' if language == 'uk' else 'Job: ')
    assert ('Час запуску UTC: ' if language == 'uk' else 'Due UTC: ') in header
    assert all(value in header for value in values.values())
    rendered = header + '\n' + serialized
    assert rendered.endswith(serialized) and json.loads(rendered[len(header) + 1:]) == document
