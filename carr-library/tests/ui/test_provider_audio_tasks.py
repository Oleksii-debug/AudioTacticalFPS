"""Actual task snapshots, gateway and durable outputs under controlled widgets."""
from contextlib import closing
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
from carr_library.ui.api_connection_labels import UK
from carr_library.ui.api_connections import ConnectionsController, parse_budget
from carr_library.ui import provider_audio_tasks as ui
from carr_library.ui.studio_dialog_language import dialog_translator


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
        frame = SimpleNamespace(cancel_event=Event(), run_job=run_job, report=reports.append)
        return SimpleNamespace(source=source, output=output, root=root, vault=vault, peer=peer,
            profile=profile, controller=controller, parent=parent, frame=frame,
            mode=mode, questions=questions, files=files, prompts=prompts, jobs=jobs, reports=reports,
            closed=closed, wx=wx, translate=translate, prompt=prompt)
    return setup


def run(env):
    return ui.run_audio_provider_task(env.frame, env.parent, env.controller, env.profile,
        env.mode, prompt=env.prompt, translate=env.translate, parse_budget=parse_budget,
        task_policy=env.controller.preferences.task(env.mode, override=env.profile,
                                                     mode='APPROVED_REMOTE')[1])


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

    def fail(*args, **kwargs):
        if boundary == 'after_publish':
            publish(*args, **kwargs)
        raise OSError('synthetic disk failure')

    if boundary == 'fsync':
        original_fsync = api_connections.os.fsync
        def fail_only_completed_result(descriptor):
            info = api_connections.os.fstat(descriptor)
            if env.peer.calls and any(api_connections.os.path.samestat(info, path.stat())
                    for path in env.output.parent.glob('.provider-result-*')):
                fail(descriptor)
            return original_fsync(descriptor)
        monkeypatch.setattr(api_connections.os, 'fsync', fail_only_completed_result)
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


@pytest.mark.parametrize('mode', ['voice_cloning', 'transcription'])
def test_audio_permission_cannot_replace_missing_task_policy(environment, mode):
    env = environment(mode)
    with pytest.raises(ProviderError, match='task policy'):
        ui.run_audio_provider_task(env.frame, env.parent, env.controller, env.profile,
            env.mode, prompt=env.prompt, translate=env.translate, parse_budget=parse_budget)
    assert not env.vault.reads and not env.peer.calls and not env.closed
    assert not env.output.exists() and not (env.root / 'api-operations.sqlite').exists()
