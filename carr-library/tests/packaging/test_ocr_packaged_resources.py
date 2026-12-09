"""Build the real application wheel offline and inspect installed OCR resources."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]


def test_actual_wheel_retains_detector_provenance_and_license(tmp_path):
    # Build in a private copy so stale build/egg-info payloads cannot make an
    # omitted package-data declaration appear to work. No dependency fetch or
    # application/model execution is part of this artifact check.
    project = tmp_path / 'application source'
    project.mkdir()
    shutil.copyfile(ROOT / 'pyproject.toml', project / 'pyproject.toml')
    for directory in ('src', 'bootstrap', 'docs'):
        shutil.copytree(ROOT / directory, project / directory,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.egg-info'))
    output = tmp_path / 'wheels'
    output.mkdir()
    built = subprocess.run(
        [sys.executable, '-I', '-B', '-c',
         'import setuptools.build_meta as backend; '
         'backend.build_wheel(__import__("sys").argv[1])', str(output)],
        cwd=project, capture_output=True, text=True, timeout=120)
    assert built.returncode == 0, built.stdout + built.stderr
    wheel, = output.glob('*.whl')
    with ZipFile(wheel) as archive:
        for filename in ('ocr-model-catalog.json', 'ocr-language-detector.json',
                         'PY3LANGID_LICENSE'):
            packaged = archive.read('carr_library/extract/' + filename)
            original = (ROOT / 'src/carr_library/extract' / filename).read_bytes()
            assert packaged and sha256(packaged).digest() == sha256(original).digest()
        manifest = json.loads(archive.read('carr_library/extract/ocr-language-detector.json'))
        assert manifest['package'] == 'py3langid'
        assert manifest['version'] == '0.4.0'
        # License discovery through distribution metadata is also retained;
        # it cannot substitute for the resource used by the installed app.
        licenses = [name for name in archive.namelist()
                    if '.dist-info/licenses/' in name and name.endswith('/PY3LANGID_LICENSE')]
        assert len(licenses) == 1
        assert archive.read(licenses[0]) == archive.read('carr_library/extract/PY3LANGID_LICENSE')
