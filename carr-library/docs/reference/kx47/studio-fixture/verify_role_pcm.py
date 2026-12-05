"""Independent, bounded exact-PCM oracle for the two-role scale fixture only."""
from contextlib import ExitStack
import hashlib
import json
import math
import struct


def verify_role_pcm(folder, result, requests, rate, line_seconds, *, wav_info):
    """Verify every frame of the master and both stems against authored tones.

    This is deliberately not a generic production verifier: the scale fixture
    declares two alternating roles, hard pans, no clips/music and low-amplitude
    one-second periodic signals. Do not apply it to mastered or mixed speech.
    """
    names = ['stem-001.wav', 'stem-002.wav']
    labels = dict(zip(names, ('Guide', 'Guest')))
    if result.get('stem_names') != names or result.get('stem_labels') != labels:
        raise AssertionError('Scale fixture role-to-stem mapping differs')
    if rate <= 0 or line_seconds <= 0 or not requests:
        raise AssertionError('Invalid scale fixture geometry')
    frames = len(requests) * rate * line_seconds
    with ExitStack() as stack:
        streams = []
        for name in ['master.wav', *names]:
            path = folder / name
            info = wav_info(path)
            if (info.rate, info.channels, info.frames, info.data_size) != (rate, 2, frames, frames * 4):
                raise AssertionError('Invalid scale PCM geometry: ' + name)
            stream = stack.enter_context(path.open('rb'))
            stream.seek(info.data_offset)
            streams.append(stream)
        # Whole-second blocks preserve the exact periodic phase without ever
        # allocating a chapter, a stem or an additional multi-GiB file.
        block_seconds = max(1, min(5, 1024 * 1024 // (rate * 4)))
        zeros = bytes(rate * 4 * block_seconds)
        for index, request in enumerate(requests):
            voice, language, _ = request
            side = index % 2
            if (voice, language) != (('fixture:guide', 'en'), ('fixture:guest', 'uk'))[side]:
                raise AssertionError(f'Unexpected scale role request at line {index + 1}')
            key = json.dumps(list(request), ensure_ascii=False).encode('utf-8')
            frequency = 300 + int.from_bytes(hashlib.sha256(key).digest()[:4], 'big') % 1200
            stereo = [0] * (rate * 2)
            stereo[side::2] = [round(4000 * math.sin(i * frequency * math.tau / rate))
                               for i in range(rate)]
            one_second = struct.pack('<' + 'h' * len(stereo), *stereo)
            for second in range(0, line_seconds, block_seconds):
                seconds = min(block_seconds, line_seconds - second)
                active = one_second * seconds
                silence = zeros[:len(active)]
                expected = (active, active, silence) if side == 0 else (active, silence, active)
                for name, stream, payload in zip(['master.wav', *names], streams, expected):
                    if stream.read(len(payload)) != payload:
                        raise AssertionError(f'Wrong role PCM: {name}, line {index + 1}, second {second}')
    return {'exact_role_pcm_intervals': len(requests), 'exact_role_pcm_frames_per_file': frames,
            'exact_role_pcm_files': 3}
