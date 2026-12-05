#!/usr/bin/env python3
"""Owned Linux qualification of the pinned public Qwen model, never installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile

REVISION = '293ca9a10157b0e5fc5cb32af8b636a88bede891'
ASSETS = (
    ('model-00001-of-00002.gguf', 3993201344,
     'dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db',
     'https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/resolve/' + REVISION
     + '/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf'),
    ('model-00002-of-00002.gguf', 689872288,
     '539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a',
     'https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/resolve/' + REVISION
     + '/qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf'),
    ('runtime.zip', 13113111,
     '66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5',
     'https://github.com/ggml-org/llama.cpp/releases/download/b6000/llama-b6000-bin-ubuntu-x64.zip'),
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def save(path, value):
    temporary = path.with_suffix('.pending')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                         encoding='utf-8')
    temporary.replace(path)


class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(urllib.parse.urlsplit(newurl).scheme == 'https', 'A public asset redirected outside HTTPS.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def prepare_asset(root, definition):
    name, size, expected, url = definition
    path = root / name
    if path.exists():
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == size
                and digest(path) == expected, 'An existing public asset differs from its exact pin.')
        return {'name': name, 'bytes': size, 'sha256': expected, 'source_url': url, 'reused': True}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), HTTPSRedirect())
    deadline = time.monotonic() + 900
    count, actual = 0, hashlib.sha256()
    with opener.open(urllib.request.Request(url, headers={'User-Agent': 'Resonance-public-runtime-qualification'}),
                     timeout=60) as response, path.open('xb') as stream:
        while block := response.read(1024 * 1024):
            require(time.monotonic() < deadline, 'Public asset download exceeded its bounded deadline.')
            count += len(block)
            require(count <= size, 'Public asset exceeded its expected size.')
            actual.update(block)
            stream.write(block)
    require(count == size and actual.hexdigest() == expected, 'Public asset hash or size did not match.')
    return {'name': name, 'bytes': size, 'sha256': expected, 'source_url': url, 'reused': False}


def extract_runtime(archive, target):
    target.mkdir(exist_ok=False)
    with zipfile.ZipFile(archive) as package:
        entries = package.infolist()
        require(len(entries) <= 128 and sum(row.file_size for row in entries) <= 128 * 1024 * 1024,
                'The pinned runtime archive exceeds its extraction allowance.')
        seen = set()
        for row in entries:
            path = PurePosixPath(row.filename)
            mode = row.external_attr >> 16
            require(not path.is_absolute() and '..' not in path.parts and '\\' not in row.filename
                    and ':' not in row.filename and row.filename not in seen
                    and not stat.S_ISLNK(mode), 'Unsafe pinned runtime archive member.')
            seen.add(row.filename)
            destination = target.joinpath(*path.parts)
            if row.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            require(not mode or stat.S_IFMT(mode) in (0, stat.S_IFREG), 'Non-file runtime archive member.')
            destination.parent.mkdir(parents=True, exist_ok=True)
            with package.open(row) as incoming, destination.open('xb') as outgoing:
                copied = 0
                while block := incoming.read(1024 * 1024):
                    copied += len(block)
                    require(copied <= row.file_size, 'Runtime extraction size mismatch.')
                    outgoing.write(block)
            require(copied == row.file_size, 'Incomplete runtime archive member.')
            destination.chmod(0o755 if mode & 0o111 else 0o644)
    server = target / 'build/bin/llama-server'
    require(server.is_file(), 'The pinned archive lacks its expected server.')
    server.chmod(0o755)
    return server


def inventory(root):
    return {p.relative_to(root).as_posix(): {'bytes': p.stat().st_size, 'sha256': digest(p)}
            for p in sorted(root.rglob('*')) if p.is_file()}


def settle(process):
    if process is None:
        return None
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass  # Ordinary exit may win the race after poll().
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=10)
    return process.returncode


def source_environment(product):
    environment = {key: value for key, value in os.environ.items()
                   if not any(term in key.upper() for term in ('TOKEN', 'SECRET', 'PASSWORD', 'API_KEY'))}
    environment.update(OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1',
        HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
        PYTHONDONTWRITEBYTECODE='1',
        PYTHONPATH=os.pathsep.join(str(product / root) for root in ('carr-library/src', 'carr-library')))
    return environment


def print_failure_log(path):
    """Expose the bounded public probe traceback without interpreting log commands."""
    limit = 32 * 1024
    with path.open('rb') as stream:
        size = stream.seek(0, os.SEEK_END)
        stream.seek(max(0, size - limit))
        raw = stream.read(limit)
    print('PUBLIC_PROBE_FAILURE_LOG', json.dumps({'file': path.name, 'bytes': size,
        'tail_bytes': len(raw), 'truncated': size > limit,
        'text': raw.decode('utf-8', errors='replace')}, ensure_ascii=True), flush=True)


def import_preflight(product, source_commit, environment, output):
    # -P excludes the implicit current directory, which would otherwise hide the
    # missing bootstrap root for -c while the real script still fails to import it.
    code = '''
import importlib, json, sys
from pathlib import Path
product = Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(product / 'carr-library/scripts'))
probe = importlib.import_module('res09_qwen_runtime_probe')
names = ('carr_library.application', 'carr_library.providers',
    'carr_library.assistant.translation', 'carr_library.assistant.translation_state',
    'carr_library.assistant.translation_structure', 'carr_library.assistant.translation_qwen',
    'res09_quality_cases')
modules = tuple(importlib.import_module(name) for name in names)
hashes = probe.bind_source(product, sys.argv[2], modules)
import bootstrap.vendor.cairn_extractors.hasher
origins = {}
for name, module in sorted(sys.modules.items()):
    if name == 'carr_library' or name.startswith('carr_library.') or name == 'bootstrap' or name.startswith('bootstrap.'):
        file = getattr(module, '__file__', None)
        paths = (file,) if file is not None else tuple(getattr(module, '__path__', ()))
        if not paths:
            raise RuntimeError('Preflight cannot bind an application module origin: ' + name)
        expected = 'carr-library/bootstrap/' if name.startswith('bootstrap') else 'carr-library/src/carr_library/'
        relatives = [Path(path).resolve(strict=True).relative_to(product).as_posix() for path in paths]
        if any(not (relative + ('/' if file is None else '')).startswith(expected) for relative in relatives):
            raise RuntimeError('Preflight loaded an application module from another origin: ' + name)
        origins[name] = {'kind': 'module' if file is not None else 'namespace', 'paths': relatives}
print(json.dumps({'status': 'SOURCE_IMPORTS_PASS', 'source_commit': sys.argv[2],
                  'module_sha256': hashes, 'origins': origins}, sort_keys=True))
'''
    path = output / 'source-import-preflight.log'
    process = None
    try:
        with path.open('xb') as stream:
            process = subprocess.Popen([sys.executable, '-B', '-P', '-c', code,
                str(product), source_commit], cwd=product / 'carr-library', env=environment,
                stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            result = process.wait(timeout=60)
        require(result == 0, 'Fresh application source imports failed before model download.')
        require(path.stat().st_size <= 256 * 1024, 'Source import evidence exceeds its bound.')
        receipt = json.loads(path.read_text(encoding='utf-8'))
        require(receipt['status'] == 'SOURCE_IMPORTS_PASS' and receipt['source_commit'] == source_commit,
                'Source import receipt differs from the requested checkpoint.')
        return receipt
    except BaseException:
        if path.exists():
            print_failure_log(path)
        raise
    finally:
        settle(process)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    product = args.product.resolve(strict=True)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=product, text=True).strip()
    require(head == args.source_commit and not subprocess.check_output(
        ['git', 'status', '--porcelain'], cwd=product), 'The exact clean product checkpoint is required.')
    args.output.mkdir(parents=True, exist_ok=False)
    args.assets.mkdir(parents=True, exist_ok=True)
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=product, text=True).strip()
    report = {'schema': 'res09-owned-qwen-ci/1', 'status': 'FAIL', 'source_commit': head,
              'source_tree': tree, 'model_revision': REVISION, 'assets': [], 'probes': [],
              'server_egress': 'NOT_OS_SANDBOXED', 'linguistic_quality': 'NOT_REVIEWED',
              'nvda': 'NOT_RUN', 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    destination = args.output / 'controller-evidence.json'
    save(destination, report)
    server = probe = None
    runtime = args.assets / 'runtime'
    runtime_before = None
    began = time.monotonic()
    def interrupted(signum, frame):
        raise KeyboardInterrupt('Owned qualification interrupted by signal ' + str(signum))
    signal.signal(signal.SIGTERM, interrupted)
    try:
        environment = source_environment(product)
        report['source_import_preflight'] = import_preflight(product, head, environment, args.output)
        save(destination, report)
        print('SOURCE_IMPORTS_PASS', head, flush=True)
        for definition in ASSETS:
            row = prepare_asset(args.assets, definition)
            report['assets'].append(row)
            save(destination, report)
            print('VERIFIED_PUBLIC_ASSET', json.dumps(row), flush=True)
        binary = extract_runtime(args.assets / 'runtime.zip', runtime)
        runtime_before = inventory(runtime)
        report['runtime_inventory'] = runtime_before
        environment['LD_LIBRARY_PATH'] = str(binary.parent)
        version = subprocess.run([str(binary), '--version'], capture_output=True, timeout=20,
                                 check=True, env=environment)
        (args.output / 'runtime-version.txt').write_bytes(version.stdout + version.stderr)
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        origin = 'http://127.0.0.1:' + str(port)
        command = [str(binary), '--model', str(args.assets / ASSETS[0][0]),
            '--alias', 'qwen2.5-7b-instruct-q4_k_m', '--host', '127.0.0.1', '--port', str(port),
            '--ctx-size', '4096', '--parallel', '1', '--threads', '2', '--threads-batch', '2',
            '--n-gpu-layers', '0', '--chat-template', 'chatml', '--no-webui',
            '--override-tensor', '.*=CPU', '--batch-size', '128', '--ubatch-size', '64',
            '--no-warmup', '--no-context-shift']
        report['server_command'] = command
        report['memory_before_start'] = Path('/proc/meminfo').read_text()
        save(destination, report)
        with (args.output / 'server.log').open('wb') as server_log:
            server = subprocess.Popen(command, stdout=server_log, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, env=environment, start_new_session=True)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 180
            while True:
                require(server.poll() is None, 'Owned server exited before readiness.')
                try:
                    with opener.open(origin + '/health', timeout=2) as response:
                        if json.loads(response.read(65536)).get('status') == 'ok':
                            break
                except (OSError, ValueError):
                    pass
                require(time.monotonic() < deadline, 'Server readiness exceeded180seconds.')
                time.sleep(.25)
            print('OWNED_SERVER_READY', origin, flush=True)
            for name, extra in (
                ('case-q023', ['--direction', 'en-uk', '--case', 'Q023']),
                ('case-q032', ['--direction', 'en-uk', '--case', 'Q032']),
                ('frozen-64', []),
            ):
                print('ACTUAL_APPLICATION_PROBE', name, flush=True)
                command = [sys.executable, '-B', str(product / 'carr-library/scripts/res09_qwen_runtime_probe.py'),
                    '--product', str(product), '--source-commit', head, '--origin', origin,
                    '--output', str(args.output / name), '--allow-loopback', *extra]
                start = time.monotonic()
                log_path = args.output / (name + '.log')
                try:
                    with log_path.open('wb') as log:
                        probe = subprocess.Popen(command, cwd=product / 'carr-library', env=environment,
                            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
                        result = probe.wait(timeout=3600 if not extra else 660)
                except BaseException:
                    print_failure_log(log_path)
                    raise
                report['probes'].append({'name': name, 'exit_code': result,
                                         'seconds': round(time.monotonic() - start, 3)})
                save(destination, report)
                if result != 0:
                    print_failure_log(log_path)
                require(result == 0, 'Actual application probe failed: ' + name)
                require(server.poll() is None, 'Owned server exited during application inference.')
                for review_path in sorted((args.output / name).glob('*/quality-review.json')):
                    review = json.loads(review_path.read_text())
                    for case in review['cases']:
                        print('PUBLIC_QUALITY_PAIR', json.dumps(
                            {'probe': name, 'direction': review.get('direction', review_path.parent.name),
                             **case}, ensure_ascii=False), flush=True)
            report['status'] = 'APPLICATION_PROBES_PASS'
    except BaseException as exc:
        report.update(status='FAIL', error=type(exc).__name__ + ': ' + str(exc))
        raise
    finally:
        cleanup_errors = []
        for name, owned in (('probe', probe), ('server', server)):
            try:
                report[name + '_exit_code'] = settle(owned)
            except Exception as exc:
                cleanup_errors.append(name + ': ' + type(exc).__name__ + ': ' + str(exc))
        report['owned_processes_settled'] = all(p is None or p.poll() is not None for p in (probe, server))
        try:
            if len(report['assets']) == len(ASSETS):
                report['asset_sha256_after'] = {name: digest(args.assets / name) for name, *_ in ASSETS}
                report['assets_unchanged'] = all(report['asset_sha256_after'][name] == expected
                                               for name, _, expected, _ in ASSETS)
                if not report['assets_unchanged']:
                    report['status'] = 'FAIL'
            if runtime_before is not None:
                report['runtime_unchanged'] = inventory(runtime) == runtime_before
                if not report['runtime_unchanged']:
                    report['status'] = 'FAIL'
        except Exception as exc:
            cleanup_errors.append('readback: ' + type(exc).__name__ + ': ' + str(exc))
        if cleanup_errors or not report['owned_processes_settled']:
            report.update(status='FAIL', cleanup_errors=cleanup_errors)
        report['seconds'] = round(time.monotonic() - began, 3)
        report['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        save(destination, report)
        print('CONTROLLER_RESULT', json.dumps(report['status']), flush=True)
    require(report['status'] == 'APPLICATION_PROBES_PASS', 'Final source/runtime integrity did not pass.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
