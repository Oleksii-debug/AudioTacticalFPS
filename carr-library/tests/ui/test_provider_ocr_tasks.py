"""Real image snapshots, policy, gateway and files under controlled UI widgets."""
from base64 import b64decode
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import socket
import sqlite3
import sys
from threading import Event
from types import ModuleType, SimpleNamespace

from PIL import Image
import pytest

from carr_library.provider_preferences import ProfileChoice, ProviderPreferences, TaskPolicy
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile
from carr_library.ui.api_connection_labels import UK
from carr_library.ui.api_connections import ConnectionsController, parse_budget
from carr_library.ui import provider_ocr_tasks as ui
from carr_library.ui.studio_dialog_language import accessible_caption, dialog_translator
from tests.ui.test_provider_audio_tasks import Vault
from tests.ui.test_api_connections_locale import settings


TEXT = 'Synthetic visible text.\nУкраїнський оригінал & literal <data>.'


def image_bytes(color='white'):
    stream = BytesIO()
    with Image.new('RGB', (8, 5), color) as image:
        image.save(stream, format='PNG')
    return stream.getvalue()


class Peer:
    def __init__(self):
        self.calls = []
        self.result = json.dumps({'choices': [{'finish_reason': 'stop',
            'message': {'role': 'assistant', 'content': TEXT}}]}, ensure_ascii=False).encode()
        self.failure = None

    def post(self, profile, route, body, headers, **options):
        self.calls.append((profile, route, body, dict(headers), options))
        if self.failure:
            raise self.failure
        return self.result


@pytest.fixture
def environment(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail('A controlled UI test tried to use a real network.')
    monkeypatch.setattr(socket, 'getaddrinfo', no_network)
    monkeypatch.setattr(socket, 'create_connection', no_network)

    def setup(language='en', decisions=(True, True), local=False, task_mode=None,
              cancel_file=None, answers=None, output_suffix='.txt', after_review=None):
        source = tmp_path / 'private-original-image.png'
        source.write_bytes(image_bytes())
        root = tmp_path / 'library'
        root.mkdir(exist_ok=True)
        output = tmp_path / ('accepted-image-text' + output_suffix)
        vault, peer = Vault(), Peer()
        controller = ConnectionsController(root, vault=vault, transport=peer)
        profile = controller.store.save(ProviderProfile('selected-image-account', 'Selected image account',
            'openai-compatible', 'http://127.0.0.1:8123/v1' if local else 'https://example.com/v1',
            'selected-vision-model', ('ocr',), local=local),
            **({} if local else {'secret': 'public-synthetic-test-key'}))
        _, policy = controller.preferences.task('ocr', project='owned-workspace', override=profile,
            mode=task_mode or ('LOCAL_ONLY' if local else 'APPROVED_REMOTE'))
        wx = ModuleType('wx')
        for index, name in enumerate(('YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'YES',
                'ID_OK', 'ID_CANCEL', 'FD_OPEN', 'FD_FILE_MUST_EXIST', 'FD_SAVE')):
            setattr(wx, name, 1 << index)
        questions, files, prompts, jobs, reports, closed = [], [], [], [], [], []
        decisions_left = list(decisions)
        answers_left = list(answers if answers is not None else ['auto', '0' if local else '0.000007'])

        class FileDialog:
            def __init__(self, parent, title, **kwargs):
                self.index = len(files)
                self.title, self.options, self.destroyed = title, kwargs, False
                files.append(self)

            def ShowModal(self):
                return wx.ID_CANCEL if self.index == cancel_file else wx.ID_OK

            def GetPath(self):
                return str(source if self.index == 0 else output)

            def Destroy(self):
                self.destroyed = True

        def question(*args):
            questions.append(args)
            assert args[2] & wx.NO_DEFAULT
            if len(questions) == 2 and after_review is not None:
                after_review(source)
            return wx.YES if decisions_left.pop(0) else wx.ID_CANCEL

        def prompt(*args, **kwargs):
            prompts.append((args, kwargs))
            return answers_left.pop(0)

        def run_job(label, operation, *, done):
            jobs.append(label)
            done(operation())

        wx.FileDialog, wx.MessageBox = FileDialog, question
        monkeypatch.setitem(sys.modules, 'wx', wx)
        frame = SimpleNamespace(cancel_event=Event(), run_job=run_job, report=reports.append,
                                library=SimpleNamespace(root=root))
        return SimpleNamespace(source=source, output=output, root=root, vault=vault, peer=peer,
            profile=profile, controller=controller, parent=SimpleNamespace(EndModal=closed.append),
            frame=frame, source_library=frame.library, policy=policy, wx=wx, questions=questions,
            files=files, prompts=prompts, jobs=jobs, reports=reports, closed=closed,
            translate=dialog_translator(SimpleNamespace(ui_language=language), UK), prompt=prompt)
    return setup


def run(env):
    return ui.run_ocr_provider_task(env.frame, env.parent, env.controller, env.profile, 'ocr',
        prompt=env.prompt, translate=env.translate, parse_budget=parse_budget,
        task_policy=env.policy, source_library=env.source_library)


def no_dispatch(env):
    assert not env.vault.reads and not env.peer.calls and not env.output.exists()
    assert not (env.root / 'api-operations.sqlite').exists()
    assert not (env.root / 'api-task-reviews').exists()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approve_step', [False, True])
def test_existing_image_picker_can_prepare_a_plan_step_without_authorizing_dispatch(environment, language, approve_step):
    env = environment(language=language, decisions=(True, approve_step))
    task = ui.prepare_ocr_task(env.parent, env.profile, 'ocr', prompt=env.prompt,
        translate=env.translate, parse_budget=parse_budget, task_mode=env.policy.mode, for_plan=True)
    assert (task is not None) is approve_step
    notice = env.questions[-1][0]
    assert env.translate('Send this exact task now?') not in notice
    assert env.translate('Add this exact task to the plan? No request will be sent until the complete plan is reviewed and approved.') in notice
    if task is not None:
        assert task.request.data == env.source.read_bytes()
        assert task.output == env.output
    no_dispatch(env)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('decline', ['rights', 'transmission'])
def test_each_default_no_keeps_credentials_data_and_ledger_local(environment, language, decline):
    env = environment(language, decisions=(False,) if decline == 'rights' else (True, False))
    original = env.source.read_bytes()
    run(env)
    no_dispatch(env)
    assert env.source.read_bytes() == original and not env.jobs and not env.closed
    assert len(env.questions) == (1 if decline == 'rights' else 2)
    assert all(dialog.destroyed for dialog in env.files)
    if language == 'uk':
        assert env.questions[0][1] == 'Дозвіл на використання вибраного зображення'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('local,mode', [(False, 'APPROVED_REMOTE'), (False, 'HYBRID'), (True, 'LOCAL_ONLY')])
def test_approved_ui_binds_exact_image_profile_policy_and_real_plain_text_output(
        environment, language, local, mode):
    original = image_bytes()
    env = environment(language, local=local, task_mode=mode,
                      after_review=lambda path: path.write_bytes(image_bytes('black')))
    run(env)
    assert len(env.peer.calls) == len(env.jobs) == len(env.reports) == 1
    profile, route, body, headers, _ = env.peer.calls[0]
    assert profile == env.profile and route == '/chat/completions'
    encoded_image = json.loads(body)['messages'][0]['content'][1]['image_url']['url'].split(',', 1)[1]
    assert b64decode(encoded_image, validate=True) == original != env.source.read_bytes()
    assert env.source.name.encode() not in body and str(env.source).encode() not in body
    assert env.output.read_bytes() == TEXT.encode('utf-8')
    assert len(env.vault.reads) == (0 if local else 1)
    assert ('Authorization' not in headers) if local else headers['Authorization'] == 'Bearer public-synthetic-test-key'
    with closing(sqlite3.connect(env.root / 'api-operations.sqlite')) as db:
        row, = db.execute('SELECT id,job,request_hash,state,estimate_micros,output_sha256 FROM operation').fetchall()
    assert row[3:] == ('complete', 0 if local else 7, sha256(env.peer.result).hexdigest())
    review, = (env.root / 'api-task-reviews').glob('*.json')
    record = json.loads(review.read_text())
    assert record['operation_id'] == row[0] and record['job_id'] == row[1]
    assert record['request_hashes'] == [row[2]] and record['mode'] == record['call_approval_mode'] == mode
    assert record['capability'] == record['capability_manifest']['capability'] == 'ocr'
    assert record['allowed_profiles'] == [{'id': profile.id, 'fingerprint': profile.fingerprint}]
    assert env.source.name not in review.read_text() and 'public-synthetic-test-key' not in review.read_text()
    notice = env.questions[1][0]
    for disclosed in (profile.name, profile.endpoint, profile.model, env.source.name,
                      str(len(original)), sha256(original).hexdigest(), mode, 'auto', str(env.output)):
        assert disclosed in notice
    assert env.source.name not in '\n'.join(env.reports) and 'public-synthetic-test-key' not in '\n'.join(env.reports)
    assert ('неперевіреного' if language == 'uk' else 'Unverified') in env.reports[0]
    assert env.closed == [env.wx.ID_OK] and all(dialog.destroyed for dialog in env.files)


@pytest.mark.parametrize('cancel_file', [0, 1])
def test_file_picker_cancel_closes_owned_dialog_without_dispatch(environment, cancel_file):
    env = environment(cancel_file=cancel_file)
    run(env)
    no_dispatch(env)
    assert not env.jobs and not env.closed and all(dialog.destroyed for dialog in env.files)


@pytest.mark.parametrize('answers', [[None], ['auto', None]])
def test_detail_or_cost_cancel_never_authorizes_a_request(environment, answers):
    env = environment(answers=answers)
    run(env)
    no_dispatch(env)


@pytest.mark.parametrize('change', ['bad-detail', 'unknown-cost', 'wrong-suffix', 'bad-image'])
def test_invalid_local_input_refuses_before_cost_or_network_authority(environment, change):
    env = environment(answers=['invalid', '0'] if change == 'bad-detail' else
                      ['auto', ''] if change == 'unknown-cost' else None,
                      output_suffix='.json' if change == 'wrong-suffix' else '.txt')
    if change == 'bad-image':
        env.source.write_bytes(b'Not an image')
    with pytest.raises(ValueError):
        run(env)
    no_dispatch(env)
    assert len(env.questions) == 1 and not env.closed


@pytest.mark.parametrize('change', ['library', 'preferences', 'profile'])
@pytest.mark.parametrize('boundary', ['before-review', 'after-review', 'worker'])
def test_policy_and_original_library_are_rechecked_across_every_modal_boundary(environment, change, boundary):
    def mutate(_=None):
        if change == 'library':
            env.frame.library = SimpleNamespace(root=env.root)
        elif change == 'preferences':
            env.controller.preferences.save(ProviderPreferences(), project='owned-workspace')
        else:
            env.controller.store.save(replace(env.profile, model='changed-after-review', credential_ref=None))
    env = environment(after_review=mutate if boundary == 'after-review' else None)
    if boundary == 'before-review':
        mutate()
    if boundary == 'worker':
        pending = []
        env.frame.run_job = lambda label, operation, *, done: pending.append(operation)
        run(env)
        operation, = pending
        mutate()
    else:
        operation = lambda: run(env)
    with pytest.raises(ProviderError):
        operation()
    no_dispatch(env)


@pytest.mark.parametrize('policy', [None, 'APPROVED_REMOTE', 'LOCAL_ONLY'])
def test_missing_or_remote_local_only_policy_refuses_before_file_access(environment, policy):
    env = environment()
    env.policy = replace(env.policy, mode=policy) if policy == 'LOCAL_ONLY' else policy
    with pytest.raises(ProviderError):
        run(env)
    no_dispatch(env)
    assert not env.questions and not env.files


def test_uncertain_result_is_durable_and_does_not_repeat_after_reopen(environment):
    from carr_library.provider_ocr import OcrRequest
    env = environment()
    env.peer.failure = TimeoutError('synthetic interrupted result')
    with pytest.raises(ProviderError):
        run(env)
    assert len(env.peer.calls) == 1 and not env.output.exists()
    with closing(sqlite3.connect(env.root / 'api-operations.sqlite')) as db:
        identity, job, request_hash, state = db.execute('SELECT id,job,request_hash,state FROM operation').fetchone()
    assert state == 'uncertain'
    approval = JobApproval(job, env.profile.fingerprint, (request_hash,), budget_micros=7,
                           mode='APPROVED_REMOTE')
    with pytest.raises(ProviderError):
        ProviderGateway(BudgetLedger(env.root / 'api-operations.sqlite'),
            vault=env.vault, transport=env.peer).perform(env.profile, OcrRequest.from_path(env.source),
            approval=approval, operation_id=identity, estimated_micros=7)
    assert len(env.peer.calls) == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_post_completion_save_failure_retains_the_exact_text_and_operation(environment, monkeypatch, language):
    from carr_library.ui import api_connections
    env = environment(language)
    def fail(*args, **kwargs):
        raise OSError('synthetic destination publication failure')
    monkeypatch.setattr(api_connections, 'publish_noreplace', fail)
    with pytest.raises(ProviderError) as failure:
        run(env)
    saved, = env.output.parent.glob('.provider-result-*')
    assert saved.read_bytes() == TEXT.encode('utf-8') and not env.output.exists()
    with closing(sqlite3.connect(env.root / 'api-operations.sqlite')) as db:
        identity, state = db.execute('SELECT id,state FROM operation').fetchone()
    assert state == 'complete' and identity in str(failure.value) and str(saved) in str(failure.value)
    assert len(env.peer.calls) == 1 and 'public-synthetic-test-key' not in str(failure.value)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_empty_completed_text_is_saved_as_an_explicit_empty_derivative(environment, language):
    env = environment(language)
    env.peer.result = json.dumps({'choices': [{'finish_reason': 'stop',
        'message': {'role': 'assistant', 'content': ''}}]}).encode()
    run(env)
    assert env.output.read_bytes() == b'' and len(env.peer.calls) == 1
    assert ('не розпізнавши видимого тексту' if language == 'uk' else 'without recognizing visible text') in env.reports[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('default', [False, True])
def test_ordinary_settings_forwards_the_exact_selected_or_default_ocr_policy(settings, monkeypatch, language, default):
    calls = []
    monkeypatch.setattr(ui, 'run_ocr_provider_task', lambda *args, **kwargs: calls.append((args, kwargs)))
    profile = ProviderProfile('vision', 'Selected vision', 'openai-compatible',
        'https://example.com/v1', 'selected-vision-model', ('ocr',))
    def inspect(view):
        if default:
            choice = ProfileChoice.of(profile)
            view.controller.preferences.save(ProviderPreferences('HYBRID', (choice,), (('ocr', choice),)))
        label = 'Run a &default task' if default else 'Run a re&viewed task'
        view.click(accessible_caption(UK[label] if language == 'uk' else label))
        (args, kwargs), = calls
        assert args == (view.frame, view.dialog, view.controller, profile, 'ocr')
        assert kwargs['source_library'] is view.frame.library
        policy = kwargs['task_policy']
        assert type(policy) is TaskPolicy and policy.allowed == (ProfileChoice.of(profile),)
        assert policy.mode == ('HYBRID' if default else 'APPROVED_REMOTE')
        policy.check(view.controller.preferences, profile)
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, inspect, profile=profile, choices=[0] if default else [0, 1])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('previous_capability', [None, 'llm', 'transcription', 'ocr'])
def test_ordinary_profile_form_adds_or_edits_only_a_dedicated_image_profile(
        settings, language, previous_capability):
    previous = None if previous_capability is None else ProviderProfile('vision', 'Existing account',
        'openai-compatible', 'http://127.0.0.1:8123/v1', 'old-model', (previous_capability,), local=True)
    def inspect(view):
        label = '&Edit profile' if previous else '&Add profile'
        view.click(accessible_caption(UK[label] if language == 'uk' else label))
        saved, = view.controller.store.profiles()
        assert saved.capabilities == ('ocr',) and saved.local and saved.credential_ref is None
        assert saved.provider == 'openai-compatible' and saved.model == 'reviewed-vision-model'
        assert saved.endpoint == 'http://127.0.0.1:8129/v1' and saved.name == 'Reviewed vision'
        if previous is not None:
            assert saved.id == previous.id
        choices = next(row for row in view.forms if row[0] == 'choice')[3]
        caption = 'OpenAI-compatible image text extraction (reviewed PNG/JPEG upload)'
        assert choices[9] == (UK[caption] if language == 'uk' else caption)
        text_forms = [row for row in view.forms if row[0] == 'text']
        assert text_forms[1][3] == ('http://127.0.0.1:8123/v1'
                                  if previous_capability == 'ocr' else 'https://api.openai.com/v1')
        assert text_forms[2][3] == ('old-model' if previous_capability == 'ocr' else '')
        assert not view.transport.calls and not view.questions and not view.frame.jobs
    settings(language, inspect, profile=previous, choices=[9, 0],
        answers=['Reviewed vision', 'http://127.0.0.1:8129/v1', 'reviewed-vision-model', ''])
