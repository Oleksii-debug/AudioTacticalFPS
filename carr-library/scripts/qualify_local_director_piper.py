"""One real local Qwen proposal -> editable Studio -> real public Piper PCM.

Only authored synthetic text and a newly created test library are used. The
workflow provisions pinned public assets before applying its numeric-loopback
Python network policy. No synthetic speech or model-response fallback exists.
"""
from __future__ import annotations

import argparse
from array import array
import base64
import hashlib
import inspect
import json
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from uuid import uuid4
import wave

from qualify_piper_studio import ObservedRegistry, sha, write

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


def validate_fixture(reviewed, scope, script, *, tool='audio.plan'):
    """The test operator authorizes this exact draft, never arbitrary model work."""
    from carr_library.assistant import Plan
    require(tool in ('audio.plan', 'audio.produce'), 'Unsupported fixture authorization.')
    require(isinstance(reviewed, Plan) and reviewed.scope == scope
            and len(reviewed.steps) == 1 and reviewed.steps[0].tool == tool,
            'Only one exact editable audio.plan is authorized.' if tool == 'audio.plan'
            else 'Only one exact direct audio.produce is authorized.')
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
                    cancelled=lambda: False, evidence=None, tool='audio.plan'):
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
    require(tool in ('audio.plan', 'audio.produce'), 'Unsupported fixture authorization.')
    action = ('Create exactly one editable audio.plan and no other action. Do not render or change any text, '
              if tool == 'audio.plan' else
              'The operator explicitly requests direct local production, not an editable draft. '
              'Propose exactly one audio.produce and no other action. Do not execute it or change any text, ')
    instruction = ('The operator has selected the verified local Piper voice ID '
                   + json.dumps(selected_voice, ensure_ascii=False)
                   + ' for the Narrator role, language uk-UA. No voice selection is missing. '
                   + action + 'accents, punctuation, newlines, '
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
    validate_fixture(reviewed, scope, script, tool=tool)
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
    """Independently verify the complete intentionally dry, two-line fixture."""
    from carr_library.audio.models import Line, Pause, Role

    require(script == script_for(voice, edited=edited)
            and plan.original_script == script and plan.input_kind == 'script'
            and plan.title == TITLE and plan.output_format == 'wav'
            and plan.sample_rate == 24000 and plan.export_stems is True
            and plan.disk_budget_bytes == BUDGET,
            'The typed plan changed the authored scene or output settings.')
    require(plan.roles == (Role('Narrator', voice=voice, language=LANGUAGE,
                                pan=0.0, rate=0, pitch=0, volume=1.0, effects=()),),
            'The typed plan changed the selected voice, language or role controls.')
    require(len(plan.scenes) == 1 and not plan.markers
            and not plan.master_effects and plan.master_mix == 1.0,
            'The typed plan changed the chapter count, markers or master processing.')
    scene = plan.scenes[0]
    require(scene.title == 'Бібліотека' and scene.music is None
            and not scene.clips and scene.minimum_duration == 0.0,
            'The typed plan changed the chapter, background, clips or minimum duration.')
    require(tuple(type(event) for event in scene.events) == (Line, Pause, Line),
            'The typed plan changed the event sequence.')
    first, pause, second = scene.events
    require(pause.seconds == 0.1,
            'The typed plan changed the explicit pause duration.')
    for line, expected in zip((first, second), (FIRST, EDITED if edited else SECOND), strict=True):
        require(line.role == 'Narrator' and line.text == expected and not line.literal
                and line.source_start is None and line.source_end is None
                and line.selected_take is None and line.delivery is None
                and line.language is None,
                'The typed plan changed the spoken text, line role or delivery controls.')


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


def verify_fixture_subtitles(srt, timeline, plan, expected_text, info):
    """Bind the two measured cues and explicit pause to the reviewed dry scene."""
    from carr_library.audio.production import _srt_document

    require(isinstance(timeline, dict)
            and timeline.get('source_sha256') == plan.source_sha256
            and type(timeline.get('sample_rate')) is int
            and timeline['sample_rate'] == info.rate,
            'The timeline changed the source or sample rate.')
    lines = timeline.get('lines')
    require(isinstance(lines, list) and len(lines) == len(expected_text) == 2,
            'The timeline changed the cue count.')
    for line, expected in zip(lines, expected_text, strict=True):
        require(isinstance(line, dict) and line.get('role') == 'Narrator'
                and line.get('text') == expected,
                'The timeline changed the ordered role or source text.')
        start, end = line.get('start_frame'), line.get('end_frame')
        require(type(start) is int and type(end) is int
                and 0 <= start < end <= info.frames,
                'The timeline has an invalid measured cue interval.')
    first, second = lines
    require(first['start_frame'] == 0
            and second['end_frame'] == info.frames
            and second['start_frame'] - first['end_frame'] == round(info.rate * 0.1),
            'The measured timeline lost its exact scene boundaries or explicit 100 ms pause.')
    require(srt == _srt_document(lines, info.rate),
            'Subtitles differ from the ordered measured timeline.')

    return lines


def verify_fixture_pcm(path, lines, *, silent_pause=False):
    """Check actual samples, not merely a plausible dry-scene timeline."""
    first, second = lines
    intervals = [(line['start_frame'], line['end_frame'], True) for line in lines]
    if silent_pause:
        # The role stem is assembled before mastering, using exact PCM silence.
        intervals.insert(1, (first['end_frame'], second['start_frame'], False))
    with wave.open(str(path), 'rb') as stream:
        frame_bytes = stream.getnchannels() * stream.getsampwidth()
        for start, end, spoken in intervals:
            stream.setpos(start)
            remaining = end - start
            nonzero = False
            while remaining:
                count = min(remaining, 4096)
                block = stream.readframes(count)
                require(len(block) == count * frame_bytes,
                        'The measured PCM interval is truncated.')
                nonzero = nonzero or any(block)
                remaining -= count
            require(nonzero == spoken,
                    'A measured speech interval is silent or the dry role pause contains audio.')


def verify_render(result, plan, expected_text, audio_root):
    from carr_library.audio.ffmpeg import wav_info

    require(result['status'] == 'complete' and result['source_sha256'] == plan.source_sha256,
            'The render does not belong to the exact typed source.')
    raw_master = Path(result['output'])
    require(not raw_master.is_symlink(), 'The master output is a symbolic link.')
    master = raw_master.resolve(strict=True)
    require(master.is_relative_to(audio_root.resolve()) and master.name == 'master.wav',
            'The result escaped its audio destination or changed format.')
    records = result['files']
    require(isinstance(records, list) and bool(records), 'Missing production receipt inventory.')
    names = set()
    for record in records:
        name = record.get('name') if isinstance(record, dict) else None
        require(isinstance(name, str) and name not in ('', '.', '..')
                and Path(name).name == name and '/' not in name and '\\' not in name
                and ':' not in name and name not in names,
                'Invalid or duplicate production receipt name.')
        names.add(name)
        path = master.parent / name
        require(not path.is_symlink() and path.is_file() and path.resolve().parent == master.parent
                and type(record.get('size')) is int and path.stat().st_size == record['size']
                and sha(path) == record.get('sha256'),
                'An output file differs from its production receipt.')
    require({master.name, 'subtitles.srt', 'timeline.json'} <= names,
            'Production receipt inventory omits a required output.')
    info = wav_info(master)
    require(type(result.get('frames')) is int and info.frames == result['frames'] and info.frames > 0
            and type(result.get('sample_rate')) is int and result['sample_rate'] == info.rate
            and type(result.get('duration_seconds')) in (int, float)
            and result['duration_seconds'] == info.frames / info.rate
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
        raw_stem = Path(stem)
        require(not raw_stem.is_symlink(), 'The stem output is a symbolic link.')
        path = raw_stem.resolve(strict=True)
        require(path.parent == master.parent and path.name in names and path != master,
                'A stem escaped the restored audio tree or its production receipt is missing.')
        item = wav_info(path)
        require((item.frames, item.rate, item.channels) == (info.frames, info.rate, info.channels),
                'A stem differs from the master geometry.')
    expected_label = 'Narrator (pre-master)' if plan.render_schema_version >= 3 else 'Narrator'
    require(result['stem_labels'] == {path.name: expected_label},
            'The stem lost its typed role identity.')
    srt = (master.parent / 'subtitles.srt').read_text(encoding='utf-8')
    timeline = json.loads((master.parent / 'timeline.json').read_text(encoding='utf-8'))
    lines = verify_fixture_subtitles(srt, timeline, plan, expected_text, info)
    verify_fixture_pcm(master, lines)
    verify_fixture_pcm(path, lines, silent_pause=True)
    return {'run_key': result['run_key'], 'source_sha256': result['source_sha256'],
            'frames': info.frames, 'rate': info.rate, 'channels': info.channels,
            'pcm_sha256': sha(master), 'peak_pcm16': peak, 'files': result['files'],
            'stem_labels': result['stem_labels']}


def verify_direct_receipt(actual, scope, plan):
    """Bind the direct journal to the exact reviewed plan and renderer marker."""
    from math import isfinite
    from carr_library.audio.jobs import verified_reader
    from carr_library.audio.models import digest

    raw = Path(actual['output'])
    master = raw.resolve(strict=True)
    require(not raw.is_symlink() and raw == master and master.is_file()
            and master.is_relative_to(scope.output_root.resolve(strict=True))
            and master.name == 'master.wav',
            'Direct output escaped its approved destination or changed format.')
    with verified_reader(master.parent / 'complete.json') as stream:
        marker = json.load(stream)
    duration = actual['duration_seconds']
    marker_duration = marker['duration_seconds']
    require(type(duration) in (float, int) and isfinite(duration) and duration > 0
            and type(marker_duration) in (float, int)
            and duration == marker_duration,
            'Direct job and shared renderer disagree on duration.')
    require(marker['status'] == 'complete' and marker['output_name'] == master.name
            and actual['run_key'] == marker['run_key']
            and actual['source_sha256'] == marker['source_sha256'] == plan.source_sha256
            and actual['input_kind'] == marker['input_kind'] == plan.input_kind
            and marker['plan_sha256'] == digest(plan.to_dict()),
            'Direct job and shared renderer disagree on reviewed plan or output identity.')
    files, artifacts = marker['files'], actual['artifacts']
    require(isinstance(files, list) and isinstance(artifacts, list) and bool(files)
            and all(isinstance(item, dict) and type(item.get('size')) is int
                    and item['size'] > 0 for item in files + artifacts),
            'Invalid direct renderer receipt inventory.')
    expected = {(str(master.parent / item['name']), item['size'], item['sha256'])
                for item in files}
    observed = {(item['path'], item['size'], item['sha256']) for item in artifacts}
    require(expected == observed and len(expected) == len(artifacts) == len(files),
            'Direct job did not retain the complete renderer receipt.')
    return {**marker, 'output': str(master),
            'stems': [str(master.parent / name) for name in marker['stem_names']]}


def run_direct_fixture(service, scope, reviewed, script, voice, registry, expected_plan, *,
                       cancelled=lambda: False):
    """Separate explicit approval of the real direct route; do not call Studio.render."""
    validate_fixture(reviewed, scope, script, tool='audio.produce')
    before_jobs = service.store.identities()
    before_calls = len(registry.calls)
    require(not list(scope.output_root.iterdir()), 'Direct output directory is not empty.')
    reviewed = service.review(reviewed, cancelled=cancelled)
    validate_fixture(reviewed, scope, script, tool='audio.produce')
    typed = service.production.plan(dict(reviewed.steps[0].arguments),
                                    max_bytes=scope.max_bytes, cancelled=cancelled)
    check_plan(typed, script, voice)
    require(typed == expected_plan, 'Manual and direct routes disagree on the typed plan.')
    require(service.store.identities() == before_jobs and len(registry.calls) == before_calls
            and not list(scope.output_root.iterdir()), 'Direct review executed work.')
    # This qualification call is reached only after explicit operator authorization.
    job = service.submit(reviewed)
    require(len(registry.calls) == before_calls and not list(scope.output_root.iterdir()),
            'Direct submission synthesized before dispatch.')
    report = service.run(job, cancelled=cancelled)
    require(report.status == 'complete' and report.completed == report.total == 1
            and len(report.results) == 1, 'Direct production failed: ' + report.message)
    row = report.results[0]
    result = verify_direct_receipt(row, scope, typed)
    proof = verify_render(result, typed, (FIRST, SECOND), scope.output_root)
    verify_initial_synthesis(registry.calls[before_calls:], voice)
    persisted = service.get(job)
    require(persisted.status == 'complete' and persisted.results == report.results,
            'Direct completed receipt did not survive reopen.')
    replay = service.run(job, cancelled=cancelled)
    require(replay.status == 'complete' and replay.results == report.results
            and len(registry.calls) == before_calls + 2,
            'Direct completed replay repeated synthesis or changed its receipt.')
    return {'job_id': job, 'artifact_receipts': row['artifacts'],
            'synthesis_calls': 2, 'replay_synthesis_calls': 0, **proof}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--timeout', type=float, default=600)
    parser.add_argument('--authorize-local-proposal', action='store_true')
    parser.add_argument('--authorize-direct-production', action='store_true')
    args = parser.parse_args()
    require(args.authorize_local_proposal and args.authorize_direct_production
            and 1 <= args.timeout <= 900,
            'Explicitly authorize both local proposals, direct production and a 1..900 second budget.')
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    report = {'status': 'RUNNING', 'model_calls': 0, 'neural_synthesis': 'NOT_RUN',
              'direct_neural_synthesis': 'NOT_RUN', 'direct_proposal': {}, 'phases': [],
              'network_policy': 'Existing Python numeric-loopback policy; not kernel network isolation.',
              'limitations': ['No human listening or manual review verdict.',
                              'No installed application, physical devices, NVDA or voice-cloning claim.']}
    started = time.monotonic()
    stop = threading.Event()
    deadline = started + args.timeout
    cancelled = lambda: stop.is_set() or time.monotonic() >= deadline
    previous_signals = {name: signal.signal(name, lambda *_: stop.set())
                        for name in (signal.SIGINT, signal.SIGTERM)}
    registry = None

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

        product = Path(__file__).resolve().parents[1]
        for cls in (LibraryApp, AssistantService, LocalProduction, ProviderGateway, StudioController):
            require(Path(inspect.getfile(cls)).resolve().is_relative_to(product / 'src'),
                    'A production import escaped the exact source checkout.')
        report['source_commit'] = subprocess.check_output(
            ['git', '-C', str(product), 'rev-parse', 'HEAD'], text=True, timeout=10).strip()
        report['harness_sha256'] = sha(__file__)
        report['production_sha256'] = {cls.__name__: sha(inspect.getfile(cls))
            for cls in (LibraryApp, AssistantService, LocalProduction, ProviderGateway, StudioController)}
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
        provider = ProviderProfile('public-qwen', 'Pinned public Qwen', 'openai-compatible',
                                   ENDPOINT, MODEL_ID, ('llm',), local=True)
        ProfileStore(app.root / 'api-connections.json').save(provider)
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
        original_typed = studio.plan()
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
        backup_project(saved, archive, project_dir=studio.output_dir, cancelled=cancelled,
                       content_cancelled=cancelled)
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
        retained_saved_sha = sha(saved)
        direct_before_calls = len(registry.calls)
        direct_reviewed, direct_receipt = propose_fixture(service, scope, original, provider.id,
            selected_voice=voice, cancelled=cancelled, evidence=report['direct_proposal'],
            tool='audio.produce')
        report['direct_proposal'].update(direct_receipt)
        require(len(registry.calls) == direct_before_calls and not list(agent_root.iterdir()),
                'Direct model review started synthesis or output publication.')
        phase('actual_qwen_direct_review', selected_voice=voice)
        report['direct_neural_synthesis'] = 'RUNNING'
        direct = run_direct_fixture(service, scope, direct_reviewed, original, voice, registry,
                                    original_typed, cancelled=cancelled)
        require(sha(saved) == retained_saved_sha and sha(source) == source_sha
                and current_studio_result(service, snapshot, 0) == row
                and manifest.verify(require_complete=True) == inventory
                and registry.cache_identity(voice, cancelled=cancelled) == identity
                and sha(args.manifest) == report['manifest_sha256'],
                'Direct production mutated the earlier editable result, source or model identity.')
        report['direct_neural_synthesis'] = 'PASS'
        phase('actual_direct_piper_and_verified_replay', **direct)
        report['status'] = 'PASS'
    except Exception as error:
        import traceback
        if report['neural_synthesis'] == 'RUNNING':
            report['neural_synthesis'] = 'FAIL'
        if report['direct_neural_synthesis'] == 'RUNNING':
            report['direct_neural_synthesis'] = 'FAIL'
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        (root / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
    finally:
        if registry is not None:
            report['actual_synthesis_calls'] = registry.calls
        report['elapsed_seconds'] = time.monotonic() - started
        write(root / 'result.json', report)
        for name, previous in previous_signals.items():
            signal.signal(name, previous)
    print('Real local director to public Piper: PASS', flush=True)


if __name__ == '__main__':
    main()
