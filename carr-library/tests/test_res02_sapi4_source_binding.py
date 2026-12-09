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


@pytest.fixture
def reader_checkout(tmp_path, monkeypatch):
    """Real Git and production admission prefix; no actual engine loading."""
    from types import ModuleType, SimpleNamespace

    root = tmp_path / 'checkout'
    root.mkdir()
    git(root, 'init', '-q')
    git(root, 'config', 'user.name', 'Synthetic source fixture')
    git(root, 'config', 'user.email', 'synthetic@example.invalid')
    git(root, 'config', 'core.autocrlf', 'false')
    product = (root / 'carr-library').resolve()
    packages = ('carr_library', 'carr_library.audio', 'carr_library.reader')
    for name in packages:
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)
        if '.' in name:
            parent, child = name.rsplit('.', 1)
            setattr(sys.modules[parent], child, module)
    modules = ('application', 'runtime_settings', 'audio.engines',
               'audio.model_manifest', 'audio.sapi4', 'audio.sapi4_worker',
               'reader.live_speech', 'reader.reading_desk', 'reader.reading_state')
    for suffix in modules:
        name = 'carr_library.' + suffix
        module = ModuleType(name)
        path = product / ('src/' + name.replace('.', '/') + '.py')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'VALUE = 1\n')
        module.__file__ = str(path)
        monkeypatch.setitem(sys.modules, name, module)
        parent, child = name.rsplit('.', 1)
        setattr(sys.modules[parent], child, module)
    scripts = product / 'scripts'
    scripts.mkdir()
    own = scripts / 'res02_sapi4_reader_probe.py'
    helper = scripts / 'res02_piper_reader_probe.py'
    for path in (own, helper):
        path.write_bytes(b'VALUE = 1\n')
    monkeypatch.setattr(probe, '__file__', str(own))
    piper = ModuleType('res02_piper_reader_probe')
    piper.__file__ = str(helper)
    monkeypatch.setitem(sys.modules, piper.__name__, piper)
    git(root, 'add', '.')
    git(root, 'commit', '-qm', 'Synthetic reader source')
    commit = git(root, 'rev-parse', 'HEAD').decode().strip()
    args = SimpleNamespace(product=product, source_commit=commit,
                           manifest=tmp_path / 'absent-manifest.json',
                           output=tmp_path / 'unused-receipt.json')
    worker = sys.modules['carr_library.audio.sapi4_worker']
    return args, worker


@pytest.mark.parametrize('flag', ['--assume-unchanged', '--skip-worktree'])
def test_run_refuses_hidden_native_worker_drift(reader_checkout, flag):
    args, worker = reader_checkout
    relative = 'src/carr_library/audio/sapi4_worker.py'
    git(args.product, 'update-index', flag, relative)
    Path(worker.__file__).write_bytes(b'VALUE = 2\n')
    assert git(args.product, 'diff', '--exit-code', 'HEAD', '--', 'src') == b''
    with pytest.raises(AssertionError, match='Source bytes differ: ' + relative):
        probe.run(args)
    assert not args.output.exists()


def test_run_refuses_shadowed_native_worker(reader_checkout):
    args, worker = reader_checkout
    shadow = args.product.parent / 'shadow_worker.py'
    shadow.write_bytes(Path(worker.__file__).read_bytes())
    worker.__file__ = str(shadow)
    with pytest.raises(AssertionError, match='Wrong module: src/carr_library/audio/sapi4_worker.py'):
        probe.run(args)
    assert not args.output.exists()


@pytest.mark.parametrize('ending', [b'\n', b'\r\n'])
def test_run_records_native_worker_digest(reader_checkout, monkeypatch, ending):
    args, worker = reader_checkout
    relative = 'src/carr_library/audio/sapi4_worker.py'
    raw = b'VALUE = 1' + ending
    Path(worker.__file__).write_bytes(raw)
    # The CRLF case exercises source_fingerprints rather than the preliminary
    # Git diff, which is intentionally bypassed by a real index visibility flag.
    git(args.product, 'update-index', '--assume-unchanged', relative)
    original = probe.source_fingerprints
    class AdmissionObserved(Exception):
        pass

    def capture(product, commit, files):
        hashes = original(product, commit, files)
        assert hashes[relative] == hashlib.sha256(raw).hexdigest()
        raise AdmissionObserved

    monkeypatch.setattr(probe, 'source_fingerprints', capture)
    with pytest.raises(AdmissionObserved):
        probe.run(args)
    assert not args.output.exists()


# Piper uses two checkouts in CI; this helper binds only actual product modules.
def piper_receipt(checkout, *, file=None, commit=None):
    from types import SimpleNamespace
    from res02_piper_runtime_probe import product_source_fingerprints
    product, script, _, head = checkout
    module = SimpleNamespace(__file__=str(file or script))
    return product_source_fingerprints(product, commit or head,
                                      [(module, 'audio/model_manifest.py')])


def test_piper_product_exact_committed_bytes(checkout):
    _, script, _, _ = checkout
    assert piper_receipt(checkout) == {'audio/model_manifest.py': hashlib.sha256(script.read_bytes()).hexdigest()}


@pytest.mark.parametrize('flag', ['--assume-unchanged', '--skip-worktree'])
def test_piper_product_hidden_source_drift(checkout, flag):
    product, script, name, _ = checkout
    git(product, 'update-index', flag, name)
    script.write_bytes(b'VALUE = 2\n')
    assert git(product, 'diff', '--exit-code', 'HEAD', '--', 'src') == b''
    with pytest.raises(AssertionError, match='Source bytes differ'):
        piper_receipt(checkout)


def test_piper_product_wrong_import_origin(checkout):
    product, script, _, _ = checkout
    other = product / 'shadow.py'
    other.write_bytes(script.read_bytes())
    with pytest.raises(AssertionError, match='Wrong module'):
        piper_receipt(checkout, file=other)


def test_piper_product_changed_head_even_with_same_modules(checkout):
    product, _, _, _ = checkout
    assert piper_receipt(checkout)
    git(product, 'commit', '--allow-empty', '-qm', 'Unrelated revision')
    with pytest.raises(AssertionError, match='Wrong product checkout'):
        piper_receipt(checkout)


def test_piper_product_late_change(checkout):
    _, script, _, _ = checkout
    assert piper_receipt(checkout)
    script.write_bytes(b'VALUE = 9\n')
    with pytest.raises(AssertionError, match='Source bytes differ'):
        piper_receipt(checkout)


def test_piper_product_crlf_raw_fingerprint(checkout):
    _, script, _, _ = checkout
    before = piper_receipt(checkout)
    script.write_bytes(b'VALUE = 1\r\n')
    after = piper_receipt(checkout)
    assert after == {'audio/model_manifest.py': hashlib.sha256(script.read_bytes()).hexdigest()}
    assert before != after
