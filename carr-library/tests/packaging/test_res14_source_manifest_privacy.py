"""Exercise the actual setuptools manifest grammar without building an application."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

from setuptools._distutils.filelist import FileList

ROOT = Path(__file__).resolve().parents[2]


def test_source_manifest_excludes_raw_history_but_retains_public_documentation():
    history_roots = ("docs/acceptance/", "docs/evidence/")
    raw_suffixes = ("-job.txt", ".base64.txt", ".json")
    excluded = {
        f"{root}{leaf}"
        for root in history_roots
        for leaf in ("synthetic-job.txt", "nested/original.zip.base64.txt", "nested/receipt.json")
    }
    retained = {
        "docs/RUNNING.md",
        "docs/synthetic-job.txt",
        "docs/synthetic-artifact.base64.txt",
        "docs/synthetic-catalog.json",
        "docs/catalogs/synthetic-runtime.json",
        "docs/acceptance/nested/review.txt",
        "docs/evidence/review.txt",
        "packaging/source_wheel.py",
        "scripts/ci_check.py",
    }
    raw = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "."], cwd=ROOT, timeout=30
    )
    tracked = set(raw.decode("utf-8").split("\0")) - {""}
    history = {
        name for name in tracked
        if name.startswith(history_roots) and name.endswith(raw_suffixes)
    }
    files = FileList()
    files.set_allfiles(sorted(os.path.normpath(name) for name in tracked | excluded | retained))
    for line in (ROOT / "MANIFEST.in").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            files.process_template_line(line)
    admitted = {Path(name).as_posix() for name in files.files}
    assert not (excluded | history) & admitted
    assert retained <= admitted


def test_source_archive_retains_windows_build_and_qualification_inputs(tmp_path):
    """The actual backend must ship the files used to rebuild native helpers."""
    required = (
        'packaging/native-launcher/launcher.c',
        'packaging/native-launcher/launcher_core.h',
        'packaging/native-launcher/launcher.rc',
        'packaging/native-launcher/launcher.manifest',
        'packaging/native-launcher/build_msvc.ps1',
        'packaging/native-launcher/test_launcher_core.c',
        'packaging/native-launcher/windows_child_probe.c',
        'packaging/native-launcher/windows_ci_steps.yml',
        'packaging/windows_installer/prepare_inno.ps1',
        'packaging/windows_installer/windows_ci_steps.yml',
        'packaging/ffmpeg6-msvc-workflow-fragment.yml',
        'scripts/prepare_nvda_acceptance.ps1',
        'scripts/wdk_devcon.ps1',
        'scripts/res14_wfp_test_guard.c',
        'scripts/res05_ci_apt.sh',
        'scripts/qualification/res11/zotero_interop_test.js',
        'scripts/qualification/res12/run_qwen_graph_offline.sh',
    )
    project = tmp_path / 'source-project'
    project.mkdir()
    (project / 'fixture.py').write_text('VALUE = 1\n', encoding='utf-8')
    (project / 'README.md').write_text('Synthetic packaging contract.\n', encoding='utf-8')
    (project / 'pyproject.toml').write_text(
        '[build-system]\nrequires = ["setuptools>=77,<85"]\n'
        'build-backend = "setuptools.build_meta"\n'
        '[project]\nname = "resonance-source-contract"\nversion = "1.0"\n'
        '[tool.setuptools]\npy-modules = ["fixture"]\n', encoding='utf-8')
    shutil.copyfile(ROOT / 'MANIFEST.in', project / 'MANIFEST.in')
    for relative in required:
        destination = project / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, destination)
    excluded = (
        'docs/acceptance/nested/synthetic-job.txt',
        'docs/evidence/nested/synthetic.zip.base64.txt',
        'docs/acceptance/nested/synthetic-receipt.json',
    )
    for relative in excluded:
        destination = project / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text('synthetic non-distributable history\n', encoding='utf-8')
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c',
         'from setuptools.build_meta import build_sdist; build_sdist("dist")'],
        cwd=project, capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    archives = list((project / 'dist').glob('*.tar.gz'))
    assert len(archives) == 1
    with tarfile.open(archives[0], 'r:gz') as archive:
        files = {member.name.split('/', 1)[1]: member
                 for member in archive.getmembers() if member.isfile()}
        assert set(required) <= files.keys(), sorted(set(required) - files.keys())
        assert not set(excluded) & files.keys()
        for relative in required:
            assert archive.extractfile(files[relative]).read() == (ROOT / relative).read_bytes()
