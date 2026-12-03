"""Adjust a recorded line through the existing VoiceWorkshop Praat runtime."""
from pathlib import Path
from tempfile import TemporaryDirectory

from . import jobs
from .ffmpeg import measure_peak, wav_info
from .kx47_voice_profile import _copy_input, _stopped
from .models import number
from .voiceworkshop_review import (
    _WORKER_SETUP, _WORKSHOP_FILES, _comparison_inputs, _new_output,
    _publish_workshop_output, _run_workshop, _workshop_assets, _workshop_fingerprint,
)


CONTOURS = {
    'statement': (0, .2, -1.35),
    'question': (-.4, 0, 2.8),
    'exclamation': (2.2, 1.2, -1.3),
    'dry': (.1, 0, -.25),
    'ironic': (-.3, 1.9, -.85),
}
_CONTOUR_SOURCES = {
    name: _WORKSHOP_FILES[name] for name in ('__init__.py', 'audio.py')
}
_CONTOUR_WORKER = _WORKER_SETUP + r'''
import numpy as np
import parselmouth
from parselmouth.praat import call

item, = data
samples, sample_rate = audio.decode(item['audio_path'])
sound = parselmouth.Sound(samples, sample_rate)
pitch = sound.to_pitch(time_step=.01, pitch_floor=62, pitch_ceiling=525)
frequencies = pitch.selected_array['frequency']
voiced = frequencies > 0
times, frequencies = pitch.xs()[voiced], frequencies[voiced]
if len(times) < 8:
    raise ValueError('The selected recording has too little voiced speech for pitch shaping.')
phase = (times - times[0]) / (times[-1] - times[0])
delta = np.interp(phase, [0, .5, 1], item['semitones'])
manipulation = call(sound, 'To Manipulation', .01, 62, 525)
tier = call('Create PitchTier', 'Dialogue contour', 0, sound.duration)
for when, value in zip(times, frequencies * np.exp2(delta / 12), strict=True):
    call(tier, 'Add point', float(when), float(value))
call([tier, manipulation], 'Replace pitch tier')
adjusted = call(manipulation, 'Get resynthesis (overlap-add)')
peak = float(np.max(np.abs(adjusted.values)))
if not np.isfinite(peak) or peak <= 0:
    raise ValueError('Praat did not produce valid speech samples.')
if peak > .97:
    adjusted.values[:] *= .97 / peak
adjusted.save(str(export), 'WAV')
'''


def render_dialogue_contour(source, installation, destination, semitones, *, ffmpeg,
                            expected_sha256=None, cancelled=lambda: False):
    """Keep the source and create one independent take with unchanged line timing."""
    from ..progress import report_progress

    _stopped(cancelled)
    if not isinstance(semitones, (list, tuple)) or len(semitones) != 3:
        raise ValueError('Enter pitch adjustments for the beginning, middle and end.')
    values = tuple(number(value, -6, 6, 'Line pitch adjustment') for value in semitones)
    if not any(values):
        raise ValueError('Enter at least one nonzero pitch adjustment.')
    audio, seconds, checksum, _, _ = _comparison_inputs(source, None, cancelled)
    if expected_sha256 is not None and checksum != expected_sha256:
        raise ValueError('The selected take no longer matches its retained audio bytes.')
    if seconds > 30:
        raise ValueError('Choose a dialogue take up to 30 seconds long.')
    destination = _new_output(destination)
    if destination.suffix.casefold() != '.wav':
        raise ValueError('Choose a new WAV file for the shaped dialogue take.')
    assets = _workshop_assets(installation, ffmpeg)
    tool_identity = _workshop_fingerprint(assets, _CONTOUR_SOURCES, cancelled)
    with TemporaryDirectory(prefix='.voice-contour-', dir=destination.parent) as folder:
        root = Path(folder)
        request = root / 'dialogue-input.json'
        output = root / 'dialogue.wav'
        staged = root / 'source.wav'
        _stopped(cancelled)
        _, staged_sha = _copy_input(audio, staged, maximum=128 * 1024**2, cancelled=cancelled)
        if staged_sha != checksum:
            raise ValueError('The selected take changed before private contour staging.')
        payload = jobs._json_bytes([{'audio_path': str(staged), 'semitones': values}])
        request.write_bytes(payload)
        report_progress(phase='Adjusting the voiced pitch contour with Praat')
        _stopped(cancelled)
        # Protect the exact staged audio and requested contour while the
        # optional child reads them. Re-admit after acquiring the readers.
        with jobs.verified_reader(staged), jobs.verified_reader(request) as request_reader:
            if _comparison_inputs(staged, None, cancelled)[1:3] != (seconds, checksum):
                raise ValueError('The staged dialogue take differs from the verified source.')
            if request_reader.read(len(payload) + 1) != payload:
                raise ValueError('The staged dialogue contour request changed before use.')
            _stopped(cancelled)
            _run_workshop(_CONTOUR_WORKER, assets, request, output, cancelled=cancelled, timeout=160)
            if _comparison_inputs(staged, None, cancelled)[1:3] != (seconds, checksum):
                raise ValueError('The shaped WAV or its source differs from the verified line timing and identity.')
        # A successful worker exit and valid WAV geometry do not prove that
        # the staged take has a signal or is unchanged during final review.
        with jobs.verified_reader(output):
            info = wav_info(output)
            if (info.rate != 24000 or info.channels != 1 or abs(info.frames - round(seconds * info.rate)) > 1
                    or _comparison_inputs(audio, None, cancelled)[1:3] != (seconds, checksum)
                    or _workshop_fingerprint(assets, _CONTOUR_SOURCES, cancelled) != tool_identity):
                raise ValueError('The shaped WAV or its source differs from the verified line timing and identity.')
            try:
                peak = measure_peak(output, cancelled=cancelled)['peak']
            except jobs.RenderCancelled as exc:
                raise InterruptedError('Speech operation cancelled.') from exc
            if peak == 0:
                raise ValueError('The shaped WAV is silent.')
            _stopped(cancelled)
        _publish_workshop_output(output, destination, cancelled)
    return info
