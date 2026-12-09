"""Capture the requested composed-source strict gate without editing its tree."""
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic

root = Path('/workspace/scratch/65d05310cdc5/resonance-composed')
evidence = Path(__file__).parent
scope = sys.argv[1]
suites = {
    'reader': [
        'tests/reader/test_res02_capture_original.py',
        'tests/citations/test_text_attestation.py',
        'tests/citations/test_res10_attestation_cancellation.py',
        'tests/reader/test_book_source.py',
        'tests/reader/test_reading_desk.py',
        'tests/reader/test_res02_desk_admission.py',
        'tests/reader/test_res02_ordered_selection_snapshot.py',
    ],
    'conversion': [
        'tests/conversion/test_publication_text_identity.py',
        'tests/conversion/test_conversion.py',
        'tests/conversion/test_reading_handoff.py',
    ],
}[scope]
paths = {
    'carr-library/scripts/ci_check.py',
    'carr-library/src/carr_library/application.py',
    'carr-library/src/carr_library/ingest/pipeline.py',
    'carr-library/src/carr_library/ingest/file_pdf_ingest.py',
    'carr-library/src/carr_library/ingest/streamed_ingest.py',
    'carr-library/src/carr_library/audio/jobs.py',
    'carr-library/src/carr_library/native_file_metadata.py',
    *('carr-library/' + suite for suite in suites),
}
if scope == 'reader':
    paths.update({
        'carr-library/src/carr_library/citations/text_attestation.py',
        'carr-library/src/carr_library/reader/_capture_original.py',
        'carr-library/src/carr_library/reader/book_source.py',
        'carr-library/src/carr_library/reader/reading_desk.py',
        '.github/workflows/res02-source-reading.yml',
    })
else:
    paths.update({
        'carr-library/src/carr_library/conversion/service.py',
        'carr-library/src/carr_library/conversion/worker.py',
        'carr-library/src/carr_library/conversion/models.py',
        '.github/workflows/res10-exact-source.yml',
    })


def identities():
    return {path: sha256((root / path).read_bytes()).hexdigest() for path in sorted(paths)}


before = identities()
head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=root, text=True).strip()
command = [sys.executable, '-B', 'scripts/ci_check.py', '--jobs', '2', *suites]
started = monotonic()
result = subprocess.run(command, cwd=root / 'carr-library', text=True,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
elapsed = monotonic() - started
assert identities() == before
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip() == head
raw = result.stdout.encode('utf-8')
(evidence / f'{scope}-strict.log').write_bytes(raw)
record = dict(scope=scope, head=head, tree=tree, command=command, returncode=result.returncode,
              elapsed_seconds=elapsed, python=sys.version, platform=sys.platform,
              pytest_version=version('pytest'), reportlab_version=version('reportlab'),
              source_sha256_before_and_after=before, log_sha256=sha256(raw).hexdigest())
(evidence / f'{scope}-strict.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
print('scope', scope, 'exit', result.returncode)
print('\n'.join(line for line in result.stdout.splitlines()
                if line.startswith(('RUN:', 'PASS:', 'FAIL:', 'Required suites'))))
sys.exit(result.returncode)
