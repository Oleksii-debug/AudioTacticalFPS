"""Measured scene-marker projection and retained production validation."""
from . import ffmpeg as audio
from .jobs import check_cancelled
from .models import canonical


def playback_markers(plan, chapters, frames, cancelled):
    """Project saved markers onto contiguous, measured chapter PCM intervals.

    Out-of-range markers stay in the saved plan/timeline but are not playable.
    Preserve the saved order and labels, including coincident markers.
    """
    check_cancelled(cancelled)
    if (type(frames) is not int or frames < 1 or not isinstance(chapters, list)
            or len(chapters) != len(plan.scenes)):
        raise ValueError('Invalid measured chapter inventory for scene markers.')
    boundaries = {}
    position = 0
    for scene, chapter in zip(plan.scenes, chapters, strict=True):
        check_cancelled(cancelled)
        if not isinstance(chapter, dict):
            raise ValueError('Invalid measured chapter for scene markers.')
        start, end = chapter.get('start_frame'), chapter.get('end_frame')
        rate = chapter.get('sample_rate')
        if (chapter.get('id') != scene.id or chapter.get('title') != scene.title
                or type(rate) is not int or rate != plan.sample_rate
                or type(start) is not int or type(end) is not int
                or start != position or not start < end <= frames):
            raise ValueError('Invalid measured chapter boundaries for scene markers.')
        boundaries[scene.id] = (start, end)
        position = end
    if position != frames:
        raise ValueError('Measured chapters do not cover the programme.')
    projected = []
    for marker in plan.markers:
        check_cancelled(cancelled)
        start, end = boundaries[marker.scene_id]
        frame = start + round(marker.position * plan.sample_rate)
        if frame < end:
            projected.append({'frame': frame, 'label': marker.label})
    check_cancelled(cancelled)
    return projected


def retained_markers_match(directory, plan, result, cancelled):
    """Reject stale/fabricated playback markers before reusing a completion.

    The caller has already checked the listed file sizes and hashes. For a
    completion carrying chapter metadata also binds those boundaries to the
    retained PCM containers, even when the plan has no playback markers.
    Historical unmarked completions without chapter metadata remain readable,
    but their chapter WAV inventory must cover the measured master exactly.
    """
    check_cancelled(cancelled)
    if not plan.markers:
        if 'playback_markers' in result and result['playback_markers'] != []:
            return False
    try:
        legacy = not plan.markers and 'chapters' not in result
        frames = result['frames']
        if type(frames) is not int or frames < 1:
            return False
        chapters = None if legacy else result['chapters']
        expected = [] if legacy else playback_markers(plan, chapters, frames, cancelled)
        rate, duration = result['sample_rate'], result['duration_seconds']
        if (type(rate) is not int or rate != plan.sample_rate
                or type(duration) not in (int, float) or duration != frames / rate):
            return False
        if plan.markers and canonical(result['playback_markers']) != canonical(expected):
            return False
        names = set()
        for record in result['files']:
            check_cancelled(cancelled)
            names.add(record['name'])
        check_cancelled(cancelled)
        if 'master.wav' not in names:
            return False
        master = audio.wav_info(directory / 'master.wav')
        check_cancelled(cancelled)
        if (master.frames != frames or master.rate != rate or master.channels != 2):
            return False
        measured = 0
        for index, _ in enumerate(plan.scenes, 1):
            check_cancelled(cancelled)
            name = f'chapter-{index:06d}.wav'
            if name not in names:
                return False
            info = audio.wav_info(directory / name)
            check_cancelled(cancelled)
            if (info.frames < 1 or info.rate != plan.sample_rate or info.channels != 2):
                return False
            if chapters is not None:
                chapter = chapters[index - 1]
                if info.frames != chapter['end_frame'] - chapter['start_frame']:
                    return False
            measured += info.frames
            if measured > frames:
                return False
        if measured != frames:
            return False
    except (InterruptedError, TimeoutError):
        raise
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        check_cancelled(cancelled)
        return False
    check_cancelled(cancelled)
    return True
