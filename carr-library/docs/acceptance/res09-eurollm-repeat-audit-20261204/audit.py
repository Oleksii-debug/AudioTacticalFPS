"""Read-only EuroLLM repeat audit; invoke with the exact #1817 probe on PYTHONPATH."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import zipfile

import probe

FIRST = 'b21d4898f8a61e69eab3d47603717d72b7fa95eacab12b5640c3473048d90bf9'
REPEAT = '614a15a0654941523062487328710e665d435a7b458c57052bd5ba0da985591e'
KEYS = {(d, f'Q{i:03}') for d in ('en-uk', 'uk-en') for i in range(1, 33)}
# AI-reviewed material defects, not reference translations or automated semantic validation.
MATERIAL = {
    'en-uk': {'Q004': 'mechanical spring and break lost', 'Q007': 'only omitted',
              'Q011': 'direction of travel lost', 'Q013': 'rescheduling becomes recurring interval',
              'Q016': 'job cancellation becomes dismissal', 'Q017': 'original and derivative conflated',
              'Q018': 'damping becomes mitigation', 'Q024': 'value becomes price',
              'Q027': 'narrator becomes successor; aloud omitted', 'Q028': 'cranes become birds',
              'Q029': 'bird name corrupted', 'Q031': 'entire second paragraph omitted'},
    'uk-en': {'Q001': 'Olena becomes Oleha', 'Q002': 'lock becomes castle',
              'Q004': 'agent and timing of break inverted', 'Q008': 'obligation becomes prediction',
              'Q012': 'Petro becomes Petrov', 'Q014': 'failed verification becomes not checked'},
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def paragraphs(text):
    return len([p for p in re.split(r'\r?\n[ \t]*\r?\n', text) if p.strip()])


def read_archive(path, repeat):
    expected = REPEAT if repeat else FIRST
    need(hashlib.sha256(path.read_bytes()).hexdigest() == expected, 'archive digest mismatch')
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        wanted = {'actual/result.json', 'actual/server.log', 'run.txt', 'tests.txt'} | {
            f'actual/{d}-{i}-{kind}.json' for d, i in KEYS for kind in ('request', 'response')}
        need(len(names) == len(wanted) and set(names) == wanted and z.testzip() is None, 'archive inventory mismatch')
        report = probe.decode(z.read('actual/result.json'))
        need(report['status'] == ('COMPLETE' if repeat else 'FAIL') and report['rows_completed'] == 64,
             'run status or count mismatch')
        need(report['model_revision'] == probe.MODEL_REVISION and report['corpus_sha256'] == probe.CORPUS_SHA,
             'model or corpus mismatch')
        need([(a['name'], a['bytes'], a['sha256']) for a in report['assets']] == [probe.MODEL[:3], probe.RUNTIME[:3]],
             'asset declarations mismatch')
        need(report['server_exit'] == 0, 'server exit mismatch')
        if repeat:
            need(report['model_after_sha256'] == probe.MODEL[2] and
                 report['runtime_inventory_after'] == report['runtime_inventory'], 'post-run inventory mismatch')
        rows = {}
        for row in report['rows']:
            key = row['direction'], row['id']
            need(key in KEYS and key not in rows, 'invalid pair identity')
            need(probe.text_sha(row['source']) == row['source_sha256'], 'source digest mismatch')
            prefix = 'actual/' + '-'.join(key)
            request = probe.decode(z.read(prefix + '-request.json'))
            need(request == probe.wire(row['source'], key[0]), 'request mismatch')
            derivative = probe.accept(z.read(prefix + '-response.json'), request)
            if repeat:
                need(row['status'] == 'PASS' and row['derivative'] == derivative and
                     row['derivative_sha256'] == probe.text_sha(derivative), 'repeat derivative mismatch')
            else:
                need(row['status'] == 'FAIL', 'historical status rewritten')
            rows[key] = (row['source'], derivative)
        need(set(rows) == KEYS, 'missing pair')
    return rows, report['runtime_inventory']


def compare(first, repeat):
    need(set(first) == set(repeat) == KEYS, 'pair inventory mismatch')
    same, changed, paragraph_loss, material = [], [], [], []
    for key in sorted(KEYS):
        source, old = first[key]
        new_source, new = repeat[key]
        need(source == new_source, 'cross-run source mismatch')
        label = '/'.join(key)
        (same if old == new else changed).append(label)
        if paragraphs(new) < paragraphs(source):
            paragraph_loss.append(label)
        if key[1] in MATERIAL[key[0]]:
            material.append({'pair': label, 'source': source, 'derivative': new,
                             'reason': MATERIAL[key[0]][key[1]], 'review': 'AI_TRIAGE' if old == new else 'REVIEW_REQUIRED'})
    return {'same': same, 'changed': changed, 'paragraph_loss': paragraph_loss, 'material': material,
            'material_by_direction': dict(collections.Counter(x['pair'].split('/')[0] for x in material)),
            'professional_quality': 'FAIL' if any(x['review'] == 'AI_TRIAGE' for x in material) else 'NOT_ACCEPTED',
            'human_review': 'NOT_RUN'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('first', type=Path)
    p.add_argument('repeat', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    first, a = read_archive(args.first, False)
    repeat, b = read_archive(args.repeat, True)
    need(a == b, 'cross-run runtime inventory mismatch')
    result = compare(first, repeat)
    result.update(first_archive=FIRST, repeat_archive=REPEAT, replayed_receipts=128,
                  runtime_files=len(a), remote_post_run_model_hash=probe.MODEL[2],
                  local_model_bytes='NOT_RUN', product_inference='NOT_RUN')
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in result.items() if k not in ('same', 'material')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
