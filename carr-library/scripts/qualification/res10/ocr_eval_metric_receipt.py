"""Compare native lstmeval diagnostics with exact Unicode OCR metrics.

This never issues a production quality verdict or modifies a model.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re

from language_order_probe import compare, normalize

ROW = re.compile(r'^Truth:(.*)\nOCR  :(.*)\nLine BCER=([0-9]+(?:\.[0-9]+)?), BWER=([0-9]+(?:\.[0-9]+)?)$', re.M)
TOTAL = re.compile(r'^BCER eval=([0-9]+(?:\.[0-9]+)?), BWER eval=([0-9]+(?:\.[0-9]+)?)$', re.M)


def parse_log(text, expected):
    if not isinstance(expected, list) or not expected or any(
            not isinstance(s, str) or not normalize(s) or '\n' in s or '\r' in s for s in expected):
        raise ValueError('expected nonempty independent reference lines')
    text = text.replace("\r\n", "\n")
    if "\r" in text:
        raise ValueError("unexpected carriage return in native log")
    rows = ROW.findall(text)
    totals = list(TOTAL.finditer(text))
    if (len(rows) != len(expected) or Counter(r[0] for r in rows) != Counter(expected)
            or any(len(re.findall('^' + marker, text, re.M)) != len(rows)
                   for marker in ('Truth:', 'OCR  :', 'Line BCER='))):
        raise ValueError('missing, malformed or unexpected native observations')
    if (len(totals) != 1 or len(re.findall(r'^BCER eval=', text, re.M)) != 1
            or text[totals[0].end():].strip()):
        raise ValueError('missing, ambiguous or nonfinal native metrics')
    if not all(math.isfinite(float(v)) for r in rows for v in r[2:]) or not all(
            math.isfinite(float(v)) for v in totals[0].groups()):
        raise ValueError("nonfinite native metrics")
    metrics = [compare(r[0], r[1]) for r in rows]
    characters = sum(m['characters'] for m in metrics)
    edits = sum(m['edits'] for m in metrics)
    return rows, {'lines': len(rows), 'characters': characters, 'edits': edits,
                  'exact_cer_percent': 100 * edits / characters,
                  'exact_lines': sum(m['edits'] == 0 for m in metrics),
                  'native_bcer_percent': float(totals[0].group(1)),
                  'native_bwer_percent': float(totals[0].group(2))}


def paired(control, candidate, expected):
    a, sa = parse_log(control, expected)
    b, sb = parse_log(candidate, expected)
    if [r[0] for r in a] != [r[0] for r in b]:
        raise ValueError('native evaluation reference order differs')
    return {'scope': 'DIAGNOSTIC_ONLY_NOT_QUALIFIED', 'control': sa, 'candidate': sb,
            'different_raw_outputs': sum(x[1] != y[1] for x, y in zip(a, b)),
            'equal_native_line_bcer': sum(float(x[2]) == float(y[2]) for x, y in zip(a, b))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('control', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('references', type=Path, help='JSON array of expected raw lines, including repetitions')
    args = parser.parse_args()
    raw = [p.read_bytes() for p in (args.control, args.candidate, args.references)]
    result = paired(raw[0].decode('utf-8'), raw[1].decode('utf-8'), json.loads(raw[2]))
    result['input_sha256'] = dict(zip(('control', 'candidate', 'references'),
                                     (hashlib.sha256(data).hexdigest() for data in raw)))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
