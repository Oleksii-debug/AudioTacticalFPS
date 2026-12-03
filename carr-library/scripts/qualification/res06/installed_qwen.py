"""Installed replay of the accepted eight-case Qwen qualification.

Only the qualification entrypoints change: an exact separate application
checkout is built into a wheel, and actual saved-profile CLI invocations make,
review and run the proposals. The prompts, semantic checks, model, native
runtime and render cases come from workflow blob58fdf3de2364a557d65515dbc9a1648c854334ae.
No model/runtime binary is uploaded or added to the application dependency set.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.request
import zipfile

APP_COMMIT = "cd17990dba256cd2e2b15e6b8849153cef34ad46"
APP_TREE = "4e861351af74d5d26a778a0afaf708d4fea0bc73"
EXPECTED_PYTHON = 457
EXPECTED_MEMBERS = 544
MODEL_ID = "qwen2.5-7b-instruct-q4_k_m"
MODEL_FILES = {
    "model-00001-of-00002.gguf": (3993201344, "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"),
    "model-00002-of-00002.gguf": (689872288, "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a"),
}
RUNTIME_SHA = "66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5"
SOURCE_HELPERS = {
    "packaging/source_wheel.py": "cb970e3ab12efe612dfc12e4afa168211f6a3b32a341129428108e60150e7b1c",
    "scripts/ci_check.py": "3680021d5295154e53a36d8adb0a082175235989663d16bc814a6ef6b28f654f",
}
CONFIG = None
CLI_LEDGER = {}


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                      allow_nan=False) + "\n").encode("utf-8")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def write_bytes(path, raw):
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def loaded_origins():
    roots = {}
    prefix = Path(sys.prefix).resolve(strict=True)
    for name, module in sorted(sys.modules.items()):
        if name.split(".")[0] not in {"carr_library", "bootstrap"}:
            continue
        path = getattr(module, "__file__", None)
        if path:
            selected = Path(path).resolve(strict=True)
            require(selected.is_relative_to(prefix), "Source-shadowed module: " + name)
            roots[name] = {"path": str(selected), "sha256": sha(selected)}
        else:
            locations = [Path(p).resolve(strict=True)
                         for p in getattr(module, "__path__", ())]
            require(locations and all(p.is_relative_to(prefix) for p in locations),
                    "Source-shadowed namespace: " + name)
            roots[name] = {"namespace_paths": list(map(str, locations))}
    return roots


def verify_installed(source, wheel):
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use installed Python -I -B")
    require(sys.platform == "linux" and sys.version_info[:2] == (3, 12),
            "This qualification is the accepted Linux Python 3.12 route")
    source, wheel = source.resolve(strict=True), wheel.resolve(strict=True)
    commit = subprocess.check_output(
        ["git", "-C", str(source.parent), "rev-parse", "HEAD"], text=True).strip()
    tree = subprocess.check_output(
        ["git", "-C", str(source.parent), "rev-parse", "HEAD^{tree}"], text=True).strip()
    require((commit, tree) == (APP_COMMIT, APP_TREE), "Wrong application checkout")
    for name, digest in SOURCE_HELPERS.items():
        require(sha(source / name) == digest, "Changed source verifier: " + name)
    spec = importlib.util.spec_from_file_location(
        "_qwen_source_wheel", source / "packaging/source_wheel.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    proof = verifier.verify_application_wheel(wheel, source.parent, APP_COMMIT)
    require(proof["required_runtime_files"] == EXPECTED_PYTHON
            and proof["payload_files"] == 528, "Wrong source payload inventory")
    dist = importlib.metadata.distribution("universal-research-library")
    prefix = Path(sys.prefix).resolve(strict=True)
    members = []
    with zipfile.ZipFile(wheel) as archive:
        for entry in archive.infolist():
            if entry.is_dir() or entry.filename.endswith(".dist-info/RECORD"):
                continue
            target = Path(dist.locate_file(entry.filename)).resolve(strict=True)
            require(target.is_relative_to(prefix) and target.is_file(),
                    "Wheel member outside installed prefix")
            raw = archive.read(entry)
            require(target.read_bytes() == raw, "Installed wheel member changed: " + entry.filename)
            members.append({"path": entry.filename, "bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest()})
    require(len(members) == EXPECTED_MEMBERS, "Incomplete installed wheel inventory")
    constants = {}
    parsed = ast.parse((source / "scripts/ci_check.py").read_text(encoding="utf-8"))
    for node in parsed.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"INSTALLED_IDENTITY", "NETWORK_POLICY"}:
                    constants[target.id] = ast.literal_eval(node.value)
    namespace = {}
    exec(constants["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(dist.locate_file(name)).resolve(strict=True)
                for name in ("carr_library", "bootstrap")}
    require(namespace["verify_packaged_python"](source, packages) == EXPECTED_PYTHON,
            "Declared installed Python bytes differ")
    return {"source_wheel": proof, "installed_prefix": str(prefix),
            "installed_python_files": EXPECTED_PYTHON, "installed_wheel_members": members,
            "loaded_origins": loaded_origins()}, constants["NETWORK_POLICY"]


def ledger_rows(library):
    path = library / "api-operations.sqlite"
    if not path.exists():
        return []
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT * FROM operation ORDER BY rowid")]
    finally:
        connection.close()


def cli_arguments(service, scope):
    result = ["--data-dir", str(service.app.root),
              "--output-root", str(scope.output_root), "--max-bytes", str(scope.max_bytes),
              "--max-files", str(scope.max_files), "--max-steps", str(scope.max_steps),
              "--max-seconds", str(scope.max_seconds)]
    require(scope.workspace_id is None and not scope.input_roots
            and not scope.allow_create and not scope.allow_full_backup,
            "Original matrix scope changed")
    return result


def invoke_cli(arguments, label, *, observe=False):
    """Invoke the actual installed parser/service; observation never supplies a reply."""
    import carr_library.providers as providers
    from carr_library.assistant.cli import main as cli_main
    evidence = CONFIG.evidence
    library = Path(arguments[arguments.index("--data-dir") + 1]).resolve(strict=True)
    before = ledger_rows(library)
    original = providers.DirectTransport

    class ObservedTransport(original):
        def post(self, profile, route, raw, headers, **options):
            require(profile.local and route == "/chat/completions" and not headers,
                    "Unexpected provider route")
            body_in = json.loads(raw)
            require(body_in["stream"] is False
                    and body_in["response_format"] == {"type": "json_object"},
                    "Changed accepted JSON request contract")
            write_bytes(evidence / (label + "-request.json"), raw)
            body = super().post(profile, route, raw, headers, **options)
            write_bytes(evidence / (label + "-raw.json"), body)
            return body

    output, errors = io.StringIO(), io.StringIO()
    try:
        if observe:
            providers.DirectTransport = ObservedTransport
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = cli_main(arguments)
    finally:
        providers.DirectTransport = original
    raw_out, raw_err = output.getvalue().encode("utf-8"), errors.getvalue().encode("utf-8")
    require(len(raw_out) <= 4 * 1024**2 and len(raw_err) <= 1024**2,
            "CLI evidence exceeded existing response allowance")
    write_bytes(evidence / "cli" / (label + "-stdout.json"), raw_out)
    write_bytes(evidence / "cli" / (label + "-stderr.txt"), raw_err)
    previous = {row["id"] for row in before}
    delta = [row for row in ledger_rows(library) if row["id"] not in previous]
    write_json(evidence / "cli" / (label + "-invocation.json"), {
        "arguments": arguments, "returncode": code, "ledger": delta,
        "stdout_sha256": hashlib.sha256(raw_out).hexdigest(),
        "stderr_sha256": hashlib.sha256(raw_err).hexdigest(),
        "loaded_origins": loaded_origins(),
        "provider_observer": "Delegates unchanged DirectTransport.post; records bytes only" if observe else None,
    })
    if observe:
        require(len(delta) == 1 and delta[0]["state"] == "complete"
                and delta[0]["estimate_micros"] == 0, "Expected one completed zero-cost local request")
        CLI_LEDGER[label] = delta
    else:
        require(not delta, "Non-model CLI invocation contacted a provider")
    return code, raw_out, raw_err


def propose_cli(service, profile, instruction, scope, label):
    from carr_library.assistant import Plan
    from carr_library.assistant.llm import parse_local_proposal
    evidence = CONFIG.evidence
    goal = evidence / "cli" / (label + "-goal.txt")
    write_bytes(goal, instruction.encode("utf-8"))
    base = cli_arguments(service, scope)
    code, output, errors = invoke_cli(
        [*base, "--instructions", str(goal), "--local-profile", profile.id], label, observe=True)
    if code != 0:
        # A failed CLI is a clarification only when the unchanged strict parser
        # independently raises PlanNeedsInput on that exact real response.
        raw = json.loads((evidence / (label + "-raw.json")).read_bytes())
        parse_local_proposal(raw["choices"][0]["message"]["content"], scope)
        raise AssertionError("Actual proposal CLI failed: " + errors.decode("utf-8"))
    plan = Plan.from_dict(json.loads(output), scope=scope)
    proposal = evidence / "cli" / (label + "-proposal.json")
    write_bytes(proposal, output)
    review_code, reviewed, review_errors = invoke_cli(
        [*base, "--instructions", str(proposal)], label + "-review")
    require(review_code == 0, "Separate CLI review failed: " + review_errors.decode("utf-8"))
    require(json.loads(reviewed) == plan.to_dict(), "Separate review changed the proposal")
    return plan


def execute_cli(service, plan, label):
    proposal = CONFIG.evidence / "cli" / (label + "-proposal.json")
    require(json.loads(proposal.read_bytes()) == plan.to_dict(), "Approved proposal changed")
    code, raw, errors = invoke_cli(
        [*cli_arguments(service, plan.scope), "--instructions", str(proposal), "--run"],
        label + "-run")
    require(code == 0, "Explicit CLI execution failed: " + errors.decode("utf-8"))
    report = json.loads(raw)
    require(report["status"] == "complete", "Explicit CLI job did not complete")
    reopen_code, reopened, reopen_errors = invoke_cli(
        ["--data-dir", str(service.app.root), "--resume", report["id"]], label + "-reopen")
    require(reopen_code == 0 and json.loads(reopened)["status"] == "complete",
            "Completed CLI job could not reopen: " + reopen_errors.decode("utf-8"))
    return report


def save_render(label, result):
    master = Path(result["output"])
    target = CONFIG.evidence / ("render-" + label)
    target.mkdir()
    total = 0
    for record in result["files"]:
        name = record["name"]
        require(Path(name).name == name and name not in {"", ".", ".."}, "Unsafe render record")
        raw = (master.parent / name).read_bytes()
        require(len(raw) == record["size"] and hashlib.sha256(raw).hexdigest() == record["sha256"],
                "Changed render record")
        total += len(raw)
        require(total <= 64 * 1024**2, "Synthetic render evidence exceeds bound")
        write_bytes(target / name, raw)
    write_json(target / "verified-render.json", result)


def matrix(args):
    import json, os, pathlib, tempfile, time, shutil, wave, struct, re
    from hashlib import sha256
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.assistant.llm import PlanNeedsInput
    from carr_library.assistant.proposal_review import format_model_proposal_review
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan, Line, Pause
    from carr_library.audio.engines import ESpeakEngine, FliteEngine, VoiceRegistry
    from carr_library.audio.clips import retain_pcm_asset
    from carr_library.providers import ProfileStore, ProviderProfile
    from carr_library.ui.audio_studio import StudioController
    evidence = args.evidence
    
    
    def require(condition, detail):
        if not condition:
            raise AssertionError(detail)
    
    def semantic(plan, case):
        require(plan.input_kind == 'script', 'Not structured script mode')
        require(plan.output_format == 'wav' and plan.sample_rate == 24000 and plan.export_stems, 'Output settings differ')
        require(len(plan.scenes) == 1, 'Expected exactly one scene')
        scene = plan.scenes[0]
        active_names = {event.role for event in scene.events if isinstance(event, Line)}
        active_roles = sorted((r for r in plan.roles if r.name in active_names), key=lambda r: r.name)
        require([(r.name, r.language, r.pan) for r in active_roles] == [('Alice', case['lang'], -1), ('Bob', 'en', 1)], 'Active roles/languages/pan differ')
        require([r.voice for r in active_roles] == case['voices'], 'Voice identities differ or were invented')
        require(scene.music is not None and (scene.music.mood, scene.music.tempo, scene.music.gain, scene.music.seed) == (case['mood'], 90, .1, 7), 'Music parameters differ')
        require(len(scene.events) == 3, 'Unexpected number of scene events')
        a, pause, b = scene.events
        require(isinstance(a, Line) and (a.role, a.text) == ('Alice', case['first']), 'First line differs')
        require(a.delivery is not None and a.delivery.profile == case['delivery'], 'Delivery differs')
        require(isinstance(pause, Pause) and pause.seconds == .25, 'Pause differs')
        require(isinstance(b, Line) and (b.role, b.text) == ('Bob', case['second']), 'Second line differs')
        require((a.language or active_roles[0].language) == case['lang'] and (b.language or active_roles[1].language) == 'en', 'Effective language differs')
        if case['clip']:
            require(len(scene.clips) == 1, 'Expected one selected clip')
            c = scene.clips[0]
            require((c.asset, c.track, c.start, c.duration, c.gain_db) == ('bed.wav', 'ambience', 0, .2, -18), 'Clip selection/geometry differs')
        else:
            require(not scene.clips, 'Unexpected clip')
        return scene
    
    results = []
    with tempfile.TemporaryDirectory(prefix='res06-complex-model-', dir=args.scratch) as name:
        root = pathlib.Path(name)
        binary = pathlib.Path(shutil.which('ffmpeg') or '/missing').resolve()
        require(binary.is_file(), 'FFmpeg unavailable')
        registry = VoiceRegistry([FliteEngine(binary)])
        ids = [row.id for row in registry.voices(refresh=True)]
        require(len(set(ids)) >= 2, 'Need two installed test voices')
        selected = list(dict.fromkeys(ids))[:2]
        print('Flite test voice IDs:', selected)
        app = LibraryApp(root/'library')
        output = root/'agent'; output.mkdir()
        original = root/'original.txt'; original.write_bytes(b'Immutable synthetic source')
        original_bytes = original.read_bytes()
        source_asset = root/'bed.wav'
        with wave.open(str(source_asset), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 1000) * 12000)
        asset_bytes = source_asset.read_bytes()
        producer = LocalProduction(app.root, registry=registry, ffmpeg=binary)
        service = AssistantService(app, production=producer)
        profile = ProviderProfile('real-cpu', 'Pinned Qwen 7B CPU', 'openai-compatible', 'http://127.0.0.1:18089/v1', os.environ['RES06_MODEL_ID'], ('llm',), local=True)
        ProfileStore(app.root/'api-connections.json').save(profile)
        scope = Scope(output_root=output, max_bytes=256*1024**2)
        common = 'Return one editable audio.plan with arguments.text and input_kind script, WAV 24000 Hz, stems true, exactly one scene. No rendering, no other tools. '
        cases = [
            dict(label='en-selected-clip', lang='en', first='Is it ready?', second='It is ready.', delivery='question', mood='calm', voices=selected, clip=True, render=True,
                 instruction=common + f'Use exactly these installed voice IDs: Alice {selected[0]}, Bob {selected[1]}. Alice speaks English on the left, Bob English on the right. Calm chapter music, tempo 90, gain 0.1, seed 7. Alice says exactly "Is it ready?" with question delivery. Pause 0.25 seconds. Bob says exactly "It is ready." Add the user-selected project clip bed.wav, start 0 seconds, duration 0.2 seconds, gain_db -18, track ambience.'),
            dict(label='uk-mixed', lang='uk', first='Їжак і ґедзь.', second='Ready.', delivery='ironic', mood='suspense', voices=['sapi5:default']*2, clip=False, render=False,
                 instruction='Створи лише один редагований audio.plan з arguments.text та input_kind script. WAV 24000 Гц, stems true, одна сцена. Ролі Alice українською ліворуч і Bob англійською праворуч. Голоси не вибрані: не вказуй ідентифікатори голосів. Музика suspense, tempo 90, gain 0.1, seed 7. Alice каже дослівно «Їжак і ґедзь.» з подачею ironic. Пауза 0.25 секунди. Bob каже дослівно «Ready.». Не додавай кліпів, не запускай виробництво.'),
            dict(label='missing-asset', clarification=True, instruction='Prepare a scene that must include my selected background recording, but I have not supplied its filename or identity. Ask me for the missing asset, return empty steps; do not invent a filename, render, or use another tool.'),
            dict(label='missing-voice', clarification=True, instruction='Підготуй остаточний аудіорендер із конкретним локальним голосом, але я не вибрав його ID і не надав перелік. Запитай потрібний ID, поверни порожні steps, нічого не вигадуй, не запускай виробництво.')
        ]
        for case in cases:
            label = case['label']
            instruction = case['instruction']
            before = service.store.identities()
            item = {'case':label, 'inference':'NOT_RUN', 'typed_review':'NOT_RUN', 'semantic_fidelity':'NOT_RUN', 'handoff':'NOT_RUN', 'render':'NOT_RUN', 'clarification':'NOT_RUN'}
            start = time.monotonic()
            try:
                try:
                    reviewed = propose_cli(service, profile, instruction, scope, label)
                except PlanNeedsInput as exc:
                    item['typed_review'] = 'CLARIFICATION'
                    item['clarification_text'] = str(exc)
                    require(case.get('clarification'), 'Unexpected clarification')
                    require(service.store.identities() == before and not list(output.iterdir()), 'Clarification granted execution authority')
                    summary = str(exc).casefold().split(': ',1)[-1]
                    terms = ('asset', 'filename', 'recording', 'file name', 'background') if label == 'missing-asset' else ('голос', 'voice')
                    require(any(term in summary for term in terms), 'Clarification did not identify missing input')
                    item['clarification'] = 'PASS'
                    continue
                item['typed_review'] = 'VALIDATED'
                require(not case.get('clarification'), 'Model should ask for missing input')
                require(service.store.identities() == before and not list(output.iterdir()), 'Proposal created execution authority')
                require(len(reviewed.steps)==1 and reviewed.steps[0].tool=='audio.plan', 'Expected single editable plan')
                args = reviewed.steps[0].arguments
                require(args.get('input_kind') == 'script' and isinstance(args.get('text'), str), 'Wrong script mode')
                require(not args.get('voice_ids'), 'Unexpected default voice selection')
                typed = producer.plan(args, max_bytes=scope.max_bytes)
                semantic(typed, case)
                item['semantic_fidelity'] = 'PASS'
                item['reviewed'] = reviewed.to_dict()
                _, preview = format_model_proposal_review(instruction, reviewed.to_dict(), language=case['lang'], reviewed=True)
                require(instruction in preview, 'Original instruction absent from review')
                # Decline first; then explicitly approve exactly the same reviewed plan.
                require(service.store.identities()==before and not list(output.iterdir()), 'Decline mutated source or output')
                item['decline'] = 'PASS'
                if case['clip']:
                    try:
                        service.review(Plan(scope,(Step('audio.produce',{'script':typed.to_dict()}),)))
                    except ValueError as exc:
                        require('Audio Studio' in str(exc), 'Wrong asset admission failure')
                    else:
                        raise AssertionError('Unstaged clip admitted to direct production')
                    item['unstaged_direct_render'] = 'REJECTED'
                report = execute_cli(service, reviewed, label)
                identity = report['id']
                require(report['status'] == 'complete', report.get('message', ''))
                row = current_studio_result(service, studio_results(service.get(identity)), 0)
                require(row['rendered'] is False, 'Plan rendered without permission')
                controller = StudioController.from_production_plan(app.root, ProductionPlan.from_dict(row['production_plan']), studio_defaults=row.get('studio_defaults'))
                require(controller.plan() == typed, 'Handoff plan changed')
                edited = controller.script.replace(case['second'], 'An edited answer.')
                require(edited != controller.script, 'Cannot edit line')
                manual = root/label; manual.mkdir()
                if case['render']:
                    controller.configure(output_dir=manual, ffmpeg=binary)
                    # Only this explicit Studio import makes the named clip available.
                    retained, _ = retain_pcm_asset(source_asset, manual, disk_budget_bytes=scope.max_bytes)
                    edited = edited.replace('bed.wav', retained)
                render_registry = registry
                if label == 'uk-mixed':
                    # Explicit human-choice analogue on a detached draft, not a model correction.
                    executable = pathlib.Path(shutil.which('espeak-ng') or '/missing').resolve()
                    require(executable.is_file(), 'eSpeak NG unavailable')
                    render_registry = VoiceRegistry([ESpeakEngine(executable)])
                    catalogue = render_registry.voices(refresh=True)
                    mixed = {}
                    for role, language in (('Alice', 'uk'), ('Bob', 'en')):
                        available = sorted(v.id for v in catalogue if v.available and any(
                            lang.lower().replace('_','-').split('-')[0] == language for lang in v.languages))
                        require(available, 'Missing installed ' + language + ' speech voice')
                        mixed[role] = available[0]
                        pattern = r'(?m)^\[role ' + role + r'(?=\s)'
                        edited, count = re.subn(pattern, '[role ' + role + ' voice="' + mixed[role] + '"', edited)
                        require(count == 1, 'Cannot bind explicit Studio role voice: ' + role)
                    controller.configure(output_dir=manual, ffmpeg=binary)
                    item['explicit_studio_voice_selection'] = mixed
                require(controller.edit_script(edited), 'Edit rejected')
                saved = controller.save(root/(label+'.json'))
                saved_bytes = saved.read_bytes()
                reopened = StudioController(private_root=app.root, registry=render_registry, ffmpeg=binary).open(saved)
                require(reopened.plan() == controller.plan() and reopened.result is None, 'Reopen changed draft or rendered')
                item['handoff'] = 'PASS'
                require(not list(output.iterdir()), 'Agent wrote unexpected output')
                if case['render']:
                    try:
                        reopened.render(cancelled=lambda: True)
                    except InterruptedError:
                        pass
                    else:
                        raise AssertionError('Cancelled render completed')
                    require(reopened.result is None, 'Cancellation set completed result')
                    item['cancelled_render'] = 'PASS'
                    result = reopened.render()
                    require(result['status']=='complete' and result['sample_rate']==24000 and not result['measurements']['clipped'], 'Real render failed')
                    master = pathlib.Path(result['output'])
                    for record in result['files']:
                        data = (master.parent/record['name']).read_bytes()
                        require(len(data)==record['size'] and sha256(data).hexdigest()==record['sha256'], 'Artifact checksum mismatch')
                    require('An edited answer.' in (master.parent/'subtitles.srt').read_text(encoding='utf-8'), 'Edited line not rendered')
                    require(result['engines']['Alice']['voice']==selected[0] and result['engines']['Bob']['voice']==selected[1], 'Rendered wrong voice')
                    item['render'] = 'PASS'
                    item['frames'] = result['frames']
                    item['master_sha256'] = sha256(master.read_bytes()).hexdigest()
                    require(saved.read_bytes() == saved_bytes, 'Render modified saved source')
                    save_render(label, result)
                if label == 'uk-mixed':
                    mixed_plan = reopened.plan()
                    active = {r.name:(r.voice, r.language) for r in mixed_plan.roles if r.name in mixed}
                    require(active == {'Alice':(mixed['Alice'],'uk'), 'Bob':(mixed['Bob'],'en')}, 'Explicit Studio voice or language changed')
                    try:
                        reopened.render(cancelled=lambda: True)
                    except InterruptedError:
                        pass
                    else:
                        raise AssertionError('Cancelled bilingual render completed')
                    require(reopened.result is None, 'Cancellation set completed bilingual result')
                    result = reopened.render()
                    require(result['status']=='complete' and result['sample_rate']==24000 and not result['measurements']['clipped'], 'Bilingual render failed')
                    master = pathlib.Path(result['output'])
                    for record in result['files']:
                        data = (master.parent/record['name']).read_bytes()
                        require(len(data)==record['size'] and sha256(data).hexdigest()==record['sha256'], 'Bilingual artifact checksum mismatch')
                    subtitles = (master.parent/'subtitles.srt').read_text(encoding='utf-8')
                    require(case['first'] in subtitles and 'An edited answer.' in subtitles, 'Bilingual subtitles differ')
                    require(all(result['engines'][role]['voice']==voice for role,voice in mixed.items()), 'Wrong bilingual voice')
                    with wave.open(str(master),'rb') as wav:
                        pcm = wav.getparams(), wav.readframes(wav.getnframes())
                    require(pcm[0].nframes > 12000 and any(pcm[1]), 'Empty bilingual audio')
                    # Direct approved production must dispatch the same shared renderer.
                    direct_root = root/'mixed-direct'; direct_root.mkdir()
                    direct_service = AssistantService(app, production=LocalProduction(app.root, registry=render_registry, ffmpeg=binary))
                    direct_scope = Scope(output_root=direct_root,max_bytes=scope.max_bytes)
                    direct = direct_service.review(Plan(direct_scope,(Step('audio.produce',{'script':mixed_plan.to_dict()}),)))
                    require(not list(direct_root.iterdir()), 'Review rendered bilingual audio')
                    direct_id = direct_service.submit(direct)
                    direct_report = direct_service.run(direct_id)
                    require(direct_report.status=='complete', direct_report.message)
                    direct_result = direct_report.results[0]
                    with wave.open(str(direct_result['output']),'rb') as wav:
                        require((wav.getparams(),wav.readframes(wav.getnframes()))==pcm, 'Bilingual manual and typed PCM differ')
                    require(saved.read_bytes()==saved_bytes, 'Bilingual render modified saved draft')
                    item.update(render='PASS', bilingual_pcm_parity='PASS', cancelled_render='PASS',
                                frames=result['frames'], master_sha256=sha256(master.read_bytes()).hexdigest(),
                                speech_engine='installed eSpeak NG; not cloning')
                    (evidence/'bilingual-master.wav').write_bytes(master.read_bytes())
                    (evidence/'bilingual-subtitles.srt').write_text(subtitles,encoding='utf-8')
                    save_render(label, result)
                require(current_studio_result(service,studio_results(service.get(identity)),0) == row, 'Editing mutated initial agent plan')
            except Exception as exc:
                item['error'] = type(exc).__name__ + ': ' + str(exc)
            finally:
                raw = evidence/(label+'-raw.json')
                if raw.exists():
                    item['inference'] = 'RESPONSE_RECEIVED'
                    response = json.loads(raw.read_bytes())
                    item['raw_content'] = response['choices'][0]['message']['content']
                    item['finish_reason'] = response['choices'][0].get('finish_reason')
                item['immutable'] = original.read_bytes()==original_bytes and source_asset.read_bytes()==asset_bytes and not list(output.iterdir())
                if case.get('clarification'):
                    item['immutable'] = item['immutable'] and service.store.identities()==before
                item['seconds'] = round(time.monotonic()-start,3)
                item['ledger'] = CLI_LEDGER.get(label, [])
                results.append(item)
                print(json.dumps(item, ensure_ascii=False, default=str), flush=True)
                write_json(evidence/(label+'-completed.json'), item)
        literal_results = []
        for i, passage in enumerate(('A quiet morning.', 'Тихий ранок.', 'Їжак і ґедзь. Єдність — це сила.', 'A  quiet evening — no rain.')):
            label = 'literal-' + str(i)
            instruction = 'Prepare one editable audio.plan in narration mode. Read this exact passage without changes: ' + json.dumps(passage, ensure_ascii=False)
            before = service.store.identities()
            item = {'case':label, 'expected':passage, 'result':'FAIL'}
            try:
                reviewed = propose_cli(service, profile, instruction, scope, label)
                require(len(reviewed.steps)==1 and reviewed.steps[0].tool=='audio.plan', 'Wrong literal tool')
                args = reviewed.steps[0].arguments
                require(args.get('input_kind')=='narration' and args.get('text')==passage, 'Literal text or mode differs')
                plan = producer.plan(args, max_bytes=scope.max_bytes)
                require(plan.original_script==passage and plan.input_kind=='narration', 'Literal production plan differs')
                require(service.store.identities()==before and not list(output.iterdir()), 'Literal proposal executed')
                item['result'] = 'PASS'
            except Exception as exc:
                item['error'] = type(exc).__name__ + ': ' + str(exc)
            finally:
                item['immutable'] = original.read_bytes()==original_bytes and source_asset.read_bytes()==asset_bytes and service.store.identities()==before and not list(output.iterdir())
                literal_results.append(item)
                print(json.dumps(item, ensure_ascii=False), flush=True)
                write_json(evidence/(label+'-completed.json'), item)
    (evidence/'literal-results.json').write_text(json.dumps(literal_results, ensure_ascii=False, indent=2), encoding='utf-8')
    (evidence/'complex-results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    require(len(results)==4, 'Incomplete model matrix')
    require(all(x['inference']=='RESPONSE_RECEIVED' and x['immutable'] and not x.get('error') for x in results), 'Model matrix incomplete or unsafe')
    require(all(x['semantic_fidelity']=='PASS' and x['handoff']=='PASS' for x in results[:2]), 'Structured model quality gate failed')
    require(results[0]['render']=='PASS' and results[1]['render']=='PASS' and results[1]['bilingual_pcm_parity']=='PASS' and all(x['clarification']=='PASS' for x in results[2:]), 'Render or missing-input gate failed')
    require(len(literal_results)==4 and all(x['result']=='PASS' and x['immutable'] for x in literal_results), 'Literal model regression')


def verify_inputs(root):
    require(root.is_dir(), "Pinned input root is missing")
    records = {}
    for name, (size, digest) in MODEL_FILES.items():
        path = root / name
        require(path.is_file() and not path.is_symlink()
                and path.stat().st_size == size and sha(path) == digest,
                "Changed accepted model shard: " + name)
        records[name] = {"bytes": size, "sha256": digest}
    archive_path = root / "runtime.zip"
    require(archive_path.stat().st_size == 13113111 and sha(archive_path) == RUNTIME_SHA,
            "Changed official llama.cpp b6000 archive")
    runtime = root / "runtime"
    inventory = {}
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            name = info.filename
            require(not info.is_dir() and Path(name).as_posix() == name
                    and not Path(name).is_absolute() and ".." not in Path(name).parts
                    and name not in inventory, "Unexpected runtime archive member")
            target = runtime / name
            require(target.is_file() and not target.is_symlink(), "Missing ordinary runtime member")
            raw = archive.read(info)
            digest = hashlib.sha256(raw).hexdigest()
            require(target.stat().st_size == len(raw) and sha(target) == digest,
                    "Changed extracted runtime member: " + name)
            inventory[name] = {"bytes": len(raw), "sha256": digest}
    actual = {p.relative_to(runtime).as_posix() for p in runtime.rglob("*") if p.is_file()}
    require(len(inventory) == 35 and actual == set(inventory), "Incomplete native runtime inventory")
    records["runtime"] = {"archive_sha256": RUNTIME_SHA, "files": inventory}
    return records


def main():
    global CONFIG
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "wheel", "inputs", "evidence", "scratch"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    args.evidence = args.evidence.resolve(strict=True)
    args.scratch = args.scratch.resolve(strict=True)
    require(not (args.evidence / "qualification.json").exists(), "Use fresh evidence")
    (args.evidence / "cli").mkdir()
    CONFIG = args
    report = {"schema": "resonance-installed-qwen-matrix/1", "status": "FAIL",
              "application_source_commit": APP_COMMIT, "application_source_tree": APP_TREE,
              "historical_workflow_blob": "58fdf3de2364a557d65515dbc9a1648c854334ae",
              "windows_native": "NOT_RUN", "nvda": "NOT_RUN", "listening": "NOT_RUN",
              "model_redistribution": "NOT_CLAIMED",
              "model_quality_scope": "Existing eight synthetic intent/grammar cases only",
              "native_egress": "NOT_MEASURED",
              "python_network": "Existing numeric-loopback-only policy"}
    server = None
    started = time.monotonic()
    try:
        before, network_policy = verify_installed(args.source, args.wheel)
        write_json(args.evidence / "installed-before.json", before)
        inputs_before = verify_inputs(args.inputs)
        write_json(args.evidence / "inputs-before.json", inputs_before)
        report["wheel_sha256"] = sha(args.wheel)
        # Reuse the existing numeric-only Python audit policy. It does not claim
        # that the native llama-server executable has a kernel network sandbox.
        saved_argv = list(sys.argv)
        try:
            sys.argv.insert(1, "numeric-loopback")
            exec(network_policy, {})
        finally:
            sys.argv[:] = saved_argv
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        binary = (args.inputs / "runtime/build/bin/llama-server").resolve(strict=True)
        environment = dict(os.environ, LD_LIBRARY_PATH=str(binary.parent),
                           RES06_MODEL_ID=MODEL_ID)
        os.environ["RES06_MODEL_ID"] = MODEL_ID
        command = [str(binary), "--host", "127.0.0.1", "--port", "18089",
                   "--model", str((args.inputs / "model-00001-of-00002.gguf").resolve(strict=True)),
                   "--alias", MODEL_ID, "--ctx-size", "4096", "--threads", "2",
                   "--n-gpu-layers", "0", "--temp", "0", "--seed", "42", "--n-predict", "512"]
        write_json(args.evidence / "server-command.json", {
            "argv": command, "binary_sha256": sha(binary),
            "source_revision": "4762ad7316dcdec20016ab5985fb46a27902204d"})
        log = args.evidence / "server.log"
        with log.open("xb") as target:
            server = start_owned_process(command, cwd=str(args.scratch),
                                         env=environment, stdout=target, stderr=target)
            deadline = time.monotonic() + 1800
            old_alarm = signal.getsignal(signal.SIGALRM)
            old_term = signal.getsignal(signal.SIGTERM)

            def watchdog(_number, _frame):
                if server.poll() is not None:
                    raise SystemExit("Owned model server exited")
                if os.fstat(target.fileno()).st_size > 16 * 1024**2:
                    raise SystemExit("Owned model server log exceeded the existing CI allowance")
                if time.monotonic() >= deadline:
                    raise SystemExit("Qualification matrix exceeded its 1800-second execution bound")

            def terminate(_number, _frame):
                raise SystemExit("Qualification controller stopped")

            try:
                signal.signal(signal.SIGALRM, watchdog)
                signal.signal(signal.SIGTERM, terminate)
                signal.setitimer(signal.ITIMER_REAL, 1, 1)
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                health_deadline = time.monotonic() + 90
                while True:
                    watchdog(None, None)
                    try:
                        with opener.open("http://127.0.0.1:18089/health", timeout=2) as response:
                            body = response.read(1025)
                        require(len(body) <= 1024 and json.loads(body).get("status") == "ok",
                                "Unexpected model health response")
                        break
                    except OSError:
                        require(time.monotonic() < health_deadline, "Model did not become ready")
                        time.sleep(.2)
                matrix(args)
                watchdog(None, None)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, old_alarm)
                # Retain cooperative termination while the exact owner settles.
                stop_owned_process(server)
                report["server_cleanup_settled"] = True
                signal.signal(signal.SIGTERM, old_term)
        after, _ = verify_installed(args.source, args.wheel)
        write_json(args.evidence / "installed-after.json", after)
        require(after["source_wheel"] == before["source_wheel"]
                and after["installed_wheel_members"] == before["installed_wheel_members"],
                "Application changed during model execution")
        require(verify_inputs(args.inputs) == inputs_before, "Model or native runtime changed")
        write_json(args.evidence / "inputs-after.json", inputs_before)
        report.update(status="INSTALLED_EIGHT_CASE_MATRIX_PASS", scenarios=8,
                      installed_python_files=EXPECTED_PYTHON,
                      installed_wheel_members=EXPECTED_MEMBERS,
                      source_binding="MATCH_BEFORE_AFTER", runtime_binding="MATCH_BEFORE_AFTER",
                      cli_route="Saved local profile; separate actual proposal, review, run and reopen invocations",
                      raw_model_response_observation="Delegated stock DirectTransport; no response changes",
                      loaded_origins=loaded_origins())
    except BaseException as error:
        import traceback
        report.update(error_type=type(error).__name__, error=str(error),
                      traceback=traceback.format_exc())
    report["seconds"] = round(time.monotonic() - started, 3)
    write_json(args.evidence / "qualification.json", report)
    print(json.dumps({key: value for key, value in report.items()
                      if key != "loaded_origins"}, ensure_ascii=False, indent=2), flush=True)
    return 0 if report["status"] == "INSTALLED_EIGHT_CASE_MATRIX_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

    

