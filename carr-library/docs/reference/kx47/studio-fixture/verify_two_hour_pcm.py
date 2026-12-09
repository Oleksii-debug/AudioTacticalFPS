"""Source-only PCM scale probe: 8 kHz, professional 48 kHz, or full RF64 production. Generated tones, not speech."""
import hashlib
from fractions import Fraction
import json
import math
from pathlib import Path
import resource
import shutil
import struct
import subprocess
import sys
import time
import wave

from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import render_project
from carr_library.ui.audio_studio import StudioController
from verify_role_pcm import verify_role_pcm

RATE = 8000
CHAPTERS = 12
CUT = 6
LINE_SECONDS = 300
MIN_FRAMES = RATE * CHAPTERS * 2 * LINE_SECONDS
DISK_BUDGET_MB = 8192
MIN_FREE_GIB = 4

def require(condition, message):
    if not condition:
        raise AssertionError(message)

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))

class LongToneVoice:
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'res03_long_pcm_tone': 1, 'voice': voice, 'seconds': LINE_SECONDS, 'rate': RATE}

    def synthesize(self, text, output, *, voice, language, cancelled=lambda: False, **kwargs):
        self.calls.append((voice, language, text))
        key = json.dumps([voice, language, text], ensure_ascii=False).encode('utf-8')
        frequency = 300 + int.from_bytes(hashlib.sha256(key).digest()[:4], 'big') % 1200
        block = struct.pack('<' + 'h' * RATE, *(
            round(4000 * math.sin(i * frequency * math.tau / RATE)) for i in range(RATE)))
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, RATE, RATE * LINE_SECONDS, 'NONE', 'not compressed'))
            for _ in range(LINE_SECONDS):
                if cancelled():
                    raise RenderCancelled('Synthetic scale probe cancelled')
                stream.writeframesraw(block)
        return output

def container_id(path):
    with path.open('rb') as stream:
        return stream.read(4).decode('ascii')

def srt_stamp(frame, rate):
    ms = round(Fraction(frame * 1000, rate))
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'

def pcm_payload_sha256(paths):
    """Hash concatenated measured PCM bytes, without allocating a second master."""
    digest = hashlib.sha256()
    for path in paths:
        info = wav_info(path)
        require(info.data_size == info.frames * 4, 'Expected stereo PCM16: ' + path.name)
        with path.open('rb') as stream:
            stream.seek(info.data_offset)
            remaining = info.data_size
            while remaining:
                block = stream.read(min(1024 * 1024, remaining))
                require(bool(block), 'Truncated PCM: ' + path.name)
                digest.update(block)
                remaining -= len(block)
    return digest.hexdigest()


def assert_native_pcm(path, ffmpeg):
    # Compare independently decoded PCM with the payload validated by the
    # production parser. No extra multi-GiB file is created.
    info = wav_info(path)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        digest = hashlib.sha256()
        remaining = info.data_size
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            require(bool(block), 'Truncated PCM: ' + path.name)
            digest.update(block)
            remaining -= len(block)
    decoded = subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror',
                              '-i', str(path), '-map', '0:a:0', '-c:a', 'pcm_s16le',
                              '-f', 'hash', '-hash', 'sha256', '-'],
                             check=True, capture_output=True, text=True, timeout=600)
    require(decoded.stdout.strip() == 'SHA256=' + digest.hexdigest(),
            'Decoded PCM hash mismatch: ' + path.name)
    return digest.hexdigest()

def main():
    global RATE, LINE_SECONDS, MIN_FRAMES, DISK_BUDGET_MB, MIN_FREE_GIB
    if len(sys.argv) not in (4, 5) or (len(sys.argv) == 5 and sys.argv[4] not in ('professional', 'rf64')):
        raise SystemExit('usage: verify_two_hour_pcm.py ROOT FFMPEG SOURCE_SHA [professional|rf64]')
    mode = sys.argv[4] if len(sys.argv) == 5 else 'legacy'
    if mode == 'professional':
        RATE, LINE_SECONDS = 48000, 150
        DISK_BUDGET_MB, MIN_FREE_GIB = 10240, 10
    elif mode == 'rf64':
        # 24 x 933 s = 22,392 s, just beyond the PCM16 stereo RIFF limit.
        RATE, LINE_SECONDS = 48000, 933
        DISK_BUDGET_MB, MIN_FREE_GIB = 65536, 70
    MIN_FRAMES = RATE * CHAPTERS * 2 * LINE_SECONDS
    root, ffmpeg = (Path(value).resolve() for value in sys.argv[1:3])
    source_sha = sys.argv[3]
    root.mkdir(exist_ok=False)
    require(shutil.disk_usage(root).free >= MIN_FREE_GIB * 1024**3,
            f'Need at least {MIN_FREE_GIB} GiB free disk')
    private = root / 'separate-library'
    private.mkdir()
    script = [f'[output format=mp3 sample_rate={RATE} stems=true disk_budget_mb={DISK_BUDGET_MB}]',
              '[role Guide voice=fixture:guide language=en pan=left]',
              '[role Guest voice=fixture:guest language=uk pan=right]']
    expected = []
    for i in range(1, CHAPTERS + 1):
        script.append(f'# Chapter {i}')
        for role, line in [('Guide', f'Synthetic chapter {i}, line A.'),
                           ('Guest', f'Синтетична глава {i}, репліка Б.')]:
            script.append(f'{role}: {line}')
            expected.append(line)
    source = '\n'.join(script) + '\n'
    original = root / 'original.txt'
    original.write_bytes(source.encode('utf-8'))
    original_hash = sha(original)
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.new(source, title=f'RES-03 {RATE} Hz synthetic PCM', input_kind='script')
    saved = studio.save(root / 'project.json')
    studio.open(saved)
    engine = LongToneVoice()
    cancel = False
    samples = []

    def usage(phase):
        # Logical file sizes at explicit checkpoints, not OS allocated blocks or true peak.
        logical = sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
        samples.append({'phase': phase, 'logical_bytes': logical,
                        'filesystem_free_bytes': shutil.disk_usage(root).free})

    def progress(message):
        nonlocal cancel
        if message.startswith('Chapter ') and ' is complete' in message:
            usage(message)
        if message.startswith(f'Chapter {CUT} is complete'):
            cancel = True

    def render(**kwargs):
        return render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg, **kwargs)

    usage('initial')
    started = time.monotonic()
    try:
        render(cancelled=lambda: cancel, on_status=progress)
    except RenderCancelled:
        pass
    else:
        raise AssertionError('Expected cancellation at midpoint')
    cancel_seconds = time.monotonic() - started
    require(len(engine.calls) == CUT * 2, 'Unexpected calls before cancel')
    require(read_json(root / 'render-journal.json')['state'] == 'cancelled', 'No cancelled journal')
    require(not list((root / 'renders').glob('*/complete.json')), 'Cancelled output published')
    usage('cancelled')
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    started = time.monotonic()
    result = render(on_status=lambda message: usage(message)
                    if message.startswith('Chapter ') and ' is complete' in message else None)
    resume_seconds = time.monotonic() - started
    expected_requests = [
        ('fixture:guide', 'en', text) if i % 2 == 0 else
        ('fixture:guest', 'uk', text) for i, text in enumerate(expected)]
    require(engine.calls == expected_requests, 'Unexpected synthesis, voice, language or repeated calls')
    usage('complete')
    require(result['status'] == 'complete', 'No complete output')
    require(result['frames'] == MIN_FRAMES, 'Master frame count differs from the exact synthetic programme')
    folder = Path(result['output']).parent
    require(Path(result['output']).name == 'master.mp3', 'Unexpected output format')
    timeline = read_json(folder / 'timeline.json')
    require(timeline['sample_rate'] == RATE, 'Timeline rate mismatch')
    require(len(timeline['chapters']) == CHAPTERS, 'Chapter count mismatch')
    cursor = 0
    for i, chapter in enumerate(timeline['chapters'], 1):
        require(chapter['start_frame'] == cursor, 'Chapter gap or overlap')
        end = chapter['end_frame']
        require(end - cursor >= RATE * LINE_SECONDS * 2, 'Chapter audio truncated')
        info = wav_info(folder / f'chapter-{i:06d}.wav')
        require((info.rate, info.channels, info.frames) == (RATE, 2, end - cursor),
                'Chapter WAV geometry mismatch')
        if mode == 'rf64':
            require(container_id(folder / f'chapter-{i:06d}.wav') == 'RIFF', 'Small chapter is not RIFF')
        cursor = end
    master = wav_info(folder / 'master.wav')
    require((master.rate, master.channels, master.frames) == (RATE, 2, cursor)
            and cursor == result['frames'], 'Master PCM geometry mismatch')
    # The unprocessed master is the ordered concatenation of the chapters.
    # This catches a swapped/repeated chapter even when every duration agrees.
    chapter_pcm_sha = pcm_payload_sha256(
        folder / f'chapter-{i:06d}.wav' for i in range(1, CHAPTERS + 1))
    master_pcm_sha = pcm_payload_sha256([folder / 'master.wav'])
    require(chapter_pcm_sha == master_pcm_sha, 'Master PCM differs from ordered chapters')
    require(len(result['stem_names']) >= 2, 'Role stems missing')
    for name in result['stem_names']:
        info = wav_info(folder / name)
        require((info.rate, info.channels, info.frames) == (RATE, 2, cursor),
                'Stem geometry mismatch')
    role_pcm = verify_role_pcm(folder, result, expected_requests, RATE, LINE_SECONDS,
                               wav_info=wav_info)
    containers = {}
    pcm_hashes = {}
    if mode == 'rf64':
        require(cursor * 4 > 0xffffffff, 'Test does not cross the RIFF size limit')
        for name in ['master.wav', *result['stem_names']]:
            path = folder / name
            containers[name] = container_id(path)
            require(containers[name] == 'RF64', 'Oversized WAV is not RF64: ' + name)
            pcm_hashes[name] = assert_native_pcm(path, ffmpeg)
    lines = timeline['lines']
    require([line['text'] for line in lines] == expected, 'Subtitle text changed')
    require([line['role'] for line in lines] == ['Guide', 'Guest'] * CHAPTERS,
            'Measured dialogue role changed')
    for index, line in enumerate(lines):
        require((line['start_frame'], line['end_frame']) ==
                (index * RATE * LINE_SECONDS, (index + 1) * RATE * LINE_SECONDS),
                f'Incorrect exact line interval: {index + 1}')
    require(all(line['end_frame'] - line['start_frame'] >= RATE * LINE_SECONDS
                and 0 <= line['start_frame'] < line['end_frame'] <= cursor for line in lines),
            'Line interval truncated or invalid')
    require(all(a['end_frame'] <= b['start_frame'] for a, b in zip(lines, lines[1:])),
            'Unexpected dialogue overlap')
    srt = (folder / 'subtitles.srt').read_text(encoding='utf-8')
    require(srt.count(' --> ') == len(expected) and all(line in srt for line in expected),
            'SRT cue mismatch')
    cues = srt.strip().split('\n\n')
    require(len(cues) == len(lines), 'SRT block count mismatch')
    for i, (cue, line) in enumerate(zip(cues, lines), 1):
        fields = cue.splitlines()
        require(fields == [str(i), srt_stamp(line['start_frame'], RATE) + ' --> ' +
                           srt_stamp(line['end_frame'], RATE), line['role'] + ': ' + line['text']],
                f'SRT does not match measured line {i}')
    manifest = read_json(folder / 'complete.json')
    for record in manifest['files']:
        p = folder / record['name']
        require(p.stat().st_size == record['size'] and sha(p) == record['sha256'],
                'Output hash/size mismatch: ' + record['name'])
    # Decode the entire MP3. At 48 kHz count actual stereo PCM bytes without
    # retaining a second hour-long file; this tests gapless frame geometry.
    decoded_frames = None
    if RATE == 48000:
        with (root / 'mp3-decode-errors.txt').open('wb') as errors:
            with subprocess.Popen([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-i',
                                   str(folder / 'master.mp3'), '-map', '0:a:0', '-f', 's16le',
                                   '-acodec', 'pcm_s16le', '-'], stdout=subprocess.PIPE,
                                  stderr=errors) as decoder:
                count = 0
                while chunk := decoder.stdout.read(1024 * 1024):
                    count += len(chunk)
                require(decoder.wait(timeout=300) == 0, 'MP3 decode failed')
        require(count % 4 == 0, 'Partial stereo PCM frame')
        decoded_frames = count // 4
        require(decoded_frames == cursor, f'MP3 decoded frames {decoded_frames} != master {cursor}')
    else:
        subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-i', str(folder / 'master.mp3'),
                        '-f', 'null', '-'], check=True, timeout=300)
    before = len(engine.calls)
    receipt_hash = sha(folder / 'complete.json')
    started = time.monotonic()
    replay = render()
    replay_seconds = time.monotonic() - started
    require(replay['run_key'] == result['run_key'] and len(engine.calls) == before,
            'Identical replay triggered synthesis')
    require(sha(folder / 'complete.json') == receipt_hash, 'Replay replaced receipt')
    require(studio.draft.source_text == source and sha(original) == original_hash,
            'Original source changed')
    usage('replay')
    receipt = {'source_sha': source_sha, 'status': 'PASS', 'synthetic_pcm_only': True,
               'mode': mode, 'containers': containers, 'native_pcm_sha256': pcm_hashes,
               **role_pcm,
               'ordered_chapter_pcm_sha256': chapter_pcm_sha,
               'master_pcm_sha256': master_pcm_sha, 'exact_voice_language_requests': len(expected_requests),
               'exact_line_intervals': len(lines),
               'exact_srt_cues': len(cues),
               'sample_rate': RATE, 'chapters': CHAPTERS, 'lines': len(lines),
               'frames': cursor, 'duration_seconds': cursor / RATE,
               'cancelled_calls': CUT * 2, 'resume_calls': before - CUT * 2,
               'avoided_resume_calls': CUT * 2, 'replay_calls': len(engine.calls) - before,
               'cancel_wall_seconds': cancel_seconds, 'resume_wall_seconds': resume_seconds,
               'replay_wall_seconds': replay_seconds,
               'python_peak_rss_kib_linux': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               'max_terminated_child_rss_kib_linux': resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
               'checkpoint_disk_samples': samples, 'manifest_sha256': receipt_hash,
               'mp3_full_decode': 'PASS', 'mp3_decoded_frames': decoded_frames,
               'real_voice': 'NOT_RUN', 'NVDA': 'NOT_RUN',
               'native_keyboard': 'NOT_RUN', 'listening_quality': 'NOT_RUN'}
    (root / 'scale-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt), flush=True)

if __name__ == '__main__':
    main()
