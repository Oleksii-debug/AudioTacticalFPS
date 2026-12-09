"""Bind retained SBOM evidence to the exact selected wheel and sealed bytes."""
import json
from pathlib import Path

import pytest
from test_res14_staged_wheel_runtime import build, digest, layout, no_publication, wheel


def sbom_input(layout, hashes=None):
    mod, dep, app, lock, output = layout
    selected = digest(dep.read_bytes())
    alternate = digest(wheel('fixture', requires=('different==1.0',)))
    lock.write_text(f'fixture==1.0 --hash=sha256:{selected} --hash=sha256:{alternate}\n', encoding='utf-8')
    component = {'name': 'fixture', 'version': '1.0'}
    if hashes is not None:
        component['hashes'] = [{'alg': 'SHA-256', 'content': {'selected': selected, 'alternate': alternate}[h]}
                               for h in hashes]
    path = output.parent / 'source-sbom.json'
    path.write_bytes(json.dumps({'bomFormat': 'CycloneDX', 'specVersion': '1.5',
                                 'components': [component]}).encode())
    return path


@pytest.mark.parametrize('hashes', [None, [], ['selected'], ['alternate', 'selected']])
def test_exact_selected_wheel_and_original_sbom_are_both_retained(layout, hashes):
    mod, dep, app, lock, output = layout
    source = sbom_input(layout, hashes)
    expected = source.read_bytes()
    build(layout, sbom=source)
    assert (output / 'runtime-sbom.cdx.json').read_bytes() == expected
    manifest = json.loads((output / 'bundle-manifest.json').read_bytes())
    assert manifest['files']['runtime-sbom.cdx.json'] == digest(expected)
    assert manifest['files'][f'wheelhouse/{dep.name}'] == digest(dep.read_bytes())


def test_hash_of_another_locked_wheel_does_not_authorize_selected_sbom(layout):
    source = sbom_input(layout, ['alternate'])
    with pytest.raises(ValueError, match='SBOM.*selected wheel'):
        build(layout, sbom=source)
    no_publication(layout[-1])


@pytest.mark.parametrize('bad', [
    None, True, 42, [], {}, '', 'pkg:pypi/other@1.0',
    'pkg:pypi/fixture@2.0', 'pkg:npm/fixture@1.0',
    'pkg:pypi/fixture@1.0?repository_url=other',
    'pkg:pypi/fixture@1.0#other', 'pkg:pypi/fixture@1.0\n',
])
def test_contradictory_purl_cannot_authorize_selected_wheel(layout, bad):
    source = sbom_input(layout, ['selected'])
    bom = json.loads(source.read_bytes())
    bom['components'][0]['purl'] = bad
    source.write_text(json.dumps(bom), encoding='utf-8')
    with pytest.raises(ValueError, match='package URL'):
        build(layout, sbom=source)
    no_publication(layout[-1])


@pytest.mark.parametrize('present', [False, True])
def test_optional_or_canonical_purl_preserves_original_sbom(layout, present):
    source = sbom_input(layout, ['selected'])
    bom = json.loads(source.read_bytes())
    bom['components'][0]['name'] = 'Fixture'
    if present:
        bom['components'][0]['purl'] = 'pkg:pypi/fixture@1.0'
    raw = json.dumps(bom).encode()
    source.write_bytes(raw)
    build(layout, sbom=source)
    assert (layout[-1] / 'runtime-sbom.cdx.json').read_bytes() == raw


@pytest.mark.parametrize('mutation', ['rewrite', 'delete', 'inject'])
def test_final_inventory_cannot_adopt_unreviewed_sbom(layout, monkeypatch, mutation):
    mod, dep, app, lock, output = layout
    source = sbom_input(layout, ['selected']) if mutation != 'inject' else None
    real = Path.write_bytes
    def write(path, raw):
        n = real(path, raw)
        if path.name == 'runtime-sbom.cdx.json':
            if mutation == 'rewrite':
                real(path, b'{"synthetic":"substituted"}')
            elif mutation == 'delete':
                path.unlink()
        if mutation == 'inject' and path.name == 'install.lock':
            real(path.parent / 'runtime-sbom.cdx.json', b'{"synthetic":"unreviewed"}')
        return n
    monkeypatch.setattr(Path, 'write_bytes', write)
    with pytest.raises(ValueError, match='SBOM'):
        build(layout, sbom=source)
    no_publication(output)


@pytest.mark.parametrize('size', [4 * 1024**2 + 1, 5 * 1024**2])
def test_runtime_sbom_has_bounded_input(layout, size):
    source = sbom_input(layout)
    raw = source.read_bytes()
    source.write_bytes(raw + b' ' * (size - len(raw)))
    with pytest.raises(ValueError, match='SBOM exceeds'):
        build(layout, sbom=source)
    no_publication(layout[-1])


@pytest.mark.parametrize('where', ['dependency', 'root'])
@pytest.mark.parametrize('nested', [
    [{'type': 'library', 'name': 'unlocked', 'version': '9.0'}],
    [{'type': 'library', 'name': 'fixture', 'version': '1.0'}],
    None, {}, 'hidden',
])
def test_nested_inventory_cannot_bypass_flat_locked_components(layout, where, nested):
    source = sbom_input(layout, ['selected'])
    bom = json.loads(source.read_bytes())
    root = {'name': 'application', 'version': '0.1'}
    bom['metadata'] = {'component': root}
    container = bom['components'][0] if where == 'dependency' else root
    container['components'] = nested
    source.write_text(json.dumps(bom), encoding='utf-8')
    with pytest.raises(ValueError, match='nested component inventory'):
        build(layout, sbom=source)
    no_publication(layout[-1])


def test_empty_nested_arrays_preserve_flat_inventory_and_graph(layout):
    source = sbom_input(layout, ['selected'])
    bom = json.loads(source.read_bytes())
    bom['components'][0].update({'bom-ref': 'fixture', 'components': []})
    bom['metadata'] = {'component': {'name': 'application', 'version': '0.1',
                                      'bom-ref': 'root', 'components': []}}
    bom['dependencies'] = [{'ref': 'root', 'dependsOn': ['fixture']},
                           {'ref': 'fixture', 'dependsOn': []}]
    raw = json.dumps(bom).encode()
    source.write_bytes(raw)
    build(layout, sbom=source)
    assert (layout[-1] / 'runtime-sbom.cdx.json').read_bytes() == raw
