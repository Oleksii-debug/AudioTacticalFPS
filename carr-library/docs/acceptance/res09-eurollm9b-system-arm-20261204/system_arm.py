#!/usr/bin/env python3
"""One-variable EuroLLM-9B system-instruction experiment, not a product adapter."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import types

CANDIDATE_COMMIT = '9e7fe30a1d5c647cc33afd8949d79e6fbc1335ce'
CANDIDATE_BLOB = '74ccc2bba23e8fc603079293baa7c0d9317d6fcd'
PREFIX = '<|im_start|>system\n'
EMPTY = PREFIX + '<|im_end|>\n'
INSTRUCTION = (
    'You are a professional translator. Translate only the source text into the '
    'requested target language. Preserve meaning, negation, quantities, names, '
    'identifiers, terminology, punctuation and paragraph breaks. Resolve ambiguous '
    'words using context. Do not add, omit or explain facts.'
)


def change_request(request):
    prompt = request['prompt']
    if not prompt.startswith(EMPTY):
        raise ValueError('Expected the exact empty baseline system turn')
    changed = PREFIX + INSTRUCTION + '\n' + prompt[len(PREFIX):]
    if len(changed.encode('utf-8')) + 64 > 2048:
        raise ValueError('Instruction exceeds existing input allowance')
    return dict(request, prompt=changed)


def load_candidate(path):
    data = Path(path).read_bytes()
    blob = hashlib.sha1(f'blob {len(data)}\0'.encode('ascii') + data).hexdigest()
    if blob != CANDIDATE_BLOB:
        raise ValueError('Pinned 9B candidate has changed')
    module = types.ModuleType('res09_pinned_9b')
    module.__file__ = str(path)
    exec(compile(data, str(path), 'exec'), module.__dict__)
    return module


def configure(donor):
    original = donor.wire

    def instructed_wire(source, direction):
        return change_request(original(source, direction))

    donor.wire = instructed_wire
    return original


def check_contract(donor, rows, original):
    if len(rows) != 64:
        raise ValueError('Expected the complete frozen corpus')
    seen = set()
    for row in rows:
        key = (row['direction'], row['id'])
        if key in seen:
            raise ValueError('Duplicate case')
        seen.add(key)
        base = original(row['source'], row['direction'])
        new = donor.wire(row['source'], row['direction'])
        recovered = dict(new, prompt=PREFIX + new['prompt'][len(PREFIX + INSTRUCTION + '\n'):])
        if recovered != base or new['prompt'] == base['prompt']:
            raise ValueError('More than the system instruction changed')
        receipt = dict(index=0, content='Synthetic output', model=base['model'],
                       prompt=donor.expected_echo(new['prompt']), stop=True,
                       stop_type='eos', stopping_word='', truncated=False,
                       tokens_evaluated=40, tokens_predicted=5,
                       generation_settings=dict(max_tokens=512, temperature=0, seed=42,
                           top_k=1, top_p=1, min_p=0, repeat_penalty=1,
                           ignore_eos=False, stream=False, stop=[]))
        if donor.accept(json.dumps(receipt).encode(), new) != 'Synthetic output':
            raise ValueError('Synthetic acceptance changed')
        for wrong in (donor.expected_echo(base['prompt']), receipt['prompt'] + ' '):
            invalid = dict(receipt, prompt=wrong)
            try:
                donor.accept(json.dumps(invalid).encode(), new)
            except ValueError:
                pass
            else:
                raise ValueError('Wrong instruction echo was accepted')
    if seen != {(d, f'Q{i:03}') for d in ('en-uk', 'uk-en') for i in range(1, 33)}:
        raise ValueError('Unexpected corpus case inventory')
    return len(seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--donor', type=Path, required=True)
    parser.add_argument('--verify-only', action='store_true')
    parser.add_argument('--corpus', type=Path, required=True)
    args, remaining = parser.parse_known_args()
    candidate = load_candidate(args.candidate)
    donor = candidate.load_donor(args.donor)
    rows = donor.read_corpus(args.corpus.read_bytes())
    original = configure(donor)
    count = check_contract(donor, rows, original)
    print('SYSTEM_ARM_CONTRACT_PASS', count, 'cases; 128 negative echo checks', flush=True)
    if args.verify_only:
        if remaining:
            parser.error('Unexpected arguments in verify-only mode')
        return
    previous = sys.argv
    try:
        sys.argv = [previous[0], '--corpus', str(args.corpus), *remaining]
        donor.main()
    finally:
        sys.argv = previous


if __name__ == '__main__':
    main()
