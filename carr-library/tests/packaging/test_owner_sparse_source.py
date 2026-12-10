"""Exercise the installed owner's sparse source selection with real Git."""
import importlib.util
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("owner_sparse_source", ROOT / "packaging/setup_owner.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def test_real_sparse_checkout_keeps_install_inputs_and_exact_history(tmp_path):
    repository = tmp_path / "owner sources Ω"
    repository.mkdir()
    environment = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_CONFIG_SYSTEM=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(*args, cwd=repository):
        return subprocess.check_output(
            ["git", "-c", "core.autocrlf=false", "-C", str(cwd), *args],
            env=environment, stderr=subprocess.PIPE, timeout=30,
        )

    git("init", "--quiet")
    kept = {
        "LICENSE": b"repository license\n",
        "carr-library/pyproject.toml": b"build configuration\n",
        "carr-library/src/carr_library/__main__.py": b"application\n",
        "carr-library/bootstrap/vendor/LICENSE": b"third-party notice\n",
        "carr-library/packaging/wheel-notices/NOTICE.txt": b"dependency notice\n",
        "carr-library/packaging/windows-semantic-cp311.lock": b"exact pins\n",
        "carr-library/scripts/prepare_piper_studio_runtime.py": b"voice setup\n",
        "carr-library/docs/START_V3_UK.txt": "Посібник\n".encode(),
        "carr-library/docs/reference/kx47/README.md": b"retained source reference\n",
    }
    excluded = {
        "carr-library/docs/acceptance/old-run/original.zip": b"old qualification archive\n",
        "carr-library/docs/evidence/old-run/report.json": b"old qualification report\n",
        "carr-library/tests/fixtures/book.pdf": b"test fixture\n",
        "unrelated-game/assets/scene.bin": b"other project\n",
    }
    for relative, raw in {**kept, **excluded}.items():
        destination = repository / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
    git("add", ".")
    git("-c", "user.name=Resonance source check", "-c", "user.email=source-check@example.invalid",
        "commit", "--quiet", "-m", "exact synthetic source")
    before = {name: git("rev-parse", name) for name in ("HEAD", "HEAD^{tree}")}
    inventory = git("ls-tree", "-r", "HEAD")

    git("sparse-checkout", "set", "--no-cone", "--", *setup.OWNER_SOURCE_PATTERNS)

    assert {name: git("rev-parse", name) for name in before} == before
    assert git("ls-tree", "-r", "HEAD") == inventory
    assert git("status", "--porcelain") == b""
    for relative, raw in kept.items():
        assert (repository / relative).read_bytes() == raw
    for relative in excluded:
        assert not (repository / relative).exists()
        assert git("show", "HEAD:" + relative) == excluded[relative]

    # Follow the shipped installer's order in a second empty repository:
    # select the paths before fetching or checking out any source commit.
    fresh = tmp_path / "new source checkout Ω"
    fresh.mkdir()
    git("init", "--quiet", cwd=fresh)
    git("sparse-checkout", "set", "--no-cone", "--", *setup.OWNER_SOURCE_PATTERNS, cwd=fresh)
    git("fetch", "--quiet", "--depth=1", str(repository), before["HEAD"].decode().strip(), cwd=fresh)
    git("checkout", "--detach", "FETCH_HEAD", cwd=fresh)
    assert {name: git("rev-parse", name, cwd=fresh) for name in before} == before
    assert git("status", "--porcelain", cwd=fresh) == b""
    assert all((fresh / relative).read_bytes() == raw for relative, raw in kept.items())
    assert not any((fresh / relative).exists() for relative in excluded)
