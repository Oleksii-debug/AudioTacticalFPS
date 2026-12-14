"""Execute the verified OCR engine without Windows narrow-argv path loss.

Python supplies the child working directory through CreateProcessW. Relative
ASCII paths therefore reach native builds that cannot represent a Ukrainian
absolute path in argv. Only when that is insufficient do we copy bounded,
stable inputs/models to a private temporary directory. No short-name, shell,
global cwd/environment, executable replacement, or model fallback is used.
"""
from hashlib import sha256
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from ..audio.jobs import _close_stage_resource, file_identity
from ..native_file_metadata import stream_change_time
from .ocr_languages import model_ids
from .ocr_runtime import OcrRuntimeError, PackOcrRuntime

_MAX_MODEL = 256 * 1024 * 1024
_MAX_MODELS = 512 * 1024 * 1024
_MAX_IMAGE = 128 * 1024 * 1024
_MAX_OUTPUT = 16 * 1024 * 1024
_INFORMATIONAL = frozenset(('--version', '--list-langs', '--help', '--help-extra',
                            '--help-psm', '--help-oem', '--print-parameters'))


def _regular(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & 0x400):
        raise OcrRuntimeError('OCR staging requires regular, unlinked files.')
    return info


def _directory(path):
    path = Path(path).absolute()
    for item in (path, *path.parents):
        info = item.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise OcrRuntimeError('OCR staging folders cannot be links or reparse points.')
    # Inspect links/reparse points before collapsing equivalent path spellings.
    return path.resolve(strict=True)


def _remove_owned(path, key):
    # Identity fencing is not an atomic compare-and-unlink guarantee.
    try:
        if file_identity(path.lstat())[:2] == key:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def _copy(source, target, limit, remaining, expected=None, *, owned=None):
    """Stream stable bytes, then read back the private copy before native use."""
    remaining()
    _directory(source.parent)
    before = _regular(source)
    identity = file_identity(before)
    if before.st_size > limit:
        raise OcrRuntimeError('OCR staging file exceeds its size limit.')
    created_key = None
    try:
        digest = sha256()
        count = 0
        remaining()
        with source.open('rb') as inp:
            if file_identity(os.fstat(inp.fileno())) != identity:
                raise OcrRuntimeError('OCR staging input changed while opening.')
            native_before = stream_change_time(inp)
            remaining()
            with target.open('xb') as out:
                created_key = file_identity(os.fstat(out.fileno()))[:2]
                while count < before.st_size:
                    remaining()
                    chunk = inp.read(min(1024 * 1024, before.st_size - count))
                    if not chunk:
                        raise OcrRuntimeError('OCR staging input ended before its admitted size.')
                    count += len(chunk)
                    digest.update(chunk)
                    out.write(chunk)
                remaining()
                out.flush()
            if (stream_change_time(inp) != native_before
                    or file_identity(os.fstat(inp.fileno())) != identity):
                raise OcrRuntimeError('OCR staging input changed while copying.')
        if count != before.st_size or file_identity(_regular(source)) != identity:
            raise OcrRuntimeError('OCR staging input changed during copying.')
        value = digest.hexdigest()
        if expected is not None and value != expected:
            raise OcrRuntimeError('OCR staging model differs from the selected bytes.')
        remaining()
        target_identity = file_identity(_regular(target))
        if target_identity[:2] != created_key or target_identity[2] != count:
            raise OcrRuntimeError('OCR staging copy changed before verification.')
        saved = sha256()
        verified = 0
        with target.open('rb') as stream:
            if file_identity(os.fstat(stream.fileno())) != target_identity:
                raise OcrRuntimeError('OCR staging copy changed while opening.')
            target_native = stream_change_time(stream)
            while verified < count:
                remaining()
                chunk = stream.read(min(1024 * 1024, count - verified))
                if not chunk:
                    raise OcrRuntimeError('OCR staging copy ended before its admitted size.')
                verified += len(chunk)
                saved.update(chunk)
            remaining()
            if (file_identity(os.fstat(stream.fileno())) != target_identity
                    or stream_change_time(stream) != target_native
                    or file_identity(_regular(target)) != target_identity
                    or saved.hexdigest() != value):
                raise OcrRuntimeError('OCR staging copy could not be verified.')
        if owned is not None:
            owned.append((target, target_identity, target_native))
        return count

    except BaseException:
        if created_key is not None:
            _remove_owned(target, created_key)
        raise


def _option(command, name):
    found = []
    for index, arg in enumerate(command[1:], 1):
        if arg == name:
            if index + 1 >= len(command):
                raise OcrRuntimeError('An OCR option has no value.')
            found.append((index, index + 1, command[index + 1]))
        elif arg.startswith(name + '='):
            found.append((index, index, arg[len(name) + 1:]))
    if len(found) > 1:
        raise OcrRuntimeError('An OCR option is repeated.')
    return found[0] if found else None


def _replace_option(command, option, name, value):
    result = list(command)
    index, value_index, _ = option
    result[value_index] = value if index != value_index else name + '=' + value
    return result


def _positions(command):
    index = 1
    paired = {'--tessdata-dir', '--oem', '--psm', '--dpi', '-l', '-c'}
    while index < len(command) and command[index].startswith('-'):
        if command[index] in paired:
            index += 2
        elif command[index].startswith(('--tessdata-dir=', '--oem=', '--psm=', '--dpi=')):
            index += 1
        else:
            raise OcrRuntimeError('Unsupported OCR invocation option.')
    if index + 1 >= len(command):
        raise OcrRuntimeError('An OCR invocation needs an input and an output.')
    return index, index + 1


def _ascii_path(path, cwd):
    # Preserve an already-safe absolute path instead of introducing parent
    # traversal through a Unicode working directory unnecessarily.
    if str(path).isascii():
        return str(path)
    try:
        value = os.path.relpath(path, cwd)
    except ValueError:  # Different Windows drives.
        return None
    return value if value.isascii() else None


def _execute(command, cwd, remaining):
    """Keep native diagnostics out of unbounded in-memory pipe captures."""
    def budget():
        value = remaining()
        try:
            valid = type(value) in (int, float) and math.isfinite(value) and value > 0
        except OverflowError:
            valid = False
        if not valid:
            raise OcrRuntimeError('Invalid OCR execution time budget.')
        return value

    initial = budget()
    deadline = time.monotonic() + initial

    def seconds_left():
        seconds = min(budget(), deadline - time.monotonic())
        if seconds <= 0:
            raise subprocess.TimeoutExpired(command, initial)
        return seconds

    def check_output(streams):
        if any(os.fstat(stream.fileno()).st_size > _MAX_OUTPUT for stream in streams):
            raise OcrRuntimeError('The OCR engine exceeded its output limit.')

    # Like the language-inventory probe, use file-backed stdout and stderr.
    # Poll both sizes before and after the child exits; read only bounded bytes.
    with (_close_stage_resource(tempfile.TemporaryFile(), label='OCR stdout capture') as output,
          _close_stage_resource(tempfile.TemporaryFile(), label='OCR stderr capture') as errors):
        streams = (output, errors)
        seconds_left()
        with subprocess.Popen(command, stdout=output, stderr=errors, cwd=cwd,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as process:
            try:
                while True:
                    seconds = seconds_left()
                    check_output(streams)
                    try:
                        code = process.wait(timeout=min(seconds, 0.05))
                    except subprocess.TimeoutExpired:
                        continue
                    break
                seconds_left()
                check_output(streams)
                captured = []
                for stream in streams:
                    stream.seek(0)
                    data = stream.read(_MAX_OUTPUT + 1)
                    if len(data) > _MAX_OUTPUT:
                        raise OcrRuntimeError('The OCR engine exceeded its output limit.')
                    captured.append(data)
                seconds_left()
                result = subprocess.CompletedProcess(command, code, *captured)
                result.check_returncode()
            except BaseException:
                if process.poll() is None:
                    process.kill()
                process.wait()
                raise
    # A successful child result is not committed until capture resources settle.
    seconds_left()
    return result

def normalize_ocr_query_output(data, directory):
    """Map only the real engine's validated relative header to its source."""
    if directory is None:
        return data
    cwd = directory
    report = data.decode('utf-8')
    match = re.search(r'^List of available languages in "([^"\r\n]+)"', report, re.MULTILINE)
    if match is None:
        raise OcrRuntimeError('The OCR engine did not report its model directory.')
    reported = Path(match[1])
    resolved = reported if reported.is_absolute() else cwd / reported
    try:
        same = resolved.samefile(directory)
    except OSError:
        same = False
    if not same:
        raise OcrRuntimeError('The OCR engine reported a different model directory.')
    report = report[:match.start(1)] + str(directory) + report[match.end(1):]
    return report.encode('utf-8')


def prepare_ocr_query(runtime, argv):
    """Prepare informational argv/cwd while callers retain bounded Popen IO."""
    command = runtime.command(argv)
    if (sys.platform != 'win32' or not _INFORMATIONAL.intersection(command)
            or all(arg.isascii() for arg in command[1:])):
        return command, runtime.root, None
    option = _option(command, '--tessdata-dir')
    if option is None:
        return command, runtime.root, None
    directory = _directory(Path(runtime.root or Path.cwd()) / Path(option[2]))
    bound = _replace_option(command, option, '--tessdata-dir', '.')
    if not all(arg.isascii() for arg in bound[1:]):
        raise OcrRuntimeError('Unsupported Unicode OCR option.')
    return bound, directory, directory if '--list-langs' in command else None


def _model_expectations(runtime, directory):
    managed = getattr(runtime, 'managed', False)
    pack = isinstance(runtime, PackOcrRuntime)
    if not (pack or managed or runtime.portable):
        return {}
    if not directory.samefile(runtime.tessdata):
        return {}
    if pack:
        # External packs retain their distinct reviewed content authority.
        return {code: digest for code, _, digest in runtime.pack.models}
    if managed:
        return dict(runtime.selection.model_sha256)
    if runtime.portable:
        prefix = Path(runtime.tessdata).relative_to(runtime.root).as_posix() + '/'
        return {name[len(prefix):-len('.traineddata')]: value
                for name, value in runtime.files_sha256
                if name.startswith(prefix) and name.endswith('.traineddata')}
    return {}


def run_ocr(runtime, argv, *, remaining):
    """Run one CARR OCR call, retaining the caller's deadline and exact engine.

    command() remains a pure binding API. Executing code uses this helper so
    native Windows builds see ASCII file arguments even under Unicode profiles.
    Original image/model files are never renamed, linked, or overwritten.
    """
    command = runtime.command(argv)
    if sys.platform != 'win32' or all(arg.isascii() for arg in command[1:]):
        return _execute(command, runtime.root, remaining)
    model_option = _option(command, '--tessdata-dir')
    model_directory = (_directory(Path(runtime.root or Path.cwd()) / Path(model_option[2]))
                       if model_option else None)
    if _INFORMATIONAL.intersection(command):
        bound, cwd, report_directory = prepare_ocr_query(runtime, argv)
        result = _execute(bound, cwd, remaining)
        return subprocess.CompletedProcess(result.args, result.returncode,
            normalize_ocr_query_output(result.stdout, report_directory), result.stderr)

    input_index, output_index = _positions(command)
    base = Path(runtime.root or Path.cwd()).absolute()
    source = base / Path(command[input_index])
    stdout = command[output_index] in ('stdout', '-')
    destination = None if stdout else base / Path(command[output_index])
    cwd = model_directory if model_directory is not None else Path(runtime.root or Path.cwd())
    relative_input = _ascii_path(source, cwd)
    relative_output = 'stdout' if stdout else _ascii_path(destination, cwd)
    if relative_input is not None and relative_output is not None:
        bound = (_replace_option(command, model_option, '--tessdata-dir', '.')
                 if model_option else list(command))
        bound[input_index], bound[output_index] = relative_input, relative_output
        if all(arg.isascii() for arg in bound[1:]):
            return _execute(bound, cwd, remaining)

    with tempfile.TemporaryDirectory(prefix='carr-ocr-paths-') as temporary:
        staging = _directory(Path(temporary))
        if shutil.disk_usage(staging).free < _regular(source).st_size + 32 * 1024 * 1024:
            raise OcrRuntimeError('Not enough free space for OCR staging.')
        image = staging / 'input.png'
        _copy(source, image, _MAX_IMAGE, remaining)
        output = staging / 'result'
        relative_input = _ascii_path(image, cwd)
        relative_output = 'stdout' if stdout else _ascii_path(output, cwd)
        bound = list(command)
        if model_option:
            bound = _replace_option(bound, model_option, '--tessdata-dir', '.')
        if relative_input is None or relative_output is None:
            if model_directory is None:
                raise OcrRuntimeError('Unicode OCR staging requires an explicitly bound model directory.')
            cwd = staging
            relative_input, relative_output = 'input.png', 'stdout' if stdout else 'result'
            if model_directory is not None:
                model_relative = _ascii_path(model_directory, cwd)
                if model_relative is None:
                    language_option = _option(command, '-l')
                    languages = model_ids(language_option[2] if language_option else 'eng')
                    expectations = _model_expectations(runtime, model_directory)
                    model_stage = staging / 'models'
                    model_stage.mkdir(mode=0o700)
                    total = 0
                    for language in dict.fromkeys(languages):
                        original = model_directory / (language + '.traineddata')
                        if expectations and language not in expectations:
                            raise OcrRuntimeError('OCR staging requested an unselected model.')
                        size = _regular(original).st_size
                        total += size
                        if (total > _MAX_MODELS or size > _MAX_MODEL
                                or shutil.disk_usage(staging).free < size + 32 * 1024 * 1024):
                            raise OcrRuntimeError('OCR model staging exceeds its storage limit.')
                        target = model_stage / (language + '.traineddata')
                        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        _copy(original, target, _MAX_MODEL, remaining, expectations.get(language))
                    model_relative = 'models'
                bound = _replace_option(bound, model_option, '--tessdata-dir', model_relative)
        bound[input_index], bound[output_index] = relative_input, relative_output
        if not all(arg.isascii() for arg in bound[1:]):
            raise OcrRuntimeError('Unsupported Unicode OCR option.')
        result = _execute(bound, cwd, remaining)
        if destination is not None:
            products = list(staging.glob('result.*'))
            if not products or any(p.suffix not in ('.txt', '.tsv', '.osd') for p in products):
                raise OcrRuntimeError('The OCR engine returned unexpected output files.')
            copied = []
            try:
                for product in products:
                    target = Path(str(destination) + product.suffix)
                    _directory(target.parent)
                    _copy(product, target, _MAX_OUTPUT, remaining, owned=copied)
                # Earlier products must still be the verified objects when the
                # final cancellation/admission boundary is reached.
                for target, identity, native in copied:
                    remaining()
                    if file_identity(_regular(target)) != identity:
                        raise OcrRuntimeError('OCR output changed before admission.')
                    with target.open('rb') as stream:
                        if (file_identity(os.fstat(stream.fileno())) != identity
                                or stream_change_time(stream) != native
                                or file_identity(_regular(target)) != identity):
                            raise OcrRuntimeError('OCR output changed before admission.')
                remaining()
            except BaseException:
                for target, identity, _ in copied:
                    _remove_owned(target, identity[:2])
                raise
        else:
            remaining()
        return result
