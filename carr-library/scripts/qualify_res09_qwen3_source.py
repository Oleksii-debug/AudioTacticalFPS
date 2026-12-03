"""Source-only qualification of the fixed public Qwen3 Q6_K EN↔UK CPU model.

Download selection is explicit. This script never installs an application or
dependencies, changes a saved provider, uses an account, or certifies language
quality. The native runtime and GGUF are a distinct exact byte-locked public family.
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
import socket
import stat
import struct
import urllib.error
import urllib.request

# -I intentionally excludes the script directory. Only this checked source
# directory is added; the product paths are added after source admission.
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import res09_qwen3_assets as models

PRODUCT_SOURCE = 'f15bdfec2bb12835eef78dd8109bd0c69eb5fb3d'
BOOTSTRAP_SOURCE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
BASE_PRODUCT = 'c7371ebf004449b1cd915dbc6f17ca791fcd345c'
REUSED = {
    'carr-library/packaging/setup_local_model.py': '4368425132eb7ac37d9b7e6fd3889ea1f71b1982',
    'carr-library/scripts/res09_quality_cases.py': '38e65befbed5872258cb8a0da12fa882f98d9a25',
    'carr-library/scripts/res09_local_runtime_probe.py': '48dfc841f65baae52cedc31f51641d00eeddbe2f',
    'carr-library/scripts/res09_qwen_runtime_probe.py': '6ca3c1403d68b1f7fd70a6562dd9822ba28b6bef',
}
EXECUTABLE = ('src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')
MAX_LOG = 4 * 1024**2
MAX_EVIDENCE_FILE = 4 * 1024**2
MAX_EVIDENCE_TOTAL = 24 * 1024**2
MAX_EVIDENCE_FILES = 1024
TOTAL_SECONDS = 7200
START_SECONDS = 300
PROBE_SECONDS = 5400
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
        raise ValueError('The qualified product implementation differs from the fixed Qwen3 qualification source.')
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
    spec = importlib.util.spec_from_file_location('res09_qwen3_fixed_setup', path)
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
def owned_process(argv, folder, label, *, env, cancelled=lambda: False, record=None):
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
        if record is not None:
            record.update(command=list(argv), pid=process.pid, owned_family_settled=False)
        yield process
    except BaseException as exc:
        primary = exc
    finally:
        if isinstance(primary, AudioCleanupPending):
            settle_pending(primary)
        if process is not None:
            try:
                if stop_owned_process(process) is not True:
                    raise RuntimeError('Owned family cleanup did not confirm settlement.')
                if record is not None:
                    record['owned_family_settled'] = True
            except AudioCleanupPending as exc:
                settle_pending(exc)
                if record is not None:
                    record['owned_family_settled'] = True
                primary = models.retain(primary, exc, 'Owned Qwen3 process cleanup')
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Owned Qwen3 process cleanup')
        for stream in reversed(streams):
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Qwen3 log durability')
            try:
                stream.close()
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Qwen3 log cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def limits(folder, labels, *, cancelled=lambda: False):
    models.check_cancel(cancelled)
    if shutil.disk_usage(folder).free < RESERVE:
        raise OSError('Qwen3 qualification exhausted its disk reserve.')
    for label in labels:
        for suffix in ('.stdout.log', '.stderr.log'):
            path = folder / (label + suffix)
            if path.exists() and path.stat().st_size > MAX_LOG:
                raise RuntimeError('Owned process log exceeded its byte allowance.')


def run_command(argv, folder, label, seconds, *, env, cancelled=lambda: False,
                companion=None):
    started, primary = monotonic(), None
    row = {'command': list(argv), 'pid': None, 'returncode': None,
           'owned_family_settled': False, 'status': 'FAIL'}
    try:
        with owned_process(argv, folder, label, env=env, cancelled=cancelled, record=row) as process:
            while process.poll() is None:
                limits(folder, (label, 'server') if companion is not None else (label,), cancelled=cancelled)
                if companion is not None and companion.poll() is not None:
                    raise RuntimeError('The exact owned Qwen3 server exited during the probe.')
                if monotonic() - started > seconds:
                    raise TimeoutError('Owned Qwen3 ' + label + ' exceeded its execution budget.')
                sleep(.1)
            limits(folder, (label,), cancelled=cancelled)
            row['returncode'] = process.returncode
            if companion is not None and companion.poll() is not None:
                raise RuntimeError('The owned Qwen3 server stopped before the probe completed.')
            if process.returncode != 0:
                raise RuntimeError('Owned Qwen3 ' + label + ' failed with exit '
                                   + str(process.returncode) + '; raw logs retained.')
        row['status'] = 'PASS'
    except BaseException as exc:
        primary = exc
    finally:
        try:
            row['seconds'] = monotonic() - started
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Owned command elapsed time')
        for kind in ('stdout', 'stderr'):
            try:
                path = folder / (label + '.' + kind + '.log')
                row[kind] = models.file_row(path, maximum=MAX_LOG, allow_empty=True) if path.exists() else None
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Owned command ' + kind + ' evidence')
        if primary is not None:
            row['status'] = 'FAIL'
            row['error'] = type(primary).__name__ + ': ' + str(primary)
        try:
            save(folder / (label + '.process.json'), row)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Owned command receipt')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return row


@contextmanager
def reserve_endpoint():
    """Never adopt, stop or relabel an existing service on the selected port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            reservation.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            reservation.bind((models.HOST, models.PORT))
        except OSError as exc:
            raise RuntimeError('The explicit Qwen3 port is already occupied.') from exc
        yield reservation


def server_command(executable, inputs):
    return [str(executable), '--model', str(inputs / 'models' / models.MODEL_NAME),
        '--alias', models.FAMILY, '--host', models.HOST, '--port', str(models.PORT),
        '--ctx-size', '4096', '--parallel', '1', '--threads', '2', '--threads-batch', '2',
        '--n-gpu-layers', '0', '--chat-template', 'chatml', '--no-webui',
        '--override-tensor', '.*=CPU', '--batch-size', '128', '--ubatch-size', '64',
        '--no-warmup', '--no-context-shift']


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('The owned native Qwen3 server redirected readiness.')


def bounded_read(path, maximum=MAX_EVIDENCE_FILE):
    with Path(path).open('rb') as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError('Qualification evidence exceeded its fixed allowance.')
    return raw


def owns_bound_log(folder):
    expected = ('HTTP server is listening, hostname: ' + models.HOST
                + ', port: ' + str(models.PORT) + ',').encode('ascii')
    return any(expected in bounded_read(folder / ('server.' + kind + '.log'), MAX_LOG)
               for kind in ('stdout', 'stderr'))


def ready_response():
    from carr_library.assistant import translation_qwen3
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(models.ORIGIN + '/health', timeout=1) as response:
        if response.status != 200:
            raise ValueError('The owned server returned an incompatible health status.')
        health = response.read(models.MAX_SMALL + 1)
    if len(health) > models.MAX_SMALL or models.decode(health) != {'status': 'ok'}:
        raise ValueError('The owned server health declaration changed.')
    with opener.open(models.ORIGIN + '/v1/models', timeout=1) as response:
        if response.status != 200:
            raise ValueError('The owned server returned an incompatible model status.')
        raw = response.read(models.MAX_SMALL + 1)
    if len(raw) > models.MAX_SMALL:
        raise ValueError('The owned server model declaration is oversized.')
    translation_qwen3.response(raw, operation='languages')
    return {'health_sha256': models.digest(health), 'models_sha256': models.digest(raw),
            'health': models.decode(health), 'models': models.decode(raw)}


def await_server(server, folder, *, cancelled=lambda: False):
    started = monotonic()
    while True:
        limits(folder, ('server',), cancelled=cancelled)
        if server.poll() is not None:
            raise RuntimeError('The owned native Qwen3 server exited before readiness.')
        if monotonic() - started >= START_SECONDS:
            raise TimeoutError('The owned Qwen3 server exceeded its readiness budget.')
        # This fixed direct native executable must report successful bind on
        # its retained stdout/stderr before any HTTP lookup is attempted.
        if owns_bound_log(folder):
            try:
                observed = ready_response()
            except urllib.error.HTTPError as exc:
                if exc.code != 503:  # The fixed runtime loads after listening.
                    raise
            except (urllib.error.URLError, TimeoutError):
                pass
            else:
                if server.poll() is not None:
                    raise RuntimeError('The owned Qwen3 server exited during readiness.')
                return dict(observed, endpoint=models.ORIGIN, leader_pid=server.pid,
                    executable_launch='direct-native-no-interpreter-wrapper',
                    listening_observed_in_owned_log=True, api_weight_attestation=False)
        sleep(.1)


def runtime_contract(root, lock):
    from carr_library.assistant import translation_qwen3 as wire
    if (wire.MODEL != models.FAMILY or wire.PROTOCOL != lock['prompt']['protocol']
            or wire.ASSISTANT_PREFIX != lock['prompt']['assistant_prefix']
            or wire.SAMPLING != lock['sampling']):
        raise ValueError('The product wire differs from the independently pinned qualification contract.')
    loaded_origins(root)


def collect_evidence(folder):
    """Only bounded public text/JSON outputs; no model, binary or application DB."""
    expected = {}
    for name in ('invocation.json', 'qualification.json', 'probe.process.json',
                 'probe.stdout.log', 'probe.stderr.log', 'server.stdout.log', 'server.stderr.log'):
        path = folder / name
        if path.exists():
            expected[name] = models.file_row(path, maximum=MAX_EVIDENCE_FILE, allow_empty=True)
    probe = folder / 'probe'
    if probe.exists():
        count = 0
        for parent, directories, files in os.walk(probe, followlinks=False):
            count += len(directories) + len(files)
            if count > MAX_EVIDENCE_FILES:
                raise ValueError('Public evidence exceeds its path allowance.')
            for name in directories:
                path = Path(parent) / name
                info = path.lstat()
                if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                    raise ValueError('A public evidence directory became an alias.')
            for name in files:
                path = Path(parent) / name
                if path.suffix not in ('.json', '.txt', '.md'):
                    raise ValueError('An unexpected nontext result entered public evidence.')
                expected[path.relative_to(folder).as_posix()] = models.file_row(
                    path, maximum=MAX_EVIDENCE_FILE, allow_empty=True)
    if sum(row['bytes'] for row in expected.values()) > MAX_EVIDENCE_TOTAL:
        raise ValueError('Public evidence exceeds its total byte allowance.')
    return expected


def emit_original_pairs(folder, report):
    path = folder / 'probe.stdout.log'
    if not path.exists():
        return {'frozen': 0, 'holdout': 0}
    rows = {'PUBLIC_QUALITY_PAIR': [], 'PUBLIC_HOLDOUT_PAIR': []}
    for raw in bounded_read(path, MAX_LOG).splitlines(keepends=True):
        for label, values in rows.items():
            prefix = (label + ' ').encode('ascii')
            if raw.startswith(prefix):
                if not raw.endswith(b'\n'):
                    raise ValueError('An original public model-output frame is incomplete.')
                value = models.decode(raw[len(prefix):])
                values.append(value)
                # Emit the exact original frame, without reserializing its JSON.
                sys.stdout.write(raw.decode('utf-8'))
                sys.stdout.flush()
                break
    if report.get('application_path') == 'PASS':
        probe = models.decode(bounded_read(folder / 'probe/runtime-evidence.json'))
        if rows['PUBLIC_QUALITY_PAIR'] != probe['frozen_cases'] or rows['PUBLIC_HOLDOUT_PAIR'] != probe['holdout_cases']:
            raise ValueError('Original output frames differ from actual retained probe results.')
        for label, prefix, count in (('PUBLIC_QUALITY_PAIR', 'Q', 32), ('PUBLIC_HOLDOUT_PAIR', 'H', 8)):
            expected = {(direction, prefix + str(n).zfill(3))
                        for direction in ('en-uk', 'uk-en') for n in range(1, count + 1)}
            actual = [(r.get('direction'), r.get('id')) for r in rows[label]]
            if len(actual) != len(expected) or set(actual) != expected:
                raise ValueError('An original public case was repeated or omitted.')
            for row in rows[label]:
                if (row['source_sha256'] != models.digest(row['source'].encode('utf-8'))
                        or row['derivative_sha256'] != models.digest(row['derivative'].encode('utf-8'))):
                    raise ValueError('An original public output hash changed.')
    return {'frozen': len(rows['PUBLIC_QUALITY_PAIR']), 'holdout': len(rows['PUBLIC_HOLDOUT_PAIR'])}


def run(args, *, cancelled=lambda: False):
    if not args.allow_public_models or not args.allow_loopback:
        raise PermissionError('Explicit fixed public-model download and synthetic loopback selection are required.')
    root, identity = admitted_source(args.product, args.source_commit)
    setup = load_setup(root)
    setup._windows()  # The source client and native runtime have one exact platform.
    work = setup._external(args.output, new=True)
    if work.is_relative_to(root) or root.is_relative_to(work):
        raise ValueError('Keep source and qualification evidence in separate roots.')
    work.mkdir(mode=0o700)
    started = monotonic()
    def bounded_cancelled():
        if cancelled():
            return True
        if monotonic() - started > TOTAL_SECONDS:
            raise TimeoutError('The complete public Qwen3 qualification exceeded its finite budget.')
        return False
    report = {'schema': 'res09-qwen3-source-qualification/1', 'status': 'FAIL',
              'source': identity, 'family': models.FAMILY, 'quality_acceptance': 'NOT_ACCEPTED',
              'application_path': 'NOT_RUN', 'linguistic_quality': 'NOT_REVIEWED',
              'holdout_scope': 'Same fixed sixteen HPLT holdout pairs; previously reviewed, not fresh.',
              'installed_runtime': 'NOT_RUN', 'provider_registration': 'NOT_RUN'}
    primary = None
    try:
        lock, raw = models.load_lock(root)
        runtime_contract(root, lock)
        report['source_lock_sha256'] = models.digest(raw)
        report['runtime'] = {'release': lock['runtime']['release'],
            'source_commit': lock['runtime']['revision'],
            'archive': lock['runtime']['archive'], 'files': lock['runtime']['files']}
        report['model'] = lock['model']
        report['notices'] = lock['notices']
        report['prompt'] = lock['prompt']
        report['sampling'] = lock['sampling']
        interpreter = {'executable': str(source_client_python()), 'version': sys.version,
            'platform': sys.platform, 'bits': struct.calcsize('P') * 8,
            'executable_bytes': models.file_row(Path(sys.executable).resolve(strict=True), maximum=64 * 1024**2)}
        report['source_interpreter'] = interpreter
        save(work / 'invocation.json', {'argv': sys.argv, 'source': identity,
            'source_interpreter': interpreter, 'source_lock_sha256': models.digest(raw),
            'model_license': lock['model']['license'], 'endpoint': models.ORIGIN,
            'total_seconds': TOTAL_SECONDS, 'readiness_seconds': START_SECONDS,
            'probe_seconds': PROBE_SECONDS})
        with reserve_endpoint() as reservation:
            assets = work / 'assets'
            expected = models.download_assets(assets, setup, lock, product=root,
                                               cancelled=bounded_cancelled)
            with models.held_inventory(assets, expected, setup, cancelled=bounded_cancelled) as readers:
                native = work / 'native'
                native.mkdir(mode=0o700)
                setup._unpack(readers['runtime/' + lock['runtime']['archive']['name']],
                              native, lock, bounded_cancelled)
                with models.held_inventory(native, lock['runtime']['files'], setup,
                                           cancelled=bounded_cancelled):
                    argv = server_command(native / 'llama-server.exe', assets)
                    report['server_process'] = {}
                    reservation.close()
                    with owned_process(argv, work, 'server', env=setup._environment(native, work),
                                       cancelled=bounded_cancelled, record=report['server_process']) as server:
                        report['server'] = await_server(server, work, cancelled=bounded_cancelled)
                        probe = command(source_client_python(), root, 'res09_qwen3_runtime_probe.py',
                            '--product', root, '--source-commit', args.source_commit,
                            '--origin', models.ORIGIN, '--output', work / 'probe', '--allow-loopback')
                        report['probe_process'] = run_command(probe, work, 'probe', PROBE_SECONDS,
                            env=environment(work), cancelled=bounded_cancelled, companion=server)
                        observed = models.decode(bounded_read(work / 'probe/runtime-evidence.json'))
                        if (observed.get('status') != 'APPLICATION_PATH_PASS'
                                or observed.get('family') != models.FAMILY
                                or observed.get('source_commit') != args.source_commit
                                or len(observed.get('frozen_cases', [])) != 64
                                or len(observed.get('holdout_cases', [])) != 16):
                            raise ValueError('The real application did not complete both immutable inventories.')
                        report.update(application_path='PASS', frozen_cases=64, holdout_cases=16)
            report['retained_inputs_reverified_after_family_settlement'] = True
        report['status'] = 'SOURCE_RUNTIME_PATH_PASS'
    except BaseException as exc:
        primary = exc
        report['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        try:
            _, final_identity = admitted_source(root, args.source_commit)
            if final_identity != identity:
                raise ValueError('Source identity changed during Qwen3 qualification.')
            report['loaded_product_origins'] = loaded_origins(root)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final Qwen3 source admission')
            report['status'] = 'FAIL'
        try:
            report['original_pair_frames'] = emit_original_pairs(work, report)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Original Qwen3 output frames')
            report['status'] = 'FAIL'
        evidence = {}
        try:
            evidence = collect_evidence(work)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Public Qwen3 evidence inventory')
        if primary is not None:
            report['status'] = 'FAIL'
            report['error'] = type(primary).__name__ + ': ' + str(primary)
            report['secondary_errors'] = list(getattr(primary, '__notes__', ()))
        try:
            save(work / 'qualification.json', report)
            evidence['qualification.json'] = models.file_row(work / 'qualification.json',
                                                             maximum=MAX_EVIDENCE_FILE)
            provenance = {'qualification': report, 'files': evidence}
            save(work / 'provenance.json', provenance)
            print('QWEN3_QUALIFIED_SOURCE_PROVENANCE ' + json.dumps(provenance, ensure_ascii=True), flush=True)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final Qwen3 evidence publication')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-public-models', action='store_true', required=True)
    parser.add_argument('--allow-loopback', action='store_true', required=True)
    args = parser.parse_args(argv)
    report = run(args)
    print(json.dumps({'status': report['status'], 'quality_acceptance': 'NOT_ACCEPTED',
                      'frozen_cases': 64, 'holdout_cases': 16}, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
