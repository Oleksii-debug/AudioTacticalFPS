"""Opt-in wall-time diagnostic for the existing RES-03 synthetic queue, not a release gate."""
import argparse
from contextlib import ExitStack
from functools import wraps
import json
from pathlib import Path
import sys
from time import perf_counter_ns
from unittest.mock import patch

PHASES = ('stop', 'resume', 'text_edit', 'take_select', 'take_replace', 'replay')


class PhaseProfiler:
    def __init__(self, clock=perf_counter_ns):
        self.clock = clock
        self.active = None
        self.rows = []

    def phase(self, fn):
        @wraps(fn)
        def measured(*args, **kwargs):
            if self.active is not None or len(self.rows) >= len(PHASES):
                raise RuntimeError('Unexpected queue render sequence')
            row = {'phase': PHASES[len(self.rows)], 'stages': {}}
            self.rows.append(row)
            self.active = row
            start = self.clock()
            try:
                value = fn(*args, **kwargs)
            except BaseException as exc:
                row['outcome'] = type(exc).__name__
                raise
            else:
                row['outcome'] = 'returned'
                return value
            finally:
                row['wall_ns'] = self.clock() - start
                self.active = None
        return measured

    def stage(self, name, fn):
        @wraps(fn)
        def measured(*args, **kwargs):
            row = self.active
            if row is None:
                return fn(*args, **kwargs)
            entry = row['stages'].setdefault(name, {'calls': 0, 'wall_ns': 0})
            entry['calls'] += 1
            start = self.clock()
            try:
                return fn(*args, **kwargs)
            finally:
                entry['wall_ns'] += self.clock() - start
        return measured


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('ffmpeg', type=Path)
    parser.add_argument('source_sha')
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument('--hour-pcm', action='store_true')
    duration.add_argument('--two-hour-pcm', action='store_true')
    args = parser.parse_args()
    import verify_long_queue as fixture
    from carr_library.audio import production, jobs
    profiler = PhaseProfiler()
    targets = (
        (production, ('_inspect_verified_output', '_export_stems', '_collect_output_records',
                      '_publish_verified_output', 'encode_peak_guard', 'sha256_file')),
        (production.audio, ('concatenate', 'measure_peak', 'measure_loudness', 'run_ffmpeg', 'transcode')),
        (jobs, ('sha256_file',)),
        (jobs.ChunkCache, ('get', 'seal', 'reserve')),
    )
    fixture_args = [str(fixture.__file__), str(args.root), str(args.ffmpeg), args.source_sha]
    if args.two_hour_pcm:
        fixture_args.append('--two-hour-pcm')
    elif args.hour_pcm:
        fixture_args.append('--hour-pcm')
    with ExitStack() as stack:
        stack.enter_context(patch.object(sys, 'argv', fixture_args))
        stack.enter_context(patch.object(fixture, 'render_project', profiler.phase(fixture.render_project)))
        for owner, names in targets:
            for name in names:
                label = owner.__name__ + '.' + name
                stack.enter_context(patch.object(owner, name, profiler.stage(label, getattr(owner, name))))
        fixture.main()
    receipt = json.loads((args.root / 'long-queue-receipt.json').read_text(encoding='utf-8'))
    if (receipt['status'] != 'PASS' or receipt['source_commit_argument'] != args.source_sha
            or receipt['speech'] != 'synthetic PCM only'
            or ((args.hour_pcm or args.two_hour_pcm) and receipt['long_duration'] != 'PASS')
            or [row['outcome'] for row in profiler.rows] != ['RenderCancelled'] + ['returned'] * 5):
        raise RuntimeError('Queue qualification or expected profile phases did not pass')
    report = {'source_sha': args.source_sha, 'status': 'PASS', 'synthetic_pcm_only': True,
              'duration_seconds': receipt.get('final_duration_seconds'),
              'timing': 'inclusive monotonic wall nanoseconds; nested stages overlap; do not sum',
              'phases': profiler.rows}
    with (args.root / 'render-profile.json').open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
