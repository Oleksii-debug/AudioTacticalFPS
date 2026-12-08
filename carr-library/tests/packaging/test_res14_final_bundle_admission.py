"""Final manifest must describe the admitted wheels, lock and exact receipt bytes."""
import json
from pathlib import Path

import pytest

from test_res14_staged_wheel_runtime import build, digest, layout, no_publication, wheel


@pytest.mark.parametrize('kind', ['wheel', 'lock', 'extra-wheel', 'missing-wheel', 'linked-wheel', 'extra-dir'])
def test_late_staging_mutation_rejected(layout, monkeypatch, kind):
    mod, dep, app, lock, output = layout
    real = mod.copy_wheel_notices

    def mutate(notices_root, selected, staged):
        receipt = real(notices_root, selected, staged)
        target = staged / 'wheelhouse' / dep.name
        if kind == 'wheel':
            target.write_bytes(wheel('fixture', requires=('unreviewed==1.0',)))
        elif kind == 'lock':
            (staged / 'install.lock').write_bytes(b'--index-url https://example.invalid/\n')
        elif kind == 'extra-wheel':
            (target.parent / 'unreviewed-1.0-py3-none-any.whl').write_bytes(wheel('unreviewed'))
        elif kind == 'missing-wheel':
            target.unlink()
        elif kind == 'extra-dir':
            (target.parent / 'unexpected').mkdir()
        else:
            target.unlink()
            try:
                target.symlink_to(dep)
            except OSError as exc:
                pytest.skip(f'symlink unavailable: {exc}')
        return receipt

    monkeypatch.setattr(mod, 'copy_wheel_notices', mutate)
    with pytest.raises(ValueError):
        build(layout)
    no_publication(output)
    assert dep.is_file()


@pytest.mark.parametrize("kind", ["manifest", "wheel", "new-file"])
def test_written_manifest_must_match_prepared_bytes(layout, monkeypatch, kind):
    mod, dep, app, lock, output = layout
    original_bytes = Path.write_bytes
    original_text = Path.write_text

    def corrupt(path):
        if path.name == 'bundle-manifest.json':
            if kind == "manifest":
                original_bytes(path, b'{"schema":1,"files":{}}\n')
            elif kind == "wheel":
                original_bytes(path.parent / "wheelhouse" / dep.name, wheel("fixture", requires=("foreign==1.0",)))
            else:
                original_bytes(path.parent / "foreign.txt", b"unexpected")

    def write_bytes(path, data):
        n = original_bytes(path, data)
        corrupt(path)
        return n

    def write_text(path, data, *args, **kwargs):
        n = original_text(path, data, *args, **kwargs)
        corrupt(path)
        return n

    monkeypatch.setattr(Path, 'write_bytes', write_bytes)
    monkeypatch.setattr(Path, 'write_text', write_text)
    with pytest.raises(ValueError):
        build(layout)
    no_publication(output)


def test_manifest_contains_exact_wheels_and_lock(layout):
    mod, dep, app, lock, output = layout
    receipt = build(layout)
    path = output / 'bundle-manifest.json'
    manifest = json.loads(path.read_bytes())
    expected = {f'wheelhouse/{p.name}': digest(p.read_bytes()) for p in (dep, app)}
    assert {k: v for k, v in manifest['files'].items() if k.startswith('wheelhouse/')} == expected
    assert manifest['files']['install.lock'] == digest((output / 'install.lock').read_bytes())
    assert receipt['manifest_sha256'] == digest(path.read_bytes())
    assert not list(output.parent.glob('carr-bundle-*'))
