"""Actual selected video stream -> retained ASR -> four exports -> saved editor.

Public FLEURS CC BY 4.0, reused from one exact earlier qualification archive.
The public Small comparator is NOT the supplied private engine.
No expected text is passed to the model. Raw timestamp failures are retained.
"""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time
import wave
import zipfile

from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.transcription_service import TranscriptionService, review_runtime
from carr_library.transcription_subtitles import from_verified, save_project, load_project
from carr_library.transcription_quality import review_recognized_words, review_recognized_characters

ARCHIVE_SHA = 'ab8db6c8aedb62aacb655241e4953c2b2d749eec9555ded11516c054473b8a33'
KINDS = ('txt', 'srt', 'vtt', 'json')
SOURCE_SHA = '352c3a4f59e814b5e3f7904592c638c574fecc49'
RATE = 16000
TOLERANCE = 0.020000001


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def bound_pcm(raw, frames):
    with wave.open(io.BytesIO(raw), 'rb') as audio:
        assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(),
                audio.getcomptype(), audio.getnframes()) == (1, 2, RATE, 'NONE', frames)
        pcm = audio.readframes(frames)
    assert len(pcm) == frames * 2 and frames > 0
    return pcm


def corpus(path):
    assert path.stat().st_size == 9218787 and sha(path) == ARCHIVE_SHA
    with zipfile.ZipFile(path) as archive:
        def read(name):
            matches = [item for item in archive.infolist() if item.filename == name]
            assert len(matches) == 1 and 0 < matches[0].file_size <= 16 * 1024**2
            return archive.read(matches[0])
        sources = json.loads(read('holdout/sources.json'))
        observation = json.loads(read('holdout/inference.json'))
        assert observation['source_commit'] == SOURCE_SHA and observation['status'] == 'PASS'
        attribution = json.loads(read('holdout/attribution.json'))
        assert attribution['license'] == 'CC-BY-4.0'
        cases = json.loads(read('holdout/pair-0/cases.json'))
        result = {}
        for language, name, row_index in (('en', 'en-clean', 15), ('uk', 'uk-noisy', 18)):
            source = sources[language][0]
            case = cases[name]
            assert source['row_index'] == row_index and case['reference'] == source['reference']
            raw = read('holdout/pair-0/' + name + '.wav')
            assert digest(raw) == case['sha256']
            result[language] = (raw, bound_pcm(raw, case['frames']), case, source)
        assert result['en'][1] != result['uk'][1]
    return result, attribution


def timestamp(seconds, sep):
    ms = round(seconds * 1000)
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02}{sep}{ms:03}'


def inspect_exports(receipt, source_hash, case, language):
    assert receipt['input_count'] == 1 and receipt['output_count'] == 4
    assert receipt['runtime_current_verified'] is True
    paths = {}
    for row in receipt['outputs']:
        assert row['source_indexes'] == [0] and row['format'] not in paths
        path = Path(receipt['results_root']) / row['path']
        data = path.read_bytes()
        assert len(data) == row['bytes'] and digest(data) == row['sha256']
        paths[row['format']] = (row, data)
    assert set(paths) == set(KINDS)
    report = json.loads(paths['json'][1])
    metadata = report['public_model_inference']
    assert metadata['engine'] == 'faster-whisper' and metadata['private_supplied_worker'] == 'NOT_RUN'
    assert metadata['input_sha256'] == source_hash and metadata['language'] == language
    duration = case['frames'] / RATE
    assert math.isfinite(report['duration']) and abs(report['duration'] - duration) <= TOLERANCE
    assert metadata['duration'] == report['duration']
    segments = report['segments']
    assert segments and all(s['text'].strip() for s in segments)
    text = ' '.join(s['text'].strip() for s in segments)
    assert report['text'] == text and paths['txt'][1] == (text + '\n').encode('utf-8')
    for kind, separator in (('srt', ','), ('vtt', '.')):
        body = '\n\n'.join(f"{i}\n{timestamp(s['start'], separator)} --> "
            f"{timestamp(s['end'], separator)}\n{s['text'].strip()}" for i, s in enumerate(segments, 1)) + '\n'
        if kind == 'vtt':
            body = 'WEBVTT\n\n' + body
        assert paths[kind][1] == body.encode('utf-8')
    previous = 0.0
    geometry = True
    for s in segments:
        geometry &= (math.isfinite(s['start']) and math.isfinite(s['end'])
                     and previous <= s['start'] <= s['end'] <= duration + TOLERANCE)
        previous = s['start']
    return dict(transcript=text, segments=segments, duration=duration,
        boundary='PASS' if geometry else 'FAIL',
        maximum_overrun=max(0.0, max(s['end'] for s in segments) - duration),
        words=review_recognized_words(case['reference'], text),
        characters=review_recognized_characters(case['reference'], text),
        output_hashes={kind: row['sha256'] for kind, (row, _) in paths.items()},
        output_json=paths['json'][0]['path'])


def qualify(folder, corpus_rows, selected_language, manifest, reviewed, ffmpeg):
    folder.mkdir()
    root = folder / 'library'
    root.mkdir()
    service = TranscriptionService(root)
    converter = MediaConversionService(root, ffmpeg=ffmpeg)
    control_language = 'uk' if selected_language == 'en' else 'en'
    raw, expected, case, source = corpus_rows[selected_language]
    control_raw, control_expected, control_case, _ = corpus_rows[control_language]
    control_file, selected_file = folder / 'control.wav', folder / 'selected.wav'
    control_file.write_bytes(control_raw)
    selected_file.write_bytes(raw)
    video = folder / 'two-languages.mov'
    length = max(case['frames'], control_case['frames']) / RATE
    subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-n',
        '-f', 'lavfi', '-i', f'color=black:s=32x32:r=25:d={length+0.1}',
        '-i', str(control_file), '-i', str(selected_file),
        '-map', '0:v:0', '-map', '1:a:0', '-map', '2:a:0',
        '-c:v', 'mpeg4', '-c:a', 'pcm_s16le', str(video)], check=True, timeout=60)
    video_sha = sha(video)
    (inspection,) = converter.inspect([video])
    assert len(inspection.streams) == 2
    first, selected = inspection.streams
    def decoded(stream):
        return subprocess.check_output([str(ffmpeg), '-nostdin', '-v', 'error',
            '-i', str(video), '-map', f'0:{stream.index}', '-vn', '-sn', '-dn',
            '-c:a', 'pcm_s16le', '-ar', str(RATE), '-ac', '1', '-f', 's16le', '-'], timeout=60)
    assert decoded(first) == control_expected and decoded(selected) == expected
    conversion = converter.prepare([MediaChoice(inspection, selected.index,
        ConversionPreset(format='wav', sample_rate=RATE, channels=1))],
        allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    converter.run(conversion)
    batch = service.review_media_batch(conversion)
    (track,) = batch.tracks
    receipt = track.receipt()
    assert receipt['stream_index'] == selected.index and receipt['source']['sha256'] == video_sha
    wav_bytes = track.path.read_bytes()
    assert bound_pcm(wav_bytes, case['frames']) == expected
    settings = {**reviewed.settings, 'language': selected_language}
    job = service.prepare_media_batch(batch, manifest, settings,
        expected_manifest_sha256=reviewed.manifest.manifest_sha256,
        title='Public selected video ' + selected_language)
    definition = service.definition(job)
    (input_row,) = definition['inputs']
    retained = service._job(job) / input_row['path']
    assert retained.read_bytes() == wav_bytes and input_row['sha256'] == receipt['output']['sha256']
    shutil.rmtree(converter._job(conversion))
    for path in (video, control_file, selected_file):
        path.unlink()
    assert not any(path.exists() for path in (video, control_file, selected_file, track.path))
    started = time.monotonic()
    accepted = service.run(job, manifest, timeout=600)
    assert accepted['runtime_manifest_sha256'] == reviewed.manifest.manifest_sha256
    assert accepted['model_sha256'] == reviewed.model_sha256
    score = inspect_exports(accepted, input_row['sha256'], case, selected_language)
    record = dict(language=selected_language, source_row=source['row_index'],
        source_wav_sha256=case['sha256'], selected_pcm_sha256=digest(expected),
        unselected_pcm_sha256=digest(control_expected), video_sha256=video_sha,
        selected_stream_index=selected.index, retained_wav_sha256=input_row['sha256'],
        reference=case['reference'], job_id=job, model_sha256=reviewed.model_sha256,
        runtime_sha256=reviewed.manifest.manifest_sha256, elapsed=time.monotonic()-started,
        originals_deleted_before_inference=True, **score)
    # Retain exact inference and source-boundary verdict even when the editor rejects.
    (folder / 'observation.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    project = from_verified(service, job, score['output_json'])
    assert project['source']['input_sha256'] == input_row['sha256']
    assert project['duration_ms'] == round(case['frames'] / RATE * 1000)
    assert len(project['cues']) == len(score['segments'])
    assert ' '.join(' '.join(c['text'] for c in project['cues']).split()) == ' '.join(score['transcript'].split())
    project_path = folder / 'subtitle-project.json'
    saved = save_project(project, project_path, private_root=root)
    reopened, checksum = load_project(project_path)
    assert reopened == project and checksum == saved['sha256']
    record.update(editor='PASS', saved_project_sha256=checksum)
    (folder / 'observation.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    return record, service, job, accepted['outputs'], score['output_json']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir()
    args.evidence.mkdir(exist_ok=True)
    rows, attribution = corpus(args.archive)
    manifest = Path(os.environ['CARR_RES12_PUBLIC_ASR_MANIFEST']).resolve(strict=True)
    identity = os.environ['CARR_RES12_PUBLIC_ASR_MANIFEST_SHA256']
    settings = {'model': 'small', 'language': 'en', 'device': 'cpu', 'compute_type': 'int8',
        'parallel_files': 1, 'output_mode': 'separate', 'vad_filter': False,
        'condition_on_previous_text': False,
        **{'output_' + kind: True for kind in KINDS}}
    reviewed = review_runtime(manifest, settings, expected_sha256=identity)
    assert reviewed.manifest.model_id == 'qualification-public-faster-whisper-small'
    ffmpeg = Path(os.environ['CARR_FFMPEG']).resolve(strict=True)
    report = dict(source_commit=os.environ['RES07_TESTED_SHA'], source_archive_sha256=ARCHIVE_SHA,
        status='RUNNING', private_supplied_worker='NOT_RUN', native_nvda='NOT_RUN',
        timing_reference='source duration only, no human-aligned cues',
        quality_acceptance='NOT_CLAIMED', attribution=attribution, cases=[])
    records = []
    try:
        # Fixed selection: both languages in each MOV, selected stream always second.
        for language in ('en', 'uk'):
            records.append(qualify(args.work / language, rows, language, manifest, reviewed, ffmpeg))
            report['cases'].append(records[-1][0])
        # Exact historical reopening after detaching the reviewed model installation.
        detached = manifest.parent.with_name(manifest.parent.name + '-detached')
        manifest.parent.rename(detached)
        try:
            for record, service, job, expected, relative in records:
                assert service.completed(job)['outputs'] == expected
                project = from_verified(service, job, relative)
                assert project['source']['input_sha256'] == record['retained_wav_sha256']
                record['reopen_without_runtime'] = 'PASS'
        finally:
            detached.rename(manifest.parent)
        report['status'] = 'PASS' if all(x['boundary'] == 'PASS' for x in report['cases']) else 'FAIL'
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        raise
    finally:
        for language in ('en', 'uk'):
            path = args.work / language / 'observation.json'
            if path.is_file():
                shutil.copyfile(path, args.evidence / (language + '-observation.json'))
        (args.evidence / 'selected-video.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False, indent=2))
    if report['status'] != 'PASS':
        raise ValueError('Raw source-duration boundary failed; no clipping or threshold change.')


if __name__ == '__main__':
    main()
