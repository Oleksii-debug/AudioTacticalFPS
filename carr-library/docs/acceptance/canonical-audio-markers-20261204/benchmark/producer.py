"""Synthetic stream for comparing the existing marker pipeline, not test execution."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('--cases', type=int, required=True)
parser.add_argument('--destination', type=Path, required=True)
parser.add_argument('--mode', choices=['stdout', 'python-markers'], required=True)
args = parser.parse_args()
args.destination.mkdir(parents=True, exist_ok=True)
label = 'tests/audio/test_res08_stereo_stream_identity.py::test_explicit_stereo_stream_identity'
for number in range(1, args.cases + 1):
    start = f'CASE_START {number:03d} {label}'
    end = f'CASE_END {number:03d} 0.001s'
    if args.mode == 'python-markers':
        (args.destination / 'audio-source-last-start.txt').write_text(start[:512] + '\n', encoding='utf-8')
    print(start, flush=True)
    print(f'{label}[stereo-синтетичний-{number}] PASSED', flush=True)
    print('', flush=True)
    if args.mode == 'python-markers':
        (args.destination / 'audio-source-last-end.txt').write_text(end[:512] + '\n', encoding='utf-8')
    print(end, flush=True)
