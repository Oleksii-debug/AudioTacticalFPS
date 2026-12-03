"""Source-level MSW label creation order; native UIA/MSAA remains separate."""
import ast
from pathlib import Path
import carr_library
import pytest

UI = Path(carr_library.__file__).resolve().parent / 'ui'


def statements(path):
    tree = ast.parse((UI / path).read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        for field in ('body', 'orelse', 'finalbody'):
            value = getattr(node, field, None)
            if isinstance(value, list):
                yield value


def label_literal(value):
    if isinstance(value, ast.Call) and ast.unparse(value.func) == 't' and len(value.args) == 1:
        value = value.args[0]
    return value.value if isinstance(value, ast.Constant) else None


@pytest.mark.parametrize('path,caption,target', [
    ('topic_panel.py', 'Topic name', 'self.name'),
    ('topic_panel.py', 'Move to parent topic', 'self.destination'),
    ('topic_panel.py', 'Topic operation status', 'self.status'),
    ('evidence_panel.py', 'Saved evidence', 'self.items'),
    ('evidence_panel.py', 'Evidence source page or segment', 'self.page_choice'),
    ('evidence_panel.py', 'Exact quotation (read only)', 'self.quote'),
    ('evidence_panel.py', 'Source citation (read only)', 'self.citation'),
    ('evidence_panel.py', 'Research note (editable)', 'self.note'),
    ('evidence_panel.py', 'Evidence operation status', 'self.status'),
    ('workspace_shell.py', 'Library and research topic', 'self.choice'),
    ('workspace_shell.py', 'Library operation status', 'self.status'),
    ('academic_library_dialog.py', 'Reference save status', 'self.status'),
    ('academic_library_dialog.py', 'References to import; Space selects or clears an entry', 'self.entries'),
    ('academic_library_dialog.py', 'Import preview details and warnings', 'self.details'),
    ('academic_library_dialog.py', 'Bibliography import status', 'self.status'),
    ('academic_library_dialog.py', 'Academic references', 'self.references'),
    ('academic_library_dialog.py', 'Selected reference details', 'self.details'),
    ('academic_library_dialog.py', 'Academic library status', 'self.status'),
    ('acquisition_dialog.py', 'DOI or DOI resolver link', 'self.doi'),
    ('acquisition_dialog.py', 'Your email for Unpaywall', 'self.email'),
    ('acquisition_dialog.py', 'Complete DOI metadata and provider provenance preview', 'self.metadata_preview'),
    ('acquisition_dialog.py', 'Metadata update target', 'selected'),
    ('acquisition_dialog.py', 'Source URL, version, license and access claims', 'self.source_preview'),
    ('acquisition_dialog.py', 'DOI/ISBN acquisition status', 'self.status'),
])
def test_native_label_precedes_creation(path, caption, target):
    for body in statements(path):
        for label, control in zip(body, body[1:]):
            if not isinstance(control, ast.Assign) or len(control.targets) != 1:
                continue
            if ast.unparse(control.targets[0]) != target:
                continue
            if not isinstance(control.value, ast.Call) or not ast.unparse(control.value.func).startswith('wx.'):
                continue
            if any(isinstance(n, ast.Call) and ast.unparse(n.func) == 'wx.StaticText'
                   and any(k.arg == 'label' and label_literal(k.value) == caption
                           for k in n.keywords)
                   for n in ast.walk(label)):
                return
    pytest.fail(f'{path}: {caption} must precede {target} in native creation order')


@pytest.mark.parametrize('helper', ['label_control', 'filter_control'])
def test_factory_constructs_control_after_static_label(helper):
    tree = ast.parse((UI / 'academic_library_dialog.py').read_text(encoding='utf-8'))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == helper)
    label = next(i for i, stmt in enumerate(fn.body) if any(isinstance(n, ast.Call)
                 and ast.unparse(n.func) == 'wx.StaticText' for n in ast.walk(stmt)))
    control = next(i for i, stmt in enumerate(fn.body) if any(isinstance(n, ast.Call)
                   and ast.unparse(n.func) == 'make_control' for n in ast.walk(stmt)))
    assert label < control
