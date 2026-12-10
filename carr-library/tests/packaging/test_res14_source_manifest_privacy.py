"""Exercise the actual setuptools manifest grammar without building an application."""
import os
from pathlib import Path
import subprocess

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
