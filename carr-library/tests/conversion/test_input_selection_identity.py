"""Synthetic local sources; no actual user library or native converter required."""
import pytest
from carr_library.conversion import ConversionService
from carr_library.conversion import service as service_module


def setup(tmp_path, kind):
    output = tmp_path / 'reading'
    output.mkdir()
    selected = tmp_path / 'Київ-Žilina.txt'
    if kind == 'directory':
        selected.mkdir()
        source = selected / '東京.txt'
    else:
        source = selected
    source.write_bytes(b'original')
    return output, selected, source


@pytest.mark.parametrize('kind,replacement', [('file','directory'), ('directory','file'),
                                               ('file','file'), ('directory','directory')])
def test_selected_root_replacement_needs_new_selection(tmp_path, kind, replacement):
    output, selected, source = setup(tmp_path, kind)
    converter = ConversionService(output, input_roots=(selected,))
    # Keep the former object alive, so inode reuse is not the explanation.
    old = selected.with_name('retained-original')
    selected.rename(old)
    if replacement == 'directory':
        selected.mkdir()
        changed = selected / '東京.txt'
    else:
        changed = selected
    changed.write_bytes(b'not explicitly selected')
    with pytest.raises(PermissionError, match='selected'):
        converter._input(changed)
    assert changed.read_bytes() == b'not explicitly selected'
    assert (old / source.name if kind == 'directory' else old).read_bytes() == b'original'
    assert not list(output.iterdir())
    # Explicit reselection permits the newly chosen object.
    assert ConversionService(output, input_roots=(selected,))._input(changed)[0] == changed.resolve()


@pytest.mark.parametrize('kind', ['file', 'directory'])
def test_stable_selection_admits_same_inode_revision(tmp_path, kind):
    output, selected, source = setup(tmp_path, kind)
    converter = ConversionService(output, input_roots=(selected,))
    source.write_bytes(b'updated in place')
    path, info = converter._input(source)
    assert path == source.resolve() and info.st_size == len(b'updated in place')


def test_stable_directory_admits_new_nested_document(tmp_path):
    output, selected, _ = setup(tmp_path, 'directory')
    converter = ConversionService(output, input_roots=(selected,))
    nested = selected / 'Нові'
    nested.mkdir()
    child = nested / 'ľščťž.txt'
    child.write_bytes(b'new')
    assert converter._input(child)[0] == child.resolve()


def test_removed_root_does_not_block_independent_selection(tmp_path):
    output, selected, _ = setup(tmp_path, 'directory')
    independent = tmp_path / 'other.txt'
    independent.write_bytes(b'independent')
    converter = ConversionService(output, input_roots=(selected, independent))
    selected.rename(tmp_path / 'retained')
    assert converter._input(independent)[0] == independent.resolve()


def test_valid_enclosing_root_remains_independent_authority(tmp_path):
    output, selected, _ = setup(tmp_path, 'file')
    converter = ConversionService(output, input_roots=(selected, tmp_path))
    selected.rename(tmp_path / 'retained')
    selected.write_bytes(b'new')
    assert converter._input(selected)[0] == selected.resolve()


def test_stable_root_never_admits_unselected_neighbor(tmp_path):
    output, selected, _ = setup(tmp_path, 'directory')
    converter = ConversionService(output, input_roots=(selected,))
    neighbor = tmp_path / 'neighbor.txt'
    neighbor.write_bytes(b'private')
    with pytest.raises(PermissionError):
        converter._input(neighbor)


@pytest.mark.parametrize('batch', [False, True])
def test_public_route_rejects_replaced_root_before_worker(tmp_path, monkeypatch, batch):
    output, selected, source = setup(tmp_path, 'file')
    converter = ConversionService(output, input_roots=(selected,))
    old = selected.with_name('retained-original')
    selected.rename(old)
    selected.mkdir()
    child = selected / 'private.txt'
    child.write_bytes(b'unselected')
    monkeypatch.setattr(service_module, '_invoke',
                        lambda *a, **k: pytest.fail('unselected source reached worker'))
    with pytest.raises(PermissionError, match='selected'):
        if batch:
            converter.extract_many((child,))
        else:
            converter.extract(child, 'result.txt')
    assert old.read_bytes() == b'original' and child.read_bytes() == b'unselected'
    assert not list(output.iterdir())


def test_actual_worker_cannot_publish_after_selected_directory_is_replaced(tmp_path, monkeypatch):
    output, selected, source = setup(tmp_path, 'directory')
    converter = ConversionService(output, input_roots=(selected,))
    original_invoke = service_module._invoke
    old = selected.with_name('retained-root')

    def replace_after_worker(*args, **kwargs):
        result = original_invoke(*args, **kwargs)
        selected.rename(old)
        selected.mkdir()
        # Even the same original inode at the same path cannot carry the
        # authorization of a directory that is no longer selected.
        (old / source.name).rename(source)
        return result

    monkeypatch.setattr(service_module, '_invoke', replace_after_worker)
    with pytest.raises(PermissionError, match='selected'):
        converter.extract(source, 'result.txt')
    assert old.is_dir() and source.read_bytes() == b'original'
    assert not list(output.iterdir())
