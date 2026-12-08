"""Retain diagnostic trainer state from the existing RES-10 contextual pilot.

This is not a model qualification or a production registration operation.
The archive is self-contained for a later prefix-based restore; the original
absolute training list remains evidence and a relative list is emitted separately.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED
import os
import tempfile

LICENSE_BLOBS = {
    "tessdata-best-LICENSE": "d9a10c0d8e868ebf8da0b3dc95bb0be634c34bfe",
    "langdata-LICENSE": "d645695673349e3947e8e5ae42332d0ac3164cd7",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def regular(root, name):
    path = root / name
    require(path.is_file() and path.resolve() == path and path.stat().st_size > 0,
            f'missing, empty or redirected training input: {name}')
    return path


def retain(root, baseline, destination, source, provenance):
    root = root.resolve(strict=True)
    baseline = baseline.resolve(strict=True)
    provenance = provenance.resolve(strict=True)
    require(re.fullmatch(r'[0-9a-f]{40}', source) is not None, 'invalid source SHA')
    require(regular(provenance, 'source.txt').read_text(encoding='utf-8').strip() == source, 'provenance source mismatch')
    for name, expected in LICENSE_BLOBS.items():
        raw = regular(provenance, name).read_bytes()
        require(hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest() == expected, f'license blob mismatch: {name}')
    report_path = regular(root, 'report.json')
    report = json.loads(report_path.read_text(encoding='utf-8'))
    lang = report['lang']
    require(lang in ('ukr', 'slk') and report['training'] == 'PASS', 'training not completed')
    require(type(report['reported_training_iteration']) is int and report['reported_training_iteration'] > 0,
            'invalid training counter')
    require(type(report['reported_learning_iteration']) is int and report['reported_learning_iteration'] >= 0,
            'invalid learning counter')
    require(baseline.name == lang + '.traineddata' and digest(baseline) == report['base_sha256'],
            'baseline identity mismatch')
    model = lang + '_res10'
    checkpoint = regular(root, 'adapt_checkpoint')
    candidate = regular(root, f'candidate/{model}.traineddata')
    require(digest(checkpoint) == report['checkpoint_sha256'], 'checkpoint identity mismatch')
    require(digest(candidate) == report['candidate_sha256'], 'candidate identity mismatch')
    samples = report['sample_sha256']
    require(isinstance(samples, dict) and samples and all(re.fullmatch(r'train-\d+-\d+-\d{4,}\.lstmf', n) for n in samples),
            'invalid sample inventory')
    trainlist = regular(root, 'train.list')
    paths = trainlist.read_text(encoding='utf-8').splitlines()
    require(len(paths) == len(samples) and len(paths) == len(set(paths)), 'training list count or duplicate mismatch')
    names = [Path(p).name for p in paths]
    require(set(names) == set(samples) and all(Path(p) == root / n for p, n in zip(paths, names)),
            'training list path mismatch')
    require(set(samples) == {p.name for p in root.glob('*.lstmf')}, 'extra or missing sample')
    for name in names:
        require(digest(regular(root, name)) == samples[name], f'sample identity mismatch: {name}')
    receipt_path = regular(root, 'sample-receipts.json')
    receipts = json.loads(receipt_path.read_text(encoding='utf-8'))
    require(len(receipts) == len(samples) and {r['sample']: r['sha256'] for r in receipts} == samples,
            'sample receipt mismatch')
    require([r['sample'] for r in receipts] == names, 'training list order differs from sample receipts')
    files = {'baseline/' + baseline.name: baseline,
             'training/report.json': report_path,
             'training/adapt_checkpoint': checkpoint,
             'training/candidate/' + model + '.traineddata': candidate,
             'training/starter/' + model + '.traineddata': regular(root, f'starter/{model}/{model}.traineddata'),
             'training/base.lstm': regular(root, 'base.lstm'),
             'training/training.log': regular(root, 'training.log'),
             'training/original-train.list': trainlist,
             'training/sample-receipts.json': receipt_path}
    files.update({f'training/samples/{n}': regular(root, n) for n in names})
    files.update({f'provenance/{n}': regular(provenance, n) for n in (*LICENSE_BLOBS, 'source.txt', 'upstream-blobs.txt', 'upstream-sha256.txt', 'context-source.txt', 'donor-source.txt', 'coverage-source.txt', 'engine.txt')})
    notice = ('QUARANTINED DIAGNOSTIC TRAINER STATE; not qualified for production or release.\n'
              'Derived from pinned Tesseract Best with synthetic contextual text.\n'
              'See provenance for upstream licenses and identities.\n').encode('utf-8')
    relative = ('\n'.join('samples/' + n for n in names) + '\n').encode('utf-8')
    manifest = {'status': 'QUARANTINED_NOT_QUALIFIED', 'source': source, 'lang': lang,
                'training_iteration': report['reported_training_iteration'],
                'learning_iteration': report['reported_learning_iteration'],
                'sample_count': len(names), 'files': {n: digest(p) for n, p in files.items()}}
    manifest['files']['training/train.list'] = hashlib.sha256(relative).hexdigest()
    manifest['files']['NOTICE.txt'] = hashlib.sha256(notice).hexdigest()
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(prefix='.res10-retain-', dir=destination.parent) as temp:
        staged = Path(temp) / 'retained.zip'
        with ZipFile(staged, 'x', compression=ZIP_DEFLATED, compresslevel=3) as archive:
            for name, path in files.items():
                archive.write(path, name)
            archive.writestr('training/train.list', relative)
            archive.writestr('NOTICE.txt', notice)
            archive.writestr('manifest.json', json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        with ZipFile(staged) as archive:
            require(archive.testzip() is None and set(archive.namelist()) == set(manifest['files']) | {'manifest.json'},
                    'archive inventory failure')
            for name, expected in manifest['files'].items():
                with archive.open(name) as stream:
                    require(hashlib.file_digest(stream, 'sha256').hexdigest() == expected, f'archive digest mismatch: {name}')
        os.link(staged, destination)  # Atomic no-overwrite publication on the same filesystem.
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--source', required=True)
    parser.add_argument('--provenance', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(retain(args.root, args.baseline, args.destination, args.source, args.provenance), indent=2))


if __name__ == '__main__':
    main()
