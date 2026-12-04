"""Bounded observation of the shipped wheel's ordinary Linux CLI entrypoints."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

EVIDENCE = Path(__file__).resolve().parent
WHEEL = Path('/tmp/resonance-final-b0a14-20261203/application/universal_research_library-0.2.0.dev3-py3-none-any.whl')
EXPECTED = '7b12d6190d8529f38acc41254a9878a86d04d90e8966cd214bb631be8880889e'
DEPENDENCIES = Path('/workspace/scratch/fc3f3d8214b3/resonance-source-tools-20261203/lib/python3.12/site-packages')
MEMORY = 2 * 1024**3

ORIGIN_HOOK = '''import atexit, hashlib, importlib.metadata, json, os, pathlib, resource, sys
def _resonance_entry_receipt():
    target = os.environ.get('RESONANCE_ENTRY_RECEIPT')
    if not target:
        return
    modules = {}
    for name, module in tuple(sys.modules.items()):
        if not (name == '__main__' or name == 'carr_library' or name.startswith('carr_library.') or name == 'bootstrap' or name.startswith('bootstrap.')):
            continue
        file = getattr(module, '__file__', None)
        paths = [str(pathlib.Path(p).resolve()) for p in getattr(module, '__path__', ())]
        modules[name] = {'file': str(pathlib.Path(file).resolve()) if file else None,
            'paths': paths, 'sha256': hashlib.sha256(pathlib.Path(file).read_bytes()).hexdigest() if file else None}
    dependencies = {}
    for name in ('pypdf', 'pypdfium2', 'python-docx', 'platformdirs', 'filelock', 'Pillow', 'defusedxml', 'bibtexparser', 'pylatexenc', 'quickjs-ng', 'cryptography', 'tuf', 'securesystemslib'):
        try:
            distribution = importlib.metadata.distribution(name)
            dependencies[name] = {'version': distribution.version, 'root': str(distribution.locate_file(''))}
        except importlib.metadata.PackageNotFoundError:
            dependencies[name] = {'installed': False}
    value = {'schema': 'resonance-installed-entry-origin/1', 'python': sys.version,
        'executable': sys.executable, 'prefix': sys.prefix, 'base_prefix': sys.base_prefix,
        'isolated': sys.flags.isolated, 'dont_write_bytecode': sys.dont_write_bytecode,
        'cwd': str(pathlib.Path.cwd()), 'sys_path': sys.path, 'modules': modules,
        'dependencies': dependencies, 'affinity': sorted(os.sched_getaffinity(0)),
        'address_space_limit_bytes': list(resource.getrlimit(resource.RLIMIT_AS))}
    pathlib.Path(target).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\\n', encoding='utf-8')
atexit.register(_resonance_entry_receipt)
'''


def run(command, name, cwd, environment, timeout=90):
    started = time.monotonic()
    process = subprocess.Popen(command, cwd=cwd, env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            stdout, stderr = process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            stdout, stderr = process.communicate(timeout=3)
    (EVIDENCE / (name + '.stdout')).write_bytes(stdout)
    (EVIDENCE / (name + '.stderr')).write_bytes(stderr)
    record = {'command': command, 'cwd': str(cwd), 'exit_code': process.returncode,
        'timed_out': timed_out, 'seconds': round(time.monotonic() - started, 3),
        'stdout_sha256': hashlib.sha256(stdout).hexdigest(),
        'stderr_sha256': hashlib.sha256(stderr).hexdigest()}
    (EVIDENCE / (name + '.command.json')).write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    if timed_out or process.returncode:
        raise RuntimeError(name + ' failed: ' + stderr.decode('utf-8', errors='replace')[-4000:])
    return stdout, record


def main():
    allowed = sorted(os.sched_getaffinity(0))[:2]
    os.sched_setaffinity(0, allowed)
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    wheel_before = WHEEL.read_bytes()
    assert hashlib.sha256(wheel_before).hexdigest() == EXPECTED
    assert DEPENDENCIES.is_dir()
    task = Path(tempfile.mkdtemp(prefix='resonance-b0a14-entry-', dir='/tmp'))
    data = Path(tempfile.mkdtemp(prefix='resonance-b0a14-entry-data-', dir='/home/agent'))
    outside = task / 'outside-checkout'
    outside.mkdir()
    environment = {key: value for key, value in os.environ.items()
        if not key.startswith(('PYTHON', 'CARR_', 'RESONANCE_', 'LLAMA_'))}
    environment.update(TMPDIR=str(data), OMP_NUM_THREADS='1', OMP_THREAD_LIMIT='1',
        OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', HF_HUB_OFFLINE='1',
        TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    receipt = {'schema': 'resonance-installed-wheel-entry/1', 'status': 'FAIL',
        'wheel': str(WHEEL), 'wheel_sha256': EXPECTED, 'wheel_bytes': len(wheel_before),
        'platform': sys.platform, 'python': sys.version, 'environment_root': str(task),
        'temporary_data_root': str(data), 'affinity': allowed, 'memory_limit_bytes': MEMORY,
        'dependency_scope': 'Existing Linux host and source-tools dependencies; not the Windows CPython3.11.18 lock.',
        'application_origin': 'Fresh venv site-packages; every loaded first-party module must match the exact wheel.',
        'observer': 'Environment-local passive atexit origin receipt; no application function patched.',
        'downloads': 'NONE', 'model_inference': 'NOT_RUN', 'native_gui': 'NOT_RUN',
        'windows_acceptance': 'NOT_RUN', 'cases': []}
    try:
        venv = task / 'venv'
        run([sys.executable, '-I', '-B', '-m', 'venv', '--system-site-packages', str(venv)],
            'create-environment', outside, environment)
        python = venv / 'bin/python'
        site = venv / ('lib/python' + str(sys.version_info.major) + '.' + str(sys.version_info.minor)) / 'site-packages'
        # This is one dependency directory, not a checkout or editable source.
        # Its nested .pth files are not executed by this plain path entry.
        (site / 'resonance_host_dependencies.pth').write_text(str(DEPENDENCIES) + '\n', encoding='utf-8')
        run([str(python), '-I', '-B', '-m', 'pip', '--isolated', 'install', '--no-index',
            '--no-deps', '--no-compile', '--disable-pip-version-check', str(WHEEL)],
            'install-wheel', outside, environment)
        (site / 'sitecustomize.py').write_text(ORIGIN_HOOK, encoding='utf-8')
        with zipfile.ZipFile(WHEEL) as archived:
            wheel_files = {name: hashlib.sha256(archived.read(name)).hexdigest()
                for name in archived.namelist() if not name.endswith('/')}
        for name, option in [('self-test', '--self-test'), ('help', '--help')]:
            origin = EVIDENCE / (name + '.origin.json')
            child_environment = dict(environment, RESONANCE_ENTRY_RECEIPT=str(origin))
            stdout, executed = run([str(python), '-I', '-B', '-m', 'carr_library', option],
                name, outside, child_environment)
            observed = json.loads(origin.read_bytes())
            assert observed['isolated'] == 1 and observed['dont_write_bytecode'] is True
            assert observed['affinity'] == allowed
            assert observed['address_space_limit_bytes'] == [MEMORY, MEMORY]
            assert observed['prefix'] == str(venv)
            assert 'carr_library' in observed['modules'] and '__main__' in observed['modules']
            for module, record in observed['modules'].items():
                for path in record['paths']:
                    assert Path(path).is_relative_to(site), (module, path)
                if record['file']:
                    path = Path(record['file'])
                    assert path.is_relative_to(site), (module, str(path))
                    member = path.relative_to(site).as_posix()
                    assert wheel_files.get(member) == record['sha256'], (module, member)
            if name == 'self-test':
                result = json.loads(stdout)
                assert result['status'] == 'PASS' and len(result['checks']) == 9
                assert 'carr_library.application' in observed['modules']
                receipt['self_test'] = result
            else:
                text = stdout.decode('utf-8')
                assert 'usage:' in text and '--self-test' in text and '--data-dir' in text
            receipt['cases'].append(dict(executed, name=name, first_party_modules=len(observed['modules']),
                all_loaded_first_party_files_match_wheel=True,
                origin_sha256=hashlib.sha256(origin.read_bytes()).hexdigest()))
        assert hashlib.sha256(WHEEL.read_bytes()).hexdigest() == EXPECTED
        receipt.update(status='PASS', supplied_wheel_unchanged=True)
    except BaseException as error:
        receipt['error'] = type(error).__name__ + ': ' + str(error)
        raise
    finally:
        receipt['data_files_after'] = sorted(str(p.relative_to(data)) for p in data.rglob('*') if p.is_file())
        receipt['owned_temporary_paths_retained'] = [str(task), str(data)]
        (EVIDENCE / 'acceptance.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({key: receipt[key] for key in ('status', 'wheel_sha256', 'cases')}, indent=2))


if __name__ == '__main__':
    main()
