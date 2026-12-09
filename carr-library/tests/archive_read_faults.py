"""Inject a control signal at a real, selected document ZIP payload read."""
from io import BytesIO
import struct
from zipfile import ZipFile

from carr_library.catalog import office_archive


def interrupt_member_read(monkeypatch, data, member, signal, *, call_value=True):
    # Locate the actual compressed extent before installing the observer. The
    # hardened admission reader checks these bytes directly; ZipExtFile.read
    # is not the authority for declared size, CRC or complete deflate extent.
    with ZipFile(BytesIO(data)) as archive:
        info = archive.getinfo(member)
    name_size, extra_size = struct.unpack_from('<HH', data, info.header_offset + 26)
    start = info.header_offset + 30 + name_size + extra_size
    assert info.compress_size > 0 and start + info.compress_size <= len(data)
    error, calls, opened = signal('synthetic parser interruption'), [], []

    class ObservedBytesIO(BytesIO):
        def __init__(self, value):
            assert value == data
            super().__init__(value)
            opened.append(self)

        def read(self, size=-1):
            if size != 0 and self.tell() == start:
                calls.append(call_value)
                raise error
            return super().read(size)

    monkeypatch.setattr(office_archive, 'BytesIO', ObservedBytesIO)
    return error, calls, opened
