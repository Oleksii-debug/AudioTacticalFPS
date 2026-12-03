#!/usr/bin/env python3
"""Actual Windows optional setup/start and four frozen public model cases.

This uses the real source helper and TranslationService. It is separate from
installed-desktop/NVDA acceptance and from the Linux 64-case linguistic review.
"""
import argparse
from hashlib import sha1, sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from threading import Event
from time import monotonic
from types import SimpleNamespace

import res09_qwen_runtime_probe as probe


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def source_file(product, commit, path):
    relative = path.relative_to(product).as_posix()
    expected = subprocess.check_output(
        ['git', '-C', str(product), 'rev-parse', commit + ':' + relative], text=True).strip()
    raw = path.read_bytes()
    require(sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == expected,
            'Source bytes differ from the exact checkout: ' + relative)
    return sha256(raw).hexdigest()


def run(args):
    product = args.product.resolve(strict=True)
    head = subprocess.check_output(['git', '-C', str(product), 'rev-parse', 'HEAD'], text=True).strip()
    require(head == args.source_commit, 'The actual source checkout differs from its requested commit.')
    require(sys.platform == 'win32', 'Native Windows is required.')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    helper_path = product / 'carr-library/packaging/setup_local_model.py'
    report = dict(schema='res09-windows-local-model/1', status='FAIL', source_commit=head,
        source_tree=subprocess.check_output(['git', '-C', str(product), 'rev-parse', 'HEAD^{tree}'], text=True).strip(),
        helper_sha256=source_file(product, head, helper_path), execution='SOURCE_APPLICATION',
        python=sys.version, dependency_scope='SOURCE_TEST_ENVIRONMENT_NOT_SHIPPED_55_PACKAGE_PROFILE',
        linguistic_quality='NOT_REVIEWED', installed_desktop='NOT_RUN_BY_THIS_PROBE',
        nvda='NOT_RUN', server_egress='NOT_OS_SANDBOXED', probes=[])
    spec = importlib.util.spec_from_file_location('res09_actual_windows_local_model', helper_path)
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    from carr_library.audio import capture_process, windows_job, jobs
    from carr_library import installation_lease
    modules = (capture_process, windows_job, jobs, installation_lease)
    report['controller_modules'] = {}
    for module in modules:
        path = Path(module.__file__).resolve(strict=True)
        require(path.is_relative_to(product / 'carr-library/src/carr_library'), 'Controller source origin changed.')
        report['controller_modules'][module.__name__] = source_file(product, head, path)
    started = monotonic()
    try:
        runtime = args.runtime.resolve()
        # This command is explicit public-asset preparation. No asset is cached
        # or accepted merely because its filename already exists.
        report['preparation'] = setup.prepare(runtime)
        manifest = runtime / setup.MANIFEST
        report['manifest_sha256'] = sha256(manifest.read_bytes()).hexdigest()
        stopped = Event()
        def ready(info):
            report['owned_server'] = info
            for case in ('Q023', 'Q032'):
                result = probe.run(SimpleNamespace(product=product, source_commit=head,
                    output=output / case, origin=setup.ENDPOINT, direction='both', case=case))
                report['probes'].append(result)
            # A second launch must reject this actual owned listener, without
            # closing it or adopting its responses as a second owned runtime.
            try:
                setup.run(manifest, cancelled=lambda: True)
            except RuntimeError as error:
                require('already in use' in str(error), 'Unexpected second-start refusal.')
                report['occupied_endpoint'] = 'REFUSED_WITH_EXISTING_OWNER_ALIVE'
            else:
                raise AssertionError('A second model launch accepted an occupied endpoint.')
            require(setup._ready(), 'The refused second launch disturbed the first server.')
            stopped.set()
        report['shutdown'] = setup.run(manifest, cancelled=stopped.is_set, on_ready=ready,
            diagnostics=lambda raw: (output / 'owned-server.log').write_bytes(raw))
        require(report['shutdown']['owned_family_stopped'] is True, 'Owned native family did not settle.')
        # No stale listener survives the normal owner shutdown.
        with setup._reserve_endpoint():
            report['endpoint_released'] = True
        with setup.verified_runtime(manifest) as (lock, streams):
            report['unchanged_asset_inventory'] = json.loads(manifest.read_bytes())['files']
            report['runtime_release'] = lock['runtime']['release']
            report['model_revision'] = lock['model']['revision']
            require(len(streams) == len(report['unchanged_asset_inventory']), 'Asset inventory changed.')
        report['status'] = 'SOURCE_SETUP_START_AND_APPLICATION_PASS'
    except BaseException as error:
        report['error'] = type(error).__name__ + ': ' + str(error)
        raise
    finally:
        report['seconds'] = round(monotonic() - started, 3)
        (output / 'windows-runtime-evidence.json').write_text(
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
