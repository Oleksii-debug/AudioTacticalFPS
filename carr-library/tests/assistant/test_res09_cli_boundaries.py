"""CLI input identity, cancellation and committed-receipt regressions."""
from contextlib import contextmanager
import json
from pathlib import Path
import signal
from types import SimpleNamespace

import pytest

from carr_library import translation_cli as cli
from carr_library.audio.jobs import RenderCancelled


def stop():
    handler = signal.getsignal(signal.SIGINT)
    assert callable(handler)
    handler(signal.SIGINT, None)


@pytest.mark.parametrize('name', ['source.md', 'Вибір.json'])
def test_read_rejects_same_size_replacement_between_admission_and_open(tmp_path, monkeypatch, name):
    source = tmp_path / name
    source.write_bytes(b'old!')
    original = cli.verified_reader

    @contextmanager
    def replaced(path, **kwargs):
        replacement = tmp_path / 'replacement.tmp'
        replacement.write_bytes(b'new!')
        replacement.replace(path)
        with original(path, **kwargs) as stream:
            yield stream

    monkeypatch.setattr(cli, 'verified_reader', replaced)
    with pytest.raises(RuntimeError, match='changed'):
        cli._read(source, 64)
    assert source.read_bytes() == b'new!'


def test_read_pre_cancel_does_not_inspect_path(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, 'local_path', lambda *args: pytest.fail('cancelled path was inspected'))
    with pytest.raises(RenderCancelled):
        cli._read(tmp_path / 'absent', 64, cancelled=lambda: True)


def test_read_cancel_after_verified_io(tmp_path, monkeypatch):
    source = tmp_path / 'текст.txt'
    source.write_text('Ім’я, 42 &amp;', encoding='utf-8')
    original = cli.verified_reader
    state = []

    @contextmanager
    def read(path, **kwargs):
        with original(path, **kwargs) as stream:
            yield stream
        state.append(True)

    monkeypatch.setattr(cli, 'verified_reader', read)
    with pytest.raises(RenderCancelled):
        cli._read(source, 128, cancelled=lambda: bool(state))


@pytest.mark.parametrize('raw, maximum, valid', [(b'1234', 4, True), (b'', 4, False), (b'12345', 4, False)])
def test_bounded_input_compatibility(tmp_path, raw, maximum, valid):
    source = tmp_path / 'дані.txt'
    source.write_bytes(raw)
    if valid:
        assert cli._read(source, maximum) == raw
    else:
        with pytest.raises(ValueError, match='bounded'):
            cli._read(source, maximum)


def test_document_passes_exact_cancellation_to_text_capture(tmp_path, monkeypatch):
    source = tmp_path / 'сценарій.md'
    source.write_bytes('# Назва\n\n42 &amp;'.encode('utf-8'))
    state = []
    cancelled = lambda: bool(state)

    def capture(value, *, title, markdown, cancelled=lambda: False):
        assert value == '# Назва\n\n42 &amp;'
        assert title == 'Назва' and markdown
        state.append(True)
        assert cancelled()
        raise InterruptedError('capture stopped')

    monkeypatch.setattr(cli, 'capture_text', capture)
    args = SimpleNamespace(input=source, title='Назва', markdown=True)
    with pytest.raises(InterruptedError, match='capture stopped'):
        cli._document(args, None, cancelled=cancelled)


def test_document_late_cancel_never_returns_captured_document(tmp_path, monkeypatch):
    source = tmp_path / 'text.txt'
    source.write_text('Original.', encoding='utf-8')
    state = []
    def capture(*args, **kwargs):
        state.append(True)
        return {'synthetic': True}
    monkeypatch.setattr(cli, 'capture_text', capture)
    with pytest.raises(RenderCancelled):
        cli._document(SimpleNamespace(input=source, title='Title', markdown=False), None,
                      cancelled=lambda: bool(state))


def profile():
    return SimpleNamespace(id='local', name='Local', provider='libretranslate-local',
        endpoint='http://127.0.0.1:5000', model='fixture', fingerprint='fp',
        credential_ref=None, local=True)


def job():
    return {'id': 'job', 'status': 'complete', 'source_text': 'Original.', 'source_sha256': 'hash',
            'structure': None, 'receipts': [{'text': 'Похідна.'}],
            'approval': {'profile_fingerprint': 'fp', 'budget_micros': 0}}


class Service:
    def __init__(self):
        self.jobs = SimpleNamespace(load=lambda identity: job())
    def available_profiles(self): return [profile()]
    def _current_profile(self, selected): pass
    def languages(self, selected): return [{'language': 'en'}]
    def list(self): return [{'id': 'job'}]
    def _summary(self, value): return {'id': value['id'], 'status': value['status']}


def invoke(capsys, service, *args):
    # Exercise the entrypoint body; installation lease is independent of these cases.
    result = cli.main.__wrapped__(['--data-dir', '.', *args], service_factory=lambda _: service)
    return result, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('command,args,method', [
    ('profiles', [], 'available_profiles'),
    ('languages', ['--profile', 'local'], 'languages'),
    ('list', [], 'list'),
    ('inspect', ['--job', 'job'], 'load'),
    ('read', ['--job', 'job'], 'load'),
])
def test_read_only_commands_report_stop_not_success(capsys, command, args, method):
    service = Service()
    owner = service.jobs if method == 'load' else service
    original = getattr(owner, method)
    def stopped(*a):
        result = original(*a)
        stop()
        return result
    setattr(owner, method, stopped)
    code, value = invoke(capsys, service, command, *args)
    assert code == 130 and value['status'] == 'cancelled'


def test_cancelled_service_initialization_never_reads_profiles(capsys):
    def factory(_):
        stop()
        service = Service()
        service.available_profiles = lambda: pytest.fail('cancelled initialization continued')
        return service
    code = cli.main.__wrapped__(['--data-dir', '.', 'profiles'], service_factory=factory)
    assert code == 130 and json.loads(capsys.readouterr().out)['status'] == 'cancelled'


@pytest.mark.parametrize('command', ['preview', 'queue'])
def test_review_stop_blocks_success_and_queue(capsys, monkeypatch, command):
    service = Service()
    monkeypatch.setattr(cli, '_document', lambda *a, **k: {})
    def review(*a, **k):
        stop()
        return {'review_sha256': 'review'}
    monkeypatch.setattr(cli, 'review', review)
    service.submit = lambda *a, **k: pytest.fail('cancelled review entered submit')
    args = ['--profile', 'local', '--input', 'unused', '--target', 'uk', '--budget-micros', '0']
    if command == 'queue':
        args += ['--approve-profile', 'fp', '--approve-preview', 'review', '--approve-transfer']
    monkeypatch.setattr(cli, 'source_text', lambda d: 'Original.')
    monkeypatch.setattr(cli, 'translation_approval', lambda *a, **k: object())
    code, value = invoke(capsys, service, command, *args)
    assert code == 130 and value['status'] == 'cancelled'


def test_native_cancellation_exception_is_not_generic_error(capsys):
    service = Service()
    def cancelled(): raise RenderCancelled('stopped')
    service.list = cancelled
    code, value = invoke(capsys, service, 'list')
    assert code == 130 and value['status'] == 'cancelled'


@pytest.mark.parametrize('operation', ['run', 'export', 'refresh'])
def test_late_stop_does_not_hide_committed_result(capsys, monkeypatch, operation):
    service = Service()
    def committed(*a, **k):
        stop()
        return {'status': 'complete'} if operation != 'refresh' else [{'language': 'uk'}]
    service.resume = service.export = service.refresh_languages = committed
    monkeypatch.setattr(cli, 'language_approval', lambda *a: object())
    if operation == 'run':
        args = ['run', '--job', 'job', '--allow-network', '--approve-job-sha256', 'hash']
    elif operation == 'export':
        args = ['export', '--job', 'job', '--destination', 'unused']
    else:
        args = ['languages', '--profile', 'local', '--refresh', '--allow-network', '--approve-profile', 'fp']
    code, value = invoke(capsys, service, *args)
    assert code == 0
    assert value == ({'status': 'complete'} if operation != 'refresh' else
                     {'languages': [{'language': 'uk'}], 'refreshed': True})


def test_late_stop_preserves_queued_id_even_when_inspection_fails(capsys, monkeypatch):
    service = Service()
    monkeypatch.setattr(cli, '_document', lambda *a, **k: {})
    monkeypatch.setattr(cli, 'review', lambda *a, **k: {'review_sha256': 'review', 'language_catalog_sha256': 'c'*64})
    monkeypatch.setattr(cli, 'source_text', lambda d: 'Original.')
    monkeypatch.setattr(cli, 'translation_approval', lambda *a, **k: object())
    def submit(*a, **k):
        stop()
        return 'queued-id'
    service.submit = submit
    def fail(identity): raise RenderCancelled('inspection stopped')
    service.jobs.load = fail
    code, value = invoke(capsys, service, 'queue', '--profile', 'local', '--input', 'unused',
                         '--target', 'uk', '--budget-micros', '0', '--approve-profile', 'fp',
                         '--approve-preview', 'review', '--approve-transfer')
    assert code == 0 and value['id'] == 'queued-id' and value['status'] == 'queued_inspection_pending'


def test_context_file_preview_queue_binds_exact_bytes_and_inventory(capsys, monkeypatch, tmp_path):
    from hashlib import sha256
    source = tmp_path / 'source.txt'
    source.write_bytes(b'Spring broke in spring. 17')
    context = tmp_path / 'context.txt'
    original = '  Механічна пружина.\r\n'.encode('utf-8')
    context.write_bytes(original)
    service = Service()
    observed = []
    permit = object()
    def preview(selected, value, source, target, **kwargs):
        observed.append(('preview', dict(kwargs)))
        assert source == 'en' and target == 'uk'
        return {'estimated_cost': None, 'source_sha256': sha256(value.encode('utf-8')).hexdigest(),
                'language_catalog_sha256': 'c'*64,
                **({'background': kwargs['background']} if 'background' in kwargs else {})}
    service.preview = preview
    def approve(selected, value, source, target, budget, **kwargs):
        observed.append(('approve', dict(kwargs)))
        assert kwargs['background'] == original.decode('utf-8') and budget == 0
        return permit
    monkeypatch.setattr(cli, 'translation_approval', approve)
    def submit(selected, value, source, target, **kwargs):
        observed.append(('submit', dict(kwargs)))
        assert kwargs['approval'] is permit
        assert kwargs['background'] == original.decode('utf-8')
        assert kwargs['expected_language_catalog_sha256'] == 'c'*64
        return 'queued-id'
    service.submit = submit
    common = ['--profile', 'local', '--input', str(source), '--source', 'en',
              '--target', 'uk', '--budget-micros', '0']
    code, legacy = invoke(capsys, service, 'preview', *common)
    assert code == 0 and legacy['schema'] == 'carr-translation-review/1'
    assert 'background' not in observed[-1][1] and 'background_sha256' not in legacy
    args = common + ['--background-file', str(context)]
    code, reviewed = invoke(capsys, service, 'preview', *args)
    assert code == 0 and reviewed['schema'] == 'carr-translation-review/3'
    assert reviewed['job_schema'] == 'carr-translation-job/11'
    assert reviewed['background'] == original.decode('utf-8')
    assert reviewed['background_sha256'] == sha256(original).hexdigest()
    assert reviewed['review_sha256'] != legacy['review_sha256']
    approved = ['--approve-profile', 'fp', '--approve-preview', reviewed['review_sha256'], '--approve-transfer']
    # A review from the old boundary policy must not authorize a new job.
    with monkeypatch.context() as legacy_policy:
        legacy_policy.setattr(cli, 'HYMT_NEW_CONTEXT_SCHEMA', 'carr-translation-job/10')
        code, old_policy = invoke(capsys, service, 'preview', *args)
    assert code == 0 and old_policy['review_sha256'] != reviewed['review_sha256']
    code, refusal = invoke(capsys, service, 'queue', *args, '--approve-profile', 'fp',
                           '--approve-preview', old_policy['review_sha256'], '--approve-transfer')
    assert code == 1 and 'Preview and approve' in refusal['message']
    assert not any(name in ('approve', 'submit') for name, _ in observed)
    context.write_bytes(b'A season, not a spring.')
    code, refusal = invoke(capsys, service, 'queue', *args, *approved)
    assert code == 1 and 'Preview and approve' in refusal['message']
    assert not any(name in ('approve', 'submit') for name, _ in observed)
    context.write_bytes(original)
    code, queued = invoke(capsys, service, 'queue', *args, *approved)
    assert code == 0 and queued['id'] == 'queued-id'
    assert [name for name, _ in observed].count('submit') == 1
    saved = job()
    saved['background'] = original.decode('utf-8')
    service.jobs.load = lambda identity: saved
    code, inspected = invoke(capsys, service, 'inspect', '--job', 'job')
    assert code == 0 and inspected['background_sha256'] == sha256(original).hexdigest()
    assert 'background' not in inspected
    code, read = invoke(capsys, service, 'read', '--job', 'job', '--part', 'background')
    assert code == 0 and read['value'] == original.decode('utf-8') and not read['quotation_authority']
    service.jobs.load = lambda identity: job()
    code, absent = invoke(capsys, service, 'read', '--job', 'job', '--part', 'background')
    assert code == 1 and 'no explicit background' in absent['message']


@pytest.mark.parametrize('raw', [b'', b'x'*2049, b'\xff'])
def test_context_file_rejects_bad_bytes_before_review(capsys, monkeypatch, tmp_path, raw):
    source = tmp_path / 'source.txt'
    source.write_bytes(b'Original.')
    context = tmp_path / 'context.txt'
    context.write_bytes(raw)
    service = Service()
    service.preview = lambda *a, **k: pytest.fail('invalid background entered review')
    code, value = invoke(capsys, service, 'preview', '--profile', 'local', '--input', str(source),
                         '--source', 'en', '--target', 'uk', '--budget-micros', '0',
                         '--background-file', str(context))
    assert code == 1 and value['status'] == 'error'


def test_context_requires_explicit_local_profile_and_exact_review(capsys, tmp_path):
    source = tmp_path / 'source.txt'
    source.write_bytes(b'Original.')
    context = tmp_path / 'context.txt'
    context.write_bytes(b'Exact context.')
    service = Service()
    remote = profile()
    remote.local = False
    service.available_profiles = lambda: [remote]
    service.preview = lambda *a, **k: pytest.fail('remote background entered review')
    args = ['--profile', 'local', '--input', str(source), '--source', 'en', '--target', 'uk',
            '--budget-micros', '0', '--background-file', str(context)]
    code, value = invoke(capsys, service, 'preview', *args)
    assert code == 1 and 'approved local translator' in value['message']
    service.available_profiles = lambda: [profile()]
    service.preview = lambda *a, **k: {'background': 'different'}
    code, value = invoke(capsys, service, 'preview', *args)
    assert code == 1 and 'exact explicit background' in value['message']

@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('local', [True, False])
@pytest.mark.parametrize('drift', [False, True])
def test_context_free_queue_binds_reviewed_language_catalog(capsys, monkeypatch, tmp_path,
                                                          source, target, local, drift):
    """The inventory can change after the queue's repeated preview but before submit."""
    from hashlib import sha256
    source_file = tmp_path / 'source.txt'
    source_file.write_bytes(b'Original 42.')
    service = Service()
    selected_profile = profile()
    if not local:
        selected_profile.local = False
        selected_profile.provider = 'google-translation-v3'
        selected_profile.credential_ref = 'synthetic-only'
    service.available_profiles = lambda: [selected_profile]
    approved_catalog = 'a' * 64
    live_catalog = [approved_catalog]
    published = []
    calls = []

    def preview(selected, value, src, dst, **kwargs):
        assert (src, dst) == (source, target)
        assert 'background' not in kwargs
        return {'estimated_cost': '0' if local else None,
                'source_sha256': sha256(value.encode('utf-8')).hexdigest(),
                'language_catalog_sha256': live_catalog[0]}

    service.preview = preview

    def approve(*args, **kwargs):
        if drift:
            live_catalog[0] = 'b' * 64
        return object()

    monkeypatch.setattr(cli, 'translation_approval', approve)

    def submit(*args, expected_language_catalog_sha256=None, **kwargs):
        calls.append(expected_language_catalog_sha256)
        if (expected_language_catalog_sha256 is not None
                and expected_language_catalog_sha256 != live_catalog[0]):
            raise PermissionError('The reviewed translation language inventory changed. Preview it again.')
        published.append('queued-id')
        return 'queued-id'

    service.submit = submit
    common = ['--profile', 'local', '--input', str(source_file), '--source', source,
              '--target', target, '--budget-micros', '0' if local else '100']
    code, reviewed = invoke(capsys, service, 'preview', *common)
    assert code == 0 and reviewed['schema'] == 'carr-translation-review/1'
    code, result = invoke(capsys, service, 'queue', *common,
                         '--approve-profile', 'fp', '--approve-preview', reviewed['review_sha256'],
                         '--approve-transfer')
    assert calls == [approved_catalog]
    if drift:
        assert code == 1 and 'inventory changed' in result['message']
        assert published == []
    else:
        assert code == 0 and result['id'] == 'queued-id'
        assert published == ['queued-id']
