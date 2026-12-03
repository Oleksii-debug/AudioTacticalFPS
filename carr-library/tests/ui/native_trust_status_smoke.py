"""Real Windows wx controls; synthetic authority, no NVDA or release claim."""
from hashlib import sha1, sha256
import argparse
import base64
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time


def _provider_namespace():
    """Load only the unchanged reviewed native provider probe."""
    import runpy

    path = Path(__file__).resolve().parents[2] / 'tests/ui/probe_catalog_quality_providers.py'
    raw = path.read_bytes()
    expected = 'b99373dfc40558a732aae67e9600eb3f9e678f27'
    actual = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    if actual != expected:
        raise RuntimeError('The native trust provider helper differs from its reviewed Git bytes.')
    provider = runpy.run_path(str(path))
    if path.read_bytes() != raw:
        raise RuntimeError('The native trust provider helper changed while it was loaded.')
    return provider, {'git_blob': actual, 'sha256': sha256(raw).hexdigest(), 'path': str(path)}


def _native_readonly_dialog(wx, app, frame, *, language, scenario, title, caption,
                            expected_value, show, provider, observations, check):
    """Observe one real modal through native Tab, then cancel it with Escape."""
    state = {'active': True, 'observer': None, 'dialog': None, 'close_requested': False}
    errors, timers = [], []
    deadline = time.monotonic() + 15
    prefix = 'trust.' + language + '.' + scenario + '.'

    def owned_modals():
        return [window for window in wx.GetTopLevelWindows()
                if isinstance(window, wx.Dialog) and window.GetParent() is frame
                and window.GetTitle() == title]

    def close_observer():
        observer = state['observer']
        if observer is not None:
            try:
                observer.close()
            except BaseException as error:
                observer.record['cleanup_error'] = {'type': type(error).__name__, 'message': str(error)}
                raise

    def abort(error):
        errors.append(error)
        try:
            close_observer()
        except BaseException as cleanup_error:
            errors.append(cleanup_error)
        for dialog in owned_modals():
            if dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)

    def grant_unchanged(dialog):
        if scenario == 'grant-review':
            check(prefix + 'permission_stays_unaccepted',
                  not dialog.accepted.GetValue() and not dialog.import_button.IsEnabled())

    def poll():
        if not state['active']:
            return
        try:
            if time.monotonic() >= deadline:
                raise TimeoutError('Native trust accessibility did not settle before its deadline.')
            matches = owned_modals()
            if len(matches) != 1 or not matches[0].IsModal():
                raise AssertionError('The production trust modal was not uniquely opened.')
            dialog = state['dialog'] = matches[0]
            if state['observer'] is None:
                children = list(dialog.GetChildren())
                found = [window for window in children
                         if isinstance(window, wx.TextCtrl) and window.GetName() == caption]
                check(prefix + 'readonly_multiline_control', len(found) == 1
                      and not found[0].IsEditable()
                      and bool(found[0].GetWindowStyleFlag() & wx.TE_READONLY)
                      and bool(found[0].GetWindowStyleFlag() & wx.TE_MULTILINE))
                control = state['control'] = found[0]
                position = children.index(control)
                check(prefix + 'preceding_native_caption', position > 0
                      and isinstance(children[position - 1], wx.StaticText)
                      and children[position - 1].GetLabelText() == caption)
                check(prefix + 'exact_review_text_before_tab', control.GetValue() == expected_value)
                grant_unchanged(dialog)
                state['observer'] = provider['NativeControlObservation'](
                    wx, dialog, (('details', control, caption),), observations, timeout=8)
                state['observer'].record.update(scenario=scenario, ui_language=language,
                    value_sha256_before=sha256(expected_value.encode('utf-8')).hexdigest(),
                    dismissal='CANCEL_NOT_REQUESTED')
            if not state['observer'].advance():
                timers.append(wx.CallLater(20, poll))
                return
            control = state['control']
            after = control.GetValue()
            state['observer'].record['value_sha256_after'] = sha256(after.encode('utf-8')).hexdigest()
            check(prefix + 'native_tab_and_providers_preserve_readonly_text',
                  after == expected_value and not control.IsEditable())
            grant_unchanged(dialog)
            simulator = wx.UIActionSimulator()
            state['close_requested'] = True
            state['observer'].record['dismissal'] = 'NATIVE_ESCAPE_REQUESTED'
            try:
                if not simulator.KeyDown(wx.WXK_ESCAPE):
                    raise RuntimeError('Windows refused the trust-dialog cancel key.')
            finally:
                if not simulator.KeyUp(wx.WXK_ESCAPE):
                    raise RuntimeError('Windows refused to release the trust-dialog cancel key.')
        except BaseException as error:
            abort(error)

    watchdog = wx.CallLater(15000, lambda: abort(
        TimeoutError('The native trust modal exceeded its deadline.')))
    timers.append(wx.CallLater(20, poll))
    try:
        show()
    except BaseException as error:
        abort(error)
    finally:
        state['active'] = False
        watchdog.Stop()
        for timer in timers:
            timer.Stop()
        try:
            close_observer()
        except BaseException as cleanup_error:
            errors.append(cleanup_error)
        finally:
            app.Yield()
        if errors and state['observer'] is not None:
            print('NATIVE_TRUST_PROVIDER: ' + json.dumps(
                state['observer'].record, ensure_ascii=True, sort_keys=True), flush=True)
    if errors:
        raise errors[0]
    try:
        check(prefix + 'native_escape_cancelled_owned_modal',
              state['close_requested'] and not owned_modals())
        state['observer'].record['dismissal'] = 'NATIVE_ESCAPE_CANCELLED'
    finally:
        if state['observer'] is not None:
            print('NATIVE_TRUST_PROVIDER: ' + json.dumps(
                state['observer'].record, ensure_ascii=True, sort_keys=True), flush=True)


def _native_trust_observations(wx, app, frame, ui, controller, path, store, check):
    """Keep added grant/update reviews cancel-only; the original fixture is separate."""
    from carr_library.security.controller import TrustController, release_text
    from carr_library.security.updates import Release
    from carr_library.ui.studio_dialog_language import dialog_translator

    provider, helper = _provider_namespace()
    observations, requested_jobs = [], []
    original_run_job = frame.run_job

    def forbidden_job(*args, **kwargs):
        requested_jobs.append(str(args[0]) if args else 'unnamed')
        raise AssertionError('The cancel-only trust observation attempted an application job.')

    def authority_files():
        return {item.relative_to(store.root).as_posix(): sha256(item.read_bytes()).hexdigest()
                for item in sorted(store.root.rglob('*')) if item.is_file()}

    signed_before = path.read_bytes()
    authority_before, anchor_before = authority_files(), store.anchor.load()
    release = Release(product='synthetic', channel='stable', version='0.0.0-fixture', build=2,
        source_commit='a' * 40, data_schema=1, target='synthetic-package.zip', length=1,
        sha256='b' * 64, notes='Synthetic release {literal} & notes.\nNo payload or update authority is configured.')
    frame.run_job = forbidden_job
    primary = None
    try:
        for language in ('en', 'uk'):
            frame.set_interface_language(language)
            app.Yield()
            check('trust.' + language + '.actual_interface_language', frame.ui_language == language)
            tr = dialog_translator(frame, ui._UK)
            private = TrustController()
            status_text = private.status_text(translate=tr)
            review = controller.preview_file(path, translate=tr)
            update_text = release_text(release, translate=tr)
            expected = ({
                'status': ('Ліцензія й підписані оновлення', 'Стан ліцензії й оновлень'),
                'grant': ('Перегляд підписаного дозволу', 'Підписаний дозвіл та умови власника'),
                'update': ('Перегляд підписаного оновлення', 'Відомості про перевірене оновлення'),
            } if language == 'uk' else {
                'status': ('License and signed updates', 'License and update status'),
                'grant': ('Review signed permission', 'Signed permission and owner terms'),
                'update': ('Review signed update', 'Verified update details'),
            })

            def show_status():
                with ui.TrustStatusDialog(frame, private) as dialog:
                    dialog.ShowModal()

            for scenario, key, value, show in (
                ('trust-status', 'status', status_text, show_status),
                ('grant-review', 'grant', review.description,
                 lambda: ui.show_permission_review(frame, controller, review)),
                ('update-review', 'update', update_text,
                 lambda: ui.show_update_review(frame, controller, path.parent / 'no-update-repository', release)),
            ):
                title, caption = expected[key]
                _native_readonly_dialog(wx, app, frame, language=language, scenario=scenario,
                    title=title, caption=caption, expected_value=value, show=show,
                    provider=provider, observations=observations, check=check)
        check('trust.cancel_only_observations_schedule_no_import_or_download', not requested_jobs)
        check('trust.synthetic_authority_and_signed_input_unchanged',
              authority_files() == authority_before and store.anchor.load() == anchor_before
              and path.read_bytes() == signed_before)
        check('trust.native_provider_inventory_complete',
              [(row.get('scenario'), row.get('ui_language')) for row in observations]
              == [(scenario, language) for language in ('en', 'uk')
                  for scenario in ('trust-status', 'grant-review', 'update-review')]
              and all(row.get('status') == 'PASS' and row.get('native_keyboard') == 'PASS'
                      and row.get('native_provider_names') == 'PASS'
                      and row.get('dismissal') == 'NATIVE_ESCAPE_CANCELLED'
                      and row.get('value_sha256_before') == row.get('value_sha256_after')
                      for row in observations))
        return observations, helper
    except BaseException as error:
        primary = error
        raise
    finally:
        frame.run_job = original_run_job
        try:
            if frame:
                frame.set_interface_language('en')
        except BaseException as cleanup_error:
            if primary is None:
                raise
            primary.add_note('Restoring the trust probe language also failed: ' + str(cleanup_error))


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
    if args.source is None:
        assert not Path(ui.__file__).resolve().is_relative_to(Path(__file__).resolve().parents[2])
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
        frame.set_interface_language('en')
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
            observations, provider_helper = _native_trust_observations(
                wx, app, frame, ui, controller, path, store, check)
        finally:
            frame.Close()
            app.Yield()
    print(json.dumps({'status': 'PASS', 'checks': checks, 'nvda': 'NOT_RUN',
                      'production_authority': 'NOT_CONFIGURED', 'production_installer_upgrade': 'NOT_RUN',
                      'ui_module': str(Path(ui.__file__).resolve()),
                      'provider_observations': observations, 'provider_helper': provider_helper,
                      'native_languages': ['en', 'uk'], 'added_reviews': 'CANCEL_ONLY'}), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
