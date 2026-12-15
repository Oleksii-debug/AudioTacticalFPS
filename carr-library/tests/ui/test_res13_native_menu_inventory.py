"""Complete live main-window menu/command inventory on an isolated Windows source frame.

Native wx control introspection and registry checks only. No command handler,
physical keyboard, UIA/MSAA client or NVDA speech is executed by this test.
"""
import json
import os
from pathlib import Path
import re
import sys

import pytest


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires Windows native menu controls')
def test_every_live_main_menu_route_has_bilingual_native_registry_inventory(tmp_path):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.keyboard_labels import command_label, matches_command

    app = wx.GetApp() or wx.App(False)
    frame = DesktopFrame(LibraryApp(tmp_path / 'isolated-library'))
    bar = frame.GetMenuBar()
    manager = frame.keyboard_commands
    errors, snapshots = [], {}

    def require(condition, detail):
        if not condition:
            errors.append(detail)

    def has_uk(text):
        return bool(re.search('[А-Яа-яІіЇїЄєҐґ]', text))

    def snapshot(language):
        rows, headers = [], []
        by_native = {}
        for identity, binding in manager.bindings.items():
            by_native.setdefault(binding.item.GetId(), []).append((identity, binding))
        specs = {spec.command_id: spec for spec in manager.registry.commands('main')}
        observed = set()

        def walk(menu, prefix, enabled):
            for item in menu.GetMenuItems():
                if item.IsSeparator():
                    continue
                label = item.GetItemLabel()
                caption, _, shortcut = label.partition('\t')
                path = [*prefix, caption]
                active = enabled and item.IsEnabled()
                if language == 'uk':
                    require(has_uk(caption), f'Untranslated menu caption: {path}')
                child = item.GetSubMenu()
                if child is not None:
                    walk(child, path, active)
                    continue
                identifier = item.GetId()
                require(identifier not in observed, f'Duplicate native ID: {path}')
                observed.add(identifier)
                bindings = by_native.get(identifier, [])
                # Exit is explicitly OS-owned Alt+F4, not configurable.
                os_owned = shortcut.casefold() == 'alt+f4'
                require(len(bindings) == (0 if os_owned else 1),
                        f'Wrong binding count: {language} {path}: {len(bindings)}')
                identity = bindings[0][0] if len(bindings) == 1 else None
                display = None
                if identity is not None:
                    binding = bindings[0][1]
                    spec = specs.get(identity)
                    require(binding.item == item, f'Wrong native wrapper: {path}')
                    require(binding.caption == caption, f'Stale binding caption: {path}')
                    require(manager.shortcut(identity) == shortcut, f'Wrong accelerator: {path}')
                    require(manager.available(identity) == active, f'Availability mismatch: {path}')
                    require(spec is not None, f'Missing command spec: {path}')
                    if spec is not None:
                        display = command_label(language, spec)
                        require(bool(display), f'Empty launcher label: {path}')
                        if language == 'uk':
                            require(has_uk(display), f'Untranslated launcher label: {path}: {display}')
                        require(matches_command(language, spec, shortcut, display),
                                f'Launcher cannot find own label: {path}')
                rows.append(dict(native_id=identifier, path=path, shortcut=shortcut,
                                 command_id=identity, launcher_label=display,
                                 available=bool(active), os_owned=os_owned,
                                 handler_execution='NOT_RUN'))
        for i in range(bar.GetMenuCount()):
            title = bar.GetMenuLabel(i)
            headers.append(title)
            if language == 'uk':
                require(has_uk(title), f'Untranslated top menu: {title}')
            walk(bar.GetMenu(i), [title], bar.IsEnabledTop(i))
        keys = [re.search(r'(?<!&)&([A-Za-z])', title) for title in headers]
        require(all(keys), f'Missing Alt mnemonic: {language} {headers}')
        actual = [match[1].casefold() for match in keys if match]
        require(len(actual) == len(set(actual)), f'Conflicting Alt mnemonics: {language} {headers}')
        require(set(by_native) <= observed, f'Detached registry binding: {language}')
        require(bool(rows), 'Empty live menu inventory')
        return dict(headers=headers, routes=rows)

    def identities(snap):
        return [(r['native_id'], r['command_id'], r['shortcut'], r['os_owned'])
                for r in snap['routes']]

    try:
        # Keep the actual product bindings and a non-default user shortcut.
        manager.apply_overrides({'library.new': 'Ctrl+Alt+9'})
        saved = manager.store.path.read_bytes()
        snapshots['en'] = snapshot('en')
        frame.set_interface_language('uk')
        manager.refresh()
        snapshots['uk'] = snapshot('uk')
        frame.set_interface_language('en')
        manager.refresh()
        snapshots['en_roundtrip'] = snapshot('en')
        require(identities(snapshots['en']) == identities(snapshots['uk']),
                'Language switch changed native identity, stable ID or shortcut')
        require(snapshots['en'] == snapshots['en_roundtrip'],
                'English inventory changed after UA/EN round trip')
        require(manager.store.path.read_bytes() == saved, 'Language switch changed saved keymap')
        require(manager.shortcut('library.new') == 'Ctrl+Alt+9', 'Saved custom shortcut lost')
    finally:
        destination = os.environ.get('RES13_MENU_INVENTORY')
        if destination:
            Path(destination).write_text(json.dumps({
                'scope': 'native wx menu/registry introspection only',
                'snapshots': snapshots, 'errors': errors,
                'physical_keyboard': 'NOT_RUN', 'uia_msaa': 'NOT_RUN',
                'nvda': 'NOT_RUN', 'dialog_handler_execution': 'NOT_RUN',
            }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        frame.Close()
        wx.YieldIfNeeded()
    assert not errors, '\n'.join(errors)
