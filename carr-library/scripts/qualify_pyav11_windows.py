"""Build and exercise exact PyAV11 against its upstream Windows FFmpeg SDK.

This isolated dependency qualification does not load models, alter the shipping
dependency lock, or authorize redistribution of the SDK or repaired wheel.
Only the evidence directory is uploaded by the companion workflow.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import ssl
import stat
import struct
import subprocess
import sys
import tarfile
from time import monotonic, sleep
import traceback
import urllib.request
import wave
import zipfile


PROJECT = Path(__file__).resolve().parents[1]
LOCK = PROJECT / 'packaging/pyav11-windows-build-lock.json'
PE_MACHINE = 0x8664
FFMPEG = ('avcodec', 'avdevice', 'avfilter', 'avformat', 'avutil', 'swresample', 'swscale')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, data):
    raw = (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode('utf-8')
    with Path(path).open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def lock():
    data = json.loads(LOCK.read_bytes())
    require(data['schema'] == 'resonance-pyav11-windows-build/1', 'Unexpected build lock.')
    return data


def native_host():
    require(sys.platform == 'win32' and sys.version_info[:2] == (3, 11)
            and struct.calcsize('P') == 8, 'Use native Windows x64 CPython3.11.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Use Python -I -B.')


def snapshot(work):
    head = subprocess.check_output(['git', '-C', str(PROJECT.parent), 'rev-parse', 'HEAD'], text=True).strip()
    require(head == os.environ['GITHUB_SHA'], 'Checkout differs from the triggering commit.')
    return {'source_commit': head, 'script_sha256': digest(__file__), 'lock_sha256': digest(LOCK),
            'python': sys.version, 'executable': sys.executable, 'platform': platform.platform(),
            'work': str(work), 'image_version': os.environ.get('ImageVersion'),
            'application_dependency_changes': False, 'models_downloaded': False,
            'native_binary_redistribution': 'NOT_QUALIFIED'}


def safe_name(value, allowed_roots):
    require('\\' not in value and ':' not in value and '\x00' not in value,
            'Archive member has an invalid Windows path.')
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.parts and path.parts[0] in allowed_roots
            and '..' not in path.parts, 'Archive member escapes its fixed roots.')
    devices = {'con', 'prn', 'aux', 'nul', *(f'com{i}' for i in range(1, 10)),
               *(f'lpt{i}' for i in range(1, 10))}
    require(all(part and part == part.rstrip(' .') and part.split('.')[0].casefold() not in devices
                for part in path.parts), 'Archive member has an ambiguous Windows component.')
    return path


def archive_inventory(archive, allowed_roots, destination=None):
    seen, files, directories, total = set(), [], [], 0
    if destination is not None:
        destination.mkdir(exist_ok=False)
    with tarfile.open(archive, 'r:gz') as source:
        for member in source:
            path = safe_name(member.name, allowed_roots)
            name = path.as_posix()
            require(name.casefold() not in seen, 'Archive has a repeated or case-colliding member.')
            seen.add(name.casefold())
            require(member.isdir() or member.isreg(), 'Archive links and special files are forbidden.')
            require(not getattr(member, 'sparse', None), 'Sparse archive entries are unsupported.')
            target = destination.joinpath(*path.parts) if destination is not None else None
            if member.isdir():
                directories.append(name)
                if target is not None:
                    target.mkdir(parents=True, exist_ok=True)
                continue
            require(0 <= member.size <= 256 * 1024 * 1024, 'Archive member exceeds its bound.')
            total += member.size
            require(total <= 1024 * 1024 * 1024 and len(files) < 10000, 'Archive exceeds its total bound.')
            h, count, header = hashlib.sha256(), 0, b''
            output = None
            try:
                if target is not None:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    output = target.open('xb')
                with source.extractfile(member) as stream:
                    while block := stream.read(1024 * 1024):
                        count += len(block)
                        require(count <= member.size, 'Archive member size changed.')
                        h.update(block)
                        if len(header) < 65536:
                            header += block[:65536 - len(header)]
                        if output is not None:
                            output.write(block)
            finally:
                if output is not None:
                    output.close()
            require(count == member.size, 'Archive member is truncated.')
            item = {'path': name, 'bytes': count, 'sha256': h.hexdigest()}
            if name.casefold().endswith(('.dll', '.exe')):
                require(header[:2] == b'MZ' and len(header) >= 64, 'Expected a native PE file.')
                offset = struct.unpack_from('<I', header, 0x3c)[0]
                require(offset + 6 <= len(header) and header[offset:offset + 4] == b'PE\0\0'
                        and struct.unpack_from('<H', header, offset + 4)[0] == PE_MACHINE,
                        'SDK native file is not AMD64.')
                item['pe_machine'] = 'AMD64'
            if name.endswith('.lib'):
                require(header.startswith(b'!<arch>\n'), 'Expected a COFF import library.')
            files.append(item)
    return {'files': files, 'directories': directories, 'regular_files': len(files),
            'uncompressed_bytes': total, 'sha256': digest(archive)}


def download(item, directory):
    target = directory / item['filename']
    require(item['url'].startswith(('https://github.com/PyAV-Org/pyav-ffmpeg/releases/download/',
                                    'https://files.pythonhosted.org/')),
            'Unexpected acquisition origin.')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    request = urllib.request.Request(item['url'], headers={'User-Agent': 'Resonance-PyAV11-Qualification/1'})
    size = 0
    with urllib.request.urlopen(request, context=context, timeout=60) as response, target.open('xb') as output:
        require(response.url.startswith('https://'), 'Download redirected outside HTTPS.')
        while block := response.read(1024 * 1024):
            size += len(block)
            require(size <= item['bytes'], 'Pinned download exceeds its exact byte count.')
            output.write(block)
        output.flush()
        os.fsync(output.fileno())
    require(size == item['bytes'] and digest(target) == item['sha256'], 'Pinned artifact differs.')
    return target


def run(work, name, args, *, environment=None, cwd=None, timeout=600, accepted=(0,)):
    # Reuse the application's existing owned Windows process family lifecycle.
    # This parent-only import does not enter the separate installed PyAV child.
    source_path = str(PROJECT / 'src')
    if source_path not in sys.path:
        sys.path.insert(0, source_path)
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioCleanupPending
    env = {key: value for key, value in (environment or os.environ).items()
           if not key.upper().startswith(('PYTHON', 'PIP_'))
           and key.upper() not in ('FFREPORT', 'SSLKEYLOGFILE')}
    env.update(PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', PIP_CONFIG_FILE=os.devnull,
               PIP_NO_INDEX='1', PIP_DISABLE_PIP_VERSION_CHECK='1')
    path, started = work / 'evidence' / (name + '.log'), monotonic()
    print('START: ' + name, flush=True)
    with path.open('xb') as stream:
        child = start_owned_process([str(arg) for arg in args], cwd=cwd or work, env=env,
                                    stdout=stream, stderr=stream)
        try:
            deadline = monotonic() + timeout
            while child.poll() is None:
                require(monotonic() < deadline, 'Owned process deadline exceeded: ' + name)
                require(path.stat().st_size <= 64 * 1024 * 1024, 'Process log exceeded its bound.')
                sleep(.1)
            code = child.returncode
        finally:
            try:
                stop_owned_process(child)
            except AudioCleanupPending as error:
                wait_for_cleanup(error)
    write_json(work / 'evidence' / (name + '.json'), {
        'command': [str(arg) for arg in args], 'returncode': code,
        'elapsed_seconds': monotonic() - started, 'log_sha256': digest(path)})
    require(code in accepted, 'Owned process failed: ' + name)
    print('COMPLETED: ' + name, flush=True)


def python_at(work, name):
    return work / name / 'Scripts/python.exe'


def pip(python, *args):
    return [python, '-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check', *args]


def prepare(work):
    require(not work.exists(), 'Qualification requires a new isolated work directory.')
    work.mkdir(parents=True)
    evidence, inputs = work / 'evidence', work / 'inputs'
    evidence.mkdir()
    inputs.mkdir()
    pins = lock()
    write_json(evidence / 'source-binding.json', snapshot(work))
    for item in [pins['sdk'], pins['source'], *pins['build_tools']]:
        download(item, inputs)
    sdk = archive_inventory(inputs / pins['sdk']['filename'], {'bin', 'include', 'lib'}, work / 'sdk')
    require(sdk['regular_files'] == pins['sdk']['regular_files']
            and sdk['uncompressed_bytes'] == pins['sdk']['uncompressed_bytes'], 'SDK inventory differs.')
    members = {item['path'] for item in sdk['files']}
    require(all('lib/' + name + '.lib' in members for name in FFMPEG)
            and 'include/libavcodec/avcodec.h' in members, 'Required SDK headers/import libraries are absent.')
    write_json(evidence / 'sdk-inventory.json', sdk)
    source = archive_inventory(inputs / pins['source']['filename'], {'av-11.0.0'}, work / 'source')
    write_json(evidence / 'source-inventory.json', source)
    raw = (work / 'source/av-11.0.0/setup.py').read_bytes()
    require(hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
            == 'b9e9ba2d4fe5c4343d5a936904e660d965a3f1b3', 'Source setup differs from reviewed upstream11.')
    run(work, 'create-build-environment', [sys.executable, '-I', '-B', '-m', 'venv', work / 'build-env'])
    requirements = work / 'build-requirements.txt'
    requirements.write_text(''.join(f"{item['name']}=={item['version']} --hash=sha256:{item['sha256']}\n"
                                   for item in pins['build_tools']), encoding='ascii')
    run(work, 'install-build-tools', pip(python_at(work, 'build-env'), 'install', '--no-index', '--no-deps',
        '--no-cache-dir', '--no-compile', '--require-hashes', '--find-links', inputs, '-r', requirements))
    run(work, 'build-tools-pip-check', pip(python_at(work, 'build-env'), 'check'))
    write_json(evidence / 'prepared.json', {'status': 'PREPARED', 'source': pins['source'],
        'sdk': pins['sdk'], 'build_tools': pins['build_tools'], 'native_pyav_execution': 'NOT_RUN'})


def build(work):
    pins = lock()
    compiler = shutil.which('cl.exe')
    require(compiler is not None, 'Initialize the existing MSVC x64 developer environment.')
    write_json(work / 'evidence/compiler-identity.json', {'path': compiler, 'sha256': digest(compiler),
        'VCToolsVersion': os.environ.get('VCToolsVersion'), 'WindowsSDKVersion': os.environ.get('WindowsSDKVersion'),
        'VSCMD_ARG_TGT_ARCH': os.environ.get('VSCMD_ARG_TGT_ARCH')})
    require(os.environ.get('VSCMD_ARG_TGT_ARCH') == 'x64', 'MSVC target architecture is not x64.')
    run(work, 'compiler-version', [compiler, '/Bv'], accepted=(0, 2))
    env = dict(os.environ)
    env['INCLUDE'] = str(work / 'sdk/include') + os.pathsep + env.get('INCLUDE', '')
    env['LIB'] = str(work / 'sdk/lib') + os.pathsep + env.get('LIB', '')
    raw, repaired = work / 'raw-wheel', work / 'repaired-wheel'
    raw.mkdir()
    repaired.mkdir()
    python = python_at(work, 'build-env')
    run(work, 'build-av11', pip(python, 'wheel', '--no-index', '--no-deps', '--no-build-isolation',
        '--no-cache-dir', '--wheel-dir', raw, work / 'source/av-11.0.0'),
        environment=env, timeout=1200)
    wheels = list(raw.glob('av-11.0.0-cp311-cp311-win_amd64.whl'))
    require(len(wheels) == 1, 'Expected one native CPython3.11 Windows AMD64 wheel.')
    run(work, 'delvewheel-repair', [python, '-I', '-B', '-m', 'delvewheel', 'repair',
        '--add-path', work / 'sdk/bin', '-w', repaired, wheels[0]], timeout=300)
    outputs = list(repaired.glob('av-11.0.0-cp311-cp311-win_amd64.whl'))
    require(len(outputs) == 1, 'Repair did not produce the expected native wheel.')
    run(work, 'delvewheel-show', [python, '-I', '-B', '-m', 'delvewheel', 'show', outputs[0]])
    expected = json.loads((work / 'evidence/sdk-inventory.json').read_bytes())['files']
    actual = {path.relative_to(work / 'sdk').as_posix(): path for path in (work / 'sdk').rglob('*') if path.is_file()}
    require(set(actual) == {item['path'] for item in expected}, 'SDK member inventory changed during build.')
    for item in expected:
        require(digest(actual[item['path']]) == item['sha256'], 'SDK file changed during build.')
    require(digest(work / 'inputs' / pins['source']['filename']) == pins['source']['sha256'], 'Source archive changed.')
    write_json(work / 'evidence/built-wheel.json', {'status': 'BUILT', 'filename': outputs[0].name,
        'bytes': outputs[0].stat().st_size, 'sha256': digest(outputs[0]), 'raw_wheel_sha256': digest(wheels[0]),
        'sdk_bytes_unchanged': True, 'source_archive_sha256': pins['source']['sha256'],
        'native_pyav_execution': 'NOT_RUN', 'native_binary_redistribution': 'NOT_QUALIFIED'})


def qualify(work):
    pins = lock()
    built = json.loads((work / 'evidence/built-wheel.json').read_bytes())
    wheel = work / 'repaired-wheel' / built['filename']
    require(digest(wheel) == built['sha256'], 'Repaired wheel changed.')
    run(work, 'create-clean-runtime', [sys.executable, '-I', '-B', '-m', 'venv', work / 'runtime'])
    tools = [item for item in pins['build_tools'] if item['name'] in ('pip', 'setuptools', 'wheel', 'numpy')]
    requirements = work / 'runtime-requirements.txt'
    requirements.write_text(''.join(f"{item['name']}=={item['version']} --hash=sha256:{item['sha256']}\n" for item in tools)
                           + f"av==11.0.0 --hash=sha256:{built['sha256']}\n", encoding='ascii')
    python = python_at(work, 'runtime')
    run(work, 'install-clean-runtime', pip(python, 'install', '--no-index', '--no-deps', '--require-hashes',
        '--no-cache-dir', '--no-compile', '--find-links', work / 'inputs',
        '--find-links', work / 'repaired-wheel', '-r', requirements))
    run(work, 'runtime-pip-check', pip(python, 'check'))
    env = dict(os.environ)
    env['PATH'] = os.pathsep.join((str(Path(sys.base_prefix)), str(Path(os.environ['SystemRoot']) / 'System32'),
                                  os.environ['SystemRoot']))
    run(work, 'native-import-decode', [python, '-I', '-B', __file__, 'native-smoke', '--work', work],
        environment=env, timeout=120)
    report = json.loads((work / 'evidence/native-smoke.json').read_bytes())
    require(report['status'] == 'PASS', 'Actual native smoke did not complete.')
    write_json(work / 'evidence/qualification.json', {'status': 'PASS', **snapshot(work),
        'built_wheel': built, 'native_import_decode': report, 'actual_musicgen_inference': 'NOT_RUN',
        'app55_distribution_modified': False, 'model_downloads': False,
        'native_payload_uploads': False, 'native_binary_redistribution': 'NOT_QUALIFIED'})


def loaded_modules():
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    psapi.EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE),
                                       wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    psapi.EnumProcessModules.restype = wintypes.BOOL
    modules, required = (wintypes.HMODULE * 4096)(), wintypes.DWORD()
    require(psapi.EnumProcessModules(kernel.GetCurrentProcess(), modules, ctypes.sizeof(modules),
                                    ctypes.byref(required)), 'Cannot enumerate this process native modules.')
    require(required.value <= ctypes.sizeof(modules), 'Native module inventory exceeds its bound.')
    paths = []
    for handle in modules[:required.value // ctypes.sizeof(wintypes.HMODULE)]:
        name = ctypes.create_unicode_buffer(32768)
        size = kernel.GetModuleFileNameW(handle, name, len(name))
        require(0 < size < len(name), 'Cannot bind a loaded native module path.')
        paths.append(Path(name.value).resolve(strict=True))
    return paths


def native_smoke(work):
    prefix = (work / 'runtime').resolve(strict=True)
    require(Path(sys.prefix).resolve(strict=True) == prefix, 'Native test is outside its clean runtime.')
    require(str(work / 'sdk/bin').casefold() not in os.environ.get('PATH', '').casefold(), 'SDK is on runtime PATH.')
    import av
    import numpy
    require(av.__version__ == '11.0.0' and numpy.__version__ == '1.26.4', 'Wrong native runtime version.')
    require(Path(av.__file__).resolve().is_relative_to(prefix)
            and Path(numpy.__file__).resolve().is_relative_to(prefix), 'Package origin is outside clean runtime.')
    expected = {'pip': '24.3.1', 'setuptools': '68.2.2', 'wheel': '0.43.0', 'numpy': '1.26.4', 'av': '11.0.0'}
    actual = {dist.metadata['Name'].lower(): dist.version for dist in importlib.metadata.distributions()}
    require(actual == expected, 'The runtime contains unexpected or unpinned Python distributions.')
    built = json.loads((work / 'evidence/built-wheel.json').read_bytes())
    wheel = work / 'repaired-wheel' / built['filename']
    require(digest(wheel) == built['sha256'], 'Native test wheel changed.')
    dist = importlib.metadata.distribution('av')
    members = []
    with zipfile.ZipFile(wheel) as archive:
        for item in archive.infolist():
            if item.is_dir() or item.filename.endswith('.dist-info/RECORD'):
                continue
            path = Path(dist.locate_file(item.filename)).resolve(strict=True)
            require(path.is_relative_to(prefix) and path.read_bytes() == archive.read(item),
                    'Installed PyAV member differs from the repaired wheel.')
            members.append({'path': item.filename, 'bytes': item.file_size, 'sha256': digest(path)})
    write_json(work / 'evidence/installed-wheel-members.json', members)
    pcm = b''.join(struct.pack('<hh', ((i * 113) % 20001) - 10000, ((i * 71) % 16001) - 8000)
                   for i in range(16000))
    wav = work / 'synthetic-input.wav'
    with wave.open(str(wav), 'wb') as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(pcm)

    def decode(path):
        blocks, samples = [], 0
        with av.open(str(path), mode='r') as container:
            require(len(container.streams.audio) == 1, 'Expected one native audio stream.')
            for frame in container.decode(audio=0):
                require(frame.sample_rate == 16000 and frame.layout.name == 'stereo'
                        and frame.format.name == 's16', 'Decoded PCM format differs.')
                array = frame.to_ndarray()
                require(array.dtype == numpy.dtype('int16'), 'Decoded array is not exact16-bit PCM.')
                blocks.append(array.tobytes())
                samples += frame.samples
        require(samples == 16000 and b''.join(blocks) == pcm, 'Decoded PCM differs from the deterministic input.')
        return {'frames': samples, 'rate': 16000, 'channels': 2, 'pcm_sha256': hashlib.sha256(pcm).hexdigest()}

    wav_result = decode(wav)
    flac = work / 'synthetic-roundtrip.flac'
    with av.open(str(wav), mode='r') as source, av.open(str(flac), mode='w', format='flac') as target:
        stream = target.add_stream('flac', rate=16000)
        stream.layout = 'stereo'
        for frame in source.decode(audio=0):
            for packet in stream.encode(frame):
                target.mux(packet)
        for packet in stream.encode(None):
            target.mux(packet)
    flac_result = decode(flac)
    sdk = json.loads((work / 'evidence/sdk-inventory.json').read_bytes())
    names = {Path(item['path']).name.casefold() for item in sdk['files'] if item['path'].endswith('.dll')}
    wheel_dlls = {Path(item['path']).name.casefold() for item in members if item['path'].endswith('.dll')}
    native = []
    for path in loaded_modules():
        if path.name.casefold() in names | wheel_dlls:
            require(path.is_relative_to(prefix), 'A foreign SDK or FFmpeg DLL entered the clean runtime.')
            native.append({'path': str(path), 'sha256': digest(path)})
    require(all(any(Path(item['path']).name.casefold().startswith(name + '-') for item in native)
                for name in FFMPEG), 'A required FFmpeg native library was not observed in the process.')
    write_json(work / 'evidence/native-smoke.json', {'status': 'PASS', 'python': sys.version,
        'platform': platform.platform(), 'installed_prefix': str(prefix), 'av_origin': av.__file__,
        'numpy_origin': numpy.__file__, 'distributions': actual, 'ffmpeg_library_versions': av.library_versions,
        'loaded_ffmpeg_dependencies': native, 'installed_wheel_members': len(members),
        'wav_decode': wav_result, 'flac_encode_decode': flac_result,
        'actual_musicgen_inference': 'NOT_RUN', 'synthetic_audio_only': True})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('prepare', 'build', 'qualify', 'native-smoke'))
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    native_host()
    work = args.work.absolute()
    require('..' not in work.parts and not work.is_symlink(), 'Use an ordinary absolute work directory.')
    try:
        {'prepare': prepare, 'build': build, 'qualify': qualify, 'native-smoke': native_smoke}[args.stage](work)
    except BaseException as error:
        evidence = work / 'evidence'
        if evidence.is_dir():
            write_json(evidence / (args.stage + '-failure.json'), {'status': 'FAIL', 'stage': args.stage,
                'error': str(error), 'traceback': traceback.format_exc(), 'native_musicgen_inference': 'NOT_RUN'})
        raise


if __name__ == '__main__':
    main()
