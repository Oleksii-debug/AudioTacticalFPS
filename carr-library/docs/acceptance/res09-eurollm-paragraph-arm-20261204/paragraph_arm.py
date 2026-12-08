"""Diagnostic-only paragraph isolation arm using the exact EuroLLM donor."""
import argparse
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

import probe

READ_CORPUS = probe.read_corpus
KEYS = {(d, i) for d in ('en-uk', 'uk-en') for i in ('Q031', 'Q032')}
SEPARATOR = re.compile(r'(\r?\n[ \t]*\r?\n(?:[ \t]*\r?\n)*)')


def plan(raw):
    """Use only the frozen public corpus; never split or translate separators."""
    rows = [r for r in READ_CORPUS(raw) if (r['direction'], r['id']) in KEYS]
    probe.require(len(rows) == 4, 'Paragraph corpus inventory mismatch')
    parts = []
    for row in rows:
        split = SEPARATOR.split(row['source'])
        probe.require(len(split) == 3 and all(p.strip() for p in split[::2]),
                      'Unexpected paragraph boundaries')
        for n, source in enumerate(split[::2], 1):
            parts.append(dict(direction=row['direction'], id=f"{row['id']}-P{n}",
                              source=source, source_sha256=probe.text_sha(source)))
    return parts


def assemble(raw, output):
    """Replay receipts, retain raw outputs, then rejoin only exact source separators."""
    expected = {(r['direction'], r['id']): r for r in plan(raw)}
    report = probe.decode((output / 'result.json').read_bytes())
    probe.require(report['status'] == 'COMPLETE' and report['rows_completed'] == 8
                  and report['model_revision'] == probe.MODEL_REVISION
                  and report['corpus_sha256'] == probe.CORPUS_SHA
                  and report['model_after_sha256'] == probe.MODEL[2]
                  and report['runtime_inventory'] == report['runtime_inventory_after']
                  and report['server_exit'] == 0, 'Incomplete or changed run')
    # A matched pair of empty inventories is not evidence of runtime identity.
    # Keep diagnostic, human, product and distribution acceptance independent.
    assets = report.get('assets')
    inventory = report.get('runtime_inventory')
    probe.require(report.get('schema') == 'res09-eurollm-direct-corpus/1'
                  and type(report.get('rows_completed')) is int
                  and type(report.get('server_exit')) is int
                  and isinstance(inventory, dict) and len(inventory) == 35
                  and all(isinstance(item, dict) and type(item.get('bytes')) is int
                          and item['bytes'] > 0 and isinstance(item.get('sha256'), str)
                          and re.fullmatch(r'[0-9a-f]{64}', item['sha256'])
                          for item in inventory.values())
                  and isinstance(assets, list) and len(assets) == 2
                  and all(isinstance(asset, dict) for asset in assets)
                  and [tuple(a.get(k) for k in ('name', 'bytes', 'sha256', 'source_url'))
                       for a in assets] == [probe.MODEL, probe.RUNTIME]
                  and all(report.get(k) == v for k, v in {
                      'human_review': 'NOT_RUN', 'product_application': 'NOT_RUN',
                      'quality': 'NOT_ACCEPTED', 'os_egress_sandbox': 'NOT_RUN',
                      'distribution': 'NOT_CLEARED'}.items()), 'Invalid run provenance')
    parts = {}
    for row in report['rows']:
        key = row['direction'], row['id']
        probe.require(key in expected and key not in parts, 'Unexpected or duplicate part')
        source = expected[key]['source']
        probe.require(row['source'] == source and row['source_sha256'] == probe.text_sha(source)
                      and row['status'] == 'PASS', 'Part source or status mismatch')
        label = '-'.join(key)
        request = probe.decode((output / (label + '-request.json')).read_bytes())
        probe.require(request == probe.wire(source, key[0]), 'Part request mismatch')
        result = probe.accept((output / (label + '-response.json')).read_bytes(), request)
        probe.require(result == row['derivative'] and probe.text_sha(result) == row['derivative_sha256'],
                      'Part derivative mismatch')
        clean = result.strip()
        probe.require(not SEPARATOR.search(clean), 'Model emitted additional paragraph boundaries')
        parts[key] = clean
    probe.require(set(parts) == set(expected), 'Missing paragraph')
    combined = []
    for row in READ_CORPUS(raw):
        key = row['direction'], row['id']
        if key not in KEYS:
            continue
        separator = SEPARATOR.split(row['source'])[1]
        derivative = separator.join(parts[(key[0], f'{key[1]}-P{n}')] for n in (1, 2))
        combined.append(dict(direction=key[0], id=key[1], source=row['source'],
                             source_sha256=row['source_sha256'], derivative=derivative,
                             derivative_sha256=probe.text_sha(derivative), review='NOT_RUN'))
    return {'schema': 'res09-eurollm-paragraph-arm/1', 'rows': combined,
            'technical_receipts': 8, 'professional_quality': 'NOT_ACCEPTED',
            'human_review': 'NOT_RUN', 'product_inference': 'NOT_RUN'}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'assemble':
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('corpus', type=Path)
        parser.add_argument('output', type=Path)
        parser.add_argument('combined', type=Path)
        args = parser.parse_args(sys.argv[2:])
        result = assemble(args.corpus.read_bytes(), args.output)
        with args.combined.open('x', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        return
    # Scoped diagnostic injection only; all provisioning, transport, validation,
    # process ownership and post-run inventory stay in the reviewed donor.
    with patch.object(probe, 'read_corpus', plan):
        probe.main()


if __name__ == '__main__':
    main()
