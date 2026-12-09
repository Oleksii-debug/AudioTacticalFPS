"""Synthetic Windows path admission and metadata contracts; no native install."""
import importlib.util
import json
from pathlib import Path
import unicodedata

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("res14_path_identity", ROOT / "packaging/install_windows.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)
DIGEST = "a" * 64


@pytest.mark.parametrize("symbol", ["😀", "𐐀", "𠀀", "𝄞"])
@pytest.mark.parametrize("units", [241, 242, 254, 255, 256, 260, 300, 400, 480])
def test_component_budget_is_utf16(symbol, units):
    name = symbol * (units // 2) + "x" * (units % 2)
    with pytest.raises(ValueError, match="invalid manifest path"):
        installer._relative_path("data/" + name)


@pytest.mark.parametrize("symbol", ["😀", "𐐀", "𠀀", "𝄞"])
@pytest.mark.parametrize("units", [2, 119, 239, 240])
def test_valid_component_budget(symbol, units):
    name = symbol * (units // 2) + "x" * (units % 2)
    assert installer._relative_path("data/" + name).as_posix() == "data/" + name


@pytest.mark.parametrize("symbol", ["😀", "𐐀", "𠀀", "𝄞"])
@pytest.mark.parametrize("n", [102, 110, 115, 120])
def test_total_path_budget_is_utf16(symbol, n):
    # Five individually admissible components exceed the total budget.
    name = "/".join([symbol * n] * 5 + ["x" * 10])
    assert len(name.encode("utf-16-le")) // 2 > 1024
    with pytest.raises(ValueError, match="invalid manifest path"):
        installer._relative_path(name)


@pytest.mark.parametrize("text", ["é", "Å", "ñ", "ü", "ї", "й", "가", "ά"])
@pytest.mark.parametrize("mode", ["file", "directory", "prefix", "case"])
def test_canonical_unicode_inventory_aliases(text, mode):
    other = unicodedata.normalize("NFD", text)
    assert other != text
    if mode == "file":
        names = [f"data/{text}.txt", f"data/{other}.txt"]
    elif mode == "directory":
        names = [f"data/{text}/a", f"data/{other}/b"]
    elif mode == "prefix":
        names = [f"data/{text}", f"data/{other}/b"]
    else:
        names = [f"data/{text}/a", f"data/{other.upper()}/b"]
    with pytest.raises(ValueError, match="ambiguous manifest path"):
        installer._inventory_paths(dict.fromkeys(names, DIGEST))


@pytest.mark.parametrize("text", ["é", "Å", "ñ", "ü", "ї", "й", "가", "ά"])
@pytest.mark.parametrize("is_directory", [False, True])
def test_actual_tree_canonical_aliases(tmp_path, text, is_directory):
    root = tmp_path / "root"
    tree = root / "runtime"
    tree.mkdir(parents=True)
    a, b = tree / text, tree / unicodedata.normalize("NFD", text)
    if is_directory:
        a.mkdir()
        try:
            b.mkdir()
        except FileExistsError:
            pytest.skip("filesystem already normalizes Unicode aliases")
    else:
        a.write_bytes(b"first")
        try:
            with b.open("xb") as stream:
                stream.write(b"second")
        except FileExistsError:
            pytest.skip("filesystem already normalizes Unicode aliases")
    with pytest.raises(ValueError, match="ambiguous or oversized runtime inventory"):
        installer._tree_files(root, tree)


@pytest.mark.parametrize("kind", ["array", "object"])
@pytest.mark.parametrize("depth", [65, 66, 1500, 2500, 5000, 10000])
def test_excessively_nested_metadata_has_controlled_error(kind, depth):
    left, right = ("[", "]") if kind == "array" else ('{"x":', "}")
    raw = (left * depth + "null" + right * depth).encode()
    with pytest.raises(ValueError, match="metadata nesting"):
        installer._decode_metadata(raw)


@pytest.mark.parametrize("name", ["дані/книга.txt", "data/é.txt", "data/𐐀.txt", "data/가.txt", "a/b/c"])
def test_distinct_valid_inventory(name):
    files = {name: DIGEST, "data/other.txt": DIGEST}
    assert installer._inventory_paths(files) == files


def test_normal_nested_metadata_is_preserved():
    value = {"a": [{"b": 1.5}, "текст", False], "x": None}
    assert installer._decode_metadata(json.dumps(value).encode()) == value
