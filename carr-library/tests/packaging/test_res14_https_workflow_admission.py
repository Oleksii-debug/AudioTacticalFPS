"""Static source contract for the configured HTTPS workflow's direct inputs."""
from pathlib import Path
import re

import pytest


WORKFLOW = (Path(__file__).resolve().parents[3] / '.github/workflows'
            / 'res14-configured-https-source.yml')
DIRECT_INPUTS = (
    'carr-library/src/carr_library/security/updates.py',
    'carr-library/src/carr_library/security/_files.py',
    'carr-library/src/carr_library/security/anchors.py',
    'carr-library/src/carr_library/security/entitlements.py',
    'carr-library/src/carr_library/security/installation.py',
    'carr-library/src/carr_library/security/managed_installation.py',
    'carr-library/src/carr_library/security/controller.py',
    'carr-library/src/carr_library/managed_installation.py',
    'carr-library/src/carr_library/delivery_contract.py',
    'carr-library/src/carr_library/storage/revisions.py',
    'carr-library/src/carr_library/library_backup.py',
    'carr-library/src/carr_library/ingest/writer_guard.py',
    'carr-library/src/carr_library/audio/jobs.py',
    'carr-library/packaging/install_windows.py',
    'carr-library/packaging/trusted-client.lock',
    'carr-library/pyproject.toml',
    'carr-library/scripts/ci_check.py',
    'carr-library/tests/conftest.py',
    'carr-library/tests/security/conftest.py',
)
TEST_PATH = 'tests/packaging/test_res14_https_workflow_admission.py'


def _paths(text):
    # Fixed-format contract: only direct entries in the pull_request paths block.
    block = text.split('  pull_request:\n', 1)[1].split('  workflow_dispatch:', 1)[0]
    block = block.split('    paths:\n', 1)[1]
    return re.findall(r"^      - '([^']+)'$", block, re.M)


def _selectors(text):
    lines = re.findall(r'^          python scripts/ci_check[.]py .*$', text, re.M)
    return [path for line in lines for path in re.findall(r'\btests/[\w/]+[.]py\b', line)]


@pytest.mark.parametrize('path', DIRECT_INPUTS)
def test_direct_input_triggers_https_qualification(path):
    assert _paths(WORKFLOW.read_text(encoding='utf-8')).count(path) == 1


def test_active_selected_suites_trigger_qualification():
    text = WORKFLOW.read_text(encoding='utf-8')
    paths = _paths(text)
    selectors = _selectors(text)
    assert len(selectors) == len(set(selectors))
    assert len(selectors) >= 8
    missing = [path for path in selectors if paths.count('carr-library/' + path) != 1]
    assert not missing, missing


def test_workflow_qualifies_its_own_trigger_contract_offline():
    text = WORKFLOW.read_text(encoding='utf-8')
    assert _selectors(text).count(TEST_PATH) == 1
    assert _paths(text).count('carr-library/' + TEST_PATH) == 1
    lines = re.findall(r'^          python scripts/ci_check[.]py .*$', text, re.M)
    assert all('--allow-loopback' not in line for line in lines if TEST_PATH in line)


def test_trigger_paths_unique():
    paths = _paths(WORKFLOW.read_text(encoding='utf-8'))
    assert len(paths) == len(set(paths))
