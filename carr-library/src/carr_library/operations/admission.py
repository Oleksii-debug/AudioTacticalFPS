"""Declared admission for the supplied worker; no hardware or quality claim."""
import os

from .models import ResourceRequest, ResourceUnavailable

MIB = 1024 ** 2
GPU_REMAPPING = ('CUDA_VISIBLE_DEVICES', 'CUDA_DEVICE_ORDER', 'HIP_VISIBLE_DEVICES', 'ROCR_VISIBLE_DEVICES')


def transcription_request(definition, job, limits):
    settings = definition['settings']
    if limits.memory_bytes == 0:
        raise ResourceUnavailable('Configure a positive declared memory allowance before transcription.')
    device = settings['device']
    if device not in ('cpu', 'cuda'):
        raise ResourceUnavailable('Choose CPU or CUDA explicitly for shared resource admission; no automatic device fallback was performed.')
    gpu = 'cuda:0' if device == 'cuda' else None
    capacity = dict(limits.gpu_devices).get(gpu, 0) if gpu else 0
    if gpu and not capacity:
        raise ResourceUnavailable('The selected CUDA device needs an explicit shared resource allowance.')
    if gpu and any(os.environ.get(name) for name in GPU_REMAPPING):
        raise ResourceUnavailable('Clear inherited GPU device remapping before reserving the selected CUDA device.')
    sizes = sorted((row['bytes'] for row in definition['inputs']), reverse=True)
    captures = sum(sizes[:settings['parallel_files']])
    formats = sum(settings['output_' + name] for name in ('txt', 'srt', 'vtt', 'json'))
    # Follow the reviewed donor's conservative whole-pool admission until
    # actual worker/model peaks are measured. Disk includes concurrent immutable
    # captures and a declared text/checkpoint allowance, not a measured output
    # duration or a new limit on accepted receipt bytes.
    disk = captures + 32 * MIB + len(sizes) * (formats + 1) * 8 * MIB
    return ResourceRequest(cpu_slots=limits.cpu_slots, memory_bytes=limits.memory_bytes,
        gpu_device=gpu, gpu_memory_bytes=capacity, disk_bytes=disk, disk_path=job)

def _music_device_allowance(limits, devices):
    devices = set(devices)
    if devices - {'cpu', 'cuda'}:
        raise ResourceUnavailable('Choose an explicit supported CPU or CUDA music device.')
    gpu = 'cuda:0' if 'cuda' in devices else None
    capacity = dict(limits.gpu_devices).get(gpu, 0) if gpu else 0
    if gpu and not capacity:
        raise ResourceUnavailable('The selected music CUDA device needs an explicit shared resource allowance.')
    if gpu and any(os.environ.get(name) for name in GPU_REMAPPING):
        raise ResourceUnavailable('Clear inherited GPU device remapping before reserving the selected music device.')
    return gpu, capacity


def generation_request(seconds, root, limits, *, music_device=None, sound_cue=None, resume_pcm_bytes=0,
                       resume_engine=None):
    import math

    if type(seconds) not in (float, int) or not 0 < seconds <= 1e12 or not math.isfinite(seconds):
        raise ValueError('Choose a positive finite generated audio duration.')
    if limits.memory_bytes <= 0:
        raise ResourceUnavailable('Configure a positive declared memory allowance before generating audio.')
    gpu, capacity = _music_device_allowance(limits, () if music_device is None else (music_device,))
    # Credit at most one PCM copy, leaving the other three copies and the
    # original scratch allowance. Neural routes identify their engine explicitly;
    # CPU/GPU admission is unchanged. The renderer refuses to regenerate credit.
    if (type(resume_pcm_bytes) is not int or resume_pcm_bytes < 0
            or resume_pcm_bytes % 2 or resume_pcm_bytes > round(seconds * 48000) * 2
            or (resume_engine is not None and (resume_engine not in ('musicgen', 'ace-step')
                or music_device not in ('cpu', 'cuda') or sound_cue is not None))
            or (resume_pcm_bytes and (sound_cue is not None
                or (music_device is not None and resume_engine is None)))):
        raise ValueError('Invalid music resume disk credit.')
    if sound_cue is None:
        disk = math.ceil(seconds * 48000 * 2 * 4) + 32 * MIB - resume_pcm_bytes
    else:
        # The sound renderer stages one mono PCM16 WAV on the output volume
        # and moves it into place without copying. Use its own admission
        # contract; do not reserve four music-sized PCM copies for a cue.
        from ..audio.music import _sound_cue_frames
        if music_device is not None or type(sound_cue) is not tuple or len(sound_cue) != 2:
            raise ValueError('Choose a procedural sound cue and its seed without a music device.')
        cue, seed = sound_cue
        frames = _sound_cue_frames(cue, seconds, seed)
        disk = frames * 2 + 32 * MIB
    return ResourceRequest(cpu_slots=1, memory_bytes=limits.memory_bytes, gpu_device=gpu,
                           gpu_memory_bytes=capacity, disk_bytes=disk, disk_path=root)


def production_request(plan, root, limits, *, music_devices=(), sound_seconds=None,
                       cancelled=lambda: False):
    """Reserve declared audio working copies without claiming measured duration.

    The existing ChunkCache still enforces the project's hard disk budget.
    Speech uses the donor's conservative half-second per source character;
    explicit pauses and measured local WAV durations remain exact inputs.
    """
    import math
    from ..audio.models import ProductionPlan, Line, Pause
    from ..audio.jobs import check_cancelled
    check_cancelled(cancelled)
    if not isinstance(plan, ProductionPlan):
        raise ValueError('A typed production plan is required for resource admission.')
    if limits.memory_bytes == 0:
        raise ResourceUnavailable('Configure a positive declared memory allowance before production.')
    gpu, capacity = _music_device_allowance(limits, music_devices)
    check_cancelled(cancelled)
    seconds, clip_seconds, used_roles, clip_tracks = 0.0, 0.0, set(), set()
    music = 0
    sounds = sound_seconds or {}
    for scene in plan.scenes:
        check_cancelled(cancelled)
        music = music or int(scene.music is not None)
        scene_seconds = 0.0
        for event in scene.events:
            check_cancelled(cancelled)
            if isinstance(event, Line):
                used_roles.add(event.role)
            if isinstance(event, Pause):
                scene_seconds += event.seconds
                continue
            if isinstance(event, Line) and event.selected_take is None:
                duration = len(event.text) * .5
            else:
                name = event.selected_take if isinstance(event, Line) else event.asset
                duration = sounds.get(name)
                check_cancelled(cancelled)
                if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
                    raise ResourceUnavailable('Measure each selected local sound or take before reserving production resources.')
            if isinstance(event, Line) and event.delivery is not None:
                tempo, _, _, pause = event.delivery.settings()
                check_cancelled(cancelled)
                duration = duration / tempo + pause
            scene_seconds += duration
        clip_end = 0.0
        for clip in scene.clips:
            check_cancelled(cancelled)
            available = sounds.get(clip.asset)
            check_cancelled(cancelled)
            if type(available) not in (int, float) or not math.isfinite(available) or available <= 0:
                raise ResourceUnavailable('Measure each retained clip before reserving production resources.')
            duration = available - clip.trim_start if clip.duration is None else clip.duration
            if duration <= 0 or clip.trim_start + duration > available + 1 / plan.sample_rate:
                raise ResourceUnavailable('A clip selection exceeds its measured retained source.')
            clip_seconds += duration
            clip_end = max(clip_end, clip.start + duration)
            clip_tracks.add(clip.track)
        seconds += max(scene_seconds, scene.minimum_duration, clip_end)
    check_cancelled(cancelled)
    pcm = math.ceil(max(1.0, seconds) * plan.sample_rate * 4)
    stems = len(used_roles) + 1 + len(clip_tracks) if plan.export_stems else 0
    # Cache, staged mix, independent publication, stems, generated music,
    # optional encoding and metadata may coexist on the selected output disk.
    mastering = 4 if plan.render_schema_version >= 3 else 0
    disk = (pcm * (8 + mastering + 3 * stems + 3 * music + int(plan.output_format != 'wav'))
            + math.ceil(clip_seconds * plan.sample_rate * 4) * 3 + 32 * MIB)
    check_cancelled(cancelled)
    return ResourceRequest(cpu_slots=limits.cpu_slots, memory_bytes=limits.memory_bytes,
        gpu_device=gpu, gpu_memory_bytes=capacity, disk_bytes=disk, disk_path=root)


def document_request(root, scratch, limits):
    """Use the existing native parser's 3 GiB limit as a declared allowance.

    Windows has time/process isolation, not a claimed address-space sandbox.
    Disk estimates cover retained sources/checkpoints and separate parser
    scratch; they do not replace the existing format and extraction budgets.
    """
    return ResourceRequest(cpu_slots=limits.cpu_slots, memory_bytes=3 * 1024 ** 3,
        disk_bytes=1024 * MIB, disk_path=root, additional_disks=((scratch, 512 * MIB),))
