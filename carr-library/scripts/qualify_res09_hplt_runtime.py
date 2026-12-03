"""Run the fixed HPLT model pair only after this job's complete source gate.

The only output accepted here is conversion/application-path evidence. Language
quality remains for independent review of all original 64+16 public pairs.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
from types import SimpleNamespace

CONTROL = Path(__file__).resolve().parents[2]
FAMILY = 'hplt-v2-opus-en-uk-ct2-float32-1'
HOLDOUT_SHA256 = '01a3f05ece4111748d415671d7de7492c34fab8778289fca3248d56fa09c1ea6'
MAX_FILE = 4 * 1024**2
MAX_TOTAL = 64 * 1024**2
MAX_FILES = 1024
TOP_FILES = (
    'invocation.json', 'qualification.json', 'conversion.process.json',
    'probe.process.json', 'server-ready.json', 'conversion.stdout.log',
    'conversion.stderr.log', 'server.stdout.log', 'server.stderr.log',
    'probe.stdout.log', 'probe.stderr.log', 'inference-trace.jsonl',
    'converted/conversion.json',
)
DIRECTIONS = ('en-uk', 'uk-en')


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, later, label):
    if first is None:
        return later
    if later is not first:
        first.add_note(label + ': ' + type(later).__name__ + ': ' + str(later))
    return first


def decode(raw):
    def unique(rows):
        result = {}
        for key, value in rows:
            require(key not in result, 'Duplicate evidence field.')
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite evidence value.')))


def read_plain(path, maximum=MAX_FILE):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 <= before.st_size <= maximum, 'Evidence is not a bounded plain file.')
    identity = lambda row: (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns)
    with path.open('rb') as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before),
                'Evidence changed while opening.')
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    require(len(raw) == before.st_size and identity(after) == identity(before)
            and identity(path.lstat()) == identity(before), 'Evidence changed while reading.')
    return raw


def row(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, allow_nan=False)
        stream.write('\n')


def load_gate():
    path = CONTROL / 'carr-library/scripts/qualify_res09_hplt_contracts.py'
    spec = importlib.util.spec_from_file_location('res09_hplt_source_gate', path)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


def source_gate(folder, gate, identity):
    result_raw = read_plain(folder / 'source-qualification.json')
    result = decode(result_raw)
    raw = read_plain(folder / 'source-contracts.stdout.log')
    require(result.get('schema') == 'res09-hplt-source-contracts/1'
            and result.get('status') == 'PASS' and result.get('source_only') is True
            and result.get('totals') == dict(modules=4, passed=28, failed=0, skipped=0)
            and result.get('identity_before') == result.get('identity_after') == identity
            and result.get('raw_stdout') == row(raw)
            and result.get('module_results') == gate.verdicts(raw)
            and result.get('process', {}).get('returncode') == 0
            and result.get('process', {}).get('owned_family_settled') is True
            and result.get('process', {}).get('stdout') == row(raw)
            and all(result.get(field) == 'NOT_RUN'
                    for field in ('model_download', 'conversion', 'inference', 'application_build_install')),
            'The same-job complete 28-case source gate must pass before model acquisition.')
    return result, row(result_raw)


def expected_cases(quality, holdout):
    expected = {}
    for direction in DIRECTIONS:
        source, target = direction.split('-')
        for identity, en, uk, checklist in quality.CASES:
            expected[('PUBLIC_QUALITY_PAIR', direction, identity)] = (
                en if source == 'en' else uk, uk if target == 'uk' else en, checklist)
        for item in holdout:
            expected[('PUBLIC_HOLDOUT_PAIR', direction, item['id'])] = (
                item[source], item[target], item['checklist'])
    require(len(expected) == 80, 'The unchanged corpus and separate holdout must contain 80 pairs.')
    return expected


def original_pairs(raw, probe, expected):
    require(type(raw) is bytes and len(raw) <= MAX_FILE, 'Original probe log exceeds its bound.')
    seen, outputs, hashes = set(), [], []
    observed = {'PUBLIC_QUALITY_PAIR': [], 'PUBLIC_HOLDOUT_PAIR': []}
    for original_line in raw.splitlines():
        kind, separator, payload = original_line.partition(b' ')
        if kind not in (b'PUBLIC_QUALITY_PAIR', b'PUBLIC_HOLDOUT_PAIR'):
            continue
        require(separator == b' ', 'Invalid original pair framing.')
        value = decode(payload)
        key = (kind.decode('ascii'), value.get('direction'), value.get('id'))
        require(key in expected and key not in seen, 'Missing, duplicated or foreign public pair.')
        source, reference, checklist = expected[key]
        require(value.get('source') == source and value.get('reference') == reference
                and value.get('checklist') == checklist
                and type(value.get('derivative')) is str and value['derivative'].strip()
                and value.get('source_sha256') == sha256(source.encode('utf-8')).hexdigest()
                and value.get('derivative_sha256') ==
                    sha256(value['derivative'].encode('utf-8')).hexdigest()
                and value.get('semantic_review') == value.get('fluency_review') == 'NOT_RUN',
                'A public pair changed its source/reference/hash or claimed unperformed language review.')
        seen.add(key)
        outputs.append(original_line)
        observed[key[0]].append(value)
        hashes.append(dict(kind=key[0], direction=key[1], id=key[2],
                           original_line_sha256=sha256(original_line).hexdigest(),
                           original_json_sha256=sha256(payload).hexdigest(),
                           source_sha256=value['source_sha256'],
                           derivative_sha256=value['derivative_sha256']))
    require(seen == set(expected) and len(outputs) == 80,
            'All original 64 frozen and 16 held-out model pairs are required.')
    require(observed['PUBLIC_QUALITY_PAIR'] == probe.get('frozen_cases')
            and observed['PUBLIC_HOLDOUT_PAIR'] == probe.get('holdout_cases'),
            'Original stdout pairs disagree with the retained actual application receipt.')
    return b'\n'.join(outputs) + b'\n', hashes


def admit_result(qualification, conversion, probe, *, source, runtime, lock_sha256,
                 conversion_raw, expected):
    require(qualification.get('schema') == 'res09-hplt-source-qualification/1'
            and qualification.get('status') == 'SOURCE_RUNTIME_PATH_PASS'
            and qualification.get('source') == source
            and qualification.get('family') == FAMILY
            and qualification.get('conversion') == 'COMPLETE'
            and qualification.get('application_path') == 'PASS'
            and qualification.get('frozen_cases') == 64 and qualification.get('holdout_cases') == 16
            and qualification.get('owned_server_family_settled') is True
            and qualification.get('linguistic_quality') == qualification.get('holdout_quality') == 'NOT_REVIEWED'
            and qualification.get('installed_runtime') == 'NOT_RUN',
            'The owned runtime did not complete the exact source application path.')
    for name in ('conversion_process', 'probe_process'):
        process = qualification.get(name, {})
        require(process.get('returncode') == 0 and process.get('owned_family_settled') is True,
                'A required native child did not complete and settle.')
    require(conversion.get('schema') == 'res09-hplt-conversion/1'
            and conversion.get('status') == 'CONVERSION_COMPLETE' and conversion.get('family') == FAMILY
            and conversion.get('runtime') == runtime
            and conversion.get('source_lock_sha256') == lock_sha256
            and conversion.get('linguistic_quality') == 'NOT_REVIEWED'
            and set(conversion.get('converted', {})) == set(DIRECTIONS)
            and qualification.get('conversion_sha256') == sha256(conversion_raw).hexdigest(),
            'The actual conversion does not match its original bytes/runtime.')
    server = qualification.get('server', {})
    require(server.get('status') == 'BOUND' and server.get('family') == FAMILY
            and server.get('conversion_sha256') == qualification['conversion_sha256']
            and probe.get('schema') == 'res09-hplt-runtime-probe/1'
            and probe.get('status') == 'APPLICATION_PATH_PASS' and probe.get('family') == FAMILY
            and probe.get('source_commit') == source['commit']
            and probe.get('endpoint') == server.get('endpoint')
            and probe.get('holdout_sha256') == HOLDOUT_SHA256
            and probe.get('linguistic_quality') == 'NOT_REVIEWED'
            and probe.get('model_identity') == 'NOT_ATTESTED_BY_API',
            'The original application receipt is not from this owned qualified runtime.')
    require(len(expected) == 80, 'A reviewed source inventory is required.')


def collect(work, destination):
    """Copy only bounded original logs, JSON and public derivative exports."""
    require(not destination.exists(), 'Do not reuse previous runtime evidence.')
    destination.mkdir(mode=0o700)
    candidates = [work / relative for relative in TOP_FILES if os.path.lexists(work / relative)]
    probe = work / 'probe'
    if os.path.lexists(probe):
        require(probe.is_dir() and not probe.is_symlink(), 'The public probe root is not plain.')
        directories = [probe]
        visited = len(candidates)
        while directories:
            current = directories.pop()
            require(len(directories) + len(candidates) <= MAX_FILES,
                    'Public runtime evidence exceeds its file count.')
            for path in sorted(current.iterdir()):
                visited += 1
                require(visited <= MAX_FILES, 'Public runtime evidence exceeds its total entry count.')
                info = path.lstat()
                require(not stat.S_ISLNK(info.st_mode), 'Public runtime evidence contains a link.')
                if stat.S_ISDIR(info.st_mode):
                    require(len(path.relative_to(probe).parts) <= 3, 'Unexpected probe directory depth.')
                    directories.append(path)
                else:
                    require(stat.S_ISREG(info.st_mode)
                            and path.suffix in ('.json', '.txt', '.html'),
                            'Only original public text/JSON exports may be collected.')
                    candidates.append(path)
                require(len(directories) + len(candidates) <= MAX_FILES,
                        'Public runtime evidence exceeds its file count.')
    total, rows = 0, []
    for path in candidates:
        raw = read_plain(path)
        total += len(raw)
        require(total <= MAX_TOTAL, 'Public runtime evidence exceeds its total byte bound.')
        relative = path.relative_to(work)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(raw)
        rows.append(dict(path=relative.as_posix(), **row(raw)))
    return rows


def run(args):
    gate = load_gate()
    require(sys.platform == 'win32' and sys.implementation.name == 'cpython'
            and sys.version_info[:3] == (3, 11, 18) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'This receiver needs Windows CPython3.11.18 with -I -B -X utf8.')
    product = args.product.resolve(strict=True)
    before = dict(product=gate.identity(product, gate.PRODUCT, product=True),
                  control=gate.identity(CONTROL, args.control_commit))
    require(not product.is_relative_to(CONTROL) and not CONTROL.is_relative_to(product),
            'Product and control must remain separate immutable checkouts.')
    gate.checked_file(CONTROL, 'carr-library/scripts/qualify_res09_hplt_runtime.py')
    gate.checked_file(CONTROL, 'carr-library/scripts/qualify_res09_hplt_contracts.py')
    gate.absent_application()
    previous, previous_hash = source_gate(args.contracts, gate, before)
    evidence, work = args.evidence.absolute(), args.work.absolute()
    roots = (product, CONTROL, args.contracts.resolve(strict=True))
    require(not os.path.lexists(evidence) and not os.path.lexists(work)
            and evidence.parent.is_dir() and work.parent.is_dir()
            and '..' not in evidence.parts and '..' not in work.parts
            and not evidence.is_relative_to(work) and not work.is_relative_to(evidence)
            and all(not path.is_relative_to(root) and not root.is_relative_to(path)
                    for path in (evidence, work) for root in roots),
            'Choose new separate runtime scratch and retained evidence.')
    evidence.mkdir(mode=0o700)
    report = dict(schema='res09-hplt-runtime-control/1', status='FAIL',
                  source_gate=previous_hash, identity_before=before, family=FAMILY,
                  linguistic_quality='NOT_REVIEWED', holdout_quality='NOT_REVIEWED',
                  installed_runtime='NOT_RUN', application_build_install='NOT_RUN')
    first, tooling = None, None
    try:
        scripts = product / 'carr-library/scripts'
        sys.path.insert(0, str(scripts))
        models = importlib.import_module('res09_hplt_models')
        tooling = importlib.import_module('qualify_res09_hplt_source')
        quality = importlib.import_module('res09_quality_cases')
        for module in (models, tooling, quality):
            gate.checked_file(product, Path(module.__file__).resolve(strict=True).relative_to(product).as_posix())
        _, source = tooling.admitted_source(product, gate.PRODUCT)
        tooling.load_setup(product)
        runtime = models.runtime_info()
        require(runtime == previous['runtime'],
                'The actual source-test and model runtime identities differ.')
        lock, lock_raw = models.load_lock(product / 'carr-library/packaging/hplt-qualification/source-lock.json')
        holdout_raw = read_plain(scripts / 'res09_hplt_holdout.json', maximum=16384)
        require(sha256(holdout_raw).hexdigest() == HOLDOUT_SHA256, 'The frozen independent holdout changed.')
        expected = expected_cases(quality, decode(holdout_raw)['cases'])
        report.update(runtime=runtime, source_lock_sha256=sha256(lock_raw).hexdigest(),
                      holdout_sha256=HOLDOUT_SHA256, source=source)
        require(args.allow_public_models and args.allow_loopback,
                'The fixed public files and synthetic loopback require explicit selection.')
        result = tooling.run(SimpleNamespace(product=product, source_commit=gate.PRODUCT,
            runtime_python=tooling.source_client_python(), output=work,
            allow_public_models=True, allow_loopback=True))
        qualification_raw = read_plain(work / 'qualification.json')
        qualification = decode(qualification_raw)
        require(qualification == result, 'Returned and retained runtime qualifications differ.')
        conversion_raw = read_plain(work / 'converted/conversion.json', maximum=128 * 1024)
        conversion = decode(conversion_raw)
        probe = decode(read_plain(work / 'probe/runtime-evidence.json'))
        admit_result(qualification, conversion, probe, source=source, runtime=runtime,
                     lock_sha256=models.LOCK_SHA256, conversion_raw=conversion_raw, expected=expected)
        require(conversion['source_assets'] == {name: {'bytes': value['bytes'], 'sha256': value['sha256']}
                                               for name, value in lock['assets'].items()},
                'The conversion source assets differ from the fixed public pair.')
        pairs, pair_hashes = original_pairs(read_plain(work / 'probe.stdout.log'), probe, expected)
        with (evidence / 'original-pairs.log').open('xb') as stream:
            stream.write(pairs)
        save(evidence / 'original-pair-hashes.json', pair_hashes)
        report.update(status='SOURCE_RUNTIME_PATH_PASS', frozen_pairs=64, holdout_pairs=16,
                      original_pairs=row(pairs), pair_hashes=pair_hashes,
                      qualification=row(qualification_raw), conversion=row(conversion_raw),
                      provenance=dict(source=source, source_lock_sha256=models.LOCK_SHA256,
                          source_assets=conversion['source_assets'], runtime=runtime,
                          inspected=conversion['inspected'], converted=conversion['converted'],
                          conversion_sha256=qualification['conversion_sha256'],
                          server=qualification['server'],
                          conversion_process=qualification['conversion_process'],
                          probe_process=qualification['probe_process'],
                          owned_server_family_settled=True))
        # Relay exact original JSON lines only after full source/inventory admission.
        sys.stdout.buffer.write(pairs)
        sys.stdout.buffer.flush()
    except BaseException as error:
        first = error
    finally:
        try:
            if work.is_dir():
                report['retained_originals'] = collect(work, evidence / 'original')
        except BaseException as error:
            first = retain(first, error, 'Original runtime evidence retention')
        try:
            report['identity_after'] = dict(product=gate.identity(product, gate.PRODUCT, product=True),
                                            control=gate.identity(CONTROL, args.control_commit))
            require(report['identity_after'] == before, 'Source changed during actual runtime qualification.')
            if tooling is not None:
                report['loaded_product_origins'] = tooling.loaded_origins(product)
        except BaseException as error:
            first = retain(first, error, 'Final runtime source admission')
        if first is not None:
            report.update(status='FAIL', error=dict(type=type(first).__name__, message=str(first),
                notes=list(getattr(first, '__notes__', ()))))
        try:
            save(evidence / 'runtime-control.json', report)
            print('HPLT_QUALIFIED_SOURCE_PROVENANCE ' +
                  json.dumps(report, ensure_ascii=True, allow_nan=False), flush=True)
        except BaseException as error:
            first = retain(first, error, 'Runtime control evidence publication')
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--contracts', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--allow-public-models', action='store_true', required=True)
    parser.add_argument('--allow-loopback', action='store_true', required=True)
    run(parser.parse_args(argv))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
