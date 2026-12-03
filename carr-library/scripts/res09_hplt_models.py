"""Fixed public HPLT pair: bounded inspection and explicit CT2 conversion.

This is a source qualification helper, not an installed runtime admission API.
Only the separately pinned public files are eligible. No remote Python code,
pickle/object arrays, automatic model choice, or previous conversion is loaded.
"""
from __future__ import annotations

import ast
from contextlib import ExitStack, contextmanager
from hashlib import sha1, sha256
import importlib.metadata
import inspect
import json
import math
import os
from pathlib import Path
import re
import stat
import struct
import sys
import zipfile

FAMILY = 'hplt-v2-opus-en-uk-ct2-float32-1'
LOCK_SHA256 = '71b213cb7a479a4e125df8f096e49b4b5c1a39f23c87524eb9346ae7698e2ccf'
CONVERTER_BLOB = '08f4d4e93c715d84e0239b87ae51d7b0548d7b86'
RUNTIME = {'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3',
           'numpy': '2.2.6', 'PyYAML': '6.0.3'}
DIRECTIONS = ('en-uk', 'uk-en')
MAX_MEMBERS = 512
MAX_HEADER = 8192
MAX_CONFIG = 65536
MAX_UNPACKED = 512 * 1024**2
MAX_TENSOR_ELEMENTS = 64 * 1024**2
MAX_CONVERTED = 512 * 1024**2


def digest(raw):
    return sha256(raw).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key.')
        result[key] = value
    return result


def decode(raw):
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))
    except RecursionError as exc:
        raise ValueError('JSON nesting exceeds the allowance.') from exc


def check_cancel(cancelled):
    if cancelled():
        raise InterruptedError('HPLT qualification cancelled.')


def retain(primary, later, label):
    if primary is None:
        return later
    if later is not primary:
        note = label + ': ' + type(later).__name__ + ': ' + str(later)
        previous = getattr(primary, '__notes__', ())
        if note not in previous and len(previous) < 32:
            primary.add_note(note)
    return primary


def load_lock(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384 or digest(raw) != LOCK_SHA256:
        raise ValueError('The fixed HPLT source lock changed.')
    value = decode(raw)
    if (value['family'] != FAMILY or set(value['assets']) !=
            {'en-uk.npz', 'uk-en.npz', 'shared.spm'}):
        raise ValueError('Wrong HPLT source inventory.')
    return value, raw


@contextmanager
def held_inventory(root, expected, setup, *, cancelled=lambda: False):
    """Use the existing setup reader/identity/hash guards through final cleanup."""
    root = setup._external(root)
    held, primary = ExitStack(), None
    try:
        setup._inventory(root, set(expected))
        for name, row in expected.items():
            setup._hold(held, root / name, row, cancelled)
        check_cancel(cancelled)
        yield root
    except BaseException as exc:
        primary = exc
    finally:
        # Attempt every independent observation and every close. An operation
        # error must not be hidden by a later hashing, identity or close error.
        try:
            setup._inventory(root, set(expected))
        except BaseException as exc:
            primary = retain(primary, exc, 'Final HPLT inventory')
        for name, row in expected.items():
            try:
                setup._hold(held, root / name, row, cancelled)
            except BaseException as exc:
                primary = retain(primary, exc, 'Final HPLT asset ' + name)
        try:
            held.close()
        except BaseException as exc:
            primary = retain(primary, exc, 'HPLT held-file cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def download_models(destination, lock, setup, *, cancelled=lambda: False):
    """Called only after explicit public-download selection in the controller."""
    destination = setup._external(destination, new=True)
    destination.mkdir(mode=0o700)
    # Incomplete owned downloads stay as diagnostic data, never as a ready pair.
    for name, row in lock['assets'].items():
        check_cancel(cancelled)
        setup._download(row, destination / name, cancelled)
    setup._inventory(destination, set(lock['assets']))
    return destination


def _read_exact(stream, size):
    value = stream.read(size)
    if len(value) != size:
        raise ValueError('Truncated NPY member.')
    return value


def array_header(stream, file_size, name):
    """Inspect bounded NPY metadata before NumPy reads any array payload."""
    if _read_exact(stream, 6) != b'\x93NUMPY':
        raise ValueError('Checkpoint member is not NPY.')
    version = _read_exact(stream, 2)
    if version not in (b'\x01\x00', b'\x02\x00', b'\x03\x00'):
        raise ValueError('Unsupported NPY version.')
    size_width = 2 if version == b'\x01\x00' else 4
    header_size = int.from_bytes(_read_exact(stream, size_width), 'little')
    if not 1 <= header_size <= MAX_HEADER:
        raise ValueError('NPY header exceeds its allowance.')
    try:
        header = ast.literal_eval(_read_exact(stream, header_size).decode(
            'utf-8' if version == b'\x03\x00' else 'latin-1'))
    except (SyntaxError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError('Invalid NPY metadata.') from exc
    if (type(header) is not dict or set(header) != {'descr', 'fortran_order', 'shape'}
            or type(header['fortran_order']) is not bool
            or type(header['shape']) is not tuple or len(header['shape']) > 4):
        raise ValueError('Unsupported NPY metadata shape.')
    shape = header['shape']
    if any(type(dim) is not int or not 1 <= dim <= 1_000_000 for dim in shape):
        raise ValueError('Invalid tensor dimensions.')
    count = math.prod(shape)
    if not 1 <= count <= MAX_TENSOR_ELEMENTS:
        raise ValueError('Tensor exceeds the element allowance.')
    descr = header['descr']
    # Marian cnpy writes an endian marker even for signed one-byte config
    # storage. NumPy canonicalizes both markers to '|i1'; no value is cast or
    # byte-swapped. Tensor descriptors retain their separate exact whitelist.
    if name == 'special:model.yml' and type(descr) is str:
        descr = {'<i1': '|i1', '>i1': '|i1'}.get(descr, descr)
    # Object, string, structured, subarray and platform-dependent dtypes are
    # refused. The one config array is raw bytes, never a Python object.
    allowed = {'|u1': 1, '|i1': 1} if name == 'special:model.yml' else {'<f4': 4}
    if type(descr) is not str or descr not in allowed:
        raise ValueError('Only fixed numeric tensors and raw config bytes are allowed.')
    if name == 'special:model.yml' and (len(shape) != 1 or count > MAX_CONFIG):
        raise ValueError('Marian config exceeds its byte allowance.')
    payload_size = count * allowed[descr]
    offset = 8 + size_width + header_size
    if file_size != offset + payload_size:
        raise ValueError('NPY size disagrees with its header; no pickle or trailing payload.')
    return {'shape': shape, 'descr': descr, 'payload_bytes': payload_size}


def inspect_archive(path, *, cancelled=lambda: False):
    """Never extract checkpoint ZIP members or deserialize their contents."""
    check_cancel(cancelled)
    rows, total = {}, 0
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if not 2 <= len(members) <= MAX_MEMBERS:
            raise ValueError('Checkpoint member count exceeds its allowance.')
        for item in members:
            check_cancel(cancelled)
            mode = item.external_attr >> 16
            if (item.is_dir() or item.flag_bits & 1
                    or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    or (stat.S_IFMT(mode) not in (0, stat.S_IFREG))
                    or not re.fullmatch(r'[A-Za-z0-9_:.-]+\.npy', item.filename)
                    or '..' in item.filename or '/' in item.filename or '\\' in item.filename):
                raise ValueError('Unsupported checkpoint member.')
            name = item.filename[:-4]
            if name in rows or not 1 <= item.file_size <= MAX_UNPACKED:
                raise ValueError('Duplicate or oversized checkpoint member.')
            total += item.file_size
            if total > MAX_UNPACKED:
                raise ValueError('Checkpoint unpacked allowance exceeded.')
            with archive.open(item) as stream:
                rows[name] = array_header(stream, item.file_size, name)
    if 'special:model.yml' not in rows:
        raise ValueError('Checkpoint has no embedded Marian configuration.')
    return rows


def converter_identity(raw):
    """Admit only the reviewed source bytes or their uniform CRLF encoding.

    Official platform wheels can store text line endings differently. Record
    the original installed bytes separately; no other source rewrite is valid.
    """
    def blob(data):
        return sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()
    if type(raw) is not bytes or not 0 < len(raw) <= 128 * 1024:
        raise ValueError('The installed Marian converter exceeds its source bound.')
    original_blob = blob(raw)
    normalized = raw
    line_endings = 'LF'
    if b'\r' in raw:
        normalized = raw.replace(b'\r\n', b'\n')
        # Refuse lone CRs and mixed LF/CRLF, including whitespace-only edits.
        if b'\r' in normalized or normalized.replace(b'\n', b'\r\n') != raw:
            raise ValueError('The installed Marian converter has mixed or unsupported line endings.')
        line_endings = 'CRLF'
    reviewed_blob = blob(normalized)
    if reviewed_blob != CONVERTER_BLOB:
        raise ValueError('The installed Marian converter differs from the reviewed upstream source; '
            'raw_git_blob=' + original_blob + '; normalized_git_blob=' + reviewed_blob +
            '; raw_sha256=' + digest(raw))
    return {'converter_git_blob': reviewed_blob, 'converter_raw_git_blob': original_blob,
            'converter_sha256': digest(raw), 'converter_line_endings': line_endings}


def runtime_info():
    if (sys.implementation.name != 'cpython' or sys.version_info[:3] != (3, 11, 18)
            or struct.calcsize('P') != 8):
        raise ValueError('Use the separately locked CPython 3.11.18 x64 runtime.')
    observed = {name: importlib.metadata.version(name) for name in RUNTIME}
    if observed != RUNTIME:
        raise ValueError('The explicit HPLT conversion/runtime versions changed.')
    import numpy as np
    from ctranslate2.converters import marian
    with Path(marian.__file__).open('rb') as stream:
        raw = stream.read(128 * 1024 + 1)
    converter = converter_identity(raw)
    if inspect.signature(np.load).parameters['allow_pickle'].default is not False:
        raise ValueError('The upstream converter cannot use an unrestricted NumPy loader.')
    executable = Path(sys.executable).resolve(strict=True)
    return {'packages': observed, 'python': sys.version,
            'python_version': '3.11.18', 'python_implementation': sys.implementation.name,
            'executable': str(executable),
            'executable_observation': file_row(executable, maximum=64 * 1024**2),
            **converter,
            'quantization': 'float32', 'device': 'cpu', 'compute_type': 'float32'}


def vocabulary(sp):
    count = sp.get_piece_size()
    if type(count) is not int or not 2 < count <= 128000:
        raise ValueError('Unsupported SentencePiece vocabulary size.')
    values = [sp.id_to_piece(index) for index in range(count)]
    eos, unknown, bos = sp.eos_id(), sp.unk_id(), sp.bos_id()
    if (type(eos) is not int or type(unknown) is not int
            or not 0 <= eos < count or not 0 <= unknown < count or eos == unknown
            or values[eos] != '</s>' or values[unknown] != '<unk>'
            or type(bos) is not int or bos != -1 and
                (not 0 <= bos < count or values[bos] != '<s>' or bos in (eos, unknown))
            or len(set(values)) != count):
        raise ValueError('SentencePiece special IDs differ from the Marian token contract.')
    for index, token in enumerate(values):
        if (type(token) is not str or not token or len(token.encode('utf-8')) > 4096
                or any(ord(char) < 32 or ord(char) == 127 for char in token)
                or sp.piece_to_id(token) != index):
            raise ValueError('SentencePiece token/ID mapping is not exact.')
    return values


def architecture(config, vocabulary_size):
    if type(config) is not dict or len(config) > 512 or any(type(k) is not str for k in config):
        raise ValueError('Invalid Marian configuration.')
    # Fixed publisher Transformer-base architecture, plus the exact converter
    # conditions. A different model class is not silently approximated.
    required = {'type': 'transformer', 'enc-depth': 6, 'dec-depth': 6,
                'dim-emb': 512, 'transformer-heads': 8,
                'transformer-decoder-autoreg': 'self-attention',
                'transformer-no-projection': False}
    for key, wanted in required.items():
        value = config.get(key)
        if type(value) is not type(wanted) or value != wanted:
            raise ValueError('Unsupported fixed Marian option: ' + key)
    dims = config.get('dim-vocabs')
    if (type(dims) is not list or len(dims) != 2
            or any(type(n) is not int or n != vocabulary_size for n in dims)):
        raise ValueError('The checkpoint vocabulary dimensions changed.')
    if config.get('transformer-ffn-activation') not in ('relu', 'gelu', 'swish'):
        raise ValueError('Unsupported Marian activation.')
    if config.get('transformer-postprocess-emb') not in ('', 'd', 'n', 'nd'):
        raise ValueError('Unsupported Marian embedding processing.')
    normalization = (config.get('transformer-preprocess'),
                     config.get('transformer-postprocess'),
                     config.get('transformer-postprocess-top', ''))
    if normalization not in (('', 'dan', ''), ('n', 'da', 'n')):
        raise ValueError('Unsupported Marian normalization.')
    return config


def inspect_checkpoint(path, sp, *, cancelled=lambda: False):
    headers = inspect_archive(path, cancelled=cancelled)
    values = vocabulary(sp)
    import numpy as np
    import yaml
    # Explicit safe mode is required independently of the upstream default.
    with np.load(path, allow_pickle=False, max_header_size=MAX_HEADER) as model:
        if set(model.files) != set(headers):
            raise ValueError('The checkpoint array inventory changed.')
        config_array = model['special:model.yml']
        raw = config_array.tobytes()
        if not raw or raw[-1:] != b'\0' or b'\0' in raw[:-1]:
            raise ValueError('Invalid embedded Marian text boundary.')
        config_text = raw[:-1].decode('utf-8')
        # No YAML aliases/tags are needed for scalar/list Marian settings.
        if any(isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken, yaml.tokens.TagToken))
               for token in yaml.scan(config_text)):
            raise ValueError('Marian configuration may not contain YAML aliases or tags.')
        config = architecture(yaml.safe_load(config_text), len(values))
        for name, header in headers.items():
            check_cancel(cancelled)
            array = model[name]
            if tuple(array.shape) != header['shape'] or array.dtype.str != header['descr']:
                raise ValueError('Loaded tensor disagrees with its admitted header.')
            if name == 'special:model.yml':
                continue
            flat = array.ravel(order='K')
            for offset in range(0, flat.size, 65536):
                check_cancel(cancelled)
                if not bool(np.isfinite(flat[offset:offset + 65536]).all()):
                    raise ValueError('Nonfinite checkpoint tensor.')
        for role in ('encoder', 'decoder'):
            name = role + '_Wemb'
            if name not in headers:
                name = 'Wemb'
            if name not in headers or headers[name]['shape'] != (len(values), 512):
                raise ValueError('The checkpoint embedding IDs/dimensions changed.')
    return {'config': config, 'config_sha256': digest(raw),
            'vocabulary_size': len(values),
            'special_ids': {'eos': sp.eos_id(), 'unknown': sp.unk_id(), 'bos': sp.bos_id()},
            'vocabulary_sha256': digest(
                json.dumps(values, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
            'arrays': len(headers), 'tensor_payload_bytes': sum(row['payload_bytes'] for row in headers.values())}


def write_vocabulary(path, values, loader):
    # Single-quoted YAML preserves backslashes and colon tokens. Verify the
    # actual upstream parser's full result, not just the generated syntax.
    text = ''.join("'" + token.replace("'", "''") + "': " + str(index) + '\n'
                   for index, token in enumerate(values))
    with Path(path).open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(text)
    if loader(str(path)) != values:
        raise ValueError('The Marian converter would remap the SentencePiece vocabulary.')


def file_row(path, *, maximum=MAX_CONVERTED, cancelled=lambda: False, allow_empty=False):
    path = Path(path)
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or not (0 if allow_empty else 1) <= before.st_size <= maximum):
        raise ValueError('Conversion output is not a bounded independent plain file.')
    result, count = sha256(), 0
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, before.st_size):
            raise ValueError('Conversion output changed while opening.')
        while True:
            check_cancel(cancelled)
            block = stream.read(min(1024**2, maximum - count + 1))
            if not block:
                break
            count += len(block)
            if count > maximum:
                raise ValueError('Conversion output grew beyond its allowance.')
            result.update(block)
        after = os.fstat(stream.fileno())
    final = path.lstat()
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    if count != before.st_size or identity(before) != identity(after) or identity(before) != identity(final):
        raise ValueError('Conversion output changed during observation.')
    return {'bytes': count, 'sha256': result.hexdigest()}


def converted_inventory(root, sp, *, cancelled=lambda: False):
    values = vocabulary(sp)
    expected = {'config.json', 'model.bin', 'shared_vocabulary.json'}
    if {path.name for path in Path(root).iterdir()} != expected:
        raise ValueError('Unexpected CTranslate2 output file inventory.')
    files = {name: file_row(Path(root) / name, maximum=MAX_CONVERTED if name == 'model.bin' else 8 * 1024**2,
                            cancelled=cancelled) for name in sorted(expected)}
    config = decode((Path(root) / 'config.json').read_bytes())
    if (config.get('add_source_bos') is not False or config.get('add_source_eos') is not True
            or config.get('unk_token') != '<unk>' or config.get('eos_token') != '</s>'):
        raise ValueError('Converted source/target token boundary changed.')
    if decode((Path(root) / 'shared_vocabulary.json').read_bytes()) != values:
        raise ValueError('Converted vocabulary changed a SentencePiece ID.')
    return files


def convert_pair(raw_root, output, lock, *, cancelled=lambda: False):
    runtime = runtime_info()
    import sentencepiece
    from ctranslate2.converters.marian import MarianConverter, load_vocab
    raw_root, output = Path(raw_root), Path(output)
    if os.path.lexists(output):
        raise FileExistsError('Do not overwrite a prior conversion.')
    sp = sentencepiece.SentencePieceProcessor(model_file=str(raw_root / 'shared.spm'))
    # Both checkpoint gates precede the first conversion or output publication.
    inspected = {direction: inspect_checkpoint(raw_root / (direction + '.npz'), sp,
        cancelled=cancelled) for direction in DIRECTIONS}
    output.mkdir(mode=0o700)
    vocab_path = output / 'vocabulary.yml'
    write_vocabulary(vocab_path, vocabulary(sp), load_vocab)
    converted = {}
    for direction in DIRECTIONS:
        check_cancel(cancelled)
        destination = output / direction
        MarianConverter(str(raw_root / (direction + '.npz')), [str(vocab_path), str(vocab_path)]).convert(
            str(destination), quantization='float32', force=False)
        converted[direction] = converted_inventory(destination, sp, cancelled=cancelled)
    check_cancel(cancelled)
    report = {'schema': 'res09-hplt-conversion/1', 'status': 'CONVERSION_COMPLETE',
              'family': FAMILY, 'source_lock_sha256': LOCK_SHA256, 'runtime': runtime,
              'source_assets': {name: {'bytes': row['bytes'], 'sha256': row['sha256']}
                                for name, row in lock['assets'].items()},
              'inspected': inspected, 'converted': converted,
              'vocabulary': file_row(vocab_path, maximum=8 * 1024**2, cancelled=cancelled),
              'linguistic_quality': 'NOT_REVIEWED'}
    raw = (json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')
    if len(raw) > 128 * 1024:
        raise ValueError('Conversion receipt exceeded its bound.')
    with (output / 'conversion.json').open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return report


def conversion_files(root, expected_digest):
    root = Path(root)
    row = file_row(root / 'conversion.json', maximum=128 * 1024)
    if row['sha256'] != expected_digest:
        raise ValueError('The current owned conversion receipt changed.')
    report = decode((root / 'conversion.json').read_bytes())
    if (report.get('schema') != 'res09-hplt-conversion/1'
            or report.get('status') != 'CONVERSION_COMPLETE' or report.get('family') != FAMILY
            or report.get('source_lock_sha256') != LOCK_SHA256
            or set(report.get('converted', {})) != set(DIRECTIONS)):
        raise ValueError('The current owned conversion identity is invalid.')
    result = {'conversion.json': row, 'vocabulary.yml': report['vocabulary']}
    for direction in DIRECTIONS:
        if set(report['converted'][direction]) != {'config.json', 'model.bin', 'shared_vocabulary.json'}:
            raise ValueError('The conversion output inventory changed.')
        result.update({direction + '/' + name: details
                       for name, details in report['converted'][direction].items()})
    for name, details in result.items():
        if (type(details) is not dict or set(details) != {'bytes', 'sha256'}
                or type(details['bytes']) is not int or not 0 < details['bytes'] <= MAX_CONVERTED
                or type(details['sha256']) is not str
                or re.fullmatch('[0-9a-f]{64}', details['sha256']) is None):
            raise ValueError('Invalid conversion file observation.')
    return result
