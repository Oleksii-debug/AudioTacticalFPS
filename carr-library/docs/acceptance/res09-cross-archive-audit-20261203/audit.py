import collections, hashlib, json, pathlib, sys, zipfile


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha(value):
    return hashlib.sha256(value.encode('utf-8') if isinstance(value, str) else value).hexdigest()


def load(z, name):
    return json.loads(z.read(name))


def archive(path, digest):
    require(sha(pathlib.Path(path).read_bytes()) == digest, 'archive digest')
    z = zipfile.ZipFile(path)
    names = z.namelist()
    require(len(names) == len(set(names)), 'duplicate member')
    require(z.testzip() is None, 'CRC')
    return z


def verify_entry(z, name, receipt):
    data = z.read(name)
    require(len(data) == receipt['bytes'] and sha(data) == receipt['sha256'], name)


def pair_key(row):
    return row['direction'], row['id']


def verify_pair(row):
    for key in ('source', 'derivative'):
        require(sha(row[key]) == row[key + '_sha256'], (pair_key(row), key))


def hplt(path):
    with archive(path, '2826a0e7cb581d6c6208f043644512d7d7d715bbb0bb1ef1e24aba707d17cc9b') as z:
        base = 'actual-runtime/'
        root = base + 'original/'
        control = load(z, base + 'runtime-control.json')
        require(control['identity_before'] == control['identity_after'], 'source identity')
        for entry in control['retained_originals']:
            verify_entry(z, root + entry['path'], entry)
        verify_entry(z, base + 'original-pairs.log', control['original_pairs'])
        manifest = load(z, base + 'original-pair-hashes.json')
        require(manifest == control['pair_hashes'], 'pair manifest')
        lines = z.read(base + 'original-pairs.log').splitlines(keepends=True)
        require(len(lines) == len(manifest) == 80, '80 pairs')
        pairs = {}
        for line, entry in zip(lines, manifest):
            kind, body = line.rstrip(b'\n').split(b' ', 1)
            row = json.loads(body)
            require(kind.decode() == entry['kind'] and pair_key(row) == pair_key(entry), 'pair identity')
            require(sha(line.rstrip(b'\n')) == entry['original_line_sha256'] and sha(body) == entry['original_json_sha256'], ('line', pair_key(row)))
            verify_pair(row)
            require(all(row[k] == entry[k] for k in ('source_sha256', 'derivative_sha256')), 'manifest hashes')
            require(pair_key(row) not in pairs, 'duplicate pair')
            pairs[pair_key(row)] = row
        require(collections.Counter(d for d, _ in pairs) == {'en-uk': 40, 'uk-en': 40}, 'direction counts')
        exports = chunks = posts = 0
        operations = collections.Counter()
        for name in z.namelist():
            if not name.endswith('/application-receipts.json'):
                continue
            folder = name.rsplit('/', 1)[0] + '/export/'
            receipt = load(z, name)
            provenance = load(z, folder + 'translation-provenance.json')
            structure = load(z, folder + 'structured-translation.json')
            sections = [s for d in structure['documents'] for s in d['sections']]
            for filename, digest in provenance['files'].items():
                require(sha(z.read(folder + filename)) == digest, (folder, filename))
            for field, key, file in [('text', 'source', 'original.txt'), ('translated', 'derivative', 'translated.txt')]:
                reconstructed = ''.join(s[field] for s in sections).encode()
                require(reconstructed == z.read(folder + file), (folder, field))
                require(sha(reconstructed) == receipt[key + '_sha256'], (folder, key))
            require(structure['source_is_immutable'] and provenance['source_is_immutable'], 'immutable source')
            require(not structure['quotation_authority'] and not provenance['quotation_authority'], 'quotation authority')
            require(provenance['source_sha256'] == receipt['source_sha256'], 'source lineage')
            require(provenance['endpoint'].startswith('http://127.0.0.1:'), 'numeric loopback')
            require(len(provenance['chunks']) == len(sections), 'chunk count')
            for index, (chunk, section) in enumerate(zip(provenance['chunks'], sections)):
                require(chunk['index'] == index and sha(section['text']) == chunk['source_sha256'] and sha(section['translated']) == chunk['translation_sha256'], ('chunk', folder, index))
            require(receipt['actual_posts'] == len(receipt['calls']) and set(receipt['calls']) == {'POST'}, 'post count')
            direction = provenance['source_language'] + '-' + provenance['target_language']
            for chunk in provenance['chunks']:
                if chunk['operation_id'] is not None:
                    operations[(direction, chunk['source_sha256'], chunk['translation_sha256'])] += 1
            posts += receipt['actual_posts']
            chunks += len(sections)
            exports += 1
        require(exports == 18, 'export groups')
        trace = [json.loads(x) for x in z.read(root + 'inference-trace.jsonl').splitlines()]
        require(len(trace) == posts, 'trace/post counts')
        require(collections.Counter((r['direction'], r['source_sha256'], r['output_sha256']) for r in trace) == operations, 'trace/operation identity')
        return {'members': len(z.namelist()), 'retained': len(control['retained_originals']), 'pairs': len(pairs), 'exports': exports, 'chunks': chunks, 'posts': posts}, pairs


def qwen(path):
    with archive(path, '862c534c28ea47f6bb0b962b52bef20f4f581d7fb3bce0aff2cd5e723a8e03ae') as z:
        inventory = load(z, 'evidence-inventory.json')['files']
        require(set(inventory) == set(z.namelist()) - {'evidence-inventory.json'}, 'inventory coverage')
        for name, receipt in inventory.items():
            verify_entry(z, name, receipt)
        exp = load(z, 'actual/experiment.json')
        require({a['name']: a['sha256'] for a in exp['assets']} == exp['asset_sha256_after'], 'asset identity')
        rows = {}
        calls = 0
        for row in exp['rows']:
            verify_pair(row)
            key = row['arm'], *pair_key(row)
            require(key not in rows, 'duplicate variant')
            folder = 'actual/' + '/'.join(key) + '/'
            require(load(z, folder + 'pair.json') == row, 'row equality')
            require(row['response_contract'] == 'ACCEPTED' and not row['refusals'], 'contract')
            for call in row['calls']:
                prefix = folder + str(call['part_index'])
                for kind in ('request', 'response'):
                    require(sha(z.read(prefix + '.' + kind + '.json')) == call[kind + '_sha256'], (prefix, kind))
                request = load(z, prefix + '.request.json')
                response = load(z, prefix + '.response.json')
                require(response['prompt'] == request['prompt'] and not response['truncated'] and response['stop'], 'response binding')
                payload = json.loads(response['content'])
                require(set(payload) == {'translation'} and isinstance(payload['translation'], str) and payload['translation'].strip(), 'translation field')
                calls += 1
            rows[key] = row
        counts = collections.Counter(k[0] for k in rows)
        require(len(counts) == 3 and set(counts.values()) == {26} and calls == 87, 'variant counts')
        return {'members': len(z.namelist()), 'inventory': len(inventory), 'pairs': len(rows), 'calls': calls, 'arms': dict(counts)}, rows


def main(hplt_path, qwen_path):
    h, hp = hplt(hplt_path)
    q, qp = qwen(qwen_path)
    for (_, direction, ident), row in qp.items():
        require(hp[(direction, ident)]['source'] == row['source'], 'cross-engine source')
    return {'hplt': h, 'qwen': q, 'cross_engine_source_matches': len(qp), 'quality': 'NOT_CERTIFIED', 'new_inference': 'NOT_RUN'}


if __name__ == '__main__':
    print(json.dumps(main(*sys.argv[1:]), ensure_ascii=False, indent=2))
