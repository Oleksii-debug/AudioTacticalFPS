"""Reproduce public OPUS data and bind it to the frozen independent review.

Uses the original acquisition/conversion tool and existing setup input verifier.
No linguistic verdict is generated here, and no private Windows runtime is
included in the model-data output.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil

HERE = Path(__file__).resolve().parent


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


setup = _module('res09_delivery_setup_inputs', HERE.parent / 'packaging/setup_local_translation.py')
original = _module('res09_frozen_conversion_inputs', HERE / 'res09_opus_inputs.py')



def inspect_reference(reference):
    """Expose original evidence bytes for review; never authorize model delivery."""
    reference = setup.local_path(reference)
    if setup._read(reference / 'product-commit.txt').decode('ascii').strip() != setup.REFERENCE['commit']:
        raise ValueError('The downloaded diagnostic evidence belongs to another source commit.')
    names = tuple(pair + '-' + suffix for pair in setup.PAIRS for suffix in setup.EVIDENCE_SUFFIXES)
    names += ('probe/runtime-evidence.json',)
    total = 0
    for name in names:
        raw = setup._read(reference / name)
        total += len(raw)
        if total > 4 * 1024**2:
            raise ValueError('The original evidence exceeds its review-log allowance.')
        payload = json.loads(raw.decode('utf-8')) if name.endswith('.json') else raw.decode('utf-8')
        print('RES09_ORIGINAL_EVIDENCE ' + json.dumps(dict(
            file=name, size=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            payload=payload), ensure_ascii=False, allow_nan=False), flush=True)
    return dict(status='ORIGINAL_EVIDENCE_ONLY', reference=setup.REFERENCE,
                model_acquisition='NOT_RUN', model_conversion='NOT_RUN',
                linguistic_verdict='NOT_GENERATED')


def require_accepted(receipt):
    value = setup._value(receipt)
    if value.get('verdict') != 'ACCEPTED':
        raise ValueError('The independent frozen-model review is not ACCEPTED; no default model delivery is authorized.')
    return value


def reviewed_reference(reference, receipt, independent_review, output):
    require_accepted(receipt)
    reference = setup.local_path(reference)
    if setup._read(reference / 'product-commit.txt').decode('ascii').strip() != setup.REFERENCE['commit']:
        raise ValueError('The downloaded diagnostic evidence belongs to another source commit.')
    output = setup.local_path(output, must_exist=False)
    if output.exists() or output.is_relative_to(reference) or reference.is_relative_to(output):
        raise ValueError('Use a new independent reviewed-evidence directory.')
    output.mkdir(parents=True)
    for name in setup.QUALITY_FILES:
        source = independent_review if name == 'independent-quality-review.md' else reference / name
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(setup._read(source))
    (output / 'quality-review.json').write_bytes(setup._read(receipt))
    setup.inspect_quality_review(output, expected_review=receipt)
    return output


def reproduce(stage, generated, reviewed, output, producer_commit):
    if not re.fullmatch('[0-9a-f]{40}', producer_commit):
        raise ValueError('Record the exact producer source commit.')
    stage, generated, reviewed = map(setup.local_path, (stage, generated, reviewed))
    quality = setup.inspect_quality_review(reviewed)
    names = tuple(pair + '-' + suffix for pair in setup.PAIRS for suffix in
                  ('source-before.json', 'source-after.json',
                   'converted-before.json', 'converted-after.json'))
    inventories = {name: setup._value(reviewed / name) for name in names}
    for pair in setup.PAIRS:
        for suffix in ('source-before.json', 'source-after.json', 'converted-before.json',
                       'converted-after.json', 'conversion.json'):
            name = pair + '-' + suffix
            if setup._value(generated / name) != setup._value(reviewed / name):
                raise ValueError('Reproduction differs from the frozen reviewed input: ' + name)
        if original.manifest(stage / pair / 'source') != inventories[pair + '-source-before.json']:
            raise ValueError('Reproduced source files differ from the frozen actual run.')
        if original.manifest(stage / pair / 'ct2') != inventories[pair + '-converted-before.json']:
            raise ValueError('Reproduced converted files differ from the frozen actual run.')
    output = setup.local_path(output, must_exist=False)
    if output.exists() or any(output.is_relative_to(path) or path.is_relative_to(output)
                              for path in (stage, generated, reviewed)):
        raise ValueError('Use a new independent model-data delivery directory.')
    output.mkdir(parents=True)
    models, evidence = output / 'models', output / 'evidence'
    models.mkdir()
    evidence.mkdir()
    for pair in setup.PAIRS:
        target = models / pair
        target.mkdir()
        for name in inventories[pair + '-converted-before.json']:
            if name not in setup.MODEL_FILES:
                raise ValueError('The conversion produced an unsupported model-data file.')
            with setup.verified_reader(stage / pair / 'ct2' / name) as source, (target / name).open('xb') as stream:
                shutil.copyfileobj(source, stream, length=1024 * 1024)
    for name in (*setup.QUALITY_FILES, 'quality-review.json'):
        target = evidence / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(setup._read(reviewed / name))
    setup._json(evidence / 'reproduction.json', dict(
        schema='res09-opus-data-reproduction/1', reference=setup.REFERENCE,
        producer_commit=producer_commit, converter_packages=setup.CONVERTER,
        original_evidence=quality['files'], inventories=inventories))
    setup.inspect_qualified_inputs(models, evidence, expected_review=reviewed / 'quality-review.json')
    # Preserve fresh acquisition metadata separately: repository counters may
    # change without changing the nine pinned source files. Never rewrite the
    # original run's acquisition records or before/after inference inventory.
    audit = output / 'reproduction-evidence'
    audit.mkdir()
    for pair in setup.PAIRS:
        for suffix in setup.EVIDENCE_SUFFIXES:
            source = generated / (pair + '-' + suffix)
            (audit / source.name).write_bytes(setup._read(source))
    inventory = {path.relative_to(output).as_posix(): dict(
        size=path.stat().st_size, sha256=setup.digest_file(path))
        for path in sorted(output.rglob('*')) if path.is_file()}
    setup._json(output / 'input-manifest.json', dict(
        schema='res09-opus-delivery-inputs/1', producer_commit=producer_commit,
        reference=setup.REFERENCE, quality_verdict='ACCEPTED',
        private_runtime_included=False, files=inventory))
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    inspect = commands.add_parser('inspect-reference')
    inspect.add_argument('--reference', type=Path, required=True)
    gate = commands.add_parser('require-review')
    gate.add_argument('--receipt', type=Path, required=True)
    review = commands.add_parser('review-reference')
    for name in ('reference', 'receipt', 'independent-review', 'output'):
        review.add_argument('--' + name, type=Path, required=True)
    complete = commands.add_parser('complete')
    for name in ('stage', 'generated', 'reviewed', 'output'):
        complete.add_argument('--' + name, type=Path, required=True)
    complete.add_argument('--producer-commit', required=True)
    args = parser.parse_args(argv)
    if args.operation == 'inspect-reference':
        print(json.dumps(inspect_reference(args.reference), sort_keys=True))
    elif args.operation == 'require-review':
        require_accepted(args.receipt)
    elif args.operation == 'review-reference':
        reviewed_reference(args.reference, args.receipt, args.independent_review, args.output)
    else:
        reproduce(args.stage, args.generated, args.reviewed, args.output, args.producer_commit)
    print(json.dumps(dict(operation=args.operation, status='PASS')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
