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


def run(runtime_manifest, corpus, destination, mode, *, model='tiny'):
    corpus, destination = Path(corpus).resolve(strict=True), Path(destination).absolute()
    # This is explicit synthetic test input selection, not arbitrary library discovery.
    raw = (corpus / 'manifest.json').read_bytes()
    manifest = json.loads(raw)
    if manifest.get('schema') != 'res07-synthetic-corpus-v1':
        raise ValueError('Choose the generated synthetic fixture corpus.')
    fixtures = {row['file']: row for row in manifest['fixtures']}
    selected = SELECTIONS[mode]
    for name in selected:
        if hashlib.sha256((corpus / name).read_bytes()).hexdigest() != fixtures[name]['sha256']:
            raise ValueError('A selected synthetic fixture differs from its manifest.')
    destination.mkdir(parents=True, exist_ok=False)
    library = destination / 'library'
    library.mkdir()
    settings = dict(DEFAULT_SETTINGS, model=model, language=mode if mode in ('en', 'uk') else 'auto',
                    multilingual=mode == 'multilingual', vad_filter=False,
                    output_txt=True, output_srt=True, output_vtt=True, output_json=True)
    report = dict(schema='res07-product-smoke/1', status='RUNNING', mode=mode,
                  started=datetime.now(timezone.utc).isoformat(), settings=settings,
                  fixture_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                  inputs=[dict(file=name, sha256=fixtures[name]['sha256']) for name in selected],
                  progress=[], acoustic_quality='NOT_QUALIFIED', diarization='NOT_RUN',
                  listening='NOT_RUN', native_windows='NOT_RUN', nvda='NOT_RUN')
    report_path = destination / 'report.json'
    started = time.monotonic()
    service = TranscriptionService(library)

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
        print('Preparing exact retained inputs and reviewed runtime.', flush=True)
        identity = service.prepare([corpus / name for name in selected], runtime_manifest,
                                   settings, title='Synthetic ASR smoke: ' + mode)
        report['job_id'] = identity
        save()
        print('Executing the actual supplied worker.', flush=True)
        completed = service.run(identity, runtime_manifest, progress=progress, timeout=1200)
        historical = service.completed(identity)
        if historical['completion_sha256'] != completed['completion_sha256']:
            raise ValueError('Saved completion differs from the accepted execution.')
        exported = export_results(service, identity, destination / 'exports',
                                  formats=('txt', 'srt', 'vtt', 'json'))
        if exported['files'] != 4 * len(selected):
            raise ValueError('The real batch did not export all four formats for every input.')
        rows = []
        for output in completed['outputs']:
            if output['format'] != 'json':
                continue
            data = (Path(completed['results_root']) / output['path']).read_bytes()
            if hashlib.sha256(data).hexdigest() != output['sha256']:
                raise ValueError('An accepted JSON output changed.')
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
        report.update(status='PASS', job_id=identity, run_id=completed['run_id'],
                      runtime_manifest_sha256=completed['runtime_manifest_sha256'],
                      model_sha256=completed['model_sha256'],
                      completion_sha256=completed['completion_sha256'],
                      exported_files=exported['files'], outputs=rows)
        save()
        return report
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        save()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-manifest', required=True, type=Path)
    parser.add_argument('--corpus', required=True, type=Path)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--mode', choices=tuple(SELECTIONS), required=True)
    parser.add_argument('--model', default='tiny')
    args = parser.parse_args()
    report = run(args.runtime_manifest, args.corpus, args.destination, args.mode, model=args.model)
    print(json.dumps(dict(status=report['status'], files=report['exported_files'],
                          elapsed_seconds=report['elapsed_seconds'])), flush=True)


if __name__ == '__main__':
    main()
