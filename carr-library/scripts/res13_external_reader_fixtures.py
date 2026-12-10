"""Export and independently validate six synthetic fixtures for external readers.

No user files, app install, or reader acceptance claim. Reuse the current
publication producer and the existing pinned validator implementations.
"""
import argparse
import importlib.metadata
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import epubcheck_acceptance as epub
import daisy_schema_acceptance as daisy


def prepare(output, archive, java, schemas, source):
    if importlib.metadata.packages_distributions().get('carr_library'):
        raise RuntimeError('The fixture gate requires an uninstalled application source.')
    binary, modules, runtime = epub._application()
    output.mkdir(parents=False, exist_ok=False)
    pin = epub._read_json(Path(__file__).resolve().parents[1] / 'packaging/epubcheck.json', 32768)
    cases = []
    with TemporaryDirectory(prefix='res13-external-reader-') as tmp:
        root = Path(tmp).resolve()
        tools = root / 'validator'
        tools.mkdir()
        jar = epub.unpack_validator(archive, tools, pin)
        for kind in ('epub', 'daisy-2.02'):
            staging = root / kind
            staging.mkdir()
            for name, book, receipt, provenance in epub.acceptance_cases(staging, kind, ffmpeg=binary, tone_seconds=18):
                if kind == 'epub':
                    result = epub.validate(java, jar, book, staging / (name + '.json'))
                    checked = result['sha256']
                else:
                    result = daisy.validate(book, schemas)
                    checked = result['publication_sha256']
                if max(row['end'] for row in provenance['intervals']) < 15:
                    raise AssertionError('Long observation fixture must be at least 15 seconds.')
                expected = receipt['artifact']['sha256']
                if checked != expected:
                    raise AssertionError('The validator did not verify the exported bytes.')
                target = output / (kind + '-' + book.name)
                with book.open('rb') as incoming, target.open('xb') as outgoing:
                    shutil.copyfileobj(incoming, outgoing)
                if epub.digest(target) != expected or epub.digest(book) != expected:
                    raise AssertionError('Retained fixture bytes differ from the validated publication.')
                cases.append(dict(case=name, format=kind, file=target.name, sha256=expected,
                                  bytes=target.stat().st_size, original_script=provenance['original_script'],
                                  intervals=provenance['intervals'], validator=result))
            if kind == 'epub':
                invalid = staging / 'deliberately-invalid.epub'
                with ZipFile(book) as original, ZipFile(invalid, 'x') as changed:
                    for member in original.infolist():
                        changed.writestr(member, b'application/not-epub' if member.filename == 'mimetype'
                                         else original.read(member.filename))
                negative = epub.validate(java, jar, invalid, staging / 'invalid.json', expected_valid=False)
        if len(cases) != 6 or len({(row['format'], row['case']) for row in cases}) != 6:
            raise AssertionError('Six distinct source-produced publications are required.')
        if any(epub.digest(output / row['file']) != row['sha256'] for row in cases):
            raise AssertionError('A retained fixture changed.')
    result = dict(schema=1, status='PASS', source_commit=source, source_only=True,
                  audio_runtime=runtime, application_module_sha256=modules,
                  validator_archive_sha256=pin['sha256'], publications=cases,
                  invalid_epub_rejected=negative,
                  audio_fixture='Synthetic 18-second 440 Hz tones, not spoken narration',
                  reader_interoperability='NOT_RUN', physical_keyboard='NOT_RUN',
                  actual_nvda='NOT_RUN', speech_quality='NOT_RUN')
    epub._write_report(output / 'manifest.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--java', type=Path, required=True)
    parser.add_argument('--schemas', type=Path, required=True)
    parser.add_argument('--source', required=True)
    args = parser.parse_args()
    prepare(args.output.absolute(), args.archive.resolve(strict=True),
            args.java.resolve(strict=True), args.schemas.resolve(strict=True), args.source)


if __name__ == '__main__':
    main()
