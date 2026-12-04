"""Source-only qualification of the fixed public Hy-MT3 7B Q8_0 EN↔UK CPU model.

Download selection is explicit. This script never installs an application or
dependencies, changes a saved provider, uses an account, or certifies language
quality. The native runtime and GGUF are a distinct exact byte-locked public family.
"""
from __future__ import annotations

import argparse
import base64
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
import res09_hymt3_assets as models
import res09_hymt3_protocol as wire
import res09_hymt3_model as gguf

PRODUCT_SOURCE = '832bfac916a5b0eb40007cdb0031b9f9670eab10'
BOOTSTRAP_SOURCE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
BASE_PRODUCT = '75ffb29717a42551e1d248a17be595ac572446fc'
REUSED = {
    'carr-library/scripts/ci_check.py': '426cb9191f1a84710b2c0a5d4ddcad3766617e61',
    'carr-library/packaging/setup_local_model.py': '4368425132eb7ac37d9b7e6fd3889ea1f71b1982',
    'carr-library/scripts/res09_quality_cases.py': '38e65befbed5872258cb8a0da12fa882f98d9a25',
    'carr-library/src/carr_library/audio/capture_process.py': 'ab51ef39e38ef55577d4c631ef22f66b0cff67f8',
    'carr-library/scripts/res09_hplt_holdout.json': '2062a6b23edb2fb83cb5b75413ceeb422468dd7b',
}
EXECUTABLE = ('src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')
MAX_LOG = 4 * 1024**2
MAX_EVIDENCE_FILE = 4 * 1024**2
MAX_EVIDENCE_TOTAL = 64 * 1024**2
MAX_EVIDENCE_FILES = 2048
EVIDENCE_AUTHORITY_PREFIX = 'HYMT3_NATIVE_EVIDENCE_AUTHORITY '
TOTAL_SECONDS = 14400
START_SECONDS = 600
PROBE_SECONDS = 10800
RESERVE = 256 * 1024**2

BOOTSTRAP = (
    "import pathlib,runpy,sys;"
    "p=pathlib.Path(sys.argv[1]);s=pathlib.Path(sys.argv[2]);"
    "sys.path[:0]=[str(p/'carr-library/src'),str(p/'carr-library'),str(p/'carr-library/scripts')];"
    "sys.argv=sys.argv[2:];runpy.run_path(str(s),run_name='__main__')"
)


def save(path, value):
    raw = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8') + b'\n'
    models._write_notice(Path(path), raw)


# The existing source-only reader guard (blob4b0fde887ddb828b15625efe98871f0252ea2ca2)
# is on a separate qualification lineage. Reuse its exact Git/origin boundary
# here without depending on that absent sibling script or importing its engine.
def git(root, *arguments):
    tool = shutil.which('git')
    if tool is None or not Path(tool).is_absolute() or not Path(tool).is_file():
        raise ValueError('The absolute existing source identity tool is unavailable.')
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith('GIT_') and key.upper() not in
           ('GITHUB_TOKEN', 'GH_TOKEN', 'GH_READ_TOKEN', 'ACTIONS_RUNTIME_TOKEN')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0',
        GIT_OPTIONAL_LOCKS='0', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    result = subprocess.run([tool, '--no-replace-objects', '-c', 'core.fsmonitor=false',
        '-C', str(root), *arguments], env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=True)
    if len(result.stdout) > 8 * 1024**2 or len(result.stderr) > 1024**2:
        raise ValueError('The source identity response exceeds its bound.')
    return result.stdout.decode('utf-8', errors='strict').strip()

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
    if any(list(metadata.distributions(name=name)) for name in ('universal-research-library', 'carr-library')):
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
        raise ValueError('The qualified product implementation differs from the fixed Hy-MT3 qualification source.')
    for relative, expected in REUSED.items():
        if git(root, 'rev-parse', 'HEAD:' + relative) != expected:
            raise ValueError('A reused qualification/setup component changed: ' + relative)
        checked_source(root, root / relative)
    for path in (Path(__file__), Path(models.__file__), Path(wire.__file__), Path(gguf.__file__), Path(gguf.inert.__file__),
                 root / 'carr-library/scripts/res09_hymt3_runtime_probe.py',
                 root / 'carr-library/scripts/res09_translategemma_holdout.json',
                 root / models.RECIPE_INPUT):
        checked_source(root, path)
    lock, _ = models.load_lock(root)
    checked_source(root, root / 'carr-library/packaging/hymt3-qualification/source-lock.json')
    for name in lock['originals']:
        checked_source(root, root / 'carr-library/packaging/hymt3-qualification/originals' / name)
    if SCRIPTS != root / 'carr-library/scripts':
        raise ValueError('The controller is outside the selected exact checkout.')
    result['application_source_tree'] = PRODUCT_SOURCE
    result['base_product'] = BASE_PRODUCT
    return root, result


def load_setup(root):
    for path in (root / 'carr-library/src', root / 'carr-library'):
        sys.path.insert(0, str(path))
    path = root / 'carr-library/packaging/setup_local_model.py'
    spec = importlib.util.spec_from_file_location('res09_hymt3_fixed_setup', path)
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


def probe_command(root, source_commit, metadata_path, metadata_sha256, output, recipe_id):
    wire.sampling_for(recipe_id)
    return command(source_client_python(), root, 'res09_hymt3_runtime_probe.py',
        '--product', root, '--source-commit', source_commit,
        '--origin', models.ORIGIN, '--metadata', metadata_path,
        '--metadata-sha256', metadata_sha256, '--output', output,
        '--allow-loopback', '--recipe', recipe_id)


def environment(work):
    from carr_library.audio.capture_process import native_audio_environment
    allowed = {'systemroot', 'systemdrive', 'comspec', 'windir', 'path',
               'pathext', 'lang', 'lc_all'}
    result = native_audio_environment({key: value for key, value in os.environ.items()
                                       if key.casefold() in allowed})
    # No credentials, remote proxy, alternate Python path or preload survives.
    result.update(TMPDIR=str(work), TEMP=str(work), TMP=str(work),
                  HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                  OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1')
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
            # Every predicate remains inside the retained-primary boundary.
            # Neither a second interrupt nor a transient native cleanup error
            # may unwind live input/log readers.
            while True:
                try:
                    if getattr(process, '_carr_family_quiescent', False) is True:
                        break
                    if stop_owned_process(process) is not True:
                        raise RuntimeError('Owned family cleanup did not confirm settlement.')
                    if getattr(process, '_carr_family_quiescent', False) is not True:
                        raise RuntimeError('The exact native process lacks positive family settlement.')
                except AudioCleanupPending as exc:
                    settle_pending(exc)
                    primary = models.retain(primary, exc, 'Owned Hy-MT3 pending process cleanup')
                except BaseException as exc:
                    primary = models.retain(primary, exc, 'Owned Hy-MT3 process cleanup')
            if record is not None:
                try:
                    record['owned_family_settled'] = True
                except BaseException as exc:
                    primary = models.retain(primary, exc, 'Owned family settlement receipt')
        for stream in reversed(streams):
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Hy-MT3 log durability')
            try:
                stream.close()
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Hy-MT3 log cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def limits(folder, labels, *, cancelled=lambda: False):
    models.check_cancel(cancelled)
    if shutil.disk_usage(folder).free < RESERVE:
        raise OSError('Hy-MT3 qualification exhausted its disk reserve.')
    for label in labels:
        for suffix in ('.stdout.log', '.stderr.log'):
            path = folder / (label + suffix)
            if path.exists() and path.stat().st_size > MAX_LOG:
                raise RuntimeError('Owned process log exceeded its byte allowance.')


def run_command(argv, folder, label, seconds, *, env, cancelled=lambda: False,
                companion=None, record=None):
    if record is not None and (type(record) is not dict or record):
        raise ValueError('The retained owned-command record must be one fresh empty dictionary.')
    started, primary = monotonic(), None
    row = {} if record is None else record
    row.update(command=list(argv), pid=None, returncode=None,
               owned_family_settled=False, status='FAIL')
    try:
        with owned_process(argv, folder, label, env=env, cancelled=cancelled, record=row) as process:
            while True:
                code = process.poll()
                if code is not None:
                    row['returncode'] = code
                    if code != 0:
                        raise RuntimeError('Owned Hy-MT3 ' + label + ' failed with exit '
                                           + str(code) + '; raw logs retained.')
                    limits(folder, (label,), cancelled=cancelled)
                    if companion is not None and companion.poll() is not None:
                        raise RuntimeError('The owned Hy-MT3 server stopped before the probe completed.')
                    break
                limits(folder, (label, 'server') if companion is not None else (label,), cancelled=cancelled)
                if companion is not None and companion.poll() is not None:
                    raise RuntimeError('The exact owned Hy-MT3 server exited during the probe.')
                if monotonic() - started > seconds:
                    raise TimeoutError('Owned Hy-MT3 ' + label + ' exceeded its execution budget.')
                sleep(.1)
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
            row['error'] = models.error_text(primary)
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
            raise RuntimeError('The explicit Hy-MT3 port is already occupied.') from exc
        yield reservation


def server_command(executable, inputs, token_plan):
    # /completion consumes the already-admitted full integer vector. No chat
    # endpoint or Gemma template is selected. Empty native warmup remains on.
    overrides = token_plan.get('argv_overrides')
    if overrides != [gguf.EOM_OVERRIDE]:
        raise ValueError('The fixed absent-EOM mapping is missing or contains an unreviewed override.')
    return [str(executable), '--model', str(inputs / 'models' / models.MODEL_NAME),
        '--alias', models.FAMILY, '--host', models.HOST, '--port', str(models.PORT),
        '--ctx-size', '2048', '--parallel', '1', '--threads', '2', '--threads-batch', '2',
        '--n-gpu-layers', '0', '--no-webui', '--override-tensor', '.*=CPU',
        '--batch-size', '128', '--ubatch-size', '64', '--no-context-shift',
        '--log-prefix', '--log-timestamps', '--log-verbosity', '1',
        *[argument for value in overrides for argument in ('--override-kv', value)]]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('The owned native Hy-MT3 server redirected readiness.')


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


def ready_response(folder):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    originals = {}
    for route, name in (('/health', 'health'), ('/v1/models', 'models')):
        response, primary, raw = None, None, b''
        try:
            response = opener.open(models.ORIGIN + route, timeout=1)
            if response.status != 200 or response.geturl() != models.ORIGIN + route:
                raise ValueError('The owned server returned an incompatible readiness response.')
            raw = response.read(models.MAX_SMALL + 1)
            if len(raw) > models.MAX_SMALL:
                raise ValueError('The owned native readiness declaration exceeds its bound.')
        except BaseException as exc:
            primary = exc
            if isinstance(exc, urllib.error.HTTPError):
                response = exc
        finally:
            if response is not None:
                try:
                    response.close()
                except BaseException as exc:
                    primary = models.retain(primary, exc, 'Owned readiness response close')
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)
        originals[name] = raw
    if models.decode(originals['health']) != {'status': 'ok'}:
        raise ValueError('The owned server health declaration changed.')
    wire.model_declaration(originals['models'])
    for name, raw in originals.items():
        models._write_notice(folder / (name + '.response.json'), raw)
    return {'health_sha256': models.digest(originals['health']),
            'models_sha256': models.digest(originals['models']),
            'health': models.decode(originals['health']), 'models': models.decode(originals['models'])}


def native_token_snapshot(folder, token_plan, output):
    # Both inputs are actual owned-process logs; the retained combined snapshot
    # is data, with an explicit separator and each independent original hash.
    raw_stderr = bounded_read(folder / 'server.stderr.log', MAX_LOG)
    raw_stdout = bounded_read(folder / 'server.stdout.log', MAX_LOG)
    raw = raw_stderr + b'\n' + raw_stdout
    observed = gguf.loaded_tokens(raw, token_plan)
    stderr_path, stdout_path = output.with_suffix('.stderr.log'), output.with_suffix('.stdout.log')
    models._write_notice(stderr_path, raw_stderr)
    models._write_notice(stdout_path, raw_stdout)
    return dict(observed, snapshot_files=[stderr_path.name, stdout_path.name],
        combined_snapshot_separator='one LF between original stderr and stdout',
        stderr=dict(bytes=len(raw_stderr), sha256=models.digest(raw_stderr)),
        stdout=dict(bytes=len(raw_stdout), sha256=models.digest(raw_stdout)))


def await_server(server, folder, token_plan, *, cancelled=lambda: False):
    started = monotonic()
    readiness = folder / 'readiness'
    readiness.mkdir(mode=0o700)
    while True:
        limits(folder, ('server',), cancelled=cancelled)
        if server.poll() is not None:
            raise RuntimeError('The owned native Hy-MT3 server exited before readiness.')
        if monotonic() - started >= START_SECONDS:
            raise TimeoutError('The owned Hy-MT3 server exceeded its readiness budget.')
        if owns_bound_log(folder):
            try:
                observed = ready_response(readiness)
            except urllib.error.HTTPError as exc:
                if exc.code != 503:
                    raise
            except (urllib.error.URLError, TimeoutError):
                pass
            else:
                # A loaded print_info witness, not the pre-override raw dump,
                # must agree before the first /tokenize or /completion request.
                loaded = native_token_snapshot(folder, token_plan, readiness / 'loaded-tokens.log')
                if server.poll() is not None:
                    raise RuntimeError('The owned Hy-MT3 server exited during readiness.')
                return dict(observed, endpoint=models.ORIGIN, leader_pid=server.pid,
                    executable_launch='direct-native-no-interpreter-wrapper',
                    listening_observed_in_owned_log=True, api_weight_attestation=False,
                    effective_loaded_tokens=loaded)
        sleep(.1)

def runtime_contract(root, lock, *, recipe_id=wire.BASELINE_RECIPE):
    if (wire.FAMILY != models.FAMILY or wire.PROTOCOL != lock['prompt']['protocol']
            or wire.SAMPLING != lock['sampling']
            or (wire.CONTEXT_TOKENS, wire.MAX_INPUT_TOKENS, wire.MAX_OUTPUT_TOKENS)
               != (lock['limits']['context_tokens'], lock['limits']['max_input_tokens'],
                   lock['limits']['max_output_tokens'])):
        raise ValueError('The prospective protocol differs from its immutable fixed source lock.')
    fresh = bounded_read(root / 'carr-library/scripts/res09_translategemma_holdout.json')
    if models.digest(fresh) != lock['corpus']['fresh16_sha256']:
        raise ValueError('The independently frozen fresh holdout changed.')
    loaded_origins(root)
    return models.load_recipe(root, recipe_id)


def collect_evidence(folder, lock):
    """Bounded original public HTTP/text/metadata only, never weights or binaries."""
    expected = {}
    for name in ('invocation.json', 'evaluation-recipe-input.json', 'qualification.json', 'probe.process.json',
                 'probe.stdout.log', 'probe.stderr.log', 'server.stdout.log', 'server.stderr.log'):
        path = folder / name
        if path.exists():
            expected[name] = models.file_row(path, maximum=MAX_EVIDENCE_FILE, allow_empty=True)
    count = 0
    for relative in ('probe', 'metadata', 'readiness', 'assets/originals'):
        base = folder / relative
        if not base.exists():
            continue
        for parent, directories, files in os.walk(base, followlinks=False):
            count += len(directories) + len(files)
            if count > MAX_EVIDENCE_FILES:
                raise ValueError('Public evidence exceeds its finite path allowance.')
            for name in directories:
                info = (Path(parent) / name).lstat()
                if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                    raise ValueError('A public evidence directory became an alias.')
            for name in files:
                path = Path(parent) / name
                name_in_work = path.relative_to(folder).as_posix()
                fixed_original = name_in_work in {
                    'assets/originals/' + name for name in lock['originals']}
                if path.suffix not in ('.json', '.txt', '.md', '.log') and not fixed_original:
                    raise ValueError('An unexpected result entered public evidence.')
                expected[path.relative_to(folder).as_posix()] = models.file_row(
                    path, maximum=MAX_EVIDENCE_FILE, allow_empty=True)
    if sum(row['bytes'] for row in expected.values()) > MAX_EVIDENCE_TOTAL:
        raise ValueError('Public evidence exceeds its total byte allowance.')
    return expected


def emit_original_pairs(folder, report, *, emit=True):
    from res09_hymt3_runtime_probe import inventory
    path = folder / 'probe.stdout.log'
    if not path.exists():
        return {'frozen64': 0, 'previous16': 0, 'fresh16': 0}
    originals = inventory(SCRIPTS)
    expected = {(r['direction'], r['id']): r for r in originals}
    rows, seen = [], set()
    prefix = b'HYMT3_ORIGINAL_PAIR '
    for raw in bounded_read(path, MAX_LOG).splitlines(keepends=True):
        if not raw.startswith(prefix):
            continue
        if not raw.endswith(b'\n'):
            raise ValueError('An original model-output frame is incomplete.')
        row = wire.decode(raw[len(prefix):])
        key = (row.get('direction'), row.get('id'))
        if key not in expected or key in seen:
            raise ValueError('An original case is repeated or outside the fixed inventory.')
        seen.add(key)
        original = expected[key]
        if any(row.get(field) != original[field] for field in original):
            raise ValueError('An original source/reference/checklist changed after the model request.')
        selected_recipe = report.get('evaluation_recipe')
        if selected_recipe is not None and (row.get('recipe_id') != selected_recipe['id']
                or row.get('requested_sampling') != selected_recipe['sampling']):
            raise ValueError('An original output pair lost its selected evaluation recipe.')
        if row['source_sha256'] != wire.digest(row['source'].encode('utf-8')):
            raise ValueError('An original source hash changed.')
        output = row['derivative']
        if ((output is None and row['derivative_sha256'] is not None)
                or (output is not None and (type(output) is not str
                    or row['derivative_sha256'] != wire.digest(output.encode('utf-8'))))):
            raise ValueError('An original output hash changed.')
        rows.append(row)
        if emit:
            sys.stdout.write(raw.decode('utf-8'))
            sys.stdout.flush()
    receipt = folder / 'probe/runtime-evidence.json'
    if receipt.exists():
        saved = wire.decode(bounded_read(receipt))
        if report.get('evaluation_recipe') is not None and (
                saved.get('evaluation_recipe') != report['evaluation_recipe']):
            raise ValueError('The original probe receipt lost its selected evaluation recipe.')
        if rows != saved['cases']:
            raise ValueError('Printed original pairs differ from the retained complete probe receipt.')
    if report.get('native_protocol') == 'PASS' and len(rows) != 96:
        raise ValueError('A successful native path omitted an original case.')
    return {scope: sum(r['scope'] == scope for r in rows)
            for scope in ('frozen64', 'previous16', 'fresh16')}



def emit_frame(value):
    text = 'RES09_HYMT3_NATIVE_ORIGINAL ' + json.dumps(value, ensure_ascii=True,
        sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n'
    if len(text.encode('ascii')) > 16384 or sys.stdout.write(text) != len(text):
        raise OSError('An original native-evidence frame was not written within its bound.')
    sys.stdout.flush()


def emit_original_evidence(folder, provenance, *, provenance_row=None):
    """Frame all admitted small original evidence, after both families settle."""
    from carr_library.audio.jobs import verified_reader
    expected = dict(provenance['files'])
    if provenance_row is not None:
        # The parent pins the already closed original publication, rather than
        # accepting a replacement provenance observed during later framing.
        expected['provenance.json'] = provenance_row
    elif (folder / 'provenance.json').exists():
        expected['provenance.json'] = models.file_row(folder / 'provenance.json',
                                                       maximum=MAX_EVIDENCE_FILE)
    if len(expected) > MAX_EVIDENCE_FILES or sum(row['bytes'] for row in expected.values()) > MAX_EVIDENCE_TOTAL:
        raise ValueError('The complete original evidence exceeds its unchanged finite allowance.')
    first = None
    for name, row in sorted(expected.items()):
        primary, held, stream = None, None, None
        try:
            held = verified_reader(folder / name)
            stream = held.__enter__()
            raw = stream.read(MAX_EVIDENCE_FILE + 1)
            if len(raw) != row['bytes'] or models.digest(raw) != row['sha256']:
                raise ValueError('An original native result changed before primary framing.')
            identity = dict(path=name, **row, chunks=(len(raw) + 6143) // 6144)
            emit_frame(dict(kind='file', **identity))
            for index, offset in enumerate(range(0, len(raw), 6144)):
                emit_frame(dict(kind='data', path=name, index=index,
                    base64=base64.b64encode(raw[offset:offset + 6144]).decode('ascii')))
        except BaseException as exc:
            primary = exc
        finally:
            if stream is not None:
                try:
                    held.__exit__(None, None, None)
                except BaseException as exc:
                    primary = models.retain(primary, exc, 'Original evidence reader close')
        if primary is not None:
            first = models.retain(first, primary, 'Another original file framing failure')
            continue
        try:
            emit_frame(dict(kind='complete', **identity))
        except BaseException as exc:
            first = models.retain(first, exc, 'Original file completion frame')
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    emit_frame(dict(kind='evidence-complete', files=len(expected),
        status=provenance['qualification']['status'], quality='NOT_ACCEPTED',
        source=provenance['qualification']['source']))


def evidence_authority(folder, provenance):
    """Bind the exact closed provenance without printing its original files."""
    from carr_library.audio.jobs import verified_reader
    expected = dict(provenance['files'])
    if 'provenance.json' in expected:
        raise ValueError('The provenance cannot include itself in its original file inventory.')
    for row in expected.values():
        if (type(row) is not dict or set(row) != {'bytes', 'sha256'}
                or type(row['bytes']) is not int or not 0 <= row['bytes'] <= MAX_EVIDENCE_FILE
                or type(row['sha256']) is not str or not re.fullmatch('[0-9a-f]{64}', row['sha256'])):
            raise ValueError('An original evidence identity is not bounded and exact.')
    primary, held, stream, raw = None, None, None, None
    try:
        held = verified_reader(folder / 'provenance.json')
        stream = held.__enter__()
        raw = stream.read(MAX_EVIDENCE_FILE + 1)
        if len(raw) > MAX_EVIDENCE_FILE or models.decode(raw) != provenance:
            raise ValueError('The original provenance changed before parent handoff.')
        if (len(expected) + 1 > MAX_EVIDENCE_FILES
                or sum(row['bytes'] for row in expected.values()) + len(raw) > MAX_EVIDENCE_TOTAL):
            raise ValueError('The original parent evidence exceeds its unchanged finite allowance.')
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                held.__exit__(None, None, None)
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Parent evidence authority reader close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    # No authority is returned or printed before the actual reader has closed.
    return {'schema': 'res09-hymt3-parent-evidence/1', 'mode': 'parent-owned-framing',
            'source': provenance['qualification']['source'],
            'status': provenance['qualification']['status'], 'quality': 'NOT_ACCEPTED',
            'provenance': {'bytes': len(raw), 'sha256': models.digest(raw)},
            'files': len(expected) + 1,
            'bytes': sum(row['bytes'] for row in expected.values()) + len(raw)}


def publish_original_output(folder, provenance, *, parent_owned=False):
    """Keep ordinary child logs small; only the selected parent frames originals."""
    if parent_owned:
        authority = evidence_authority(folder, provenance)
        text = EVIDENCE_AUTHORITY_PREFIX + json.dumps(authority, ensure_ascii=True,
            sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n'
        if len(text.encode('ascii')) > 16384 or sys.stdout.write(text) != len(text):
            raise OSError('The bounded original evidence authority was not written completely.')
        sys.stdout.flush()
        return authority
    primary = None
    try:
        print('HYMT3_QUALIFIED_SOURCE_PROVENANCE ' + json.dumps(provenance, ensure_ascii=True), flush=True)
    except BaseException as exc:
        primary = exc
    try:
        # A later storage/output failure must not hide another closed original.
        emit_original_evidence(folder, provenance)
    except BaseException as exc:
        primary = models.retain(primary, exc, 'Complete original native evidence framing')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return None


def run(args, *, cancelled=lambda: False):
    if not args.allow_public_models or not args.allow_loopback:
        raise PermissionError('Explicit fixed public-model download and synthetic loopback selection are required.')
    recipe_id = getattr(args, 'recipe', wire.BASELINE_RECIPE)
    wire.sampling_for(recipe_id)  # Invalid selectors cannot open source or create evidence.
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
            raise TimeoutError('The complete public Hy-MT3 qualification exceeded its finite budget.')
        return False
    report = {'schema': 'res09-hymt3-source-qualification/1', 'status': 'FAIL',
              'source': identity, 'family': models.FAMILY, 'quality_acceptance': 'NOT_ACCEPTED',
              'native_protocol': 'NOT_RUN', 'linguistic_quality': 'NOT_REVIEWED',
              'holdout_scope': 'All original 64+16+16 directional cases retained unchanged; no new unseen holdout claim.',
              'installed_runtime': 'NOT_RUN', 'provider_registration': 'NOT_RUN'}
    parent_owned = getattr(args, 'parent_evidence', False)
    primary, lock = None, None
    try:
        lock, raw = models.load_lock(root)
        selected_recipe, recipe_raw = runtime_contract(root, lock, recipe_id=recipe_id)
        report['evaluation_recipe'] = selected_recipe
        models._write_notice(work / 'evaluation-recipe-input.json', recipe_raw)
        report['source_lock_sha256'] = models.digest(raw)
        report['runtime'] = {'release': lock['runtime']['release'],
            'source_commit': lock['runtime']['revision'],
            'archive': lock['runtime']['archive'], 'files': lock['runtime']['files']}
        report['model'] = lock['model']
        report['original_metadata_and_notices'] = lock['originals']
        report['accepted_metadata_proof'] = lock['inspection']
        report['accepted_inert_header_proof'] = lock['inert_header']
        report['explicit_termination_recipe'] = lock['termination']
        report['prompt'] = lock['prompt']
        report['sampling'] = selected_recipe['sampling']
        interpreter = {'executable': str(source_client_python()), 'version': sys.version,
            'platform': sys.platform, 'bits': struct.calcsize('P') * 8,
            'executable_bytes': models.file_row(Path(sys.executable).resolve(strict=True), maximum=64 * 1024**2)}
        report['source_interpreter'] = interpreter
        save(work / 'invocation.json', {'argv': sys.argv, 'source': identity,
            'source_interpreter': interpreter, 'source_lock_sha256': models.digest(raw),
            'model_license': lock['model']['license'], 'endpoint': models.ORIGIN,
            'evaluation_recipe': selected_recipe,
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
                    metadata_folder = work / 'metadata'
                    metadata_folder.mkdir(mode=0o700)
                    observed_metadata = gguf.inspect(readers['models/' + models.MODEL_NAME],
                        lock['model']['files'][models.MODEL_NAME]['bytes'], cancelled=bounded_cancelled)
                    metadata_path = metadata_folder / 'gguf.json'
                    save(metadata_path, observed_metadata)
                    metadata_row = models.file_row(metadata_path, maximum=MAX_EVIDENCE_FILE)
                    report['gguf_metadata'] = metadata_row
                    gguf.admit(observed_metadata)  # Original header remains even on refusal.
                    token_plan = gguf.effective_tokens(observed_metadata)
                    save(metadata_folder / 'effective-native-tokens.json', token_plan)
                    token_plan_row = models.file_row(metadata_folder / 'effective-native-tokens.json',
                                                     maximum=MAX_EVIDENCE_FILE)
                    report['effective_native_token_plan'] = token_plan
                    with models.held_inventory(metadata_folder, {
                            'gguf.json': metadata_row, 'effective-native-tokens.json': token_plan_row}, setup,
                                               cancelled=bounded_cancelled):
                        argv = server_command(native / 'llama-server.exe', assets, token_plan)
                        report['server_process'] = {}
                        reservation.close()
                        with owned_process(argv, work, 'server', env=setup._environment(native, work),
                                           cancelled=bounded_cancelled, record=report['server_process']) as server:
                            report['server'] = await_server(server, work, token_plan, cancelled=bounded_cancelled)
                            probe = probe_command(root, args.source_commit, metadata_path,
                                metadata_row['sha256'], work / 'probe', recipe_id)
                            report['probe_process'] = run_command(probe, work, 'probe', PROBE_SECONDS,
                                env=environment(work), cancelled=bounded_cancelled, companion=server)
                            observed = wire.decode(bounded_read(work / 'probe/runtime-evidence.json'))
                            if (observed.get('status') != 'NATIVE_PROTOCOL_PASS'
                                    or observed.get('family') != models.FAMILY
                                    or observed.get('source_commit') != args.source_commit
                                    or observed.get('evaluation_recipe') != selected_recipe
                                    or len(observed.get('cases', [])) != 96
                                    or any(r.get('recipe_id') != recipe_id
                                           or r.get('requested_sampling') != selected_recipe['sampling']
                                           for r in observed.get('cases', []))
                                    or not all(r['response_admitted'] for r in observed['cases'])):
                                raise ValueError('The actual native protocol did not admit all immutable cases.')
                            report.update(native_protocol='PASS', frozen_cases=64,
                                          previous_cases=16, fresh_cases=16)
            report['retained_inputs_reverified_after_family_settlement'] = True
        report['status'] = 'SOURCE_NATIVE_PROTOCOL_PASS'
    except BaseException as exc:
        primary = exc
        report['error'] = models.error_text(exc)
    finally:
        try:
            _, final_identity = admitted_source(root, args.source_commit)
            if final_identity != identity:
                raise ValueError('Source identity changed during Hy-MT3 qualification.')
            report['loaded_product_origins'] = loaded_origins(root)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final Hy-MT3 source admission')
            report['status'] = 'FAIL'
        try:
            report['original_pair_frames'] = emit_original_pairs(work, report, emit=not parent_owned)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Original Hy-MT3 output frames')
            report['status'] = 'FAIL'
        if (report.get('server_process', {}).get('owned_family_settled') is True
                and 'effective_native_token_plan' in report):
            try:
                report['effective_loaded_tokens_after_settlement'] = native_token_snapshot(
                    work, report['effective_native_token_plan'], work / 'readiness/loaded-tokens-after.log')
            except BaseException as exc:
                primary = models.retain(primary, exc, 'Final loaded native token evidence')
        evidence = {}
        try:
            if lock is not None:
                evidence = collect_evidence(work, lock)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Public Hy-MT3 evidence inventory')
        if primary is not None:
            report['status'] = 'FAIL'
            report['error'] = models.error_text(primary)
            report['secondary_errors'] = list(getattr(primary, '__notes__', ()))
        try:
            save(work / 'qualification.json', report)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final Hy-MT3 qualification publication')
        try:
            if (work / 'qualification.json').exists():
                evidence['qualification.json'] = models.file_row(work / 'qualification.json',
                                                                 maximum=MAX_EVIDENCE_FILE)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Original qualification byte retention')
        if primary is not None:
            report['status'] = 'FAIL'
            report['error'] = models.error_text(primary)
        provenance = {'qualification': report, 'files': evidence}
        try:
            save(work / 'provenance.json', provenance)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final Hy-MT3 provenance publication')
            report['status'] = 'FAIL'
        try:
            publish_original_output(work, provenance, parent_owned=parent_owned)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Original native evidence output')
            report['status'] = 'FAIL'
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
    parser.add_argument('--recipe', choices=wire.RECIPE_IDS, default=wire.BASELINE_RECIPE,
        help='Explicit evaluation recipe; the original temperature 0.7 recipe remains the default.')
    parser.add_argument('--parent-evidence', action='store_true',
        help='Publish only a closed-file authority; the settled owning receiver frames originals.')
    args = parser.parse_args(argv)
    report = run(args)
    print(json.dumps({'status': report['status'], 'quality_acceptance': 'NOT_ACCEPTED',
                      'frozen_cases': 64, 'previous_cases': 16, 'fresh_cases': 16}, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
