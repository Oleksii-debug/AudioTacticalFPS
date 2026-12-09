"""Synthetic, actual ZIP/XML read-budget and peak-allocation probe."""
import base64
import json
from pathlib import Path
import random
import tempfile
import time
import tracemalloc
from zipfile import ZipFile, ZIP_DEFLATED

from carr_library.extract import document_formats_xml as xml


def write_member(archive, name, size, seed):
    rng = random.Random(seed)
    with archive.open(name, 'w') as stream:
        stream.write(b'<a>')
        remaining = size - 7
        while remaining:
            count = min(65536, remaining)
            stream.write(base64.b64encode(rng.randbytes((count * 3 + 3) // 4))[:count])
            remaining -= count
        stream.write(b'</a>')


def main():
    size = xml.MAX_XML_TOTAL // 2
    with tempfile.TemporaryDirectory(prefix='res10-opc-') as tmp:
        path = Path(tmp) / 'Розділи.zip'
        with ZipFile(path, 'w', compression=ZIP_DEFLATED, compresslevel=1) as archive:
            write_member(archive, 'один.xml', size, 1)
            write_member(archive, 'два.xml', size + 1, 2)
        with ZipFile(path) as archive:
            budget = xml._Budget(1000)
            first = xml._member(archive, 'один.xml', budget)
            assert first.tag == 'a' and len(first.text) == size - 7
            del first
            assert budget.xml_bytes == size
            tracemalloc.start()
            start = time.monotonic()
            try:
                xml._member(archive, 'два.xml', budget)
            except ValueError as exc:
                assert 'XML size budget' in str(exc)
            else:
                raise AssertionError('Oversized aggregate XML accepted')
            elapsed = time.monotonic() - start
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            print(json.dumps({'archive_bytes': path.stat().st_size,
                'first_xml_bytes': size, 'second_xml_bytes': size + 1,
                'limit_bytes': xml.MAX_XML_TOTAL, 'accounted_after_rejection': budget.xml_bytes,
                'second_read_peak_python_bytes': peak, 'seconds': round(elapsed, 6)}))


if __name__ == '__main__':
    main()
