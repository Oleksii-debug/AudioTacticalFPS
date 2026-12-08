"""Independent PCM routing oracle for the authored RES-03 episode fixture."""
from pathlib import Path
import wave


def require_stem_support(path, rate, frames, intervals):
    """Every expected interval must contain signal; every gap must be silent."""
    with wave.open(str(path), 'rb') as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes()) != (rate, 2, 2, frames):
            raise AssertionError('Stem PCM geometry differs from master')

        def scan(count):
            nonzero = False
            while count:
                n = min(count, 65536)
                data = audio.readframes(n)
                if len(data) != 4 * n:
                    raise AssertionError('Truncated stem PCM')
                nonzero = any(data) or nonzero
                count -= n
            return nonzero

        return require_support(frames, intervals, scan)


def require_support(frames, intervals, scan):
    intervals = sorted(intervals)
    if not intervals:
        raise AssertionError('No expected signal intervals')
    position = 0
    for start, end in intervals:
        if not (position <= start < end <= frames):
            raise AssertionError('Invalid or overlapping stem intervals')
        if scan(start - position):
            raise AssertionError('Signal outside assigned stem intervals')
        if not scan(end - start):
            raise AssertionError('Silent assigned stem interval')
        position = end
    if scan(frames - position):
        raise AssertionError('Signal outside assigned stem intervals')
    return len(intervals)


def require_pcm_support(pcm, frames, intervals):
    """Apply the same routing oracle to already verified stereo s16 PCM."""
    if len(pcm) != frames * 4:
        raise AssertionError('Truncated stem PCM')
    position = 0

    def scan(count):
        nonlocal position
        end = position + count * 4
        nonzero = pcm.count(0, position, end) != end - position
        position = end
        return nonzero

    return require_support(frames, intervals, scan)



def require_episode_stems(folder, receipt, timeline, rate, frames):
    """Fixture-specific: dialogue roles, first-chapter dry music, one SFX clip."""
    folder = Path(folder)
    expected = {}
    for line in timeline['lines']:
        expected.setdefault(line['role'] + ' (pre-master)', []).append(
            (line['start_frame'], line['end_frame']))
    first = timeline['chapters'][0]
    clips = timeline['scenes'][0]['clips']
    if len(expected) != 2 or len(clips) != 1 or any(s['clips'] for s in timeline['scenes'][1:]):
        raise AssertionError('Unexpected authored fixture routing inventory')
    clip = clips[0]
    expected['Music (dry) (pre-master)'] = [(first['start_frame'], first['end_frame'])]
    start = first['start_frame'] + clip['start_frame']
    expected['Clip track: ' + clip['track'] + ' (pre-master)'] = [(start, start + clip['frames'])]
    labels = receipt['stem_labels']
    names = receipt['stem_names']
    if (len(labels) != len(expected) or set(labels.values()) != set(expected)
            or len(names) != len(labels) or set(names) != set(labels)
            or any(Path(name).name != name or '/' in name or '\\' in name for name in names)):
        raise AssertionError('Unexpected stem inventory or labels')
    return {label: require_stem_support(folder / name, rate, frames, expected[label])
            for name, label in labels.items()}
