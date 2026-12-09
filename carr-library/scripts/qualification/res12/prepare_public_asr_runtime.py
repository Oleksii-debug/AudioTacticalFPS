"""Prepare disposable public neural runtimes for D15-B; never install the app.

Windows reuses the already reviewed pinned public ASR dependency/native probe.
Linux copies the selected CI interpreter and acquires the same exact package
versions as compatible official wheels. Every installed byte is then bound to
the production complete local-runtime manifest before any inference starts.
Qwen model and native pins are the existing Windows setup and Linux RES-06 pins.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace
import urllib.request
import zipfile

import public_windows_asr_probe as public

ROOT = Path(__file__).resolve().parents[3]
LINUX_QWEN_URL = 'https://github.com/ggml-org/llama.cpp/releases/download/b6000/llama-b6000-bin-ubuntu-x64.zip'
LINUX_QWEN_SHA = '66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5'


def versions():
    from packaging.utils import parse_wheel_filename
    return {str(parse_wheel_filename(name)[0]): str(parse_wheel_filename(name)[1])
            for name in public.WHEELS}


def linux_wheel(package):
    from packaging.tags import sys_tags
    from packaging.utils import parse_wheel_filename
    name, version = package
    with urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout=60) as stream:
        raw = stream.read(4 * 1024**2 + 1)
    if len(raw) > 4 * 1024**2:
        raise ValueError('Package metadata exceeds its bounded allowance.')
    tags = {tag: index for index, tag in enumerate(sys_tags())}
    choices = []
    for row in json.loads(raw)['urls']:
        if row['packagetype'] != 'bdist_wheel' or row.get('yanked'):
            continue
        candidate, selected, _, wheels = parse_wheel_filename(row['filename'])
        ranks = [tags[tag] for tag in wheels if tag in tags]
        if str(candidate) == name and str(selected) == version and ranks:
            choices.append((min(ranks), row['filename']))
    if not choices:
        raise ValueError('No official Linux wheel for exact selected version: ' + name + '==' + version)
    return min(choices)[1]


def linux_runtime(work, evidence):
    if sys.version_info[:2] != (3, 11) or platform.machine().lower() not in ('x86_64', 'amd64'):
        raise ValueError('The public Linux graph requires selected CPython 3.11 x64.')
    runtime = work / 'runtime'
    # Materialize symlinks as independent files: production admission forbids
    # any runtime symlink or hard link. Existing application packages are omitted.
    shutil.copytree(Path(sys.base_prefix), runtime, symlinks=False,
        ignore=shutil.ignore_patterns('site-packages', '__pycache__', 'test', 'tests',
                                     'include', 'share', 'pkgconfig'))
    wheelhouse = work / 'wheelhouse'
    wheelhouse.mkdir()
    with ThreadPoolExecutor(max_workers=4) as pool:
        names = list(pool.map(linux_wheel, versions().items()))
        acquired = list(pool.map(lambda name: public.acquire_wheel(name, wheelhouse), names))
    if any(row['yanked'] for row in acquired):
        raise ValueError('A selected public wheel was yanked.')
    public.write_json(evidence / 'linux-wheel-acquisition.json', acquired)
    site = runtime / 'lib/python3.11/site-packages'
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-index', '--no-deps',
                    '--no-compile', '--target', str(site),
                    *map(str, sorted(wheelhouse.glob('*.whl')))], check=True, timeout=300)
    interpreter = runtime / 'bin/python3.11'
    observed = subprocess.check_output([str(interpreter), '-B', '-I', '-c',
        'import json,sys,sysconfig; print(json.dumps(dict(prefix=sys.prefix,version=sys.version,stdlib=sysconfig.get_path("stdlib"))))'], text=True)
    identity = json.loads(observed)
    if Path(identity['prefix']).resolve() != runtime.resolve():
        raise ValueError('The copied Linux interpreter still resolves its old runtime prefix.')
    public.write_json(evidence / 'linux-python-acquisition.json', {
        **identity, 'source': 'actions/setup-python selected native interpreter, copied without external packages',
        'source_version': sys.version, 'source_interpreter_sha256': public.sha(sys.executable),
        'interpreter_sha256': public.sha(interpreter), 'source_platform': platform.platform()})
    return runtime, 'runtime/bin/python3.11'


def asr(work, evidence, commit):
    selected = versions()
    if sys.platform == 'win32':
        acquisition = work.parent / 'windows-asr-acquisition'
        public.host_probe(SimpleNamespace(work_dir=acquisition,
            evidence_dir=evidence / 'windows-asr', source_commit=commit, imports_only=True))
        runtime = work / 'runtime'
        shutil.move(str(acquisition / 'extracted/python'), runtime)
        interpreter = 'runtime/python.exe'
    else:
        runtime, interpreter = linux_runtime(work, evidence)
    shutil.copyfile(Path(__file__).with_name('public_asr_worker.py'), work / 'public_asr_worker.py')
    shutil.copyfile(ROOT / 'scripts/supplied_asr_v43_bridge.py', work / 'public_receipt_helpers.py')
    if sys.platform == 'win32':
        shutil.copyfile(Path(public.__file__), work / 'native_probe.py')
    public.write_json(work / 'package-versions.json', selected)
    model = work / 'models/small'
    model.mkdir(parents=True)
    records = []
    for name, (size, checksum) in public.MODEL_FILES.items():
        records.append(public.download(
            f'https://huggingface.co/{public.MODEL_REPOSITORY}/resolve/{public.MODEL_REVISION}/{name}',
            model / name, checksum, size))
    public.write_json(evidence / 'model-acquisition.json', {
        'repository': public.MODEL_REPOSITORY, 'revision': public.MODEL_REVISION,
        'license': 'MIT', 'files': records})
    # Keep Windows native notices/provenance in disposable runner work outside
    # the complete reviewed root, as required by the existing acquisition probe.
    # They are not uploaded with public reports or redistributed with the app.
    wheelhouse = work / 'wheelhouse'
    if wheelhouse.exists():
        shutil.move(str(wheelhouse), work.parent / 'linux-asr-wheelhouse')
    manifest = {'schema_version': 1, 'engine': 'supplied-whisper',
        'model_id': 'qualification-public-faster-whisper-small',
        'revision': public.MODEL_REVISION, 'license': 'MIT',
        'license_accepted': True, 'trusted_weights': True,
        'files': public.inventory(work), 'settings': {
            'protocol': 'supplied-whisper-v43-hardened-1', 'interpreter': interpreter,
            'worker': 'public_asr_worker.py', 'models_dir': 'models', 'model': 'small',
            'languages': ['en', 'uk'], 'devices': ['cpu'],
            'compute_types': ['int8'], 'tasks': ['transcribe']}}
    public.write_json(work / 'manifest.json', manifest)
    from carr_library.transcription_service import review_runtime
    digest = public.sha(work / 'manifest.json')
    reviewed = review_runtime(work / 'manifest.json', {'language': 'uk'}, expected_sha256=digest)
    shutil.copyfile(work / 'manifest.json', evidence / 'public-asr-manifest.json')
    public.write_json(evidence / 'public-asr-admission.json', {
        'manifest_sha256': digest, 'model_sha256': reviewed.model_sha256,
        'interpreter_sha256': public.sha(runtime / ('python.exe' if sys.platform == 'win32' else 'bin/python3.11')),
        'scope': 'disposable public real-model qualification through production receipt service',
        'owner_private_supplied_worker': 'NOT_RUN', 'product_engine_installation': 'NOT_RUN'})
    return work / 'manifest.json'


def acquire_large(url, path, checksum, size=None):
    maximum = size if size is not None else 512 * 1024**2
    count, digest = 0, hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as incoming, path.open('xb') as outgoing:
        while chunk := incoming.read(4 * 1024**2):
            count += len(chunk)
            if count > maximum:
                raise ValueError('Pinned Qwen asset exceeds its allowed size.')
            outgoing.write(chunk)
            digest.update(chunk)
    if (size is not None and count != size) or digest.hexdigest() != checksum:
        raise ValueError('Pinned Qwen asset does not match the reviewed bytes.')
    return {'file': path.name, 'bytes': count, 'sha256': checksum, 'source_url': url}


def qwen(work, evidence):
    work.mkdir()
    lock_path = ROOT / 'packaging/qwen-setup/source-lock.json'
    lock = json.loads(lock_path.read_bytes())
    if sys.platform == 'win32':
        pin = lock['runtime']['archive']
    else:
        pin = {'url': LINUX_QWEN_URL, 'sha256': LINUX_QWEN_SHA}
    archive = work / 'runtime.zip'
    rows = [acquire_large(pin['url'], archive, pin['sha256'], pin.get('bytes'))]
    destination = work / 'runtime'
    destination.mkdir()
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        if len(members) > 4096 or sum(item.file_size for item in members) > 1024**3:
            raise ValueError('Pinned Qwen archive exceeds its extraction budget.')
        for item in members:
            name = PurePosixPath(item.filename.rstrip('/'))
            if (name.is_absolute() or '..' in name.parts or '\\' in item.filename
                    or ':' in item.filename or stat.S_ISLNK(item.external_attr >> 16)):
                raise ValueError('Unexpected Qwen archive path or link.')
            target = destination.joinpath(*name.parts)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open(item) as incoming, target.open('xb') as outgoing:
                    shutil.copyfileobj(incoming, outgoing)
    if sys.platform == 'win32':
        observed = {path.relative_to(destination).as_posix():
            {'bytes': path.stat().st_size, 'sha256': public.sha(path)}
            for path in destination.rglob('*') if path.is_file()}
        if observed != lock['runtime']['files']:
            raise ValueError('The Windows Qwen archive does not match its complete source lock.')
    servers = list(destination.rglob('llama-server.exe' if sys.platform == 'win32' else 'llama-server'))
    if len(servers) != 1:
        raise ValueError('Expected exactly one pinned Qwen server.')
    server, = servers
    server.chmod(server.stat().st_mode | stat.S_IXUSR)
    for name, pin in lock['model']['files'].items():
        rows.append(acquire_large(pin['url'], work / name, pin['sha256'], pin['bytes']))
    public.write_json(evidence / 'qwen-acquisition.json', {
        'source_lock_sha256': public.sha(lock_path), 'files': rows,
        'runtime_files': public.inventory(destination), 'model_revision': lock['model']['revision']})
    return server, work / 'model-00001-of-00002.gguf'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--asr-only', action='store_true', help='Do not acquire unrelated Qwen assets.')
    args = parser.parse_args(argv)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if head != args.source_commit:
        raise ValueError('Runtime acquisition must bind the exact checked-out product source.')
    root = args.destination.resolve()
    root.mkdir(exist_ok=False)
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    asr_root = root / 'asr'
    asr_root.mkdir()
    manifest = asr(asr_root, evidence, head)
    values = {'CARR_RES12_PUBLIC_ASR_MANIFEST': str(manifest),
        'CARR_RES12_PUBLIC_ASR_MANIFEST_SHA256': public.sha(manifest)}
    if not args.asr_only:
        server, model = qwen(root / 'qwen', evidence)
        values.update(CARR_RES12_QWEN_SERVER=str(server), CARR_RES12_QWEN_MODEL=str(model))
    if os.environ.get('GITHUB_ENV'):
        with open(os.environ['GITHUB_ENV'], 'a', encoding='utf-8') as stream:
            for key, value in values.items():
                stream.write(key + '=' + value + '\n')
    print(json.dumps(values, indent=2))


if __name__ == '__main__':
    main()
