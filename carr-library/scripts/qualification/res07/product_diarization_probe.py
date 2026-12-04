"""Observe the real product speaker service on fixed public inputs.

Timed text is explicitly synthetic. This observes native speaker execution,
portable project storage and exports; it does not perform or qualify ASR.
"""
from copy import deepcopy
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
from uuid import uuid4
import wave

SOURCE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE / 'src'))
from carr_library import transcription_diarization as native
from carr_library import transcription_subtitles as subtitles
from carr_library.audio import capture_process, model_manifest
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.jobs import publish_new
from carr_library.operations import ResourceBroker, ResourceLimits
import native_diarization_probe as admitted
from compare_native_product import compare as compare_standalone

SCHEMA = 'res07-native-product-diarization/1'
MANIFEST = 'product-model-manifest.json'


def source_identity(source_commit):
    if re.fullmatch('[0-9a-f]{40}', source_commit) is None:
        raise ValueError('Require the exact product source commit.')
    git = shutil.which('git')
    if git is None or not Path(git).is_absolute():
        raise ValueError('The source observation requires the local Git checkout.')
    result = capture_process.run_process([git, '-C', str(SOURCE), 'rev-parse', 'HEAD'],
        owned_tree=True, budget=AudioBudget(timeout=10, max_log_bytes=4096))
    if result.stdout.decode('ascii').strip() != source_commit:
        raise ValueError('The product source checkout differs from the selected commit.')
    modules = (native, subtitles, capture_process, model_manifest, native.media_worker)
    paths, records = [], {}
    for module in modules:
        path = Path(module.__file__).resolve()
        expected = SOURCE / 'src' / (module.__name__.replace('.', '/') + '.py')
        if path != expected:
            raise ValueError('A product module was substituted from outside the source checkout.')
        relative = path.relative_to(SOURCE).as_posix()
        raw = path.read_bytes()
        records['carr-library/' + relative] = dict(sha256=hashlib.sha256(raw).hexdigest(),
            git_blob=hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest())
        paths.append(relative)
    indexed = capture_process.run_process([git, '-C', str(SOURCE), 'ls-tree',
        '-r', '--full-name', 'HEAD', '--', *paths], owned_tree=True,
        budget=AudioBudget(timeout=10, max_log_bytes=16384)).stdout.decode('utf-8')
    observed = {}
    for line in indexed.splitlines():
        details, path = line.split('\t', 1)
        mode, kind, checksum = details.split()
        if kind != 'blob' or mode not in ('100644', '100755'):
            raise ValueError('The loaded product source has an invalid committed entry.')
        observed[path] = checksum
    if observed != {name: value['git_blob'] for name, value in records.items()}:
        raise ValueError('The loaded product files differ from their checked-out source.')
    return dict(commit=source_commit, mode='source', modules=records,
        driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


def materialize_runtime(pack, target, inventory, *, platform, executable, libraries=None):
    """Copy admitted ordinary inputs without altering the measured QA pack."""
    pack, target = Path(pack).absolute(), Path(target).absolute()
    admitted._ordinary(pack, directory=True)
    admitted._ordinary(target.parent, directory=True)
    if target.is_relative_to(pack) or pack.is_relative_to(target):
        raise ValueError('Use an independent product runtime directory.')
    if target.exists() or target.is_symlink():
        raise FileExistsError('A new product runtime directory is required.')
    if admitted.inventory(pack) != inventory:
        raise ValueError('The admitted source inventory changed before product preparation.')
    target.mkdir(mode=0o700)
    files = {}
    for name, row in sorted(inventory.items()):
        relative = admitted._relative(name)
        destination = target.joinpath(*relative.parts)
        if row == {'kind': 'directory'}:
            destination.mkdir(parents=True, exist_ok=True)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            publish_new(pack.joinpath(*relative.parts), destination)
            if admitted._digest(destination) != row['sha256'] or destination.stat().st_size != row['bytes']:
                raise ValueError('An independently copied product asset changed.')
            if os.name != 'nt':
                destination.chmod(pack.joinpath(*relative.parts).stat().st_mode & 0o777)
            files[name] = row['sha256']
    settings = dict(protocol=native.PROTOCOL, executable=executable,
                    model=admitted.MODEL_FILE, platform=platform)
    if libraries is not None:
        settings['libraries'] = libraries
    value = dict(schema_version=1, engine=native.ENGINE, model_id=native.MODEL_ID,
        revision=admitted.MODEL_REVISION, license=admitted.MODEL['license'],
        license_accepted=True, trusted_weights=True, files=files, settings=settings)
    manifest = target / MANIFEST
    admitted._json(manifest, value)
    reviewed = native.inspect_runtime(manifest)
    if admitted.inventory(pack) != inventory:
        raise ValueError('The admitted source pack changed during product preparation.')
    return reviewed


def synthetic_project(media, duration_ms, name):
    """Make inert test text; no transcript or worker receipt is represented as real."""
    checksum = admitted._digest(media)
    cues = [dict(id=f'cue-{index + 1:06d}', start_ms=start, end_ms=end,
        text='SYNTHETIC TIMED TEXT: ' + name + ' control cue ' + str(index + 1), speakers=[])
        for index, (start, end) in enumerate(zip(
            (0, duration_ms // 3, duration_ms * 2 // 3),
            (duration_ms // 3, duration_ms * 2 // 3, duration_ms)))]
    synthetic_sha = hashlib.sha256(b'SYNTHETIC PROJECT; NO ASR INFERENCE').hexdigest()
    return subtitles.validate_project(dict(schema=subtitles.SCHEMA, id=uuid4().hex,
        title='Synthetic timed text for actual native speaker service: ' + name,
        duration_ms=duration_ms, source=dict(job_id='a' * 32, run_id='b' * 32,
            completion_sha256=synthetic_sha, output_path='synthetic.json',
            output_sha256=synthetic_sha, input_path='inputs/public/' + Path(media).name,
            input_sha256=checksum,
            original_cues_sha256=hashlib.sha256(subtitles._bytes(cues)).hexdigest()),
        cues=cues, speaker_annotation=None))


def verify_exports(project, folder):
    """Check semantics as well as receipt integrity, independently of render()."""
    folder = Path(folder)
    expected_names = {'transcript.txt', 'transcript.srt', 'transcript.vtt',
                      'transcript.json', 'subtitle-project.json'}
    receipt = json.loads((folder / 'edited-export.json').read_text('utf-8'))
    rows = receipt['outputs']
    if (len(rows) != len(expected_names) or {r['path'] for r in rows} != expected_names
            or {p.name for p in folder.iterdir()} != expected_names | {'edited-export.json'}):
        raise ValueError('Incorrect or duplicate replay export inventory.')
    if (receipt['schema'] != 'carr-edited-transcription-export/1'
            or receipt['project_id'] != project['id'] or receipt['source'] != project['source']
            or receipt['inference_performed'] is not False or receipt['edited'] is not True
            or receipt['speaker_labels'] != 'project_edits_with_native_observation'):
        raise ValueError('Incorrect replay export provenance.')
    for row in rows:
        raw = (folder / row['path']).read_bytes()
        if len(raw) != row['bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('A saved product export differs from its exact receipt.')
    for name in ('transcript.json', 'subtitle-project.json'):
        if json.loads((folder / name).read_text('utf-8')) != project:
            raise ValueError('Incorrect replay JSON project.')
    intervals = project['speaker_annotation']['observation']['speakers']
    texts, srt, vtt = [], [], []
    def stamp(ms, sep):
        return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d}{sep}{ms%1000:03d}'
    for cue in project['cues']:
        a, b = cue['start_ms'], cue['end_ms']
        expected = sorted({r['speaker'] for r in intervals if a < b and r['start_ms'] < b and a < r['end_ms']})
        if cue['speakers'] != expected:
            raise ValueError('Incorrect replay cue speaker assignment.')
        text = '\n'.join(line for line in cue['text'].splitlines() if line.strip())
        if not text.strip():
            continue
        if expected:
            text = '[' + ' + '.join(expected) + '] ' + text
        texts.append(text + '\n')
        for parts, sep in ((srt, ','), (vtt, '.')):
            parts.append(f'{len(texts)}\n{stamp(a, sep)} --> {stamp(b, sep)}\n{escape(text, quote=False)}\n\n')
    for name, value in (('transcript.txt', ''.join(texts)), ('transcript.srt', ''.join(srt)),
                        ('transcript.vtt', 'WEBVTT\n\n' + ''.join(vtt))):
        if (folder / name).read_bytes() != value.encode('utf-8'):
            raise ValueError('Incorrect replay export semantics: ' + name)


def observe_case(name, media, duration_ms, reviewed, private_root, evidence, *, silence=False,
                 inference_mode='streaming'):
    case_dir = Path(evidence) / name
    case_dir.mkdir()
    project = synthetic_project(media, duration_ms, name)
    original = deepcopy(project)
    original_bytes = subtitles._bytes(original)
    original_path = case_dir / 'original-project.json'
    subtitles.save_project(original, original_path, private_root=private_root)
    started = time.monotonic()
    revised = native.diarize_project(project, media, reviewed.manifest.path,
        expected_manifest_sha256=reviewed.manifest.manifest_sha256,
        private_root=private_root, timeout=300, inference_mode=inference_mode)
    elapsed = time.monotonic() - started
    if project != original or subtitles._bytes(project) != original_bytes or original_path.read_bytes() != original_bytes:
        raise ValueError('The product speaker operation mutated its original project.')
    if admitted._digest(media) != original['source']['input_sha256']:
        raise ValueError('The product operation changed the selected public recording.')
    annotation = revised['speaker_annotation']
    if annotation['mode'] != 'native_intervals' or annotation['runtime']['manifest_sha256'] != reviewed.manifest.manifest_sha256:
        raise ValueError('The product did not retain the selected native provenance.')
    if annotation['runtime'].get('inference_mode', 'streaming') != inference_mode:
        raise ValueError('The product did not retain the selected inference mode.')
    speakers = annotation['observation']['speakers']
    labels = sorted({row['speaker'] for row in speakers})
    saved = subtitles.save_project(revised, case_dir / 'saved-project.json', private_root=private_root)
    reopened, checksum = subtitles.load_project(case_dir / 'saved-project.json')
    if reopened != revised or checksum != saved['sha256']:
        raise ValueError('The actual speaker project did not round-trip through storage.')
    result = subtitles.export_project(reopened, case_dir / 'exports', private_root=private_root)
    verify_exports(revised, case_dir / 'exports')
    expected = not speakers if silence else bool(speakers and any(cue['speakers'] for cue in revised['cues']))
    report = dict(name=name, status='PASS' if expected else 'FAIL', functional_execution='PASS',
        duration_ms=duration_ms, elapsed_seconds=elapsed,
        media_sha256=original['source']['input_sha256'], project_sha256=saved['sha256'],
        native_observation_sha256=annotation['sha256'], runtime=annotation['runtime'],
        intervals=len(speakers), speakers=labels, export_files=result['files'],
        input_project_unchanged=True, media_unchanged=True, save_reopen_export='PASS',
        synthetic_timed_text=True, asr_inference='NOT_RUN',
        silence_control=silence, silence_no_intervals=not speakers if silence else None)
    admitted._json(case_dir / 'case-report.json', report)
    if not expected:
        raise ValueError('The public speech/silence control expectation failed; inspect the retained result.')
    return report


def observe_cases(reviewed, public_media, private_root, evidence, *, inference_mode='streaming',
                  fixture_name='baseline'):
    fixture = admitted.fixture_for(fixture_name)
    private_root, evidence = Path(private_root), Path(evidence)
    private_root.mkdir(mode=0o700)
    evidence.mkdir(mode=0o700)
    ResourceBroker.for_app(private_root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=4 * 1024**3, disk_bytes=1024**3, min_free_disk_bytes=64 * 1024**2))
    results = [observe_case('ami-public', public_media, fixture['duration_ms'],
                           reviewed, private_root, evidence, inference_mode=inference_mode)]
    silence = evidence / 'silence-control.wav'
    with wave.open(str(silence), 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b'\0\0' * 80000)
    results.append(observe_case('silence-control', silence, 5000,
                               reviewed, private_root, evidence, silence=True,
                                inference_mode=inference_mode))
    if ResourceBroker.for_app(private_root).snapshot()['leases']:
        raise ValueError('The native product operation retained a shared resource lease.')
    if list((private_root / 'runtime').glob('diarization-*')):
        raise ValueError('The native product operation retained an incomplete work stage.')
    return results


def prepare(work, evidence, manifest_sha256, source_commit, *, fixture_name='baseline'):
    source_identity(source_commit)
    meta = admitted.review_pack(work, manifest_sha256, source_commit, fixture_name=fixture_name)
    reviewed = materialize_runtime(Path(work) / 'pack', Path(work) / 'product-pack',
        meta['files'], platform='windows-x86_64', executable=admitted.EXE)
    report = dict(schema=SCHEMA, phase='prepared', source_commit=source_commit,
        qualification_manifest_sha256=manifest_sha256, fixture=admitted.fixture_for(fixture_name),
        product_manifest_sha256=reviewed.manifest.manifest_sha256,
        executable=str(reviewed.executable), native_inference='NOT_RUN', mode='source')
    admitted._json(Path(evidence) / 'product-prepare-report.json', report)
    return report


def score_product_case(work, evidence, case, *, fixture_name='baseline'):
    """Score the actual saved product observation against the original pinned PCM."""
    fixture = admitted.fixture_for(fixture_name)
    media = work / 'pack' / fixture['pcm']
    reference = work / 'pack' / fixture['reference']
    media_sha = admitted._digest(media)
    if case['media_sha256'] != media_sha or case['runtime']['decoded_sha256'] != media_sha:
        raise ValueError('Product observation is not bound to the exact public PCM.')
    if case['duration_ms'] != fixture['duration_ms']:
        raise ValueError('Product observation has the wrong fixture duration.')
    project, checksum = subtitles.load_project(evidence / 'product/ami-public/saved-project.json')
    if project['duration_ms'] != fixture['duration_ms']:
        raise ValueError('Saved product project has the wrong fixture duration.')
    if checksum != case['project_sha256']:
        raise ValueError('Saved product observation changed before scoring.')
    annotation = project['speaker_annotation']
    if annotation['sha256'] != case['native_observation_sha256'] or annotation['runtime'] != case['runtime']:
        raise ValueError('Saved product provenance changed before scoring.')
    ref = admitted.rttm_observation(media, reference, expected_media_sha256=media_sha,
        expected_rttm_sha256=admitted._digest(reference), duration_ms=fixture['duration_ms'],
        recording_id=fixture['recording_id'], role='reference', origin='independent_review')
    ref_path = evidence / 'product-reference.observation.json'
    hyp_path = evidence / 'product-hypothesis.observation.json'
    admitted._json(ref_path, ref)
    admitted._json(hyp_path, annotation['observation'])
    score = admitted.score_pcm(media, ref_path, hyp_path, speaker_diagnostics=True)
    admitted._json(evidence / 'product-score.json', score)
    return score


def qualify(work, evidence, manifest_sha256, product_sha256, source_commit, firewall_rule=None,
            *, inference_mode='streaming', fixture_name='baseline'):
    fixture = admitted.fixture_for(fixture_name)
    work, evidence = Path(work), Path(evidence)
    report = dict(schema=SCHEMA, status='FAIL', phase='preflight', source_commit=source_commit,
        mode='source', inference_mode=inference_mode, fixture=fixture, synthetic_timed_text=True, asr_inference='NOT_RUN',
        native_inference='NOT_RUN', listening='NOT_RUN', ukrainian_quality='NOT_RUN',
        os_network_isolation=False, os_network_isolation_scope='ADMITTED_PRIMARY_EXECUTABLE_ONLY',
        quality_gate='NOT_DEFINED', general_acceptance='NOT_CERTIFIED', cases=[])
    started = time.monotonic()
    try:
        report['source'] = source_identity(source_commit)
        meta = admitted.review_pack(work, manifest_sha256, source_commit, fixture_name=fixture_name)
        reviewed = native.inspect_runtime(work / 'product-pack' / MANIFEST, expected_sha256=product_sha256)
        report['product_manifest_sha256'] = reviewed.manifest.manifest_sha256
        before = admitted.inventory(reviewed.manifest.root)
        report['firewall_before'] = admitted.observe_firewall(firewall_rule, reviewed.executable)
        report['phase'] = 'actual_product_operations'
        report['native_inference'] = 'ATTEMPTED'
        report['cases'] = observe_cases(reviewed, work / 'pack' / fixture['pcm'],
            work / 'product-library', evidence / 'product', inference_mode=inference_mode,
            fixture_name=fixture_name)
        report['public_pcm_score'] = score_product_case(work, evidence, report['cases'][0], fixture_name=fixture_name)
        report['phase'] = 'standalone_comparison'
        standalone = json.loads((evidence / 'report.json').read_text(encoding='utf-8'))
        report['standalone_comparison'] = compare_standalone(
            standalone, report['public_pcm_score'], report['cases'][0], fixture=fixture,
            source_commit=source_commit, manifest_sha256=manifest_sha256, inference_mode=inference_mode)
        if report['standalone_comparison']['status'] != 'PASS':
            raise ValueError('Standalone and product observations differ; inspect comparison evidence.')
        reviewed.manifest.verify(require_complete=True, require_unlinked=True)
        if admitted.inventory(reviewed.manifest.root) != before or admitted.review_pack(work, manifest_sha256, source_commit, fixture_name=fixture_name) != meta:
            raise ValueError('The measured or product native input inventory changed.')
        report['firewall_after'] = admitted.observe_firewall(firewall_rule, reviewed.executable)
        report['os_network_isolation'] = bool(report['firewall_before'].get('enforced') and
                                               report['firewall_after'].get('enforced'))
        report.update(status='PASS', phase='complete', native_inference='ACTUAL_NATIVE_MODEL',
            original_qualification_pack_unchanged=True, product_runtime_unchanged=True,
            scope='Actual source-loaded product service on one fixed public English AMI excerpt and one synthetic silence control; timed text is synthetic, not ASR.')
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error)[:512])
        raise
    finally:
        primary = sys.exc_info()[0] is not None
        report['elapsed_total_seconds'] = time.monotonic() - started
        try:
            admitted._json(evidence / 'product-report.json', report)
        except Exception:
            if not primary:
                raise
    return report


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('prepare', 'qualify'))
    parser.add_argument('--work-dir', type=Path, required=True)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--product-sha256')
    parser.add_argument('--firewall-rule')
    parser.add_argument('--inference-mode', choices=('streaming', 'full-attention'), default='streaming')
    parser.add_argument('--fixture', choices=('baseline', 'first-half', 'full-recording'), default='baseline')
    args = parser.parse_args()
    if args.mode == 'prepare':
        result = prepare(args.work_dir, args.evidence_dir, args.manifest_sha256, args.source_commit,
                         fixture_name=args.fixture)
    else:
        if args.product_sha256 is None:
            parser.error('qualify requires the exact --product-sha256 from preparation')
        result = qualify(args.work_dir, args.evidence_dir, args.manifest_sha256,
            args.product_sha256, args.source_commit, args.firewall_rule, inference_mode=args.inference_mode,
            fixture_name=args.fixture)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, sort_keys=True))


if __name__ == '__main__':
    main()
