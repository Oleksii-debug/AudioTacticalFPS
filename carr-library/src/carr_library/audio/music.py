"""Local original score generation and optional verified MusicGen inference.

The procedural engine composes notes, writes MIDI and delegates all waveform
synthesis/mixing to FFmpeg. It is not neural music or a sampled instrument.
Long scores are disk-backed, hash-checked chunks, never a full in-memory wave.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import struct
import sys
import tempfile
import wave

from .engines import EngineUnavailable, _binary, _number, _output, _publish, _run
from .jobs import atomic_json, publish_noreplace, regular_file
from .models import MUSIC_KEYS, MusicDirection
from .model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path, offline_environment, read_json, _read_json_snapshot


COMPOSER_VERSION = 'procedural-score-2'
MOODS = ('calm', 'suspense', 'bright', 'sad', 'neutral', 'energetic', 'dark')
SOUND_CUES = ('door', 'click', 'chime', 'noise')
MUSICGEN_SOURCE = '896ec7c47f5e5d1e5aa1e4b260c4405328bf009d'
ACESTEP_SOURCE = 'ca1e85fe9430179831e6bc6be790c332190a3866'
FLUIDSYNTH_API_SOURCE = '5500b60788287ceb7297f628f75c488d2720f61a'


DIRECTION_REVISION = 1
ACESTEP_FLOAT_PEAK_REVISION = 2
MUSICGEN_FLOAT_PEAK_REVISION = 2
# General MIDI program numbers, zero-based. Procedural audio remains explicitly
# labelled a tone preview; the selected instruments are carried in its SMF.
INSTRUMENT_PROGRAMS = {'piano': (0, 0), 'strings': (48, 48), 'organ': (19, 16),
                       'brass': (61, 60), 'woodwind': (73, 71), 'mallet': (11, 8),
                       'synth': (80, 89)}


def _neural_worker_seed(seed):
    """Preserve the pinned adapters' 31-bit seed mapping, not a 63-bit promise."""
    return seed % (2**31)


def _acestep_outpaint_mode(options):
    """Keep independent windows as the default; require an explicit reviewed profile."""
    mode = options.get('continuation_mode', 'independent')
    if mode not in ('independent', 'right-outpaint-v1'):
        raise ModelManifestError('Unknown ACE-Step continuation mode.')
    if mode == 'right-outpaint-v1':
        seconds = options.get('chunk_seconds', 30)
        if type(seconds) is not int or not 10 <= seconds <= 115:
            raise ModelManifestError('ACE-Step outpainting requires integer chunk seconds from 10 to 115.')
        return True
    return False


def _acestep_outpaint_end(new_frames):
    """Plan a 5-second parent context plus complete 40 ms latent cells at 48 kHz."""
    rate, cell, context = 48000, 1920, 240000
    if type(new_frames) is not int or not 1 <= new_frames <= 115 * rate:
        raise ValueError('ACE-Step outpainting requires 1 frame through 115 seconds.')
    cells = max(250, (context + new_frames + cell - 1) // cell)
    end = cells * cell / rate
    # The reviewed upstream floors both PCM padding and latent-mask indices.
    if int((end - 5) * rate) < cells * cell - context or int(end * rate // cell) < cells:
        end = math.nextafter(end, math.inf)
    if (int((end - 5) * rate) != cells * cell - context or
            int(end * rate // cell) != cells or end > 120):
        raise ValueError('ACE-Step outpainting geometry cannot be represented safely.')
    return end


def _direction_options(direction):
    if direction is None:
        return {}
    if type(direction) is not MusicDirection:
        raise ValueError('Choose a validated music direction.')
    return {'direction': direction}


def _bar_beats(direction):
    return 4 if direction is None else direction.quarter_beats


def _bar_frame_span(sample_rate, tempo, direction):
    """Use one unrounded sample grid for notes, MIDI and four-bar windows."""
    return sample_rate * _bar_beats(direction) * 60 / tempo


def _prompt(mood, tempo, direction):
    legacy = f'Original instrumental music, no vocals, {mood} mood, {tempo:g} beats per minute.'
    if direction is None:
        return legacy
    return (legacy + f' {direction.genre} composition; {direction.instrumentation}; '
            f'{direction.key} {direction.mode}; {direction.meter} meter; '
            f'{direction.intensity * 100:g} percent musical intensity.')


@dataclass(frozen=True)
class Note:
    start: int
    end: int
    pitch: int
    velocity: int
    channel: int


def _settings(duration, mood, tempo, seed, gain, sample_rate):
    # The rounded PCM frame count, not a fixed 48 kHz duration, is the lower bound.
    duration = _number(duration, 0, 1e12, 'Music duration in seconds')
    if mood not in MOODS:
        raise ValueError('Choose a supported music mood: ' + ', '.join(MOODS) + '.')
    tempo = _number(tempo, 30, 240, 'Music tempo in beats per minute')
    _number(gain, 0, 1, 'Music source gain')
    if type(seed) is not int or not 0 <= seed <= 2**63 - 1:
        raise ValueError('Music seed must be a nonnegative 63-bit integer.')
    if type(sample_rate) is not int or sample_rate not in (8000, 16000, 22050, 24000, 44100, 48000, 96000):
        raise ValueError('Choose a supported music sample rate.')
    frames = round(duration * sample_rate)
    if frames < 1:
        raise ValueError('Music duration is shorter than one sample.')
    return frames, tempo


def _notes_for_bars(first_bar, bar_count, *, sample_rate, tempo, mood, seed, total_frames, direction=None):
    """Compose a bounded group of bars with stable per-bar random decisions."""
    _direction_options(direction)
    minor = mood in ('suspense', 'sad', 'dark') if direction is None else direction.mode == 'minor'
    scale = (0, 2, 3, 5, 7, 8, 10) if minor else (0, 2, 4, 5, 7, 9, 11)
    root = (57 if minor else 60) if direction is None else 60 + MUSIC_KEYS.index(direction.key)
    progression = (0, 5, 3, 4) if minor else (0, 3, 5, 4)
    if direction is not None:
        progression = {'ambient': (0, 3, 0, 4), 'cinematic': progression,
                       'classical': (0, 3, 4, 0), 'electronic': (0, 5, 3, 4)}[direction.genre]
    bar_frames = _bar_frame_span(sample_rate, tempo, direction)
    notes = []
    for bar in range(first_bar, first_bar + bar_count):
        start = round(bar * bar_frames)
        if start >= total_frames:
            break
        end = min(total_frames, round((bar + 1) * bar_frames))
        random_source = random.Random(hashlib.sha256(f'{seed}/{bar}/{mood}'.encode('ascii')).digest())
        degree = progression[bar % len(progression)]
        for step in (0, 2, 4):
            pitch = root - 12 + scale[(degree + step) % 7] + 12 * ((degree + step) // 7)
            velocity = 44 if mood == 'calm' else 50
            if direction is not None:
                velocity = round(velocity * direction.intensity)
            notes.append(Note(start, end, pitch, velocity, 1))
        melody_steps = (4 if mood in ('calm', 'sad') else 8) if direction is None else {
            'ambient': 2, 'cinematic': 4, 'classical': 6, 'electronic': 8}[direction.genre]
        for position in range(melody_steps):
            begin = round((bar + position / melody_steps) * bar_frames)
            stop = min(total_frames, round((bar + (position + .85) / melody_steps) * bar_frames))
            if begin >= total_frames or stop <= begin:
                break
            selection = (degree + random_source.choice((0, 2, 4, 6))) % 7
            pitch = root + scale[selection] + (12 if mood in ('bright', 'energetic') and position % 3 == 0 else 0)
            velocity = random_source.randrange(54, 79)
            if direction is not None:
                velocity = round(velocity * direction.intensity)
            notes.append(Note(begin, stop, pitch, velocity, 0))
    return tuple(notes)


def _vlq(value):
    if type(value) is not int or not 0 <= value <= 0x0fffffff:
        raise ValueError('MIDI event interval exceeds its format limit.')
    result = [value & 0x7f]
    while value >> 7:
        value >>= 7
        result.insert(0, (value & 0x7f) | 0x80)
    return bytes(result)


def _write_midi_event(stream, delta, message, cancelled):
    """Split long silent gaps into legal SMF deltas without sounding notes."""
    while delta > 0x0fffffff:
        if cancelled():
            raise InterruptedError('Music generation cancelled.')
        # Empty text meta-event: no channel, tempo, or audible state change.
        stream.write(_vlq(0x0fffffff) + b'\xff\x01\x00')
        delta -= 0x0fffffff
    stream.write(_vlq(delta) + message)


def _midi_wire_timing_revision(tempo):
    """Keep the old clock only when the SMF tempo is exactly representable."""
    from fractions import Fraction
    return 1 if Fraction(str(tempo)) * round(60_000_000 / tempo) != 60_000_000 else None


def _write_midi(path, *, frames, sample_rate, mood, tempo, seed, cancelled,
                first_bar=0, start_frame=0, direction=None):
    """Write SMF type 0 incrementally; no full-project event list in RAM."""
    ticks = 480
    micros = round(60_000_000 / tempo)
    end_frame = start_frame + frames
    # SMF playback uses the integer tempo field. Map absolute PCM endpoints
    # onto that clock, then subtract the rounded origin for each MIDI window.
    # This avoids accumulated drift and independently rounded chunk offsets.
    if _midi_wire_timing_revision(tempo) is not None:
        from fractions import Fraction
        tick_rate = Fraction(ticks * 1_000_000, micros * sample_rate)
        origin_tick = round(start_frame * tick_rate)
        def tick_at(frame):
            return round(frame * tick_rate) - origin_tick
    else:
        def tick_at(frame):
            return round((frame - start_frame) / sample_rate * tempo / 60 * ticks)
    direction_options = _direction_options(direction)
    bar_count = math.ceil(end_frame / _bar_frame_span(sample_rate, tempo, direction))
    last_tick = 0
    if cancelled():
        raise InterruptedError('Music generation cancelled.')
    with Path(path).open('xb') as stream:
        stream.write(b'MThd' + struct.pack('>IHHH', 6, 0, 1, ticks))
        stream.write(b'MTrk\x00\x00\x00\x00')
        stream.write(b'\x00\xff\x51\x03' + micros.to_bytes(3, 'big'))
        if direction is None:
            stream.write(b'\x00\xc0\x04\x00\xc1\x58')
        else:
            numerator, denominator = (int(part) for part in direction.meter.split('/'))
            stream.write(b'\x00\xff\x58\x04' + bytes((numerator, denominator.bit_length() - 1, 24, 8)))
            signatures = ((0, 7, 2, -3, 4, -1, 6, 1, -4, 3, -2, 5) if direction.mode == 'major'
                          else (-3, 4, -1, -6, 1, -4, 3, -2, -7, 0, -5, 2))
            stream.write(b'\x00\xff\x59\x02' + bytes((signatures[MUSIC_KEYS.index(direction.key)] & 255,
                                                       int(direction.mode == 'minor'))))
            first_program, second_program = INSTRUMENT_PROGRAMS[direction.instrumentation]
            stream.write(bytes((0, 0xc0, first_program, 0, 0xc1, second_program)))
        for first in range(first_bar, bar_count, 4):
            if cancelled():
                raise InterruptedError('Music generation cancelled.')
            notes = _notes_for_bars(first, min(4, bar_count-first), sample_rate=sample_rate,
                                    tempo=tempo, mood=mood, seed=seed, total_frames=end_frame, **direction_options)
            if cancelled():
                raise InterruptedError('Music generation cancelled.')
            events = []
            for note in notes:
                # MIDI treats velocity-zero Note On as Note Off; omit the silent pair.
                if note.velocity == 0:
                    continue
                begin = max(0, tick_at(note.start))
                end = max(begin + 1, tick_at(note.end))
                events.extend(((begin, 1, bytes((0x90 + note.channel, note.pitch, note.velocity))),
                               (end, 0, bytes((0x80 + note.channel, note.pitch, 0)))))
            for tick, _, message in sorted(events):
                _write_midi_event(stream, tick - last_tick, message, cancelled)
                last_tick = tick
        if cancelled():
            raise InterruptedError('Music generation cancelled.')
        end_tick = max(last_tick, tick_at(end_frame))
        _write_midi_event(stream, end_tick - last_tick, b'\xff\x2f\x00', cancelled)
        size = stream.tell() - 22
        if size > 0xffffffff:
            raise ValueError('The MIDI track exceeds the selected file format; split the score into chapters.')
        stream.seek(18)
        stream.write(struct.pack('>I', size))
        stream.flush()
        os.fsync(stream.fileno())
        if cancelled():
            raise InterruptedError('Music generation cancelled.')


def _wave_frames(path):
    """Use the shared bounded RIFF/RF64 validator for music checkpoints."""
    from .ffmpeg import wav_info
    info = wav_info(path)
    if info.channels != 1:
        raise ValueError('Expected mono PCM16 music output.')
    return {'frames': info.frames, 'sample_rate': info.rate,
            'channels': info.channels, 'sample_width': 2}


def _atomic_json(path, data):
    atomic_json(local_path(path, must_exist=False), data)


@contextmanager
def _temporary_music_text(directory, *, suffix, text):
    """Own a unique, closed ASCII input for FFmpeg; never reuse a sibling name."""
    descriptor, name = tempfile.mkstemp(prefix='.music-', suffix=suffix, dir=directory)
    path = Path(name)
    try:
        with os.fdopen(descriptor, 'w', encoding='ascii', newline='\n') as stream:
            stream.write(text)
        yield path
    finally:
        path.unlink(missing_ok=True)


def _legacy_filter_script(build):
    """Select the file-valued filter option for the observed FFmpeg 6 family.

    Modern FFmpeg (including the packaged Windows runtime) retains the new
    option. No retry after an engine failure and no unbounded inline graph.
    """
    return re.match(rb'ffmpeg version n?6\.', build) is not None


def _render_procedural_chunk(path, *, first_bar, start_frame, frame_count, total_frames, sample_rate,
                             tempo, mood, seed, gain, ffmpeg, cancelled, direction=None,
                             legacy_filter_script=False):
    notes = _notes_for_bars(first_bar, 4, sample_rate=sample_rate, tempo=tempo,
                            mood=mood, seed=seed, total_frames=total_frames, **_direction_options(direction))
    graph, labels = [], []
    for number, note in enumerate(notes):
        start = max(start_frame, note.start) - start_frame
        end = min(start_frame + frame_count, note.end) - start_frame
        if end <= start:
            continue
        length = end - start
        frequency = 440 * 2 ** ((note.pitch - 69) / 12)
        fade = min(max(1, round(sample_rate * .018)), max(1, length // 4))
        graph.append(f'sine=frequency={frequency:.10f}:sample_rate={sample_rate},'
                     f'atrim=end_sample={length},afade=t=in:ss=0:ns={fade},'
                     f'afade=t=out:ss={max(0,length-fade)}:ns={fade},'
                     f'volume={note.velocity/100:.6f},adelay={start}S:all=1[n{number}]')
        labels.append(f'[n{number}]')
    if not labels:
        raise ValueError('The score contains no notes in this chunk.')
    graph.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0,'
                 f'volume={gain:.8f},apad=whole_len={frame_count},atrim=end_sample={frame_count}[music]')
    # Keep the numeric filter graph outside the Windows command-line limit.
    # FFmpeg 6 needs the legacy file option; FFmpeg 9 removed it.
    filter_option = '-filter_complex_script' if legacy_filter_script else '-/filter_complex'
    filters = ';\n'.join(graph)
    if len(filters) > 24000:
        raise ValueError('The bounded music filter graph exceeds its size budget.')
    with _temporary_music_text(Path(path).parent, suffix='.filters', text=filters) as script:
        diagnostics = _run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-filter_complex_threads', '1',
              filter_option, script, '-map', '[music]', '-ar', str(sample_rate), '-ac', '1',
              '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', path],
             timeout=max(120, frame_count / sample_rate * 10), cancelled=cancelled,
             env=offline_environment(), return_stderr=True)
        if diagnostics:
            raise EngineUnavailable('Local procedural music rendering reported an error.')


_MUSICGEN_WORKER = r'''
import json, math, os, pathlib, sys, wave
request = json.loads(sys.stdin.buffer.read())
def offline_audit(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.sendto', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('Local MusicGen worker denies network and child-process execution')
sys.addaudithook(offline_audit)
import torch
from audiocraft.models import MusicGen
torch.manual_seed(request['seed'])
model = MusicGen.get_pretrained(request['root'], device=request['device'])
prompt_audio = None
prompt_frames = 0
if request['previous']:
    import numpy as np
    with wave.open(request['previous'], 'rb') as source:
        count = min(source.getnframes(), source.getframerate() * 5)
        source.setpos(source.getnframes() - count)
        pcm = np.frombuffer(source.readframes(count), dtype='<i2').astype('float32') / 32768
        prompt_audio = torch.from_numpy(pcm).reshape(1, -1)
        prompt_rate = source.getframerate()
        prompt_frames = round(count * model.sample_rate / prompt_rate)
seconds = math.ceil((request['duration'] + prompt_frames / model.sample_rate) * 50) / 50
if seconds > model.max_duration:
    raise ValueError('This model context is shorter than the selected continuation chunk')
model.set_generation_params(duration=seconds, extend_stride=min(18,model.max_duration-1))
with torch.no_grad():
    if prompt_audio is None:
        generated = model.generate([request['prompt']], progress=False)[0]
    else:
        generated = model.generate_continuation(prompt_audio, prompt_rate,
                    descriptions=[request['prompt']], progress=False)[0][:, prompt_frames:]
    samples = generated.detach().float().cpu()
    if samples.ndim != 2 or samples.shape[0] not in (1, 2) or not torch.isfinite(samples).all():
        raise ValueError('MusicGen returned invalid PCM')
    # Keep finite decoder samples above full scale until the parent applies
    # the selected source gain. Quantizing here would irreversibly flatten
    # those samples even when the final attenuated PCM would not clip.
    import soundfile as sf
    sf.write(request['output'], samples.transpose(0,1).contiguous().numpy(),
             model.sample_rate, format='WAV', subtype='FLOAT')
print(json.dumps({'frames': samples.shape[1], 'sample_rate': model.sample_rate,
                  'channels':samples.shape[0], 'engine':'musicgen'}))
'''


@contextmanager
def _musicgen_context(previous, directory, cancelled, *, expected_sha256=None,
                      max_parent_bytes=8 * 1024**2, require_full_context=False):
    """Give isolated neural workers a bounded canonical PCM16 context."""
    if previous is not None and require_full_context and not expected_sha256:
        raise ValueError('ACE-Step continuation requires an accepted parent hash.')
    if previous is None:
        yield None
        return
    from .ffmpeg import wav_info, _write_header
    from .jobs import file_identity, regular_file, verified_reader

    def check():
        if cancelled():
            raise InterruptedError('Music generation cancelled before context preparation.')

    check()
    with tempfile.TemporaryDirectory(prefix='.musicgen-context-', dir=directory) as temporary:
        context = Path(temporary) / 'previous.wav'
        identity = file_identity(regular_file(previous))
        if expected_sha256 is not None:
            # Bind the actual context bytes to the accepted checkpoint hash.
            # MusicGen uses at most 25 seconds; the explicit ACE-Step mode
            # allows up to 115 seconds at 48 kHz under its larger byte budget.
            # Copy and hash the same descriptor, then parse only the private copy.
            if identity[2] > max_parent_bytes:
                raise ValueError(('ACE-Step' if require_full_context else 'MusicGen') + ' continuation checkpoint exceeds its byte budget.')
            snapshot = Path(temporary) / 'checkpoint.wav'
            digest = hashlib.sha256()
            with verified_reader(previous, expected_identity=identity) as source, snapshot.open('xb') as target:
                remaining = identity[2]
                while remaining:
                    check()
                    block = source.read(min(remaining, 65536))
                    if not block:
                        raise ValueError('MusicGen continuation checkpoint was truncated.')
                    digest.update(block)
                    target.write(block)
                    remaining -= len(block)
            check()
            if digest.hexdigest() != expected_sha256:
                raise ValueError(('ACE-Step' if require_full_context else 'MusicGen') + ' continuation checkpoint does not match the accepted parent hash.')
            previous = snapshot
            identity = file_identity(regular_file(previous))
        # Bind the header and copy to the same admitted file, not just its name.
        info = wav_info(previous, expected_identity=identity)
        if info.channels != 1:
            raise ValueError('Expected mono PCM16 MusicGen continuation context.')
        if require_full_context and (info.rate != 48000 or info.frames < 240000):
            raise ValueError('ACE-Step continuation requires five seconds of accepted 48 kHz PCM.')
        frames = min(info.frames, info.rate * 5)
        remaining = frames * 2
        with verified_reader(previous, expected_identity=identity) as source:
            source.seek(info.data_offset + (info.frames - frames) * 2)
            with context.open('xb') as target:
                _write_header(target, frames, info.rate, 1)
                while remaining:
                    check()
                    block = source.read(min(remaining, 65536))
                    if not block:
                        raise ValueError('MusicGen continuation context was truncated.')
                    target.write(block)
                    remaining -= len(block)
        if expected_sha256 is not None:
            snapshot.unlink()
        check()
        yield context


def _musicgen_small_text_encoder(manifest, cancelled):
    """Check the exact previously qualified MusicGen-small cache layout."""
    # Other model revisions may name a different encoder in their checkpoint.
    if (getattr(manifest, 'model_id', None), getattr(manifest, 'revision', None)) != (
            'facebook/musicgen-small', '4c8334b02c6ec4e8664a91979669a501ec497792'):
        return
    inventory = dict(manifest.files)
    prefix = 'hf-cache/hub/models--t5-base/'

    def required(name):
        if cancelled():
            raise InterruptedError('Music generation cancelled during text-encoder preflight.')
        if name not in inventory:
            raise ModelManifestError('The reviewed MusicGen text-encoder cache is incomplete: ' + name)
        asset = manifest.asset(name)
        if not asset.is_file() or asset.stat().st_size == 0:
            raise ModelManifestError('The reviewed MusicGen text-encoder cache asset is empty or invalid: ' + name)
        return asset

    # Bind the actual selector bytes used below to the reviewed inventory,
    # even if a different installed snapshot would also pass structural checks.
    ref_name = prefix + 'refs/main'
    ref = required(ref_name)
    with ref.open('rb') as stream:
        revision = stream.read(64)
    if cancelled():
        raise InterruptedError('Music generation cancelled during text-encoder preflight.')
    if not re.fullmatch(rb'[0-9a-f]{40}', revision):
        raise ModelManifestError('The reviewed MusicGen text-encoder cache reference is invalid.')
    if hashlib.sha256(revision).hexdigest() != inventory[ref_name]:
        raise ModelManifestError('The reviewed MusicGen text-encoder cache reference changed after verification.')
    snapshot = prefix + 'snapshots/' + revision.decode('ascii') + '/'
    required(snapshot + 'config.json')
    for choices in (('model.safetensors', 'pytorch_model.bin'), ('tokenizer.json', 'spiece.model')):
        present = [snapshot + name for name in choices if snapshot + name in inventory]
        if not present:
            raise ModelManifestError('The reviewed MusicGen text-encoder cache is incomplete: ' + ' or '.join(choices))
        for name in present:
            required(name)
    if cancelled():
        raise InterruptedError('Music generation cancelled during text-encoder preflight.')


def _musicgen_profile(manifest, cancelled=lambda: False):
    """Reject an invalid local profile before creating a score checkpoint."""
    options = manifest.settings
    if options.get('source_revision') != MUSICGEN_SOURCE:
        raise ModelManifestError('Pin the reviewed AudioCraft source revision in the model profile.')
    device = options.get('device', 'cpu')
    if device not in ('cpu', 'cuda'):
        raise ModelManifestError('Choose the explicitly supported local MusicGen device.')
    python_path = options.get('python')
    if not isinstance(python_path, str):
        raise ModelManifestError('Select the manifest-listed Python executable for local MusicGen.')
    executable = _binary(manifest.asset(python_path))
    if cancelled():
        raise InterruptedError('Music generation cancelled before cache validation.')
    cache = manifest.root / 'hf-cache'
    if not cache.is_dir():
        raise ModelManifestError('Install the required local text-encoder cache before using MusicGen.')
    local_path(cache)
    _musicgen_small_text_encoder(manifest, cancelled)
    return executable, device, cache


def _neural_cache_environment(environment, cache, *, transformers_cache=None):
    """Bind new and legacy Hugging Face model cache selectors to this job."""
    hub = cache / 'hub'
    transformers_cache = hub if transformers_cache is None else transformers_cache
    selected = {
        'HF_HOME': str(cache),
        'HF_HUB_CACHE': str(hub),
        'HUGGINGFACE_HUB_CACHE': str(hub),
        'TRANSFORMERS_CACHE': str(transformers_cache),
        'PYTORCH_TRANSFORMERS_CACHE': str(transformers_cache),
        'PYTORCH_PRETRAINED_BERT_CACHE': str(transformers_cache),
        'HF_MODULES_CACHE': str(cache / 'modules'),
        'HF_ASSETS_CACHE': str(cache / 'assets'),
        'HUGGINGFACE_ASSETS_CACHE': str(cache / 'assets'),
        'HF_XET_CACHE': str(cache / 'xet'),
    }
    # Case-insensitive removal also avoids ambiguous Windows process variables.
    result = {key: value for key, value in environment.items() if key.upper() not in selected}
    result.update(selected)
    return result


def _render_musicgen_chunk(path, *, frame_count, sample_rate, mood, tempo, seed, gain, ffmpeg,
                          manifest, previous, cancelled, description='', direction=None, previous_sha256=None):
    options = manifest.settings
    executable, device, cache = _musicgen_profile(manifest, cancelled)
    # Build the inventory index once: rebuilding it for every cache file is quadratic.
    listed = dict(manifest.files)
    for file in cache.rglob('*'):
        if cancelled():
            raise InterruptedError('Music generation cancelled during cache validation.')
        if file.is_file() and file.relative_to(manifest.root).as_posix() not in listed:
            raise ModelManifestError('Every text-encoder cache asset must be listed in the verified manifest.')
    if cancelled():
        raise InterruptedError('Music generation cancelled before worker preparation.')
    environment = _neural_cache_environment(offline_environment(), cache)
    environment.update(AUDIOCRAFT_CACHE_DIR=str(manifest.root), TORCH_HOME=str(manifest.root / 'torch-cache'))
    prompt = _prompt(mood, tempo, direction)
    if description:
        prompt += ' ' + description
    # Never reuse or remove a pre-existing sibling file as neural scratch data.
    with tempfile.TemporaryDirectory(prefix='.musicgen-', dir=Path(path).parent) as temporary:
        stage = Path(temporary)
        raw = stage / 'raw.wav'
        request = {'root': str(manifest.root), 'device': device, 'seed': _neural_worker_seed(seed),
                   'duration': frame_count / sample_rate, 'previous': None,
                   'prompt': prompt, 'output': str(raw)}
        check = lambda: _stage_budget(stage, cancelled, live=True)
        with _musicgen_context(previous, stage, cancelled, expected_sha256=previous_sha256) as context:
            request['previous'] = str(context) if context is not None else None
            if _stage_budget(stage, cancelled):
                raise InterruptedError('Music generation cancelled before worker launch.')
            result = _run([executable, '-I', '-B', '-u', '-c', _MUSICGEN_WORKER],
                          data=json.dumps(request, ensure_ascii=True).encode('utf-8'),
                          timeout=options.get('timeout_seconds', 3600), cancelled=check,
                          env=environment, cwd=manifest.root, output=raw)
            if _stage_budget(stage, cancelled):
                raise InterruptedError('Music generation cancelled before chunk validation.')
        from .model_manifest import _unique_object
        error = 'MusicGen worker receipt does not match its actual PCM output.'
        if not isinstance(result, bytes) or len(result) > 1024:
            raise ValueError(error)
        try:
            receipt = json.loads(result, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc:
            raise ValueError(error) from exc
        from .ffmpeg import wav_info
        from .jobs import file_identity, verified_reader
        identity = file_identity(regular_file(raw))
        # Keep the same validated raw PCM leased across the FFmpeg read.
        # Windows rejects competing writers; POSIX detects changed identity.
        with verified_reader(raw, expected_identity=identity):
            info = wav_info(raw, expected_identity=identity, allow_float32=True)
            expected = {'engine': 'musicgen', 'frames': info.frames,
                        'sample_rate': info.rate, 'channels': info.channels}
            if (not isinstance(receipt, dict) or receipt != expected or
                    any(type(receipt[key]) is not int for key in ('frames', 'sample_rate', 'channels'))):
                raise ValueError(error)
            if info.seconds + .04 < frame_count / sample_rate:
                raise ValueError('MusicGen returned a truncated chunk.')
            if file_identity(regular_file(raw)) != identity:
                raise RuntimeError('Neural music PCM changed before conversion.')
            # The pinned worker always emits IEEE float32. An integer payload
            # may already have clipped before the requested gain was applied.
            if info.data_size != info.frames * info.channels * 4:
                raise ValueError('MusicGen worker must return IEEE float32 WAV; integer fallback is disabled.')
            filters = (f'volume={gain:.8f}:precision=double,aresample={sample_rate},'
                       f'apad=whole_len={frame_count},atrim=end_sample={frame_count}')
            filters = _guard_float_music_filters(raw, filters, frame_count=frame_count,
                sample_rate=sample_rate, ffmpeg=ffmpeg, cancelled=cancelled)
            diagnostics = _run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-xerror', '-nostdin', '-protocol_whitelist', 'file',
                  '-f', 'wav', '-i', raw, '-af', filters, '-ar', str(sample_rate),
                  '-ac', '1', '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', path],
                 cancelled=cancelled, timeout=120, env=offline_environment(), return_stderr=True)
            if diagnostics:
                raise EngineUnavailable('Local MusicGen chunk conversion reported an error.')


# Reused public interfaces from PR103, adapted to this renderer's manifest,
# checkpoint and cancellation contracts. Source/weight preparation is explicit.
_ACESTEP_ENTRYPOINTS = {
    'inference.py': 'f43827def02a1122e2de483961b04f16544e4da9108eed9e42fd529175c15df5',
    'core/generation/handler/init_service_orchestrator.py': 'df1e3ac43db9018793adae343760b43c56e7e81648cfcd057730162352c49d72',
    'core/generation/handler/init_service_downloads.py': '02a95f2293dc0cd82ff5046816503668f8339157ba0b18715e061f3142999f8f',
}


def _reviewed_text(value, label, maximum=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or '\x00' in value:
        raise ModelManifestError(f'Record the reviewed {label} in the local music profile.')
    return value


def _validate_fluidsynth_cli_config_version(version):
    # Since 2.5, FluidSynth loads system/user configs even with explicit -f.
    # Do not silently admit that unqualified CLI configuration stack.
    if not isinstance(version, str) or not re.fullmatch(r'2\.\d+\.\d+', version):
        raise ModelManifestError('Pin the installed FluidSynth 2.x runtime version.')
    if int(version.split('.')[1]) >= 5:
        raise ModelManifestError('FluidSynth CLI configuration isolation requires a reviewed pre-2.5 runtime; use the library backend.')


# Match the pinned ACE-Step model_downloader._contains_model_weights names.
# A complete inventory proves identity, not that it contains model weights.
_ACESTEP_WEIGHT_NAMES = (
    'model.safetensors', 'model.safetensors.index.json',
    'pytorch_model.bin', 'pytorch_model.bin.index.json',
    'diffusion_pytorch_model.safetensors', 'diffusion_pytorch_model.safetensors.index.json',
    'diffusion_pytorch_model.bin', 'diffusion_pytorch_model.bin.index.json',
)


def _acestep_index_shards(manifest, prefix, name, inventory, cancelled):
    """Check a bounded, reviewed index without deserializing any weights."""
    relative = prefix + '/' + name
    asset = manifest.asset(relative)
    try:
        index, digest = _read_json_snapshot(asset, max_bytes=16 * 1024**2)
    except (ValueError, OSError, RecursionError) as exc:
        raise ModelManifestError('ACE-Step weights artifact index is unreadable or invalid.') from exc
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
    if digest != inventory[relative]:
        raise ModelManifestError('ACE-Step weights artifact index changed after verification.')
    mapping = index.get('weight_map') if isinstance(index, dict) else None
    if not isinstance(mapping, dict) or not mapping:
        raise ModelManifestError('ACE-Step weights artifact index requires a nonempty weight_map.')
    suffix = '.safetensors' if name.endswith('.safetensors.index.json') else '.bin'
    seen = set()
    for tensor, shard in mapping.items():
        if cancelled():
            raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
        if (not isinstance(tensor, str) or not tensor.strip()
                or not isinstance(shard, str) or not shard.endswith(suffix)
                or any(c in shard for c in ('/', '\\', ':', '\x00'))):
            raise ModelManifestError('ACE-Step weights artifact index contains an invalid shard reference.')
        if shard in seen:
            continue
        seen.add(shard)
        shard_relative = prefix + '/' + shard
        if shard_relative not in inventory:
            raise ModelManifestError('ACE-Step weights artifact index references an unlisted shard.')
        shard_path = manifest._asset(shard_relative, inventory)
        if not shard_path.is_file() or shard_path.stat().st_size == 0:
            raise ModelManifestError('ACE-Step weights artifact index references an empty or invalid shard.')


def _acestep_component_weights(manifest, component, cancelled):
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
    prefix = 'checkpoints/' + component
    manifest.directory(prefix)
    inventory = dict(manifest.files)
    found = False
    for name in _ACESTEP_WEIGHT_NAMES:
        if cancelled():
            raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
        relative = prefix + '/' + name
        if relative in inventory:
            asset = manifest.asset(relative)
            if not asset.is_file() or asset.stat().st_size == 0:
                raise ModelManifestError(f'ACE-Step checkpoint contains an empty or invalid weights artifact: {component}.')
            if name.endswith('.index.json'):
                _acestep_index_shards(manifest, prefix, name, inventory, cancelled)
            found = True
    if not found:
        raise ModelManifestError(f'ACE-Step checkpoint has no recognized weights artifact: {component}.')
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')


def _acestep_required_json(manifest, relative, inventory, cancelled, *, max_bytes=1024**2):
    """Read only bounded, inventoried configuration bytes, not model code."""
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
    if relative not in inventory:
        raise ModelManifestError(f'ACE-Step configuration artifact is missing: {relative}.')
    try:
        value, digest = _read_json_snapshot(manifest.asset(relative), max_bytes=max_bytes)
    except (ValueError, OSError, RecursionError) as exc:
        raise ModelManifestError(f'ACE-Step configuration artifact is invalid: {relative}.') from exc
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
    if digest != inventory[relative]:
        raise ModelManifestError(f'ACE-Step configuration artifact changed after verification: {relative}.')
    if not isinstance(value, dict) or not value:
        raise ModelManifestError(f'ACE-Step configuration artifact requires a nonempty object: {relative}.')
    return value


def _acestep_bpe_fallback(manifest, prefix, inventory, cancelled):
    """Check the text BPE fallback before invoking the reviewed tokenizer."""
    vocab = _acestep_required_json(manifest, prefix + 'vocab.json', inventory, cancelled,
                                   max_bytes=16 * 1024**2)
    for token, index in vocab.items():
        if cancelled():
            raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
        if not token or type(index) is not int or index < 0:
            raise ModelManifestError('ACE-Step tokenizer vocab.json requires nonempty tokens and nonnegative integer IDs.')
    merges = prefix + 'merges.txt'
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
    if merges not in inventory:
        raise ModelManifestError('ACE-Step tokenizer requires tokenizer.json or vocab.json and merges.txt.')
    # Interpret precisely the bytes whose digest is compared to the inventory.
    # Do not validate a second unbound read after hashing the path.
    from .jobs import verified_reader
    maximum = 16 * 1024**2
    try:
        asset = manifest.asset(merges)
        if not asset.is_file() or not 0 < asset.stat().st_size <= maximum:
            raise ValueError('Invalid BPE merges size.')
        with verified_reader(asset) as stream:
            raw = stream.read(maximum + 1)
        if not 0 < len(raw) <= maximum:
            raise ValueError('Invalid BPE merges size.')
    except InterruptedError:
        raise
    except (ValueError, OSError, RuntimeError) as exc:
        raise ModelManifestError('ACE-Step tokenizer merges.txt is invalid.') from exc
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
    if hashlib.sha256(raw).hexdigest() != inventory[merges]:
        raise ModelManifestError('ACE-Step tokenizer merges.txt changed after verification.')
    try:
        lines = raw.decode('utf-8').split('\n')
    except UnicodeError as exc:
        raise ModelManifestError('ACE-Step tokenizer merges.txt is not UTF-8.') from exc
    pairs = 0
    for line_number, line in enumerate(lines):
        if cancelled():
            raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
        line = line.rstrip('\r')
        if not line.strip() or (line_number == 0 and line.startswith('#version:')):
            continue
        if '\x00' in line or len(line.split()) != 2:
            raise ModelManifestError('ACE-Step tokenizer merges.txt requires two tokens per merge.')
        pairs += 1
    if not pairs:
        raise ModelManifestError('ACE-Step tokenizer merges.txt requires at least one merge.')


def _acestep_configuration(manifest, selected, cancelled):
    inventory = dict(manifest.files)
    for component in ('vae', 'Qwen3-Embedding-0.6B', selected):
        _acestep_required_json(manifest, f'checkpoints/{component}/config.json',
                               inventory, cancelled)
    prefix = 'checkpoints/Qwen3-Embedding-0.6B/'
    _acestep_required_json(manifest, prefix + 'tokenizer_config.json', inventory, cancelled)
    # The reviewed Qwen pack provides a fast tokenizer and the BPE fallback.
    # This profile admits either; if the fast file is present it must be valid.
    fast = prefix + 'tokenizer.json'
    if fast in inventory:
        tokenizer = _acestep_required_json(manifest, fast, inventory, cancelled,
                                            max_bytes=16 * 1024**2)
        if not isinstance(tokenizer.get('model'), dict) or not tokenizer['model']:
            raise ModelManifestError('ACE-Step tokenizer.json requires a nonempty model object.')
    else:
        _acestep_bpe_fallback(manifest, prefix, inventory, cancelled)
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')


def _verify_music_manifest(model, cancelled):
    """Apply the independent-file policy at every music admission boundary."""
    if model.engine == 'ace-step':
        model.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
    else:
        model.verify(cancelled=cancelled, require_complete=True)



def _verify_music_manifest_for_publication(model, cancelled):
    """Keep synchronous progress observers outside checkpoint/WAV authority checks."""
    from ..progress import without_progress_observers
    with without_progress_observers():
        _verify_music_manifest(model, cancelled)



# The upstream mismatch helper returns [] even if the authoritative variant
# directory is absent. Pin the selected model-code copies independently of
# the user-authored inventory; a matching but altered pair is not sufficient.
_ACESTEP_VARIANT_CODE = {
    'turbo': {
        'configuration_acestep_v15.py': '5f15aa79fe793bba3c00b6992dd193a269954950603d5031ecd7703b0fa69da1',
        'modeling_acestep_v15_turbo.py': '71b22e01b490bd9e149e4c0c5da2e1f512126f3ab3316e0ae97779af84d19512',
    },
    'base': {
        'configuration_acestep_v15.py': '5f15aa79fe793bba3c00b6992dd193a269954950603d5031ecd7703b0fa69da1',
        'modeling_acestep_v15_base.py': 'f3edaa0f86ce174c0c6703a8d80442673783ba96515a0fa84126a9b605b0919d',
        'apg_guidance.py': '33985a589f3af4f3daff071b71cae68da1bf971070da7c27223acbea9f5f2ae7',
    },
    'sft': {
        'configuration_acestep_v15.py': '5f15aa79fe793bba3c00b6992dd193a269954950603d5031ecd7703b0fa69da1',
        'modeling_acestep_v15_base.py': '421f520cd8d2b1d01dbbc8d236e522aff58b0e2bbf6144c4f5f3510e8a0539d4',
        'apg_guidance.py': '33985a589f3af4f3daff071b71cae68da1bf971070da7c27223acbea9f5f2ae7',
    },
}
_ACESTEP_COMMON_CONFIG = '0d66f38eba6a3d1665c9449a1a52724d68354477bc88dcf02389640e3602a0c7'


def _acestep_checkpoint_code(manifest, selected, cancelled):
    """Admit the selected pinned model code before initialization or execution."""
    variant = selected.removeprefix('acestep-v15-')
    package = manifest.settings['package_dir'] + '/acestep/models/'
    checkpoint = 'checkpoints/' + selected + '/'
    inventory = dict(manifest.files)
    required = [(package + 'common/configuration_acestep_v15.py', _ACESTEP_COMMON_CONFIG)]
    for name, expected in _ACESTEP_VARIANT_CODE[variant].items():
        required.extend(((package + variant + '/' + name, expected),
                         (checkpoint + name, expected)))
    for relative, expected in required:
        if cancelled():
            raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
        if inventory.get(relative) != expected:
            raise ModelManifestError(f'ACE-Step reviewed model code is missing or differs: {relative}.')
        if digest_file(manifest.asset(relative), cancelled=cancelled, max_bytes=1024**2) != expected:
            raise ModelManifestError(f'ACE-Step reviewed model code changed after verification: {relative}.')
    if cancelled():
        raise InterruptedError('ACE-Step checkpoint preflight cancelled.')


def _music_profile(manifest, engine, cancelled=lambda: False):
    options = manifest.settings
    _number(options.get('timeout_seconds', 3600), 1, 86400, 'Music worker time budget')
    if engine == 'fluidsynth':
        if options.get('api_source_revision') != FLUIDSYNTH_API_SOURCE:
            raise ModelManifestError('Pin the reviewed FluidSynth API source revision.')
        _reviewed_text(options.get('runtime_license'), 'FluidSynth runtime license')
        version = options.get('runtime_version')
        if not isinstance(version, str) or not re.fullmatch(r'2\.\d+\.\d+', version):
            raise ModelManifestError('Pin the installed FluidSynth 2.x runtime version.')
        soundfont = manifest.asset(options.get('soundfont'))
        if soundfont.suffix.lower() not in ('.sf2', '.sf3'):
            raise ModelManifestError('Select an explicitly reviewed SF2 or SF3 SoundFont.')
        _reviewed_text(options.get('output_rights_notice'), 'SoundFont output rights and attribution')
        backend = options.get('backend', 'cli')
        if backend == 'cli':
            _validate_fluidsynth_cli_config_version(version)
            _binary(manifest.asset(options.get('executable')))
        elif backend == 'library':
            manifest.asset(options.get('library'))
        else:
            raise ModelManifestError('Choose the FluidSynth CLI or shared-library backend explicitly.')
    elif engine == 'musicgen':
        _musicgen_profile(manifest, cancelled)
    elif engine == 'ace-step':
        if options.get('source_revision') != ACESTEP_SOURCE:
            raise ModelManifestError('Pin the reviewed ACE-Step 1.5 source revision.')
        _reviewed_text(options.get('output_rights_notice'), 'ACE-Step output rights')
        _binary(manifest.asset(options.get('python')))
        package = manifest.directory(options.get('package_dir'))
        for name, expected in _ACESTEP_ENTRYPOINTS.items():
            source = package / 'acestep' / name
            if digest_file(source) != expected:
                raise ModelManifestError('Installed ACE-Step entrypoints differ from the reviewed revision.')
        if options.get('device', 'cpu') not in ('cpu', 'cuda'):
            raise ModelManifestError('Choose the explicitly supported ACE-Step CPU or CUDA device.')
        name = options.get('model_name')
        if not isinstance(name, str) or not re.fullmatch(r'acestep-v15-(turbo|base|sft)', name):
            raise ModelManifestError('Choose a reviewed ACE-Step 1.5 turbo, base or SFT checkpoint.')
        # The pinned loader unconditionally loads this tensor from the selected
        # DiT checkpoint. A verified inventory alone can omit a required file.
        if cancelled():
            raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
        latent_relative = f'checkpoints/{name}/silence_latent.pt'
        if latent_relative not in dict(manifest.files):
            raise ModelManifestError('ACE-Step checkpoint requires a listed silence_latent.pt artifact.')
        latent = manifest.asset(latent_relative)
        if not latent.is_file() or latent.stat().st_size == 0:
            raise ModelManifestError('ACE-Step checkpoint requires a nonempty silence_latent.pt artifact.')
        if cancelled():
            raise InterruptedError('ACE-Step checkpoint preflight cancelled.')
        for component in ('vae', 'Qwen3-Embedding-0.6B', name):
            _acestep_component_weights(manifest, component, cancelled)
        _acestep_configuration(manifest, name, cancelled)
        _acestep_checkpoint_code(manifest, name, cancelled)
        _number(options.get('chunk_seconds', 30), 10, 120, 'ACE-Step chunk seconds')
        if _acestep_outpaint_mode(options):
            # Bind the exact padding/mask implementations used by the geometry probe,
            # independently of the caller-authored complete package inventory.
            for relative, expected in {
                'core/generation/handler/padding_utils.py': '7d95e4f2eb2593a8b3eecab4f52f7fb9b1ef925d',
                'core/generation/handler/conditioning_masks.py': '7973c6a4285af2f072506d3673e0edff547d24ac',
            }.items():
                source = package / 'acestep' / relative
                if cancelled():
                    raise InterruptedError('ACE-Step outpainting preflight cancelled.')
                if source.stat().st_size > 1024**2:
                    raise ModelManifestError('ACE-Step outpainting source exceeds its reviewed size.')
                data = source.read_bytes()
                blob = hashlib.sha1(f'blob {len(data)}\0'.encode('ascii') + data).hexdigest()
                if blob != expected:
                    raise ModelManifestError('ACE-Step outpainting source differs from the reviewed revision.')
        threads = options.get('threads', 2)
        steps = options.get('inference_steps', 8 if name.endswith('turbo') else 32)
        if type(threads) is not int or not 1 <= threads <= 64 or type(steps) is not int or not 1 <= steps <= 100:
            raise ModelManifestError('Select bounded integer thread and inference step counts.')


_FLUIDSYNTH_WORKER = r'''
import ctypes as c, json, math, os, pathlib, sys
job = json.loads(sys.stdin.buffer.read())
def audit(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.sendto', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('Local FluidSynth worker denies network and child commands')
sys.addaudithook(audit)
dll_directory = os.add_dll_directory(str(pathlib.Path(job['library']).parent)) if os.name == 'nt' else None
lib = c.CDLL(job['library'])
def function(name, result, *arguments):
    value = getattr(lib, name); value.restype = result; value.argtypes = arguments
    return value
pointer, integer, string = c.c_void_p, c.c_int, c.c_char_p
version = function('fluid_version_str', string)().decode('ascii')
if version != job['runtime_version']:
    raise RuntimeError('The FluidSynth runtime version differs from its reviewed profile')
create_settings = function('new_fluid_settings', pointer)
delete_settings = function('delete_fluid_settings', None, pointer)
setnum = function('fluid_settings_setnum', integer, pointer, string, c.c_double)
setint = function('fluid_settings_setint', integer, pointer, string, integer)
setstr = function('fluid_settings_setstr', integer, pointer, string, string)
create_synth = function('new_fluid_synth', pointer, pointer)
delete_synth = function('delete_fluid_synth', None, pointer)
sfload = function('fluid_synth_sfload', integer, pointer, string, integer)
create_player = function('new_fluid_player', pointer, pointer)
delete_player = function('delete_fluid_player', None, pointer)
add = function('fluid_player_add', integer, pointer, string)
play = function('fluid_player_play', integer, pointer)
stop = function('fluid_player_stop', integer, pointer)
join = function('fluid_player_join', integer, pointer)
create_renderer = function('new_fluid_file_renderer', pointer, pointer)
delete_renderer = function('delete_fluid_file_renderer', None, pointer)
process_block = function('fluid_file_renderer_process_block', integer, pointer)
settings = create_settings()
synth = player = renderer = None
def checked(status):
    if status != 0:
        raise RuntimeError('FluidSynth rejected a fixed rendering operation')
try:
    if not settings:
        raise RuntimeError('FluidSynth settings allocation failed')
    for key, value in [('synth.sample-rate', job['sample_rate']), ('synth.gain', .5)]:
        checked(setnum(settings, key.encode(), value))
    for key, value in [('synth.reverb.active', 0), ('synth.chorus.active', 0),
                       ('synth.cpu-cores', 1), ('audio.period-size', 64)]:
        checked(setint(settings, key.encode(), value))
    for key, value in [('player.timing-source', 'sample'), ('audio.file.name', job['output']),
                       ('audio.file.type', 'wav'), ('audio.file.format', 's16')]:
        checked(setstr(settings, key.encode(), value.encode('utf-8')))
    synth = create_synth(settings)
    if not synth or sfload(synth, job['soundfont'].encode('utf-8'), 1) < 0:
        raise RuntimeError('FluidSynth could not load the reviewed SoundFont')
    player = create_player(synth)
    if not player:
        raise RuntimeError('FluidSynth player allocation failed')
    checked(add(player, job['midi'].encode('utf-8')))
    checked(play(player))
    renderer = create_renderer(synth)
    if not renderer:
        raise RuntimeError('FluidSynth file renderer allocation failed')
    # The public sample-clock file renderer advances MIDI without a live device.
    # Stop at the explicitly selected frame budget instead of an unbounded tail.
    for block in range(math.ceil(job['frames'] / 64)):
        checked(process_block(renderer))
finally:
    if player:
        stop(player); join(player)
    if renderer: delete_renderer(renderer)
    if player: delete_player(player)
    if synth: delete_synth(synth)
    if settings: delete_settings(settings)
    if dll_directory: dll_directory.close()
print(json.dumps({'engine': 'fluidsynth', 'runtime_version': version}))
'''


def _measure_music_true_peak(raw, filters, *, frame_count, sample_rate, ffmpeg,
                             cancelled, timeout):
    """Meter the exact selected mono window without publishing an intermediate."""
    from .jobs import file_identity
    from .loudness_measurement import parse_loudnorm_input
    identity = file_identity(regular_file(raw))
    # A one-second floor prevents an unmeasurable report on very short cues.
    measurement = (filters + f',apad=whole_len={max(frame_count, sample_rate)},'
                   'loudnorm=I=-18:TP=-1:LRA=11:print_format=json')
    log = _run([ffmpeg, '-hide_banner', '-loglevel', 'info', '-nostats', '-xerror',
                '-nostdin', '-protocol_whitelist', 'file', '-f', 'wav', '-i', raw,
                '-af', measurement, '-f', 'null', '-'],
               cancelled=cancelled, timeout=timeout, env=offline_environment(), return_stderr=True)
    peak = parse_loudnorm_input(log.decode('utf-8', errors='replace'))['true_peak_dbfs']
    if cancelled():
        raise InterruptedError('Music generation cancelled before peak-safe conversion.')
    if file_identity(regular_file(raw)) != identity:
        raise RuntimeError('Neural music PCM changed during peak measurement.')
    return peak


def _guard_float_music_filters(raw, filters, *, frame_count, sample_rate, ffmpeg, cancelled):
    """Meter the selected float window and apply attenuation before PCM quantization."""
    filters = ('aformat=sample_fmts=dbl,' + filters
               + ',aformat=sample_fmts=dbl:channel_layouts=mono')
    peak = _measure_music_true_peak(raw, filters, frame_count=frame_count,
        sample_rate=sample_rate, ffmpeg=ffmpeg, cancelled=cancelled, timeout=120)
    # Reduce only an overloaded window. The 0.2 dB engineering margin
    # covers meter/PCM rounding; no loudness normalization or upgain.
    if peak is not None and peak > -1.2:
        reduction = 10 ** ((-1.2 - peak) / 20)
        filters += f',volume={reduction:.17g}:precision=double'
    return filters


def _check_music_capacity(path, required, cancelled, message):
    # A Stop observed during the disk query wins over admission or ENOSPC.
    # This is a lower bound, not a reservation against other writers.
    if cancelled():
        raise InterruptedError('Music generation cancelled; verified chunks are saved.')
    free = shutil.disk_usage(path).free
    if cancelled():
        raise InterruptedError('Music generation cancelled; verified chunks are saved.')
    if free < required:
        raise OSError(message)


def _guard_neural_assembly(assembled, *, frames, sample_rate, ffmpeg, cancelled,
                           content_cancelled=None, expected_sha256=None):
    """Guard intersample peaks after joins or fades using uniform attenuation.

    Accepted checkpoint PCM and its identities are never rewritten. If correction
    is needed, stage a second disk-backed WAV, validate it, and replace only the
    unpublished assembly. Do not claim musical continuity from this operation.
    """
    from .jobs import RenderCancelled, sha256_file
    from .media_conversion import _cancellation_queries
    from ..progress import without_progress_observers
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)

    def bound_digest(path, expected, *, query=cancelled):
        try:
            return sha256_file(path, cancelled=query, expected_identity=expected)
        except RenderCancelled as exc:
            raise InterruptedError('Music generation cancelled; verified chunks are saved.') from exc

    with without_progress_observers():
        identity = _retained_music_identity(assembled)
        source_digest = bound_digest(assembled, identity, query=content_cancelled)
        if expected_sha256 is not None and source_digest != expected_sha256:
            raise ValueError('Assembled music changed before neural peak correction.')
    filters = 'aformat=sample_fmts=dbl:channel_layouts=mono'
    timeout = max(300, frames / sample_rate)
    def measure(path):
        return _measure_music_true_peak(path, filters, frame_count=frames,
            sample_rate=sample_rate, ffmpeg=ffmpeg, cancelled=cancelled, timeout=timeout)
    def verify_source(*, query=cancelled):
        if bound_digest(assembled, identity, query=query) != source_digest:
            raise ValueError('Assembled neural music changed during peak correction.')
        _retained_music_identity(assembled, identity)

    peak = measure(assembled)
    verify_source()
    if peak is None or peak <= -1.2:
        if cancelled():
            raise InterruptedError('Music generation cancelled; verified chunks are saved.')
        with without_progress_observers():
            verify_source(query=content_cancelled)
            if content_cancelled():
                raise InterruptedError('Music generation cancelled; verified chunks are saved.')
        return None
    _check_music_capacity(assembled.parent, frames * 2 + 8 * 1024**2, cancelled,
        'Insufficient free disk for neural music peak correction; verified chunks are saved for resume.')
    reduction = 10 ** ((-1.2 - peak) / 20)
    staged = local_path(assembled.with_name('guarded.partial.wav'), must_exist=False)
    if staged.exists():
        _require_private_music_checkpoint(staged)
        staged.unlink()
    try:
        diagnostics = _run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-xerror',
            '-protocol_whitelist', 'file', '-f', 'wav', '-i', assembled,
            '-af', filters + f',volume={reduction:.17g}:precision=double',
            '-ar', str(sample_rate), '-ac', '1', '-c:a', 'pcm_s16le',
            '-rf64', 'auto', '-f', 'wav', '-n', staged],
            cancelled=cancelled, timeout=timeout, env=offline_environment(), return_stderr=True)
        if diagnostics:
            raise EngineUnavailable('Neural music assembly peak correction reported an error.')
        if _wave_frames(staged) != {'frames': frames, 'sample_rate': sample_rate,
                                    'channels': 1, 'sample_width': 2}:
            raise ValueError('Neural music peak correction changed the measured PCM geometry.')
        staged_identity = _retained_music_identity(staged)
        staged_digest = bound_digest(staged, staged_identity)
        corrected = measure(staged)
        if corrected is None or corrected > -1.0:
            raise EngineUnavailable('Corrected neural music assembly still exceeds the true peak ceiling.')
        # Poll arbitrary observers before the complete final authority pass.
        # Otherwise a callback can alter the metered correction after its hash.
        if cancelled():
            raise InterruptedError('Music generation cancelled; verified chunks are saved.')
        with without_progress_observers():
            verify_source(query=content_cancelled)
            if bound_digest(staged, staged_identity, query=content_cancelled) != staged_digest:
                raise ValueError('Corrected neural music changed before publication.')
            if content_cancelled():
                raise InterruptedError('Music generation cancelled; verified chunks are saved.')
            os.replace(staged, assembled)
        return {'revision': 1, 'input_dbtp': peak, 'output_dbtp': corrected,
                'gain_factor': reduction}
    finally:
        staged.unlink(missing_ok=True)


def _convert_music_chunk(raw, output, *, frame_count, sample_rate, gain, ffmpeg, cancelled,
                         skip_frames=0, allow_float32=False):
    from .ffmpeg import wav_info
    info = wav_info(raw, allow_float32=True) if allow_float32 else wav_info(raw)
    if info.seconds + .05 < (skip_frames + frame_count) / sample_rate:
        raise ValueError('The local music engine returned a truncated chunk.')
    # Only the explicitly admitted IEEE float32 route needs this pre-PCM guard.
    # Ordinary integer PCM (including FluidSynth) retains the existing path.
    floating = allow_float32 and info.data_size == info.frames * info.channels * 4
    volume = f'volume={gain:.8f}' + (':precision=double' if floating else '')
    filters = (f'aresample={sample_rate},atrim=start_sample={skip_frames},asetpts=PTS-STARTPTS,'
               f'{volume},apad=whole_len={frame_count},atrim=end_sample={frame_count}')
    if floating:
        filters = _guard_float_music_filters(raw, filters, frame_count=frame_count,
            sample_rate=sample_rate, ffmpeg=ffmpeg, cancelled=cancelled)
    diagnostics = _run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-protocol_whitelist', 'file',
          '-f', 'wav', '-i', raw, '-af', filters, '-ar', str(sample_rate), '-ac', '1',
          '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', output],
         cancelled=cancelled, timeout=120, env=offline_environment(), return_stderr=True)
    if diagnostics:
        raise EngineUnavailable('Local music chunk conversion reported an error.')


def _stage_budget(stage, cancelled, *, maximum=256 * 1024**2, live=False):
    """Bound inventory; tolerate vanished scratch entries only during worker polling."""
    import stat

    if cancelled():
        return True
    root = local_path(stage)
    root_info = root.lstat()
    if not stat.S_ISDIR(root_info.st_mode):
        raise NotADirectoryError('Expected a music worker staging directory.')

    def vanished(candidate):
        # A worker may unlink its own scratch file between scandir and stat.
        # Never ignore a missing root, a replacement, a link or a permission error.
        if not live or candidate == root:
            return False
        local_path(root)
        try:
            local_path(candidate, must_exist=False)
            candidate.lstat()
        except FileNotFoundError:
            return True
        return False

    total = count = 0
    directories = [root]
    while directories:
        if cancelled():
            return True
        directory = directories.pop()
        # scandir streams entries and propagates traversal errors. In contrast,
        # Path.rglob may suppress OSError (including PermissionError).
        try:
            entries = os.scandir(local_path(directory))
        except FileNotFoundError:
            if vanished(directory):
                continue
            raise
        with entries:
            for entry in entries:
                if cancelled():
                    return True
                count += 1
                if count > 4096:
                    raise ValueError('The music worker exceeded its generated file budget.')
                try:
                    path = local_path(entry.path)
                    info = path.lstat()
                    if stat.S_ISDIR(info.st_mode):
                        directories.append(path)
                    elif stat.S_ISREG(info.st_mode):
                        current = regular_file(path)
                        # A generated file must be owned by this private staging
                        # directory, not an alias of a model or another user file.
                        # A concurrent unlink can leave a stat snapshot with
                        # zero links on the same inode. Only confirmed absence
                        # during polling is benign, never a shared/replaced inode.
                        if (info.st_nlink in (0, 1) and current.st_nlink == 0
                                and os.path.samestat(info, current) and vanished(path)):
                            continue
                        if (info.st_nlink != 1 or current.st_nlink != 1
                                or not os.path.samestat(info, current)):
                            raise ValueError('The music worker generated a linked or replaced file.')
                        total += current.st_size
                    else:
                        raise ValueError('The music worker generated a nonregular filesystem entry.')
                except FileNotFoundError:
                    if vanished(Path(entry.path)):
                        continue
                    raise
                if total > maximum:
                    raise ValueError('The music worker exceeded its generated byte budget.')
    if not os.path.samestat(root_info, local_path(root).lstat()):
        raise ValueError('The music worker staging directory was replaced.')
    return bool(cancelled())


def _fluidsynth_clock_period(sample_rate, tempo, backend):
    """Return a bounded whole-second alignment period, or None."""
    from fractions import Fraction
    if backend != 'library':
        return None
    tick_rate = Fraction(480_000_000, round(60_000_000 / tempo))
    period = math.lcm(64 // math.gcd(sample_rate, 64), tick_rate.denominator)
    return period if period <= 32 else None


def _fluidsynth_clock_aligned(sample_rate, tempo, backend):
    return _fluidsynth_clock_period(sample_rate, tempo, backend) is not None


def _fluidsynth_preroll_start(score_start, sample_rate, tempo, backend):
    from fractions import Fraction
    period = _fluidsynth_clock_period(sample_rate, tempo, backend)
    if period is not None:
        return score_start - score_start % (sample_rate * period)
    if backend != 'library':
        return score_start
    # Preserve both the 64-frame synth block and the integer millisecond
    # player clock. Within the bounded prefix choose the origin closest to a
    # MIDI tick encoded by the integer microseconds-per-quarter-note field, preferring less preroll on ties. This is a phase
    # approximation, not a guarantee of identical synthesizer state.
    step = math.lcm(64, sample_rate // math.gcd(sample_rate, 1000))
    end = score_start // step
    start = max(0, (score_start - 32 * sample_rate) // step + 1)
    ratio = Fraction(480_000_000, round(60_000_000 / tempo)) * step / sample_rate
    n,d=ratio.numerator,ratio.denominator
    def phase(i):
        t = i*n % d
        return min(t,d-t), -i
    return min(range(start, end+1), key=phase) * step


def _fluidsynth_preroll_revision(frames, sample_rate, tempo, direction, backend):
    period = _fluidsynth_clock_period(sample_rate, tempo, backend)
    if backend != 'library' or frames <= round(4 * _bar_frame_span(sample_rate, tempo, direction)):
        return None
    # An old nominal-BPM period could be aligned to the wrong SMF clock.
    # Only invalidate multi-chunk library scores whose phase plan changed.
    from fractions import Fraction
    nominal = math.lcm(64 // math.gcd(sample_rate, 64),
                       (Fraction(str(tempo)) * 8).denominator)
    nominal = nominal if nominal <= 32 else None
    if nominal != period:
        return 5
    # Preserve the earlier one-second checkpoint contract; extended periods
    # change only previously unaligned multi-chunk library compositions.
    # Revision 4 uses the encoded MIDI tempo for the bounded fallback.
    return 4 if period is None else (1 if period == 1 else 2)


def _validate_fluidsynth_cli_version(report, expected):
    """The executable and its dynamically linked runtime have independent identities."""
    lines = report.splitlines()
    for component in ('runtime', 'executable'):
        prefix = f'FluidSynth {component} version '
        versions = [line[len(prefix):] for line in lines if line.startswith(prefix)]
        if versions != [expected]:
            raise ModelManifestError('The FluidSynth CLI version differs from its reviewed profile.')


def _validate_fluidsynth_cli_output(raw, *, frames, sample_rate):
    """The CLI must render its requested rate and full score; a release tail is allowed."""
    from .ffmpeg import wav_info
    info = wav_info(raw)
    if info.rate != sample_rate or info.frames < frames:
        raise ValueError('FluidSynth CLI output does not match the requested PCM geometry.')


def _render_fluidsynth_chunk(path, *, first_bar, start_frame, frame_count, sample_rate,
                             tempo, mood, seed, gain, ffmpeg, manifest, cancelled, direction=None):
    options = manifest.settings
    # Recreate one preceding bar so release envelopes survive ordinary joins.
    score_first = max(0, first_bar - 1)
    score_start = round(score_first * _bar_frame_span(sample_rate, tempo, direction))
    score_start = _fluidsynth_preroll_start(score_start, sample_rate, tempo,
                                           options.get('backend', 'cli'))
    preroll = start_frame - score_start
    with tempfile.TemporaryDirectory(prefix='.fluidsynth-', dir=Path(path).parent) as temporary:
        stage = Path(temporary)
        midi, raw = stage / 'score.mid', stage / 'raw.wav'
        _write_midi(midi, frames=frame_count + preroll, sample_rate=sample_rate, mood=mood,
                    tempo=tempo, seed=seed, first_bar=score_first, start_frame=score_start, cancelled=cancelled,
                    **_direction_options(direction))
        check = lambda: _stage_budget(stage, cancelled, live=True)
        soundfont = manifest.asset(options['soundfont'])
        if options.get('backend', 'cli') == 'cli':
            _validate_fluidsynth_cli_config_version(options['runtime_version'])
            config = stage / 'fluidsynth.cfg'
            config.touch(exist_ok=False)
            executable = _binary(manifest.asset(options['executable']))
            report = _run([executable, '--version'], timeout=15, cancelled=check,
                          env=offline_environment()).decode('utf-8', 'replace')
            _validate_fluidsynth_cli_version(report, options['runtime_version'])
            _run([executable, '-f', config, '-n', '-i', '-q', '-R', '0', '-C', '0', '-g', '0.5',
                  '-o', 'synth.cpu-cores=1', '-r', str(sample_rate), '-F', raw,
                  '-T', 'wav', '-O', 's16', soundfont, midi],
                 timeout=options.get('timeout_seconds', 3600), cancelled=check,
                 env=offline_environment(), cwd=stage)
            if _stage_budget(stage, cancelled):
                raise InterruptedError('Music generation cancelled before chunk validation.')
            _validate_fluidsynth_cli_output(raw, frames=frame_count + preroll, sample_rate=sample_rate)
        else:
            request = {'library': str(manifest.asset(options['library'])),
                       'runtime_version': options['runtime_version'], 'soundfont': str(soundfont),
                       'midi': str(midi), 'output': str(raw), 'frames': frame_count + preroll,
                       'sample_rate': sample_rate}
            # The running application's interpreter supplies only stdlib ctypes.
            result = _run([sys.executable, '-I', '-S', '-B', '-c', _FLUIDSYNTH_WORKER],
                data=json.dumps(request, ensure_ascii=True).encode('utf-8'),
                timeout=options.get('timeout_seconds', 3600), cancelled=check,
                env=offline_environment(), cwd=stage)
            if cancelled():
                raise InterruptedError('Music generation cancelled before chunk validation.')
            _validate_fluidsynth_output(result, raw, runtime_version=options['runtime_version'],
                                        frames=request['frames'], sample_rate=sample_rate)
        if _stage_budget(stage, cancelled):
            raise InterruptedError('Music generation cancelled before chunk conversion.')
        _convert_music_chunk(raw, path, frame_count=frame_count, sample_rate=sample_rate,
                             gain=gain, ffmpeg=ffmpeg, cancelled=cancelled, skip_frames=preroll)


def _validate_fluidsynth_output(result, raw, *, runtime_version, frames, sample_rate):
    """The library worker writes one stereo PCM block of 64 frames per iteration."""
    from .model_manifest import _unique_object
    from .ffmpeg import wav_info

    error = 'Invalid FluidSynth worker receipt.'
    if not isinstance(result, bytes) or len(result) > 1024:
        raise ValueError(error)
    try:
        receipt = json.loads(result, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError(error) from exc
    if receipt != {'engine': 'fluidsynth', 'runtime_version': runtime_version}:
        raise ValueError(error)
    info = wav_info(raw)
    expected_frames = ((frames + 63) // 64) * 64
    if (info.frames, info.rate, info.channels) != (expected_frames, sample_rate, 2):
        raise ValueError('FluidSynth library output does not match the requested PCM block geometry.')


_ACESTEP_WORKER = r'''
import contextlib, json, os, pathlib, shutil, sys, wave
job = json.loads(sys.stdin.buffer.read())
stage = pathlib.Path(job['stage']).resolve()
def stage_path(value, dir_fd=-1):
    if not isinstance(value, (str, bytes)):
        return False
    target = pathlib.Path(os.fsdecode(value))
    # On Linux, shutil.rmtree uses directory-relative mutations. Bind the
    # descriptor to its real directory before allowing such operations.
    if not target.is_absolute() and dir_fd not in (None, -1):
        try:
            base = (pathlib.Path('/proc/self/fd') / str(dir_fd)).resolve(strict=True)
            if not base.is_dir() or not os.path.samestat(os.fstat(dir_fd), base.stat()):
                return False
            target = base / target
        except (OSError, RuntimeError, ValueError):
            return False
    return target.resolve().is_relative_to(stage)

def audit(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.sendto', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('Local ACE-Step worker denies network and child commands')
    if event == 'open' and args and isinstance(args[0], (str, bytes)):
        mode = args[1] if len(args) > 1 else None
        flags = args[2] if len(args) > 2 else 0
        writing = ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
                   (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)))
        if writing and not stage_path(args[0]):
            raise PermissionError('ACE-Step worker may only write its staging directory')
    # Opening files is not the only way Python code can mutate a reviewed
    # model installation. Guard ordinary path-based mutations as well.
    # This is defense in depth, not a native-code or hostile-package sandbox.
    if event in {'os.link', 'os.symlink'}:
        raise PermissionError('ACE-Step worker denies filesystem links')
    if event == 'os.rename':
        allowed = stage_path(args[0], args[2]) and stage_path(args[1], args[3])
    elif event in {'os.remove', 'os.rmdir', 'os.mkdir'}:
        allowed = stage_path(args[0], args[-1])
    elif event in {'os.chmod', 'os.chown', 'os.utime'} and isinstance(args[0], (str, bytes)):
        allowed = stage_path(args[0], args[-1])
    elif event in {'os.truncate', 'os.chflags', 'os.setxattr', 'os.removexattr'} and isinstance(args[0], (str, bytes)):
        allowed = stage_path(args[0])
    else:
        allowed = True
    if not allowed:
        raise PermissionError('ACE-Step worker may only mutate its staging directory')
sys.addaudithook(audit)
# -S disabled startup .pth and sitecustomize execution. Only this completely
# inventoried package directory is added; no user-site or project import path.
sys.path.insert(0, job['package_dir'])
with contextlib.redirect_stdout(sys.stderr):
    import torch
    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationParams, GenerationConfig, generate_music
    from acestep.model_downloader import check_model_exists, _check_code_mismatch
    checkpoints = pathlib.Path(job['root']) / 'checkpoints'
    required = (job['model_name'], 'vae', 'Qwen3-Embedding-0.6B')
    if not all(check_model_exists(name, checkpoints) for name in required):
        raise RuntimeError('The verified offline ACE-Step installation is incomplete')
    if _check_code_mismatch(job['model_name'], checkpoints):
        raise RuntimeError('ACE-Step checkpoint code differs from the reviewed installed code')
    torch.manual_seed(job['seed']); torch.set_num_threads(job['threads'])
    class OfflineAceStepHandler(AceStepHandler):
        _res05_padding_seen = False
        _res05_mask_seen = False

        def prepare_padding_info(self, *args, **kwargs):
            result = super().prepare_padding_info(*args, **kwargs)
            if job.get('continuation'):
                starts, ends, target = result
                end = job['continuation']['repainting_end']
                expected_frames = round(end * 48000)
                if (starts != [5.0] or ends != [end] or
                        tuple(target.shape) != (1, 2, expected_frames)):
                    raise RuntimeError('ACE-Step outpainting padding did not preserve the reviewed window geometry')
                self._res05_padding_seen = True
            return result

        def _build_chunk_masks_and_src_latents(self, *args, **kwargs):
            result = super()._build_chunk_masks_and_src_latents(*args, **kwargs)
            if job.get('continuation'):
                masks, spans, covers, _, repaint_mask = result
                cells = round(job['continuation']['repainting_end'] * 25)
                if (spans != [('repainting', 125, cells)] or bool(covers.any().item()) or
                        repaint_mask is None or masks.shape[-1] < cells or
                        not torch.equal(masks, repaint_mask) or
                        bool(masks[0, :125].any().item()) or
                        not bool(masks[0, 125:cells].all().item())):
                    raise RuntimeError('ACE-Step outpainting did not apply the reviewed explicit mask')
                self._res05_mask_seen = True
            return result

        # The pinned upstream resolver normally falls back from unavailable CUDA
        # to MPS, XPU or CPU. Reject that before loading any model: the Studio
        # resource lease and the recipe identify the explicitly selected device.
        def _resolve_initialize_device(self, requested_device):
            resolved = super()._resolve_initialize_device(requested_device)
            if resolved != job['device'] or requested_device != job['device']:
                raise RuntimeError('The selected ACE-Step device is unavailable; automatic fallback is disabled')
            return resolved
        # The exact reviewed initializer ordinarily downloads absent components
        # (including an unused LM) and rewrites mismatched checkpoint code.
        # Its two verified extension hooks enforce read-only local assets here.
        def _ensure_models_present(self, *, checkpoint_path, config_path, prefer_source, vae_variant=None):
            if not all(check_model_exists(name, checkpoint_path) for name in required):
                return 'Offline ACE-Step assets are incomplete', False
            return None
        @staticmethod
        def _sync_model_code_if_needed(config_path, checkpoint_path):
            if _check_code_mismatch(config_path, checkpoint_path):
                raise RuntimeError('Checkpoint code differs; installation must be reviewed again')
    handler = OfflineAceStepHandler()
    handler._progress_estimates_path = str(stage / 'progress-estimates.json')
    status, ready = handler.initialize_service(project_root=job['root'], config_path=job['model_name'],
        device=job['device'], compile_model=False, use_mlx_dit=False, vae_checkpoint='official')
    if not ready:
        raise RuntimeError('ACE-Step initialization did not succeed')
    params = GenerationParams(caption=job['prompt'], lyrics='[Instrumental]', instrumental=True,
        bpm=round(job['tempo']), keyscale=job['keyscale'], timesignature=job.get('timesignature', '4'),
        duration=job['duration'], seed=job['seed'], inference_steps=job['inference_steps'],
        thinking=False, use_cot_metas=False, use_cot_caption=False, use_cot_language=False,
        enable_normalization=False, **job.get('continuation', {}))
    # The reviewed upstream exposes wav32 explicitly; ordinary wav may use
    # an integer PCM backend and irreversibly quantize before source gain.
    config = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[job['seed']], audio_format='wav32')
    result = generate_music(handler, None, params, config, save_dir=str(stage))
    if result.success is not True or len(result.audios) != 1:
        raise RuntimeError('ACE-Step did not return one successful audio result')
    if job.get('continuation') and not (handler._res05_padding_seen and handler._res05_mask_seen):
        raise RuntimeError('ACE-Step returned audio without executing the reviewed outpainting path')
    raw_path = pathlib.Path(result.audios[0]['path'])
    if raw_path.is_symlink() or not raw_path.is_file():
        raise RuntimeError('ACE-Step returned an invalid output file')
    candidate = raw_path.resolve()
    if not candidate.is_relative_to(stage):
        raise RuntimeError('ACE-Step returned an output outside staging')
    for ancestor in (raw_path, *raw_path.parents):
        if ancestor.is_symlink() or getattr(ancestor.lstat(), 'st_file_attributes', 0) & 0x400:
            raise RuntimeError('ACE-Step output uses a redirected path')
    if candidate.stat().st_size > 128 * 1024**2:
        raise RuntimeError('ACE-Step output exceeds the selected chunk budget')
    # Upstream AudioSaver can fall back from wav32 to ordinary wav if its
    # float save fails. Reject that fallback; scaling integer PCM cannot
    # recover the samples already lost at the upstream quantizer.
    import soundfile
    info = soundfile.info(str(candidate))
    if (info.format not in ('WAV', 'WAVEX') or info.subtype != 'FLOAT'
            or info.channels not in (1, 2) or not 8000 <= info.samplerate <= 192000
            or info.frames <= 0):
        raise RuntimeError('ACE-Step wav32 output must be IEEE float32 mono or stereo; integer fallback is disabled')
    receipt = {'engine': 'ace-step', 'frames': info.frames,
               'sample_rate': info.samplerate, 'channels': info.channels}
    if job.get('continuation'):
        receipt['continuation'] = 'right-outpaint-v1'
    # Preserve the raw float samples until the parent applies source gain.
    # The parent validates the entire container and rejects non-finite floats.
    shutil.copyfile(candidate, job['output'])
print(json.dumps(receipt))
'''


def _render_acestep_chunk(path, *, frame_count, sample_rate, mood, tempo, seed, gain,
                         ffmpeg, manifest, cancelled, description='', direction=None,
                         previous=None, previous_sha256=None):
    options = manifest.settings
    if previous is not None and (not _acestep_outpaint_mode(options)
                                or sample_rate != 48000 or not previous_sha256):
        raise ValueError('ACE-Step continuation requires the reviewed mode and accepted parent hash at 48 kHz.')
    skip_frames = 240000 if previous is not None else 0
    with tempfile.TemporaryDirectory(prefix='.ace-step-', dir=Path(path).parent) as temporary:
        stage = Path(temporary)
        raw = stage / 'selected.wav'
        request = {'root': str(manifest.root), 'stage': str(stage), 'output': str(raw),
                   'package_dir': str(manifest.directory(options['package_dir'])),
                   'model_name': options['model_name'], 'device': options.get('device', 'cpu'),
                   'duration': max(10, frame_count / sample_rate), 'seed': _neural_worker_seed(seed),
                   'threads': options.get('threads', 2), 'tempo': tempo,
                   'inference_steps': options.get('inference_steps', 8 if options['model_name'].endswith('turbo') else 32),
                   'keyscale': 'A minor' if mood in ('suspense', 'sad', 'dark') else 'C major',
                   'prompt': _prompt(mood, tempo, direction)}
        if direction is not None:
            request.update(keyscale=f'{direction.key} {direction.mode}',
                           timesignature=direction.meter.split('/')[0])
        if description:
            request['prompt'] += ' ' + description
        environment = offline_environment()
        # Caller environment cannot select another model, backend or remote cache.
        # The pinned inference module treats even an empty SPACE_ID as a
        # hosted Hugging Face Space and selects its optional GPU decorator.
        environment = {k: v for k, v in environment.items()
                       if not k.upper().startswith('ACESTEP_') and k.upper() != 'SPACE_ID'}
        environment = _neural_cache_environment(environment, stage / 'hf-cache',
                                               transformers_cache=stage / 'transformers-cache')
        environment.update(ACESTEP_CHECKPOINTS_DIR=str(manifest.root / 'checkpoints'),
            ACESTEP_DISABLE_TQDM='1', TORCH_HOME=str(stage / 'torch-cache'),
            TMPDIR=str(stage), TEMP=str(stage), TMP=str(stage))
        check = lambda: _stage_budget(stage, cancelled, live=True)
        with _musicgen_context(previous, stage, cancelled, expected_sha256=previous_sha256,
                               max_parent_bytes=16 * 1024**2, require_full_context=True) as context:
            if context is not None:
                end = _acestep_outpaint_end(frame_count)
                request['duration'] = end
                request['continuation'] = {
                    'task_type': 'repaint', 'src_audio': str(context),
                    'instruction': 'Repaint the mask area based on the given conditions:',
                    'repainting_start': 5.0, 'repainting_end': end,
                    'chunk_mask_mode': 'explicit', 'repaint_wav_crossfade_sec': 0.0,
                }
            if _stage_budget(stage, cancelled):
                raise InterruptedError('Music generation cancelled before worker launch.')
            result = _run([_binary(manifest.asset(options['python'])), '-I', '-S', '-B', '-u', '-c', _ACESTEP_WORKER],
                          data=json.dumps(request, ensure_ascii=True).encode('utf-8'),
                          timeout=options.get('timeout_seconds', 3600), cancelled=check, env=environment, cwd=stage)
            if _stage_budget(stage, cancelled):
                raise InterruptedError('Music generation cancelled before chunk validation.')
        # A worker receipt is a small, unambiguous JSON object, not a log.
        from .model_manifest import _unique_object
        error = 'ACE-Step worker receipt does not match its actual PCM output.'
        if not isinstance(result, bytes) or len(result) > 1024:
            raise ValueError(error)
        try:
            receipt = json.loads(result, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc:
            raise ValueError(error) from exc
        from .ffmpeg import wav_info
        from .jobs import file_identity, verified_reader
        identity = file_identity(regular_file(raw))
        # Keep the same validated raw PCM leased across the FFmpeg read.
        # Windows rejects competing writers; POSIX detects changed identity.
        with verified_reader(raw, expected_identity=identity):
            info = wav_info(raw, expected_identity=identity, allow_float32=True)
            # Independently reject an integer worker payload even if its JSON
            # receipt has valid geometry. Only float transport is peak-safe.
            if info.data_size != info.frames * info.channels * 4:
                raise ValueError('ACE-Step worker must return IEEE float32 WAV; integer fallback is disabled.')
            expected = {'engine': 'ace-step', 'frames': info.frames,
                        'sample_rate': info.rate, 'channels': info.channels}
            if skip_frames:
                expected['continuation'] = 'right-outpaint-v1'
            if (not isinstance(receipt, dict) or receipt != expected or
                    any(type(receipt[key]) is not int for key in ('frames', 'sample_rate', 'channels'))):
                raise ValueError(error)
            # Short scene tails still request the upstream ten-second minimum.
            # Apply the same 50 ms tolerance as the shared conversion boundary.
            if skip_frames:
                if info.rate != 48000 or info.frames < round(request['duration'] * 48000):
                    raise ValueError('ACE-Step outpainting returned incomplete 48 kHz context/window audio.')
            elif info.seconds + .05 < request['duration']:
                raise ValueError('ACE-Step worker returned less audio than its requested generation duration.')
            if file_identity(regular_file(raw)) != identity:
                raise RuntimeError('Neural music PCM changed before conversion.')
            _convert_music_chunk(raw, path, frame_count=frame_count, sample_rate=sample_rate,
                                 gain=gain, ffmpeg=ffmpeg, cancelled=cancelled, allow_float32=True,
                                 **({'skip_frames': skip_frames} if skip_frames else {}))


def music_capabilities():
    return (
        {'engine': 'procedural', 'implemented': True, 'requires': 'FFmpeg sine/amix filters',
         'kind': 'deterministic original note composition and basic synthesized waveform, with MIDI'},
        {'engine': 'musicgen', 'implemented': True, 'requires': 'explicit verified offline AudioCraft runtime and weights',
         'kind': 'optional neural continuation; no weights or runtime installed automatically',
         'acceptance': 'Real model inference must be verified on the selected machine.'},
        {'engine': 'ace-step', 'implemented': True, 'requires': 'explicit verified offline ACE-Step 1.5 runtime and checkpoints',
         'kind': 'optional neural instrumental generation in bounded chunks; no automatic downloads',
         'acceptance': 'Actual inference, hardware performance and listening must be verified on the selected machine.'},
        {'engine': 'fluidsynth', 'implemented': True, 'requires': 'reviewed FluidSynth 2.x CLI or shared library and licensed SoundFont',
         'kind': 'original MIDI notes rendered through the selected SoundFont; not neural generation',
         'acceptance': 'SoundFont-specific rights, native runtime and listening require explicit review.'},
    )


def _assemble_music_chunks(binary, work, chunk_count, assembled, frames, sample_rate, cancelled):
    # Keep relative, fixed chunk names in the same directory as their playlist.
    listing = ''.join(f"file 'part-{n:08d}.wav'\n" for n in range(chunk_count))
    with _temporary_music_text(work, suffix='.concat', text=listing) as playlist:
        diagnostics = _run([binary, '-hide_banner', '-loglevel', 'error', '-nostdin', '-protocol_whitelist', 'file',
              '-f', 'concat', '-safe', '1', '-i', playlist, '-map', '0:a:0', '-c:a', 'copy',
              '-rf64', 'auto', '-f', 'wav', '-n', assembled],
             timeout=max(300, frames / sample_rate), cancelled=cancelled, env=offline_environment(),
             return_stderr=True)
        # FFmpeg 7.1.5 may refuse an existing destination with exit status 0.
        # At loglevel=error, diagnostics are a failure even on that status.
        if diagnostics:
            raise EngineUnavailable('Local music assembly reported an error.')


def _verify_music_assembly(assembled, work, records, *, frames, sample_rate, cancelled):
    """Match the unpublished concat PCM to the exact accepted checkpoints.

    RIFF/RF64 metadata may differ between FFmpeg versions. Compare data bytes,
    not containers; use bounded reads and preserve the original chunk hashes.
    Only the pure Stop query is admitted during this authority pass.
    """
    from .ffmpeg import wav_info
    from .jobs import RenderCancelled, sha256_file, verified_reader

    def stop():
        if cancelled():
            raise InterruptedError('Music generation cancelled; verified chunks are saved.')

    def checked_digest(path, identity):
        try:
            return sha256_file(path, cancelled=cancelled, expected_identity=identity)
        except RenderCancelled as exc:
            raise InterruptedError('Music generation cancelled; verified chunks are saved.') from exc

    stop()
    assembled_identity = _retained_music_identity(assembled)
    info = wav_info(assembled, expected_identity=assembled_identity)
    if (info.frames, info.rate, info.channels) != (frames, sample_rate, 1):
        raise ValueError('Final music duration does not match the requested sample count.')
    remaining = info.data_size
    with verified_reader(assembled, expected_identity=assembled_identity) as output:
        output.seek(info.data_offset)
        for number in range(len(records)):
            stop()
            record = records[str(number)]
            chunk = local_path(work / f'part-{number:08d}.wav')
            identity = _retained_music_identity(chunk)
            if checked_digest(chunk, identity) != record['sha256']:
                raise ValueError(f'Accepted music chunk {number + 1} changed; retry to resume.')
            part = wav_info(chunk, expected_identity=identity)
            if (part.frames, part.rate, part.channels) != (record['frames'], sample_rate, 1) or part.data_size > remaining:
                raise ValueError('Accepted music chunk geometry changed during assembly.')
            with verified_reader(chunk, expected_identity=identity) as source:
                source.seek(part.data_offset)
                left = part.data_size
                while left:
                    stop()
                    size = min(left, 1024 * 1024)
                    block = source.read(size)
                    if len(block) != size or output.read(size) != block:
                        raise ValueError('Assembled music PCM differs from accepted chunks.')
                    left -= size
                    remaining -= size
        if remaining:
            raise ValueError('Assembled music PCM differs from accepted chunks.')
    digest = checked_digest(assembled, assembled_identity)
    _retained_music_identity(assembled, assembled_identity)
    stop()
    return digest


def _render_music(output, *, duration, mood='calm', tempo=90, seed=0, engine='procedural', ffmpeg,
                 gain=.18, sample_rate=48000, manifest=None, cancelled=lambda: False,
                 on_status=lambda message: None, max_output_bytes=16 * 1024**3, description='', direction=None,
                 resume_chunks=(), content_cancelled=None):
    """Compose/render/resume a local cue. Refuse overwrite, silent fallback and egress.

    Checkpoints use stable bar/chunk identities. A changed score needs a new
    destination. Per-chunk limits are worker budgets, not a ten-minute project
    limit. The final WAV automatically switches to RF64 when required.
    """
    frames, tempo = _settings(duration, mood, tempo, seed, gain, sample_rate)
    direction_options = _direction_options(direction)
    fade_in_frames = max(1, round(direction.fade_in * sample_rate)) if direction and direction.fade_in else 0
    fade_out_frames = max(1, round(direction.fade_out * sample_rate)) if direction and direction.fade_out else 0
    if fade_in_frames + fade_out_frames > frames:
        raise ValueError('Music transition fades exceed the measured cue duration.')
    if type(max_output_bytes) is not int or max_output_bytes < 1 or frames * 2 + 44 > max_output_bytes:
        raise ValueError('Music exceeds the selected output disk budget; raise it explicitly or split the project.')
    if engine not in ('procedural', 'musicgen', 'fluidsynth', 'ace-step'):
        raise EngineUnavailable('This local music engine is not implemented; select a supported engine explicitly.')
    if not isinstance(description, str) or len(description) > 8000 or '\x00' in description:
        raise ValueError('Provide a local music description of at most 8,000 text characters.')
    description.encode('utf-8')
    if description and engine not in ('musicgen', 'ace-step'):
        raise ValueError('Choose a local neural music engine to use a text description.')
    if cancelled():
        raise InterruptedError('Music generation cancelled.')
    binary, target = _binary(ffmpeg), _output(output)
    from .music_binary import music_binary_guard
    with music_binary_guard(binary, cancelled=cancelled) as (binary_digest, check_binary, finish_binary):
        return _render_music_bound(target, binary=binary, binary_digest=binary_digest,
            check_binary=check_binary, finish_binary=finish_binary, frames=frames, mood=mood,
            tempo=tempo, seed=seed, engine=engine, gain=gain, sample_rate=sample_rate,
            manifest=manifest, cancelled=cancelled, on_status=on_status, description=description,
            direction=direction, direction_options=direction_options, fade_in_frames=fade_in_frames,
            fade_out_frames=fade_out_frames, max_output_bytes=max_output_bytes, resume_chunks=resume_chunks,
            content_cancelled=content_cancelled)


def _reject_unclaimed_music_workspace(work, cancelled):
    """Refuse reserved entries before a new score can claim its workspace."""
    for entry in work.iterdir():
        if cancelled():
            raise InterruptedError('Music generation cancelled.')
        name = entry.name.casefold()
        if (name in {'state.json', 'assembled.partial.wav', 'faded.partial.wav',
                     'guarded.partial.wav', 'score.partial.mid', 'provenance.partial.json'}
                or re.fullmatch(r'part-[0-9]{8,}(?:\.partial)?\.wav', name)):
            raise FileExistsError(f'Unclaimed music workspace contains a reserved entry: {entry.name}. Choose a new output file.')


def _require_private_music_checkpoint(path):
    """Do not adopt a checkpoint that aliases an independently owned file."""
    if regular_file(path).st_nlink != 1:
        raise ValueError(f'Music checkpoint has a hard-link alias: {path.name}. Choose a new output file.')


def procedural_resume_admission(output, *, duration, mood='calm', tempo=90, seed=0,
                                gain=.18, direction=None, cancelled=lambda: False):
    """Read-only credit for manual 48 kHz procedural music, never a new score."""
    return _independent_resume_admission(output, duration=duration, mood=mood, tempo=tempo,
        seed=seed, gain=gain, direction=direction, engine='procedural', manifest=None,
        cancelled=cancelled)


def fluidsynth_resume_admission(output, *, manifest, duration, mood='calm', tempo=90,
                                seed=0, gain=.18, direction=None, cancelled=lambda: False):
    """Credit only independent PCM with the same declared SoundFont profile."""
    return _independent_resume_admission(output, duration=duration, mood=mood, tempo=tempo,
        seed=seed, gain=gain, direction=direction, engine='fluidsynth', manifest=manifest,
        cancelled=cancelled)


def neural_resume_admission(output, *, engine, manifest, duration, mood='calm', tempo=90,
                           seed=0, gain=.18, direction=None, description='', cancelled=lambda: False):
    """Credit a verified prefix; audio-context continuation is parent-dependent."""
    if engine not in ('musicgen', 'ace-step'):
        raise ValueError('Choose a local neural music engine for resume credit.')
    return _independent_resume_admission(output, duration=duration, mood=mood, tempo=tempo,
        seed=seed, gain=gain, direction=direction, engine=engine, manifest=manifest,
        description=description, cancelled=cancelled)


def _independent_resume_admission(output, *, duration, mood, tempo, seed, gain, direction,
                                  engine, manifest, cancelled, description=''):
    """The locked renderer rechecks runtime, assets, score and credited PCM."""

    if cancelled():
        raise InterruptedError('Local audio generation cancelled.')
    frames, tempo = _settings(duration, mood, tempo, seed, gain, 48000)
    _direction_options(direction)
    if frames * 2 + 44 > 16 * 1024**3:
        raise ValueError('Music exceeds the selected output disk budget; raise it explicitly or split the project.')
    target = _output(output)
    try:
        work = local_path(target.with_name(target.stem + '.music-work'), must_exist=False)
        state_path = local_path(work / 'state.json')
        _require_private_music_checkpoint(state_path)
        state = read_json(state_path, max_bytes=16 * 1024 * 1024)
        _require_private_music_checkpoint(state_path)
    except InterruptedError:
        raise
    except (OSError, ValueError):
        return 0, ()
    if (not isinstance(state, dict) or type(state.get('schema_version')) is not int
            or state['schema_version'] != 1 or not isinstance(state.get('chunks'), dict)
            or not isinstance(state.get('settings'), dict)
            or state['settings'].get('engine') != engine
            or state['settings'].get('frames') != frames
            or state['settings'].get('sample_rate') != 48000):
        return 0, ()
    recorded = state['settings']
    neural = engine in ('musicgen', 'ace-step')
    if engine != 'procedural':
        model = manifest if isinstance(manifest, LocalModelManifest) else LocalModelManifest.load(manifest, engine=engine)
        if model.engine != engine or recorded.get('model') != model.cache_identity():
            return 0, ()
    elif recorded.get('model') is not None:
        return 0, ()
    if (recorded.get('mood') != mood or recorded.get('tempo') != tempo
            or recorded.get('gain') != gain or recorded.get('seed') != seed
            or recorded.get('direction') != (asdict(direction) if direction else None)):
        return 0, ()
    try:
        recorded_hash = hashlib.sha256(json.dumps(recorded, sort_keys=True, separators=(',', ':'),
                                                 allow_nan=False).encode('utf-8')).hexdigest()
    except (ValueError, TypeError):
        return 0, ()
    if recorded_hash != state.get('settings_sha256'):
        return 0, ()
    dependent = engine == 'musicgen' or (engine == 'ace-step' and _acestep_outpaint_mode(model.settings))
    if neural:
        if recorded.get('description', '') != description or recorded.get('neural_cache_environment_revision') != 1:
            return 0, ()
        if engine == 'musicgen':
            if (recorded.get('musicgen_receipt_revision') != 3 or
                    recorded.get('musicgen_float_peak_revision') != MUSICGEN_FLOAT_PEAK_REVISION or
                    (frames > 48000 * 25 and recorded.get('musicgen_context_revision') != 1)):
                return 0, ()
            span = 48000 * 25
        else:
            if (recorded.get('acestep_receipt_revision') != 1 or
                    recorded.get('acestep_float_peak_revision') != ACESTEP_FLOAT_PEAK_REVISION or
                    (model.settings.get('device', 'cpu') == 'cuda' and recorded.get('acestep_device_revision') != 1)):
                return 0, ()
            if dependent and recorded.get('acestep_outpaint_revision') != 1:
                return 0, ()
            seconds = model.settings.get('chunk_seconds', 30)
            _number(seconds, 10, 120, 'ACE-Step chunk seconds')
            span = 48000 * seconds
        # Numeric order without iterating over absent chunk indices or trusting
        # JSON insertion order. Do not credit any descendant after a gap.
        records = sorted(((int(key), key, record) for key, record in state['chunks'].items()
                          if isinstance(key, str) and re.fullmatch(r'0|[1-9][0-9]{0,8}', key)),
                         key=lambda item: item[0])
        entries = ((key, record) for _, key, record in records)
    else:
        span = 4 * _bar_frame_span(48000, tempo, direction)
        entries = state['chunks'].items()
    credit, chunks = 0, []
    previous_digest = None
    for key, record in entries:
        if cancelled():
            raise InterruptedError('Local audio generation cancelled.')
        if (not isinstance(key, str) or not re.fullmatch(r'0|[1-9][0-9]{0,8}', key)
                or not isinstance(record, dict)):
            continue
        number = int(key)
        if neural and number != len(chunks):
            break
        start = round(number * span)
        stop = min(frames, round((number + 1) * span))
        count = stop - start
        digest = record.get('sha256')
        if (count <= 0 or type(record.get('frames')) is not int
                or record['frames'] != count or record.get('parent_sha256') != (previous_digest if dependent else None)
                or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)):
            continue
        try:
            part = local_path(work / f'part-{number:08d}.wav')
            _require_private_music_checkpoint(part)
            info = _wave_frames(part)
            if info['frames'] != count or info['sample_rate'] != 48000:
                continue
            if digest_file(part, cancelled=cancelled) != digest:
                continue
            _require_private_music_checkpoint(part)
        except InterruptedError:
            raise
        except (OSError, ValueError, wave.Error):
            continue
        # An invalid item leaves len(chunks) unchanged; the next numeric
        # item then stops the neural prefix rather than crediting a descendant.
        credit += count * 2
        chunks.append((number, digest))
        previous_digest = digest
    if cancelled():
        raise InterruptedError('Local audio generation cancelled.')
    return credit, tuple(sorted(chunks))


def _retained_music_identity(path, expected=None):
    """Admit only a private companion, retaining its original file identity."""
    from .jobs import file_identity
    try:
        info = regular_file(path)
        identity = file_identity(info)
        if info.st_nlink != 1 or (expected is not None and identity != expected):
            raise FileExistsError(path)
        return identity
    except InterruptedError:
        raise
    except (OSError, ValueError) as exc:
        raise FileExistsError(path) from exc


def _render_music_bound(target, *, binary, binary_digest, check_binary, finish_binary, frames,
                        mood, tempo, seed, engine, gain, sample_rate, manifest, cancelled, on_status,
                        description, direction, direction_options, fade_in_frames, fade_out_frames,
                        max_output_bytes, resume_chunks=(), content_cancelled=None):
    from .media_conversion import _cancellation_queries
    _, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    credited = dict(resume_chunks)
    if credited and sample_rate != 48000:
        raise ValueError('Resume credit is only supported for manual music at 48 kHz.')
    if credited and engine in ('musicgen', 'ace-step') and set(credited) != set(range(len(credited))):
        raise ValueError('Neural resume credit requires a contiguous checkpoint prefix.')
    model = None
    if engine != 'procedural':
        if manifest is None:
            raise EngineUnavailable(f'{engine} needs an explicitly installed and reviewed local asset manifest.')
        model = manifest if isinstance(manifest, LocalModelManifest) else LocalModelManifest.load(manifest, engine=engine)
        if model.engine != engine:
            raise ModelManifestError('Wrong local music model engine.')
        _verify_music_manifest(model, cancelled)
        _music_profile(model, engine, cancelled)
    elif manifest is not None:
        raise ValueError('Procedural music does not use an installed asset manifest.')
    outpaint = engine == 'ace-step' and _acestep_outpaint_mode(model.settings)
    if outpaint and sample_rate != 48000:
        raise ValueError('ACE-Step outpainting is currently restricted to 48 kHz.')
    dependent = engine == 'musicgen' or outpaint
    check_binary()
    build = _run([binary, '-version'], timeout=15, cancelled=cancelled, env=offline_environment())
    check_binary()
    settings = {'version': (COMPOSER_VERSION if engine in ('procedural', 'fluidsynth')
                            else 'procedural-score-1'),
                'engine': engine, 'frames': frames, 'sample_rate': sample_rate,
                'mood': mood, 'tempo': tempo, 'seed': seed, 'gain': gain,
                'ffmpeg_sha256': binary_digest,
                'build_sha256': hashlib.sha256(build).hexdigest(),
                'model': model.cache_identity() if model else None}
    if engine in ('procedural', 'fluidsynth') and _midi_wire_timing_revision(tempo) is not None:
        settings['midi_wire_timing_revision'] = 1
    # A legacy CLI checkpoint may contain audio affected by an ambient config.
    # Keep it intact, but never mix it with explicitly isolated new chunks.
    if engine == 'fluidsynth' and model.settings.get('backend', 'cli') == 'cli':
        settings['fluidsynth_cli_config_revision'] = 1
        # Do not reuse CLI chunks that could have been silently padded or resampled.
        settings['fluidsynth_cli_pcm_revision'] = 1
        # Never reuse chunks admitted by the former ambiguous version-token check.
        settings['fluidsynth_cli_version_revision'] = 1
    if engine == 'fluidsynth':
        revision = _fluidsynth_preroll_revision(frames, sample_rate, tempo, direction,
                                               model.settings.get('backend', 'cli'))
        if revision is not None:
            settings['fluidsynth_preroll_revision'] = revision
    # Earlier neural chunks could have used an inherited model cache outside
    # the verified installation. Preserve them, but do not resume them.
    if engine in ('musicgen', 'ace-step'):
        settings['neural_cache_environment_revision'] = 1
    # MusicGen checkpoints admitted before bounded, unambiguous receipts
    # were not qualified under the current worker contract.
    if engine == 'musicgen':
        # Old intermediates clipped decoder peaks before source attenuation.
        # Preserve their files, but do not reuse them under the float contract.
        settings['musicgen_receipt_revision'] = 3
        # Older checkpoints could admit integer worker payloads, which may
        # already have clipped before the gain/true-peak guard. Preserve their
        # bytes, but require a new destination under the float-only contract.
        settings['musicgen_float_peak_revision'] = MUSICGEN_FLOAT_PEAK_REVISION
        # Preserve short single-chunk identities; old multi-chunk contexts
        # were not bound to the exact accepted parent bytes.
        if frames > sample_rate * 25:
            settings['musicgen_context_revision'] = 1
    # ACE-Step receipts and minimum generated duration are also validated now.
    # Reject legacy checkpoints without deleting their audio or state.
    elif engine == 'ace-step':
        settings['acestep_receipt_revision'] = 1
        if outpaint:
            settings['acestep_outpaint_revision'] = 1
        # Old float windows may already have lost overloaded samples. Keep
        # their checkpoint files, but never mix their PCM with guarded windows.
        settings['acestep_float_peak_revision'] = ACESTEP_FLOAT_PEAK_REVISION
        # The former CUDA path could silently produce audio on CPU/MPS/XPU.
        # Preserve its files but reject those ambiguous direct-job checkpoints.
        if model.settings.get('device', 'cpu') == 'cuda':
            settings['acestep_device_revision'] = 1
    if description:
        settings['description'] = description
    if direction is not None:
        settings.update(direction=asdict(direction), direction_revision=DIRECTION_REVISION)
        # Chord velocity is the minimum possible velocity in this composer.
        # Only scores that could contain zero-velocity MIDI events need a new
        # identity. Keep unaffected checkpoints (including neural ones) valid.
        if engine in ('procedural', 'fluidsynth') and round((44 if mood == 'calm' else 50) * direction.intensity) == 0:
            settings['midi_velocity_revision'] = 1
    prompt_arguments = {'description': description} if description else {}
    settings_hash = hashlib.sha256(json.dumps(settings, sort_keys=True, separators=(',', ':'),
                                              allow_nan=False).encode('utf-8')).hexdigest()
    fades = fade_in_frames or fade_out_frames
    # Keep the fresh-render admission bound. A resumed workspace already
    # occupies disk: do not require its verified chunks to fit a second time.
    # These are lower bounds, not a reservation against other local writers.
    assembly_bytes = frames * (4 if fades else 2) + 8 * 1024 * 1024
    work = local_path(target.with_name(target.stem + '.music-work'), must_exist=False)
    state_path = work / 'state.json'
    if credited and not state_path.exists():
        raise ValueError('Credited music checkpoints changed; retry admission.')
    if not state_path.exists():
        _check_music_capacity(target.parent, assembly_bytes + frames * 2, cancelled,
            'Insufficient free disk for music chunks and the final output.')
    work.mkdir(exist_ok=True)
    if state_path.exists():
        _require_private_music_checkpoint(state_path)
        state = read_json(state_path, max_bytes=16 * 1024 * 1024)
        _require_private_music_checkpoint(state_path)
        if (not isinstance(state, dict) or type(state.get('schema_version')) is not int
                or state['schema_version'] != 1 or state.get('settings_sha256') != settings_hash
                or not isinstance(state.get('settings'), dict)
                or hashlib.sha256(json.dumps(state['settings'], sort_keys=True, separators=(',', ':'),
                                              allow_nan=False).encode('utf-8')).hexdigest() != settings_hash
                or not isinstance(state.get('chunks'), dict)):
            raise ValueError('Existing music checkpoints belong to another score; choose a new output file.')
    else:
        _reject_unclaimed_music_workspace(work, cancelled)
        state = {'schema_version': 1, 'settings_sha256': settings_hash, 'settings': settings, 'chunks': {}}
        _atomic_json(state_path, state)
    _check_music_capacity(work, assembly_bytes, cancelled,
        'Insufficient free disk for music assembly; verified chunks are saved for resume.')
    if engine in ('procedural', 'fluidsynth'):
        chunk_size = 4 * _bar_frame_span(sample_rate, tempo, direction)
    elif engine == 'ace-step':
        chunk_size = sample_rate * model.settings.get('chunk_seconds', 30)
    else:
        chunk_size = sample_rate * 25  # five seconds of context fits a thirty-second model window
    chunk_count = math.ceil(frames / chunk_size)
    # The actual boundaries are rounded PCM frame indices. A fractional
    # last boundary can already cover the entire requested output.
    if chunk_count > 1 and round((chunk_count - 1) * chunk_size) >= frames:
        chunk_count -= 1
    if any(type(number) is not int or not 0 <= number < chunk_count for number in credited):
        raise ValueError('Credited music checkpoints changed; retry admission.')
    def verify_accepted_chunk(number):
        # Status callbacks and other local activity can change a checkpoint
        # after its initial validation. Never consume a different PCM input.
        try:
            chunk = local_path(work / f'part-{number:08d}.wav')
            _require_private_music_checkpoint(chunk)
            actual = digest_file(chunk, cancelled=cancelled)
            _require_private_music_checkpoint(chunk)
        except InterruptedError:
            raise
        except (OSError, ValueError) as exc:
            raise ValueError(f'Accepted music chunk {number + 1} is no longer readable; retry to resume.') from exc
        if actual != state['chunks'][str(number)]['sha256']:
            raise ValueError(f'Accepted music chunk {number + 1} changed; retry to resume.')

    previous = None
    previous_digest = None
    reused = 0
    for number in range(chunk_count):
        if cancelled():
            raise InterruptedError('Music generation cancelled; accepted chunks are saved for resume.')
        start = round(number * chunk_size)
        stop = min(frames, round((number + 1) * chunk_size))
        count = stop - start
        name = f'part-{number:08d}.wav'
        chunk = local_path(work / name, must_exist=False)
        record = state['chunks'].get(str(number))
        valid = False
        expected_parent = previous_digest if dependent else None
        if chunk.exists():
            _require_private_music_checkpoint(chunk)
        if (chunk.is_file() and isinstance(record, dict) and type(record.get('frames')) is int
                and record['frames'] == count and record.get('parent_sha256') == expected_parent):
            try:
                info = _wave_frames(chunk)
                valid = (info['frames'] == count and info['sample_rate'] == sample_rate and
                         digest_file(chunk, cancelled=cancelled) == record.get('sha256'))
            except InterruptedError:
                # Cancellation is not evidence of a corrupt checkpoint.
                raise
            except (OSError, ValueError, wave.Error):
                valid = False
        if number in credited and (not valid or record.get('sha256') != credited[number]):
            raise ValueError('Credited music checkpoints changed; retry admission.')
        if valid:
            reused += 1
        else:
            # Keep enough space for this missing chunk and final assembly. Do
            # not discard a corrupt checkpoint before checking current capacity.
            _check_music_capacity(work, assembly_bytes + count * 2, cancelled,
                'Insufficient free disk for the next music chunk; verified chunks are saved for resume.')
            # A status callback or another process may have changed installed
            # weights, runtime code or the SoundFont since the initial review.
            if model is not None:
                _verify_music_manifest(model, cancelled)
            # Only the deterministic generated cache filename is replaced. Source
            # audio, other files and any linked paths are never removed.
            if chunk.exists():
                _require_private_music_checkpoint(chunk)
            chunk.unlink(missing_ok=True)
            partial = work / f'part-{number:08d}.partial.wav'
            local_path(partial, must_exist=False)
            partial.unlink(missing_ok=True)
            try:
                check_binary()
                if engine == 'procedural':
                    _render_procedural_chunk(partial, first_bar=number * 4, start_frame=start,
                        frame_count=count, total_frames=frames, sample_rate=sample_rate, tempo=tempo,
                        mood=mood, seed=seed, gain=gain, ffmpeg=binary, cancelled=cancelled,
                        legacy_filter_script=_legacy_filter_script(build), **direction_options)
                elif engine == 'fluidsynth':
                    _render_fluidsynth_chunk(partial, first_bar=number * 4, start_frame=start,
                        frame_count=count, sample_rate=sample_rate, tempo=tempo, mood=mood, seed=seed,
                        gain=gain, ffmpeg=binary, manifest=model, cancelled=cancelled, **direction_options)
                elif engine == 'ace-step':
                    context_arguments = {}
                    if outpaint and previous is not None:
                        verify_accepted_chunk(number - 1)
                        context_arguments = {'previous': previous, 'previous_sha256': previous_digest}
                    _render_acestep_chunk(partial, frame_count=count, sample_rate=sample_rate,
                        tempo=tempo, mood=mood, seed=(seed + number) % (2**63), gain=gain,
                        ffmpeg=binary, manifest=model, cancelled=cancelled, **prompt_arguments,
                        **direction_options, **context_arguments)
                else:
                    if previous is not None:
                        verify_accepted_chunk(number - 1)
                    _render_musicgen_chunk(partial, frame_count=count, sample_rate=sample_rate,
                        mood=mood, tempo=tempo, seed=(seed + number) % (2**63), gain=gain, ffmpeg=binary,
                        manifest=model, previous=previous, cancelled=cancelled,
                        previous_sha256=previous_digest, **prompt_arguments, **direction_options)
                from .jobs import RenderCancelled, file_identity, sha256_file
                partial_identity = file_identity(regular_file(partial))
                info = _wave_frames(partial)
                if info['frames'] != count or info['sample_rate'] != sample_rate:
                    raise ValueError('Music chunk duration does not match its sample-accurate plan.')
                try:
                    digest = sha256_file(partial, cancelled=cancelled, expected_identity=partial_identity)
                    # Before and after the durable flush, bind the reviewed installation,
                    # executable and PCM to this checkpoint. The first publication
                    # check replaces the former pre-publication asset review.
                    def publication_cancelled():
                        if cancelled():
                            return True
                        # Legacy Stop/progress observers may mutate an already
                        # reviewed asset or PCM stage. Run them before each
                        # complete authority pass, including the post-flush
                        # pass; only the pure Stop query may interrupt it.
                        from ..progress import without_progress_observers
                        with without_progress_observers():
                            if model is not None:
                                _verify_music_manifest_for_publication(model, content_cancelled)
                            check_binary(query=content_cancelled)
                            if sha256_file(partial, cancelled=content_cancelled,
                                           expected_identity=partial_identity) != digest:
                                raise ValueError('Music chunk changed during checkpoint publication.')
                            return content_cancelled()

                    _publish(partial, chunk, cancelled=publication_cancelled)
                except RenderCancelled as exc:
                    raise InterruptedError('Music generation cancelled; verified chunks are saved.') from exc
                state['chunks'][str(number)] = {'frames': count, 'sha256': digest,
                                                'parent_sha256': expected_parent}
                _atomic_json(state_path, state)
            finally:
                partial.unlink(missing_ok=True)
        previous = chunk
        previous_digest = state['chunks'][str(number)]['sha256']
        on_status(f'Music chunk {number + 1} of {chunk_count} verified; {stop/sample_rate:.2f} seconds ready.')
    for number in range(chunk_count):
        verify_accepted_chunk(number)
    # The concat file contains only fixed internal names, never text supplied by
    # a scene or document. safe=1 and file-only protocols block network inputs.
    assembled = work / 'assembled.partial.wav'
    local_path(assembled, must_exist=False)
    assembled.unlink(missing_ok=True)
    try:
        _check_music_capacity(work, assembly_bytes, cancelled,
            'Insufficient free disk for music assembly; verified chunks are saved for resume.')
        check_binary()
        _assemble_music_chunks(binary, work, chunk_count, assembled, frames, sample_rate, cancelled)
        check_binary()
        # Geometry alone cannot detect a same-length PCM substitution. Check
        # the accepted inputs again before accepting the concatenated output.
        for number in range(chunk_count):
            verify_accepted_chunk(number)
        info = _wave_frames(assembled)
        if info['frames'] != frames or info['sample_rate'] != sample_rate:
            raise ValueError('Final music duration does not match the requested sample count.')
        # Rechecking inputs and geometry alone does not establish that the
        # concat result contains their exact PCM in order.
        if cancelled():
            raise InterruptedError('Music generation cancelled; verified chunks are saved.')
        from ..progress import without_progress_observers
        with without_progress_observers():
            verified_assembly_digest = _verify_music_assembly(
                assembled, work, {str(n): state['chunks'][str(n)] for n in range(chunk_count)},
                frames=frames, sample_rate=sample_rate, cancelled=content_cancelled)
        if fades:
            faded = local_path(work / 'faded.partial.wav', must_exist=False)
            faded.unlink(missing_ok=True)
            filters = []
            if fade_in_frames:
                filters.append(f'afade=t=in:ss=0:ns={fade_in_frames}')
            if fade_out_frames:
                filters.append(f'afade=t=out:ss={frames - fade_out_frames}:ns={fade_out_frames}')
            try:
                _check_music_capacity(work, frames * 2 + 8 * 1024 * 1024, cancelled,
                    'Insufficient free disk for music fades; verified chunks are saved for resume.')
                check_binary()
                # Preserve the accepted raw PCM identity through the fade.
                def verify_fade_input():
                    if digest_file(assembled, cancelled=content_cancelled) != verified_assembly_digest:
                        raise ValueError('Assembled music changed before or during transition processing.')
                with without_progress_observers():
                    verify_fade_input()
                    source_identity = _retained_music_identity(assembled)
                diagnostics = _run([binary, '-hide_banner', '-loglevel', 'error', '-nostdin', '-protocol_whitelist', 'file',
                      '-f', 'wav', '-i', assembled, '-af', ','.join(filters), '-ar', str(sample_rate), '-ac', '1',
                      '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', faded],
                     timeout=max(300, frames / sample_rate), cancelled=cancelled, env=offline_environment(),
                     return_stderr=True)
                if diagnostics:
                    raise EngineUnavailable('Local music transition processing reported an error.')
                # Bind the native result before the next legacy observer.
                with without_progress_observers():
                    faded_identity = _retained_music_identity(faded)
                    if _wave_frames(faded) != info:
                        raise ValueError('Music transition processing changed the measured PCM geometry.')
                    fade_digest = digest_file(faded, cancelled=content_cancelled)
                    _retained_music_identity(faded, faded_identity)
                check_binary()
                if cancelled():
                    raise InterruptedError('Music transition processing cancelled.')
                with without_progress_observers():
                    verify_fade_input()
                    _retained_music_identity(assembled, source_identity)
                    if digest_file(faded, cancelled=content_cancelled) != fade_digest:
                        raise ValueError('Faded music changed before publication.')
                    _retained_music_identity(faded, faded_identity)
                    if content_cancelled():
                        raise InterruptedError('Music transition processing cancelled.')
                    os.replace(faded, assembled)
            finally:
                faded.unlink(missing_ok=True)
        assembly_peak_guard = None
        metered_assembly_digest = fade_digest if fades else verified_assembly_digest
        # A fade can raise intersample peaks even for one already-safe chunk.
        if engine in ('musicgen', 'ace-step') and (chunk_count > 1 or fades):
            check_binary()
            assembly_peak_guard = _guard_neural_assembly(assembled, frames=frames,
                sample_rate=sample_rate, ffmpeg=binary, cancelled=cancelled,
                content_cancelled=content_cancelled, expected_sha256=metered_assembly_digest)
            # Bind the measured bytes before any further legacy observer.
            # The final WAV fence already compares against the receipt digest.
            from ..progress import without_progress_observers
            with without_progress_observers():
                metered_assembly_digest = digest_file(assembled, cancelled=content_cancelled)
            check_binary()
            for number in range(chunk_count):
                verify_accepted_chunk(number)
        if assembled.stat().st_size > max_output_bytes:
            raise ValueError('Music exceeds the selected output disk budget including WAV headers.')
        midi = None
        reuse_midi = False
        midi_identity = None
        def check_midi(expected=None, *, query=cancelled):
            identity = _retained_music_identity(midi, expected)
            if digest_file(midi, cancelled=query) != midi_digest:
                raise FileExistsError(midi)
            return _retained_music_identity(midi, identity)

        if engine in ('procedural', 'fluidsynth'):
            midi = local_path(target.with_suffix('.mid'), must_exist=False)
            midi_tmp = work / 'score.partial.mid'
            local_path(midi_tmp, must_exist=False)
            midi_tmp.unlink(missing_ok=True)
            _write_midi(midi_tmp, frames=frames, sample_rate=sample_rate, mood=mood, tempo=tempo,
                        seed=seed, cancelled=cancelled, **direction_options)
            midi_digest = digest_file(midi_tmp, cancelled=cancelled)
            if midi.exists():
                midi_identity = check_midi()
                reuse_midi = True
        kinds = {'procedural': 'procedural original notes / FFmpeg sine synthesis',
                 'fluidsynth': 'procedural original MIDI notes / reviewed FluidSynth SoundFont rendering',
                 'musicgen': 'MusicGen neural continuation', 'ace-step': 'ACE-Step 1.5 neural instrumental generation'}
        assemblies = {'procedural': 'new per-chunk synthesis with recurring compositional motifs',
                      'fluidsynth': 'four-bar MIDI windows with one preceding bar of instrument release context',
                      'musicgen': '25-second generations with five-second audio context; no full-project waveform in RAM',
                      'ace-step': 'independent bounded instrumental chunks; shared prompt and sequential seeds; seamless neural continuity unaccepted'}
        if outpaint:
            assemblies['ace-step'] = 'five-second accepted parent PCM context; right-outpainting; listening and seamless continuity unaccepted'
        provenance = {'schema_version': 1, 'engine': engine, 'settings_sha256': settings_hash,
                      'frames': frames, 'sample_rate': sample_rate, 'channels': 1,
                      'sha256': (metered_assembly_digest if metered_assembly_digest is not None
                                 else digest_file(assembled, cancelled=cancelled)), 'chunks': chunk_count,
                      'reused_chunks': reused, 'mood': mood, 'tempo': tempo, 'seed': seed,
                      'kind': kinds[engine], 'assembly': assemblies[engine],
                      'model': model.cache_identity() if model else None,
                      'listening_acceptance': 'NOT_RUN', 'rights': model.license if model else 'Original procedural score; no sampled recording or bundled SoundFont'}
        if assembly_peak_guard is not None:
            provenance['assembly_peak_guard'] = assembly_peak_guard
        if engine in ('fluidsynth', 'ace-step'):
            provenance['output_rights_notice'] = model.settings['output_rights_notice']
        if description:
            provenance['description'] = description
        if direction is not None:
            provenance.update(direction=asdict(direction), direction_revision=DIRECTION_REVISION,
                instrument_scope=('General MIDI assignment; procedural waveform is a tone preview'
                                  if engine == 'procedural' else 'selected MIDI program or explicit model prompt'),
                fade_frames={'in': fade_in_frames, 'out': fade_out_frames})
        metadata = local_path(target.with_suffix('.music.json'), must_exist=False)
        reuse_metadata = False
        metadata_identity = None
        def check_metadata(expected=None, *, query=cancelled):
            if query():
                raise InterruptedError('Music generation cancelled; verified chunks are saved.')
            try:
                identity = _retained_music_identity(metadata, expected)
                previous_metadata = read_json(metadata)
                previous_reused = previous_metadata.get('reused_chunks')
                if type(previous_reused) is not int or not 0 <= previous_reused <= chunk_count:
                    raise ValueError('Invalid reused chunk count')
                comparable = {key: value for key, value in provenance.items() if key != 'reused_chunks'}
                previous_comparable = {key: value for key, value in previous_metadata.items() if key != 'reused_chunks'}
                # Python equality conflates bool, int and float. Preserve JSON types.
                if json.dumps(previous_comparable, sort_keys=True, separators=(',', ':'), allow_nan=False) != json.dumps(
                        comparable, sort_keys=True, separators=(',', ':'), allow_nan=False):
                    raise ValueError('Different provenance')
                _retained_music_identity(metadata, identity)
            except InterruptedError:
                raise
            except (ValueError, OSError, AttributeError, TypeError) as exc:
                raise FileExistsError(metadata) from exc
            if query():
                raise InterruptedError('Music generation cancelled; verified chunks are saved.')

            return identity

        if metadata.exists():
            metadata_identity = check_metadata()
            reuse_metadata = True
        if cancelled():
            raise InterruptedError('Music generation cancelled; verified chunks are saved.')
        from .jobs import _json_bytes
        companions = []
        expected_companions = {}
        if midi is not None and not reuse_midi:
            companions.append((midi_tmp, midi))
            expected_companions[midi_tmp] = midi_digest
        if not reuse_metadata:
            metadata_tmp = work / 'provenance.partial.json'
            expected_companions[metadata_tmp] = hashlib.sha256(_json_bytes(provenance)).hexdigest()
            _atomic_json(metadata_tmp, provenance)
            companions.append((metadata_tmp, metadata))
        # Cached-only resumes and changes during assembly must also fail
        # closed before any final output or provenance companion is published.
        from .jobs import file_identity, sha256_file
        binary_identity = file_identity(regular_file(binary))
        finish_binary()
        if digest_file(assembled, cancelled=cancelled) != provenance['sha256']:
            raise ValueError('Assembled music changed before publication.')
        # A retained companion may have changed during model verification or staging.

        def verify_retained(query=cancelled):
            # Recheck the reviewed installation before companions and on both
            # sides of the final WAV flush, including cached-only resumes.
            if model is not None:
                _verify_music_manifest_for_publication(model, query)
            if reuse_midi:
                check_midi(midi_identity, query=query)
            if reuse_metadata:
                check_metadata(metadata_identity, query=query)
            if sha256_file(binary, cancelled=query, expected_identity=binary_identity) != binary_digest:
                raise ValueError('Music FFmpeg executable changed before publication.')
        verify_retained()
        if cancelled():
            raise InterruptedError('Music generation cancelled; verified chunks are saved.')
        _publish_wave_and_receipts(assembled, target, companions, cancelled=cancelled,
                                   expected_sha256=provenance['sha256'],
                                   expected_companions=expected_companions,
                                   verify_retained=lambda: verify_retained(content_cancelled),
                                   content_cancelled=content_cancelled)
        return {'path': target, 'provenance': provenance, 'frames': frames,
                'sample_rate': sample_rate, 'midi': midi, 'manifest': metadata}
    finally:
        assembled.unlink(missing_ok=True)

@contextmanager
def _audio_cue_lock(target):
    """Lock a shared cue stem without truncating or adopting foreign files."""
    import stat

    lock_path = local_path(target.with_name(target.stem + '.wav.music.lock'), must_exist=False)
    try:
        info = regular_file(lock_path)
    except FileNotFoundError:
        pass
    else:
        if info.st_nlink != 1 or info.st_size != 0:
            raise FileExistsError(lock_path)
    # Use the same native lock primitives as project_lock, but keep the
    # existing empty cue lock protocol and never open with O_TRUNC.
    flags = (os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    descriptor = os.open(lock_path, flags, 0o600)
    try:
        def validate():
            held = os.fstat(descriptor)
            if (not stat.S_ISREG(held.st_mode) or held.st_nlink != 1 or held.st_size != 0
                    or getattr(held, 'st_file_attributes', 0) & 0x400):
                raise FileExistsError(lock_path)
            current = regular_file(lock_path)
            if not os.path.samestat(held, current) or current.st_size != 0 or current.st_nlink != 1:
                raise FileExistsError(lock_path)

        validate()
        try:
            if os.name == 'nt':
                import msvcrt
                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('This music cue is already rendering in another worker.') from exc
        validate()
        yield
    finally:
        # Closing releases the native lock. Never unlink a path that may
        # have been replaced by another process or belong to someone else.
        os.close(descriptor)

def _reject_other_cue_family(target, *, sound):
    """Do not strand or mislabel another generator's pending WAV companions."""
    suffixes = ('.music.json', '.mid', '.music-work') if sound else ('.sfx.json',)
    for suffix in suffixes:
        marker = target.with_name(target.stem + suffix)
        try:
            marker.lstat()
        except FileNotFoundError:
            continue
        raise FileExistsError(f'Another audio generator owns this stem: {marker}. Choose a new WAV name.')


def render_music(output, *, duration, mood='calm', tempo=90, seed=0, engine='procedural', ffmpeg,
                 gain=.18, sample_rate=48000, manifest=None, cancelled=lambda: False,
                 on_status=lambda message: None, max_output_bytes=16 * 1024**3, description='', direction=None,
                 resume_chunks=(), content_cancelled=None):
    """Serialize cue writes; an explicit pure Stop query remains live during final hashes."""
    from .media_conversion import _cancellation_queries
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    if cancelled():
        raise InterruptedError('Music generation cancelled.')
    target = _output(output)
    with _audio_cue_lock(target):
        if cancelled():
            raise InterruptedError('Music generation cancelled.')
        _reject_other_cue_family(target, sound=False)
        return _render_music(target, duration=duration, mood=mood, tempo=tempo, seed=seed,
                             engine=engine, ffmpeg=ffmpeg, gain=gain, sample_rate=sample_rate,
                             manifest=manifest, cancelled=cancelled, on_status=on_status,
                             max_output_bytes=max_output_bytes, description=description, resume_chunks=resume_chunks,
                             content_cancelled=content_cancelled, **_direction_options(direction))


def generate_music(output, **kwargs):
    """Convenient Path-returning adapter for a production cue."""
    return render_music(output, **kwargs)['path']


def _publish_wave_and_receipts(source, target, companions, *, cancelled,
                               expected_sha256=None, expected_companions=None,
                               verify_retained=lambda: None, content_cancelled=None):
    """Publish the WAV last, validating staged and already moved companions."""
    from .jobs import RenderCancelled, file_identity, sha256_file
    from .media_conversion import _cancellation_queries
    from ..progress import without_progress_observers

    _, content_cancelled = _cancellation_queries(cancelled, content_cancelled)

    def checked_hash(path, identity, *, query=cancelled):
        try:
            return sha256_file(path, cancelled=query, expected_identity=file_identity(identity))
        except RenderCancelled as exc:
            raise InterruptedError('Audio publication cancelled.') from exc

    def snapshot(stage, destination, expected=None):
        identity = regular_file(stage)
        digest = checked_hash(stage, identity)
        if expected is not None and digest != expected:
            raise ValueError('Staged audio changed before publication.')
        return stage, destination, identity, digest

    expected_companions = expected_companions or {}
    identities = [snapshot(stage, destination, expected_companions.get(stage))
                  for stage, destination in companions]
    final = snapshot(source, target, expected_sha256)
    attempted = []

    def moved(stage, destination, expected):
        # A pre-existing hardlink can share an inode without a successful move.
        # A successful no-replace rename removes the original stage name.
        try:
            stage.lstat()
        except FileNotFoundError:
            pass
        else:
            return False
        try:
            current = destination.lstat()
        except FileNotFoundError:
            return False
        return os.path.samestat(current, expected)

    def guard(entry, published=(), *, retained=False):
        # The existing publication primitive calls this again after fsync.
        # A rename may change ctime, so check moved companions by inode and
        # bytes using a fresh verified reader rather than their old ctime.
        if cancelled():
            raise InterruptedError('Audio publication cancelled.')
        # A legacy observer can mutate a previously checked companion or
        # runtime. Run it before the complete authority pass, never between
        # its reads or after them. A pure Event query remains live throughout.
        try:
            with without_progress_observers():
                if retained:
                    verify_retained()
                for stage, destination, identity, digest in published:
                    current = regular_file(destination)
                    if (not os.path.samestat(current, identity)
                            or checked_hash(destination, current, query=content_cancelled) != digest):
                        raise ValueError('Published audio companion changed before WAV publication.')
                stage, _, identity, digest = entry
                if checked_hash(stage, identity, query=content_cancelled) != digest:
                    raise ValueError('Staged audio changed before publication.')
                if content_cancelled():
                    raise InterruptedError('Audio publication cancelled.')
        except RenderCancelled as exc:
            raise InterruptedError('Audio publication cancelled.') from exc
        return False

    try:
        for entry in identities:
            stage, destination, identity, _ = entry
            attempted.append((stage, destination, identity))
            publish_noreplace(stage, destination, cancelled=lambda: guard(entry))
        _publish(source, target, cancelled=lambda: guard(final, identities, retained=True))
    except BaseException:
        if not moved(source, target, final[2]):
            for stage, path, identity in attempted:
                if moved(stage, path, identity):
                    path.unlink()
        raise


def _sound_cue_frames(cue, duration, seed):
    if cue not in SOUND_CUES or type(seed) is not int or not 0 <= seed <= 2**31 - 1:
        raise ValueError('Choose a supported sound cue and a seed from 0 to 2147483647.')
    return round(_number(duration, .01, 600, 'Sound cue duration in seconds') * 24000)


def _check_sound_cue_capacity(target, frames, *, cancelled):
    # This is only a necessary lower bound, not a reservation of disk space.
    free = shutil.disk_usage(target.parent).free
    if cancelled():
        raise InterruptedError('Sound cue generation cancelled.')
    if free < frames * 2 + 44:
        raise OSError('Insufficient free disk for the sound cue WAV.')


def render_sound_cue(output, *, cue, duration, seed, ffmpeg, cancelled=lambda: False,
                     content_cancelled=None):
    """Serialize WAV-last cue publication with a pure final-content Stop query."""
    from .media_conversion import _cancellation_queries
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    if cancelled():
        raise InterruptedError('Sound cue generation cancelled.')
    target = _output(output)
    frames = _sound_cue_frames(cue, duration, seed)
    if cancelled():
        raise InterruptedError('Sound cue generation cancelled.')
    # Refuse known invalid work before creating even a coordination file.
    # The locked implementation repeats capacity/cancellation checks.
    _check_sound_cue_capacity(target, frames, cancelled=cancelled)
    with _audio_cue_lock(target):
        if cancelled():
            raise InterruptedError('Sound cue generation cancelled.')
        _reject_other_cue_family(target, sound=True)
        return _render_sound_cue_bound(target, cue=cue, duration=duration, seed=seed,
                                       ffmpeg=ffmpeg, cancelled=cancelled,
                                       content_cancelled=content_cancelled)


def _render_sound_cue_bound(output, *, cue, duration, seed, ffmpeg, cancelled, content_cancelled=None):
    """Create one procedural PCM sound cue with its own source receipt."""
    from .ffmpeg import wav_info
    from .jobs import _json_bytes, file_identity, sha256_file

    frames = _sound_cue_frames(cue, duration, seed)
    target, binary = _output(output), _binary(ffmpeg)
    seconds = frames / 24000
    if cue == 'door':
        graph = (f'anoisesrc=c=brown:r=24000:a=0.6:d={seconds:.12g}:s={seed},'
                 f'lowpass=f=500,afade=t=out:st=0:d={min(.4, seconds):.12g}')
    elif cue == 'noise':
        graph = f'anoisesrc=c=pink:r=24000:a=0.2:d={seconds:.12g}:s={seed}'
    else:
        frequency, envelope = (1700, 50) if cue == 'click' else (880, 5)
        expression = f'0.35*sin(2*PI*{frequency}*t)*exp(-{envelope}*t)'
        if cue == 'chime':
            expression += '+0.12*sin(2*PI*1320*t)*exp(-4*t)'
        graph = f"aevalsrc=exprs='{expression}':s=24000:d={seconds:.12g}"
    metadata = local_path(target.with_suffix('.sfx.json'), must_exist=False)
    # The receipt is published before WAV. A process loss between those
    # moves can leave a valid receipt; retry only with the exact regenerated
    # bytes and keep the original receipt inode untouched.
    retained_identity = None
    if metadata.exists():
        retained = regular_file(metadata)
        if retained.st_nlink != 1 or retained.st_size > 65536:
            raise FileExistsError(metadata)
        retained_identity = file_identity(retained)
    if cancelled():
        raise InterruptedError('Sound cue generation cancelled.')
    _check_sound_cue_capacity(target, frames, cancelled=cancelled)
    binary_identity = file_identity(regular_file(binary))
    binary_digest = sha256_file(binary, cancelled=cancelled, expected_identity=binary_identity)
    with tempfile.TemporaryDirectory(prefix='.carr-sound-cue-', dir=target.parent) as temporary:
        root = Path(temporary)
        rendered, receipt = root / 'cue.wav', root / 'provenance.json'
        diagnostics = _run([binary, '-hide_banner', '-loglevel', 'error', '-nostdin', '-protocol_whitelist', 'file',
              '-filter_threads', '1', '-f', 'lavfi', '-i', graph, '-af', f'apad=whole_len={frames},atrim=end_sample={frames}',
              '-ac', '1', '-ar', '24000', '-threads', '1', '-c:a', 'pcm_s16le', '-f', 'wav', '-n', rendered],
             timeout=max(30, seconds), cancelled=cancelled, env=offline_environment(), output=rendered,
             return_stderr=True)
        if diagnostics:
            raise EngineUnavailable('Local sound cue rendering reported an error.')
        rendered_identity = file_identity(regular_file(rendered))
        info = wav_info(rendered)
        if (info.frames, info.rate, info.channels) != (frames, 24000, 1):
            raise ValueError('The generated cue does not match its expected mono PCM geometry.')
        rendered_digest = sha256_file(rendered, cancelled=cancelled, expected_identity=rendered_identity)
        provenance = {'schema_version': 1, 'engine': 'procedural-sfx', 'cue': cue,
                      'frames': frames, 'sample_rate': 24000, 'seed': seed,
                      'sha256': rendered_digest,
                      'ffmpeg_sha256': binary_digest,
                      'rights': 'Original procedural cue synthesized from numeric settings.'}
        receipt_digest = hashlib.sha256(_json_bytes(provenance)).hexdigest()
        from .media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, content_cancelled)

        def verify_retained(query=cancelled):
            if retained_identity is not None:
                current = regular_file(metadata)
                if (current.st_nlink != 1 or file_identity(current) != retained_identity
                        or sha256_file(metadata, cancelled=query,
                                       expected_identity=retained_identity) != receipt_digest):
                    raise FileExistsError(metadata)

        verify_retained()
        companions = [] if retained_identity is not None else [(receipt, metadata)]
        if companions:
            _atomic_json(receipt, provenance)
        # Recheck both identities after preparing the receipt. These are
        # persistent-change boundary checks, not immutable process-launch pins.
        def verify_runtime(query=cancelled):
            if sha256_file(binary, cancelled=query, expected_identity=binary_identity) != binary_digest:
                raise RuntimeError('The local FFmpeg executable changed during sound cue generation.')

        def verify_publication():
            verify_retained(content_cancelled)
            # The WAV-last helper repeats this after flushing the staged WAV.
            verify_runtime(content_cancelled)

        verify_runtime()
        if sha256_file(rendered, cancelled=cancelled, expected_identity=rendered_identity) != rendered_digest:
            raise RuntimeError('The sound cue changed before publication.')
        if cancelled():
            raise InterruptedError('Sound cue generation cancelled.')
        _publish_wave_and_receipts(rendered, target, companions, cancelled=cancelled,
                                   expected_sha256=rendered_digest,
                                   expected_companions={receipt: receipt_digest},
                                   verify_retained=verify_publication, content_cancelled=content_cancelled)
    return {'path': target, 'manifest': metadata, 'provenance': provenance}
