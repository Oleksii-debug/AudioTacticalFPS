#!/usr/bin/env python3
"""Acquire and qualify a separate public-source OmniVoice CPU DLL.

No application build, installation, model download or profile registration.
All native artifacts remain observations until separately admitted.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from res02_omnivoice_cpu_pe import inspect_file, require_runtime
from res02_omnivoice_cpu_abi import layout_source, verify_layout
import res02_omnivoice_cpu_affinity as affinity

PRODUCT_COMMIT = '4fb660975d74a13e4d20b484bfb60d2715fb83b4'
PRODUCT_TREE = 'b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c'
PRODUCT_SOURCE = 'c0bbd74f553e238af8c39d2030144f75dd8e7620'
SOURCE_PATHS = ('carr-library/src', 'carr-library/bootstrap', 'carr-library/packaging',
                'carr-library/scripts', 'carr-library/tests', 'carr-library/pyproject.toml')
MAX_LOG = 32 * 1024**2
MAX_PRIMARY_DIAGNOSTIC = 256 * 1024
MAX_SOURCE_FILE = 128 * 1024**2
MIN_FREE = 8 * 1024**3
MAX_EXPANDED = 2 * 1024**3
LOCK_PATH = HERE.parent / 'packaging/omnivoice-cpu/source-lock.json'
GIT = None


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def unique(pairs):
    values = {}
    for name, value in pairs:
        if name in values:
            raise ValueError('Duplicate receipt/lock keys are not accepted.')
        values[name] = value
    return values


@contextmanager
def closing_primary(stream):
    first = None
    try:
        yield stream
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            stream.close()
        except BaseException as error:
            if first is None:
                raise
            first.add_note('Secondary close failure: ' + repr(error))


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + '\n').encode('utf-8')
    with closing_primary(Path(path).open('xb')) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def read_json(path, maximum=1024**2):
    with Path(path).open('rb') as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError('JSON exceeds its byte bound.')
    return json.loads(raw, object_pairs_hook=unique)


def plain(path, *, directory=False):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError('Use an absolute path.')
    for component in (path, *path.parents):
        info = component.lstat()
        if component.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Linked/reparse input paths are not accepted.')
    info = path.stat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError('Unexpected file type.')
    return path.resolve(strict=True)


def new_directory(path, excluded=()):
    path = Path(path)
    parent = plain(path.parent, directory=True)
    if not path.is_absolute() or path.name in ('', '.', '..') or os.path.lexists(path):
        raise ValueError('Choose a new absolute output directory.')
    resolved = parent / path.name
    if any(resolved.is_relative_to(root) or root.is_relative_to(resolved) for root in excluded):
        raise ValueError('Build/evidence directories must not overlap source or each other.')
    if any((ancestor / '.git').exists() for ancestor in (parent, *parent.parents)):
        raise ValueError('Build/evidence directories must be outside Git worktrees.')
    resolved.mkdir()
    return resolved


def git_environment():
    environment = dict(os.environ)
    for key in tuple(environment):
        if key.startswith('GIT_'):
            environment.pop(key)
    environment.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_TERMINAL_PROMPT='0')
    return environment


def git(root, *args):
    executable = GIT or shutil.which('git')
    if not executable:
        raise RuntimeError('Git is required for exact source admission.')
    command = [executable, '--no-optional-locks', '-c', 'core.autocrlf=false',
               '-c', 'core.fsmonitor=false', '-C', str(root), *args]
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=git_environment(), timeout=60, check=True)
    if len(result.stdout) > 16 * 1024**2:
        raise ValueError('Git source observation exceeds its byte bound.')
    return result.stdout


def verify_repository(root, commit, tree=None, *, paths=(), gitlinks=None):
    root = plain(root, directory=True)
    if not re.fullmatch('[a-f0-9]{40}', commit):
        raise ValueError('An exact immutable source commit is required.')
    if git(root, 'rev-parse', 'HEAD').decode().strip() != commit:
        raise ValueError('Source commit mismatch.')
    actual_tree = git(root, 'rev-parse', 'HEAD^{tree}').decode().strip()
    if tree is not None and actual_tree != tree:
        raise ValueError('Source tree mismatch.')
    suffix = ['--', *paths] if paths else []
    if git(root, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored', *suffix):
        raise ValueError('Source contains tracked, ignored or untracked changes.')
    entries = git(root, 'ls-files', '--stage', '-z', *suffix).split(b'\0')
    inventory, total = {}, 0
    for entry in filter(None, entries):
        metadata, raw_name = entry.split(b'\t', 1)
        mode, expected, stage = metadata.decode('ascii').split()
        name = raw_name.decode('utf-8')
        if stage != '0':
            raise ValueError('Unmerged source entry.')
        if mode == '160000':
            if (gitlinks or {}).get(name) != expected:
                raise ValueError('Unexpected or changed source gitlink.')
            continue
        if mode not in ('100644', '100755'):
            raise ValueError('Source symlink or unsupported entry.')
        path = plain(root / name)
        size = path.stat().st_size
        total += size
        if size > MAX_SOURCE_FILE or total > 512 * 1024**2:
            raise ValueError('Source inventory exceeds its bounded scope.')
        hashed = hashlib.sha1(b'blob ' + str(size).encode('ascii') + b'\0')
        with path.open('rb') as stream:
            while block := stream.read(1024**2):
                hashed.update(block)
        if hashed.hexdigest() != expected:
            raise ValueError('Actual source bytes differ from the Git object: ' + name)
        inventory[name] = expected
    if not inventory:
        raise ValueError('Empty executable source inventory.')
    return dict(commit=commit, tree=actual_tree, files=inventory, bytes=total)


def product_binding(expected_product=None):
    """A caller's compiled source tuple is an identity check, never runtime authority."""
    if expected_product is None:
        return PRODUCT_COMMIT, PRODUCT_TREE, PRODUCT_SOURCE
    if (type(expected_product) is not tuple or len(expected_product) != 3
            or any(type(item) is not str or re.fullmatch('[0-9a-f]{40}', item) is None
                   for item in expected_product)):
        raise ValueError('Expected product must be an exact commit/tree/source tuple.')
    return expected_product


def source_admission(product, control_commit, *, expected_product=None):
    selected_commit, selected_tree, selected_source = product_binding(expected_product)
    if not sys.flags.isolated or not sys.dont_write_bytecode or sys.flags.utf8_mode != 1:
        raise ValueError('Use -I -B -X utf8 for the controller.')
    if list(importlib.metadata.distributions(name='universal-research-library')):
        raise ValueError('The application distribution must remain uninstalled.')
    product = plain(product, directory=True)
    control = plain(HERE.parents[1], directory=True)
    if product == control or product.is_relative_to(control) or control.is_relative_to(product):
        raise ValueError('Use separate control and exact product checkouts.')
    identities = dict(
        control=verify_repository(control, control_commit, paths=SOURCE_PATHS),
        product=verify_repository(product, selected_commit, selected_tree, paths=SOURCE_PATHS))
    if git(product, 'rev-parse', 'HEAD:carr-library/src').decode().strip() != selected_source:
        raise ValueError('Application source identity changed.')
    return control, product, identities

def load_process_helpers(product):
    if 'carr_library' in sys.modules or 'bootstrap' in sys.modules:
        raise ValueError('Process helpers were imported before source admission.')
    sys.path[:0] = [str(product / 'carr-library/src'), str(product / 'carr-library')]
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioCleanupPending
    for name, module in tuple(sys.modules.items()):
        if name.startswith('carr_library'):
            file = getattr(module, '__file__', None)
            if file and not Path(file).resolve().is_relative_to(product / 'carr-library/src'):
                raise ValueError('A loaded product helper has another source origin.')
    return start_owned_process, stop_owned_process, wait_for_cleanup, AudioCleanupPending


def command_log_observation(path):
    """Read one settled original stream; bounded literal output is never executed."""
    path = plain(path)
    before = path.stat()
    def identity(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if before.st_size > MAX_LOG:
        raise ValueError('The original command diagnostic exceeds its full-log bound.')
    hashed, count, payload = hashlib.sha256(), 0, bytearray()
    with closing_primary(path.open('rb')) as stream:
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError('The original command diagnostic changed on open.')
        while block := stream.read(1024**2):
            count += len(block)
            if count > MAX_LOG or count > before.st_size:
                raise ValueError('The original command diagnostic grew during observation.')
            hashed.update(block)
            if before.st_size <= MAX_PRIMARY_DIAGNOSTIC:
                payload.extend(block)
        if count != before.st_size or identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError('The original command diagnostic changed during observation.')
    if identity(path.stat()) != identity(before):
        raise ValueError('The original command diagnostic pathname changed.')
    result = dict(path=path.name, bytes=count, sha256=hashed.hexdigest(),
                  content_status='NOT_EMITTED_SIZE_BOUND')
    if count <= MAX_PRIMARY_DIAGNOSTIC:
        try:
            result.update(content_status='FULL_UTF8', text=bytes(payload).decode('utf-8'))
        except UnicodeDecodeError:
            result.update(content_status='FULL_BASE64',
                          base64=base64.b64encode(payload).decode('ascii'))
    return result


def emit_failed_command_diagnostic(row, stdout, stderr):
    """Keep each failed tool's original observations in one inert ASCII JSON line."""
    value = dict(schema='res02-omnivoice-command-diagnostic/1', command=dict(row),
                 streams={})
    for label, path in (('stdout', stdout), ('stderr', stderr)):
        try:
            value['streams'][label] = command_log_observation(path)
        except BaseException as error:
            # Still attempt the other original stream. This observer grants no
            # success verdict and does not replace the command's first failure.
            value['streams'][label] = dict(path=path.name, content_status='OBSERVATION_FAILED',
                error_type=type(error).__name__, error=str(error))
    print('OMNIVOICE_FAILED_COMMAND_DIAGNOSTIC ' +
          json.dumps(value, ensure_ascii=True, sort_keys=True), flush=True)


def require_observed_runtime(image, path):
    """Retain a rejected image's original bounded metadata in the primary log."""
    try:
        return require_runtime(image)
    except BaseException as first:
        try:
            value = dict(schema='res02-omnivoice-rejected-pe-diagnostic/1',
                         error_type=type(first).__name__, error=str(first),
                         observation=command_log_observation(path))
            print('OMNIVOICE_REJECTED_PE_DIAGNOSTIC ' +
                  json.dumps(value, ensure_ascii=True, sort_keys=True), flush=True)
        except BaseException as diagnostic:
            first.add_note('Secondary rejected-PE diagnostic failure: ' + repr(diagnostic))
        raise


class Commands:
    def __init__(self, directory, helpers, deadline, *, minimum_free=512 * 1024**2):
        self.directory, self.helpers, self.deadline = Path(directory), helpers, deadline
        self.minimum_free, self.rows = minimum_free, []

    def run(self, label, arguments, *, cwd, env=None, timeout=1800):
        if not re.fullmatch('[a-z0-9-]+', label) or any(type(x) is not str for x in arguments):
            raise ValueError('Choose a fixed command label and string argument vector.')
        start, stop, settle, pending_type = self.helpers
        prefix = f'{len(self.rows):02d}-{label}'
        out_path, err_path = self.directory / (prefix + '.stdout.log'), self.directory / (prefix + '.stderr.log')
        row = dict(label=label, argv=arguments, cwd=str(cwd),
                   started_utc=datetime.now(timezone.utc).isoformat(), status='STARTING')
        started, process, first, code = time.monotonic(), None, None, None
        end = min(self.deadline, started + timeout)
        if end <= started:
            raise TimeoutError('The producer deadline was reached before spawn.')
        with closing_primary(out_path.open('xb')) as output, closing_primary(err_path.open('xb')) as errors:
            try:
                process = start(arguments, cwd=cwd, env=env, stdout=output, stderr=errors)
                row.update(pid=process.pid, status='RUNNING')
                while True:
                    code = process.poll()
                    if out_path.stat().st_size + err_path.stat().st_size > MAX_LOG:
                        raise RuntimeError('The command exceeded its full-log byte bound.')
                    if time.monotonic() > end:
                        raise TimeoutError('The owned command exceeded its time bound.')
                    if shutil.disk_usage(self.directory).free < self.minimum_free:
                        raise OSError('The owned build is approaching its free-space bound.')
                    if code is not None:
                        break
                    time.sleep(.1)
                if code:
                    raise RuntimeError(f'{label} exited with status {code}; original logs are retained.')
            except BaseException as error:
                first = error
            finally:
                if process is not None:
                    try:
                        stop(process)
                    except pending_type as error:
                        try:
                            settle(error)
                        except BaseException as cleanup:
                            error.add_note('Secondary settlement failure: ' + repr(cleanup))
                        if first is None:
                            first = error
                        else:
                            first.add_note('Secondary process cleanup failure: ' + repr(error))
                    except BaseException as error:
                        if first is None:
                            first = error
                        else:
                            first.add_note('Secondary process cleanup failure: ' + repr(error))
                try:
                    elapsed = time.monotonic() - started
                except BaseException as error:
                    elapsed = None
                    if first is None:
                        first = error
                    else:
                        first.add_note('Secondary command timing failure: ' + repr(error))
                row.update(exit_code=code, elapsed_seconds=elapsed,
                           status='FAIL' if first else 'PASS',
                           stdout=out_path.name, stderr=err_path.name)
                if first:
                    row['error'] = type(first).__name__ + ': ' + str(first)
                self.rows.append(row)
                try:
                    write_json(self.directory / (prefix + '.json'), row)
                except BaseException as error:
                    if first is None:
                        first = error
                    else:
                        first.add_note('Secondary command receipt failure: ' + repr(error))
                if first is not None:
                    try:
                        output.flush()
                        errors.flush()
                        emit_failed_command_diagnostic(row, out_path, err_path)
                    except BaseException as diagnostic:
                        first.add_note('Secondary primary-log diagnostic failure: ' + repr(diagnostic))
                    raise first
        return out_path


def allowed_url(value):
    row = urllib.parse.urlsplit(value)
    if (row.scheme != 'https' or row.username or row.password or row.port not in (None, 443)
            or row.fragment or row.hostname not in (
                'ziglang.org', 'github.com', 'release-assets.githubusercontent.com',
                'objects.githubusercontent.com', 'github-releases.githubusercontent.com')):
        raise ValueError('The fixed acquisition left its reviewed HTTPS hosts.')
    return value


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return super().redirect_request(request, fp, code, message, headers, allowed_url(newurl))


def download(row, destination, *, deadline, opener=None):
    opener = opener or urllib.request.build_opener(Redirects())
    hashed, count = hashlib.sha256(), 0
    request = urllib.request.Request(allowed_url(row['url']), headers={'Accept-Encoding': 'identity'})
    response = opener.open(request, timeout=30)
    with closing_primary(response), closing_primary(Path(destination).open('xb')) as output:
        if response.status != 200 or response.headers.get('Content-Encoding', 'identity') != 'identity':
            raise ValueError('Expected a complete unencoded archive response.')
        allowed_url(response.geturl())
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError('The pinned archive download exceeded its deadline.')
            block = response.read(min(1024**2, row['bytes'] - count + 1))
            if not block:
                break
            count += len(block)
            if count > row['bytes']:
                raise ValueError('The pinned archive exceeds its exact length.')
            output.write(block)
            hashed.update(block)
        output.flush()
        os.fsync(output.fileno())
    if count != row['bytes'] or hashed.hexdigest() != row['sha256']:
        raise ValueError('The pinned archive bytes differ from the exact official digest.')
    return dict(bytes=count, sha256=hashed.hexdigest(), url=row['url'])


def member_name(value):
    if (type(value) is not str or '\\' in value or ':' in value or '\0' in value
            or value.startswith('/') or '//' in value):
        raise ValueError('Unsafe archive member name.')
    parts = value.rstrip('/').split('/')
    reserved = {'con', 'prn', 'aux', 'nul', *(f'com{i}' for i in range(1, 10)),
                *(f'lpt{i}' for i in range(1, 10))}
    if (not parts or any(part in ('', '.', '..') or part[-1:] in (' ', '.')
                        or part.split('.')[0].casefold() in reserved for part in parts)):
        raise ValueError('Unsafe or aliased Windows archive member.')
    return PurePosixPath(*parts)


def extract_zip(archive, destination, row):
    if Path(archive).stat().st_size != row['bytes'] or digest(archive) != row['sha256']:
        raise ValueError('Only an exact verified tool archive may be extracted.')
    destination = Path(destination)
    destination.mkdir()
    seen, total, inventory, directories = set(), 0, {}, set()
    with closing_primary(zipfile.ZipFile(archive)) as packed:
        members = packed.infolist()
        if not 1 <= len(members) <= 50000:
            raise ValueError('Tool archive entry count is out of bounds.')
        for info in members:
            path = member_name(info.filename)
            key = str(path).casefold()
            mode = (info.external_attr >> 16) & 0xffff
            if (key in seen or stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)
                    or info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise ValueError('Ambiguous, linked or unsupported tool archive member.')
            seen.add(key)
            total += info.file_size
            if info.file_size > 256 * 1024**2 or total > MAX_EXPANDED:
                raise ValueError('Tool archive exceeds its expansion bound.')
            target = destination.joinpath(*path.parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                directories.add(path.as_posix())
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            hashed, count = hashlib.sha256(), 0
            with closing_primary(packed.open(info)) as incoming, closing_primary(target.open('xb')) as output:
                while block := incoming.read(1024**2):
                    count += len(block)
                    if count > info.file_size:
                        raise ValueError('Expanded archive member exceeds its declared bytes.')
                    output.write(block)
                    hashed.update(block)
                output.flush()
            if count != info.file_size:
                raise ValueError('Incomplete expanded archive member.')
            inventory[path.as_posix()] = dict(bytes=count, sha256=hashed.hexdigest())
        for directory in destination.rglob('*'):
            if directory.is_dir():
                directories.add(directory.relative_to(destination).as_posix())
    result = dict(files=inventory, directories=sorted(directories), bytes=total)
    verify_extracted(destination, result)
    return result


def verify_extracted(root, expected):
    root = Path(root)
    files, directories = {}, []
    for path in root.rglob('*'):
        if path.is_symlink() or getattr(path.lstat(), 'st_file_attributes', 0) & 0x400:
            raise ValueError('The extracted tool contains a new alias.')
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            directories.append(relative)
        elif path.is_file():
            files[relative] = dict(bytes=path.stat().st_size, sha256=digest(path))
        else:
            raise ValueError('The extracted tool contains an unsupported entry.')
    if files != expected['files'] or sorted(directories) != expected['directories']:
        raise ValueError('The complete extracted tool inventory changed.')


def cmake_literal(value):
    value = str(value).replace('\\', '/')
    if ']==]' in value or '\0' in value or '\n' in value or ';' in value:
        raise ValueError('Unsafe CMake path/value.')
    return '[==[' + value + ']==]'


def platform_rules_text():
    # CMake 3.31.8 resets these in Windows-GNU/Clang platform initialization.
    # CMAKE_USER_MAKE_RULES_OVERRIDE is loaded after that initialization and
    # before the first compiler check, including its try_compile projects.
    lines = []
    for language in ('C', 'CXX'):
        lines.extend([
            f'set(CMAKE_{language}_ARCHIVE_CREATE "<CMAKE_AR> ar qc <TARGET> <LINK_FLAGS> <OBJECTS>")',
            f'set(CMAKE_{language}_ARCHIVE_APPEND "<CMAKE_AR> ar q <TARGET> <LINK_FLAGS> <OBJECTS>")',
            f'set(CMAKE_{language}_ARCHIVE_FINISH "<CMAKE_AR> ar s <TARGET>")',
            f'set(CMAKE_{language}_FLAGS_RELEASE_INIT "-O2 -DNDEBUG")'])
    lines.append('set(CMAKE_RC_COMPILE_OBJECT '
                 '"<CMAKE_RC_COMPILER> rc /x /c 65001 <DEFINES> <INCLUDES> <FLAGS> /fo <OBJECT> <SOURCE>")')
    return '\n'.join(lines) + '\n'


def toolchain_text(zig, source):
    flags = ('-march=x86_64 -mtune=x86_64 -ffile-prefix-map="' + str(source).replace('\\', '/') + '"=/omnivoice '
             '-fdebug-prefix-map="' + str(source).replace('\\', '/') + '"=/omnivoice')
    rules = Path(source).parent / 'zig-rules.cmake'
    lines = [
        'set(CMAKE_SYSTEM_NAME Windows)', 'set(CMAKE_SYSTEM_PROCESSOR AMD64)',
        'set(CMAKE_C_COMPILER ' + cmake_literal(zig) + ')',
        'set(CMAKE_CXX_COMPILER ' + cmake_literal(zig) + ')',
        'set(CMAKE_C_COMPILER_ARG1 cc)', 'set(CMAKE_CXX_COMPILER_ARG1 c++)',
        'set(CMAKE_C_COMPILER_TARGET x86_64-windows-gnu)',
        'set(CMAKE_CXX_COMPILER_TARGET x86_64-windows-gnu)',
        'set(CMAKE_AR ' + cmake_literal(zig) + ')',
        'set(CMAKE_RANLIB ' + cmake_literal(zig) + ')',
        'set(CMAKE_LINKER ' + cmake_literal(zig) + ')',
        'set(CMAKE_RC_COMPILER ' + cmake_literal(zig) + ')',
        'set(CMAKE_USER_MAKE_RULES_OVERRIDE ' + cmake_literal(rules) + ')',
        'set(CMAKE_C_FLAGS_INIT ' + cmake_literal(flags) + ')',
        'set(CMAKE_CXX_FLAGS_INIT ' + cmake_literal(flags) + ')',
    ]
    for kind in ('SHARED', 'EXE'):
        lines.append(f'set(CMAKE_{kind}_LINKER_FLAGS_INIT '
                     '"-Wl,-Brepro,--dynamicbase,--high-entropy-va,--nxcompat,--subsystem,console,--strip-debug")')
    return '\n'.join(lines) + '\n'


def cmake_options():
    disabled = ('BUILD_SHARED_LIBS', 'GGML_BACKEND_DL', 'GGML_NATIVE', 'GGML_CCACHE',
                'GGML_OPENMP', 'GGML_OPENMP_FETCH', 'GGML_CPU_KLEIDIAI', 'GGML_CPU_ALL_VARIANTS',
                'GGML_SSE42', 'GGML_AVX', 'GGML_AVX2', 'GGML_AVX_VNNI', 'GGML_BMI2',
                'GGML_FMA', 'GGML_F16C', 'GGML_AVX512', 'GGML_AVX512_VBMI',
                'GGML_AVX512_VNNI', 'GGML_AVX512_BF16', 'GGML_AMX_TILE', 'GGML_AMX_INT8',
                'GGML_AMX_BF16', 'GGML_VULKAN', 'GGML_CUDA', 'GGML_HIP', 'GGML_SYCL',
                'GGML_MUSA', 'GGML_METAL', 'GGML_RPC', 'GGML_BLAS', 'GGML_LLAMAFILE',
                'GGML_ACCELERATE', 'GGML_CPU_HBM', 'GGML_CANN', 'GGML_WEBGPU', 'GGML_OPENVINO',
                'GGML_ET', 'GGML_ET_SYSEMU', 'GGML_OPENCL', 'GGML_HEXAGON', 'GGML_ZENDNN',
                'GGML_ZDNN', 'GGML_VIRTGPU', 'GGML_VIRTGPU_BACKEND',
                'GGML_BUILD_TESTS', 'GGML_BUILD_EXAMPLES', 'GGML_LTO',
                'CMAKE_FIND_USE_PACKAGE_REGISTRY', 'CMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY')
    return ['-DOMNIVOICE_SHARED=ON', '-DGGML_CPU=ON', '-DCMAKE_BUILD_TYPE=Release',
            '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON', '-DFETCHCONTENT_FULLY_DISCONNECTED=ON',
            '-DCMAKE_DISABLE_FIND_PACKAGE_CUDAToolkit=ON', '-DCMAKE_DISABLE_FIND_PACKAGE_OpenMP=ON',
            *('-D' + item + '=OFF' for item in disabled)]


def build_environment(tool_paths, git_exe, directory, epoch):
    keep = {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE',
            'TEMP', 'TMP', 'PATHEXT'}
    environment = {key: value for key, value in os.environ.items() if key.upper() in keep}
    system = Path(os.environ['SYSTEMROOT'])
    environment.update(
        PATH=os.pathsep.join([*(str(Path(path).parent) for path in tool_paths),
                              str(Path(git_exe).parent), str(system / 'System32'), str(system)]),
        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0',
        SOURCE_DATE_EPOCH=str(epoch), ZIG_GLOBAL_CACHE_DIR=str(directory / 'zig-global-cache'),
        ZIG_LOCAL_CACHE_DIR=str(directory / 'zig-local-cache'),
        PYTHONDONTWRITEBYTECODE='1', CMAKE_BUILD_PARALLEL_LEVEL='2', OMP_NUM_THREADS='2',
        OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
    return environment


def copy_file(source, destination):
    source, destination = Path(source), Path(destination)
    before = digest(source)
    with closing_primary(source.open('rb')) as incoming, closing_primary(destination.open('xb')) as output:
        while block := incoming.read(1024**2):
            output.write(block)
        output.flush()
        os.fsync(output.fileno())
    if digest(source) != before or digest(destination) != before:
        raise ValueError('The artifact changed while it was copied.')
    return dict(bytes=destination.stat().st_size, sha256=before)


def clone_source(commands, original, destination, expected, *, environment):
    commands.run('clone-' + destination.name, [GIT, '-c', 'core.autocrlf=false',
        'clone', '--no-local', '--no-hardlinks', '--no-checkout', '--no-tags',
        str(original), str(destination)], cwd=destination.parent, env=environment, timeout=180)
    commands.run('checkout-' + destination.name,
        [GIT, '-C', str(destination), '-c', 'core.autocrlf=false', 'checkout', '--detach', expected],
        cwd=destination.parent, env=environment, timeout=120)
    commands.run('version-identity-' + destination.name,
        [GIT, '-C', str(destination), 'config', '--local', 'core.abbrev', '12'],
        cwd=destination.parent, env=environment, timeout=30)


def verify_zig_worker(product, archive, executable, control_commit):
    source_admission(product, control_commit)
    directory = product / 'carr-library/packaging/native-launcher'
    sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location('_verified_zig_helper', directory / 'build_launcher.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.verified_compiler(executable, archive, directory)


def build_one(label, *, upstream, product, work, evidence, tools, lock, commands, environment):
    directory = work / label
    directory.mkdir()
    source, build = directory / 'source', directory / 'build'
    clone_source(commands, upstream, source, lock['upstream']['commit'], environment=environment)
    clone_source(commands, upstream / 'ggml', source / 'ggml', lock['ggml']['commit'], environment=environment)
    admitted = verify_repository(source, lock['upstream']['commit'], lock['upstream']['tree'],
                                 gitlinks={'ggml': lock['ggml']['commit']})
    ggml = verify_repository(source / 'ggml', lock['ggml']['commit'], lock['ggml']['tree'])
    derivative = affinity.prepare_source(source, admitted, git=git)
    env = build_environment(list(tools.values()), GIT, directory, lock['upstream']['source_date_epoch'])
    toolchain, rules = directory / 'toolchain.cmake', directory / 'zig-rules.cmake'
    rules.write_text(platform_rules_text(), encoding='utf-8', newline='\n')
    toolchain.write_text(toolchain_text(tools['zig'], source), encoding='utf-8', newline='\n')
    configure = [str(tools['cmake']), '-S', str(source), '-B', str(build), '-G', 'Ninja',
                 '-DCMAKE_MAKE_PROGRAM=' + str(tools['ninja']),
                 '-DCMAKE_TOOLCHAIN_FILE=' + str(toolchain), '-DGGML_SOURCE_DIR=' + str(source / 'ggml'),
                 *cmake_options()]
    commands.run(label + '-configure', configure, cwd=directory, env=env, timeout=300)
    commands.run(label + '-compile', [str(tools['cmake']), '--build', str(build),
                 '--target', 'omnivoice', '--parallel', '2'], cwd=directory, env=env, timeout=1800)
    candidates = [path for path in build.rglob('*.dll') if path.name.lower() in ('omnivoice.dll', 'libomnivoice.dll')]
    if len(candidates) != 1:
        raise ValueError('The shared build did not produce exactly one OmniVoice DLL.')
    other_dlls = [path for path in build.rglob('*.dll') if path != candidates[0]]
    if other_dlls:
        raise ValueError('The static CPU recipe produced unexpected additional DLLs.')
    package = evidence / label
    package.mkdir()
    target = package / 'libomnivoice.dll'
    copied = copy_file(candidates[0], target)
    write_json(package / 'artifact-created.json', dict(status='CREATED_NOT_VALIDATED', **copied))
    image = inspect_file(target, exports=True)
    write_json(package / 'pe-observation.json', image)
    require_observed_runtime(image, package / 'pe-observation.json')
    layout_c, layout_exe = directory / 'abi-layout.c', package / 'abi-layout.exe'
    layout_c.write_text(layout_source(), encoding='ascii', newline='\n')
    commands.run(label + '-compile-layout', [str(tools['zig']), 'cc', '-target', 'x86_64-windows-gnu',
        '-std=c11', '-O2', '-Werror', '-Wall', '-Wextra', '-pedantic', '-I', str(source / 'src'),
        '-Wl,-Brepro,--dynamicbase,--high-entropy-va,--nxcompat,--subsystem,console,--strip-debug',
        str(layout_c), '-o', str(layout_exe)], cwd=directory, env=env, timeout=300)
    layout_image = inspect_file(layout_exe)
    if layout_image['dll'] or layout_image['subsystem'] != 3:
        raise ValueError('The layout observer is not an x64 console executable.')
    output = commands.run(label + '-layout', [str(layout_exe)], cwd=package, env=env, timeout=30)
    layout = verify_layout(read_json(output, 65536))
    write_json(package / 'abi-layout.json', layout)
    native = commands.run(label + '-native-abi', [sys.executable, '-I', '-B', '-X', 'utf8',
        str(HERE / 'res02_omnivoice_cpu_abi.py'), '--dll', str(target), '--layout',
        str(package / 'abi-layout.json'), '--version', lock['upstream']['version']],
        cwd=package, env=env, timeout=120)
    observed = read_json(native, 4 * 1024**2)
    if (observed.get('result') != 'NATIVE_ABI_PASS' or observed.get('runtime') != image
            or observed.get('layout') != layout or observed.get('version') != lock['upstream']['version']):
        raise ValueError('Actual native ABI receipt does not match this artifact.')
    write_json(package / 'native-abi.json', observed)
    count_log = commands.run(label + '-native-affinity',
        [sys.executable, '-I', '-B', '-X', 'utf8',
         str(HERE / 'res02_omnivoice_cpu_affinity.py'), '--dll', str(target),
         '--layout', str(package / 'abi-layout.json'), '--expect-affinity'],
        cwd=package, env=env, timeout=30)
    count = read_json(count_log, 1024**2)
    if (count.get('kind') != 'omnivoice-native-configured-cpu-count'
            or count.get('status') != 'AFFINITY_CONTRACT_PASS'
            or count.get('runtime') != copied or count.get('runtime_after') != copied
            or type(count.get('native_abi', {}).get('pid')) is not int
            or count['native_abi']['pid'] <= 0
            or {key: value for key, value in count['native_abi'].items() if key != 'pid'}
                != {key: value for key, value in observed.items() if key != 'pid'}
            or count.get('model_input') != 'ABSENT'
            or count.get('model_inference') != 'NOT_RUN'):
        raise ValueError('The actual native thread-count witness differs from this artifact.')
    write_json(package / 'native-affinity.json', count)
    write_json(package / 'source-derivative.json', derivative)
    for filename in ('backend-original.h', 'backend-affinity.h', 'backend-affinity.patch'):
        copy_file(affinity.DATA / filename, package / filename)
    for file in ('CMakeCache.txt', 'compile_commands.json', 'build.ninja'):
        copy_file(build / file, package / file)
    copy_file(toolchain, package / 'toolchain.cmake')
    copy_file(rules, package / 'zig-rules.cmake')
    copy_file(layout_c, package / 'abi-layout.c')
    copy_file(source / 'LICENSE', package / 'LICENSE-OmniVoice.txt')
    copy_file(source / 'ggml/LICENSE', package / 'LICENSE-ggml.txt')
    if (affinity.verify_source(source, admitted, git=git) != derivative
            or verify_repository(source / 'ggml', lock['ggml']['commit'], lock['ggml']['tree']) != ggml):
        raise ValueError('The exact one-file derivative changed during compilation.')
    return dict(name=label, source=admitted, derivative=derivative, ggml=ggml,
                artifact=copied, image=image, native=observed, native_affinity=count,
                command_configuration=configure)


def build(args):
    global GIT
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise ValueError('The actual producer requires Windows x64.')
    if sys.version_info[:3] != (3, 11, 18):
        raise ValueError('Use the exact CPython 3.11.18 source controller.')
    if not args.allow_public_build:
        raise PermissionError('Explicitly select public third-party acquisition and build.')
    control, product, identities = source_admission(args.product, args.control_commit)
    upstream = plain(args.upstream, directory=True)
    lock = read_json(LOCK_PATH)
    derivative = affinity.definition()
    if lock.get('derivative') != {key: value for key, value in derivative.items()
                                  if key != 'derived_git_blob'}:
        raise ValueError('The source lock does not select the exact affinity derivative.')
    upstream_identity = verify_repository(upstream, lock['upstream']['commit'], lock['upstream']['tree'],
                                         gitlinks={'ggml': lock['ggml']['commit']})
    ggml_identity = verify_repository(upstream / 'ggml', lock['ggml']['commit'], lock['ggml']['tree'])
    GIT = str(plain(Path(shutil.which('git') or '').absolute()))
    if shutil.disk_usage(args.work.parent).free < MIN_FREE:
        raise OSError('The third-party build requires at least 8 GiB free runner disk.')
    work = new_directory(args.work, (control, product, upstream))
    evidence = new_directory(args.output, (control, product, upstream, work))
    command_dir = evidence / 'commands'
    command_dir.mkdir()
    deadline = time.monotonic() + args.timeout
    report = dict(schema=1, kind='res02-omnivoice-third-party-cpu-producer',
                  status='IN_PROGRESS', source=identities, upstream=upstream_identity, ggml=ggml_identity,
                  source_lock=lock, source_lock_sha256=digest(LOCK_PATH), derivative=derivative,
                  controller=dict(executable=sys.executable, executable_sha256=digest(sys.executable),
                                  version=sys.version, platform=platform.platform()),
                  git=dict(path=GIT, sha256=digest(GIT)), application_build_install='NOT_RUN',
                  model_inference='NOT_RUN', product_profile_admission='NOT_RUN',
                  listening='NOT_RUN', binary_reproducibility='NOT_RUN')
    write_json(evidence / 'started.json', report)
    first, tools, extracted, results, commands = None, {}, {}, [], None
    report['builds'] = results
    try:
        commands = Commands(command_dir, load_process_helpers(product), deadline)
        for name, row in lock['tools'].items():
            archive, destination = work / (name + '.zip'), work / (name + '-tool')
            downloaded = download(row, archive, deadline=min(deadline, time.monotonic() + 600))
            extracted[name] = (destination, extract_zip(archive, destination, row))
            write_json(evidence / (name + '-archive.json'), dict(source=row, observed=downloaded,
                                                               expanded=extracted[name][1]))
            tools[name] = plain(destination / row['prefix'] / row['executable'])
        environment = build_environment(list(tools.values()), GIT, work, lock['upstream']['source_date_epoch'])
        verified = commands.run('verify-zig', [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
            'verify-zig', '--product', str(product), '--control-commit', args.control_commit,
            '--archive', str(work / 'zig.zip'), '--executable', str(tools['zig'])],
            cwd=work, env=environment, timeout=120)
        compiler = read_json(verified)
        if (compiler.get('archive_sha256') != lock['tools']['zig']['sha256']
                or compiler.get('binary_sha256') != digest(tools['zig'])):
            raise ValueError('The existing verified-compiler helper rejected the selected identity.')
        report['compiler'] = compiler
        for name in ('cmake', 'ninja'):
            output = commands.run('verify-' + name, [str(tools[name]), '--version'],
                                  cwd=work, env=environment, timeout=30)
            first_line = output.read_text(encoding='utf-8').splitlines()[0].strip()
            expected = ('cmake version ' if name == 'cmake' else '') + lock['tools'][name]['version']
            if first_line != expected:
                raise ValueError('Unexpected actual ' + name + ' version.')
            report[name] = dict(path=str(tools[name]), sha256=digest(tools[name]), version=first_line)
        for label in ('build-a', 'build-b'):
            results.append(build_one(label, upstream=upstream, product=product, work=work,
                evidence=evidence, tools=tools, lock=lock, commands=commands, environment=environment))
            write_json(evidence / (label + '-receipt.json'), results[-1])
        report['builds'] = results
        matched = results[0]['artifact'] == results[1]['artifact']
        report['binary_reproducibility'] = 'MATCH' if matched else 'MISMATCH'
        if not matched:
            raise ValueError('The two independently located runtime binaries differ; both are retained.')
        for destination, inventory in extracted.values():
            verify_extracted(destination, inventory)
        if (verify_repository(product, PRODUCT_COMMIT, PRODUCT_TREE, paths=SOURCE_PATHS) != identities['product']
                or verify_repository(control, args.control_commit, paths=SOURCE_PATHS) != identities['control']
                or verify_repository(upstream, lock['upstream']['commit'], lock['upstream']['tree'],
                    gitlinks={'ggml': lock['ggml']['commit']}) != upstream_identity
                or verify_repository(upstream / 'ggml', lock['ggml']['commit'], lock['ggml']['tree']) != ggml_identity):
            raise ValueError('An original source checkout changed during qualification.')
        report['status'] = 'THIRD_PARTY_BUILD_AND_NATIVE_ABI_PASS'
    except BaseException as error:
        first = error
        report.update(status='FAIL', error=type(error).__name__ + ': ' + str(error),
                      error_notes=list(getattr(error, '__notes__', [])))
    finally:
        report['commands'] = commands.rows if commands is not None else []
        report['completed_utc'] = datetime.now(timezone.utc).isoformat()
        try:
            write_json(evidence / 'qualification.json', report)
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('Secondary final receipt failure: ' + repr(error))
    if first is not None:
        raise first
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('plan')
    worker = sub.add_parser('verify-zig')
    for command in (worker,):
        command.add_argument('--product', type=Path, required=True)
        command.add_argument('--control-commit', required=True)
        command.add_argument('--archive', type=Path, required=True)
        command.add_argument('--executable', type=Path, required=True)
    actual = sub.add_parser('build')
    actual.add_argument('--product', type=Path, required=True)
    actual.add_argument('--control-commit', required=True)
    actual.add_argument('--upstream', type=Path, required=True)
    actual.add_argument('--work', type=Path, required=True)
    actual.add_argument('--output', type=Path, required=True)
    actual.add_argument('--allow-public-build', action='store_true')
    actual.add_argument('--timeout', type=int, default=4800)
    args = parser.parse_args(argv)
    if args.action == 'plan':
        value = dict(source_lock=read_json(LOCK_PATH), build='NOT_RUN', model_inference='NOT_RUN',
                     existing_profiles='UNCHANGED', application_build_install='NOT_RUN')
    elif args.action == 'verify-zig':
        value = verify_zig_worker(args.product, args.archive, args.executable, args.control_commit)
    else:
        if not 120 <= args.timeout <= 5400:
            parser.error('Choose a bounded 120–5400 second producer deadline.')
        report = build(args)
        value = dict(status=report['status'], binary_reproducibility=report['binary_reproducibility'],
                     artifacts=[dict(name=row['name'], **row['artifact']) for row in report['builds']],
                     evidence=str(args.output), application_build_install='NOT_RUN',
                     model_inference='NOT_RUN', product_profile_admission='NOT_RUN')
    print(json.dumps(value, ensure_ascii=True, sort_keys=True))


if __name__ == '__main__':
    main()
