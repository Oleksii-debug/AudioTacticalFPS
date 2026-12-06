"""Score ordinary PCM WAV observations only after independent media verification."""
import argparse
import json
from pathlib import Path

from score_observation import (MAX_ANNOTATION, check, read_bound, score,
                               decode_qualification_json, _input_snapshot)
from verify_pcm_observation import verify_pcm_observation


def score_pcm(media, reference, hypothesis, *, cancelled=lambda: False, speaker_diagnostics=False):
    paths = (media, reference, hypothesis)
    snapshots = []
    for path in paths:
        check(cancelled)
        snapshots.append(_input_snapshot(path))
    # The first parse supplies hints only. The existing scorer subsequently
    # validates the complete strict annotation schema and all metric inputs.
    reference_hash, raw = read_bound(reference, MAX_ANNOTATION, cancelled, retain=True)
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate annotation key.')
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError('Non-finite annotation number.')

    hints = decode_qualification_json(raw, object_pairs_hook=unique,
                                      parse_constant=reject_constant, cancelled=cancelled)
    if type(hints) is not dict:
        raise ValueError('Expected an observation object.')
    hypothesis_hash, _ = read_bound(hypothesis, MAX_ANNOTATION, cancelled)
    verified = verify_pcm_observation(media, hints.get('media_sha256'),
                                      hints.get('duration_ms'), cancelled=cancelled)
    check(cancelled)
    options = dict(cancelled=cancelled)
    if speaker_diagnostics:
        options['speaker_diagnostics'] = True
    report = score(media, reference, hypothesis, **options)
    if (report['reference_sha256'] != reference_hash
            or report['hypothesis_sha256'] != hypothesis_hash
            or report['media_sha256'] != verified['media_sha256']
            or report['duration_ms'] != verified['duration_ms']):
        raise ValueError('Observation changed between media verification and scoring.')
    for path, snapshot in zip(paths, snapshots):
        check(cancelled)
        if _input_snapshot(path) != snapshot:
            raise ValueError('Observation changed between media verification and scoring.')
    check(cancelled)
    return dict(report, pcm_verification=verified)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('media', 'reference', 'hypothesis'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--speaker-diagnostics', action='store_true')
    args = parser.parse_args()
    print(json.dumps(score_pcm(args.media, args.reference, args.hypothesis,
                               speaker_diagnostics=args.speaker_diagnostics),
                     ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
