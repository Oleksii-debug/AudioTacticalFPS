"""Draft installed Hy-MT3 workstation qualification for the canonical product.

The fixed public c886 receiver admits the real installed application and the
shipped b12774/Q8 setup closure. Its 45-POST backend proof is a prerequisite,
not relabelled as execution of this GUI probe. The public native observers read
actual HWNDs; all decisions below use native keyboard input. No provider result,
task approval, profile admission, model policy or production worker is replaced.

This draft has no workflow trigger. Run only after the exact final source,
prepared runtime and external OS policy have been independently reviewed.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import traceback
import types

FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
# An unconfirmed child is stopped by the external retained JobProcess owner.
# Keep its read/observer objects alive until that process boundary settles.
_PENDING_LIFETIMES = []
SUPPORT = {
    'identity': ('res09_installed_hymt3_service.py', 'dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f'),
    'trace': ('res09_installed_hymt3_observer.py', '1d6409ff6de0621b2fa1727af01b5e40bf908102'),
    # Diagnostic readers only. None of this module's product/admission runners is called.
    'native': ('windows_local_companion_gui_smoke.py', '8e5743a771cb936707f1607e1ece33e0840c71e0'),
}
PRODUCT_SUPPORT = {
    'ordinary': ('scripts/res09_local_runtime_probe.py', 'c6c5faec1c7f6764eb4936ea4bdb346f8aedf9a1'),
    'provider_client': ('tests/ui/probe_catalog_quality_providers.py', 'c8e9390cb991e038442c7d3cd756effdd05c6b1f'),
    'provider_check': ('tests/ui/native_federated_provider_smoke.py', 'b2385fa2cdb567c10b3847959a8f530df695dbb4'),
    'process_owner': ('scripts/windows_standard_installer_smoke.py', 'f7ad5d260eb4c30809cbcb536094c13cc7b4c023'),
}
PRODUCT_PINS = {
    'packaging/setup_local_translation.py': '279adfef1273ae235ee08fec734e109b2f327541',
    'packaging/SetupLocalTranslator.cmd': '8f058527087fc73a0662f7a4d9f8489378ff59be',
    'packaging/StartLocalTranslator.cmd': '9fd67a9a70353f7e6bbc47697fc52bc54d85a4d3',
    'packaging/hymt3-setup/resonance_hymt3_bridge.py': '4e96c1818275c7ad42d127f2b9cc6b63f106b9cc',
    'packaging/hymt3-setup/resonance_hymt3_protocol.py': '8e887a131e31d5dbad5132fcbb347581dff99cf2',
    'packaging/hymt3-setup/source-lock.json': '66ab06fcd18ba7bf1c7f7a0e28a9b86744b55a04',
    'packaging/hymt3-setup/NOTICES.txt': 'ff56100d2ad7a8ae1b41ef77d8944be98e792811',
    'src/carr_library/installed_setup.py': 'b47167f2a0e2885e47852a4c5a91d52645a41c1d',
    'src/carr_library/providers.py': '61e4569c3f7dd51cedafe1efd1fb0cca9a5cf6ee',
    'src/carr_library/assistant/translation.py': '085f18f7da5ec2a5098e75e9f4f3233e9a25aef5',
    'src/carr_library/assistant/translation_state.py': '00d323fe37c248b492fa7f49d3276a4960e0c2d3',
    'src/carr_library/ui/desktop_app.py': '2eab0df1f1af5e43e761c3e71ad8c74ea318deee',
    'src/carr_library/ui/translation_dialog.py': '1f9b1d8c4fece97e187d4f2058e45f5909c458fd',
    'src/carr_library/ui/translation_labels.py': '3266b67758e0f9d44588fc7def1bdd06d9e1546f',
    'src/carr_library/ui/api_connections.py': 'b08414c2e76f1103a94df1aea584e28f2c367416',
    'src/carr_library/ui/api_connection_labels.py': '6cc85430618b9f677ef9cb48d7bcd26a4ff20179',
}
PRIOR_PATH = 'docs/acceptance/hymt3-installed-c886-positive-20261203/acceptance.json'
PRIOR_BLOB = '1a269355d12d3c6bfe8163c06504925a6c085089'
FIXTURES = {
    'en': ('en', 'uk', 'The library opens at nine. Please return the book tomorrow.'),
    'uk': ('uk', 'en', 'Бібліотека відчиняється о дев’ятій. Будь ласка, поверніть книжку завтра.'),
}
FILES = frozenset(('original.txt', 'translated.txt', 'bilingual.txt',
                   'translation.narration.json', 'structured-translation.json',
                   'structured-bilingual.html'))
DISCOVERY = ('Contact this selected local translator at {endpoint} for its declared language pairs? '
             'No selected text or credential is sent. This request does not attest its runtime or translation quality.')
TASK = ('Account: {account}\nEndpoint: {endpoint}\nModel: {model}\n'
        'Glossary: {glossary}\nCharacters: {characters}\nLanguage pair: {source} → {target}\n'
        'Approved total reservation: USD {amount}\n')
TASK_SCOPE = ('Send this selected text to the displayed local endpoint? Zero remote reservation. '
              'The local API does not attest runtime identity, offline egress or language quality. ')
NO_RETRY = 'No automatic retry or fallback will be made.'
SELECTED = 'Selected te&xt; originals remain unchanged'
RESULT = 'Accepted translation derivative; not a source quotation'
STATUS = 'Preview, language inventory and charge status'
CONTROL_ROLES = {'choice': (50003, 46), 'text': (50004, 42), 'list': (50008, 33), 'button': (50000, 43)}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def write_new(path, value):
    raw = encoded(value)
    require(len(raw) <= 4 * 1024**2, 'The fixed workstation receipt exceeds its bound.')
    with path.open('xb') as stream:
        stream.write(raw)


def keep_primary(primary, error, label):
    if primary is None:
        return error
    if error is not primary:
        primary.add_note(label + ': ' + repr(error)[:2048])
    return primary


def hold_bytes(stack, path, maximum):
    from carr_library.audio.jobs import verified_reader
    from carr_library.installation_lease import plain
    info = plain(path)
    require(0 < info.st_size <= maximum, 'A held input exceeds its fixed bound.')
    stream = stack.enter_context(verified_reader(path))
    raw = stream.read(info.st_size + 1)
    require(len(raw) == info.st_size, 'A held input changed while read: ' + path.name)
    return path, stream, raw


def hold_raw(stack, path, expected):
    row = hold_bytes(stack, path, 256 * 1024)
    require(blob(row[2]) == expected, 'A fixed public support file changed: ' + path.name)
    return row


def load_held(stack, path, expected, name):
    row = hold_raw(stack, path, expected)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(row[2], str(path), 'exec'), module.__dict__)
    return module, row


def recheck_held(row):
    path, stream, raw = row
    # Metadata alone and a primed BufferedReader are insufficient on Windows.
    stream.seek(0, os.SEEK_END)
    try:
        os.lseek(stream.fileno(), 0, os.SEEK_SET)
        parts, count = [], 0
        while count <= len(raw):
            part = os.read(stream.fileno(), min(65536, len(raw) + 1 - count))
            if not part:
                break
            parts.append(part)
            count += len(part)
        require(b''.join(parts) == raw, 'Held public bytes changed: ' + path.name)
    except BaseException as error:
        try:
            stream.seek(0)
        except BaseException as cleanup:
            keep_primary(error, cleanup, 'Held reader reset')
        raise
    else:
        stream.seek(0)


def prior_backend(raw):
    require(blob(raw) == PRIOR_BLOB, 'The independently retained prior backend proof changed.')
    value = json.loads(raw)
    require(value['schema'] == 'resonance.installed-hymt3-long-flow-acceptance/1'
            and value['status'] == 'PASS' and value['run'] == 47211456501
            and value['job'] == 144629650850 and value['application_posts'] == 45
            and [r['direction'] for r in value['directions']] == ['en-uk', 'uk-en']
            and value['linguistic_scope']['review_required'] is True
            and value['linguistic_scope']['known_language_errors_retained'] is True,
            'The prior proof is outside its actual installed and reviewed-draft scope.')
    return {'run': value['run'], 'job': value['job'], 'git_blob': PRIOR_BLOB,
            'sha256': sha256(raw).hexdigest(), 'scope': 'PRIOR_BACKEND_ONLY_NOT_THIS_GUI_EXECUTION'}


def checked_profile(profiles, endpoint):
    require(len(profiles) == 1, 'The actual profile dialog must create exactly one profile.')
    profile = profiles[0]
    require(profile.provider == 'libretranslate-local' and profile.local is True
            and profile.endpoint == endpoint and profile.model == FAMILY
            and tuple(profile.capabilities) == ('translation',)
            and profile.credential_ref is None, 'The native preset widened or changed local translation authority.')
    return profile


def assert_prompt(body, expected):
    require(body.get('status') == 'OBSERVED' and body.get('window_thread') is False
            and type(body.get('text')) is str, 'The actual owned approval text was not observed.')
    actual = body['text'].replace('\r\n', '\n')
    require(all(fragment.replace('\r\n', '\n') in actual for fragment in expected),
            'The native approval omits the exact selected local scope.')


def check_completed(job, profile, source, first, last, displayed, response, operations):
    from carr_library.assistant.translation_state import validate_translation_job
    validate_translation_job(job)
    translated = ''.join(r['text'] for r in job['receipts'])
    require(job['schema'] == 'carr-translation-job/6' and job['status'] == 'complete'
            and job['source_text'] == source and job['source_sha256'] == sha256(source.encode()).hexdigest()
            and (job['source_language'], job['target_language']) == (first, last)
            and job['profile'] == json.loads(json.dumps(asdict(profile)))
            and job['approval']['profile_fingerprint'] == profile.fingerprint
            and job['approval']['allow_loopback'] is True and job['approval']['budget_micros'] == 0
            and len(job['receipts']) == 1 and job['pending'] is None
            and displayed.replace('\r\n', '\n') == translated and translated,
            'The displayed derivative is not the exact accepted current-source job.')
    require(response[1] == sha256(translated.encode()).hexdigest() and len(operations) == 1
            and operations[0]['state'] == 'complete'
            and operations[0]['job'] == job['id']
            and operations[0]['output_sha256'] == job['receipts'][0]['response_sha256'] == response[0],
            'Actual loopback bytes, receipt and ledger do not agree.')
    return translated


def check_export(folder, job, ordinary):
    from carr_library.installation_lease import plain
    from carr_library.audio.jobs import checked_directory, verified_reader
    from carr_library.assistant.translation_state import job_parts, job_splitter
    from carr_library.assistant.translation_structure import section_parts
    checked_directory(folder)
    require({p.name for p in folder.iterdir()} == FILES | {'translation-provenance.json'},
            'The native export has missing or extra output files.')
    contents = {}
    for name in sorted(FILES | {'translation-provenance.json'}):
        path = folder / name
        info = plain(path)
        require(0 < info.st_size <= 1024 * 1024, 'A tiny fixture export exceeded its fixed allowance.')
        with verified_reader(path) as stream:
            raw = stream.read(info.st_size + 1)
        require(len(raw) == info.st_size, 'An export changed while observed.')
        contents[name] = raw
    proof = json.loads(contents['translation-provenance.json'])
    translated = ''.join(row['text'] for row in job['receipts'])
    require(proof['schema'] == 'carr-translation-export/4' and proof['job_id'] == job['id']
            and proof['quotation_authority'] is False and proof['source_is_immutable'] is True
            and proof['local_runtime_identity'] == 'not attested by the local API'
            and proof['model'] == FAMILY and proof['source_sha256'] == job['source_sha256']
            and set(proof['files']) == FILES
            and contents['original.txt'] == job['source_text'].encode()
            and contents['translated.txt'] == translated.encode()
            and all(sha256(contents[n]).hexdigest() == proof['files'][n] for n in FILES),
            'The native export changed original/derivative authority or exact saved bytes.')
    ordinary.verify_structured_document(json.loads(contents['structured-translation.json']),
                                        job['structure'], translated.encode())
    ordinary.verify_export_details(folder, job, job_parts(job)[0],
                                   lambda section: section_parts(section, splitter=job_splitter(job)))
    return {'folder': str(folder), 'files': proof['files'], 'provenance_sha256': sha256(contents['translation-provenance.json']).hexdigest()}


class Workstation:
    """One real desktop, actual modal calls and bounded OS-key driver."""
    def __init__(self, wx, app, frame, modules, output, locale, endpoint, trace, report):
        self.wx, self.app, self.frame, self.modules = wx, app, frame, modules
        self.native = modules['native'].NativeWindows()
        self.simulator = wx.UIActionSimulator()
        self.output, self.locale, self.endpoint, self.trace, self.report = output, locale, endpoint, trace, report
        self.deadline = time.monotonic() + 900
        self.waiting = self.generator = self.timer = None
        self.primary = None
        self.finished = False
        self.modal_calls, self.threads = [], []
        self.stage = 'initial'
        self.translation = None
        self.translation_returned = None
        self.cancel_issued = False
        self.cleanup_deadline = None
        self.cleanup_keys = set()
        self.profile = self.service = self.transport = None
        self.report.update(keyboard=[], providers=[], approvals=[], checks=[], status='FAIL')

    def t(self, text, **values):
        from carr_library.ui.translation_labels import UK
        return (UK.get(text, text) if self.locale == 'uk' else text).format(**values)

    def api_t(self, text):
        from carr_library.ui.api_connection_labels import UK
        return UK.get(text, text) if self.locale == 'uk' else text

    def caption(self, text):
        from carr_library.ui.studio_dialog_language import accessible_caption
        return accessible_caption(text)

    def wait(self, predicate, label, seconds=15):
        yield predicate, label, min(self.deadline, time.monotonic() + seconds)

    def key(self, window, key, modifiers=()):
        native, wx = self.native, self.wx
        native.require_foreground(window)
        down, primary = [], None
        user = native.user
        user.GetAsyncKeyState.argtypes, user.GetAsyncKeyState.restype = [native.c.c_int], native.c.c_short
        require(not any(user.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)),
                'A held external modifier prevents native probe input.')
        try:
            for value in (*modifiers, key):
                native.require_foreground(window)
                down.append(value)
                require(self.simulator.KeyDown(value), 'Windows refused an introduced key-down.')
        except BaseException as error:
            primary = error
        finally:
            for value in reversed(down):
                try:
                    require(self.simulator.KeyUp(value), 'Windows refused an owned key release.')
                except BaseException as error:
                    if primary is None:
                        primary = error
                    else:
                        primary.add_note('Owned key release: ' + repr(error)[:1024])
        if primary is not None:
            raise primary
        self.report['keyboard'].append({'window': int(window), 'pid': os.getpid(),
                                         'key': key, 'modifiers': list(modifiers)})
        require(len(self.report['keyboard']) <= 512, 'Native input exceeded its fixed action allowance.')

    def children(self, parent):
        result, stack = [], list(parent.GetChildren())
        while stack:
            item = stack.pop()
            result.append(item)
            require(len(result) <= 256, 'The owned wx subtree exceeds its bound.')
            stack.extend(item.GetChildren())
        return result

    def control(self, parent, label, kind):
        name = self.caption(label)
        rows = [c for c in self.children(parent) if isinstance(c, kind) and c.GetName() == name]
        require(len(rows) == 1, 'Missing or ambiguous real named control: ' + name)
        return rows[0]

    def tab_to(self, parent, target):
        window = int(parent.GetHandle())
        require(target.IsShownOnScreen() and target.IsEnabled(), 'The intended native control is not ready.')
        for _ in range(64):
            if self.wx.Window.FindFocus() is target and self.native.focus() == target.GetHandle():
                return
            self.key(window, self.wx.WXK_TAB)
            yield from self.wait(lambda: True, 'one native Tab event turn')
        raise AssertionError('Real Tab did not reach the exact enabled control.')

    def activate(self, parent, label):
        button = self.control(parent, label, self.wx.Button)
        yield from self.tab_to(parent, button)
        self.key(parent.GetHandle(), self.wx.WXK_SPACE)
        yield from self.wait(lambda: True, 'native action dispatched: ' + label)

    def modal(self, parent, title):
        rows = [w for w in self.wx.GetTopLevelWindows()
                if isinstance(w, self.wx.Dialog) and w.GetParent() is parent
                and w.GetTitle() == title and w.IsShown() and w.IsModal()]
        require(len(rows) <= 1, 'An owned modal title is ambiguous.')
        return rows[0] if rows else None

    def launch_modal(self, callback):
        state = {'returned': False, 'error': None}
        self.modal_calls.append(state)
        def open_real():
            if self.primary is not None:
                state['returned'] = True
                return
            try:
                callback()
            except BaseException as error:
                state['error'] = error
                self.fail(error)
            finally:
                state['returned'] = True
        self.wx.CallAfter(open_real)
        return state

    def observe(self, parent, targets, label):
        """Reuse the current public UIA/MSAA client in the original owned Job."""
        native, owner = self.native, self.modules['process_owner']
        root = int(parent.GetHandle())
        native.require_foreground(root)
        wanted = []
        for key, control, kind, name, value, readonly in targets:
            hwnd = int(control.GetHandle())
            require(native.process_id(hwnd) == os.getpid()
                    and native.user.GetAncestor(hwnd, 2) == root, 'A provider target escaped the owned dialog.')
            row = dict(control=key, hwnd=hwnd, expected_name=self.caption(name),
                       expected_uia_role=CONTROL_ROLES[kind][0], expected_msaa_role=CONTROL_ROLES[kind][1],
                       expected_focus=native.focus() == hwnd)
            if value is not None:
                row.update(value_pattern='multiline' if control.GetWindowStyleFlag() & self.wx.TE_MULTILINE else 'value',
                           expected_value=value, expected_readonly=readonly)
            wanted.append(row)
        number = len(self.report['providers'])
        require(number < 24, 'Provider observations exceeded the fixed workstation flow.')
        log = self.output / ('providers-%02d.json' % number)
        errors, done = [], threading.Event()
        client = self.modules['provider_client']
        def run():
            try:
                owner.owned_process([sys.executable, '-I', '-B', '-X', 'utf8', client.__file__,
                                     '--client', json.dumps(wanted, ensure_ascii=True)],
                                    cwd=self.output, log=log, timeout=15)
            except BaseException as error:
                errors.append(error)
            finally:
                done.set()
        thread = threading.Thread(target=run, name='owned-hymt-provider-read')
        self.threads.append(thread)
        thread.start()
        yield from self.wait(lambda: done.is_set() and not thread.is_alive(), 'independent UIA/MSAA read', 20)
        if errors:
            raise errors[0]
        raw = self.modules['identity'].read(log, 1024 * 1024)
        value = json.loads(raw)
        require(type(value.get('client_pid')) is int and value['client_pid'] != os.getpid()
                and not value.get('initialization_errors'), 'An independent provider client did not complete.')
        native.require_foreground(root)
        for row in wanted:
            require(native.process_id(row['hwnd']) == os.getpid()
                    and native.user.GetAncestor(row['hwnd'], 2) == root,
                    'A provider target changed while observed.')
        self.modules['provider_check'].validate_rows(wanted, value['rows'])
        self.report['providers'].append({'label': label, 'file': log.name, 'bytes': len(raw),
                                         'sha256': sha256(raw).hexdigest(), 'client_pid': value['client_pid']})

    def native_tab_to(self, root, target):
        for _ in range(64):
            self.native.require_foreground(root)
            if self.native.focus() == target:
                return
            self.key(root, self.wx.WXK_TAB)
            yield from self.wait(lambda: True, 'one native common-dialog Tab')
        raise AssertionError('Native Tab did not reach the admitted common-dialog control.')

    def clipboard(self, text):
        wx = self.wx
        require(type(text) is str and len(text) <= 8192, 'Only a bounded public fixture or owned path may be pasted.')
        require(wx.TheClipboard.Open(), 'Cannot open the isolated native clipboard.')
        try:
            if not getattr(self, 'clipboard_used', False):
                self.native.user.CountClipboardFormats.restype = self.native.c.c_int
                require(self.native.user.CountClipboardFormats() == 0,
                        'This disposable probe requires an initially empty clipboard.')
            else:
                previous = wx.TextDataObject()
                require(wx.TheClipboard.GetData(previous) and previous.GetText() == self.clipboard_text,
                        'Another clipboard owner intervened; do not overwrite it.')
            require(wx.TheClipboard.SetData(wx.TextDataObject(text)), 'Native clipboard refused the exact public input.')
            self.clipboard_used, self.clipboard_text = True, text
        finally:
            wx.TheClipboard.Close()

    def restore_clipboard(self):
        if not getattr(self, 'clipboard_used', False):
            return
        wx = self.wx
        require(wx.TheClipboard.Open(), 'Cannot restore the original empty clipboard.')
        try:
            value = wx.TextDataObject()
            require(wx.TheClipboard.GetData(value) and value.GetText() == self.clipboard_text,
                    'The clipboard changed; a foreign value will not be cleared.')
            wx.TheClipboard.Clear()
            require(self.native.user.CountClipboardFormats() == 0, 'The original empty clipboard was not restored.')
        finally:
            wx.TheClipboard.Close()
        self.clipboard_used = False

    def set_text(self, parent, target, text):
        yield from self.tab_to(parent, target)
        self.clipboard(text)
        self.key(parent.GetHandle(), ord('A'), (self.wx.WXK_CONTROL,))
        yield from self.wait(lambda: True, 'native select-all turn')
        self.key(parent.GetHandle(), ord('V'), (self.wx.WXK_CONTROL,))
        yield from self.wait(lambda: target.GetValue().replace('\r\n', '\n') == text, 'exact native pasted text')

    def choose(self, parent, target, wanted):
        items = tuple(target.GetStrings())
        require(items.count(wanted) == 1, 'The requested real native option is missing or ambiguous.')
        yield from self.tab_to(parent, target)
        self.key(parent.GetHandle(), self.wx.WXK_HOME)
        yield from self.wait(lambda: target.GetSelection() == 0, 'native first option')
        for index in range(items.index(wanted)):
            self.key(parent.GetHandle(), self.wx.WXK_DOWN)
            yield from self.wait(lambda i=index: target.GetSelection() == i + 1, 'native next option')
        require(target.GetStringSelection() == wanted, 'The native option did not retain the requested literal value.')

    def close_modal(self, dialog, state, label):
        handle = int(dialog.GetHandle())
        yield from self.activate(dialog, label)
        yield from self.wait(lambda: state['returned'] and not self.native.user.IsWindow(handle),
                             'actual modal return and destroyed HWND')
        require(state['error'] is None, 'The real modal raised while closing.')

    def configure(self):
        from carr_library.providers import ProfileStore
        from carr_library.ui.api_connections import show_api_connections
        frame, wx = self.frame, self.wx
        state = self.launch_modal(lambda: show_api_connections(frame))
        title = self.api_t('AI and API connections')
        yield from self.wait(lambda: self.modal(frame, title), 'actual API connections dialog')
        dialog = self.modal(frame, title)
        add = self.control(dialog, self.api_t('&Add profile'), wx.Button)
        yield from self.tab_to(dialog, add)
        yield from self.observe(dialog, [('add', add, 'button', self.api_t('&Add profile'), None, False)],
                                'native profile entry')
        yield from self.activate(dialog, self.api_t('&Add profile'))
        title = self.api_t('Provider adapter')
        yield from self.wait(lambda: self.modal(dialog, title), 'actual adapter chooser')
        chooser = self.modal(dialog, title)
        lists = [w for w in self.children(chooser) if isinstance(w, wx.ListBox)]
        require(len(lists) == 1, 'The actual preset chooser has no unique native list.')
        wanted = self.api_t('Local English/Ukrainian translator (Hy-MT3)')
        yield from self.choose(chooser, lists[0], wanted)
        self.key(chooser.GetHandle(), wx.WXK_RETURN)
        yield from self.wait(lambda: True, 'native preset choice accepted')
        profile_title = self.api_t('Connection profile')
        previous = None
        for label, value in (('Friendly account name', wanted), ('Address shown by your local translator', self.endpoint)):
            yield from self.wait(lambda: self.modal(dialog, profile_title), 'actual profile field')
            prompt = self.modal(dialog, profile_title)
            require(prompt is not previous, 'The same profile prompt did not advance.')
            expected = self.api_t(label)
            require(any(isinstance(c, wx.StaticText) and c.GetLabel() == expected for c in self.children(prompt)),
                    'The real profile prompt is for another field.')
            edits = [c for c in self.children(prompt) if isinstance(c, wx.TextCtrl)]
            require(len(edits) == 1, 'The native profile prompt has no unique edit.')
            if edits[0].GetValue() != value:
                yield from self.set_text(prompt, edits[0], value)
            else:
                yield from self.tab_to(prompt, edits[0])
            self.report['checks'].append('native profile field: ' + label)
            previous = prompt
            self.key(prompt.GetHandle(), wx.WXK_RETURN)
            yield from self.wait(lambda h=int(prompt.GetHandle()): not self.native.user.IsWindow(h), 'native profile field returned')
        yield from self.wait(lambda: len(ProfileStore(frame.library.root / 'api-connections.json').profiles()) == 1,
                             'actual production profile publication')
        self.profile = checked_profile(ProfileStore(frame.library.root / 'api-connections.json').profiles(), self.endpoint)
        self.report['profile'] = asdict(self.profile)
        profiles = self.control(dialog, self.api_t('Saved provider accounts'), wx.ListBox)
        require(self.profile.name in profiles.GetStringSelection(), 'The native profile list omitted the saved name.')
        yield from self.tab_to(dialog, profiles)
        yield from self.observe(dialog, [('profiles', profiles, 'list', self.api_t('Saved provider accounts'), None, False)],
                                'native saved Hy-MT preset')
        yield from self.close_modal(dialog, state, self.api_t('Cl&ose'))

    def new_service(self):
        from carr_library.assistant.translation import TranslationService
        from carr_library.providers import ProfileStore, ProviderGateway, BudgetLedger, DirectTransport
        root = self.frame.library.root
        profiles = ProfileStore(root / 'api-connections.json')
        checked_profile(profiles.profiles(), self.endpoint)
        if self.transport is None:
            self.transport = self.modules['ordinary'].CountedTransport(DirectTransport(), self.profile)
        return TranslationService(root, profiles=profiles,
            gateway=ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'),
                                    vault=profiles.vault, transport=self.transport))

    def open_translation(self, text):
        from carr_library.ui.translation_dialog import show_translation
        self.service = self.new_service()
        self.translation_returned = self.launch_modal(lambda: show_translation(
            self.frame, initial_text=text, title='Public Hy-MT workstation fixture', service=self.service))
        title = self.t('Translation — selected text derivatives')
        yield from self.wait(lambda: self.modal(self.frame, title), 'actual installed translation workspace')
        self.translation = self.modal(self.frame, title)
        self.native.require_foreground(self.translation.GetHandle())

    def translation_control(self, label, kind=None):
        return self.control(self.translation, self.t(label), kind or self.wx.TextCtrl)

    def translation_action(self, label):
        yield from self.activate(self.translation, self.t(label))

    def confirm(self, title, expected, accepted):
        native, support, wx = self.native, self.modules['native'], self.wx
        deadline = min(self.deadline, time.monotonic() + 15)
        observed = {}
        def present():
            handle = native.chooser(self.translation.GetHandle(), self.t(title))
            pair = support.native_consent_buttons(native, handle) if handle else None
            if handle and pair:
                observed.update(handle=handle, pair=pair)
                return True
            return False
        yield lambda: present(), 'actual owned default-No approval', deadline
        handle, (yes, no) = observed['handle'], observed['pair']
        require(native.focus() == no, 'The genuine approval did not initially focus No.')
        body, done = {}, threading.Event()
        thread = threading.Thread(target=support.observe_uia,
            args=(native, handle, os.getpid(), body, done), name='owned-hymt-approval-uia', daemon=True)
        self.threads.append(thread)
        thread.start()
        yield lambda: done.is_set() and not thread.is_alive(), 'same-process actual approval body', deadline
        assert_prompt(body, expected)
        require(support.native_consent_buttons(native, handle) == (yes, no) and native.focus() == no,
                'The admitted approval or default No changed before the decision.')
        if accepted:
            self.key(handle, wx.WXK_TAB, (wx.WXK_SHIFT,))
            yield lambda: native.focus() == yes, 'explicit native Yes navigation', deadline
        target = yes if accepted else no
        require(native.process_id(target) == os.getpid()
                and native.user.GetAncestor(target, 2) == handle
                and native.user.IsWindowVisible(target) and native.user.IsWindowEnabled(target),
                'The exact native consent target became unavailable.')
        self.key(handle, wx.WXK_SPACE)
        yield lambda: (not native.user.IsWindow(handle)
                       and native.user.GetForegroundWindow() == self.translation.GetHandle()), 'actual approval return', deadline
        self.report['approvals'].append({'title': self.t(title), 'default_no': True, 'accepted': accepted,
                                        'window': int(handle), 'pid': os.getpid(), 'body': body})
        require(len(self.report['approvals']) <= 5, 'Only the five explicit decisions belong to this locale.')

    def choose_pair(self, first, last):
        for label, code in (('&Source language', first), ('Target &language', last)):
            control = self.translation_control(label, self.wx.Choice)
            items = [v for v in control.GetStrings() if v.startswith(code + ' — ')]
            require(len(items) == 1, 'The actual cached language pair is absent or ambiguous.')
            yield from self.choose(self.translation, control, items[0])

    def transfer_prompt(self, text, first, last):
        return [self.t(TASK, account=self.profile.name, endpoint=self.endpoint, model=FAMILY,
                       glossary=self.t('none'), characters=len(text), source=first, target=last, amount=0),
                self.t(TASK_SCOPE), self.t(NO_RETRY)]

    def preserve_paragraph(self):
        yield from self.translation_action('Preserve paragraph or Markdown structure...')
        title = self.t('Translation structure')
        yield from self.wait(lambda: self.modal(self.translation, title), 'actual structure chooser')
        chooser = self.modal(self.translation, title)
        lists = [c for c in self.children(chooser) if isinstance(c, self.wx.ListBox)]
        require(len(lists) == 1, 'A real structure list is required.')
        yield from self.choose(chooser, lists[0], self.t('Paragraph boundaries'))
        self.key(chooser.GetHandle(), self.wx.WXK_RETURN)
        yield from self.wait(lambda: not self.frame.working
                             and not self.translation_control(SELECTED).IsEditable(),
                             'actual structured source capture', 30)

    def export(self, parent):
        parent = parent.resolve(strict=True)
        initial = parent.stat()
        marker = parent / 'owned-parent.txt'
        marker_raw = marker.read_bytes()
        yield from self.translation_action('&Export derivative')
        observed = {}
        title = self.t('Choose a parent folder outside the library for a NEW translation export')
        def present():
            handle = self.native.chooser(self.translation.GetHandle(), title)
            if handle:
                observed['handle'] = handle
                return True
            return False
        yield from self.wait(present, 'actual export folder chooser')
        handle = observed['handle']
        self.key(handle, ord('D'), (self.wx.WXK_ALT,))
        yield from self.wait(lambda: self.native.address(handle), 'actual folder address edit')
        address = self.native.address(handle)
        self.clipboard(str(parent))
        self.key(handle, ord('A'), (self.wx.WXK_CONTROL,))
        yield from self.wait(lambda: True, 'native address select-all turn')
        self.key(handle, ord('V'), (self.wx.WXK_CONTROL,))
        yield from self.wait(lambda: self.native.text(address) == str(parent), 'exact export parent address')
        self.key(handle, self.wx.WXK_RETURN)
        yield from self.wait(lambda: self.native.directory_ready(handle, address, parent),
                             'exact native selected directory readiness')
        require(os.path.samestat(initial, parent.stat()) and marker.read_bytes() == marker_raw,
                'The selected export parent changed before confirmation.')
        confirm = self.native.confirmation(handle)
        yield from self.native_tab_to(handle, confirm)
        self.key(handle, self.wx.WXK_SPACE)
        yield from self.wait(lambda: not self.native.user.IsWindow(handle) and not self.frame.working
                             and any(p.is_dir() for p in parent.iterdir()), 'actual derivative export', 60)
        require(os.path.samestat(initial, parent.stat()) and marker.read_bytes() == marker_raw,
                'The export changed its admitted parent identity or original marker.')
        folders = [p for p in parent.iterdir() if p.is_dir()]
        require(len(folders) == 1, 'Native export did not create exactly one fresh derivative folder.')
        return folders[0]

    def select_saved(self, identity):
        yield from self.translation_action('Saved &jobs')
        title = self.t('Translation jobs')
        yield from self.wait(lambda: self.modal(self.translation, title), 'actual saved job chooser')
        chooser = self.modal(self.translation, title)
        lists = [c for c in self.children(chooser) if isinstance(c, self.wx.ListBox)]
        require(len(lists) == 1 and lists[0].GetCount() == 1, 'The native saved-job list changed.')
        yield from self.choose(chooser, lists[0], lists[0].GetString(0))
        self.key(chooser.GetHandle(), self.wx.WXK_RETURN)
        yield from self.wait(lambda h=int(chooser.GetHandle()): not self.native.user.IsWindow(h), 'actual saved job return')
        job = self.service.jobs.load(identity)
        require(self.translation_control(SELECTED).GetValue().replace('\r\n', '\n') == job['source_text']
                and not self.translation_control(SELECTED).IsEditable(),
                'Reopened saved inputs are not the immutable original job.')

    def completion_started(self, ordinal):
        path = self.trace.output / 'events.log'
        with self.trace.lock:
            raw = self.modules['identity'].read(path, 2 * 1024**2)
        # The final in-flight line may not yet be complete; only complete actual events count.
        lines = raw.splitlines(keepends=True)
        rows = [json.loads(line) for line in lines if line.endswith(b'\n')]
        started = [r for r in rows if r.get('event') == 'native_request_started' and r.get('route') == '/completion']
        completed = {r.get('ordinal') for r in rows if r.get('event') == 'native_request_completed'}
        return len(started) == ordinal and started[-1]['ordinal'] not in completed

    def scenario(self, source_file, original_bytes, exports):
        wx, first_last = self.wx, FIXTURES[self.locale]
        first, last, text = first_last
        self.stage = 'desktop ready'
        yield from self.wait(lambda: not self.frame.working and not self.frame.busy
                             and getattr(self.frame, '_job_control_state', None) is None,
                             'real desktop startup worker settlement', 120)
        yield from self.configure()
        self.stage = 'translation discovery'
        yield from self.open_translation(text)
        require(not self.transport.calls and not self.service.list(), 'Opening the workspace sent a request or created a job.')
        original_ledger = self.modules['native'].ledger_snapshot(self.frame.library.root / 'api-operations.sqlite')
        selected = self.translation_control(SELECTED)
        provider = self.translation_control('Translation &connection; Google Basic, Advanced or local', wx.Choice)
        yield from self.tab_to(self.translation, selected)
        yield from self.observe(self.translation, [
            ('source', selected, 'text', self.t(SELECTED), text, False),
            ('provider', provider, 'choice', self.t('Translation &connection; Google Basic, Advanced or local'), None, False)],
            'actual initial translation source and local connection')
        yield from self.translation_action('&Fetch languages')
        yield from self.confirm('Approve supported-language discovery', [self.t(DISCOVERY, endpoint=self.endpoint)], False)
        require(not self.transport.calls and not self.service.list()
                and self.modules['native'].ledger_snapshot(self.frame.library.root / 'api-operations.sqlite') == original_ledger,
                'Default-No discovery performed network or changed durable authority.')
        self.report['checks'].append('native default-No discovery: zero GET/POST and unchanged ledger')
        yield from self.translation_action('&Fetch languages')
        yield from self.confirm('Approve supported-language discovery', [self.t(DISCOVERY, endpoint=self.endpoint)], True)
        yield from self.wait(lambda: not self.frame.working and self.transport.calls == ['GET'],
                             'actual installed language discovery', 30)
        require({r['language'] for r in self.service.languages(self.profile)} == {'en', 'uk'},
                'Actual local discovery returned another catalog.')
        yield from self.choose_pair(first, last)
        yield from self.preserve_paragraph()
        yield from self.translation_action('&Preview')
        require(self.transport.calls == ['GET'] and not self.service.list(), 'Preview sent text or created a job.')
        snapshot = self.modules['native'].ledger_snapshot(self.frame.library.root / 'api-operations.sqlite')
        yield from self.translation_action('T&ranslate / resume')
        yield from self.confirm('Approve exact text transfer', self.transfer_prompt(text, first, last), False)
        require(self.transport.calls == ['GET'] and not self.service.list()
                and self.modules['native'].ledger_snapshot(self.frame.library.root / 'api-operations.sqlite') == snapshot,
                'Default-No exact task performed a POST or committed a job.')
        self.report['checks'].append('native default-No exact task: zero POST and unchanged job/ledger')
        self.stage = 'approved actual translation'
        yield from self.translation_action('T&ranslate / resume')
        yield from self.confirm('Approve exact text transfer', self.transfer_prompt(text, first, last), True)
        yield from self.wait(lambda: not self.frame.working and len(self.service.list()) == 1,
                             'one real product translation worker', 630)
        summary, = self.service.list()
        job = self.service.jobs.load(summary['id'])
        result = self.translation_control(RESULT)
        translated = check_completed(job, self.profile, text, first, last, result.GetValue(),
                                      self.transport.translation_responses[0],
                                      self.service.gateway.ledger.report(job['id']))
        require(self.transport.calls == ['GET', 'POST'], 'The tiny approved task was retried or used extra requests.')
        yield from self.tab_to(self.translation, result)
        yield from self.observe(self.translation, [
            ('result', result, 'text', self.t(RESULT), translated, True),
            ('export', self.control(self.translation, self.t('&Export derivative'), wx.Button),
             'button', self.t('&Export derivative'), None, False)], 'accepted real derivative')
        folder = yield from self.export(exports)
        self.report['export'] = check_export(folder, job, self.modules['ordinary'])
        self.report['completed_job'] = job
        self.stage = 'saved result reopen'
        before = (tuple(self.transport.calls), self.modules['identity'].read(self.service.jobs.path(job['id'])),
                  self.modules['identity'].read(self.service.jobs.cache_path(self.profile)))
        yield from self.close_modal(self.translation, self.translation_returned, self.t('Cl&ose'))
        self.translation = None
        yield from self.open_translation('')
        yield from self.select_saved(job['id'])
        require(self.service.jobs.load(job['id']) == job, 'A new TranslationService changed a saved complete job.')
        yield from self.translation_action('T&ranslate / resume')
        yield from self.wait(lambda: not self.frame.working, 'saved completed job no-op')
        after = (tuple(self.transport.calls), self.modules['identity'].read(self.service.jobs.path(job['id'])),
                 self.modules['identity'].read(self.service.jobs.cache_path(self.profile)))
        require(after == before, 'Reopen/resume changed saved receipts, cache or sent another POST.')
        self.report['checks'].append('actual close/reopen/completed resume: exact saved job/cache and no extra POST')
        self.stage = 'native pause of a separately approved request'
        yield from self.translation_action('&New translation')
        yield from self.translation_action('Use editable selected text')
        cancelled_text = text + (' This second public task will be cancelled.' if self.locale == 'en'
                                 else ' Це друге відкрите завдання буде скасовано.')
        yield from self.set_text(self.translation, self.translation_control(SELECTED), cancelled_text)
        yield from self.choose_pair(first, last)
        yield from self.translation_action('&Preview')
        yield from self.translation_action('T&ranslate / resume')
        yield from self.confirm('Approve exact text transfer', self.transfer_prompt(cancelled_text, first, last), True)
        yield from self.wait(lambda: self.frame.working and len(self.transport.posts) == 2
                             and self.completion_started(2), 'actual second native inference began', 30)
        pause = self.control(self.translation, self.t('Pa&use'), wx.Button)
        yield from self.tab_to(self.translation, pause)
        require(self.frame.working and self.completion_started(2), 'The real request ended before the native Pause action.')
        self.key(self.translation.GetHandle(), wx.WXK_SPACE)
        self.cancel_issued = True
        yield from self.wait(lambda: not self.frame.working, 'real worker settled after native Pause', 45)
        jobs = self.service.list()
        pending = [self.service.jobs.load(row['id']) for row in jobs if row['id'] != job['id']]
        require(len(pending) == 1 and pending[0]['status'] == 'attention'
                and pending[0]['pending'] is not None and not pending[0]['receipts']
                and self.transport.calls == ['GET', 'POST', 'POST']
                and len(self.transport.translation_responses) == 1,
                'The interrupted in-flight request was mislabelled completed, unsent, or automatically retried.')
        pending_before = self.modules['identity'].read(self.service.jobs.path(pending[0]['id']))
        yield from self.translation_action('T&ranslate / resume')
        yield from self.wait(lambda: not self.frame.working, 'unresolved request refusal without resend')
        require(self.transport.calls == ['GET', 'POST', 'POST']
                and self.modules['identity'].read(self.service.jobs.path(pending[0]['id'])) == pending_before,
                'The unresolved cancelled request borrowed permission for a retry.')
        self.report['cancelled_job'] = pending[0]
        self.report['cancel_status_text'] = self.translation_control(STATUS).GetValue()
        self.report['checks'].append('native Pause settles real worker; unresolved request is retained and never retried')
        yield from self.close_modal(self.translation, self.translation_returned, self.t('Cl&ose'))
        self.translation = None
        require(self.modules['identity'].read(source_file) == original_bytes,
                'The native flow changed the retained original source.')
        self.report.update(source_immutable=True, posts=len(self.transport.posts), gets=self.transport.calls.count('GET'),
                           responses=self.transport.translation_responses, request_hashes=self.transport.posts,
                           original_source_sha256=sha256(original_bytes).hexdigest(), nvda='NOT_RUN',
                           physical_human_keyboard='NOT_RUN', keyboard_backend='wx.UIActionSimulator / native Win32')
        self.stage = 'ordinary desktop close'
        handle = int(self.frame.GetHandle())
        self.native.require_foreground(handle)
        self.key(handle, wx.WXK_F4, (wx.WXK_ALT,))
        yield from self.wait(lambda: not self.native.user.IsWindow(handle), 'real desktop Close after worker settlement')
        yield from self.wait(lambda: not any(t.is_alive() for t in self.frame.executor._threads),
                             'original desktop worker threads settled')
        self.restore_clipboard()
        self.report['status'] = 'GUI_PASS_PENDING_OWNER_AND_OUTER_IDENTITY'

    def fail(self, error):
        if self.primary is None:
            self.primary = error
            self.report['error'] = ''.join(traceback.format_exception(error))[-16384:]
            self.report['failure_stage'] = self.stage
            self.cleanup_deadline = time.monotonic() + 60
            self.frame.cancel_event.set()

    def cleanup_tick(self):
        """Cancel only this owned modal hierarchy; never close an inactive parent."""
        if time.monotonic() >= self.cleanup_deadline:
            self.report['cleanup'] = 'UNCONFIRMED_REQUIRES_OUTER_OWNED_PROCESS_STOP'
            self.app.ExitMainLoop()
            return
        def belongs(window):
            seen = set()
            while window is not None and id(window) not in seen and len(seen) < 8:
                if window is self.frame:
                    return True
                seen.add(id(window))
                window = window.GetParent()
            return False
        dialogs = [w for w in self.wx.GetTopLevelWindows()
                   if isinstance(w, self.wx.Dialog) and w.IsShown() and belongs(w)]
        if dialogs:
            foreground = self.native.user.GetForegroundWindow()
            # TaskDialog is not a wx wrapper: only admit its exact owned default-No pair.
            owner = self.translation
            if owner is not None and foreground != owner.GetHandle():
                for title in ('Approve supported-language discovery', 'Approve exact text transfer'):
                    handle = self.native.chooser(owner.GetHandle(), self.t(title)) if self.native.text(foreground) == self.t(title) else None
                    pair = self.modules['native'].native_consent_buttons(self.native, handle) if handle else None
                    if pair:
                        no = pair[1]
                        focus = self.native.focus()
                        key = self.wx.WXK_SPACE if focus == no else self.wx.WXK_TAB if focus == pair[0] else None
                        if key is not None and (handle, key) not in self.cleanup_keys:
                            self.cleanup_keys.add((handle, key))
                            self.key(handle, key)
                        return
            top = [w for w in dialogs if int(w.GetHandle()) == foreground]
            if len(top) == 1 and (foreground, self.wx.WXK_ESCAPE) not in self.cleanup_keys:
                # Escape invokes the actual modal's cancellation/Close handler once.
                self.cleanup_keys.add((foreground, self.wx.WXK_ESCAPE))
                self.key(foreground, self.wx.WXK_ESCAPE)
            return
        if any(not state['returned'] for state in self.modal_calls) or self.frame.working:
            return
        if self.frame and self.native.user.IsWindow(self.frame.GetHandle()):
            self.frame.Close()
            return
        if (any(thread.is_alive() for thread in self.threads)
                or any(thread.is_alive() for thread in self.frame.executor._threads)):
            return
        self.restore_clipboard()
        self.report['cleanup'] = 'PASS'
        self.app.ExitMainLoop()

    def tick(self):
        try:
            if self.primary is not None:
                self.cleanup_tick()
                return
            if time.monotonic() >= self.deadline:
                raise TimeoutError('The actual native workstation exceeded its fixed 900-second allowance.')
            if self.waiting is not None:
                predicate, label, deadline = self.waiting
                if time.monotonic() >= deadline:
                    raise TimeoutError('Native workstation wait expired: ' + label)
                if not predicate():
                    return
                self.waiting = None
            try:
                self.waiting = next(self.generator)
            except StopIteration:
                self.finished = True
                self.app.ExitMainLoop()
        except BaseException as error:
            self.fail(error)
        finally:
            if not self.finished and self.report.get('cleanup') != 'UNCONFIRMED_REQUIRES_OUTER_OWNED_PROCESS_STOP':
                self.timer = self.wx.CallLater(25, self.tick)

    def run(self, source_file, original_bytes, exports):
        self.generator = self.scenario(source_file, original_bytes, exports)
        self.timer = self.wx.CallLater(25, self.tick)
        self.app.MainLoop()
        if self.timer is not None:
            self.timer.Stop()
        if self.generator is not None:
            self.generator.close()
        if self.primary is not None:
            raise self.primary
        require(self.finished and all(s['returned'] and s['error'] is None for s in self.modal_calls)
                and not any(t.is_alive() for t in self.threads), 'The real native/modal observer lifecycle did not settle.')
        self.report['cleanup'] = 'PASS'
        return self.report

def settle_owner_thread(thread, started, stopped, lifetime, report):
    stopped.set()
    if started:
        thread.join(timeout=60)
    if thread.is_alive():
        _PENDING_LIFETIMES.append(lifetime)
        report['cleanup'] = 'UNCONFIRMED_REQUIRES_OUTER_OWNED_PROCESS_STOP'
        return False
    return True


def run_locale(args, modules, helper, manifest_path, output, locale, report):
    """Keep the shipped owner alive through the actual UI and normal cancellation."""
    import http.client
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    identity = modules['identity']
    trace = modules['trace'].Observation(output / 'native-observer')
    trace.install_helper(helper)
    stopped, ready, finished = threading.Event(), threading.Event(), threading.Event()
    ready_rows, bridge_results, bridge_errors = [], [], []
    native_observation = primary = frame = driver = None
    report.update(locale=locale, status='FAIL')
    def on_ready(value):
        ready_rows.append(dict(value))
        trace.event('bridge_ready', value=dict(value))
        ready.set()
    def owned_start():
        try:
            bridge_results.append(helper.run(manifest_path, cancelled=stopped.is_set, on_ready=on_ready))
        except BaseException as error:
            bridge_errors.append((error, stopped.is_set()))
        finally:
            finished.set()
    thread = threading.Thread(target=owned_start, name='canonical-shipped-hymt-start')
    started = False
    try:
        thread.start()
        started = True
        deadline = time.monotonic() + 600
        while not ready.wait(.1):
            require(not finished.is_set(), 'The unchanged shipped translator exited before readiness.')
            if time.monotonic() >= deadline:
                raise TimeoutError('The shipped translator exceeded its original 600-second readiness bound.')
        require(len(ready_rows) == 1 and ready_rows[0]['bridge_pid'] == os.getpid()
                and ready_rows[0]['family'] == FAMILY and ready_rows[0]['api_weight_attestation'] is False,
                'The actual owned bridge readiness belongs to another runtime.')
        endpoint = modules['ordinary'].origin(ready_rows[0]['endpoint'])
        selected = json.loads(identity.read(manifest_path))
        executables = [manifest_path.parent / name for name in selected['files']
                       if name.startswith('native/') and Path(name).name == 'llama-server.exe']
        require(len(executables) == 1, 'The prepared runtime has no unique admitted native server.')
        native_observation = identity.NativeObservation(ready_rows[0]['native_pid'],
                                                        executables[0].resolve(strict=True))
        report['ready'] = ready_rows[0]
        trace.install_probe(modules['ordinary'])
        app = wx.GetApp() or wx.App(False)
        app.SetExitOnFrameDelete(False)
        library = LibraryApp(output / 'library')
        workspace = library.create_workspace('Public Hy-MT native workstation — ' + locale)
        text = FIXTURES[locale][2]
        book = library.add_text(workspace, 'Public translation fixture', text)
        source_file = library.assets.resolve(book['asset'])
        original_bytes = identity.read(source_file)
        require(original_bytes == text.encode(), 'The public retained fixture was not stored verbatim.')
        exports = output / 'exports'
        exports.mkdir()
        (exports / 'owned-parent.txt').write_bytes(b'Original export parent marker.\n')
        frame = DesktopFrame(library, ui_language=locale)
        frame.Show()
        driver = Workstation(wx, app, frame, modules, output, locale, endpoint, trace, report)
        driver.run(source_file, original_bytes, exports)
        require(trace.posts == report['posts'] == 2,
                'The original raw observer did not retain exactly the two approved application POSTs.')
        require(driver.cancel_issued, 'The actual separately approved in-flight Pause path was not exercised.')
        require(identity.read(source_file) == original_bytes, 'The retained source changed after closing.')
        require(len(trace.sessions) == 1, 'Another native session was introduced.')
        session = trace.sessions[0]
        with session.state_lock:
            cause = session.failure
        require(type(cause) is InterruptedError
                and str(cause) == 'The requesting client disconnected; translation was stopped.'
                and not getattr(cause, '__notes__', ()),
                'Native Pause did not produce the original owned client-disconnection stop.')
        require(finished.wait(30), 'The actual native request owner did not return after Pause.')
        require(len(bridge_errors) == 1 and not bridge_results,
                'The bridge returned contradictory cancellation outcomes.')
        error, after_explicit_stop = bridge_errors[0]
        allowed = ((type(error) is InterruptedError and str(error) == str(cause))
                   or (type(error) is http.client.RemoteDisconnected
                       and str(error) == 'Remote end closed connection without response'))
        require(allowed and not after_explicit_stop and not getattr(error, '__notes__', ()),
                'The original bridge failed outside the observed request-cancellation path.')
        report['bridge_request_cancellation'] = {
            'status': 'OBSERVED_ORIGINAL_CANCELLATION', 'owner_failure': modules['trace'].error_row(cause),
            'original_bridge_error': modules['trace'].error_row(error),
            'operator_stop_not_substituted_for_native_pause': True}
    except BaseException as error:
        primary = error
    finally:
        lifetime = dict(thread=thread, trace=trace, helper=helper, frame=frame,
                        driver=driver, native_observation=native_observation)
        if not settle_owner_thread(thread, started, stopped, lifetime, report):
            primary = keep_primary(primary, RuntimeError('The shipped bridge thread did not settle.'),
                                   'Owned translator cleanup')
            report['primary_error'] = ''.join(traceback.format_exception(primary))[-16384:]
            # In particular, do not close the observer event stream/native handle
            # or restore the factory while this retained worker can still write.
            raise primary
        try:
            require(not started or finished.is_set(), 'The shipped bridge thread did not report completion.')
            if native_observation is not None:
                report['native_after_stop'] = native_observation.settled()
            require(native_observation is not None, 'No actual native process handle was admitted.')
            owners = [trace.owner(session) for session in trace.sessions]
            require(len(owners) == 1 and owners[0]['closed'] is True
                    and owners[0]['family_quiescent'] is True,
                    'The original native owned family did not confirm quiescence.')
            report['native_owners'] = owners
            if driver is not None:
                require(report.get('cleanup') == 'PASS', 'The native GUI/modal cleanup is unconfirmed.')
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note('Owned translator cleanup/readback: ' + repr(error)[:2048])
        finally:
            if native_observation is not None:
                try:
                    native_observation.close()
                except BaseException as error:
                    if primary is None:
                        primary = error
                    else:
                        primary.add_note('Native observation handle close: ' + repr(error)[:2048])
        try:
            trace.finish(helper, ready=ready_rows, partial_result=report,
                         bridge_errors=bridge_errors, primary=primary)
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note('Original bounded observer retention: ' + repr(error)[:2048])
    if primary is not None:
        report['status'] = 'FAIL'
        report['primary_error'] = ''.join(traceback.format_exception(primary))[-16384:]
        raise primary
    report['status'] = 'PASS'
    return report


def final_readbacks(primary, identity, args, product, bundle, before, manifest, installed, held_rows, report):
    """Try all admitted identity checks after either the native result or failure."""
    checks = []
    if identity is not None and before is not None:
        def source():
            require(identity.source_identity(product, args.source_commit, args.source_tree) == before,
                    'The exact source changed during the native flow.')
            report['source_after_equal'] = True
        checks.append(('Source readback', source))
    if identity is not None and installed is not None:
        def installation():
            after_manifest, after_installed = identity.installed_identity(
                bundle, product, args.source_commit, args.source_tree, args.bundle_manifest_sha256)
            require(after_manifest == manifest and after_installed == installed,
                    'Installed application identity changed.')
            report['installed_after_equal'] = True
        def origins():
            report['loaded_installed_modules'] = identity.loaded_origins(Path(sys.prefix).resolve(strict=True))
        checks.extend((('Installed readback', installation), ('Installed module origins', origins)))
    checks.extend(('Held bytes ' + row[0].name, lambda selected=row: recheck_held(selected))
                  for row in held_rows)
    for label, check in checks:
        try:
            check()
        except BaseException as error:
            primary = keep_primary(primary, error, label)
    report['source_and_installed_after_equal'] = (report.get('source_after_equal') is True
                                                 and report.get('installed_after_equal') is True)
    return primary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--product', required=True, type=Path, help='Exact public repository root, separately checked out.')
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--source-tree', required=True)
    parser.add_argument('--bundle-manifest-sha256', required=True)
    parser.add_argument('--probe-sha256', required=True)
    parser.add_argument('--support', required=True, type=Path, help='Three exact public diagnostic source files named by SUPPORT.')
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--allow-loopback', action='store_true')
    args = parser.parse_args(argv)
    require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:3] == (3, 11, 18)
            and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
            and args.allow_loopback, 'Use the explicitly authorized disposable installed Windows/loopback carrier.')
    from carr_library.audio.jobs import checked_directory
    from carr_library.installation_lease import plain
    require(not _PENDING_LIFETIMES, 'A previous owned workstation lifetime is still unsettled.')
    # Reject symbolic/reparse ancestors before canonicalizing accepted local paths.
    product, bundle, support = (checked_directory(p).resolve(strict=True)
                                for p in (args.product, args.bundle, args.support))
    checked_directory(args.manifest.absolute().parent)
    plain(args.manifest)
    manifest_path = args.manifest.resolve(strict=True)
    output = args.evidence.absolute()
    parent = checked_directory(output.parent).resolve(strict=True)
    output = parent / output.name
    require(not output.exists() and all(not output.is_relative_to(p) for p in
            (product, bundle, support, manifest_path.parent)), 'Use a new external owned evidence directory.')
    checked_directory(Path(__file__).absolute().parent)
    plain(Path(__file__))
    require(re.fullmatch('[0-9a-f]{64}', args.probe_sha256) is not None,
            'The reviewed probe requires its independent exact SHA256.')
    output.mkdir(mode=0o700)
    report = {'schema': 'resonance.installed-hymt3-native-workstation/1', 'status': 'FAIL',
              'source_commit': args.source_commit, 'source_tree': args.source_tree, 'locales': {},
              'firewall': 'EXTERNAL_STRONG_OS_CARRIER_REQUIRED',
              'language_quality': 'EXISTING_SCOPED_MACHINE_DRAFT_POLICY_UNCHANGED',
              'prior_45_post_backend_repeated': False, 'corpus64_or96_repeated': False,
              'private_artifacts_or_code': False, 'native_or_product_authority_modified': False,
              'setup_console_keyboard': 'NOT_RUN; unchanged shipped run API is the runtime owner',
              'nvda': 'NOT_RUN', 'error': None}
    primary = None
    old_environment = {key: os.environ.get(key) for key in ('APPDATA', 'LOCALAPPDATA')}
    modules, held_rows, before, manifest, installed = {}, [], None, None, None
    try:
        with ExitStack() as held:
            try:
                self_row = hold_bytes(held, Path(__file__), 256 * 1024)
                require(sha256(self_row[2]).hexdigest() == args.probe_sha256,
                        'The reviewed workstation probe changed.')
                held_rows.append(self_row)
                for name, (path, expected) in SUPPORT.items():
                    module, row = load_held(held, support / path, expected, '_canonical_hymt_' + name)
                    modules[name] = module
                    held_rows.append(row)
                identity = modules['identity']
                before = identity.source_identity(product, args.source_commit, args.source_tree)
                manifest, installed = identity.installed_identity(bundle, product, args.source_commit, args.source_tree,
                                                                  args.bundle_manifest_sha256)
                report['installed'] = installed
                pins = {}
                for path, expected in PRODUCT_PINS.items():
                    row = hold_raw(held, product / 'carr-library' / path, expected)
                    held_rows.append(row)
                    pins[path] = sha256(row[2]).hexdigest()
                for name, (path, expected) in PRODUCT_SUPPORT.items():
                    module, row = load_held(held, product / 'carr-library' / path, expected, '_canonical_hymt_' + name)
                    modules[name] = module
                    held_rows.append(row)
                prior_row = hold_raw(held, product / 'carr-library' / PRIOR_PATH, PRIOR_BLOB)
                held_rows.append(prior_row)
                report['prior_backend'] = prior_backend(prior_row[2])
                helper, shipped = identity.hold_helper(held, bundle, manifest)
                for source, checksum in pins.items():
                    if not source.startswith('packaging/'):
                        continue
                    name = ('tools/hymt3-setup/setup_local_translation.py' if source == 'packaging/setup_local_translation.py'
                            else source.replace('packaging/hymt3-setup/', 'tools/hymt3-setup/')
                            if source.startswith('packaging/hymt3-setup/') else source.removeprefix('packaging/'))
                    require(shipped.get(name) == checksum, 'Installed translator support differs from the pinned canonical source.')
                report['shipped_helper_sha256'] = shipped
                runtime_row = hold_bytes(held, manifest_path, 16 * 1024**2)
                held_rows.append(runtime_row)
                report['prepared_manifest_sha256'] = sha256(runtime_row[2]).hexdigest()
                for key in old_environment:
                    path = output / key.lower()
                    path.mkdir()
                    os.environ[key] = str(path)
                for locale in ('en', 'uk'):
                    directory = output / locale
                    directory.mkdir()
                    row = {}
                    report['locales'][locale] = row
                    run_locale(args, modules, helper, manifest_path, directory, locale, row)
                require(set(report['locales']) == {'en', 'uk'}
                        and all(r['status'] == 'PASS' for r in report['locales'].values()),
                        'Both actual native locales are required.')
            except BaseException as error:
                primary = error
            # Failure-side readbacks use the same admitted source and installed roots.
            # Keep the GUI error primary while still attempting every independent check.
            if _PENDING_LIFETIMES:
                _PENDING_LIFETIMES[-1]['held_inputs'] = held.pop_all()
                report['input_lifetime'] = 'RETAINED_FOR_OUTER_OWNED_PROCESS_STOP'
                report['source_and_installed_after_equal'] = False
            else:
                primary = final_readbacks(primary, modules.get('identity'), args, product, bundle,
                                          before, manifest, installed, held_rows, report)
        # Original verified-reader exits also precede PASS; they are never skipped by
        # throwing a previously caught GUI error through the held context.
        report['held_contexts_exited'] = not _PENDING_LIFETIMES
    except BaseException as error:
        primary = keep_primary(primary, error, 'Held input context exit')
    finally:
        if primary is None:
            report['status'] = 'PASS'
        else:
            report['error'] = ''.join(traceback.format_exception(primary))[-32768:]
        for key, value in old_environment.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        try:
            write_new(output / 'qualification.json', report)
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note('Final workstation receipt: ' + repr(error)[:2048])
        if primary is not None:
            print('FAIL: ' + ''.join(traceback.format_exception(primary))[-32768:], flush=True)
        else:
            print(json.dumps({'status': report['status'], 'locales': ['en', 'uk'],
                              'qualification': str(output / 'qualification.json')}), flush=True)
    if primary is not None:
        raise primary
    return 0


if __name__ == '__main__':
    from carr_library.installation_lease import installed_entrypoint
    raise SystemExit(installed_entrypoint(main)())
