"""Exercise real receipt publication and media/export verification together.

The existing synthetic worker emits known text; it does not recognize speech.
The media containers, bridge execution, receipts and FFmpeg decoding are real.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import wave

import pytest
from scripts import supplied_asr_v43_bridge as bridge
from tests.test_res07_bridge_run import job_fixture
from verify_subtitle_exports import verify_exports


@pytest.fixture
def media_job(job_fixture):
    job, _, _ = job_fixture
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    assert ffmpeg and ffprobe, 'Qualification requires local FFmpeg and FFprobe'
    config_path = job / 'job_config.json'
    config = json.loads(config_path.read_bytes())
    root = Path(config['inputs'][0]['root'])
    pcm = root / 'uk.wav'
    with wave.open(str(pcm), 'wb') as out:
        out.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        out.writeframes(bytes(32000))
    video = root / 'en.mp4'
    subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=black:s=32x32:r=25:d=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=1',
                    '-c:v', 'mpeg4', '-c:a', 'aac', '-movflags', '+faststart', str(video)],
                   check=True, timeout=30)
    (root / 'en.wav').unlink()
    return job, config_path, config, (pcm, video), ffprobe, ffmpeg


def _prepare(config_path, config, sources, language):
    config['settings']['language'] = language
    config['inputs'] = [dict(path=str(p), root=str(p.parent), relative=p.name,
                            bytes=p.stat().st_size, sha256=sha256(p.read_bytes()).hexdigest())
                        for p in sources]
    config_path.write_text(json.dumps(config), encoding='utf-8')


def _published(job):
    receipt_path = job / 'logs/completion-v1.json'
    raw = receipt_path.read_bytes()
    receipt = json.loads(raw)
    payload = receipt['payload']
    assert receipt['sha256'] == sha256(bridge.canonical(payload)).hexdigest()
    status = json.loads((job / 'job_status.json').read_bytes())
    assert status['state'] == 'completed'
    assert status['completion_sha256'] == sha256(raw).hexdigest()
    assert status['done'] == len(payload['inputs'])
    return payload


def _exports(payload, index):
    rows = [r for r in payload['outputs'] if r['source_indexes'] == [index]]
    assert len(rows) == 4
    files = {r['format']: Path(payload['results_root']) / r['path'] for r in rows}
    assert set(files) == set(bridge.FORMATS)
    hashes = {r['format']: r['sha256'] for r in rows}
    hashes['media'] = payload['inputs'][index]['sha256']
    return files, hashes


@pytest.mark.parametrize('language', ['auto', 'en'])
def test_bridge_retained_video_and_four_exports(media_job, language):
    job, config_path, config, sources, ffprobe, ffmpeg = media_job
    if language == 'en':
        sources = sources[1:]
    _prepare(config_path, config, sources, language)
    bridge.run(job)
    payload = _published(job)
    assert len(payload['outputs']) == 4 * len(sources)
    for index, source in enumerate(sources):
        files, hashes = _exports(payload, index)
        opts = {'ffprobe': ffprobe, 'ffmpeg': ffmpeg} if source.suffix == '.mp4' else {}
        report = verify_exports(source, files, hashes, **opts)
        assert report['formats']['srt']['cues'] == report['formats']['vtt']['cues'] == 1
        assert report['formats']['txt']['status'] == 'MATCH'
        assert report['inference'] == report['receipt_authentication'] == 'NOT_RUN'
        if source.suffix == '.mp4':
            assert report['video']['decoded_sample_duration'] == 'MEASURED_PCM_FRAMES'
            assert report['video']['duration_ms'] == 1000
        else:
            assert report['pcm']['frames'] == 16000


def test_bridge_receipt_digest_rejects_later_export_change(media_job):
    job, config_path, config, sources, ffprobe, ffmpeg = media_job
    video = sources[1]
    _prepare(config_path, config, [video], 'en')
    bridge.run(job)
    files, hashes = _exports(_published(job), 0)
    files['srt'].write_bytes(files['srt'].read_bytes().replace(b'world', b'WORLD'))
    with pytest.raises(ValueError, match='Export digest mismatch: srt'):
        verify_exports(video, files, hashes, ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_synthetic_worker_completion_is_not_video_decode_evidence(media_job):
    job, config_path, config, sources, ffprobe, ffmpeg = media_job
    video = sources[1]
    raw = video.read_bytes()
    video.write_bytes(raw[:len(raw) * 2 // 3])
    _prepare(config_path, config, [video], 'en')
    # The intentionally synthetic worker never decodes the retained bytes.
    # Its internally consistent receipt therefore cannot certify decodability.
    bridge.run(job)
    files, hashes = _exports(_published(job), 0)
    with pytest.raises(ValueError, match='FFmpeg audio decode|frame count'):
        verify_exports(video, files, hashes, ffprobe=ffprobe, ffmpeg=ffmpeg)
