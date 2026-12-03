"""Pinned public OPUS inputs for the existing RES-09 real-runtime probe.

This is acquisition/conversion for an isolated diagnostic job, not a model
publisher, product installer, or linguistic acceptance result.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import urllib.request

PAIRS = {
    'en-uk': {
        'repository': 'Helsinki-NLP/opus-mt-tc-big-en-zle',
        'revision': '708be1d372fe4c358a352f404e6dc9ca0126ba48',
        'weights_size': 478977130,
        'weights_sha256': 'e68caa9a233c177a3489257b69c18cece6da97767ab2581918ce3fc3c3899416',
        'source_spm': '3612abfe04bf08344ba91115f0e15e228a7a15a621ea856bfd548097dbaeb43c',
        'target_spm': '22940e744b3a9fd166a04880938fb61f7dfa8ba4b5d2d3f6371a6c4ba8f3b019',
    },
    'uk-en': {
        'repository': 'Helsinki-NLP/opus-mt-tc-big-zle-en',
        'revision': '09a40f722d6d8b76aaad6fe51a06c914622a13d1',
        'weights_size': 477829130,
        'weights_sha256': '78608083ed48db06dd4b0afdb58b1ac7e2a3648b295fac58449c131c7bf0cc2c',
        'source_spm': 'a982dbb9362861151e36b0db1595b324cd1ce09acf46ce1f4d6d624e11c5807f',
        'target_spm': 'e69faed7f1e60eec38c64cceba35cc4fb05ec6478082f4c8a14b141fd6596e9e',
    },
}
FILES = ('config.json', 'generation_config.json', 'source.spm', 'target.spm',
         'tokenizer_config.json', 'special_tokens_map.json', 'vocab.json',
         'README.md', 'model.safetensors')


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def manifest(root):
    return {str(path.relative_to(root)).replace(os.sep, '/'): {
                'size': path.stat().st_size, 'sha256': sha256(path)}
            for path in sorted(root.rglob('*')) if path.is_file()}


def write(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')


def download(url, destination, maximum):
    size, started = 0, time.monotonic()
    with urllib.request.urlopen(url, timeout=60) as response, destination.open('xb') as output:
        if response.status != 200 or not response.geturl().startswith('https://'):
            raise ValueError('unexpected model download response')
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > maximum or time.monotonic() - started > 900:
                raise ValueError('download exceeds the byte or elapsed-time allowance')
            output.write(chunk)
        output.flush()
        os.fsync(output.fileno())


def acquire(stage, evidence):
    for direction, pins in PAIRS.items():
        repository, revision = pins['repository'], pins['revision']
        root = stage / direction / 'source'
        root.mkdir(parents=True, exist_ok=False)
        metadata_file = evidence / (direction + '-upstream-metadata.json')
        download('https://huggingface.co/api/models/' + repository + '/revision/' +
                 revision + '?blobs=true', metadata_file, 2 * 1024 * 1024)
        metadata = json.loads(metadata_file.read_text(encoding='utf-8'), object_pairs_hook=unique)
        if metadata['sha'] != revision or metadata['id'] != repository:
            raise ValueError('pinned upstream model identity mismatch')
        if metadata.get('cardData', {}).get('license') != 'cc-by-4.0':
            raise ValueError('unexpected declared model license')
        entries = {entry['rfilename']: entry for entry in metadata['siblings']}
        receipts = []
        for filename in FILES:
            entry = entries[filename]
            maximum = pins['weights_size'] if filename == 'model.safetensors' else 5 * 1024 * 1024
            if type(entry['size']) is not int or not 0 < entry['size'] <= maximum:
                raise ValueError('model file metadata exceeds its allowance')
            if filename == 'model.safetensors' and (
                    entry['size'] != pins['weights_size'] or
                    entry.get('lfs', {}).get('sha256') != pins['weights_sha256']):
                raise ValueError('model weight metadata differs from the reviewed pin')
            destination = root / filename
            url = 'https://huggingface.co/' + repository + '/resolve/' + revision + '/' + filename
            download(url, destination, entry['size'])
            actual_size, actual_hash = destination.stat().st_size, sha256(destination)
            if actual_size != entry['size']:
                raise ValueError('model file size mismatch')
            if 'lfs' in entry:
                if actual_hash != entry['lfs']['sha256']:
                    raise ValueError('upstream model LFS hash mismatch')
            else:
                raw = destination.read_bytes()
                blob = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
                if blob != entry['blobId']:
                    raise ValueError('upstream model Git blob mismatch')
            expected = {'source.spm': pins['source_spm'], 'target.spm': pins['target_spm'],
                        'model.safetensors': pins['weights_sha256']}.get(filename)
            if expected is not None and expected != actual_hash:
                raise ValueError('reviewed model input SHA-256 mismatch')
            receipts.append(dict(path=filename, size=actual_size, sha256=actual_hash,
                                 source_url=url, upstream_git_blob=entry['blobId']))
            print(json.dumps(dict(direction=direction, file=filename, size=actual_size,
                                  sha256=actual_hash)), flush=True)
        shutil.copyfile(root / 'README.md', evidence / (direction + '-model-notice.md'))
        write(evidence / (direction + '-source-before.json'), manifest(root))
        write(evidence / (direction + '-acquisition.json'),
              dict(repository=repository, revision=revision, declared_license='cc-by-4.0',
                   metadata_sha256=sha256(metadata_file), files=receipts))


def convert(stage, evidence):
    import importlib.metadata
    import torch
    from ctranslate2.converters import TransformersConverter
    required = {'torch': '2.7.1+cpu', 'ctranslate2': '4.9.1',
                'sentencepiece': '0.2.3', 'transformers': '4.57.3', 'safetensors': '0.5.3'}
    actual = {name: importlib.metadata.version(name) for name in required}
    if actual != required:
        raise ValueError('converter versions differ from the reviewed profile')
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    for direction in PAIRS:
        source, target = stage / direction / 'source', stage / direction / 'ct2'
        before = json.loads((evidence / (direction + '-source-before.json')).read_text())
        if manifest(source) != before:
            raise ValueError('source model bytes changed before conversion')
        converter = TransformersConverter(str(source), copy_files=['source.spm', 'target.spm', 'README.md'],
                                          load_as_float16=True, trust_remote_code=False)
        converter.convert(str(target), quantization='int8')
        if manifest(source) != before:
            raise ValueError('source model bytes changed during conversion')
        write(evidence / (direction + '-source-after.json'), manifest(source))
        write(evidence / (direction + '-converted-before.json'), manifest(target))
        write(evidence / (direction + '-conversion.json'),
              dict(source_revision=PAIRS[direction]['revision'], packages=actual,
                   quantization='int8', trust_remote_code=False, source_unchanged=True))
        print(json.dumps(dict(direction=direction, converted=True)), flush=True)
        del converter
        gc.collect()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('acquire', 'convert', 'verify'))
    parser.add_argument('--stage', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args(argv)
    if args.operation == 'acquire':
        acquire(args.stage, args.evidence)
    elif args.operation == 'convert':
        convert(args.stage, args.evidence)
    else:
        for direction in PAIRS:
            root = args.stage / direction / 'ct2'
            before = json.loads((args.evidence / (direction + '-converted-before.json')).read_text())
            after = manifest(root)
            write(args.evidence / (direction + '-converted-after.json'), after)
            if before != after:
                raise ValueError('converted model changed during inference')


if __name__ == '__main__':
    main()
