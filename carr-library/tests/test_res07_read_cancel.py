"""Read-only cancellation boundaries; no model, worker or private inputs."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from carr_library import transcription_cli as cli
from carr_library.assistant import transcription as assistant


@pytest.mark.parametrize('point', ['before', 'after_definition', 'after_read'])
def test_status_cancel(tmp_path, monkeypatch, point):
    stopped = point == 'before'
    calls = []
    def definition(identity, **kwargs):
        nonlocal stopped
        calls.append(kwargs)
        if point == 'after_definition':
            stopped = True
        return dict(title='Тест', inputs=[], settings={}, runtime_manifest_sha256='a'*64)
    def read(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return {'state': 'complete'}
    monkeypatch.setattr(cli, 'optional_present', lambda p: point == 'after_read')
    monkeypatch.setattr(cli, 'read_json', read)
    from carr_library import transcription_backup
    monkeypatch.setattr(transcription_backup, '_execution', lambda value: None)
    service = SimpleNamespace(definition=definition, _job=lambda i: tmp_path)
    with pytest.raises(InterruptedError):
        cli._status(service, 'test', cancelled=lambda: stopped)
    if point == 'before':
        assert calls == []
    else:
        assert callable(calls[0]['cancelled'])
        assert calls[0]['verify_inputs'] is False


def test_status_normal(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, 'optional_present', lambda p: False)
    service = SimpleNamespace(definition=lambda *a, **k: dict(title='Тест', inputs=[], settings={}, runtime_manifest_sha256='a'*64), _job=lambda i: tmp_path)
    assert cli._status(service, 'test')['completion_verified'] is False


@pytest.mark.parametrize('point', ['before', 'after_completion'])
@pytest.mark.parametrize('relative', [None, 'files/тест.txt'])
def test_selected_output_cancel(point, relative):
    stopped = point == 'before'
    calls = []
    def completed(*a, **k):
        nonlocal stopped
        calls.append(True)
        stopped = True
        return {'outputs':[{'format':'txt','path':'files/тест.txt'}]}
    with pytest.raises(InterruptedError):
        cli._selected_output(SimpleNamespace(completed=completed), 'test', relative, lambda: stopped)
    assert len(calls) == (0 if point == 'before' else 1)


def test_selected_output_normal():
    service = SimpleNamespace(completed=lambda *a, **k: {'outputs':[{'format':'txt','path':'files/тест.txt'}]})
    assert cli._selected_output(service, 'test', None, lambda: False) == 'files/тест.txt'
    with pytest.raises(ValueError):
        cli._selected_output(service, 'test', 'other.txt', lambda: False)


@pytest.mark.parametrize('point', ['before', 'after_directory'])
def test_empty_inventory_cancel(tmp_path, monkeypatch, point):
    stopped = point == 'before'
    calls = []
    real = assistant.jobs.checked_directory
    def checked(*a, **k):
        nonlocal stopped
        calls.append(True)
        result = real(*a, **k)
        stopped = True
        return result
    monkeypatch.setattr(assistant.jobs, 'checked_directory', checked)
    with pytest.raises(InterruptedError):
        assistant._export_inventory(tmp_path, {}, {''}, lambda: stopped)
    assert len(calls) == (0 if point == 'before' else 1)


@pytest.mark.parametrize('point', ['during_second_inventory','after_second_inventory'])
def test_export_recheck_cancel(tmp_path, monkeypatch, point):
    destination = tmp_path / 'експорт'
    destination.mkdir()
    receipt = {'fixture': True}
    receipt_file = destination / assistant.RECEIPT_NAME
    receipt_file.write_text(json.dumps(receipt), encoding='utf-8')
    (destination/'files').mkdir()
    for suffix in ('txt', 'srt', 'vtt', 'json'):
        (destination/'files'/('тест.'+suffix)).write_text('Тест English '+suffix, encoding='utf-8')
    originals = {p: p.read_bytes() for p in destination.rglob('*') if p.is_file()}
    rows = [dict(path=str(p), size=len(raw), sha256=sha256(raw).hexdigest()) for p,raw in originals.items()]
    monkeypatch.setattr(assistant, 'artifacts', lambda intent: rows)
    real = assistant._export_inventory
    calls = 0
    stopped = False
    def inventory(*a):
        nonlocal calls, stopped
        calls += 1
        if calls == 2 and point == 'during_second_inventory':
            stopped = True
        result = real(*a)
        if calls == 2 and point == 'after_second_inventory':
            stopped = True
        return result
    monkeypatch.setattr(assistant, '_export_inventory', inventory)
    with pytest.raises(InterruptedError):
        assistant._verify_export(destination, {'transcription_export':receipt}, cancelled=lambda: stopped)
    assert calls == 2
    assert all(p.read_bytes()==raw for p,raw in originals.items())
    stopped = False
    # A subsequent read-only retry may acknowledge the same unchanged tree.
    assert destination in assistant._verify_export(destination, {'transcription_export':receipt}, cancelled=lambda: False)


@pytest.mark.parametrize('steps', [[], [{'tool':'other'}], [{'tool':'audio.transcribe'}]])
def test_retained_cancel(tmp_path, steps):
    record = {'plan': {'steps':steps}, 'steps':[{'intent':{}} for _ in steps]}
    with pytest.raises(InterruptedError):
        assistant.validate_retained(tmp_path, record, cancelled=lambda: True)
    assistant.validate_retained(tmp_path, record, cancelled=lambda: False)
