#!/usr/bin/env python3
"""Pin a second EuroLLM candidate without copying or weakening the prior probe."""
import argparse
import hashlib
from pathlib import Path
import sys
import types

DONOR_COMMIT = '55cb28f9ed068ccc04242c56330b5c43e90b2071'
DONOR_BLOB = '9c891d0337ddc7d89db2a8009632c3448eb294cf'
MODEL_ALIAS = 'eurollm-9b-instruct-q4_k_m-diagnostic'
MODEL_REVISION = 'f111d6373575ce0852edc1451ff0a2204dfc27f6'
MODEL_NAME = 'EuroLLM-9B-Instruct-Q4_K_M.gguf'
MODEL = (MODEL_NAME, 5582838496,
         '785a3b2883532381704ef74f866f822f179a931801d1ed1cf12e6deeb838806b',
         'https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF/resolve/'
         + MODEL_REVISION + '/' + MODEL_NAME)


def expected_echo_9b(prompt):
    """Pinned 9B GGUF: BOS only, tokenizer.ggml.add_space_prefix=false."""
    return '<s>' + prompt


def load_donor(path):
    data = Path(path).read_bytes()
    blob = hashlib.sha1(f'blob {len(data)}\0'.encode('ascii') + data).hexdigest()
    if blob != DONOR_BLOB:
        raise ValueError('The reviewed donor probe has changed.')
    module = types.ModuleType('res09_pinned_donor')
    module.__file__ = str(path)
    exec(compile(data, str(path), 'exec'), module.__dict__)
    module.MODEL_ALIAS = MODEL_ALIAS
    module.MODEL_REVISION = MODEL_REVISION
    module.MODEL = MODEL
    module.expected_echo = expected_echo_9b
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--donor', type=Path, required=True)
    args, remaining = parser.parse_known_args()
    module = load_donor(args.donor)
    previous = sys.argv
    try:
        sys.argv = [previous[0], *remaining]
        module.main()
    finally:
        sys.argv = previous


if __name__ == '__main__':
    main()
