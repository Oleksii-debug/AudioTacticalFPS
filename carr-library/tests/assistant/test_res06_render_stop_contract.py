"""Real local render cancellation at a sealed chapter; no network or model weights."""
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Plan, Scope, Step
from carr_library.assistant.production import LocalProduction
from carr_library.audio.engines import FliteEngine, VoiceRegistry
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import parse_script
from carr_library.ui.audio_studio import StudioController


BUDGET = 256 * 1024**2
FIRST = 'The first chapter is complete.'
SECOND = 'The next chapter has a different sentence.'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fixture_plan(voice, sample_rate):
    script = (f'[output format=wav sample_rate={sample_rate} stems=true disk_budget_mb=256]\n'
              f'[role Narrator voice={voice} language=en]\n'
              f'# First\nNarrator: {FIRST}\n[pause 0.1]\n'
              f'# Second\nNarrator: {SECOND}')
    return script, parse_script(script, title='Resume after one chapter', voice=voice, language='en')


def real_registry(monkeypatch):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires installed local FFmpeg.')
    binary = Path(binary).resolve()
    engine = FliteEngine(binary)
    registry = VoiceRegistry([engine])
    voices = registry.voices(refresh=True)
    if not voices:
        pytest.skip('Requires FFmpeg with Flite.')
    synthesize = engine.synthesize
    calls = []

    def traced(text, output, **kwargs):
        calls.append(text)
        return synthesize(text, output, **kwargs)

    monkeypatch.setattr(engine, 'synthesize', traced)
    return binary, registry, voices[0].id, calls


@pytest.mark.parametrize('command,expected', [('cancel', 'cancelled'), ('pause', 'paused')])
@pytest.mark.parametrize('sample_rate', [24000, 48000])
def test_agent_stop_after_real_chapter_and_resume(tmp_path, monkeypatch, command, expected, sample_rate):
    binary, registry, voice, calls = real_registry(monkeypatch)
    app = LibraryApp(tmp_path / 'library')
    manual = tmp_path / 'manual'
    agent = tmp_path / 'agent'
    manual.mkdir()
    agent.mkdir()
    script, plan = fixture_plan(voice, sample_rate)
    source = tmp_path / 'original.txt'
    source.write_text(script, encoding='utf-8')
    source_hash = sha(source)
    producer = LocalProduction(app.root, registry=registry, ffmpeg=binary)
    service = AssistantService(app, production=producer)
    scope = Scope(output_root=agent, max_bytes=BUDGET)
    request = Plan(scope, (Step('audio.produce', {'script': plan.to_dict()}),))
    service.validate(request)
    assert service.store.identities() == () and not list(agent.iterdir())
    job = service.submit(request)
    stopped = []

    def progress(done, total, message):
        if message == 'Chapter 1 is complete and saved.' and not stopped:
            stopped.append(message)
            getattr(service, command)(job)

    report = service.run(job, progress=progress)
    assert stopped and calls == [FIRST], (report.status, report.message, calls)
    assert report.status == expected, report.message
    assert report.completed == 0 and not report.results
    assert service.get(job).status == expected
    assert not list(agent.rglob('complete.json'))
    journals = list(agent.rglob('render-journal.json'))
    assert len(journals) == 1
    journal = json.loads(journals[0].read_text(encoding='utf-8'))
    assert journal['state'] == 'cancelled' and journal['completed_steps'] > 0
    assert sha(source) == source_hash

    # Reconstruct the controller and assistant from persisted state, not the
    # interrupted Python objects. The actual engine is still the same identity.
    service = AssistantService(LibraryApp(app.root),
        production=LocalProduction(app.root, registry=registry, ffmpeg=binary))
    resumed = service.resume(job)
    assert resumed.status == 'complete', resumed.message
    assert resumed.completed == 1 and len(resumed.results) == 1
    assert calls == [FIRST, SECOND], 'Previously sealed speech must not be synthesized twice.'
    result = resumed.results[0]
    master = Path(result['output'])
    assert wav_info(master).rate == sample_rate
    assert result['run_key'] == journal['run_key']
    assert result['source_sha256'] == plan.source_sha256
    assert len(list(agent.rglob('complete.json'))) == 1
    for row in result['artifacts']:
        artifact = Path(row['path'])
        assert artifact.stat().st_size == row['size'] and sha(artifact) == row['sha256']
    assert service.run(job).status == 'complete'
    assert calls == [FIRST, SECOND]

    # Independently render the same approved typed plan through Studio.
    controller = StudioController(private_root=app.root, registry=registry, ffmpeg=binary)
    controller.new(script, title=plan.title, input_kind='script')
    controller.configure(voice=voice, language='en', output_dir=manual)
    assert controller.plan() == plan
    saved = controller.save(tmp_path / 'studio.json')
    saved_hash = sha(saved)
    reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=binary).open(saved)
    assert reopened.plan() == plan and not list(manual.iterdir())
    rendered = reopened.render()
    assert rendered['status'] == 'complete'
    assert rendered['run_key'] == result['run_key']
    assert sha(rendered['output']) == sha(master)
    assert calls == [FIRST, SECOND, FIRST, SECOND]
    assert sha(saved) == saved_hash and sha(source) == source_hash


def test_native_render_cancelled_is_not_a_generic_failure(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'output'
    output.mkdir()
    _, plan = fixture_plan('flite:slt', 24000)
    scope = Scope(output_root=output, max_bytes=BUDGET)
    request = Plan(scope, (Step('audio.produce', {'script': plan.to_dict()}),))

    def native_cancel(*args):
        raise RenderCancelled('Native renderer stopped at its checkpoint.')

    service = AssistantService(app, production=native_cancel)
    job = service.submit(request)
    report = service.run(job)
    assert report.status == 'paused' and not report.results
    assert 'Native renderer stopped' in report.message

    def ordinary_failure(*args):
        raise RuntimeError('Unrelated renderer failure.')

    service = AssistantService(app, production=ordinary_failure)
    failed = service.run(service.submit(request))
    assert failed.status == 'failed' and not failed.results
    assert 'Unrelated renderer failure' in failed.message


@pytest.mark.parametrize('command,expected', [('cancel', 'cancelled'), ('pause', 'paused')])
def test_stop_after_publication_before_assistant_receipt_reuses_output(tmp_path, monkeypatch, command, expected):
    binary, registry, voice, calls = real_registry(monkeypatch)
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'output'
    output.mkdir()
    _, plan = fixture_plan(voice, 24000)
    request = Plan(Scope(output_root=output, max_bytes=BUDGET),
                   (Step('audio.produce', {'script': plan.to_dict()}),))
    service = AssistantService(app, production=LocalProduction(app.root, registry=registry, ffmpeg=binary))
    job = service.submit(request)
    published = []

    def progress(done, total, message):
        if message.startswith('Audio production complete:'):
            markers = list(output.rglob('complete.json'))
            assert len(markers) == 1
            published.append(markers[0])
            getattr(service, command)(job)

    stopped = service.run(job, progress=progress)
    assert stopped.status == expected, stopped.message
    assert stopped.completed == 0 and not stopped.results
    assert calls == [FIRST, SECOND] and len(published) == 1
    marker = published[0]
    receipt = json.loads(marker.read_text(encoding='utf-8'))
    marker_hash = sha(marker)
    journal, = output.rglob('render-journal.json')
    assert json.loads(journal.read_text(encoding='utf-8'))['state'] == 'complete'
    before = {row['name']: sha(marker.parent / row['name']) for row in receipt['files']}
    assert before == {row['name']: row['sha256'] for row in receipt['files']}

    service = AssistantService(LibraryApp(app.root),
        production=LocalProduction(app.root, registry=registry, ffmpeg=binary))
    resumed = service.resume(job)
    assert resumed.status == 'complete', resumed.message
    assert resumed.results[0]['run_key'] == receipt['run_key']
    assert Path(resumed.results[0]['output']).parent == marker.parent
    assert calls == [FIRST, SECOND]
    assert list(output.rglob('complete.json')) == [marker]
    assert sha(marker) == marker_hash
    assert {name: sha(marker.parent / name) for name in before} == before


def test_native_studio_stop_exception_and_reopen_reuse_same_sealed_speech(tmp_path, monkeypatch):
    binary, registry, voice, calls = real_registry(monkeypatch)
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'output'
    output.mkdir()
    script, plan = fixture_plan(voice, 48000)
    studio = StudioController(private_root=app.root, registry=registry, ffmpeg=binary)
    studio.new(script, title=plan.title, input_kind='script')
    studio.configure(voice=voice, language='en', output_dir=output)
    assert studio.plan() == plan
    saved = studio.save(tmp_path / 'studio.json')
    before = sha(saved)
    stop = []

    def progress(message):
        if message == 'Chapter 1 is complete and saved.':
            stop.append(message)

    with pytest.raises(RenderCancelled):
        studio.render(cancelled=lambda: bool(stop), on_status=progress)
    assert stop and calls == [FIRST]
    assert not list(output.rglob('complete.json'))
    journal = json.loads((output / 'render-journal.json').read_text(encoding='utf-8'))
    assert journal['state'] == 'cancelled' and journal['completed_steps'] > 0
    reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=binary).open(saved)
    assert reopened.plan() == plan
    result = reopened.render()
    assert result['status'] == 'complete' and result['run_key'] == journal['run_key']
    assert calls == [FIRST, SECOND] and sha(saved) == before
    assert reopened.render()['run_key'] == result['run_key']
    assert calls == [FIRST, SECOND]
