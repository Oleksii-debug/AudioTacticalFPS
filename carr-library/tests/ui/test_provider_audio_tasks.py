"""Actual task snapshots, gateway and durable outputs under controlled widgets."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import io
import json
from pathlib import Path
import socket
import sys
from threading import Event
from types import ModuleType, SimpleNamespace
import wave

import pytest

from carr_library.providers import BudgetLedger, ProviderError, ProviderProfile
from carr_library.provider_preferences import (ProfileChoice, ProviderPreferences,
    ProviderPreferenceStore, TaskPolicy)
from carr_library.ui.api_connection_labels import UK
from carr_library.ui.api_connections import ConnectionsController, parse_budget
from carr_library.ui import provider_audio_tasks as ui
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.ui.test_api_connections_locale import settings


def wav_bytes(value=400):
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(value.to_bytes(2, 'little', signed=True) * 1600)
    return stream.getvalue()


class Vault:
    def __init__(self):
        self.values, self.reads = {}, []

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        self.reads.append((reference, binding))
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class Peer:
    def __init__(self, mode):
        self.calls = []
        self.result = (b'{"voice_id":"synthetic-reviewed-voice","requires_verification":true}'
                       if mode == 'voice_cloning' else
                       '{"text":"Синтетичний запис для перевірки."}'.encode())

    def post(self, profile, route, body, headers, **options):
        self.calls.append((profile, route, body, dict(headers), options))
        return self.result


@pytest.fixture
def environment(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail('A controlled UI test tried to use a real network.')
    monkeypatch.setattr(socket, 'getaddrinfo', no_network)
    monkeypatch.setattr(socket, 'create_connection', no_network)

    def setup(mode='transcription', language='en', decisions=(True, True),
              cancel_file=None, answers=None, output_suffix='.json', after_review=None):
        source = tmp_path / 'private-original-recording.wav'
        source.write_bytes(wav_bytes())
        root = tmp_path / 'library'
        root.mkdir(exist_ok=True)
        output = tmp_path / ('accepted-result' + output_suffix)
        vault, peer = Vault(), Peer(mode)
        controller = ConnectionsController(root, vault=vault, transport=peer)
        profile = controller.store.save(ProviderProfile('second-account', 'Selected account',
            'elevenlabs' if mode == 'voice_cloning' else 'openai-compatible',
            'https://api.elevenlabs.io/v1' if mode == 'voice_cloning' else 'https://api.openai.com/v1',
            'instant-voice-cloning' if mode == 'voice_cloning' else 'whisper-1', (mode,)),
            secret='public-synthetic-test-key')
        _, policy = controller.preferences.task(mode, project='owned-workspace',
            override=profile, mode='APPROVED_REMOTE')
        wx = ModuleType('wx')
        for index, name in enumerate(('YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'YES',
                'ID_OK', 'ID_CANCEL', 'FD_OPEN', 'FD_FILE_MUST_EXIST', 'FD_MULTIPLE', 'FD_SAVE')):
            setattr(wx, name, 1 << index)
        questions, files, prompts, jobs, reports, closed = [], [], [], [], [], []
        remaining_decisions = list(decisions)
        remaining_answers = list(answers if answers is not None else
                                 ['Reviewed voice' if mode == 'voice_cloning' else 'uk', '0.000007'])
        class FileDialog:
            def __init__(self, parent, title, **kwargs):
                self.index = len(files)
                self.title, self.options, self.destroyed = title, kwargs, False
                files.append(self)

            def ShowModal(self):
                return wx.ID_CANCEL if self.index == cancel_file else wx.ID_OK

            def GetPaths(self):
                return [str(source)]

            def GetPath(self):
                return str(source if self.index == 0 else output)

            def Destroy(self):
                self.destroyed = True

        def question(*args):
            questions.append(args)
            if len(questions) == 2 and after_review is not None:
                after_review(source)
            assert args[2] & wx.NO_DEFAULT
            return wx.YES if remaining_decisions.pop(0) else wx.ID_CANCEL

        def prompt(*args, **kwargs):
            prompts.append((args, kwargs))
            return remaining_answers.pop(0)

        translate = dialog_translator(SimpleNamespace(ui_language=language), UK)

        def run_job(label, operation, *, done):
            jobs.append(label)
            done(operation())

        wx.FileDialog, wx.MessageBox = FileDialog, question
        monkeypatch.setitem(sys.modules, 'wx', wx)
        parent = SimpleNamespace(EndModal=closed.append)
        frame = SimpleNamespace(cancel_event=Event(), run_job=run_job, report=reports.append,
                                library=SimpleNamespace(root=root))
        return SimpleNamespace(source=source, output=output, root=root, vault=vault, peer=peer,
            profile=profile, controller=controller, parent=parent, frame=frame,
            mode=mode, questions=questions, files=files, prompts=prompts, jobs=jobs, reports=reports,
            closed=closed, wx=wx, translate=translate, prompt=prompt, policy=policy,
            source_library=frame.library)
    return setup


def run(env):
    return ui.run_audio_provider_task(env.frame, env.parent, env.controller, env.profile,
        env.mode, prompt=env.prompt, translate=env.translate, parse_budget=parse_budget,
        task_policy=env.policy, source_library=env.source_library)


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('decline', ['rights', 'transmission'])
def test_each_default_no_prevents_credentials_network_and_ledger(environment, mode, language, decline):
    env = environment(mode, language, decisions=(False,) if decline == 'rights' else (True, False))
    run(env)
    assert not env.vault.reads and not env.peer.calls and not env.jobs and not env.closed
    assert not env.output.exists() and not (env.root / 'api-operations.sqlite').exists()
    assert len(env.questions) == (1 if decline == 'rights' else 2)
    assert len(env.files) == (0 if decline == 'rights' else 2)
    assert all(dialog.destroyed for dialog in env.files)
    if language == 'uk':
        assert env.questions[0][1] == 'Дозвіл на використання вибраних записів'
        if decline == 'transmission':
            assert 'Вибрані незмінні копії аудіо:' in env.questions[1][0]


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_approved_ui_uses_exact_snapshot_and_account_and_saves_real_gateway_result(environment, mode, language):
    before = wav_bytes()
    env = environment(mode, language, after_review=lambda path: path.write_bytes(wav_bytes(600)))
    run(env)
    assert env.source.read_bytes() != before
    assert len(env.peer.calls) == len(env.vault.reads) == len(env.jobs) == len(env.reports) == 1
    profile, route, body, headers, options = env.peer.calls[0]
    assert profile == env.profile
    assert route == ('/voices/add' if mode == 'voice_cloning' else '/audio/transcriptions')
    assert before in body and env.source.read_bytes() not in body
    assert env.source.name.encode() not in body and str(env.source).encode() not in body
    assert b'sample-001.wav' in body
    assert headers['xi-api-key' if mode == 'voice_cloning' else 'Authorization'] == (
        'public-synthetic-test-key' if mode == 'voice_cloning' else 'Bearer public-synthetic-test-key')
    assert env.vault.reads == [(env.profile.credential_ref, env.profile.credential_binding)]
    assert env.output.read_bytes() == env.peer.result
    assert all(dialog.destroyed for dialog in env.files)
    assert env.closed == [env.wx.ID_OK]
    ledger = BudgetLedger(env.root / 'api-operations.sqlite')
    # Inspect the actual durable row after reopening, without manufacturing a receipt.
    import sqlite3
    with closing(sqlite3.connect(ledger.path)) as db:
        row, = db.execute('SELECT state,estimate_micros,output_sha256 FROM operation').fetchall()
    assert row == ('complete', 7, sha256(env.peer.result).hexdigest())
    assert env.source.name in env.questions[1][0]
    assert ('Мережевий режим завдання: APPROVED_REMOTE' if language == 'uk' else
            'Task network mode: APPROVED_REMOTE') in env.questions[1][0]
    if mode == 'voice_cloning':
        assert 'synthetic-reviewed-voice' in env.reports[0]
        assert ('потрібна перевірка' if language == 'uk' else 'verification required') in env.reports[0]
    else:
        assert 'Синтетичний запис для перевірки.' in env.reports[0]
    assert 'public-synthetic-test-key' not in '\n'.join(env.reports)


@pytest.mark.parametrize('cancel_file', [0, 1])
def test_file_dialog_cancel_leaves_no_task_and_destroys_native_dialog(environment, cancel_file):
    env = environment(cancel_file=cancel_file)
    run(env)
    assert all(dialog.destroyed for dialog in env.files)
    assert not env.peer.calls and not env.vault.reads and not env.jobs and not env.closed


def test_name_prompt_cancel_preserves_original_and_performs_no_work(environment):
    env = environment('voice_cloning', answers=[None])
    original = env.source.read_bytes()
    run(env)
    assert env.source.read_bytes() == original
    assert not env.peer.calls and not env.jobs and not env.output.exists()


def test_unknown_cost_or_wrong_result_extension_never_dispatches(environment):
    env = environment(answers=['uk', ''])
    with pytest.raises(ValueError):
        run(env)
    assert not env.peer.calls and not env.vault.reads and not env.jobs


def test_result_extension_is_explicit_before_final_transmission_consent(environment):
    env = environment(output_suffix='.exe')
    with pytest.raises(ValueError, match='new JSON'):
        run(env)
    assert not env.peer.calls and not env.vault.reads and not env.jobs
    assert len(env.questions) == 1 and all(dialog.destroyed for dialog in env.files)


def test_existing_output_refuses_before_charging_and_keeps_old_bytes(environment):
    env = environment()
    env.output.write_bytes(b'preserve existing result')
    with pytest.raises(ProviderError, match='new output file'):
        run(env)
    assert env.output.read_bytes() == b'preserve existing result'
    assert not env.peer.calls and not env.vault.reads


def test_stop_before_dispatch_does_not_read_key_or_send_recording(environment):
    env = environment()
    env.frame.cancel_event.set()
    with pytest.raises(ValueError, match='cancelled'):
        run(env)
    assert not env.peer.calls and not env.vault.reads and not env.output.exists()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
def test_existing_audio_picker_prepares_exact_plan_step_without_sending(environment, language, mode):
    env = environment(mode, language)
    task = ui.prepare_audio_task(env.parent, env.profile, mode, prompt=env.prompt,
        translate=env.translate, parse_budget=parse_budget, task_mode=env.policy.mode, for_plan=True)
    assert task is not None and task.output == env.output
    notice = env.questions[-1][0]
    assert env.translate('Send this exact task now?') not in notice
    assert env.translate('Add this exact task to the plan? No request will be sent until the complete plan is reviewed and approved.') in notice
    assert not env.peer.calls and not env.vault.reads and not env.output.exists()
    assert not (env.root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_empty_transcript_is_truthfully_reported_as_completed_silence(environment, language):
    env = environment(language=language)
    env.peer.result = b'{"text":""}'
    run(env)
    assert len(env.peer.calls) == 1 and env.output.read_bytes() == env.peer.result
    assert ('не розпізнав мовлення' if language == 'uk' else 'without recognizing speech') in env.reports[0]


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['fsync', 'publish', 'after_publish'])
def test_completed_response_failure_keeps_exact_result_and_localized_recovery_identity(
        environment, monkeypatch, mode, language, boundary):
    from carr_library.ui import api_connections
    env = environment(mode, language)
    publish = api_connections.publish_noreplace
    original_fsync = api_connections.os.fsync

    def fail(*args, **kwargs):
        if boundary == 'after_publish':
            publish(*args, **kwargs)
        raise OSError('synthetic disk failure')

    if boundary == 'fsync':
        def result_fsync(fd):
            # Fault the completed output, while preserving the earlier durable
            # task review and ledger. Those writes must precede any paid call.
            identity = api_connections.os.fstat(fd)
            if any(api_connections.os.path.samestat(identity, item.stat())
                   for item in env.output.parent.glob('.provider-result-*')):
                return fail(fd)
            return original_fsync(fd)
        monkeypatch.setattr(api_connections.os, 'fsync', result_fsync)
    else:
        monkeypatch.setattr(api_connections, 'publish_noreplace', fail)
    with pytest.raises(ProviderError) as failure:
        run(env)
    recovery = env.output if boundary == 'after_publish' else next(
        env.output.parent.glob('.provider-result-*'))
    assert recovery.read_bytes() == env.peer.result
    assert str(recovery) in str(failure.value)
    assert len(env.peer.calls) == len(env.vault.reads) == 1
    assert not env.reports  # The worker failed; it never announced a normal save.
    import sqlite3
    with closing(sqlite3.connect(env.root / 'api-operations.sqlite')) as db:
        row, = db.execute('SELECT id,state,output_sha256 FROM operation').fetchall()
    assert row[0] in str(failure.value)
    assert row[1:] == ('complete', sha256(env.peer.result).hexdigest())
    assert ('не повторюйте платний запит' if language == 'uk' else
            'do not repeat the paid request') in str(failure.value)
    if language == 'uk':
        assert 'Постачальник завершив завдання' in str(failure.value)
        assert 'The provider completed' not in str(failure.value)
    assert 'public-synthetic-test-key' not in str(failure.value)
    assert 'synthetic disk failure' not in str(failure.value)


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_uncertain_transmission_has_localized_first_worker_error_and_no_retry(
        environment, monkeypatch, mode, language):
    env = environment(mode, language)
    original = env.peer.post

    def lose_response(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private-transport public-synthetic-test-key')

    monkeypatch.setattr(env.peer, 'post', lose_response)
    with pytest.raises(ProviderError) as failure:
        run(env)
    assert len(env.peer.calls) == len(env.vault.reads) == 1
    assert not env.output.exists() and not env.reports
    import sqlite3
    with closing(sqlite3.connect(env.root / 'api-operations.sqlite')) as db:
        state, = db.execute('SELECT state FROM operation').fetchone()
    assert state == 'uncertain'
    assert ('невизначений стан оплати' if language == 'uk' else
            'uncertain charge status') in str(failure.value)
    assert 'public-synthetic-test-key' not in str(failure.value)
    assert 'private-transport' not in str(failure.value)


def test_audio_capabilities_and_all_fixed_admission_errors_have_ukrainian_labels():
    import ast
    import inspect
    from carr_library import provider_audio
    messages = {'voice_cloning', 'transcription'}
    for node in ast.walk(ast.parse(inspect.getsource(provider_audio))):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'AudioRequestError'):
            messages.update(arg.value for arg in node.args
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str))
    assert len(messages) >= 20
    assert not {message for message in messages if message not in UK or UK[message] == message}


def assert_no_audio_dispatch(env):
    assert not env.vault.reads and not env.peer.calls and not env.output.exists()
    assert not (env.root / 'api-operations.sqlite').exists()
    assert not (env.root / 'api-task-reviews').exists()


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('task_mode', ['APPROVED_REMOTE', 'HYBRID'])
def test_audio_workspace_default_persists_exact_account_and_records_reviewed_mode(
        environment, mode, task_mode):
    env = environment(mode)
    choice = ProfileChoice.of(env.profile)
    preferences = ProviderPreferences(task_mode, (choice,), ((mode, choice),))
    env.controller.preferences.save(preferences, project='owned-workspace')
    before = env.controller.preferences.path.read_bytes()
    reopened = ProviderPreferenceStore(env.root, env.controller.store)
    selected, env.policy = reopened.task(mode, project='owned-workspace')
    assert selected == env.profile and not env.policy.explicit_override
    assert reopened.load('library').preferences == ProviderPreferences()
    assert not env.vault.reads and not env.peer.calls
    run(env)
    assert len(env.peer.calls) == len(env.vault.reads) == 1
    path, = (env.root / 'api-task-reviews').glob('*.json')
    raw = path.read_text()
    record = json.loads(raw)
    with closing(__import__('sqlite3').connect(env.root / 'api-operations.sqlite')) as db:
        operation, job, request_hash, state = db.execute(
            'SELECT id,job,request_hash,state FROM operation').fetchone()
    assert record['project'] == 'owned-workspace'
    assert record['job_id'] == job == path.stem and record['operation_id'] == operation
    assert record['mode'] == record['call_approval_mode'] == task_mode
    assert record['explicit_override'] is False
    assert record['request_hashes'] == [request_hash] and state == 'complete'
    assert record['allowed_profiles'] == [{'id': selected.id, 'fingerprint': selected.fingerprint}]
    assert record['capability'] == mode and record['capability_manifest']['capability'] == mode
    assert record['budget_micros'] == 7 and record['max_calls'] == 1
    assert env.source.name not in raw and 'public-synthetic-test-key' not in raw
    assert selected.credential_ref not in raw
    assert env.controller.preferences.path.read_bytes() == before
    assert ('Task network mode: ' + task_mode) in env.questions[1][0]


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('invalid_policy', [None, 'APPROVED_REMOTE'])
def test_audio_requires_typed_task_policy_before_asking_for_recordings(
        environment, mode, invalid_policy):
    env = environment(mode)
    env.policy = invalid_policy
    with pytest.raises(ProviderError, match='Review the provider task policy'):
        run(env)
    assert not env.questions and not env.files and not env.prompts and not env.closed and not env.jobs
    assert_no_audio_dispatch(env)


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
def test_remote_audio_local_only_policy_refuses_before_permissions_or_file_selection(environment, mode):
    env = environment(mode)
    env.policy = replace(env.policy, mode='LOCAL_ONLY')
    with pytest.raises(ProviderError, match='LOCAL ONLY'):
        run(env)
    assert not env.questions and not env.files and not env.closed and not env.jobs
    assert_no_audio_dispatch(env)


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('change', ['preferences', 'profile', 'remove'])
def test_audio_refuses_stale_policy_before_review_without_using_another_account(
        environment, mode, change):
    env = environment(mode)
    if change == 'preferences':
        env.controller.preferences.save(ProviderPreferences(), project='owned-workspace')
    elif change == 'profile':
        env.controller.store.save(replace(env.profile, name='Changed after selection'))
    else:
        env.controller.store.remove(env.profile.id)
    with pytest.raises(ProviderError, match='changed|removed'):
        run(env)
    assert not env.questions and not env.closed and not env.jobs
    assert_no_audio_dispatch(env)


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('boundary', ['before_review', 'after_review', 'queued_worker'])
@pytest.mark.parametrize('change', ['library', 'preferences'])
def test_audio_rechecks_exact_library_and_policy_after_modal_review_and_in_worker(
        environment, mode, boundary, change):
    def mutate(_=None):
        if change == 'library':
            # Even a new library object at the same path is a new selection.
            env.frame.library = SimpleNamespace(root=env.root)
        else:
            env.controller.preferences.save(ProviderPreferences(), project='owned-workspace')
    env = environment(mode, after_review=mutate if boundary == 'after_review' else None)
    if boundary == 'before_review':
        mutate()
    if boundary == 'queued_worker':
        pending = []
        env.frame.run_job = lambda label, operation, *, done: pending.append(operation)
        run(env)
        operation, = pending
        assert env.closed == [env.wx.ID_OK]
        assert_no_audio_dispatch(env)
        mutate()
        execute = operation
    else:
        execute = lambda: run(env)
    with pytest.raises(ProviderError, match='library changed|preferences changed'):
        execute()
    assert len(env.questions) == (0 if boundary == 'before_review' else 2)
    assert all(dialog.destroyed for dialog in env.files)
    assert not env.reports
    assert_no_audio_dispatch(env)


def test_local_transcription_uses_local_only_without_reading_any_vault_key(environment):
    env = environment('transcription')
    env.profile = env.controller.store.save(ProviderProfile('owned-local-asr', 'Owned local ASR',
        'openai-compatible', 'http://127.0.0.1:8123/v1', 'controlled-asr',
        ('transcription',), local=True))
    _, env.policy = env.controller.preferences.task('transcription',
        project='owned-workspace', override=env.profile)
    run(env)
    assert env.policy.mode == 'LOCAL_ONLY' and not env.vault.reads
    assert len(env.peer.calls) == 1 and env.peer.calls[0][0] == env.profile
    assert 'Authorization' not in env.peer.calls[0][3]
    path, = (env.root / 'api-task-reviews').glob('*.json')
    record = json.loads(path.read_text())
    assert record['mode'] == record['call_approval_mode'] == 'LOCAL_ONLY'
    assert record['explicit_override'] is True


def test_preferences_refuse_unregistered_stt_alias():
    choice = ProfileChoice('existing', 'a' * 64)
    with pytest.raises(ProviderError, match='supported task'):
        ProviderPreferences(defaults=(('stt', choice),))


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
def test_audio_policy_change_at_gateway_cancellation_observation_stops_dispatch(environment, mode):
    env = environment(mode)
    observed = []
    def cancelled():
        if not observed:
            env.controller.preferences.save(ProviderPreferences(), project='owned-workspace')
            observed.append(True)
        return False
    env.frame.cancel_event.is_set = cancelled
    with pytest.raises(ProviderError, match='preferences changed'):
        run(env)
    assert observed and not env.peer.calls and not env.vault.reads and not env.output.exists()
    with closing(__import__('sqlite3').connect(env.root / 'api-operations.sqlite')) as db:
        assert db.execute('SELECT COUNT(*) FROM operation').fetchone() == (0,)


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('default', [False, True])
def test_ordinary_settings_audio_route_forwards_exact_selected_or_default_policy(
        settings, monkeypatch, mode, language, default):
    calls = []
    monkeypatch.setattr(ui, 'run_audio_provider_task',
        lambda *args, **kwargs: calls.append((args, kwargs)))
    profile = ProviderProfile('selected-audio', 'Reviewed audio account',
        'elevenlabs' if mode == 'voice_cloning' else 'openai-compatible',
        'https://api.elevenlabs.io/v1' if mode == 'voice_cloning' else 'https://api.openai.com/v1',
        'instant-voice-cloning' if mode == 'voice_cloning' else 'whisper-1', (mode,))

    def inspect(view):
        if default:
            choice = ProfileChoice.of(profile)
            view.controller.preferences.save(ProviderPreferences(
                'HYBRID', (choice,), ((mode, choice),)))
        label = ('Run a default task' if default else 'Run a reviewed task')
        if language == 'uk':
            label = 'Завдання з типовим підключенням' if default else 'Виконати погоджене завдання'
        view.click(label)
        (args, kwargs), = calls
        assert args == (view.frame, view.dialog, view.controller, profile, mode)
        assert kwargs['source_library'] is view.frame.library
        policy = kwargs['task_policy']
        assert type(policy) is TaskPolicy
        assert policy.project == 'library' and policy.allowed == (ProfileChoice.of(profile),)
        assert policy.mode == ('HYBRID' if default else 'APPROVED_REMOTE')
        assert policy.explicit_override is not default
        policy.check(view.controller.preferences, profile)
        assert not view.transport.calls and not view.questions and not view.frame.jobs
        assert all(row[0] == 'choice' for row in view.forms)
        assert len(view.forms) == (1 if default else 2)
    settings(language, inspect, profile=profile, choices=[0] if default else [0, 1])


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
def test_failed_durable_task_review_refuses_audio_before_send(environment, monkeypatch, mode):
    from carr_library.ui import api_connections
    env = environment(mode)
    def no_review_sync(*args):
        raise OSError('synthetic review persistence failure')
    monkeypatch.setattr(api_connections.os, 'fsync', no_review_sync)
    with pytest.raises(ProviderError):
        run(env)
    assert not env.vault.reads and not env.peer.calls and not env.output.exists()
    assert not list(env.output.parent.glob('.provider-result-*'))
    import sqlite3
    with closing(sqlite3.connect(env.root / 'api-operations.sqlite')) as db:
        assert db.execute('SELECT COUNT(*) FROM operation').fetchone() == (0,)
