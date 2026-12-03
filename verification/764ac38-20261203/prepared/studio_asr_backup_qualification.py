"""Qualify one preserved generated Studio master through the installed ASR service.

Default invocation prints a plan and starts no process. --run uses one owned
qualification child; the normal product service owns the actual ASR worker.
Only the explicit destination and evidence directories are written.
"""
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys
import time
import traceback
import wave

COMMIT = '1ae9cb1008afbf042a3078fa4ed6913f61d381e7'
PIPER_COMMIT = '640b0d7c30dbd33ead7c583a6c2b2ae923225bbc'
RUN_KEY = 'a130cf9c4832143ef13cf5dacb906d19135e2c1adfcc69a4757ac5e661472bb4'
WHEEL_SHA = '46f5c0445904e58a1bf85e571660d4e4c9b0258f67d856a128df5212ea7c9bb3'
RUNTIME_SHA = '79ee60765db14cd1f089cf2342419db6d05eb6c62864572a1e03b810af1f1d91'
MODEL_SHA = 'bfc82ad305e4477e2875c71540278fbeca6876db2c17a07904b47d844ce12205'
MASTER_SHA = 'dc638d3343460388e42a1c3eed7ef422306f8df5387562a7d7103883755322e6'
RENDER = 'restored/project/audio/renders/' + RUN_KEY + '/'
INPUT_PINS = {
    'authored-scene.txt': '514cd0670f7479ade21e4dce2d5963aeb09c47bcae66e50a69516bc500cda4f5',
    'result.json': '1b9f89368762fa21366cfd51aa84282b7ea614dfc08a86c7facbba1d5c064310',
    'restored/project/audio/plan-' + RUN_KEY + '.json': 'c1cc0ba58942b05f091bee0a2813e745b7918c3e33fbeefdf84e41fc13afdcf0',
    RENDER + 'complete.json': '8b1a0157fdcbfd1f66d9399222cdf9a3527de5b1c96dccf58ea04318042defbf',
    RENDER + 'timeline.json': '48364ef22cc977ee63893399762bff64ddbd3d94f1223bcfbd6eb2bc5dadb322',
    RENDER + 'master.wav': MASTER_SHA,
}
FORMATS = ('txt', 'srt', 'vtt', 'json')
FIELDS = ('protocol', 'run_id', 'completion_sha256', 'job_config_sha256',
          'runtime_manifest_sha256', 'model_sha256', 'input_count',
          'output_count', 'output_settings', 'outputs')


def read_regular(path, limit=8 * 1024**2):
    info = path.lstat()
    assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    assert info.st_size <= limit
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    assert len(data) == info.st_size and len(data) <= limit
    return data


def digest(path):
    return sha256(read_regular(path, 64 * 1024**2)).hexdigest()


def save(path, value):
    from carr_library.audio.jobs import atomic_json
    atomic_json(path, value)


def binding(args):
    import carr_library
    import bootstrap
    assert subprocess.check_output(
        ['git', '--no-replace-objects', '-C', str(args.source), 'rev-parse', 'HEAD'],
        text=True).strip() == COMMIT
    assert digest(args.wheel) == WHEEL_SHA
    selected = {name: Path(module.__file__).resolve().parent for name, module in
                (('carr_library', carr_library), ('bootstrap', bootstrap))}
    assert all(path.is_relative_to(Path(sys.prefix)) for path in selected.values())
    checker = runpy.run_path(str(args.source / 'carr-library/scripts/ci_check.py'))
    namespace = {}
    exec(checker['INSTALLED_IDENTITY'], namespace)
    assert namespace['verify_packaged_python'](args.source / 'carr-library', selected) == 454
    return {name: str(path) for name, path in selected.items()}


def inspect_piper(production):
    captured = {name: read_regular(production / name) for name in INPUT_PINS}
    assert {name: sha256(raw).hexdigest() for name, raw in captured.items()} == INPUT_PINS
    original = captured['authored-scene.txt'].decode('utf-8')
    prior = json.loads(captured['result.json'])
    plan = json.loads(captured['restored/project/audio/plan-' + RUN_KEY + '.json'])
    complete = json.loads(captured[RENDER + 'complete.json'])
    timeline = json.loads(captured[RENDER + 'timeline.json'])
    assert prior['status'] == 'PASS' and prior['source_commit'] == PIPER_COMMIT
    assert plan['original_script'] == original
    assert complete['status'] == 'complete' and complete['run_key'] == RUN_KEY
    assert complete['source_sha256'] == timeline['source_sha256'] == INPUT_PINS['authored-scene.txt']
    files = {row['name']: row for row in complete['files']}
    assert files['master.wav']['sha256'] == MASTER_SHA
    assert files['master.wav']['size'] == len(captured[RENDER + 'master.wav']) == 1693402
    assert files['timeline.json']['sha256'] == INPUT_PINS[RENDER + 'timeline.json']
    lines = timeline['lines']
    assert [row['role'] for row in lines] == ['Lada', 'Mykyta', 'Tetiana', 'Reader']
    authored = [event for scene in plan['scenes'] for event in scene['events']
                if event['kind'] == 'line']
    assert len(authored) == len(lines) == 4
    roles = {row['name']: row for row in plan['roles']}
    for index, (event, line) in enumerate(zip(authored, lines)):
        assert (event['id'], event['role'], event['text']) == (
            line['event_id'], line['role'], line['text'])
        assert roles[line['role']]['language'] == ('uk-UA' if index < 3 else 'en')
        engine = complete['engines'][line['role']]
        assert engine['engine'] == ('piper' if index < 3 else 'flite')
        if index < 3:
            assert engine['speaker_id'] == index
    with wave.open(str(production / RENDER / 'master.wav'), 'rb') as audio:
        assert (audio.getnchannels(), audio.getframerate(), audio.getnframes(),
                audio.getsampwidth()) == (2, 24000, 423322, 2)
    assert complete['frames'] == 423322 and timeline['sample_rate'] == 24000
    reference = '\n'.join(row['text'] for row in lines)
    assert '\u0301' in reference
    return captured, lines, reference


def same_completion(live, historical):
    from carr_library.audio.models import canonical
    assert historical['historical'] is True
    assert historical['runtime_current_verified'] is False
    assert canonical({key: live[key] for key in FIELDS}) == canonical(
        {key: historical[key] for key in FIELDS})


def verify_exports(exports, identity, completed):
    from carr_library.audio.models import canonical
    from carr_library.transcription_state import relative_path
    receipt = json.loads(read_regular(exports / 'transcription-export.json'))
    expected = dict(schema='carr-transcription-export/1', job_id=identity,
                    historical=True, runtime_current_verified=False,
                    **{key: completed[key] for key in (
                        'protocol', 'run_id', 'completion_sha256', 'job_config_sha256',
                        'runtime_manifest_sha256', 'model_sha256', 'outputs')})
    assert canonical(receipt) == canonical(expected)
    outputs = completed['outputs']
    assert len(outputs) == 4 and {row['format'] for row in outputs} == set(FORMATS)
    assert len({row['path'] for row in outputs}) == 4
    transcript = None
    for row in outputs:
        assert row['source_indexes'] == [0]
        path = exports / 'files'
        path = path.joinpath(*relative_path(row['path']).parts)
        raw = read_regular(path)
        assert len(raw) == row['bytes'] and sha256(raw).hexdigest() == row['sha256']
        if row['format'] == 'json':
            transcript = json.loads(raw)
    assert isinstance(transcript, dict) and type(transcript['text']) is str
    return transcript



def job_bindings(job, definition, completed):
    """Bind retained inputs and raw accepted records at one current job root."""
    from carr_library.transcription_state import relative_path
    assert job.resolve() == job and stat.S_ISDIR(job.lstat().st_mode)
    records = {}
    for name in ('job.json', 'job_config.json', 'job_status.json',
                 'execution.json', 'logs/completion-v1.json'):
        raw = read_regular(job / name)
        records[name] = {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
        if name == 'job.json':
            assert json.loads(raw) == definition
    assert records['job_config.json']['sha256'] == completed['job_config_sha256']
    assert records['logs/completion-v1.json']['sha256'] == completed['completion_sha256']
    inputs = {}
    for row in definition['inputs']:
        path = job.joinpath(*relative_path(row['path']).parts)
        raw = read_regular(path, 64 * 1024**2)
        measured = {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
        assert measured == {key: row[key] for key in ('bytes', 'sha256')}
        inputs[row['path']] = measured
    assert len(inputs) == len(definition['inputs']) == 1
    return {'raw_records': records, 'owned_inputs': inputs}


def recover_completed_library(root, identity, completed, definition, cancelled):
    """Use the actual complete backup, then read/export with old paths absent."""
    from carr_library.application import LibraryApp
    from carr_library.audio.jobs import publish_noreplace
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from carr_library.transcription_exports import export_results
    from carr_library.transcription_service import TranscriptionService
    assert root.resolve() == root and stat.S_ISDIR(root.lstat().st_mode)
    library, originals = root / 'library', root / 'piper-inputs'
    backup, restored = root / 'complete-library-backup', root / 'restored-library'
    detached_library = root / 'detached-original-library'
    detached_inputs = root / 'detached-original-piper-inputs'
    exports = root / 'restored-exports'
    for path in (backup, restored, detached_library, detached_inputs, exports):
        assert path.parent == root and not os.path.lexists(path)
    identities = {}
    for path in (library, originals):
        info = path.lstat()
        assert path.resolve() == path and stat.S_ISDIR(info.st_mode)
        identities[path.name] = (info.st_dev, info.st_ino)
    assert definition['source_provenance'][0]['path'] == str(originals / RENDER / 'master.wav')
    copied_inputs = inspect_piper(originals)[0]
    before = job_bindings(library / 'transcription-jobs' / identity, definition, completed)
    manifest_sha = create_backup(LibraryApp(library), backup, cancelled=cancelled)
    verify_backup(backup, manifest_sha, cancelled=cancelled)
    assert digest(backup / 'manifest.json') == manifest_sha
    assert job_bindings(library / 'transcription-jobs' / identity, definition, completed) == before
    # Only newly created, owned test directories are detached. The donor is never moved.
    publish_noreplace(library, detached_library, cancelled=cancelled)
    publish_noreplace(originals, detached_inputs, cancelled=cancelled)
    assert not os.path.lexists(library) and not os.path.lexists(originals)
    for name, path in (('library', detached_library), ('piper-inputs', detached_inputs)):
        info = path.lstat()
        assert stat.S_ISDIR(info.st_mode) and (info.st_dev, info.st_ino) == identities[name]
    assert inspect_piper(detached_inputs)[0] == copied_inputs
    assert job_bindings(detached_library / 'transcription-jobs' / identity, definition, completed) == before
    assert restore_backup(backup, restored, manifest_sha, cancelled=cancelled) == restored
    restored_app = LibraryApp(restored)
    assert restored_app.root == restored
    service = TranscriptionService(restored_app.root)
    assert service.definition(identity, cancelled=cancelled) == definition
    historical = service.completed(identity, cancelled=cancelled)
    same_completion(completed, historical)
    assert Path(historical['job_root']) == restored / 'transcription-jobs' / identity
    assert Path(historical['results_root']).is_relative_to(restored / 'transcription-jobs' / identity / 'results')
    assert job_bindings(restored / 'transcription-jobs' / identity, definition, completed) == before
    exported = export_results(service, identity, exports, formats=FORMATS, cancelled=cancelled)
    assert exported['status'] == 'complete' and exported['files'] == 4
    assert exported['job_id'] == identity and exported['completion_sha256'] == completed['completion_sha256']
    assert exported['historical'] is True and exported['runtime_current_verified'] is False
    verify_exports(exports, identity, completed)
    assert read_regular(exports / 'transcription-export.json') == read_regular(root / 'exports/transcription-export.json')
    from carr_library.transcription_state import relative_path
    for row in completed['outputs']:
        parts = relative_path(row['path']).parts
        assert read_regular(exports.joinpath('files', *parts)) == read_regular(root.joinpath('exports', 'files', *parts))
    assert not os.path.lexists(library) and not os.path.lexists(originals)
    assert job_bindings(restored / 'transcription-jobs' / identity, definition, completed) == before
    assert job_bindings(detached_library / 'transcription-jobs' / identity, definition, completed) == before
    assert inspect_piper(detached_inputs)[0] == copied_inputs
    verify_backup(backup, manifest_sha, cancelled=cancelled)
    report = dict(status='PASS', manifest_sha256=manifest_sha, job_id=identity,
        backup='complete-library-backup', restored='restored-library', exports='restored-exports',
        original_library_path_absent=True, original_input_copy_path_absent=True,
        historical=True, runtime_current_verified=False, inference_reexecuted=False,
        job_bindings=before, exported_files=4,
        export_receipt_sha256=digest(exports / 'transcription-export.json'))
    save(root / 'backup-recovery.json', report)
    save(root / 'restored-completion.json', historical)
    return report


def worker(args):
    from carr_library.application import LibraryApp
    from carr_library.audio.models import canonical
    from carr_library.transcription_exports import export_results
    from carr_library.transcription_quality import review_recognized_words
    from carr_library.transcription_receipt import DEFAULT_SETTINGS
    from carr_library.transcription_service import TranscriptionService, review_runtime
    root = args.destination / 'workflow'
    root.mkdir(exist_ok=False)
    report = dict(status='RUNNING', source_commit=COMMIT, acoustic_quality='NOT_QUALIFIED',
                  reference_status='SYNTHESIS_PROMPT_NOT_LISTENED_GROUND_TRUTH',
                  windows='NOT_RUN', nvda='NOT_RUN', speaker_attribution='NOT_RUN')
    save(root / 'worker-result.json', report)
    try:
        report['installed_origins'] = binding(args)
        captured, lines, raw_reference = inspect_piper(args.production)
        originals = root / 'piper-inputs'
        for name, raw in captured.items():
            output = originals / name
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(raw)
        (root / 'authored-reference-raw.txt').write_bytes(raw_reference.encode('utf-8'))
        comparison_reference = raw_reference.replace('\u0301', '')
        (root / 'comparison-reference.txt').write_bytes(comparison_reference.encode('utf-8'))
        settings = dict(DEFAULT_SETTINGS, model='small', language='auto', multilingual=True,
                        vad_filter=False, output_txt=True, output_srt=True,
                        output_vtt=True, output_json=True)
        runtime = review_runtime(args.runtime_manifest, settings, expected_sha256=RUNTIME_SHA)
        assert runtime.model_sha256 == MODEL_SHA
        library = root / 'library'
        app = LibraryApp(library)
        assert app.root == library
        service = TranscriptionService(app.root)
        cancelled = lambda: (args.destination / 'cancel.flag').exists()
        identity = service.prepare([originals / RENDER / 'master.wav'],
            args.runtime_manifest, settings, title='Preserved Studio master: Small multilingual',
            expected_manifest_sha256=RUNTIME_SHA, cancelled=cancelled)
        definition = service.definition(identity)
        assert definition['settings'] == settings
        assert len(definition['inputs']) == 1
        assert definition['inputs'][0]['sha256'] == MASTER_SHA
        assert definition['model_sha256'] == MODEL_SHA
        assert definition['runtime_manifest_sha256'] == RUNTIME_SHA
        definition_hash = sha256(canonical(definition).encode('utf-8')).hexdigest()
        save(root / 'prepared-definition.json', definition)
        report.update(job_id=identity, job_definition_sha256=definition_hash,
                      settings=settings, progress=[], input_sha256=MASTER_SHA)
        save(root / 'worker-result.json', report)

        def progress(done, total, state):
            row = {'done': done, 'total': total, 'state': state}
            if not report['progress'] or report['progress'][-1] != row:
                report['progress'].append(row)
                save(root / 'worker-result.json', report)
                print(json.dumps(row), flush=True)

        completed = service.run(identity, args.runtime_manifest, cancelled=cancelled,
            progress=progress, timeout=600, expected_definition_sha256=definition_hash)
        assert completed['runtime_current_verified'] is True
        assert completed['runtime_manifest_sha256'] == RUNTIME_SHA
        assert completed['model_sha256'] == MODEL_SHA
        assert completed['input_count'] == 1 and completed['output_count'] == 4
        save(root / 'accepted-completion.json', completed)
        historical = service.completed(identity)
        same_completion(completed, historical)
        save(root / 'historical-completion.json', historical)
        exported = export_results(service, identity, root / 'exports', formats=FORMATS)
        assert exported['status'] == 'complete' and exported['files'] == 4
        assert exported['job_id'] == identity
        assert exported['completion_sha256'] == completed['completion_sha256']
        assert exported['historical'] is True and exported['runtime_current_verified'] is False
        transcript = verify_exports(root / 'exports', identity, completed)
        raw_recognition = transcript['text']
        (root / 'recognized-text-unchanged.txt').write_bytes(raw_recognition.encode('utf-8'))
        comparison = review_recognized_words(comparison_reference, raw_recognition)
        save(root / 'prompt-comparison.json', {
            'reference_status': report['reference_status'], 'acoustic_quality': 'NOT_QUALIFIED',
            'raw_reference': raw_reference, 'comparison_reference': comparison_reference,
            'reference_transform': 'Remove U+0301 only from authored reference; all raw text retained.',
            'removed_reference_stress_marks': raw_reference.count('\u0301'),
            'recognized_text': raw_recognition, 'recognition_transform': 'NONE',
            'comparison': comparison})
        recovery = recover_completed_library(root, identity, completed, definition, cancelled)
        assert inspect_piper(args.production)[0] == captured
        assert binding(args) == report['installed_origins']
        runtime.manifest.verify(require_complete=True, require_unlinked=True)
        report.update(status='PASS', exported_files=4, backup_recovery=recovery,
                      raw_reference_sha256=sha256(raw_reference.encode()).hexdigest(),
                      raw_recognition_sha256=sha256(raw_recognition.encode()).hexdigest(),
                      prompt_comparison=comparison, detected_language=transcript.get('detected_language'),
                      selected_language=transcript.get('selected_language'),
                      asr_segments=len(transcript.get('segments', [])), piper_role_lines=lines,
                      completion_sha256=completed['completion_sha256'],
                      export_receipt_sha256=digest(root / 'exports/transcription-export.json'))
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__,
                      error=str(error), traceback=traceback.format_exc())
        raise
    finally:
        save(root / 'worker-result.json', report)


def preserve(destination, evidence):
    """Preserve only this completed/failed operation, after its child is stopped."""
    files = {}
    size = 0
    for path in destination.rglob('*'):
        info = path.lstat()
        assert stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        if path.is_file():
            size += info.st_size
            assert size <= 64 * 1024**2
            files[path.relative_to(destination).as_posix()] = {
                'bytes': info.st_size, 'sha256': digest(path)}
    output = evidence / 'artifacts'
    shutil.copytree(destination, output)
    for name, row in files.items():
        assert (output / name).stat().st_size == row['bytes']
        assert digest(output / name) == row['sha256']
    save(evidence / 'artifact-inventory.json', {'files': files, 'bytes': size})
    shutil.copyfile(__file__, evidence / 'qualify.py')


def run(args):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    from carr_library.library_backup import verify_backup
    from carr_library.transcription_state import relative_path
    from carr_library.transcription_service import TranscriptionService, review_runtime
    from carr_library.transcription_receipt import DEFAULT_SETTINGS
    origins = binding(args)
    before, _lines, _reference = inspect_piper(args.production)
    runtime = review_runtime(args.runtime_manifest,
        dict(DEFAULT_SETTINGS, model='small', language='auto', multilingual=True),
        expected_sha256=RUNTIME_SHA)
    assert runtime.model_sha256 == MODEL_SHA
    args.destination.mkdir(parents=True, exist_ok=False)
    args.evidence_dir.mkdir(parents=True, exist_ok=False)
    scratch = args.destination / 'temporary'
    scratch.mkdir()
    command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()), '--worker']
    for name in ('source', 'production', 'runtime_manifest', 'wheel', 'destination', 'evidence_dir'):
        command.extend(['--' + name.replace('_', '-'), str(getattr(args, name))])
    environment = {key: value for key, value in os.environ.items()
                   if key not in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'PYTHONINSPECT')}
    environment.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', TMPDIR=str(scratch),
                       HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', ORT_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1')
    receipt = dict(status='RUNNING', source_commit=COMMIT, piper_source_commit=PIPER_COMMIT,
        wheel_sha256=WHEEL_SHA, installed_python_files=454, installed_origins=origins,
        runtime_manifest_sha256=RUNTIME_SHA, model_sha256=MODEL_SHA,
        original_input_hashes=INPUT_PINS, command=command, harness_sha256=digest(Path(__file__)),
        acoustic_quality='NOT_QUALIFIED', reference_status='SYNTHESIS_PROMPT_NOT_LISTENED_GROUND_TRUTH',
        windows='NOT_RUN', nvda='NOT_RUN', system_network_isolation='NOT_RUN')
    save(args.destination / 'qualification.json', receipt)
    save(args.evidence_dir / 'qualification.json', receipt)
    process, result, failure = None, None, None
    started = time.monotonic()
    with (args.destination / 'stdout.log').open('w+b') as out, (args.destination / 'stderr.log').open('w+b') as err:
        try:
            process = start_owned_process(command, cwd=args.source / 'carr-library',
                                          env=environment, stdout=out, stderr=err)
            while process.poll() is None:
                if time.monotonic() - started > 660:
                    raise TimeoutError('Cross-workflow qualification exceeded its outer deadline.')
                if max(os.fstat(out.fileno()).st_size, os.fstat(err.fileno()).st_size) > 8 * 1024**2:
                    raise RuntimeError('Cross-workflow diagnostic byte budget exceeded.')
                time.sleep(.1)
            result = process.wait()
            assert max(os.fstat(out.fileno()).st_size, os.fstat(err.fileno()).st_size) <= 8 * 1024**2
        except BaseException as error:
            failure = error
            (args.destination / 'cancel.flag').write_bytes(b'')
            if process is not None:
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if process is not None:
                stop_owned_process(process)
    try:
        assert failure is None, repr(failure)
        assert result == 0, result
        root = args.destination / 'workflow'
        child = json.loads(read_regular(root / 'worker-result.json'))
        assert child['status'] == 'PASS'
        completed = json.loads(read_regular(root / 'accepted-completion.json'))
        assert not os.path.lexists(root / 'library') and not os.path.lexists(root / 'piper-inputs')
        recovery = json.loads(read_regular(root / 'backup-recovery.json'))
        assert recovery == child['backup_recovery'] and recovery['status'] == 'PASS'
        assert (recovery['backup'], recovery['restored'], recovery['exports']) == (
            'complete-library-backup', 'restored-library', 'restored-exports')
        assert recovery['job_id'] == child['job_id']
        verify_backup(root / 'complete-library-backup', recovery['manifest_sha256'])
        definition = json.loads(read_regular(root / 'prepared-definition.json'))
        restored_service = TranscriptionService(root / 'restored-library')
        assert restored_service.definition(child['job_id']) == definition
        reopened = restored_service.completed(child['job_id'])
        same_completion(completed, reopened)
        assert Path(reopened['job_root']) == root / 'restored-library/transcription-jobs' / child['job_id']
        assert job_bindings(Path(reopened['job_root']), definition, completed) == recovery['job_bindings']
        save(root / 'reopened-completion.json', reopened)
        transcript = verify_exports(root / 'exports', child['job_id'], completed)
        restored_transcript = verify_exports(root / 'restored-exports', child['job_id'], completed)
        assert transcript == restored_transcript
        assert transcript['text'].encode('utf-8') == read_regular(root / 'recognized-text-unchanged.txt')
        assert read_regular(root / 'exports/transcription-export.json') == read_regular(
            root / 'restored-exports/transcription-export.json')
        for row in completed['outputs']:
            parts = relative_path(row['path']).parts
            assert read_regular(root.joinpath('exports', 'files', *parts)) == read_regular(
                root.joinpath('restored-exports', 'files', *parts))
        assert not os.path.lexists(root / 'library') and not os.path.lexists(root / 'piper-inputs')
        assert inspect_piper(args.production)[0] == before
        assert binding(args) == origins
        runtime.manifest.verify(require_complete=True, require_unlinked=True)
        assert digest(Path(__file__)) == receipt['harness_sha256']
        receipt.update(status='PASS', child=child, history_reopened_after_child_exit=True,
                       complete_backup_restored=True, restored_exports_identical=True,
                       installed_unchanged=True, runtime_unchanged=True, piper_inputs_unchanged=True)
    except BaseException as error:
        receipt.update(status='FAIL', error_type=type(error).__name__,
                       error=str(error), traceback=traceback.format_exc())
    receipt.update(exit_code=result, elapsed_seconds=time.monotonic() - started,
                   stdout_sha256=digest(args.destination / 'stdout.log'),
                   stderr_sha256=digest(args.destination / 'stderr.log'))
    save(args.destination / 'qualification.json', receipt)
    save(args.evidence_dir / 'qualification.json', receipt)
    preserve(args.destination, args.evidence_dir)
    print(json.dumps(receipt, ensure_ascii=False), flush=True)
    return 0 if receipt['status'] == 'PASS' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'production', 'runtime-manifest', 'wheel', 'destination', 'evidence-dir'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    for name in ('source', 'production', 'runtime_manifest', 'wheel', 'destination', 'evidence_dir'):
        setattr(args, name, getattr(args, name).absolute())
    if args.worker:
        worker(args)
        return 0
    if args.run:
        for protected in (args.production, args.runtime_manifest.parent, args.source):
            assert not args.destination.is_relative_to(protected)
            assert not args.evidence_dir.is_relative_to(protected)
        assert not args.evidence_dir.is_relative_to(args.destination)
        assert not args.destination.is_relative_to(args.evidence_dir)
        return run(args)
    print(json.dumps({'status': 'NOT_RUN', 'action': 'Plan only; use --run after the Small matrix finishes.',
        'source_commit': COMMIT, 'production': str(args.production),
        'master_sha256': MASTER_SHA, 'frames': 423322, 'sample_rate': 24000, 'channels': 2,
        'runtime_manifest_sha256': RUNTIME_SHA, 'model': 'small',
        'language': 'auto', 'multilingual': True, 'exports': list(FORMATS),
        'backup_recovery': 'Complete library backup; detach owned originals; restore and re-export without inference.',
        'destination': str(args.destination), 'evidence_dir': str(args.evidence_dir),
        'reference_status': 'SYNTHESIS_PROMPT_NOT_LISTENED_GROUND_TRUTH',
        'acoustic_quality': 'NOT_QUALIFIED'}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
