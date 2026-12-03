"""Actual owned Windows Qwen lifecycle -> existing reviewed plan -> Piper PCM.

Reuses the eight original real-director/Piper phases without changing their
fixtures, model-response acceptance, typed execution, cache or restore checks.
This probe uses a separately installed application wheel, not a source import.
"""
from __future__ import annotations

import argparse
from array import array
import base64
import hashlib
import inspect
import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from uuid import uuid4
import wave

_shared_path = Path(__file__).with_name('qualify_piper_studio.py')
_shared_spec = importlib.util.spec_from_file_location('_windows_director_shared_piper', _shared_path)
_shared = importlib.util.module_from_spec(_shared_spec)
_shared_spec.loader.exec_module(_shared)
ObservedRegistry, sha, write = _shared.ObservedRegistry, _shared.sha, _shared.write

MODEL_ID = 'qwen2.5-7b-instruct-q4_k_m'
ENDPOINT = 'http://127.0.0.1:18089/v1'
TITLE = 'Public Piper director'
LANGUAGE = 'uk-UA'
BUDGET = 256 * 1024**2
MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 256 * 1024
FIRST = 'На́ша бібліоте́ка зберіга́є кни́ги.'
SECOND = 'Кожне сло́во має своє́ мі́сце.'
EDITED = 'Кожне сло́во зберіга́є наш за́дум.'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def script_for(voice, *, edited=False):
    return ('[output format=wav sample_rate=24000 stems=true disk_budget_mb=256]\n'
            f'[role Narrator voice="{voice}" language={LANGUAGE}]\n'
            '# Бібліотека\n'
            f'Narrator: {FIRST}\n[pause 0.1]\n'
            f'Narrator: {EDITED if edited else SECOND}\n')


def exact_arguments(script):
    return {'text': script, 'input_kind': 'script', 'title': TITLE}


def validate_fixture(reviewed, scope, script):
    """The test operator authorizes this exact draft, never arbitrary model work."""
    from carr_library.assistant import Plan
    require(isinstance(reviewed, Plan) and reviewed.scope == scope
            and len(reviewed.steps) == 1 and reviewed.steps[0].tool == 'audio.plan',
            'Only one exact editable audio.plan is authorized.')
    require(dict(reviewed.steps[0].arguments) == exact_arguments(script),
            'The model changed the authorized script or supplied other arguments.')
    return reviewed


class OneLocalRequest:
    """Observe the ordinary transport; do not replace its response or deadlines."""
    def __init__(self, profile):
        from carr_library.providers import DirectTransport
        self.profile, self.delegate, self.calls = profile, DirectTransport(), []

    def post(self, profile, route, payload, headers, **options):
        require(not self.calls and profile == self.profile and profile.local
                and profile.endpoint == ENDPOINT and profile.model == MODEL_ID
                and profile.credential_ref is None and not headers
                and route == '/chat/completions',
                'Only the selected credential-free local model call is authorized.')
        require(isinstance(payload, bytes) and 0 < len(payload) <= MAX_REQUEST_BYTES,
                'The model request exceeds the qualification body budget.')
        body = json.loads(payload)
        require(body.get('model') == MODEL_ID and body.get('stream') is False
                and body.get('response_format') == {'type': 'json_object'},
                'The ordinary JSON-object request contract changed.')
        row = {'request_bytes': len(payload),
               'wire_sha256': hashlib.sha256(payload).hexdigest(),
               'status': 'STARTED'}
        self.calls.append(row)  # A failed or uncertain send must not be retried.
        started = time.monotonic()
        response = self.delegate.post(profile, route, payload, headers, **options)
        require(isinstance(response, bytes) and 0 < len(response) <= MAX_RESPONSE_BYTES,
                'The model response exceeds the qualification body budget.')
        row.update(status='RECEIVED', response_bytes=len(response),
                   response_sha256=hashlib.sha256(response).hexdigest(),
                   # This bounded response contains only the authored public
                   # fixture. Preserve exact bytes even when proposal parsing fails.
                   response_body_base64=base64.b64encode(response).decode('ascii'),
                   seconds=time.monotonic() - started)
        return response


def propose_fixture(service, scope, script, profile_id, *, selected_voice,
                    cancelled=lambda: False, evidence=None):
    from carr_library.assistant.llm import local_plan_request, propose_local_plan
    from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway

    store = ProfileStore(service.app.root / 'api-connections.json')
    profile = next((p for p in store.profiles() if p.id == profile_id), None)
    require(profile is not None and profile.local and profile.endpoint == ENDPOINT
            and profile.model == MODEL_ID and profile.provider == 'openai-compatible'
            and profile.capabilities == ('llm',) and profile.credential_ref is None,
            'Select the exact pinned local model profile.')
    require(script == script_for(selected_voice),
            'The explicit selected voice differs from the authorized authored script.')
    instruction = ('The operator has selected the verified local Piper voice ID '
                   + json.dumps(selected_voice, ensure_ascii=False)
                   + ' for the Narrator role, language uk-UA. No voice selection is missing. '
                   'Create exactly one editable audio.plan and no other action. '
                   'Do not render or change any text, accents, punctuation, newlines, '
                   'voice ID, language or output setting. Its arguments must contain '
                   'exactly the keys text, input_kind and title. Set input_kind to "script" '
                   'and title to "' + TITLE + '". Set text to the literal contents of the '
                   'following block, including its final line break but excluding the marker lines. '
                   'The block is raw script text, not a JSON string or another JSON object.\n'
                   'BEGIN AUTHORED SCRIPT\n' + script + 'END AUTHORED SCRIPT\n'
                   'Encode that text once when writing the output JSON. After parsing your '
                   'JSON, text must contain the actual line breaks and ordinary quotation marks '
                   'shown in the block. Do not trim the final line break or omit title. '
                   'Return that action inside the required schema, summary '
                   'and steps plan envelope.')
    request_hash = local_plan_request(instruction).fingerprint(profile)
    identity = uuid4().hex
    ledger = BudgetLedger(service.app.root / 'api-operations.sqlite')
    approval = JobApproval(identity, profile.fingerprint, (request_hash,), allow_loopback=True)
    transport = OneLocalRequest(profile)
    gateway = ProviderGateway(ledger, transport=transport)
    before = service.store.identities()
    try:
        reviewed = propose_local_plan(service, gateway, profile, instruction, scope,
            approval=approval, operation_id=identity, cancelled=cancelled, profile_store=store)
    finally:
        if evidence is not None:
            evidence.update(operation_id=identity, model_calls=len(transport.calls),
                            transport_observations=transport.calls,
                            ledger_records=ledger.report(identity))
    require(service.store.identities() == before, 'Proposal review created a job.')
    validate_fixture(reviewed, scope, script)
    rows = ledger.report(identity)
    require(len(rows) == len(transport.calls) == 1
            and rows[0]['state'] == 'complete' and rows[0]['estimate_micros'] == 0
            and rows[0]['request_hash'] == request_hash
            and rows[0]['output_sha256'] == transport.calls[0]['response_sha256'],
            'The actual model response does not match the one-call zero-cost ledger.')
    return reviewed, {'operation_id': identity, 'profile_fingerprint': profile.fingerprint,
        'model': profile.model, 'endpoint': profile.endpoint, 'calls': transport.calls,
        'request_sha256': request_hash, 'response_sha256': rows[0]['output_sha256'],
        'model_calls': 1, 'estimated_micros': 0, 'automatic_retry': False}



def verify_initial_synthesis(calls, voice):
    expected = tuple((voice, LANGUAGE, hashlib.sha256(text.encode('utf-8')).hexdigest())
                     for text in (FIRST, SECOND))
    actual = tuple((call.get('voice'), call.get('language'), call.get('text_sha256'))
                   for call in calls)
    require(actual == expected,
            'The first real speech calls differ from the exact selected voice, language or ordered text.')


def check_plan(plan, script, voice, *, edited=False):
    from carr_library.audio.models import Line
    used = tuple(role for role in plan.roles if role.name in plan.synthesis_roles)
    lines = tuple(event for scene in plan.scenes for event in scene.events if isinstance(event, Line))
    require(plan.original_script == script and plan.input_kind == 'script'
            and plan.output_format == 'wav' and plan.sample_rate == 24000
            and plan.export_stems is True and plan.disk_budget_bytes == BUDGET,
            'The typed plan changed the authored scene or output settings.')
    require(len(used) == 1 and used[0].name == 'Narrator' and used[0].voice == voice
            and used[0].language == LANGUAGE and len(lines) == 2
            and tuple(line.text for line in lines) == (FIRST, EDITED if edited else SECOND),
            'The typed plan changed the selected voice, language or spoken text.')


def open_typed_plan(service, reviewed, scope, script, voice, root, registry, ffmpeg, *,
                    cancelled=lambda: False):
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.ui.audio_studio import StudioController

    validate_fixture(reviewed, scope, script)
    require(not service.store.identities() and not registry.calls, 'Unexpected work before approval.')
    # The fixture was explicitly approved by the operator. Re-review does not
    # issue a second model request and a declined review creates no job.
    reviewed = service.review(reviewed, cancelled=cancelled)
    validate_fixture(reviewed, scope, script)
    require(not service.store.identities(), 'Review silently submitted a job.')
    job = service.submit(reviewed)
    report = service.run(job, cancelled=cancelled)
    require(report.status == 'complete', report.message)
    snapshot = studio_results(service.get(job))
    row = current_studio_result(service, snapshot, 0)
    require(row['rendered'] is False and not registry.calls
            and not list(scope.output_root.iterdir()), 'The editable draft rendered audio.')
    plan = ProductionPlan.from_dict(row['production_plan'])
    check_plan(plan, script, voice)
    studio = StudioController.from_production_plan(service.app.root, plan,
                                                   studio_defaults=row.get('studio_defaults'))
    audio = root / 'audio'
    audio.mkdir()
    studio.configure(output_dir=audio, ffmpeg=ffmpeg)
    saved = studio.save(root / 'editable-project.json')
    reopened = StudioController(private_root=service.app.root, registry=registry,
                                ffmpeg=ffmpeg).open(saved)
    require(reopened.plan() == plan and reopened.script == script,
            'The saved editable project changed its typed plan.')
    return reopened, saved, job, snapshot, row


def verify_render(result, plan, expected_text, audio_root):
    from carr_library.audio.ffmpeg import wav_info

    require(result['status'] == 'complete' and result['source_sha256'] == plan.source_sha256,
            'The render does not belong to the exact typed source.')
    master = Path(result['output']).resolve(strict=True)
    require(master.is_relative_to(audio_root.resolve()) and master.suffix == '.wav',
            'The result escaped its audio destination or changed format.')
    for record in result['files']:
        path = master.parent / record['name']
        require(path.stat().st_size == record['size'] and sha(path) == record['sha256'],
                'An output file differs from its production receipt.')
    info = wav_info(master)
    require(info.frames == result['frames'] and info.frames > 0
            and info.rate == 24000 and info.channels == 2, 'Unexpected real speech geometry.')
    peak = 0
    with wave.open(str(master), 'rb') as stream:
        require(stream.getsampwidth() == 2, 'Expected PCM16 output.')
        while block := stream.readframes(4096):
            samples = array('h')
            samples.frombytes(block)
            if sys.byteorder != 'little':
                samples.byteswap()
            peak = max(peak, max(map(abs, samples), default=0))
    require(0 < peak < 32768 and result['measurements']['clipped'] is False,
            'The real speech is empty or digitally clipped.')
    require(len(result['stems']) == 1, 'The single selected role has an unexpected stem inventory.')
    for stem in result['stems']:
        path = Path(stem).resolve(strict=True)
        require(path.is_relative_to(audio_root.resolve()), 'A stem escaped the restored audio tree.')
        item = wav_info(path)
        require((item.frames, item.rate, item.channels) == (info.frames, info.rate, info.channels),
                'A stem differs from the master geometry.')
    expected_label = 'Narrator (pre-master)' if plan.render_schema_version >= 3 else 'Narrator'
    require(tuple(result['stem_labels'].values()) == (expected_label,),
            'The stem lost its typed role identity.')
    srt = (master.parent / 'subtitles.srt').read_text(encoding='utf-8')
    require(all(text in srt for text in expected_text), 'Subtitles lost the exact source text.')
    timeline = json.loads((master.parent / 'timeline.json').read_text(encoding='utf-8'))
    require([line['role'] for line in timeline['lines']] == ['Narrator', 'Narrator'],
            'The timeline changed the two selected-role lines.')
    return {'run_key': result['run_key'], 'source_sha256': result['source_sha256'],
            'frames': info.frames, 'rate': info.rate, 'channels': info.channels,
            'pcm_sha256': sha(master), 'peak_pcm16': peak, 'files': result['files'],
            'stem_labels': result['stem_labels']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--director-manifest', required=True, type=Path)
    parser.add_argument('--source-root', required=True, type=Path)
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--timeout', type=float, default=600)
    parser.add_argument('--authorize-local-proposal', action='store_true')
    args = parser.parse_args()
    require(args.authorize_local_proposal and 1 <= args.timeout <= 900,
            'Explicitly authorize this one local proposal and a 1..900 second budget.')
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    report = {'status': 'RUNNING', 'model_calls': 0, 'neural_synthesis': 'NOT_RUN', 'phases': [],
              'network_policy': 'Exact Windows executable outbound rules, including the venv base; loopback remains available.',
              'application_origin': 'installed-wheel', 'standard_installed_product': 'NOT_RUN',
              'limitations': ['No human listening or manual review verdict.',
                              'No standard EXE installation, physical devices, NVDA or voice-cloning claim.']}
    started = time.monotonic()
    stop = threading.Event()
    deadline = started + args.timeout
    cancelled = lambda: stop.is_set() or time.monotonic() >= deadline
    previous_signals = {name: signal.signal(name, lambda *_: stop.set())
                        for name in (signal.SIGINT, signal.SIGTERM)}
    registry = None
    manager = None
    director_manifest = None

    def phase(name, **details):
        report['phases'].append({'name': name, 'status': 'PASS', **details})
        write(root / 'result.json', report)
        print(name + ': PASS', flush=True)

    try:
        from carr_library.application import LibraryApp
        from carr_library.assistant import AssistantService, Scope
        from carr_library.assistant.production import LocalProduction
        from carr_library.assistant.studio_handoff import current_studio_result
        from carr_library.audio.backup import backup_project, restore_project
        from carr_library.audio.model_manifest import LocalModelManifest
        from carr_library.providers import ProfileStore, ProviderProfile, ProviderError, ProviderGateway
        from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
        from carr_library.ui.audio_studio import StudioController

        from carr_library.assistant.director_runtime import ManagedDirector
        from carr_library.operations import ResourceBroker, ResourceLimits
        require(sys.platform == 'win32' and sys.version_info[:2] == (3, 11)
                and sys.flags.isolated and sys.dont_write_bytecode,
                'Use the isolated Windows installed application interpreter with -I -B.')
        product = args.source_root.resolve(strict=True)
        installed = Path(sys.prefix).resolve() / 'Lib/site-packages'
        consumers = (LibraryApp, AssistantService, LocalProduction, ProviderGateway, StudioController, ManagedDirector)
        for cls in consumers:
            origin = Path(inspect.getfile(cls)).resolve(strict=True)
            require(origin.is_relative_to(installed / 'carr_library'),
                    'A production import escaped the installed application wheel.')
            source = product / 'src' / origin.relative_to(installed)
            require(source.is_file() and sha(origin) == sha(source),
                    'An installed production module differs from the exact source checkout.')
        require(not any(Path(entry).absolute() == product / 'src' for entry in sys.path if entry),
                'A source import path shadowed the installed application.')
        report['source_commit'] = subprocess.check_output(
            ['git', '-C', str(product), 'rev-parse', 'HEAD'], text=True, timeout=10).strip()
        report['harness_sha256'] = sha(__file__)
        report['production_sha256'] = {cls.__name__: sha(inspect.getfile(cls))
            for cls in consumers}
        report['ffmpeg_sha256'] = sha(args.ffmpeg)
        report['manifest_sha256'] = sha(args.manifest)
        manifest = LocalModelManifest.load(args.manifest, engine='piper')
        inventory = manifest.verify(require_complete=True)
        report['model_inventory'] = manifest.cache_identity()
        app = LibraryApp(root / 'library')
        selected = EngineProfileStore(app.root).register(args.manifest, name='Public Piper qualification')
        registry = ObservedRegistry(configured_voice_registry(app.root, ffmpeg=args.ffmpeg))
        voices = sorted((voice for voice in registry.voices(refresh=True, cancelled=cancelled)
                         if voice.engine == 'local-' + selected.id), key=lambda voice: voice.id)
        require(len(voices) == 3 and all(voice.languages == (LANGUAGE,) for voice in voices),
                'The pinned public three-speaker model inventory changed.')
        voice = voices[0].id
        identity = registry.cache_identity(voice, cancelled=cancelled)
        original = script_for(voice)
        source = root / 'authored-source.txt'
        source.write_text(original, encoding='utf-8', newline='\n')
        source_sha = sha(source)
        # Explicit policy for this newly authored qualification library only.
        # The product UI requires the operator to choose this allowance.
        broker = ResourceBroker.for_app(app.root)
        broker.configure(ResourceLimits(cpu_slots=3, memory_bytes=8 * 1024**3))
        manager = ManagedDirector(app.root, broker=broker)
        registered = manager.register(args.director_manifest, cancelled=cancelled)
        director_manifest = LocalModelManifest.load(args.director_manifest, engine='qwen-local')
        director_inventory = director_manifest.verify(require_complete=True, require_unlinked=True)
        initial_health = manager.start(registered.id, cancelled=cancelled)
        initial_process = manager._process
        require(initial_process is not None and manager.running
                and initial_health['manifest_sha256'] == director_manifest.manifest_sha256,
                'The ordinary manager did not start the exact owned native model.')
        provider = next(item for item in ProfileStore(app.root / 'api-connections.json').profiles()
                        if item.id == 'qwen-' + registered.id)
        require(provider.endpoint == ENDPOINT and provider.model == MODEL_ID,
                'The automatically registered reviewed local connection changed.')
        snapshot = broker.snapshot()
        require(len(snapshot['leases']) == 1 and snapshot['usage']['memory_bytes'] == 8 * 1024**3,
                'The live owned model did not retain its full declared reservation.')
        phase('owned_windows_model_start', health=initial_health, pid=initial_process.pid,
              manifest_sha256=director_manifest.manifest_sha256,
              source_profile=registered.id, declared_resources=snapshot)
        agent_root = root / 'assistant-output'
        agent_root.mkdir()
        scope = Scope(output_root=agent_root, max_bytes=BUDGET)
        service = AssistantService(app, production=LocalProduction(
            app.root, registry=registry, ffmpeg=args.ffmpeg, cancelled=cancelled),
            validation_cancelled=cancelled)
        try:
            propose_fixture(service, scope, original, provider.id, selected_voice=voice,
                            cancelled=lambda: True)
        except (ProviderError, InterruptedError):
            pass
        else:
            raise ValueError('An already-cancelled proposal reached execution.')
        require(not service.store.identities() and not registry.calls and not list(agent_root.iterdir()),
                'Cancelled planning created work.')
        phase('cancel_before_model_dispatch')
        reviewed, model_receipt = propose_fixture(service, scope, original, provider.id,
            selected_voice=voice, cancelled=cancelled, evidence=report)
        report.update(model_receipt)
        phase('actual_qwen_exact_review', authored_source_sha256=source_sha, selected_voice=voice)
        manager.stop()
        released = broker.snapshot()
        require(not manager.running and initial_process.poll() is not None
                and not released['leases'] and released['usage']['memory_bytes'] == 0,
                'The reviewed model must stop and release resources before typed audio execution.')
        phase('owned_model_release_before_execution', exit_code=initial_process.poll(),
              resources=released)
        studio, saved, job, snapshot, row = open_typed_plan(
            service, reviewed, scope, original, voice, root, registry, args.ffmpeg, cancelled=cancelled)
        saved_sha = sha(saved)
        phase('typed_plan_and_editable_project_reload')
        try:
            studio.render(cancelled=lambda: True)
        except InterruptedError:
            pass
        else:
            raise ValueError('An already-cancelled speech render completed.')
        require(not registry.calls and studio.result is None
                and not list(studio.output_dir.rglob('complete.json')),
                'Cancelled speech published a completed render.')
        phase('cancel_before_neural_synthesis')
        report['neural_synthesis'] = 'RUNNING'
        first = studio.render(cancelled=cancelled)
        first_proof = verify_render(first, studio.plan(), (FIRST, SECOND), studio.output_dir)
        verify_initial_synthesis(registry.calls, voice)
        report['neural_synthesis'] = 'PASS'
        phase('actual_piper_two_line_render', **first_proof)
        first_files = {Path(first['output']).parent / item['name']: item['sha256'] for item in first['files']}
        repeat = studio.render(cancelled=cancelled)
        require(verify_render(repeat, studio.plan(), (FIRST, SECOND), studio.output_dir) == first_proof
                and len(registry.calls) == 2 and sha(saved) == saved_sha, 'Warm replay repeated synthesis.')
        phase('completed_render_reuse', synthesis_calls=0)
        edited = script_for(voice, edited=True)
        require(studio.edit_script(edited), 'The explicit one-line Studio edit was rejected.')
        studio.save()
        check_plan(studio.plan(), edited, voice, edited=True)
        changed = studio.render(cancelled=cancelled)
        changed_proof = verify_render(changed, studio.plan(), (FIRST, EDITED), studio.output_dir)
        require(changed['run_key'] != first['run_key'] and len(registry.calls) == 3
                and registry.calls[-1]['voice'] == voice
                and registry.calls[-1]['text_sha256'] == hashlib.sha256(EDITED.encode()).hexdigest(),
                'The selective edit did not synthesize only its changed line.')
        require(all(sha(path) == digest for path, digest in first_files.items())
                and sha(source) == source_sha
                and current_studio_result(service, snapshot, 0) == row,
                'An edit mutated the original proposal, retained source or first render.')
        phase('selective_real_speech_rerender', synthesis_calls=1, **changed_proof)
        archive = root / 'project-backup.zip'
        backup_project(saved, archive, project_dir=studio.output_dir, cancelled=cancelled)
        audio = studio.output_dir
        audio.rename(root / 'detached-original-audio')
        require(not audio.exists(), 'The original audio path is still available.')
        restored = restore_project(archive, root / 'restored', cancelled=cancelled)
        restored_root = (root / 'restored').resolve()
        restored_audio = Path(restored['project_dir']).resolve()
        require(restored_audio.is_relative_to(restored_root)
                and Path(restored['project_file']).resolve().is_relative_to(restored_root),
                'Restoration escaped its new destination.')
        reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=args.ffmpeg).open(
            restored['project_file'])
        require(reopened.plan() == studio.plan() and reopened.output_dir.resolve() == restored_audio,
                'Restoration changed the editable plan or retained the old audio path.')
        recovered = reopened.render(cancelled=cancelled)
        require(verify_render(recovered, reopened.plan(), (FIRST, EDITED), restored_audio) == changed_proof
                and len(registry.calls) == 3 and not audio.exists(),
                'Restoration used the original audio or repeated synthesis.')
        require(manifest.verify(require_complete=True) == inventory
                and registry.cache_identity(voice, cancelled=cancelled) == identity
                and sha(args.manifest) == report['manifest_sha256'] and sha(source) == source_sha,
                'The original source or selected model identity changed.')
        phase('independent_audio_restore', archive_sha256=sha(archive), synthesis_calls=0,
              original_audio_detached=True, restored_output_confined=True)
        restart = manager.start(registered.id, cancelled=cancelled)
        restarted_process = manager._process
        require(restarted_process is not None and restarted_process is not initial_process
                and restart['manifest_sha256'] == initial_health['manifest_sha256'],
                'An explicit restart did not create a new owned model at the same reviewed inventory.')
        manager.stop()
        require(restarted_process.poll() is not None and not manager.running
                and not broker.snapshot()['leases']
                and director_manifest.verify(require_complete=True, require_unlinked=True) == director_inventory,
                'The restarted model did not clean up or changed its original inventory.')
        phase('owned_model_restart_and_final_cleanup', second_pid=restarted_process.pid,
              exit_code=restarted_process.poll(), manifest_unchanged=True)
        report['status'] = 'PASS'
    except Exception as error:
        import traceback
        if report['neural_synthesis'] == 'RUNNING':
            report['neural_synthesis'] = 'FAIL'
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        (root / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
    finally:
        if manager is not None:
            try:
                manager.stop()
                report['owned_model_cleanup'] = 'PASS'
            except Exception as cleanup_error:
                report.update(status='FAIL', owned_model_cleanup='FAIL',
                              cleanup_error=type(cleanup_error).__name__ + ': ' + str(cleanup_error))
                write(root / 'result.json', report)
                raise
        if registry is not None:
            report['actual_synthesis_calls'] = registry.calls
        report['elapsed_seconds'] = time.monotonic() - started
        write(root / 'result.json', report)
        for name, previous in previous_signals.items():
            signal.signal(name, previous)
    print('Real local director to public Piper: PASS', flush=True)


if __name__ == '__main__':
    main()
