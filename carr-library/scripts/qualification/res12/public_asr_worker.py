"""Qualification-only public faster-whisper worker for the production receipt API.

This is not the owner's supplied worker and is never packaged as a product
engine. It executes the pinned public Small model on generated public speech.
Only genuine model segments become outputs; no expected transcript is an input.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import sys

PROTOCOL = 'supplied-whisper-v43-hardened-1'
FORMATS = ('txt', 'srt', 'vtt', 'json')
OUTPUT_KEYS = ('output_mode', 'include_headers', *("output_" + kind for kind in FORMATS))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def publish(path, value):
    """Reuse the reviewed atomic publisher, including Windows reader retry."""
    if len(canonical(value)) > 16 * 1024**2:
        raise ValueError('Public ASR record exceeds its byte budget.')
    spec = importlib.util.spec_from_file_location('public_receipt_helpers',
        Path(__file__).with_name('public_receipt_helpers.py'))
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper.publish_json(path, value)


def stamp(seconds, separator):
    milliseconds = round(seconds * 1000)
    hours, milliseconds = divmod(milliseconds, 3600000)
    minutes, milliseconds = divmod(milliseconds, 60000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02}{separator}{milliseconds:03}'


def segment_rows(generated):
    rows = []
    for segment in generated:
        start, end, text = segment.start, segment.end, segment.text
        if (not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                or not math.isfinite(start) or not math.isfinite(end)
                or not 0 <= start <= end or not isinstance(text, str) or not text.strip()):
            raise ValueError('The real model produced an invalid or empty segment.')
        if rows and start < rows[-1]['start']:
            raise ValueError('The real model produced unordered segments.')
        rows.append({'start': start, 'end': end, 'text': text})
    if not rows:
        raise ValueError('The real model produced no transcript.')
    return rows


def formats(rows, metadata):
    text = ' '.join(row['text'].strip() for row in rows) + '\n'
    subtitles = lambda separator: '\n\n'.join(
        f"{i}\n{stamp(row['start'], separator)} --> {stamp(row['end'], separator)}\n{row['text'].strip()}"
        for i, row in enumerate(rows, 1)) + '\n'
    return {'txt': text.encode('utf-8'), 'srt': subtitles(',').encode('utf-8'),
            'vtt': ('WEBVTT\n\n' + subtitles('.')).encode('utf-8'),
            'json': canonical({'segments': rows, 'text': text.rstrip('\n'),
                'duration': metadata['duration'], 'public_model_inference': metadata}) + b'\n'}


def verify_input(row):
    path = Path(row['path'])
    if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1
            or path.stat().st_size != row['bytes'] or sha(path) != row['sha256']):
        raise ValueError('The retained audio differs from the production selection.')
    return path


def run(job):
    def offline(event, arguments):
        if event in {'socket.connect', 'socket.getaddrinfo', 'urllib.Request',
                     'http.client.connect', 'subprocess.Popen'}:
            raise PermissionError('Network and descendant processes are forbidden in public ASR.')
    sys.addaudithook(offline)
    config_path = job / 'job_config.json'
    raw = config_path.read_bytes()
    if len(raw) > 16 * 1024**2:
        raise ValueError('Oversized production ASR configuration.')
    config = json.loads(raw)
    settings = config['settings']
    required = {'task': 'transcribe', 'translation_target': 'en', 'model': 'small',
                'device': 'cpu', 'compute_type': 'int8', 'beam_size': 1,
                'parallel_files': 1, 'vad_filter': False, 'include_headers': False,
                'output_mode': 'separate', 'multilingual': False,
                'condition_on_previous_text': False,
                **{'output_' + kind: True for kind in FORMATS}}
    if set(settings) != set(required) | {'language'} or settings['language'] not in {'uk', 'en'}:
        raise ValueError('Unsupported public qualification settings.')
    if any(settings[key] != value for key, value in required.items()):
        raise ValueError('Public qualification settings changed.')
    manifest_path = Path(config['runtime_manifest'])
    if sha(manifest_path) != config['runtime_manifest_sha256']:
        raise ValueError('The reviewed runtime manifest changed.')
    manifest = json.loads(manifest_path.read_bytes())
    model_files = {name.removeprefix('models/small/'): value
                   for name, value in manifest['files'].items() if name.startswith('models/small/')}
    model_identity = hashlib.sha256(canonical(model_files)).hexdigest()
    root = Path(__file__).resolve().parent
    expected = json.loads((root / 'package-versions.json').read_bytes())
    versions = {name: importlib.metadata.version(name) for name in expected}
    if versions != expected:
        raise ValueError('The selected public inference dependency closure changed.')
    from faster_whisper import WhisperModel
    native_probe = None
    if sys.platform == 'win32':
        spec = importlib.util.spec_from_file_location('public_native_probe', root / 'native_probe.py')
        native_probe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native_probe)
        native_probe.require_bundled_native_modules({}, Path(sys.executable).parent, phase='worker_imports')
    model = WhisperModel(str(Path(config['models_dir']) / 'small'), device='cpu',
                         compute_type='int8', cpu_threads=2, num_workers=1, local_files_only=True)
    result_root = Path(config['results_root']) / config['run_id']
    result_root.mkdir(exist_ok=False)
    inputs, outputs = [], []
    total = len(config['inputs'])
    if not 1 <= total <= 2:
        raise ValueError('The public graph selects one or two authored recordings.')
    for index, row in enumerate(config['inputs']):
        source = verify_input(row)
        generated, info = model.transcribe(str(source), language=settings['language'],
            task='transcribe', beam_size=1, vad_filter=False, condition_on_previous_text=False)
        rows = segment_rows(generated)
        verify_input(row)
        metadata = {'engine': 'faster-whisper', 'version': versions['faster-whisper'],
                    'model_revision': manifest['revision'], 'model_sha256': model_identity,
                    'input_sha256': row['sha256'], 'language': info.language,
                    'duration': info.duration, 'source': 'verified-retained-public-audio',
                    'private_supplied_worker': 'NOT_RUN'}
        for kind, data in formats(rows, metadata).items():
            name = f'transcript-{index + 1:04}.{kind}'
            with (result_root / name).open('xb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            outputs.append({'path': name, 'format': kind, 'source_indexes': [index],
                            'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        inputs.append({**row, 'effective_settings': settings,
                       'model_sha256': model_identity, 'runtime_sha256': config['runtime_manifest_sha256']})
        publish(job / 'job_status.json', {'protocol': PROTOCOL, 'run_id': config['run_id'],
            'state': 'processing', 'done': index + 1, 'failed': 0, 'total': total, 'active_files': []})
    if native_probe is not None:
        native_probe.require_bundled_native_modules({}, Path(sys.executable).parent, phase='worker_inference')
    if sha(config_path) != hashlib.sha256(raw).hexdigest():
        raise ValueError('The captured production ASR configuration changed during inference.')
    payload = {'run_id': config['run_id'], 'job_root': str(job),
               'job_config_sha256': hashlib.sha256(raw).hexdigest(), 'results_root': str(result_root),
               'output_settings': {name: settings[name] for name in OUTPUT_KEYS},
               'inputs': inputs, 'outputs': outputs}
    receipt = job / 'logs/completion-v1.json'
    publish(receipt, {'schema': PROTOCOL, 'payload': payload,
                      'sha256': hashlib.sha256(canonical(payload)).hexdigest()})
    publish(job / 'job_status.json', {'protocol': PROTOCOL, 'run_id': config['run_id'],
        'state': 'completed', 'done': total, 'failed': 0, 'total': total,
        'active_files': [], 'completion_sha256': sha(receipt)})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-dir', type=Path, required=True)
    args = parser.parse_args()
    run(args.job_dir.resolve(strict=True))
