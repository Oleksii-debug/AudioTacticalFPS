"""Bounded local FFmpeg operations and lossless streaming PCM assembly.

User strings never enter a filter graph, shell command or media URL. PCM
concatenation only writes a standard RIFF/RF64 container; DSP stays in FFmpeg.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time

from .jobs import (checked_directory, check_cancelled, file_identity, publish_noreplace,
                   regular_file, sha256_file, verified_reader)
from .loudness_measurement import parse_loudnorm_input
from .models import Effect, EFFECT_CONTROLS, FORMATS, SAMPLE_RATES, number
from .mp3_gapless import correct_ffmpeg_mp3_delay
from .paths import filename_component
from .pcm_peak import pcm16_peak
from .capture_process import native_audio_environment, start_owned_process, stop_owned_process


# Part of the scene-mix and completed-production cache identity. Increment when
# a mixing algorithm changes, without invalidating expensive speech/music cues.
MIX_REVISION = 2


def generated_music_mix_identity(enabled):
    """Version only scene mixes with a generated music envelope."""
    return {'generated_music_filter_revision': 2} if enabled else {}

# Completed M4A/M4B exports only; reusable PCM chunks keep their identities.
AAC_MOV_TIMING_REVISION = 1


def limiter_cache_identity(effects):
    """Version only chains which may use the sub-frame lookahead correction."""
    return {'limiter_revision': 1} if any(
        effect.enabled and effect.kind == 'limiter'
        and dict(effect.parameters).get('attack_ms', 5) < 0.125
        for effect in effects) else {}


# Cache only the DSP steps affected by the loudnorm finite-sample correction.
LOUDNESS_REVISION = 1


def loudness_cache_identity(effects):
    return {'loudness_revision': LOUDNESS_REVISION} if any(
        effect.enabled and effect.kind == 'loudness' for effect in effects) else {}


def denoise_cache_identity(effects):
    """Invalidate only rendered chains with active FFT denoising."""
    return {'denoise_revision': 1} if any(
        effect.enabled and effect.kind == 'denoise' for effect in effects) else {}


def mp3_gapless_cache_identity(format, sample_rate):
    """Revisit affected completed exports while retaining all synthesis chunks."""
    return {'mp3_gapless_revision': 2} if format == 'mp3' and sample_rate < 32000 else {}


@dataclass(frozen=True)
class WaveInfo:
    rate: int
    channels: int
    frames: int
    data_offset: int
    data_size: int

    @property
    def seconds(self):
        return self.frames / self.rate


def wav_info(path, *, expected_identity=None, allowed_sample_widths=(2,), allow_float32=False):
    """Validate a complete integer PCM RIFF/RF64 container with bounded header reads.

    Studio operations retain the PCM16 default; reference admission can opt
    into other integer PCM widths without creating a second container parser.
    Only an explicitly selected engine boundary may admit finite IEEE float32.

    Inspect trailing chunks too: FFmpeg can select a later data/fmt chunk,
    which must never disagree with the duration accepted during preflight.
    """
    with verified_reader(path, expected_identity=expected_identity) as stream:
        total = os.fstat(stream.fileno()).st_size
        head = stream.read(12)
        if len(head) != 12 or head[:4] not in (b'RIFF', b'RF64') or head[8:] != b'WAVE':
            raise ValueError('Audio must be a PCM WAV file.')
        rf64 = head[:4] == b'RF64'
        declared = struct.unpack('<I', head[4:8])[0]
        if (rf64 and declared != 0xffffffff) or (not rf64 and declared + 8 != total):
            raise ValueError('WAV size declaration does not match the file.')
        data64, frames64, format_info, result = None, None, None, None
        # An attacker cannot make us traverse millions of tiny metadata chunks.
        for _ in range(1024):
            if stream.tell() == total:
                break
            header = stream.read(8)
            if len(header) != 8:
                raise ValueError('Truncated WAV chunk header.')
            name, size = struct.unpack('<4sI', header)
            declared_chunk_size = size
            at = stream.tell()
            if size == 0xffffffff:
                if name != b'data' or not rf64 or data64 is None:
                    raise ValueError('Invalid RF64 size reference.')
                size = data64
            padding = size & 1
            # Python's wave writer can omit a terminal pad for odd 8/24-bit
            # PCM data. Preserve that existing reference format, but only at
            # the exact end of the declared container (no following chunk).
            if (name == b'data' and padding and allowed_sample_widths != (2,)
                    and at + size == total):
                padding = 0
            if at + size + padding > total:
                raise ValueError('Truncated WAV chunk.')
            if name == b'ds64':
                if not rf64 or data64 is not None or not 28 <= size <= 65536:
                    raise ValueError('Invalid RF64 size table.')
                riff_size, data64, frames64, table = struct.unpack('<QQQI', stream.read(28))
                if not table and riff_size + 8 > total:
                    raise ValueError('RF64 audio is truncated.')
                if table or riff_size + 8 != total:
                    raise ValueError('Unsupported or inconsistent RF64 size table.')
            elif name == b'fmt ':
                if format_info is not None or not 16 <= size <= 65536:
                    raise ValueError('Duplicate or invalid WAV format.')
                encoding, channels, rate, byte_rate, align, bits = struct.unpack('<HHIIHH', stream.read(16))
                if encoding == 65534 and size >= 40:
                    extended = stream.read(24)
                    extension_size, valid_bits = struct.unpack('<HH', extended[:4])
                    if not 22 <= extension_size <= size - 18 or valid_bits not in (0, bits):
                        raise ValueError('Expected uncompressed integer PCM.')
                    if extended[8:] == bytes.fromhex('0100000000001000800000aa00389b71'):
                        encoding = 1
                    elif allow_float32 and extended[8:] == bytes.fromhex('0300000000001000800000aa00389b71'):
                        encoding = 3
                    else:
                        raise ValueError('Expected uncompressed integer PCM.')
                floating = allow_float32 and encoding == 3 and bits == 32
                integer = encoding == 1 and bits in (8, 16, 24, 32) and bits // 8 in allowed_sample_widths
                if (not (integer or floating) or channels not in (1, 2) or not 8000 <= rate <= 192000
                        or align != channels * (bits // 8) or byte_rate != rate * align):
                    raise ValueError('Expected mono or stereo PCM16 WAV.' if allowed_sample_widths == (2,)
                                     else 'Expected mono or stereo integer PCM WAV.')
                format_info = (rate, channels, align, floating)
            elif name == b'data':
                if rf64 and declared_chunk_size != 0xffffffff:
                    raise ValueError('RF64 data requires its 64-bit size sentinel.')
                if result is not None or format_info is None or size <= 0 or (rf64 and data64 is None):
                    raise ValueError('Duplicate, empty or invalid WAV audio data.')
                rate, channels, align, floating = format_info
                if size % align:
                    raise ValueError('Incomplete audio frame.')
                if frames64 not in (None, 0, size // align):
                    raise ValueError('RF64 frame count does not match its PCM data.')
                if rf64 and size != data64:
                    raise ValueError('RF64 data size does not match its size table.')
                if floating:
                    # Reject non-finite neural output before FFmpeg can silently
                    # quantize it. Float32 is an opt-in, bounded worker format.
                    if size > 128 * 1024**2:
                        raise ValueError('IEEE float32 WAV exceeds the music worker byte budget.')
                    remaining = size
                    while remaining:
                        count = min(remaining, 64 * 1024)
                        block = stream.read(count)
                        if len(block) != count or any(not math.isfinite(value) for (value,) in struct.iter_unpack('<f', block)):
                            raise ValueError('Truncated or non-finite IEEE float32 WAV audio.')
                        remaining -= count
                result = WaveInfo(rate, channels, size // align, at, size)
            stream.seek(at + size + padding)
        if stream.tell() != total:
            raise ValueError('Too many WAV metadata chunks.')
        if result is not None:
            return result
    raise ValueError('No valid PCM audio data found.')


def trusted_ffmpeg(path):
    path = Path(path)
    if not path.is_absolute() or not path.is_file():
        raise ValueError('Select an installed FFmpeg executable using its absolute path.')
    return str(path)


def _ffmpeg_environment():
    return native_audio_environment()


def run_ffmpeg(ffmpeg, arguments, *, cancelled=lambda: False, loglevel='error'):
    """No shell/network inputs; existing callbacks own duration and disk limits."""
    binary = trusted_ffmpeg(ffmpeg)
    check_cancelled(cancelled)
    with tempfile.TemporaryFile() as log:
        process = start_owned_process(
            [binary, '-hide_banner', '-nostdin', '-loglevel', loglevel, *arguments],
            stdout=subprocess.DEVNULL, stderr=log, env=_ffmpeg_environment())
        try:
            while True:
                check_cancelled(cancelled)
                if os.fstat(log.fileno()).st_size > 1024 * 1024:
                    raise RuntimeError('FFmpeg returned excessive diagnostic output.')
                if process.poll() is not None:
                    break
                time.sleep(0.03)
            # Include a fast child that crossed its log budget between polls.
            check_cancelled(cancelled)
            if os.fstat(log.fileno()).st_size > 1024 * 1024:
                raise RuntimeError('FFmpeg returned excessive diagnostic output.')
            log.seek(0)
            message = log.read(1024 * 1024).decode('utf-8', errors='replace')
            if process.returncode:
                raise RuntimeError('FFmpeg could not complete the audio operation: ' + message[-4000:])
            return message
        finally:
            # Do this while the explicit diagnostic stream and outer render
            # stage/resource lease still exist, including an exited leader.
            stop_owned_process(process)


def ffmpeg_identity(path, *, cancelled=lambda: False):
    check_cancelled(cancelled)
    binary = trusted_ffmpeg(path)
    command = [binary, '-version']
    started = time.monotonic()
    with tempfile.TemporaryFile() as log:
        process = start_owned_process(command, stdout=log, stderr=log,
                                      env=_ffmpeg_environment())
        try:
            while True:
                check_cancelled(cancelled)
                if time.monotonic() - started > 10:
                    raise subprocess.TimeoutExpired(command, 10)
                if os.fstat(log.fileno()).st_size > 1024 * 1024:
                    raise RuntimeError('FFmpeg returned excessive version information.')
                if process.poll() is not None:
                    break
                time.sleep(.03)
            check_cancelled(cancelled)
            if os.fstat(log.fileno()).st_size > 1024 * 1024:
                raise RuntimeError('FFmpeg returned excessive version information.')
            log.seek(0)
            raw = log.read(1024 * 1024 + 1)
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, command, output=raw)
        finally:
            stop_owned_process(process)
    lines = raw[:16384].decode('utf-8', 'replace').splitlines()
    if not lines:
        raise RuntimeError('The selected FFmpeg executable returned no version information.')
    import hashlib
    return {'binary_sha256': sha256_file(path, cancelled=cancelled), 'version': lines[0],
            'version_sha256': hashlib.sha256(raw).hexdigest()}


def _tempo_filters(value):
    """Keep each atempo stage within its well supported 0.5..2 interval."""
    filters = []
    while value < 0.5:
        filters.append('atempo=0.5')
        value /= 0.5
    while value > 2:
        filters.append('atempo=2')
        value /= 2
    filters.append(f'atempo={value:.12g}')
    return filters


def _extended_effect(effect, sample_rate, *, index=0):
    p = dict(effect.parameters)
    values = {name: p.get(name, spec[0])
              for name, spec in EFFECT_CONTROLS[effect.kind].items()}
    kind, v = effect.kind, values
    if kind == 'gain':
        return [f'volume={v["gain_db"]:.8f}dB']
    if kind in ('lowshelf', 'highshelf', 'notch'):
        if v['frequency'] >= sample_rate / 2:
            raise ValueError('Filter frequency must be below half the input sample rate.')
        if kind == 'notch':
            return [f'bandreject=f={v["frequency"]:.8f}:t=q:w={v["q"]:.8f}']
        name = 'bass' if kind == 'lowshelf' else 'treble'
        return [f'{name}=f={v["frequency"]:.8f}:t=q:w={v["q"]:.8f}:g={v["gain_db"]:.8f}']
    if kind == 'limiter':
        ceiling = 10 ** (v['ceiling_db'] / 20)
        # FFmpeg rejects a lookahead shorter than one input frame. Round the
        # minimum upward to the precision used in the filter string.
        minimum_attack = math.ceil(1000 * 10**8 / sample_rate) / 10**8
        attack = max(v['attack_ms'], minimum_attack)
        return [f'alimiter=limit={ceiling:.10f}:level=0:latency=1'
                f':attack={attack:.8f}:release={v["release_ms"]:.8f}']
    if kind in ('declick', 'declip'):
        return ['adeclick' if kind == 'declick' else 'adeclip']
    if kind == 'deesser':
        return [f'deesser=i={v["intensity"]:.8f}:m={v["max_reduction"]:.8f}:f={v["frequency"]:.8f}']
    if kind == 'reverb':
        # Four bounded reflections, not convolution or an RT60 simulation.
        # FFmpeg aecho rejects zero decay, including values rounded to zero.
        # Preserve the delay/decay pairing when an inaudible reflection drops out.
        reflections = [(f'{v["pre_delay_ms"] + v["room_ms"] * factor:.8f}',
                        f'{v["mix"] * v["decay"] ** i:.8f}')
                       for i, factor in enumerate((1, 1.73, 2.39, 3.11), 1)]
        reflections = [(delay, decay) for delay, decay in reflections if float(decay) > 0]
        if not reflections:
            return []
        delays, decays = ('|'.join(values) for values in zip(*reflections))
        level = 1 / (1 + v["mix"])
        if v['damping'] == 0:
            # Preserve the exact historical filter for absent/neutral damping.
            return [f'aecho=1:{level:.8f}:{delays}:{decays}']
        # A low-pass belongs on the reflected signal only. aecho in_gain=0
        # removes its direct signal while keeping the delayed contributions.
        # Distinct internal labels permit several reverbs in an ordered chain.
        # Relative cutoff stays below the actual input Nyquist at every rate.
        cutoff = sample_rate * 0.49 * 0.05 ** v['damping']
        label = f'carr_rv{index}'
        return [
            f'asplit=2[{label}dry][{label}wet];'
            f'[{label}dry]volume={level:.8f}[{label}direct];'
            f'[{label}wet]lowpass=f={cutoff:.8f},'
            f'aecho=0:{level:.8f}:{delays}:{decays}[{label}reflected];'
            f'[{label}direct][{label}reflected]'
            'amix=inputs=2:duration=longest:dropout_transition=0:normalize=0'
        ]
    if kind == 'chorus':
        if v['mix'] == 0:
            return []
        return [f'chorus=1:{1 / (1 + v["mix"]):.8f}:{v["delay_ms"]:.8f}'
                f':{v["mix"]:.8f}:{v["speed_hz"]:.8f}:{v["depth_ms"]:.8f}']
    if kind == 'tempo':
        return _tempo_filters(v['factor'])
    if kind == 'pitch':
        factor = 2 ** (v['semitones'] / 12)
        # Establish the true input rate even when an earlier loudnorm stage
        # negotiated a higher rate. A different output rate is not pitch.
        return [f'aresample={sample_rate}', f'asetrate={sample_rate * factor:.12g}',
                f'aresample={sample_rate}', *_tempo_filters(1 / factor)]
    if kind == 'width':
        return [f'extrastereo=m={v["factor"]:.8f}:c=0']
    if kind == 'loudness':
        # Some FFmpeg builds emit NaN for silent or below-gate input. Never
        # feed a non-finite sample into the safety limiter (which can turn it
        # into near-full-scale DC). Preserve every finite channel sample.
        return [f'loudnorm=I={v["target_lufs"]:.8f}:TP={v["peak_db"]:.8f}:LRA={v["range_lu"]:.8f}',
                "aeval=exprs='if(isnan(val(ch))+isinf(val(ch)),0,val(ch))':channel_layout=same"]
    raise ValueError('Unsupported audio effect.')


def neutral_timing_effect(effect):
    """An enabled identity tempo/pitch must not enter FFmpeg's atempo DSP."""
    if not isinstance(effect, Effect) or not effect.enabled:
        return False
    parameters = dict(effect.parameters)
    return ((effect.kind == 'tempo' and parameters.get('factor', 1) == 1)
            or (effect.kind == 'pitch' and parameters.get('semitones', 0) == 0))


def effect_filters(effects, *, sample_rate=48000):
    if type(sample_rate) is not int or not 8000 <= sample_rate <= 192000:
        raise ValueError('Unsupported effect input sample rate.')
    filters = []
    for index, effect in enumerate(effects):
        if not isinstance(effect, Effect):
            raise ValueError('Expected a typed audio effect.')
        if not effect.enabled or neutral_timing_effect(effect):
            continue
        p = dict(effect.parameters)
        if effect.kind in ('highpass', 'lowpass'):
            default = 80 if effect.kind == 'highpass' else 12000
            frequency = p.get('frequency', default)
            if frequency >= sample_rate / 2:
                raise ValueError('Filter frequency must be below half the input sample rate.')
            selected = f"{effect.kind}=f={frequency:.8f}"
            if 'q' in p:
                selected += f":t=q:w={p['q']:.8f}"
            filters.append(selected)
        elif effect.kind == 'equalizer':
            frequency = p.get('frequency', 1000)
            if frequency >= sample_rate / 2:
                raise ValueError('Filter frequency must be below half the input sample rate.')
            filters.append(f"equalizer=f={frequency:.8f}:t=q:w={p.get('q', 1):.8f}:g={p.get('gain_db', 0):.8f}")
        elif effect.kind == 'gate':
            threshold = 10 ** (p.get('threshold_db', -45) / 20)
            selected = f"agate=threshold={threshold:.10f}:attack={p.get('attack_ms', 10):.8f}:release={p.get('release_ms', 200):.8f}"
            if 'ratio' in p:
                selected += f":ratio={p['ratio']:.8f}"
            if 'reduction_db' in p:
                selected += f":range={10 ** (p['reduction_db'] / 20):.10f}"
            hold = p.get('hold_ms', 0)
            if hold:
                # The product supplies mono or stereo here. FFmpeg val(1)
                # reads the final available channel for mono. Use the linked
                # absolute input as a detector, not as audible output. Track
                # the last threshold crossing (sample index + 1; zero means
                # never triggered), with constant memory across frame blocks.
                # A held detector is above the native soft knee; the native
                # sidechain gate still owns attack, release, ratio and range.
                label = f'carr_gt{index}'
                detector = (
                    'st(0,(abs(val(0))+abs(val(1)))/2);'
                    f'st(1,if(gte(ld(0),{threshold:.10f}),n+1,ld(1)));'
                    f'if(gt(ld(1),0)*lte(n+1-ld(1),{hold:.8f}*s/1000),'
                    f'max(ld(0),{threshold * 2:.10f}),ld(0))'
                )
                options = selected.removeprefix('agate=')
                filters.append(
                    f'asplit=2[{label}main][{label}detector];'
                    f"[{label}detector]aeval=exprs='{detector}':c=mono[{label}side];"
                    f'[{label}main][{label}side]sidechaingate={options}'
                )
            else:
                # Zero/omitted hold is the byte-identical historical graph.
                filters.append(selected)
        elif effect.kind == 'compressor':
            threshold = 10 ** (p.get('threshold_db', -20) / 20)
            selected = f"acompressor=threshold={threshold:.10f}:ratio={p.get('ratio', 3):.8f}:attack={p.get('attack_ms', 20):.8f}:release={p.get('release_ms', 250):.8f}"
            if 'knee' in p:
                selected += f":knee={p['knee']:.8f}"
            if 'makeup_db' in p:
                selected += f":makeup={10 ** (p['makeup_db'] / 20):.10f}"
            if 'mix' in p:
                selected += f":mix={p['mix']:.8f}"
            filters.append(selected)
        elif effect.kind == 'delay':
            decay = p.get('decay', 0.25)
            effective_decay = f"{decay * p.get('mix', 1):.8f}"
            # A zero wet contribution is a dry no-op, not an invalid aecho.
            if float(effective_decay) == 0:
                continue
            if 'mix' in p:
                filters.append(f"aecho=1:{1 / (1 + p['mix']):.8f}:{p.get('delay_ms', 250):.8f}:{effective_decay}")
            else:
                filters.append(f"aecho=0.8:0.9:{p.get('delay_ms', 250):.8f}:{effective_decay}")
        elif effect.kind == 'denoise':
            selected = f"afftdn=nr={p.get('reduction_db', 10):.8f}"
            if 'floor_db' in p:
                selected += f":nf={p['floor_db']:.8f}"
            # afftdn has two analysis hops of latency; flush the real tail
            # before dropping that latency so short clips do not become silence.
            # Pin the rate after earlier rate-changing filters (e.g. loudnorm).
            delay = 2 * (sample_rate // 80)
            filters.extend((f'aresample={sample_rate}', f'apad=pad_len={delay}',
                            selected, f'atrim=start_sample={delay}', 'asetpts=PTS-STARTPTS'))
        else:
            filters.extend(_extended_effect(effect, sample_rate, index=index))
    return filters


def _destination(path):
    path = Path(path)
    filename_component(path.name)
    checked_directory(path.parent, create=True)
    if path.exists() or path.is_symlink():
        raise FileExistsError(f'Audio output already exists: {path.name}')
    return path


def _wav_arguments(output, rate):
    return ['-ar', str(rate), '-ac', '2', '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', str(output)]


SHORT_VOICE_RESAMPLE_REVISION = 1
# These filters retain the input timeline/rate, including their EOF flush.
# This is an explicit allowlist, not a blanket rule for unknown effects.
_SHORT_FIXED_EFFECTS = frozenset((
    'highpass', 'lowpass', 'equalizer', 'gate', 'compressor', 'lowshelf',
    'highshelf', 'notch', 'limiter', 'deesser', 'width', 'declick', 'declip',
))
SHORT_VOICE_RESAMPLE_EFFECT_REVISION = 1


def _fixed_voice_resample_chain(effects):
    return all(not e.enabled or e.kind in ('gain', 'denoise')
               or e.kind in _SHORT_FIXED_EFFECTS or neutral_timing_effect(e)
               for e in effects)


def extended_short_voice_resample_chain(effects):
    """Whether an otherwise fixed chain has a newly admitted active effect."""
    effects = tuple(effects)
    return (_fixed_voice_resample_chain(effects)
            and any(e.enabled and e.kind in _SHORT_FIXED_EFFECTS for e in effects))


def _resample_minimum(source_rate, sample_rate):
    return 64 * ((source_rate + sample_rate - 1) // sample_rate)


def exact_resample_filters(source_rate, frames, sample_rate, output_frames):
    """Flush a selected interval with silence, never adjacent source material."""
    filters = []
    if source_rate != sample_rate and frames < _resample_minimum(source_rate, sample_rate):
        filters.append(f'apad=whole_len={_resample_minimum(source_rate, sample_rate)}')
    filters.extend((f'aresample={sample_rate}', f'apad=whole_len={output_frames}',
                    f'atrim=end_sample={output_frames}'))
    return filters


def short_voice_resample_frames(source_rate, frames, sample_rate, effects=()):
    # Only chains with an established fixed timeline/rate may use the exact
    # source-derived output geometry. Tempo, pitch, echo, loudnorm etc. keep
    # their existing measured native output duration.
    if (source_rate == sample_rate or frames >= _resample_minimum(source_rate, sample_rate)
            or not _fixed_voice_resample_chain(effects)):
        return None
    return max(1, round(frames * sample_rate / source_rate))


def short_voice_resample_cache_identity(source_rate, frames, sample_rate, effects=()):
    return ({'short_voice_resample_revision': SHORT_VOICE_RESAMPLE_REVISION}
            if short_voice_resample_frames(source_rate, frames, sample_rate, effects) is not None else {})


def process_voice(source, output, *, ffmpeg, sample_rate=48000, pan=0.0, gain=1.0,
                  effects=(), cancelled=lambda: False, expected_identity=None):
    check_cancelled(cancelled)
    if type(sample_rate) is not int or sample_rate not in SAMPLE_RATES:
        raise ValueError('Unsupported sample rate.')
    number(pan, -1, 1, 'Pan')
    number(gain, 0, 2, 'Gain')
    effects = tuple(effects)
    check_cancelled(cancelled)
    source = Path(source).absolute()
    identity = file_identity(regular_file(source))
    check_cancelled(cancelled)
    if expected_identity is not None and identity != expected_identity:
        raise RuntimeError('An audio input changed after it was validated. Restart the production.')
    # Hold the same immutable read lease as positioned clip processing. Its
    # final validation must succeed before publishing the rendered derivative.
    with ExitStack() as stage:
        with verified_reader(source, expected_identity=identity):
            check_cancelled(cancelled)
            source_info = wav_info(source)
            check_cancelled(cancelled)
            selected_filters = effect_filters(effects, sample_rate=source_info.rate)
            left, right = math.sqrt((1 - pan) / 2), math.sqrt((1 + pan) / 2)
            placement = f'pan=stereo|c0={left:.9f}*c0|c1={right:.9f}*c0'
            graph = ['aformat=sample_fmts=fltp:channel_layouts=mono', f'volume={gain:.9f}']
            if any(effect.kind == 'width' and effect.enabled for effect in effects):
                # A stereo width control needs the actual stereo placement. Preserve
                # the declared chain order after placement when this new control is used.
                graph.extend((placement, *selected_filters))
            else:
                # Existing projects keep their previous mono-effects-then-pan graph.
                graph.extend((*selected_filters, placement))
            graph.append('alimiter=limit=0.95:level=0:latency=1')
            expected_frames = short_voice_resample_frames(source_info.rate, source_info.frames, sample_rate, effects)
            if expected_frames is not None:
                graph.extend(exact_resample_filters(source_info.rate, source_info.frames,
                                                    sample_rate, expected_frames))
            check_cancelled(cancelled)
            output = _destination(output)
            check_cancelled(cancelled)
            # Keep the stage alive across source-lease final validation.
            temp = stage.enter_context(tempfile.TemporaryDirectory(prefix='.process-', dir=output.parent))
            target = Path(temp) / 'chunk.wav'
            run_ffmpeg(ffmpeg, ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(source),
                               '-vn', '-af', ','.join(graph), *_wav_arguments(target, sample_rate)], cancelled=cancelled)
            check_cancelled(cancelled)
            result = wav_info(target)
            check_cancelled(cancelled)
            if (result.channels != 2 or result.rate != sample_rate or result.frames <= 0
                    or expected_frames is not None and result.frames != expected_frames):
                raise RuntimeError('The voice processor returned an invalid waveform.')
            if file_identity(regular_file(source)) != identity:
                raise RuntimeError('An audio input changed during processing. Restart the production.')
            check_cancelled(cancelled)
        check_cancelled(cancelled)
        publish_noreplace(target, output, cancelled=cancelled)
    return output


def _write_header(stream, frames, rate, channels):
    data_size = frames * channels * 2
    fmt = struct.pack('<HHIIHH', 1, channels, rate, rate * channels * 2, channels * 2, 16)
    if data_size + 36 <= 0xffffffff:
        stream.write(b'RIFF' + struct.pack('<I', data_size + 36) + b'WAVEfmt ' + struct.pack('<I', 16) + fmt + b'data' + struct.pack('<I', data_size))
    else:
        # RF64 data starts at byte 80. ds64 stores the 64-bit sizes and count.
        stream.write(b'RF64\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, data_size + 72, data_size, frames, 0))
        stream.write(b'fmt ' + struct.pack('<I', 16) + fmt + b'data\xff\xff\xff\xff')


def silence(output, frames, *, sample_rate=48000, channels=2, cancelled=lambda: False):
    check_cancelled(cancelled)
    if (type(frames) is not int or frames < 1 or type(sample_rate) is not int
            or sample_rate not in SAMPLE_RATES or type(channels) is not int or channels not in (1, 2)):
        raise ValueError('Invalid silence format or duration.')
    output = _destination(output)
    check_cancelled(cancelled)
    with tempfile.TemporaryDirectory(prefix='.silence-', dir=output.parent) as temp:
        target = Path(temp) / 'silence.wav'
        with target.open('wb') as stream:
            _write_header(stream, frames, sample_rate, channels)
            remaining, zero = frames * channels * 2, b'\0' * (1024 * 1024)
            while remaining:
                check_cancelled(cancelled)
                size = min(remaining, len(zero))
                stream.write(zero[:size])
                remaining -= size
            check_cancelled(cancelled)
            stream.flush()
            os.fsync(stream.fileno())
        check_cancelled(cancelled)
        publish_noreplace(target, output, cancelled=cancelled)
    return output


def concatenate(inputs, output, *, cancelled=lambda: False, on_status=lambda message: None):
    """Exact PCM concatenation, bounded RAM, and RIFF/RF64 selected by size.

    Inputs must already share rate/channels. No ceiling on final duration;
    callers enforce their user-selected storage budget before starting.
    """
    check_cancelled(cancelled)
    iterator = iter(inputs)
    entries, frames = [], 0
    # A long queue must stop during enumeration and header preflight, not
    # only when PCM copying starts. Do not create the output directory yet.
    while True:
        check_cancelled(cancelled)
        try:
            raw = next(iterator)
        except StopIteration:
            break
        check_cancelled(cancelled)
        path = Path(raw)
        identity = file_identity(regular_file(path))
        check_cancelled(cancelled)
        info = wav_info(path, expected_identity=identity)
        check_cancelled(cancelled)
        if entries:
            if (info.rate, info.channels) != (rate, channels):
                raise ValueError('Audio segments have different formats; convert them first.')
        else:
            rate, channels = info.rate, info.channels
        entries.append((path, info, identity))
        frames += info.frames
    check_cancelled(cancelled)
    if not entries:
        raise ValueError('Choose at least one audio segment.')
    output = _destination(output)
    check_cancelled(cancelled)
    with tempfile.TemporaryDirectory(prefix='.assemble-', dir=output.parent) as temp:
        target = Path(temp) / 'assembled.wav'
        with target.open('wb') as dest:
            _write_header(dest, frames, rate, channels)
            for index, (path, info, identity) in enumerate(entries):
                check_cancelled(cancelled)
                on_status(f'Assembling segment {index + 1} of {len(entries)}')
                check_cancelled(cancelled)
                with verified_reader(path, expected_identity=identity) as source:
                    check_cancelled(cancelled)
                    source.seek(info.data_offset)
                    remaining = info.data_size
                    while remaining:
                        check_cancelled(cancelled)
                        block = source.read(min(1024 * 1024, remaining))
                        if not block:
                            raise ValueError('An audio segment was truncated during assembly.')
                        dest.write(block)
                        remaining -= len(block)
            check_cancelled(cancelled)
            dest.flush()
            os.fsync(dest.fileno())
        check_cancelled(cancelled)
        result = wav_info(target)
        check_cancelled(cancelled)
        if (result.frames, result.rate, result.channels) != (frames, rate, channels):
            raise RuntimeError('The assembled duration or format is incorrect.')
        check_cancelled(cancelled)
        publish_noreplace(target, output, cancelled=cancelled)
    return output


def downmix_stereo_stem(source, output, *, ffmpeg, cancelled=lambda: False):
    """Fold an isolated stereo stem into one channel, preserving exact frames.

    Equal 0.5 coefficients cannot increase either input's peak. No normalization
    or master processing is added. Hold the source lease through the DSP read.
    """
    check_cancelled(cancelled)
    output = _destination(output)
    with tempfile.TemporaryDirectory(prefix='.mono-fold-', dir=output.parent) as temp:
        target = Path(temp) / 'mono.wav'
        with ExitStack() as readers:
            source = _retain_dsp_input(readers, source, cancelled)
            info = wav_info(source)
            if info.channels != 2 or info.frames < 1:
                raise ValueError('A mono role stem requires a nonempty stereo source.')
            check_cancelled(cancelled)
            run_ffmpeg(ffmpeg, ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(source),
                '-vn', '-af', 'pan=mono|c0=0.5*c0+0.5*c1', '-ar', str(info.rate),
                '-ac', '1', '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', str(target)],
                cancelled=cancelled)
            check_cancelled(cancelled)
            measured = wav_info(target)
            if (measured.frames, measured.rate, measured.channels) != (info.frames, info.rate, 1):
                raise RuntimeError('The mono stem changed its measured timeline or format.')
        check_cancelled(cancelled)
        publish_noreplace(target, output, cancelled=cancelled)
    return output


def _retain_dsp_input(readers, path, cancelled):
    """Retain one checked input for the whole native read and final validation."""
    check_cancelled(cancelled)
    path = Path(path).absolute()
    identity = file_identity(regular_file(path))
    check_cancelled(cancelled)
    readers.enter_context(verified_reader(path, expected_identity=identity))
    check_cancelled(cancelled)
    return path


def mix_scene(voices, music, output, *, ffmpeg, music_gain=0.15, cancelled=lambda: False):
    """Duck a music bed beneath an already timed stereo narration stem."""
    from contextlib import ExitStack
    check_cancelled(cancelled)
    number(music_gain, 0, 0.8, 'Music gain')
    output = _destination(output)
    check_cancelled(cancelled)
    with tempfile.TemporaryDirectory(prefix='.mix-', dir=output.parent) as temp:
        target = Path(temp) / 'scene.wav'
        with ExitStack() as readers:
            voices = _retain_dsp_input(readers, voices, cancelled)
            info = wav_info(voices)
            check_cancelled(cancelled)
            if info.channels != 2:
                raise ValueError('A scene needs a stereo narration stem.')
            args = ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(voices)]
            if music is None:
                graph = f'[0:a]alimiter=limit=0.95:level=0:latency=1,atrim=end_sample={info.frames}[out]'
            else:
                music = _retain_dsp_input(readers, music, cancelled)
                background = wav_info(music)
                check_cancelled(cancelled)
                if background.rate != info.rate or background.frames != info.frames:
                    raise ValueError('Music and narration timing must match exactly.')
                args += ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(music)]
                fade = min(0.25, info.seconds / 2)
                # The sidechain filter can stop at the shorter queued block stream
                # when a stereo WAV and mono WAV arrive in different decoder block
                # sizes. Keep both inputs alive for one complete trailing silent
                # block beyond the measured scene, then trim the mixed output.
                # This also separates exact-block media EOF from filter drain.
                graph = (f'[0:a]aformat=sample_fmts=fltp:channel_layouts=stereo,'
                         'apad=pad_len=1024,asetnsamples=n=1024:p=1,asplit=2[v][side];'
                         '[1:a]aformat=sample_fmts=fltp:channel_layouts=stereo,'
                         f'volume={music_gain:.9f},afade=t=in:d={fade:.9f},'
                         f'afade=t=out:st={max(0, info.seconds-fade):.9f}:d={fade:.9f},'
                         'apad=pad_len=1024,asetnsamples=n=1024:p=1[bed];'
                         '[bed][side]sidechaincompress=threshold=0.035:ratio=8:attack=10:release=200[ducked];'
                         f'[v][ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=0:latency=1,'
                         f'atrim=end_sample={info.frames}[out]')
            check_cancelled(cancelled)
            # Retain the same worker configuration on both generated-bed routes.
            filter_threads = ['-filter_complex_threads', '1'] if music is not None else []
            run_ffmpeg(ffmpeg, [*args, *filter_threads, '-filter_complex', graph, '-map', '[out]', *_wav_arguments(target, info.rate)], cancelled=cancelled)
            check_cancelled(cancelled)
            result = wav_info(target)
            check_cancelled(cancelled)
            if (result.frames, result.rate, result.channels) != (info.frames, info.rate, 2):
                raise RuntimeError('Mix duration or format changed unexpectedly.')
        check_cancelled(cancelled)
        publish_noreplace(target, output, cancelled=cancelled)
    return output


def measure_peak(path, *, cancelled=lambda: False, expected_identity=None):
    """Integer peak measurement in 1 MiB blocks, independent of project length."""
    check_cancelled(cancelled)
    identity = file_identity(regular_file(path))
    if expected_identity is not None and identity != expected_identity:
        raise RuntimeError('An audio input changed after it was validated. Restart the production.')
    check_cancelled(cancelled)
    with verified_reader(path, expected_identity=identity) as source:
        info, peak = wav_info(path, expected_identity=identity), 0
        check_cancelled(cancelled)
        source.seek(info.data_offset)
        remaining = info.data_size
        while remaining:
            check_cancelled(cancelled)
            block = source.read(min(1024 * 1024, remaining))
            if not block:
                raise ValueError('Truncated audio while measuring peak.')
            peak = max(peak, pcm16_peak(block))
            remaining -= len(block)
    check_cancelled(cancelled)
    return {'peak': peak / 32768, 'clipped': peak >= 32767,
            'frames': info.frames, 'sample_rate': info.rate, 'channels': info.channels,
            'duration_seconds': info.seconds}


def measure_loudness(path, *, ffmpeg, cancelled=lambda: False):
    from contextlib import ExitStack
    with ExitStack() as readers:
        path = _retain_dsp_input(readers, path, cancelled)
        info = wav_info(path)
        check_cancelled(cancelled)
        meter = 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json'

        def measure(filters):
            log = run_ffmpeg(ffmpeg, ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(path),
                                     '-af', filters, '-f', 'null', '-'],
                             cancelled=cancelled, loglevel='info')
            check_cancelled(cancelled)
            return parse_loudnorm_input(log)

        report = measure(meter)
        method = 'FFmpeg loudnorm input measurements'
        # Very short nonzero PCM can yield an undefined native true peak because
        # the analysis window never drains. Meter a zero-padded copy in the
        # filter graph only; do not report its different LUFS/LRA as measured
        # properties of the original duration. Silence stays undefined.
        if report['true_peak_dbfs'] is None and 0 < info.frames < info.rate:
            padded = measure(f'apad=whole_len={info.rate},' + meter)
            if padded['true_peak_dbfs'] is not None:
                report['true_peak_dbfs'] = padded['true_peak_dbfs']
                method += '; true peak only uses zero padding to one second'
    check_cancelled(cancelled)
    return {**report, 'measurement': method}


def transcode(source, output, *, ffmpeg, format, metadata=None, gain_db=0.0, cancelled=lambda: False):
    from contextlib import ExitStack
    check_cancelled(cancelled)
    if not isinstance(format, str) or format not in FORMATS or format == 'wav':
        raise ValueError('Choose a supported compressed audio format.')
    if type(gain_db) not in (int, float) or not -6 <= gain_db <= 0:
        raise ValueError('Listening-copy gain must be between -6 and 0 dB.')
    if gain_db and format in ('flac', 'aiff'):
        raise ValueError('Lossless exports must preserve the PCM programme.')
    output = _destination(output)
    check_cancelled(cancelled)
    with tempfile.TemporaryDirectory(prefix='.encode-', dir=output.parent) as temp:
        target = Path(temp) / ('master.' + format)
        with ExitStack() as readers:
            source = _retain_dsp_input(readers, source, cancelled)
            info = wav_info(source)
            check_cancelled(cancelled)
            codecs = {'flac': ('flac', 'flac'), 'mp3': ('libmp3lame', 'mp3'),
                      'opus': ('libopus', 'opus'), 'm4a': ('aac', 'ipod'),
                      'm4b': ('aac', 'ipod'), 'aiff': ('pcm_s16be', 'aiff'),
                      'ogg': ('libvorbis', 'ogg'), 'aac': ('aac', 'adts'), 'wma': ('wmav2', 'asf')}
            codec, container = codecs[format]
            args = ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(source)]
            if metadata is not None:
                metadata = _retain_dsp_input(readers, metadata, cancelled)
                args += ['-protocol_whitelist', 'file', '-f', 'ffmetadata', '-i', str(metadata), '-map_metadata', '1', '-map_chapters', '1']
            args += ['-map', '0:a:0', '-c:a', codec]
            if format == 'mp3' and metadata is not None:
                # FFmpeg 7.1.5 writes non-syncsafe CHAP/CTOC sizes in ID3v2.4.
                # Version 2.3 uses big-endian sizes and preserves long Unicode chapters.
                args += ['-id3v2_version', '3']
            if format == 'flac' and 0 < info.frames < 16:
                # FLAC STREAMINFO requires a nominal block of at least 16 samples;
                # the final block may be smaller (RFC 9639). New FFmpeg can
                # infer an invalid nominal block from a tiny first/last frame.
                # Set the encoder block size, never pad the lossless PCM.
                args += ['-frame_size', '16']
            filters = [f'volume={gain_db:.8f}dB'] if gain_db else []
            if format == 'opus' and info.rate != 48000 and 0 < info.frames < 128:
                # The default native resampler can drain no frames at all for
                # tiny input, leaving an Ogg header without an audio packet.
                # Feed a bounded zero tail to drain it, then trim the padding
                # at the exact ceil of the source timeline in 48 kHz frames.
                # The original PCM is never changed; normal-length exports
                # and already-48-kHz inputs retain their original route.
                frames = (info.frames * 48000 + info.rate - 1) // info.rate
                filters.extend(('apad=pad_len=128', 'aresample=48000',
                                f'atrim=end_sample={frames}'))
            if filters:
                args += ['-af', ','.join(filters)]
            if format in ('mp3', 'm4a', 'm4b', 'aac', 'wma'):
                args += ['-b:a', '192k']
            if format in ('m4a', 'm4b') and info.rate in SAMPLE_RATES:
                # Preserve AAC edit-list and chapter times in source sample units.
                args += ['-movie_timescale', str(info.rate)]
            if format == 'wma':
                # WMAv2 cannot encode above 48 kHz; make its rate explicit at every
                # accepted project rate instead of relying on encoder negotiation.
                args += ['-ar', '48000']
            if format == 'ogg':
                args += ['-q:a', '5']
            if format == 'opus':
                args += ['-ar', '48000', '-b:a', '128k']
            check_cancelled(cancelled)
            run_ffmpeg(ffmpeg, [*args, '-f', container, '-n', str(target)], cancelled=cancelled)
            check_cancelled(cancelled)
            if regular_file(target).st_size == 0:
                raise RuntimeError('The encoder produced no audio.')
            if format == 'mp3':
                correct_ffmpeg_mp3_delay(target, expected_rate=info.rate,
                    expected_channels=info.channels, expected_frames=info.frames,
                    exact_long_tail=True, check=lambda: check_cancelled(cancelled))
            check_cancelled(cancelled)
        check_cancelled(cancelled)
        publish_noreplace(target, output, cancelled=cancelled)
    return output
