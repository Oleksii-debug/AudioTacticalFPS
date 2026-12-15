"""Actual Windows wx control properties; independent UIA/MSAA/NVDA are NOT_RUN."""
from argparse import ArgumentParser
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from types import SimpleNamespace


def main():
    parser = ArgumentParser()
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    args = parser.parse_args()
    if platform.system() != 'Windows':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Windows required'}))
        return 77
    import wx
    from carr_library.ui.portable_sync import NativePortableSync, _sync_translator

    expected = {
        'en': ('Portable library snapshots', 'Refresh history', 'Cancel operation', 'Close',
               'Transfer code obtained separately (64 hexadecimal characters)'),
        'uk': ('Переносні знімки бібліотеки', 'Оновити історію', 'Скасувати операцію', 'Закрити',
               'Код перенесення, отриманий окремо (64 шістнадцяткові символи)'),
    }[args.language]
    app = wx.App(False)
    checks = []

    def require(condition, label):
        if not condition:
            raise AssertionError(label)
        checks.append(label)

    with TemporaryDirectory(prefix='res13-portable-') as directory:
        root = Path(directory) / 'Синтетичні {literal} & data'
        root.mkdir()
        frame = wx.Frame(None, title='Synthetic portable locale owner')
        frame.ui_language = args.language
        frame.library = SimpleNamespace(root=root, database=root / 'library.sqlite',
                                        assets_dir=root / 'originals')
        frame._closing = False
        frame.Show()
        native = None
        try:
            native = NativePortableSync(frame, service=object())
            native.show()
            wx.YieldIfNeeded()
            require(native.window.GetTitle() == expected[0], 'title')
            require(native.refresh_button.GetLabel() == native.refresh_button.GetName() == expected[1],
                    'refresh native label and name')
            require(native.cancel_button.GetLabel() == native.cancel_button.GetName() == expected[2],
                    'cancel native label and name')
            require(native.close_button.GetLabel() == native.close_button.GetName() == expected[3],
                    'close native label and name')
            require(native.token.GetName() == expected[4], 'transfer code native name')
            require(native.window.GetEscapeId() == native.close_button.GetId() == wx.ID_CLOSE,
                    'Escape identifier')
            require(not native.cancel_button.IsEnabled() and not native.restore_button.IsEnabled()
                    and native.verify_button.IsEnabled(), 'idle enabled state')
            for control in (native.browse, native.parent_button, native.encrypt, native.publish_button,
                            native.verify_button, native.restore_button):
                require(bool(control.GetName()) and control.GetName() == control.GetLabel(),
                        'explicit native control name: ' + control.GetName())
            require(all(control.GetName() for control in (native.folder, native.history,
                    native.label, native.destination, native.preview, native.status)), 'other native names')
            require(any(isinstance(child, wx.TextCtrl) and str(root) in child.GetValue()
                        for child in native.window.GetChildren()), 'literal local path preserved')
            frame.ui_language = 'en' if args.language == 'uk' else 'uk'
            require(_sync_translator(native.window)('Close') == expected[3], 'stable operation locale')
            native.close_window()
            native = None
            wx.YieldIfNeeded()
            native = NativePortableSync(frame, service=object())
            require(native.close_button.GetLabel() != expected[3], 'reopen adopts changed locale')
        finally:
            if native is not None:
                native.close_window()
            frame.Destroy()
            wx.YieldIfNeeded()
    print(json.dumps({'status': 'PASS', 'language': args.language, 'wx': wx.version(),
                      'checks': checks, 'count': len(checks), 'independent_uia': 'NOT_RUN',
                      'independent_msaa': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN',
                      'nvda_speech': 'NOT_RUN'}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
