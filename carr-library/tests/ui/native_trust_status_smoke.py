"""Real Windows wx controls; synthetic authority, no NVDA or release claim."""
from hashlib import sha256
import argparse
import base64
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--native', action='store_true', required=True)
    parser.add_argument('--source', type=Path)
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows required', 'nvda': 'NOT_RUN'}))
        return 77
    if args.source is not None:
        sys.path[:0] = [str(args.source), str(args.source / 'src')]
    import wx
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from carr_library.application import LibraryApp
    from carr_library.delivery_contract import IntegrationContext
    from carr_library.security._files import json_bytes
    from carr_library.security.anchors import Anchor
    from carr_library.security.controller import TrustController
    from carr_library.security.entitlements import CONTEXT, EntitlementStore, PublicKey, TrustPolicy
    from carr_library.ui.desktop_app import DesktopFrame
    import carr_library.ui.trust_status as ui
    import carr_library.ui.about_dialog as about
    from carr_library.component_notices import NoticeCatalog, NoticeDocument
    from carr_library.ui.trust_labels import trust_translator
    if args.source is None:
        assert not Path(ui.__file__).resolve().is_relative_to(Path(__file__).resolve().parents[2])
        assert not Path(about.__file__).resolve().is_relative_to(Path(__file__).resolve().parents[2])
    app = wx.App(False)
    checks = []
    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS: ' + name, flush=True)
    class SyntheticAnchor:
        def __init__(self):
            self.value = Anchor()
        def load(self):
            return self.value
        def compare_and_set(self, expected, replacement, *, guard=lambda: None):
            assert self.value == expected
            guard()
            self.value = replacement
    with TemporaryDirectory(prefix='carr-trusted-native-') as temporary:
        root = Path(temporary)
        frame = DesktopFrame(LibraryApp(root / 'library'))
        frame.Show()
        app.Yield()
        try:
            bar = frame.GetMenuBar()
            help_menu = next(bar.GetMenu(index) for index in range(bar.GetMenuCount())
                             if bar.GetMenuLabelText(index) == 'Help')
            item_id = help_menu.FindItem('License and signed updates')
            check('Actual desktop Help exposes the signed client status', item_id != wx.NOT_FOUND)
            check('Signed status uses the existing configurable keyboard registry',
                  'delivery.trust_status' in frame.keyboard_commands.bindings)
            previous_count = help_menu.GetMenuItemCount()
            ui.install_trust_actions(frame)
            check('Repeated module installation does not duplicate the Help command',
                  help_menu.GetMenuItemCount() == previous_count)
            calls = []
            original = ui.show_trust_status
            ui.show_trust_status = lambda host: calls.append(host)
            try:
                event = wx.CommandEvent(wx.EVT_MENU.typeId, item_id)
                frame.GetEventHandler().ProcessEvent(event)
            finally:
                ui.show_trust_status = original
            check('Native Help event reaches the status action', calls == [frame])
            about_id = help_menu.FindItem('About and component licenses')
            check('Actual desktop Help exposes About through the configurable keyboard registry',
                  about_id != wx.NOT_FOUND and 'help.component_notices' in frame.keyboard_commands.bindings)
            about.install_about_actions(frame)
            check('Repeated About installation does not duplicate its native command',
                  help_menu.GetMenuItemCount() == previous_count)
            calls.clear()
            original_about = about.show_about
            about.show_about = lambda host: calls.append(host)
            try:
                frame.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.EVT_MENU.typeId, about_id))
            finally:
                about.show_about = original_about
            check('Native Help event reaches the bundled-notices action', calls == [frame])
            default = ui.TrustStatusDialog(frame, TrustController())
            default.Show()
            app.Yield()
            check('Default status is a named native read-only multiline control',
                  isinstance(default.text, wx.TextCtrl)
                  and default.text.GetName() == 'License and update status'
                  and bool(default.text.GetWindowStyleFlag() & wx.TE_READONLY)
                  and bool(default.text.GetWindowStyleFlag() & wx.TE_MULTILINE))
            check('Private default shows perpetual operation and no fake authority actions',
                  'Private perpetual' in default.text.GetValue() and not default.buttons)
            default.Destroy()
            key = Ed25519PrivateKey.generate()
            terms = 'Synthetic owner terms. No production account, billing or publisher is represented.'
            terms_digest = sha256(terms.encode()).hexdigest()
            now = int(time.time())
            payload = json_bytes(dict(schema=1, product='synthetic', entitlement_id='native-fixture',
                subject='fixture', device='fixture-device', sequence=1, profile='perpetual',
                issued_at=now, not_before=now, expires_at=None, offline_until=None,
                refresh_interval=None, policy_version='fixture-policy', terms_sha256=terms_digest,
                features=['render'], revoked=False, request_nonce=None))
            raw = json_bytes(dict(version=1, kind='carr-entitlement',
                key_id=sha256(key.public_key().public_bytes_raw()).hexdigest(),
                payload=base64.b64encode(payload).decode(),
                signature=base64.b64encode(key.sign(CONTEXT + payload)).decode()))
            path = root / 'permission.json'
            path.write_bytes(raw)
            policy = TrustPolicy('synthetic', 'fixture', 'fixture-device',
                (PublicKey(key.public_key().public_bytes_raw()),), frozenset({'fixture-policy'}), frozenset({'render'}))
            store = EntitlementStore(root / 'client', policy, SyntheticAnchor())
            controller = TrustController(entitlement=store, terms={terms_digest: terms},
                context=IntegrationContext('synthetic', 'fixture-build', 'stable'))
            review = controller.preview_file(path)
            dialog = ui.GrantReviewDialog(frame, review)
            dialog.Show()
            app.Yield()
            check('Terms and profile are readable before accepting',
                  terms in dialog.text.GetValue() and 'Profile: perpetual' in dialog.text.GetValue())
            check('Import requires explicit native checkbox acceptance', not dialog.import_button.IsEnabled())
            dialog.accepted.SetValue(True)
            event = wx.CommandEvent(wx.EVT_CHECKBOX.typeId, dialog.accepted.GetId())
            event.SetEventObject(dialog.accepted)
            dialog.accepted.GetEventHandler().ProcessEvent(event)
            check('Native acceptance event enables import', dialog.import_button.IsEnabled())
            controller.import_review(review, accepted=dialog.accepted.GetValue())
            check('Reviewed signed grant is durably verified', store.current().sequence == 1)
            dialog.Destroy()
            frame.ui_language = 'uk'
            localized = ui.TrustStatusDialog(frame, TrustController())
            localized.Show()
            app.Yield()
            check('Ukrainian native status has translated title and accessible names',
                  localized.GetTitle() == 'Ліцензія й підписані оновлення'
                  and localized.GetName() == localized.GetTitle()
                  and localized.text.GetName() == 'Стан ліцензії та оновлень'
                  and 'Приватне безстрокове встановлення.' in localized.text.GetValue())
            localized.Destroy()
            translated_review = controller.preview_file(path, translate=trust_translator(frame))
            localized = ui.GrantReviewDialog(frame, translated_review)
            localized.Show()
            app.Yield()
            check('Ukrainian permission presentation preserves exact signed values and owner terms',
                  localized.GetTitle() == 'Перегляд підписаного дозволу'
                  and 'Профіль: perpetual' in localized.text.GetValue()
                  and terms in localized.text.GetValue()
                  and translated_review.raw == review.raw and translated_review.digest == review.digest)
            check('Ukrainian permission still requires explicit native acceptance',
                  not localized.import_button.IsEnabled()
                  and localized.accepted.GetName() == 'Погодитися з переглянутим дозволом та умовами'
                  and localized.import_button.GetName() == 'Імпортувати цей підписаний дозвіл')
            localized.Destroy()
            original_notice = 'Synthetic notice only. Україна\nClose {version} & original text'
            catalog = NoticeCatalog('fixture-version', 'a' * 40, (
                NoticeDocument('notices/first.txt', 'First synthetic notice', 'b' * 64),
                NoticeDocument('notices/друга.txt', original_notice, 'c' * 64)))
            for language, title, list_name, text_name, close_name in (
                    ('en', 'About and component licenses', 'Bundled component notices and inventory',
                     'Selected component notice', 'Close'),
                    ('uk', 'Про програму та ліцензії компонентів', 'Повідомлення та перелік компонентів комплекту',
                     'Вибране повідомлення компонента', 'Закрити')):
                frame.ui_language = language
                notice_dialog = about.AboutDialog(frame, catalog)
                notice_dialog.Show()
                app.Yield()
                try:
                    check(f'{language}: About exposes named native document and read-only text controls',
                          notice_dialog.GetTitle() == notice_dialog.GetName() == title
                          and isinstance(notice_dialog.documents, wx.ListBox)
                          and notice_dialog.documents.GetName() == list_name
                          and notice_dialog.text.GetName() == text_name
                          and bool(notice_dialog.text.GetWindowStyleFlag() & wx.TE_READONLY)
                          and bool(notice_dialog.text.GetWindowStyleFlag() & wx.TE_MULTILINE)
                          and notice_dialog.FindWindow(wx.ID_CANCEL).GetName() == close_name)
                    check(f'{language}: About initially reads the first original notice',
                          notice_dialog.documents.GetSelection() == 0
                          and notice_dialog.text.GetValue() == catalog.documents[0].text)
                    notice_dialog.documents.SetSelection(1)
                    event = wx.CommandEvent(wx.EVT_LISTBOX.typeId, notice_dialog.documents.GetId())
                    event.SetEventObject(notice_dialog.documents)
                    event.SetInt(1)
                    notice_dialog.documents.GetEventHandler().ProcessEvent(event)
                    check(f'{language}: Native notice selection preserves original Unicode and literal placeholders',
                          notice_dialog.text.GetValue() == original_notice
                          and notice_dialog.documents.GetString(1) == catalog.documents[1].path)
                finally:
                    notice_dialog.Destroy()
        finally:
            frame.Close()
            app.Yield()
    print(json.dumps({'status': 'PASS', 'checks': checks, 'nvda': 'NOT_RUN',
                      'production_authority': 'NOT_CONFIGURED', 'production_installer_upgrade': 'NOT_RUN',
                      'ui_module': str(Path(ui.__file__).resolve()),
                      'about_module': str(Path(about.__file__).resolve())}), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
