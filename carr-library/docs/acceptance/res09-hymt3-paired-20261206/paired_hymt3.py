"""Opt-in paired source probe for the exact existing owned Hy-MT3 runtime."""
import argparse
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from unittest.mock import patch

CANON = 'c03bda07538abcb40fefd5f7d52c33bffacfab98'
PATCH_BLOB = '4524110fb56dbfced9e8aa77c18c2f1c5a2e1547'
FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
WEIGHTS = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
LOCK = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'
OLD, NEW = 'carr-translation-job/6', 'carr-translation-job/9'
DIRECTIONS = ('en-uk', 'uk-en')
CHANGED = {'carr-library/src/carr_library/assistant/translation_state.py',
           'carr-library/tests/loopback/test_translation_local_adapter.py'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def write_json(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args],
        env=dict(os.environ, GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0'),
        stdin=subprocess.DEVNULL, timeout=60).decode('utf-8').strip()


def prepare_source(root, patch_path):
    require(git(root, 'rev-parse', 'HEAD') == CANON, 'Wrong canonical source.')
    require(not git(root, 'status', '--porcelain'), 'Use a pristine disposable checkout.')
    require(git(root, 'hash-object', str(patch_path)) == PATCH_BLOB, 'Wrong reviewed patch.')
    git(root, 'apply', '--check', str(patch_path))
    git(root, 'apply', str(patch_path))
    git(root, 'diff', '--check')
    require(set(git(root, 'diff', '--name-only').splitlines()) == CHANGED, 'Unexpected changed paths.')
    return {name: digest((root / name).read_bytes()) for name in sorted(CHANGED)}


@contextmanager
def selected_schema(writer, state, candidate):
    original = getattr(state, 'profile_splitter', None)
    require(callable(original) and writer.HYMT_SCHEMA == OLD
            and getattr(state, 'HYMT_SENTENCE_SCHEMA', None) == NEW
            and writer.profile_splitter is original, 'Unexpected writer authority.')
    def split(provider, model=None, *, schema=None):
        if provider == state.LOCAL_TRANSLATION_PROVIDER and model == FAMILY and schema is None:
            schema = NEW
        return original(provider, model, schema=schema)
    with ExitStack() as held:
        if candidate:
            held.enter_context(patch.object(writer, 'profile_splitter', split))
            held.enter_context(patch.object(writer, 'HYMT_SCHEMA', NEW))
        yield


def verify_pair(root, reports, schemas):
    require(set(reports) == set(schemas) == {'baseline', 'candidate'}, 'Missing comparison arm.')
    result = []
    for arm, expected in (('baseline', OLD), ('candidate', NEW)):
        report = reports[arm]
        require(report['status'] == 'APPLICATION_PATH_PASS'
                and tuple(r['direction'] for r in report['directions']) == DIRECTIONS,
                'Incomplete ordinary application probe.')
        require(schemas[arm] == [expected, expected], 'Wrong writer schema.')
    for index, direction in enumerate(DIRECTIONS):
        first, second = (reports[arm]['directions'][index] for arm in ('baseline', 'candidate'))
        a, b = (root / arm / direction for arm in ('baseline', 'candidate'))
        original = (a / 'original.txt').read_bytes()
        require(original == (b / 'original.txt').read_bytes()
                and digest(original) == first['source_sha256'] == second['source_sha256'],
                'Comparison source differs.')
        counts = {}
        for arm, folder, row in (('baseline', a, first), ('candidate', b, second)):
            require(row['accepted_before_resume'] == 1 and type(row['posts']) is int
                    and row['posts'] >= 2 and row['posts'] == len(row['observed_response_sha256']),
                    'Incomplete accepted-request evidence.')
            require(row['files']['translated.txt'] == digest((folder / 'translated.txt').read_bytes()),
                    'Derivative hash mismatch.')
            counts[arm] = row['posts']
        result.append(dict(direction=direction, source_sha256=digest(original), posts=counts,
                           outputs_equal=(a / 'translated.txt').read_bytes() == (b / 'translated.txt').read_bytes()))
    return result


def verify_wire(path, report):
    expected = [(direction['direction'], h) for direction in report['directions']
                for h in direction['observed_response_sha256']]
    observed = []
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            raw = bytes.fromhex(row['response_hex'])
            request = row['request']
            require(set(request) == {'q', 'source', 'target', 'format'}
                    and request['format'] == 'text' and 0 < len(request['q'].encode('utf-8')) <= 512,
                    'Unexpected synthetic wire request.')
            require(digest(raw) == row['response_sha256'], 'Raw response hash mismatch.')
            observed.append((request['source'] + '-' + request['target'], digest(raw)))
    require(observed == expected, 'Wire response order or inventory differs.')
    return len(observed)


def arm_run(root, arm, probe, writer, state, endpoint, quality_review):
    schemas = []
    real_submit = writer.TranslationService.submit
    real_transport = probe.CountedTransport
    with (root / (arm + '-wire.jsonl')).open('x', encoding='utf-8', newline='\n') as wire:
        class RecordingTransport(real_transport):
            def post(self, profile, route, payload, headers, **options):
                raw = super().post(profile, route, payload, headers, **options)
                wire.write(json.dumps(dict(request=json.loads(payload), response_hex=raw.hex(),
                                           response_sha256=digest(raw)),
                                      ensure_ascii=False, allow_nan=False) + '\n')
                wire.flush()
                return raw
        def submit(service, *args, **kwargs):
            identity = real_submit(service, *args, **kwargs)
            schemas.append(service.jobs.load(identity)['schema'])
            return identity
        with selected_schema(writer, state, arm == 'candidate'), \
                patch.object(writer.TranslationService, 'submit', submit), \
                patch.object(probe, 'CountedTransport', RecordingTransport):
            report = probe.run(endpoint, FAMILY, root / arm, quality_review=quality_review)
    verify_wire(root / (arm + '-wire.jsonl'), report)
    return report, schemas


def paired_run(root, helper, manifest, probe, writer, state, quality_review):
    stop, ready, finished = threading.Event(), threading.Event(), threading.Event()
    ready_rows, results, errors = [], [], []
    def on_ready(row):
        ready_rows.append(dict(row))
        ready.set()
    def bridge():
        try:
            results.append(helper.run(manifest, cancelled=stop.is_set, on_ready=on_ready))
        except BaseException as exc:
            errors.append((exc, stop.is_set()))
        finally:
            finished.set()
    worker = threading.Thread(target=bridge, name='owned-paired-hymt3')
    worker.start()
    primary, report = None, dict(status='FAIL', quality='NOT_RUN', os_egress='NOT_RUN',
                                  nvda='NOT_RUN', model_identity='NOT_RUN')
    try:
        deadline = time.monotonic() + 600
        while not ready.wait(.1):
            require(not finished.is_set(), 'Owned bridge exited before readiness: ' + repr(errors))
            require(time.monotonic() < deadline, 'Owned bridge readiness timed out.')
        require(len(ready_rows) == 1, 'Unexpected readiness inventory.')
        info = ready_rows[0]
        require(info['family'] == FAMILY and info['model_sha256'] == WEIGHTS
                and info['source_lock_sha256'] == LOCK and info['bridge_pid'] == os.getpid()
                and type(info['native_pid']) is int and info['native_pid'] > 0
                and info['api_weight_attestation'] is False, 'Wrong owned runtime identity.')
        endpoint = probe.origin(info['endpoint'])
        report.update(ready=info, model_identity='EXISTING_HELPER_VERIFIED_RUNTIME')
        reports, schemas = {}, {}
        for arm in ('baseline', 'candidate'):
            require(not finished.is_set(), 'Owned bridge exited before arm.')
            reports[arm], schemas[arm] = arm_run(root, arm, probe, writer, state, endpoint, quality_review)
        require(not finished.is_set(), 'Owned bridge exited during comparison.')
        report.update(paired=verify_pair(root, reports, schemas), schemas=schemas,
                      status='PAIRED_APPLICATION_PATH_PASS')
    except BaseException as exc:
        primary = exc
        report['error'] = repr(exc)
    finally:
        stop.set()
        worker.join(timeout=90)
        try:
            require(not worker.is_alive() and finished.is_set(), 'Owned bridge did not settle.')
            if errors:
                require(len(errors) == 1 and not results, 'Contradictory owned bridge outcomes.')
                exc, after_stop = errors[0]
                require(after_stop and type(exc) is InterruptedError
                        and str(exc) == 'The local translator was stopped.'
                        and not getattr(exc, '__notes__', ()) and exc.__cause__ is None,
                        'Unexpected bridge failure: ' + repr(exc))
                report['shutdown'] = 'EXPECTED_STOP_INTERRUPTION'
            else:
                require(results == [{'status': 'STOPPED', 'owned_family_stopped': True,
                                     'registered': False}], 'Owned stop not confirmed.')
                report['shutdown'] = 'OWNED_FAMILY_STOPPED'
        except BaseException as exc:
            report.update(status='FAIL', shutdown_error=repr(exc))
            if primary is None:
                primary = exc
        write_json(root / 'paired-summary.json', report)
    if primary is not None:
        raise primary
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'patch', 'manifest', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--allow-loopback', required=True, action='store_true')
    parser.add_argument('--quality-review', action='store_true')
    args = parser.parse_args()
    require(sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated and sys.dont_write_bytecode,
            'Use Windows CPython 3.11.18 with -I -B and existing source dependencies.')
    source, patch_path, manifest = (p.resolve(strict=True) for p in (args.source, args.patch, args.manifest))
    output = args.output.resolve()
    require(not output.exists() and not output.is_relative_to(source)
            and not output.is_relative_to(manifest.parent)
            and not manifest.is_relative_to(source), 'Use a new disjoint external evidence folder.')
    before = prepare_source(source, patch_path)
    output.mkdir()
    write_json(output / 'source.json', dict(canonical=CANON, patch_blob=PATCH_BLOB, changed_sha256=before))
    project = source / 'carr-library'
    sys.path[:0] = [str(project / 'src'), str(project / 'scripts'), str(project)]
    from carr_library.assistant import translation as writer, translation_state as state
    import res09_local_runtime_probe as probe
    for module in (writer, state, probe):
        require(Path(module.__file__).resolve().is_relative_to(project), 'Source origin changed.')
    spec = importlib.util.spec_from_file_location('paired_owned_helper', project / 'packaging/setup_local_translation.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    try:
        paired_run(output, helper, manifest, probe, writer, state, args.quality_review)
    finally:
        require({name: digest((source / name).read_bytes()) for name in before} == before
                and set(git(source, 'diff', '--name-only').splitlines()) == CHANGED,
                'Patched source changed during inference.')
        write_json(output / 'source-after.json', dict(changed_sha256=before, status='PASS'))


if __name__ == '__main__':
    main()
