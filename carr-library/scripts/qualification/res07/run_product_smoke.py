"""Exercise the actual supplied runtime through product preparation and exports.

Use only a separately reviewed local runtime and a generated synthetic corpus.
This command downloads nothing, never replaces an existing work directory, and
does not certify acoustic quality, speaker separation, Windows, or NVDA.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

from carr_library.audio.jobs import atomic_json
from carr_library.audio.models import canonical
from score_observation import MAX_ANNOTATION, MAX_MEDIA, read_bound
from carr_library.transcription_exports import export_results
from carr_library.transcription_quality import review_recognized_words
from carr_library.transcription_receipt import DEFAULT_SETTINGS
from carr_library.transcription_service import TranscriptionService


SELECTIONS = {
    'auto': ('en-clean.wav', 'en-quiet.wav', 'en-noisy.wav', 'silence.wav',
             'en-two.wav', 'en-overlap.wav', 'uk-clean.wav', 'uk-quiet.wav',
             'uk-noisy.wav', 'en-uk.wav', 'en-video.mp4'),
    'en': ('en-clean.wav', 'en-quiet.wav', 'en-noisy.wav', 'silence.wav',
           'en-two.wav', 'en-overlap.wav', 'en-video.mp4'),
    'uk': ('uk-clean.wav', 'uk-quiet.wav', 'uk-noisy.wav'),
    'multilingual': ('en-uk.wav',),
}


def _unique_manifest_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate synthetic fixture manifest key.')
        result[key] = value
    return result


def _reviewed_digest(value, label):
    if type(value) is not str or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
        raise ValueError('Provide an independently recorded ' + label + ' SHA-256.')
    return value


def _read_fixture_selection(corpus, selected, *, expected_manifest_sha256):
    expected_manifest_sha256 = _reviewed_digest(expected_manifest_sha256, 'fixture manifest')
    manifest_digest, raw = read_bound(corpus / 'manifest.json', MAX_ANNOTATION,
                                     lambda: False, retain=True)
    if manifest_digest != expected_manifest_sha256:
        raise ValueError('Synthetic fixture manifest differs from the independently recorded digest.')
    manifest = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_manifest_keys)
    if (type(manifest) is not dict or manifest.get('schema') != 'res07-synthetic-corpus-v1'
            or type(manifest.get('fixtures')) is not list):
        raise ValueError('Choose the generated synthetic fixture corpus.')
    fixtures = {}
    for row in manifest['fixtures']:
        if type(row) is not dict or type(row.get('file')) is not str:
            raise ValueError('Invalid synthetic fixture row.')
        name = row['file']
        if name in fixtures:
            raise ValueError('Duplicate synthetic fixture name.')
        fixtures[name] = row
    if any(name not in fixtures for name in selected):
        raise ValueError('A selected synthetic fixture is absent from the manifest.')
    for name in selected:
        observed, _ = read_bound(corpus / name, MAX_MEDIA, lambda: False)
        if observed != fixtures[name].get('sha256'):
            raise ValueError('A selected synthetic fixture differs from its manifest.')
    return manifest_digest, fixtures


def _bind_prepared_definition(definition, selected, fixtures, settings, *, expected_runtime_sha256):
    if definition.get('runtime_manifest_sha256') != expected_runtime_sha256:
        raise ValueError('Retained smoke runtime differs from the independently reviewed digest.')
    expected = [(name, fixtures[name]['sha256']) for name in selected]
    actual = [(row['relative'], row['sha256']) for row in definition['inputs']]
    if actual != expected:
        raise ValueError('Retained synthetic inputs differ from the selected fixture inventory.')
    if definition['settings'] != settings:
        raise ValueError('Retained smoke settings differ from the selected settings.')
    return hashlib.sha256(canonical(definition).encode('utf-8')).hexdigest()


def _bind_published_receipt(destination, identity, completed):
    digest, raw = read_bound(destination / 'transcription-export.json', MAX_ANNOTATION,
                             lambda: False, retain=True)
    observed = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_manifest_keys)
    expected = dict(schema='carr-transcription-export/1', job_id=identity,
                    historical=True, runtime_current_verified=False,
                    **{key: completed[key] for key in (
                        'protocol', 'run_id', 'completion_sha256', 'job_config_sha256',
                        'runtime_manifest_sha256', 'model_sha256', 'outputs')})
    if canonical(observed) != canonical(expected):
        raise ValueError('Published export receipt differs from the accepted execution.')
    return digest


def run(runtime_manifest, corpus, destination, mode, *, expected_runtime_sha256,
        expected_fixture_manifest_sha256, model='tiny'):
    expected_runtime_sha256 = _reviewed_digest(expected_runtime_sha256, 'runtime manifest')
    corpus, destination = Path(corpus).resolve(strict=True), Path(destination).absolute()
    # This is explicit synthetic test input selection, not arbitrary library discovery.
    selected = SELECTIONS[mode]
    manifest_digest, fixtures = _read_fixture_selection(
        corpus, selected, expected_manifest_sha256=expected_fixture_manifest_sha256)
    destination.mkdir(parents=True, exist_ok=False)
    library = destination / 'library'
    library.mkdir()
    settings = dict(DEFAULT_SETTINGS, model=model, language=mode if mode in ('en', 'uk') else 'auto',
                    multilingual=mode == 'multilingual', vad_filter=False,
                    output_txt=True, output_srt=True, output_vtt=True, output_json=True)
    report = dict(schema='res07-product-smoke/1', status='RUNNING', mode=mode,
                  started=datetime.now(timezone.utc).isoformat(), settings=settings,
                  fixture_manifest_sha256=manifest_digest,
                  expected_runtime_manifest_sha256=expected_runtime_sha256,
                  inputs=[dict(file=name, sha256=fixtures[name]['sha256']) for name in selected],
                  progress=[], acoustic_quality='NOT_QUALIFIED', diarization='NOT_RUN',
                  listening='NOT_RUN', native_windows='NOT_RUN', nvda='NOT_RUN')
    report_path = destination / 'report.json'
    started = time.monotonic()
    def save():
        report['elapsed_seconds'] = round(time.monotonic() - started, 3)
        atomic_json(report_path, report)

    def progress(done, total, state):
        row = dict(done=done, total=total, state=state)
        if not report['progress'] or report['progress'][-1] != row:
            report['progress'].append(row)
            save()
            print(json.dumps(row, ensure_ascii=True), flush=True)

    try:
        save()
        service = TranscriptionService(library)
        print('Preparing exact retained inputs and reviewed runtime.', flush=True)
        identity = service.prepare([corpus / name for name in selected], runtime_manifest,
                                   settings, title='Synthetic ASR smoke: ' + mode,
                                   expected_manifest_sha256=expected_runtime_sha256)
        report['job_id'] = identity
        save()
        definition = service.definition(identity)
        definition_digest = _bind_prepared_definition(
            definition, selected, fixtures, settings, expected_runtime_sha256=expected_runtime_sha256)
        prepared_model_pin = _reviewed_digest(definition.get('model_sha256'), 'prepared model')
        report['job_definition_sha256'] = definition_digest
        save()
        print('Executing the actual supplied worker.', flush=True)
        completed = service.run(identity, runtime_manifest, progress=progress, timeout=1200,
                                expected_definition_sha256=definition_digest)
        if completed.get('runtime_manifest_sha256') != expected_runtime_sha256:
            raise ValueError('Completed smoke runtime differs from the independently reviewed digest.')
        if (completed.get('model_sha256') != prepared_model_pin
                or completed.get('runtime_current_verified') is not True):
            raise ValueError('Completed smoke model or runtime verification differs from the prepared execution.')
        historical = service.completed(identity)
        fields = ('protocol', 'run_id', 'completion_sha256', 'job_config_sha256',
                  'runtime_manifest_sha256', 'model_sha256', 'input_count',
                  'output_count', 'output_settings', 'outputs')
        if (historical.get('historical') is not True
                or historical.get('runtime_current_verified') is not False
                or any(key not in completed or key not in historical for key in fields)
                or canonical({key: historical[key] for key in fields}) !=
                   canonical({key: completed[key] for key in fields})):
            raise ValueError('Saved completion differs from the accepted execution.')
        exported = export_results(service, identity, destination / 'exports',
                                  formats=('txt', 'srt', 'vtt', 'json'))
        if (exported.get('status') != 'complete' or exported.get('job_id') != identity
                or exported.get('completion_sha256') != completed['completion_sha256']
                or exported.get('historical') is not True
                or exported.get('runtime_current_verified') is not False):
            raise ValueError('Published export differs from the accepted execution.')
        if exported.get('files') != 4 * len(selected):
            raise ValueError('The real batch did not export all four formats for every input.')
        if exported.get('cleanup_warning'):
            report['export_cleanup_warning'] = exported['cleanup_warning']
        receipt_digest = _bind_published_receipt(destination / 'exports', identity, completed)
        expected_pairs = {(index, fmt) for index in range(len(selected))
                          for fmt in ('txt', 'srt', 'vtt', 'json')}
        observed_pairs, observed_paths = set(), set()
        rows = []
        for output in completed['outputs']:
            indexes = output['source_indexes']
            if (type(indexes) is not list or len(indexes) != 1
                    or type(indexes[0]) is not int):
                raise ValueError('Expected a separate export for exactly one input.')
            pair = (indexes[0], output['format'])
            if pair not in expected_pairs or pair in observed_pairs or output['path'] in observed_paths:
                raise ValueError('Unexpected or duplicate separate export inventory.')
            observed_pairs.add(pair)
            observed_paths.add(output['path'])
            digest, data = read_bound(destination / 'exports' / 'files' / output['path'],
                                      MAX_ANNOTATION, lambda: False, retain=True)
            if digest != output['sha256'] or len(data) != output['bytes']:
                raise ValueError('An accepted published output changed.')
            if output['format'] != 'json':
                continue
            value = json.loads(data)
            name = selected[output['source_indexes'][0]]
            row = dict(file=name, detected_language=value.get('detected_language'),
                       selected_language=value.get('selected_language'),
                       text=value.get('text'), segments=len(value.get('segments', [])),
                       duration=value.get('duration'), output_sha256=output['sha256'])
            # Synthesis prompts are not independently listened human ground truth.
            # Overlapping speech has no qualified reference word order.
            if name != 'en-overlap.wav':
                reference_fixture = fixtures[fixtures[name].get('derived_from', name)]
                reference = ' '.join(item['text'] for item in reference_fixture['utterances'])
                row['prompt_comparison'] = review_recognized_words(
                    reference, value['text'], allow_empty_reference=True)
                row['reference_status'] = 'SYNTHESIS_PROMPT_NOT_LISTENED_GROUND_TRUTH'
            rows.append(row)
        if observed_pairs != expected_pairs:
            raise ValueError('The published export inventory is incomplete.')
        report.update(status='PASS', job_id=identity, run_id=completed['run_id'],
                      runtime_manifest_sha256=completed['runtime_manifest_sha256'],
                      model_sha256=completed['model_sha256'],
                      completion_sha256=completed['completion_sha256'],
                      exported_files=exported['files'],
                      export_completion_sha256=exported['completion_sha256'],
                      export_receipt_sha256=receipt_digest,
                      published_outputs=completed['outputs'], outputs=rows)
        save()
        return report
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        save()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-manifest', required=True, type=Path)
    parser.add_argument('--reviewed-sha256', required=True, help='Independently reviewed runtime manifest SHA-256')
    parser.add_argument('--fixture-manifest-sha256', required=True, help='Independently recorded synthetic corpus manifest SHA-256')
    parser.add_argument('--corpus', required=True, type=Path)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--mode', choices=tuple(SELECTIONS), required=True)
    parser.add_argument('--model', default='tiny')
    args = parser.parse_args()
    report = run(args.runtime_manifest, args.corpus, args.destination, args.mode, model=args.model,
                 expected_runtime_sha256=args.reviewed_sha256,
                 expected_fixture_manifest_sha256=args.fixture_manifest_sha256)
    print(json.dumps(dict(status=report['status'], files=report['exported_files'],
                          elapsed_seconds=report['elapsed_seconds'])), flush=True)


if __name__ == '__main__':
    main()
