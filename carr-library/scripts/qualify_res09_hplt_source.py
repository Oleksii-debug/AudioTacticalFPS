"""Source-only qualification of the fixed public HPLT EN↔UK CPU pair.

Download selection is explicit. This script never installs an application or
dependencies, changes a saved provider, uses an account, or certifies language
quality. The model runtime is a separate pre-created, hash-locked environment.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from time import monotonic, sleep
import uuid

# -I intentionally excludes the script directory. Only this checked source
# directory is added; the product paths are added after source admission.
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import res09_hplt_models as models

PRODUCT_SOURCE = '0b27803b2fce1f5b19f05d207a040ceb7c72d724'
BOOTSTRAP_SOURCE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
BASE_PRODUCT = 'd3d61c1ea130b6ec2531c26c45b7719e8ee7c2cb'
REUSED = {
    'carr-library/packaging/setup_local_model.py': '4368425132eb7ac37d9b7e6fd3889ea1f71b1982',
    'carr-library/scripts/res09_quality_cases.py': '38e65befbed5872258cb8a0da12fa882f98d9a25',
    'carr-library/scripts/res09_local_runtime_probe.py': '48dfc841f65baae52cedc31f51641d00eeddbe2f',
    'carr-library/scripts/res09_qwen_runtime_probe.py': '6ca3c1403d68b1f7fd70a6562dd9822ba28b6bef',
}
EXECUTABLE = ('src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')
MAX_LOG = 4 * 1024**2
RESERVE = 256 * 1024**2

BOOTSTRAP = (
    "import pathlib,runpy,sys;"
    "p=pathlib.Path(sys.argv[1]);s=pathlib.Path(sys.argv[2]);"
    "sys.path[:0]=[str(p/'carr-library/src'),str(p/'carr-library'),str(p/'carr-library/scripts')];"
    "sys.argv=sys.argv[2:];runpy.run_path(str(s),run_name='__main__')"
)


def save(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


# The existing source-only reader guard (blob4b0fde887ddb828b15625efe98871f0252ea2ca2)
# is on a separate qualification lineage. Reuse its exact Git/origin boundary
# here without depending on that absent sibling script or importing its engine.
def git(root, *arguments):
    return subprocess.check_output(
        ['git', '--no-replace-objects', '-C', str(root), *arguments],
        text=True, encoding='utf-8', timeout=30).strip()


def checked_source(root, path):
    from hashlib import sha1
    path = path.resolve(strict=True)
    relative = path.relative_to(root).as_posix()
    raw = path.read_bytes()
    blob = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    if git(root, 'rev-parse', 'HEAD:' + relative) != blob:
        raise ValueError('Loaded source bytes differ from the selected commit: ' + relative)
    return models.digest(raw)


def source_identity(root, commit):
    if not re.fullmatch('[0-9a-f]{40}', commit) or git(root, 'rev-parse', 'HEAD') != commit:
        raise ValueError('Use the exact selected immutable source checkout.')
    if git(root, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored',
           '--', *('carr-library/' + name for name in EXECUTABLE)):
        raise ValueError('Executable source contains changed or extra files.')
    if list(metadata.distributions(name='universal-research-library')):
        raise ValueError('The application distribution must remain uninstalled.')
    return {'commit': commit, 'tree': git(root, 'rev-parse', 'HEAD^{tree}'),
            'clean': True, 'application_installed': False}


def loaded_origins(root):
    result = {}
    roots = {'carr_library': root / 'carr-library/src/carr_library',
             'bootstrap': root / 'carr-library/bootstrap'}
    for name, module in tuple(sys.modules.items()):
        package = next((p for p in roots if name == p or name.startswith(p + '.')), None)
        if package is None:
            continue
        filename = getattr(module, '__file__', None)
        if filename is None:
            expected = roots[package].joinpath(*name.split('.')[1:]).resolve(strict=True)
            paths = tuple(Path(p).resolve(strict=True) for p in getattr(module, '__path__', ()))
            if (paths != (expected,) or git(root, 'cat-file', '-t',
                    'HEAD:' + expected.relative_to(root).as_posix()) != 'tree'):
                raise ValueError('A namespace package is outside the exact committed product.')
            result[name] = {'namespace': expected.relative_to(root).as_posix()}
        else:
            path = Path(filename).resolve(strict=True)
            if not path.is_relative_to(roots[package]):
                raise ValueError('An installed or foreign application module was loaded.')
            result[name] = {'path': path.relative_to(root).as_posix(),
                            'sha256': checked_source(root, path)}
    return result


def admitted_source(root, commit):
    root = Path(root).resolve(strict=True)
    result = source_identity(root, commit)
    if (git(root, 'rev-parse', 'HEAD:carr-library/src') != PRODUCT_SOURCE
            or git(root, 'rev-parse', 'HEAD:carr-library/bootstrap') != BOOTSTRAP_SOURCE):
        raise ValueError('The qualified product implementation differs from d3d61c1.')
    for relative, expected in REUSED.items():
        if git(root, 'rev-parse', 'HEAD:' + relative) != expected:
            raise ValueError('A reused qualification/setup component changed: ' + relative)
        checked_source(root, root / relative)
    for path in (Path(__file__), Path(models.__file__)):
        checked_source(root, path)
    if SCRIPTS != root / 'carr-library/scripts':
        raise ValueError('The controller is outside the selected exact checkout.')
    result['application_source_tree'] = PRODUCT_SOURCE
    result['base_product'] = BASE_PRODUCT
    return root, result


def load_setup(root):
    for path in (root / 'carr-library/src', root / 'carr-library'):
        sys.path.insert(0, str(path))
    path = root / 'carr-library/packaging/setup_local_model.py'
    spec = importlib.util.spec_from_file_location('res09_hplt_fixed_setup', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    loaded_origins(root)
    return module


def source_client_python():
    # A POSIX venv executable is commonly a symlink. Resolving it before
    # launch selects the base interpreter and drops the admitted dependencies.
    return Path(sys.executable).absolute()


def command(python, root, script, *arguments):
    return [str(python), '-I', '-B', '-X', 'utf8', '-c', BOOTSTRAP,
            str(root), str(root / 'carr-library/scripts' / script), *map(str, arguments)]


def environment(work):
    from carr_library.audio.capture_process import native_audio_environment
    allowed = {'systemroot', 'systemdrive', 'comspec', 'windir', 'path',
               'pathext', 'lang', 'lc_all'}
    result = native_audio_environment({key: value for key, value in os.environ.items()
                                       if key.casefold() in allowed})
    # No credentials, remote proxy, alternate Python path or preload survives.
    result.update(TMPDIR=str(work), TEMP=str(work), TMP=str(work),
                  HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                  OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='1')
    return result


def settle_pending(error):
    from carr_library.audio.capture_process import wait_for_cleanup
    owner = error.cleanup_owner
    while True:
        try:
            if owner.quiescent_event.is_set():
                return
            try:
                wait_for_cleanup(error)
            except BaseException as exc:
                models.retain(error, exc, 'Pending native cleanup')
            # Even this fallback wait and its event observations stay inside
            # the retaining boundary. Interrupts cannot release live inputs.
            if not owner.quiescent_event.is_set():
                owner.quiescent_event.wait(.1)
        except BaseException as exc:
            models.retain(error, exc, 'Retained cleanup observation')


@contextmanager
def owned_process(argv, folder, label, *, env, cancelled=lambda: False):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    from carr_library.audio.capture_types import AudioCleanupPending
    process, streams, primary = None, [], None
    try:
        models.check_cancel(cancelled)
        streams.append((folder / (label + '.stdout.log')).open('xb'))
        streams.append((folder / (label + '.stderr.log')).open('xb'))
        # Acquisition and every post-spawn initialization are inside this try.
        process = start_owned_process(argv, cwd=folder, env=env,
                                      stdout=streams[0], stderr=streams[1])
        yield process
    except BaseException as exc:
        primary = exc
    finally:
        if isinstance(primary, AudioCleanupPending):
            settle_pending(primary)
        if process is not None:
            try:
                stop_owned_process(process)
            except AudioCleanupPending as exc:
                settle_pending(exc)
                primary = models.retain(primary, exc, 'Owned HPLT process cleanup')
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Owned HPLT process cleanup')
        for stream in reversed(streams):
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException as exc:
                primary = models.retain(primary, exc, 'HPLT log durability')
            try:
                stream.close()
            except BaseException as exc:
                primary = models.retain(primary, exc, 'HPLT log cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def limits(folder, labels, *, cancelled=lambda: False):
    models.check_cancel(cancelled)
    if shutil.disk_usage(folder).free < RESERVE:
        raise OSError('HPLT qualification exhausted its disk reserve.')
    for label in labels:
        for suffix in ('.stdout.log', '.stderr.log'):
            path = folder / (label + suffix)
            if path.exists() and path.stat().st_size > MAX_LOG:
                raise RuntimeError('Owned process log exceeded its byte allowance.')


def run_command(argv, folder, label, seconds, *, env, cancelled=lambda: False,
                companion=None):
    started = monotonic()
    with owned_process(argv, folder, label, env=env, cancelled=cancelled) as process:
        while process.poll() is None:
            limits(folder, (label, 'server') if companion is not None else (label,), cancelled=cancelled)
            if companion is not None and companion.poll() is not None:
                raise RuntimeError('The exact owned HPLT server exited during the probe.')
            if monotonic() - started > seconds:
                raise TimeoutError('Owned HPLT ' + label + ' exceeded its execution budget.')
            sleep(.1)
        limits(folder, (label,), cancelled=cancelled)
        code = process.returncode
        pid = process.pid
        if companion is not None and companion.poll() is not None:
            raise RuntimeError('The owned HPLT server stopped before the probe completed.')
    elapsed = monotonic() - started
    row = {'command': argv, 'pid': pid, 'returncode': code, 'seconds': elapsed,
           'owned_family_settled': True,
           'stdout': models.file_row(folder / (label + '.stdout.log'), maximum=MAX_LOG, allow_empty=True),
           'stderr': None}
    stderr = folder / (label + '.stderr.log')
    row['stderr'] = models.file_row(stderr, maximum=MAX_LOG, allow_empty=True)
    save(folder / (label + '.process.json'), row)
    if code != 0:
        raise RuntimeError('Owned HPLT ' + label + ' failed with exit ' + str(code) + '; raw logs retained.')
    return row


def await_server(process, ready, nonce, conversion_sha, folder, *, cancelled=lambda: False):
    deadline = monotonic() + 180
    while True:
        limits(folder, ('server',), cancelled=cancelled)
        if process.poll() is not None:
            raise RuntimeError('The HPLT server exited before binding.')
        if ready.exists():
            models.file_row(ready, maximum=128 * 1024)
            row = models.decode(ready.read_bytes())
            endpoint = row.get('endpoint')
            match = re.fullmatch(r'http://127\.0\.0\.1:([0-9]{1,5})', endpoint or '')
            if (row.get('schema') != 'res09-hplt-owned-server/1' or row.get('status') != 'BOUND'
                    or row.get('family') != models.FAMILY or row.get('pid') != process.pid
                    or row.get('nonce') != nonce or row.get('conversion_sha256') != conversion_sha
                    or match is None or not 1 <= int(match[1]) <= 65535):
                raise ValueError('Readiness is not from this exact bound child.')
            return row
        if monotonic() >= deadline:
            raise TimeoutError('HPLT server readiness exceeded its budget.')
        sleep(.1)


def run(args, *, cancelled=lambda: False):
    if not args.allow_public_models or not args.allow_loopback:
        raise PermissionError('Explicit fixed public-model download and synthetic loopback selection are required.')
    root, identity = admitted_source(args.product, args.source_commit)
    setup = load_setup(root)
    work = setup._external(args.output, new=True)
    if work.is_relative_to(root) or root.is_relative_to(work):
        raise ValueError('Keep source and qualification evidence in separate roots.')
    python = Path(args.runtime_python)
    if not python.is_absolute() or not python.is_file() or '..' in python.parts:
        raise ValueError('Choose the separate locked model-runtime Python executable.')
    work.mkdir(mode=0o700)
    report = {'schema': 'res09-hplt-source-qualification/1', 'status': 'FAIL',
              'source': identity, 'family': models.FAMILY, 'conversion': 'NOT_RUN',
              'application_path': 'NOT_RUN', 'linguistic_quality': 'NOT_REVIEWED',
              'holdout_quality': 'NOT_REVIEWED', 'native_windows': 'NOT_RUN',
              'installed_runtime': 'NOT_RUN'}
    primary = None
    try:
        lock_path = root / 'carr-library/packaging/hplt-qualification/source-lock.json'
        lock, lock_raw = models.load_lock(lock_path)
        save(work / 'invocation.json', {'argv': sys.argv, 'runtime_python': str(python),
            'source': identity, 'source_lock_sha256': models.digest(lock_raw),
            'model_license': lock['license'], 'model_notice': lock['notice']})
        env = environment(work)
        required_space = sum(row['bytes'] for row in lock['assets'].values()) + 2 * models.MAX_CONVERTED + 64 * 1024**2 + RESERVE
        if shutil.disk_usage(work).free < required_space:
            raise OSError('Insufficient space for both retained originals and bounded float32 conversions.')
        assets = models.download_models(work / 'assets', lock, setup, cancelled=cancelled)
        with models.held_inventory(assets, lock['assets'], setup, cancelled=cancelled):
            converted = work / 'converted'
            convert_command = command(python, root, 'res09_hplt_worker.py', 'convert',
                '--assets', assets, '--conversion', converted, '--lock', lock_path)
            report['conversion_process'] = run_command(convert_command, work, 'conversion', 900,
                                                        env=env, cancelled=cancelled)
            conversion_sha = models.file_row(converted / 'conversion.json', maximum=128 * 1024)['sha256']
            converted_files = models.conversion_files(converted, conversion_sha)
            report.update(conversion='COMPLETE', conversion_sha256=conversion_sha)
            with models.held_inventory(converted, converted_files, setup, cancelled=cancelled):
                ready, nonce = work / 'server-ready.json', uuid.uuid4().hex
                server_command = command(python, root, 'res09_hplt_worker.py', 'serve',
                    '--assets', assets, '--conversion', converted, '--lock', lock_path,
                    '--receipt-sha256', conversion_sha, '--ready', ready,
                    '--nonce', nonce, '--trace', work / 'inference-trace.jsonl')
                with owned_process(server_command, work, 'server', env=env, cancelled=cancelled) as server:
                    observed = await_server(server, ready, nonce, conversion_sha, work, cancelled=cancelled)
                    report['server'] = observed
                    probe_command = command(source_client_python(), root,
                        'res09_hplt_runtime_probe.py', '--product', root,
                        '--source-commit', args.source_commit, '--origin', observed['endpoint'],
                        '--output', work / 'probe', '--allow-loopback')
                    report['probe_process'] = run_command(probe_command, work, 'probe', 1800,
                        env=env, cancelled=cancelled, companion=server)
                    probe = models.decode((work / 'probe/runtime-evidence.json').read_bytes())
                    if (probe.get('status') != 'APPLICATION_PATH_PASS'
                            or probe.get('family') != models.FAMILY
                            or len(probe.get('frozen_cases', [])) != 64
                            or len(probe.get('holdout_cases', [])) != 16):
                        raise ValueError('The actual source probe did not complete both fixed inventories.')
                    report.update(application_path='PASS', frozen_cases=64, holdout_cases=16)
                report['owned_server_family_settled'] = True
        report['status'] = 'SOURCE_RUNTIME_PATH_PASS'
    except BaseException as exc:
        primary = exc
        report['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        try:
            _, final_identity = admitted_source(root, args.source_commit)
            if final_identity != identity:
                raise ValueError('Source identity changed during HPLT qualification.')
            report['loaded_product_origins'] = loaded_origins(root)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final HPLT source admission')
            report['status'] = 'FAIL'
        try:
            save(work / 'qualification.json', report)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final HPLT evidence publication')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--runtime-python', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-public-models', action='store_true', required=True)
    parser.add_argument('--allow-loopback', action='store_true', required=True)
    args = parser.parse_args(argv)
    report = run(args)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
