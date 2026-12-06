"""Real Git checkout controls; no SAPI synthesis or Windows claim."""
import hashlib
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import res02_sapi4_reader_probe as probe


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root, stderr=subprocess.STDOUT)


@pytest.fixture
def checkout(tmp_path):
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'config', 'user.name', 'Synthetic source fixture')
    git(tmp_path, 'config', 'user.email', 'synthetic@example.invalid')
    git(tmp_path, 'config', 'core.autocrlf', 'false')
    product = tmp_path / 'carr-library'
    relative = 'src/carr_library/audio/model_manifest.py'
    script = product / relative
    script.parent.mkdir(parents=True)
    script.write_bytes(b'VALUE = 1\n')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'Synthetic reader source')
    commit = git(tmp_path, 'rev-parse', 'HEAD').decode().strip()
    return product, script, relative, commit


def check(checkout, *, file=None, relative=None):
    product, script, name, commit = checkout
    return probe.source_fingerprints(product, commit, [(file or script, relative or name)])


def test_exact_committed_content(checkout):
    _, script, name, _ = checkout
    assert check(checkout) == {name: hashlib.sha256(script.read_bytes()).hexdigest()}


def test_crlf_checkout_has_raw_fingerprint(checkout):
    _, script, name, _ = checkout
    script.write_bytes(b'VALUE = 1\r\n')
    assert check(checkout) == {name: hashlib.sha256(b'VALUE = 1\r\n').hexdigest()}


@pytest.mark.parametrize('flag', ['--assume-unchanged', '--skip-worktree'])
def test_hidden_source_drift_refused(checkout, flag):
    product, script, name, _ = checkout
    git(product, 'update-index', flag, name)
    script.write_bytes(b'VALUE = 2\n')
    # The original probe's Git admission sees no diff on these real flags.
    assert git(product, 'diff', '--exit-code', 'HEAD', '--', 'src') == b''
    with pytest.raises(AssertionError, match='Source bytes differ'):
        check(checkout)


def test_wrong_module_origin_refused(checkout):
    product, script, _, _ = checkout
    wrong = product / 'shadow.py'
    wrong.write_bytes(script.read_bytes())
    with pytest.raises(AssertionError, match='Wrong module'):
        check(checkout, file=wrong)


def test_untracked_helper_refused(checkout):
    product, script, _, _ = checkout
    relative = 'scripts/res02_piper_reader_probe.py'
    helper = product / relative
    helper.parent.mkdir()
    helper.write_bytes(script.read_bytes())
    with pytest.raises(AssertionError, match='Untracked source'):
        check(checkout, file=helper, relative=relative)


def test_recheck_refuses_source_changed_after_initial_admission(checkout):
    _, script, _, _ = checkout
    assert check(checkout)
    script.write_bytes(b'VALUE = 9\n')
    with pytest.raises(AssertionError, match='Source bytes differ'):
        check(checkout)
