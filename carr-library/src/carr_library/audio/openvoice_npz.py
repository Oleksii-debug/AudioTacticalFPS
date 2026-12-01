"""Bounded, dependency-free admission for the reviewed KX-47 NPZ format.

The pinned KX-47 loader remains the runtime authority. Admission accepts its
canonical numeric arrays, not arbitrary dtypes that NumPy might coerce.
"""
from ast import literal_eval
from hashlib import sha256
from math import fsum, isfinite, sqrt
from struct import error as StructError, pack, unpack
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
from zlib import error as ZlibError

from .jobs import file_identity, regular_file, verified_reader
from .kx47_voice_profile import MAX_PROFILE_BYTES

_MAX_MEMBER = 4096
_TYPES = {'i1': 'b', 'i2': 'h', 'i4': 'i', 'i8': 'q',
          'u1': 'B', 'u2': 'H', 'u4': 'I', 'u8': 'Q',
          'f2': 'e', 'f4': 'f', 'f8': 'd'}
_ERROR = 'Use a valid, bounded KX-47 OpenVoice profile with a usable speaker embedding.'


def _stop(cancelled):
    if cancelled():
        raise InterruptedError('KX-47 voice operation cancelled.')


def _array(data, shape, *, integer=False):
    # NPY v1/v2/v3 headers contain a bounded Python literal, never executable code.
    if data[:6] != b'\x93NUMPY' or data[6:8] not in (b'\x01\x00', b'\x02\x00', b'\x03\x00'):
        raise ValueError(_ERROR)
    width = 2 if data[6] == 1 else 4
    start = 8 + width
    end = start + int.from_bytes(data[8:start], 'little')
    if not start < end <= len(data) or data[end-1:end] != b'\n':
        raise ValueError(_ERROR)
    try:
        header = literal_eval(data[start:end].decode('utf-8' if data[6] == 3 else 'latin1').strip())
    except (ValueError, SyntaxError, UnicodeError, RecursionError) as exc:
        raise ValueError(_ERROR) from exc
    if (type(header) is not dict or set(header) != {'descr', 'fortran_order', 'shape'}
            or type(header['fortran_order']) is not bool or type(header['shape']) is not tuple
            or any(type(n) is not int for n in header['shape'])
            or (header['shape'] != shape and not (integer and shape == () and header['shape'] == (1,)))):
        raise ValueError(_ERROR)
    descr = header['descr']
    if (type(descr) is not str or len(descr) != 3 or descr[0] not in '<>|'
            or descr[1:] not in _TYPES or (descr[0] == '|') != (descr[2] == '1')
            or (integer and descr[1] not in 'iu')):
        raise ValueError(_ERROR)
    count = 1 if integer else 256
    size = int(descr[2])
    if len(data) - end != count * size:
        raise ValueError(_ERROR)
    return unpack(('>' if descr[0] == '>' else '<') + str(count) + _TYPES[descr[1:]], data[end:])


def check_embedding(path, expected_sha256, *, cancelled=lambda: False):
    """Validate the same immutable bytes admitted by the voice manifest.

    No NumPy import or model execution is required. Only the two required
    arrays are decoded; legacy optional entries are not executed or extracted.
    """
    _stop(cancelled)
    before = regular_file(path)
    if not 0 < before.st_size <= MAX_PROFILE_BYTES:
        raise ValueError(_ERROR)
    try:
        with verified_reader(path, expected_identity=file_identity(before)) as stream:
            checksum, size = sha256(), 0
            while block := stream.read(1024**2):
                _stop(cancelled)
                size += len(block)
                if size > MAX_PROFILE_BYTES:
                    raise ValueError(_ERROR)
                checksum.update(block)
            if size != before.st_size or checksum.hexdigest() != expected_sha256:
                raise ValueError('The selected OpenVoice embedding changed before admission.')
            _stop(cancelled)
            stream.seek(0)
            # NumPy dispatches NPZ by its leading ZIP magic, whereas ZipFile
            # also accepts arbitrary prepended data (e.g. self-extracting ZIPs).
            # Do not admit an archive that the pinned np.load route cannot open.
            if stream.read(4) not in (b'PK\x03\x04', b'PK\x05\x06'):
                raise ValueError(_ERROR)
            stream.seek(0)
            with ZipFile(stream) as archive:
                if {"version", "speaker"} & set(archive.namelist()):
                    raise ValueError(_ERROR)
                arrays = {}
                for name in ('version.npy', 'speaker.npy'):
                    _stop(cancelled)
                    members = [item for item in archive.infolist() if item.filename == name]
                    if len(members) != 1:
                        raise ValueError(_ERROR)
                    item = members[0]
                    if (not 0 < item.file_size <= _MAX_MEMBER or item.flag_bits & 1
                            or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                        raise ValueError(_ERROR)
                    with archive.open(item) as incoming:
                        data = incoming.read(_MAX_MEMBER + 1)
                    if len(data) != item.file_size:
                        raise ValueError(_ERROR)
                    arrays[name] = data
                if _array(arrays['version.npy'], (), integer=True)[0] not in (1, 2):
                    raise ValueError(_ERROR)
                # Mirror the loader's float32 conversion before checking finiteness.
                values = tuple(unpack('<f', pack('<f', value))[0]
                               for value in _array(arrays['speaker.npy'], (1, 256, 1)))
                # The native float32 reduction can round below its 1e-7 floor.
                # Refuse the narrow ambiguous interval rather than admit an unusable voice.
                if not all(map(isfinite, values)) or sqrt(fsum(v*v for v in values)) < 1e-7 * (1 + 2e-5):
                    raise ValueError(_ERROR)
            _stop(cancelled)
    except (BadZipFile, EOFError, NotImplementedError, StructError, OverflowError, ZlibError) as exc:
        raise ValueError(_ERROR) from exc
    _stop(cancelled)
