"""Read bounded original Actions evidence; never execute received payloads."""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import re
import stat
from pathlib import Path, PurePosixPath
import zipfile


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def strict(raw):
    def pairs(rows):
        result = {}
        for key, value in rows:
            require(key not in result, 'Duplicate JSON key')
            result[key] = value
        return result
    def constant(value):
        raise ValueError('Non-finite JSON value: ' + value)
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--bytes', type=int, required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    require(not args.output.exists(), 'Evidence destination must be fresh')
    raw = args.archive.read_bytes()
    require(len(raw) == args.bytes <= 16 * 1024**2 and sha(raw) == args.sha256,
            'Exact artifact byte/hash mismatch')
    files = {}
    with zipfile.ZipFile(args.archive) as zf:
        entries = zf.infolist()
        require(len(entries) <= 480, 'Too many evidence entries')
        total = 0
        aliases = set()
        for info in entries:
            name = info.filename
            require(name and '\\' not in name and not name.startswith('/')
                    and not re.match(r'^[A-Za-z]:', name)
                    and all(p not in ('', '.', '..') for p in name.split('/')),
                    'Non-canonical evidence member')
            require(name.casefold() not in aliases, 'Aliased evidence member')
            aliases.add(name.casefold())
            mode = info.external_attr >> 16
            require(not info.is_dir() and not info.flag_bits & 1
                    and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                    and PurePosixPath(name).suffix in ('.txt', '.json', '.log', '.jsonl', '.ndjson', '.html'),
                    'Non-text or special evidence member')
            require(info.file_size <= 8 * 1024**2, 'Evidence member too large')
            total += info.file_size
            require(total <= 64 * 1024**2, 'Evidence expanded allowance exceeded')
            with zf.open(info) as stream:
                payload = stream.read(info.file_size + 1)
            require(len(payload) == info.file_size, 'Evidence member size mismatch')
            payload.decode('utf-8', errors='strict')
            files[name] = payload
    args.output.mkdir(mode=0o700)
    for name, payload in files.items():
        destination = args.output / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
    retention = strict(files['text-retention.json'])
    require(set(retention['files']) == set(files) - {'text-retention.json'},
            'Complete text-retention inventory mismatch')
    for name, row in retention['files'].items():
        require(row == {'bytes': len(files[name]), 'sha256': sha(files[name])},
                'Text-retention byte/hash mismatch')
    require(retention['bytes'] == total - len(files['text-retention.json']),
            'Complete text-retention byte count mismatch')
    summaries = {'schema': 'resonance.hymt3-observed-artifact-readback/1',
                 'artifact_bytes': len(raw), 'artifact_sha256': sha(raw),
                 'expanded_bytes': total,
                 'files': {n: {'bytes': len(v), 'sha256': sha(v)} for n, v in sorted(files.items())},
                 'retention_original': retention,
                 'application_posts': [], 'native_requests': [], 'pipe_files': {}}
    snapshots = [files[n] for n in ('source-before.json', 'source-after-build.json',
                                   'source-after-prerequisite.json', 'source-after.json')]
    summaries['complete_source_snapshots_equal'] = all(x == snapshots[0] for x in snapshots)
    summaries['qualification'] = strict(files['acceptance.json'])
    index_path = 'qualify/diagnostics/index.json'
    if index_path in files:
        index = strict(files[index_path])
        summaries['observer_index'] = index
        prefix = 'qualify/diagnostics/'
        for name, row in index['files'].items():
            require(Path(name).name == name and row['file'] == name, 'Observer index member mismatch')
            payload = files[prefix + name]
            require(row['bytes'] == len(payload) and row['sha256'] == sha(payload),
                    'Observer original byte/hash mismatch')
        summaries['events'] = [strict(line) for line in files[prefix + 'events.log'].splitlines()]
        for name, payload in files.items():
            short = name.removeprefix(prefix)
            if name.startswith(prefix) and re.fullmatch(r'application-\d{3}\.request\.json', short):
                value = strict(payload)
                summaries['application_posts'].append({'file': name, 'bytes': len(payload),
                    'sha256': sha(payload), 'source': value.get('source'), 'target': value.get('target'),
                    'source_characters': len(value.get('q', '')), 'source_utf8_bytes': len(value.get('q', '').encode('utf-8')),
                    'source_sha256': sha(value.get('q', '').encode('utf-8'))})
            if name.startswith(prefix) and re.fullmatch(r'native-\d{3}\.request\.json', short):
                value = strict(payload)
                row = {'file': name, 'route': value.get('route'), 'bytes': len(payload), 'sha256': sha(payload)}
                body = value.get('body')
                if isinstance(body, dict):
                    prompt = body.get('prompt')
                    if isinstance(prompt, list):
                        row['prompt_token_count'] = len(prompt)
                    row['n_predict'] = body.get('n_predict')
                summaries['native_requests'].append(row)
        for kind in ('stdout', 'stderr'):
            name = prefix + 'native-' + kind + '.json'
            if name not in files:
                continue
            value = strict(files[name])
            for section in ('prefix', 'tail'):
                decoded = base64.b64decode(value[section + '_base64'], validate=True)
                require(len(decoded) == value[section + '_bytes'] and sha(decoded) == value[section + '_sha256'],
                        'Native pipe byte/hash mismatch')
                target = args.output / ('decoded-native-' + kind + '-' + section + '.txt')
                target.write_text(decoded.decode('utf-8', errors='replace'), encoding='utf-8')
            summaries['pipe_files'][kind] = {k: v for k, v in value.items() if not k.endswith('_base64')}
    (args.output.parent / 'observation-readback.json').write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: summaries[k] for k in ('artifact_bytes', 'artifact_sha256', 'expanded_bytes', 'application_posts', 'native_requests', 'pipe_files')}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
