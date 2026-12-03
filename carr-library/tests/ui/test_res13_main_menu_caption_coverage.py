"""Check literal core menu captions against the real locale dictionary."""
import ast
from pathlib import Path
import runpy


def test_all_declared_core_menu_actions_have_ukrainian_caption():
    ui = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
    tree = ast.parse((ui / 'desktop_app.py').read_text(encoding='utf-8'))
    method = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == '_menus')
    assignment = next(node for node in method.body if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == 'menus'
                              for target in node.targets))
    translations = runpy.run_path(str(ui / 'menu_localization.py'))['_ACTION_UK']
    missing = []
    captions = []
    for group in assignment.value.elts:
        for action in group.elts[1].elts:
            original = ast.literal_eval(action.elts[0])
            caption = original.partition('\t')[0].replace('&', '')
            captions.append(caption)
            if caption not in translations:
                missing.append(caption)
    assert len(captions) >= 29
    assert not missing, missing
