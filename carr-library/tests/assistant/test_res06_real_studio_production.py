"""Full-source qualification: real HTTP, StudioController and Flite renderer.

The local model response and imported tone are synthetic; no model weights,
remote service, actual microphone recording or native window is required.
"""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import shutil
import socket
import struct
from threading import Thread
import wave

import pytest
from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Plan, Scope, Step
from carr_library.assistant.llm import local_plan_request, propose_local_plan
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.studio_handoff import current_studio_result, studio_results
from carr_library.audio.clips import retain_pcm_asset
from carr_library.audio.engines import FliteEngine, VoiceRegistry
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.models import ProductionPlan
from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile
from carr_library.ui.audio_studio import StudioController


BUDGET = 256 * 1024**2


def verify_inventory(result):
    master = Path(result['output'])
    folder = master.parent
    records = {row['name']: row for row in result['files']}
    assert {'master.wav', 'timeline.json', 'subtitles.srt', 'chapters.ffmeta',
            'chapter-000001.wav'}.issubset(records)
    assert result['status'] == 'complete' and result['stems']
    for name, row in records.items():
        data = (folder / name).read_bytes()
        assert len(data) == row['size'] and sha256(data).hexdigest() == row['sha256']
    assert wav_info(master).seconds > .5
    assert 'An edited answer.' in (folder / 'subtitles.srt').read_text(encoding='utf-8')
    assert json.loads((folder / 'timeline.json').read_text(encoding='utf-8'))['source_sha256'] == result['source_sha256']
    return master


@pytest.mark.parametrize('voice_mode', ['same', 'distinct'])
@pytest.mark.parametrize('with_clip', [False, True])
def test_local_proposal_edit_save_reopen_and_real_render(tmp_path, monkeypatch, with_clip, voice_mode):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires installed local FFmpeg.')
    registry = VoiceRegistry([FliteEngine(Path(binary).resolve())])
    voices = registry.voices(refresh=True)
    if not voices:
        pytest.skip('Requires local FFmpeg with Flite.')
    voice = voices[0].id
    second = next((row.id for row in voices if row.id != voice), None)
    if voice_mode == 'distinct' and second is None:
        pytest.skip('Requires two distinct installed Flite voices.')
    other = second if voice_mode == 'distinct' else voice
    script = (f'[output format=wav sample_rate=24000 stems=true disk_budget_mb=256]\n'
              f'[role Alice voice={voice} language=en pan=left]\n'
              f'[role Bob voice={other} language=en pan=right]\n'
              '[music mood=calm tempo=90 gain=0.1 seed=7]\n'
              '[delivery profile=question]\nAlice: Is this the original?\n'
              '[pause 0.1]\nBob: An original answer.')
    if with_clip:
        script += '\n[clip ambience.wav id=bed start=0 duration=0.2 gain_db=-18 track=ambience]'
    app = LibraryApp(tmp_path / 'library')
    original = tmp_path / 'source.txt'
    original.write_text(script, encoding='utf-8')
    original_bytes = original.read_bytes()
    manual, agent = tmp_path / 'manual', tmp_path / 'agent'
    manual.mkdir()
    agent.mkdir()
    source_asset = tmp_path / 'source-tone.wav'
    with wave.open(str(source_asset), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', int(2000 * math.sin(2 * math.pi * 440 * i / 24000)))
                                   for i in range(12000)))
    asset_bytes = source_asset.read_bytes()
    producer = LocalProduction(app.root, registry=registry, ffmpeg=Path(binary))
    service = AssistantService(app, production=producer)
    scope = Scope(output_root=agent, max_bytes=BUDGET)
    doc = {'schema': 'carr-assistant-plan/1', 'summary': 'Review and edit in Studio',
           'steps': [{'tool': 'audio.plan', 'arguments': {'text': script, 'input_kind': 'script',
                     'voice_ids': [voice], 'language': 'en'}}]}
    response = json.dumps({'model': 'fixture-model', 'choices': [{'index': 0, 'finish_reason': 'stop',
        'message': {'role': 'assistant', 'content': json.dumps(doc)}}]}).encode()
    wire = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            wire.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        original_dns = socket.getaddrinfo

        def loopback_only(host, *args, **kwargs):
            assert host == '127.0.0.1'
            return original_dns(host, *args, **kwargs)

        try:
            with monkeypatch.context() as patch:
                patch.setattr(socket, 'getaddrinfo', loopback_only)
                profile = ProviderProfile('fixture', 'Loopback fixture', 'openai-compatible',
                    f'http://127.0.0.1:{server.server_port}/v1', 'fixture-model', ('llm',), local=True)
                ledger = BudgetLedger(app.root / 'api-operations.sqlite')
                gateway = ProviderGateway(ledger)
                goal = 'Prepare a local editable audio scene.'
                approval = JobApproval('studio-review', profile.fingerprint,
                    (local_plan_request(goal).fingerprint(profile),), allow_loopback=True)
                reviewed = propose_local_plan(service, gateway, profile, goal, scope,
                    approval=approval, operation_id='studio-review')
                assert ledger.report('studio-review')[0]['estimate_micros'] == 0
        finally:
            server.shutdown()
            thread.join(timeout=3)
    assert len(wire) == 1 and wire[0][0] == '/v1/chat/completions'
    assert wire[0][1]['model'] == 'fixture-model' and wire[0][1]['stream'] is False
    assert service.store.identities() == () and not list(manual.iterdir()) and not list(agent.iterdir())
    identity = service.submit(reviewed)
    report = service.run(identity)
    assert report.status == 'complete', report.message
    assert not list(manual.iterdir()) and not list(agent.iterdir())
    captured = studio_results(service.get(identity))
    row = current_studio_result(service, captured, 0)
    assert row['rendered'] is False
    original_plan = ProductionPlan.from_dict(row['production_plan'])
    controller = StudioController.from_production_plan(app.root, original_plan, studio_defaults=row.get('studio_defaults'))
    assert controller.plan() == original_plan
    controller.configure(output_dir=manual, ffmpeg=Path(binary))
    edited = controller.script.replace('An original answer.', 'An edited answer.')
    if with_clip:
        with pytest.raises(ValueError, match='Audio Studio'):
            service.review(Plan(scope, (Step('audio.produce', {'script': original_plan.to_dict()}),)))
        name, _ = retain_pcm_asset(source_asset, manual, disk_budget_bytes=BUDGET)
        edited = edited.replace('ambience.wav', name)
    assert controller.edit_script(edited)
    saved = controller.save(tmp_path / 'studio.json')
    saved_bytes = saved.read_bytes()
    edited_plan = controller.plan()
    reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=Path(binary)).open(saved)
    assert reopened.plan() == edited_plan and reopened.result is None
    assert not list((manual / 'renders').glob('*')) and not list(agent.iterdir())
    result = reopened.render()
    master = verify_inventory(result)
    assert result['source_sha256'] == edited_plan.source_sha256
    assert result['engines']['Alice']['voice'] == voice
    assert result['engines']['Bob']['voice'] == other
    assert (result['engines']['Alice'] != result['engines']['Bob']) == (voice_mode == 'distinct')
    labels = set(result['stem_labels'].values())
    expected_labels = {'Alice', 'Bob', 'Music (dry)'} | ({'Clip track: ambience'} if with_clip else set())
    if edited_plan.render_schema_version >= 3:
        expected_labels = {name + ' (pre-master)' for name in expected_labels}
    assert labels == expected_labels
    assert result['sample_rate'] == 24000 and result['frames'] > 12000
    assert not result['measurements']['clipped']
    timeline = json.loads((master.parent / 'timeline.json').read_text(encoding='utf-8'))
    assert [row['role'] for row in timeline['lines']] == ['Alice', 'Bob']
    assert timeline['lines'][0]['end_frame'] < timeline['lines'][1]['start_frame']
    assert timeline['lines'][1]['text'] == 'An edited answer.'
    for stem in result['stems']:
        assert wav_info(stem).seconds == wav_info(master).seconds
    if not with_clip:
        # Both routes dispatch the same real renderer with exactly the same typed plan.
        direct = service.review(Plan(scope, (Step('audio.produce', {'script': edited_plan.to_dict()}),)))
        job = service.submit(direct)
        actual = service.run(job)
        assert actual.status == 'complete', actual.message
        produced = actual.results[0]
        assert produced['run_key'] == result['run_key']
        assert sha256(Path(produced['output']).read_bytes()).hexdigest() == sha256(master.read_bytes()).hexdigest()
    else:
        # Direct agent rendering deliberately has no authority to stage clips.
        # Compare the approved handoff with an independent ordinary Studio
        # project whose user explicitly imported the same source bytes.
        independent_dir = tmp_path / 'independent-manual'
        independent_dir.mkdir()
        independent = StudioController(private_root=app.root, registry=registry, ffmpeg=Path(binary))
        independent.new(script, title=edited_plan.title, input_kind='script')
        independent.configure(voice=voice, language='en', output_dir=independent_dir)
        independent_name, _ = retain_pcm_asset(source_asset, independent_dir, disk_budget_bytes=BUDGET)
        assert independent_name == name
        assert independent.edit_script(independent.script.replace(
            'An original answer.', 'An edited answer.').replace('ambience.wav', independent_name))
        assert independent.plan() == edited_plan
        independent_saved = independent.save(tmp_path / 'independent-manual.json')
        independent_bytes = independent_saved.read_bytes()
        independent = StudioController(private_root=app.root, registry=registry, ffmpeg=Path(binary)).open(
            independent_saved)
        assert independent.plan() == edited_plan and independent.result is None
        independently_rendered = independent.render()
        independent_master = verify_inventory(independently_rendered)
        assert independently_rendered['frames'] == result['frames']
        assert independently_rendered['stem_labels'] == result['stem_labels']
        assert independently_rendered['source_sha256'] == result['source_sha256']
        # PCM is the audible signal; do not make metadata ordering a requirement.
        def pcm(path):
            with wave.open(str(path), 'rb') as stream:
                return (stream.getparams(), stream.readframes(stream.getnframes()))
        assert pcm(independent_master) == pcm(master)
        assert independent_saved.read_bytes() == independent_bytes
        assert sha256((independent_dir / 'assets' / name).read_bytes()).digest() == sha256(asset_bytes).digest()
        assert sha256((manual / 'assets' / name).read_bytes()).digest() == sha256(asset_bytes).digest()
    with monkeypatch.context() as patch:
        patch.setattr(registry, 'synthesize', lambda *a, **k: pytest.fail('A completed render repeated speech.'))
        repeated = reopened.render()
        assert repeated['run_key'] == result['run_key']
        verify_inventory(repeated)
    assert saved.read_bytes() == saved_bytes and original.read_bytes() == original_bytes
    assert source_asset.read_bytes() == asset_bytes and current_studio_result(service, captured, 0) == row
    if os.environ.get('CARR_RES06_SYNTHETIC_EVIDENCE') == '1':
        # Only the test's own synthetic speech, tone, score and verified
        # derivatives are retained. Never copy a user library or profile.
        folder = Path(__file__).resolve().parents[2] / 'res06-source-results' / 'audio' / (
            voice_mode + ('-clip' if with_clip else '-no-clip'))
        folder.mkdir(parents=True, exist_ok=False)
        names = {'master.wav', 'subtitles.srt', *result['stem_names']}
        receipts = []
        for record in result['files']:
            if record['name'] not in names:
                continue
            data = (master.parent / record['name']).read_bytes()
            assert len(data) == record['size'] <= 16 * 1024**2
            assert sha256(data).hexdigest() == record['sha256']
            (folder / record['name']).write_bytes(data)
            receipts.append(record)
        (folder / 'receipt.json').write_text(json.dumps({
            'fixture': 'synthetic-only', 'model': 'fixture-model',
            'model_inference': False, 'voice_ids': [voice, other],
            'sample_rate': result['sample_rate'], 'frames': result['frames'],
            'run_key': result['run_key'], 'stem_labels': result['stem_labels'],
            'files': receipts}, ensure_ascii=False, indent=2), encoding='utf-8')


@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3'])
@pytest.mark.parametrize('sample_rate', [24000, 48000])
@pytest.mark.parametrize('score', [False, True])
def test_voice_free_manual_and_agent_render_without_speech_runtime(
        tmp_path, monkeypatch, format, sample_rate, score):
    """Actual voice-free output; no installed speech catalogue may be queried."""
    import subprocess
    from carr_library.assistant.llm import parse_local_proposal

    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires installed local FFmpeg.')
    app = LibraryApp(tmp_path / 'library')
    manual, agent = tmp_path / 'manual', tmp_path / 'agent'
    manual.mkdir()
    agent.mkdir()
    original = tmp_path / 'original.txt'
    script = (f'[output format={format} sample_rate={sample_rate} stems=true disk_budget_mb=256]\n'
              '[role Narrator language=en]\n')
    if score:
        script += '[music mood=calm tempo=90 gain=0.1 seed=7]\n'
    script += '[pause 0.4]'
    original.write_text(script, encoding='utf-8')
    source_bytes = original.read_bytes()

    def forbidden(*args, **kwargs):
        pytest.fail('A voice-free project must not initialize a speech registry.')

    monkeypatch.setattr(LocalProduction, '_registry', forbidden)
    monkeypatch.setattr(StudioController, '_registry', forbidden)
    service = AssistantService(app, production=LocalProduction(app.root, ffmpeg=Path(binary)))
    scope = Scope(output_root=agent, max_bytes=BUDGET)
    document = {'schema': 'carr-assistant-plan/1', 'summary': 'Prepare an editable pause',
                'steps': [{'tool': 'audio.plan',
                           'arguments': {'text': script, 'input_kind': 'script'}}]}
    reviewed = service.review(parse_local_proposal(json.dumps(document), scope))
    assert service.store.identities() == ()
    assert not list(manual.iterdir()) and not list(agent.iterdir())

    job = service.submit(reviewed)
    report = service.run(job)
    assert report.status == 'complete', report.message
    captured = studio_results(service.get(job))
    row = current_studio_result(service, captured, 0)
    assert row['rendered'] is False
    plan = ProductionPlan.from_dict(row['production_plan'])
    assert not plan.synthesis_roles
    studio = StudioController.from_production_plan(
        app.root, plan, studio_defaults=row.get('studio_defaults'))
    studio.configure(output_dir=manual, ffmpeg=Path(binary))
    assert studio.edit_script(studio.script.replace('[pause 0.4]', '[pause 0.6]'))
    saved = studio.save(tmp_path / 'studio.json')
    saved_bytes = saved.read_bytes()
    reopened = StudioController(private_root=app.root, ffmpeg=Path(binary)).open(saved)
    edited = reopened.plan()
    assert edited == studio.plan() and not edited.synthesis_roles

    # An explicit cancellation must precede any renderer or resource reservation.
    with pytest.raises(InterruptedError, match='cancelled'):
        reopened.render(cancelled=lambda: True)
    assert reopened.result is None
    assert not list(manual.iterdir()) and not list(agent.iterdir())
    result = reopened.render()
    master = Path(result['output'])
    assert result['status'] == 'complete'
    assert master.suffix == '.' + format and result['sample_rate'] == sample_rate
    assert result['frames'] == round(.6 * sample_rate)
    assert not result['engines'] and not result['measurements']['clipped']
    assert result['source_sha256'] == edited.source_sha256
    for record in result['files']:
        artifact = master.parent / record['name']
        data = artifact.read_bytes()
        assert len(data) == record['size'] and sha256(data).hexdigest() == record['sha256']

    direct = service.review(Plan(scope, (Step('audio.produce',
                                              {'script': edited.to_dict()}),)))
    assert not list(agent.iterdir())
    produced = service.run(service.submit(direct))
    assert produced.status == 'complete', produced.message
    actual = produced.results[0]
    assert actual['run_key'] == result['run_key']
    assert actual['source_sha256'] == result['source_sha256']

    def pcm(path):
        return subprocess.check_output([binary, '-v', 'error', '-nostdin', '-i', str(path),
                                        '-map', '0:a:0', '-ac', '1', '-ar', str(sample_rate),
                                        '-f', 's16le', '-'], timeout=30)

    manual_pcm = pcm(master)
    assert manual_pcm and manual_pcm == pcm(actual['output'])
    if score:
        assert any(manual_pcm), 'A procedural score must not render as silence.'
    # Verify a completed render reopens without generating a new run identity.
    assert reopened.render()['run_key'] == result['run_key']
    assert saved.read_bytes() == saved_bytes and original.read_bytes() == source_bytes
    assert current_studio_result(service, captured, 0) == row
