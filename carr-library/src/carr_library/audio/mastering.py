"""Fixed-timeline stereo mastering through the existing bounded FFmpeg owner."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile

from . import ffmpeg as audio
from .jobs import (check_cancelled, file_identity, publish_noreplace,
                   regular_file, verified_reader)
from .models import SAMPLE_RATES, master_chain, number
from .master_loudness import correct_master_loudness


MASTER_REVISION = 5


def process_master(source, output, *, ffmpeg, effects=(), mix=1.0,
                   cancelled=lambda: False, reserve=None):
    """Blend the full processed programme without changing its sample timeline.

    Mixing is linear. Only a terminal loudness effect at full wet may receive
    a bounded, independently measured gain correction, prioritizing its
    explicitly selected true-peak ceiling. The existing 0.95 safety limiter
    only reduces sample peaks beyond its ceiling. Tails
    are deliberately trimmed at the final measured programme boundary.
    """
    check_cancelled(cancelled)
    effects = master_chain(effects)
    number(mix, 0, 1, 'Master dry/wet mix')
    source, output = Path(source).absolute(), audio._destination(output)
    check_cancelled(cancelled)
    identity = file_identity(regular_file(source))
    check_cancelled(cancelled)
    with tempfile.TemporaryDirectory(prefix='.master-', dir=output.parent) as folder:
        stage = Path(folder) / 'master.wav'
        # Retain the existing immutable-input lease while the native process
        # reads by path. On Windows it excludes writers/renames, including a
        # same-size write whose timestamps or bytes are subsequently restored.
        with verified_reader(source, expected_identity=identity):
            check_cancelled(cancelled)
            info = audio.wav_info(source)
            check_cancelled(cancelled)
            if info.channels != 2 or info.frames < 1 or info.rate not in SAMPLE_RATES:
                raise ValueError('Master processing requires a nonempty stereo PCM programme.')
            # The dry path retains the typed chain, but does not admit or
            # compile inactive, sample-rate-dependent native filters.
            selected = () if mix == 0 else audio.effect_filters(effects, sample_rate=info.rate)
            check_cancelled(cancelled)
            base = 'aformat=sample_fmts=fltp:channel_layouts=stereo'
            aligned = f'aresample={info.rate},apad=whole_len={info.frames},atrim=end_sample={info.frames}'
            if mix == 0 or not selected:
                graph = f'[0:a]{base}[sum];'
            elif mix == 1:
                graph = f'[0:a]{base},' + ','.join(selected) + f',{aligned}[sum];'
            else:
                # Delayed filters (notably afftdn) can make older amix versions
                # finish the dry input before the wet branch supplies samples.
                # Use independent demuxers and equal zero-padded sample blocks;
                # both branches start at frame zero and end at the same block.
                blocks = 'asetnsamples=n=1024:p=1,asetpts=N/SR/TB'
                graph = (f'[0:a]{base},volume={1 - mix:.12g},{blocks}[dry_level];'
                         f'[1:a]{base},' + ','.join(selected) + f',{aligned},volume={mix:.12g},{blocks}[wet_level];'
                         '[dry_level][wet_level]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0[sum];')
            graph += (f'[sum]alimiter=limit=0.95:level=0:latency=1,'
                      f'{aligned}[out]')
            # The shared owner drains the whole child family before this
            # lease, private stage or outer resource reservation can unwind.
            inputs = ['-protocol_whitelist', 'file', '-f', 'wav', '-i', str(source)]
            if selected and 0 < mix < 1:
                inputs += inputs[:]
            audio.run_ffmpeg(ffmpeg, [*inputs,
                '-filter_complex', graph, '-map', '[out]', *audio._wav_arguments(stage, info.rate)],
                cancelled=cancelled)
            check_cancelled(cancelled)
            result = audio.wav_info(stage)
            check_cancelled(cancelled)
            if (result.frames, result.rate, result.channels) != (info.frames, info.rate, 2):
                raise RuntimeError('Master processing changed the measured programme timeline.')
            stage = correct_master_loudness(stage, result, ffmpeg=ffmpeg, effects=effects,
                                            mix=mix, reserve=reserve, cancelled=cancelled)
            if file_identity(regular_file(source)) != identity:
                raise RuntimeError('The assembled programme changed during master processing.')
        # A failed final input-lease validation must precede any publication.
        check_cancelled(cancelled)
        publish_noreplace(stage, output, cancelled=cancelled)
    return output


def split_master(source, boundaries, directory, *, cancelled=lambda: False):
    """Copy exact consecutive PCM ranges, without resampling or a second mix.

    The renderer calls this only in its private unpublished output directory.
    If any partition fails, the outer render transaction discards that tree.
    """
    # Freeze caller-owned nested pairs before the first external callback.
    # Bound the snapshot before copying; cancellation remains active before
    # any source probe, output admission or PCM copy.
    if not isinstance(boundaries, (list, tuple)) or not 1 <= len(boundaries) <= 100000:
        raise ValueError('Choose a bounded, complete list of master chapter boundaries.')
    requested = []
    for pair in boundaries:
        if (not isinstance(pair, (tuple, list)) or len(pair) != 2
                or any(type(value) is not int for value in pair)):
            raise ValueError('Chapter partitions must cover consecutive master frames exactly.')
        requested.append((pair[0], pair[1]))
    check_cancelled(cancelled)
    source = Path(source).absolute()
    identity = file_identity(regular_file(source))
    check_cancelled(cancelled)
    info = audio.wav_info(source)
    check_cancelled(cancelled)
    if info.channels != 2:
        raise ValueError('Chapter exports require the stereo master.')
    cursor, outputs, partitions = 0, [], []
    for index, (start, end) in enumerate(requested, 1):
        check_cancelled(cancelled)
        if start != cursor or not cursor < end <= info.frames:
            raise ValueError('Chapter partitions must cover consecutive master frames exactly.')
        partitions.append((start, end))
        cursor = end
        outputs.append(audio._destination(Path(directory) / f'chapter-{index:06d}.wav'))
    check_cancelled(cancelled)
    if cursor != info.frames:
        raise ValueError('Chapter partitions must reach the end of the master.')
    with verified_reader(source, expected_identity=identity) as stream:
        check_cancelled(cancelled)
        with tempfile.TemporaryDirectory(prefix='.master-chapters-', dir=directory) as folder:
            stage = Path(folder) / 'chapter.wav'
            for output, (start, end) in zip(outputs, partitions):
                check_cancelled(cancelled)
                stream.seek(info.data_offset + start * 4)
                with stage.open('xb') as destination:
                    audio._write_header(destination, end - start, info.rate, 2)
                    remaining = (end - start) * 4
                    while remaining:
                        check_cancelled(cancelled)
                        block = stream.read(min(1024 * 1024, remaining))
                        if not block:
                            raise RuntimeError('The mastered programme was truncated during chapter export.')
                        destination.write(block)
                        remaining -= len(block)
                    destination.flush()
                    os.fsync(destination.fileno())
                check_cancelled(cancelled)
                publish_noreplace(stage, output, cancelled=cancelled)
    # The source reader and private chapter stage may settle a late Stop.
    check_cancelled(cancelled)
    return tuple(outputs)
