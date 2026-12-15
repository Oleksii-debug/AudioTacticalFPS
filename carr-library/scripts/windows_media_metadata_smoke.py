"""Actual native tag, cover and chapter-preserving metadata export controls.

All source/cover bytes, FFmpeg remux/packet proofs, current service, resource
broker and Desktop executor are real. Only authored input and post-result holds
are controlled. Native file-picker, audible output and NVDA are not claimed.
"""
import argparse
from contextlib import contextmanager
import faulthandler
from hashlib import sha256
import importlib.util
import json
import shutil
import struct
import zlib
import os
from pathlib import Path
import sys
import threading
from tempfile import mkdtemp
from time import monotonic, sleep
from types import SimpleNamespace as N
import traceback
import wave


def _helper():
    path = Path(__file__).with_name('metadata_native_probe_support.py')
    spec = importlib.util.spec_from_file_location('_current_metadata_owned_modals', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), default='en')
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps(dict(result='NOT_RUN', reason='Actual native Windows is required.')), flush=True)
        return 77
    project = Path(__file__).resolve().parents[1]
    _helper().require_source(project, args.source_commit)
    sys.path[:0] = [str(project / 'src'), str(project)]
    if not args.native_child:
        from carr_library.audio.capture_types import AudioBudget
        from carr_library.audio.capture_process import run_process
        result = run_process(
            [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()), '--native-child',
             '--source-commit', args.source_commit, '--ui-language', args.ui_language],
            budget=AudioBudget(timeout=360, max_log_bytes=2 * 1024 * 1024),
            owned_tree=True, allow_failure=True)
        sys.stdout.write(result.stdout.decode('utf-8', errors='replace')); sys.stdout.flush()
        sys.stderr.write(result.stderr.decode('utf-8', errors='replace')); sys.stderr.flush()
        return result.returncode
    faulthandler.dump_traceback_later(330, exit=True)
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    try:
        return _native(project, args.source_commit, args.ui_language)
    finally:
        try:
            if runtime is not None:
                runtime.close()
        finally:
            faulthandler.cancel_dump_traceback_later()


def _native(project, source_commit, ui_language):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library import application, backup_files, native_file_metadata
    from carr_library.ui import (desktop_app, media_metadata as metadata_ui, media_metadata_labels,
        media_conversion as conversion_ui, transcription_dialog, command_registry, keyboard_settings)
    from carr_library.audio import (media_metadata as metadata, media_conversion,
        media_worker, media_types, jobs, publishing, capture_process, capture_types,
        cleanup, runtime, ffmpeg)
    from carr_library.research import export_file
    from carr_library.operations import broker as broker_module, models as resource_models

    helpers = _helper()
    modules = (application, backup_files, native_file_metadata, desktop_app, metadata_ui, media_metadata_labels,
        conversion_ui, transcription_dialog, command_registry, keyboard_settings,
        metadata, media_conversion, media_worker, media_types, jobs, publishing,
        capture_process, capture_types, cleanup, runtime, ffmpeg, export_file,
        broker_module, resource_models)
    identities = helpers.source_bindings(project, source_commit, *modules)
    scripts = tuple(Path(__file__).with_name(name).resolve(strict=True) for name in (
        Path(__file__).name, 'metadata_native_probe_support.py'))
    script_hashes = {str(path): sha256(path.read_bytes()).hexdigest() for path in scripts}
    checks, criteria, errors, views, reviews, published, callbacks, futures = [], [], [], [], [], [], [], []
    frame = timer = failure_handler = None
    state = N(view=None, returned=True, waiting=None, description='', entered=False,
              finished=False, started=monotonic(), deaths=[], menu_open=[], menu_highlight=[])
    hold = N(mode=None, ready=threading.Event(), release=threading.Event(), result=None)
    hold.release.set()
    original_review = media_conversion.MediaConversionService.review_metadata
    original_publish = media_conversion.MediaConversionService.publish_metadata
    original_factory = metadata_ui.MediaMetadataDialog
    original_call_after = wx.CallAfter

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def criterion(label, condition):
        check(label, condition)
        criteria.append(label)

    def failed(detail):
        errors.append(detail)
        print('FAIL: current metadata controls\n' + detail, file=sys.stderr, flush=True)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            detail = traceback.format_exc()
            if failure_handler is not None:
                failure_handler(detail)
            else:
                failed(detail)
                hold.release.set()
                if timer is not None:
                    timer.Stop()
                abort.request()
            return True

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = wintypes.HWND

    def inside(peer, ancestor):
        for _ in range(64):
            if peer is None or not peer:
                return False
            if peer is ancestor:
                return True
            peer = peer.GetParent()
        raise ValueError('Native owner chain exceeds its bound.')

    def owners():
        windows = tuple(wx.GetTopLevelWindows())
        if len(windows) > 256:
            raise ValueError('Native owner inventory exceeds its bound.')
        modals = [peer for peer in windows if peer and isinstance(peer, wx.Dialog) and peer.IsModal()
                  and frame and inside(peer, frame)]
        hidden = [peer for peer in modals if not peer.IsShown()]
        if hidden:
            chosen = hidden[0]
        elif modals:
            focused = wx.Window.FindFocus()
            top = wx.GetTopLevelParent(focused) if focused else None
            active = [peer for peer in modals if peer.IsEnabled()]
            chosen = next((peer for peer in active if peer is top), None)
            if chosen is None:
                if len(active) != 1:
                    raise RuntimeError('The current owned modal is still returning.')
                chosen = active[0]
        else:
            return ()
        return (N(dialog=chosen, close=lambda value=chosen: value.EndModal(wx.ID_CANCEL)),)

    abort = helpers._OwnedModalAbort(wx, gui, owners, failed)
    def select_failure_handler(value):
        nonlocal failure_handler
        failure_handler = value
    helpers._nested_modal_failure_acceptance(wx, gui, check, select_failure_handler)

    def pump(predicate, message, seconds=8):
        deadline = monotonic() + seconds
        while not predicate():
            if errors:
                raise RuntimeError('A native callback failed.')
            if monotonic() >= deadline:
                raise TimeoutError(message)
            gui.Yield()
            sleep(.01)

    def focus(control):
        view = state.view
        if view is not None and view.dialog and inside(control, view.body):
            view.body.ScrollChildIntoView(control)
        check('named control is alive, visible and enabled',
              bool(control) and control.IsShownOnScreen() and control.IsEnabled() and bool(control.GetName()))
        top = wx.GetTopLevelParent(control)
        top.Raise()
        user32.SetForegroundWindow(top.GetHandle())
        control.SetFocus()
        pump(lambda: wx.Window.FindFocus() is control and user32.GetForegroundWindow() == top.GetHandle()
             and control.GetParent().GetClientRect().Contains(control.GetRect()),
             'The complete named control did not receive visible foreground focus.')

    def raw_key(code, modifiers=()):
        pressed = []
        try:
            for modifier in modifiers:
                check('native modifier down', simulator.KeyDown(modifier))
                pressed.append(modifier)
            check('native key down', simulator.KeyDown(code))
            pressed.append(code)
            sleep(.015)
        finally:
            for code in reversed(pressed):
                check('native key released', simulator.KeyUp(code))

    def press(control):
        focus(control)
        raw_key(wx.WXK_SPACE)

    def enter(control, value):
        focus(control)
        top = wx.GetTopLevelParent(control)
        raw_key(ord('A'), (wx.WXK_CONTROL,))
        check('native ASCII typing accepted', simulator.Text(value.encode('ascii')))
        raw_key(wx.WXK_TAB)
        pump(lambda: control.GetValue() == value and wx.Window.FindFocus() is not control
             and wx.Window.FindFocus() and wx.GetTopLevelParent(wx.Window.FindFocus()) is top,
             'Actual metadata typing and queued Tab did not settle.')

    def choose(control, index):
        focus(control)
        top = wx.GetTopLevelParent(control)
        raw_key(wx.WXK_HOME)
        for _ in range(index):
            raw_key(wx.WXK_DOWN)
        raw_key(wx.WXK_TAB)
        pump(lambda: control.GetSelection() == index and wx.Window.FindFocus() is not control
             and wx.Window.FindFocus() and wx.GetTopLevelParent(wx.Window.FindFocus()) is top,
             'Actual saved-project selection and queued Tab did not settle.')

    def waiting(predicate, message, seconds=20):
        return predicate, message, monotonic() + seconds

    def descendants(parent):
        result, pending = [], list(parent.GetChildren())
        while pending:
            if len(result) + len(pending) > 512:
                raise ValueError('The actual control tree exceeds its finite bound.')
            child = pending.pop(0)
            result.append(child)
            pending.extend(child.GetChildren())
        return result

    def button(parent, label):
        rows = [peer for peer in descendants(parent)
                if isinstance(peer, wx.Button) and peer.GetLabel() == label]
        check('one actual named button: ' + label, len(rows) == 1 and bool(rows[0].GetName()))
        return rows[0]

    def modal(title):
        rows = [peer for peer in wx.GetTopLevelWindows()
                if peer and isinstance(peer, wx.Dialog) and peer.IsModal()
                and peer.GetTitle() == title and inside(peer, frame)]
        if len(rows) > 1:
            raise AssertionError('The actual modal owner is ambiguous.')
        return rows[0] if rows else None

    authored = Path(mkdtemp(prefix='carr-current-metadata-native-'))
    first_identity = authored.lstat()
    root = backup_files.local_path(authored, exists=True)
    actual_identity = backup_files.regular(root, directory=True)
    check('the authored root retains its actual ordinary directory identity',
          (first_identity.st_dev, first_identity.st_ino) ==
          (actual_identity.st_dev, actual_identity.st_ino))
    library = application.LibraryApp(root / 'library')
    workspace = library.create_workspace('Actual metadata source scope')
    selected_ffmpeg = Path(runtime.resolve_ffmpeg()).resolve(strict=True)
    selected_probe = selected_ffmpeg.with_name('ffprobe.exe')
    processor_identity = {str(path): sha256(path.read_bytes()).hexdigest()
                          for path in (selected_ffmpeg, selected_probe)}
    budget = capture_types.AudioBudget(timeout=120, max_output_bytes=32 * 1024**2,
                                       reserve_disk_bytes=0)
    original = root / 'authored.wav'
    with wave.open(str(original), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', (n % 100 - 50) * 100)
                                    for n in range(24000)))
    chapters = root / 'chapters.ffmeta'
    chapters.write_text(';FFMETADATA1\n'
        '[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=375\ntitle=First 😀\n'
        '[CHAPTER]\nTIMEBASE=1/1000\nSTART=375\nEND=1000\ntitle=Second α\n', encoding='utf-8')
    source = root / 'authored.m4b'
    def run(arguments):
        return media_worker._run([selected_ffmpeg, '-hide_banner', '-v', 'error',
            '-nostdin', '-n', '-threads', '1', *arguments],
            cancelled=lambda: False, budget=budget)
    run(['-f', 'wav', '-i', original, '-f', 'ffmetadata', '-i', chapters,
         '-map_metadata', '1', '-map_chapters', '1', '-map', '0:a:0',
         '-c:a', 'aac', '-b:a', '64k', '-f', 'ipod', source])
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))
    cover = root / 'authored.png'
    cover.write_bytes(b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', struct.pack('>IIBBBBB', 32, 24, 8, 2, 0, 0, 0))
        + chunk(b'IDAT', zlib.compress((b'\0' + bytes((30, 70, 140)) * 32) * 24))
        + chunk(b'IEND', b''))
    exports = root / 'exports'
    exports.mkdir()
    check('authored native path entries are exact ASCII paths',
          all(str(path).isascii() for path in (source, cover, exports)))
    source_bytes, cover_bytes = source.read_bytes(), cover.read_bytes()
    service = media_conversion.MediaConversionService(library.root, ffmpeg=selected_ffmpeg)
    snapshot = service.inspect_metadata(source, budget=budget)
    check('the actual current fixture has two measured Unicode chapters',
          len(snapshot.chapters) == 2 and dict(snapshot.chapters[0].tags)['title'] == 'First 😀'
          and dict(snapshot.chapters[1].tags)['title'] == 'Second α')
    packet = metadata._parse_stream_hash(run([
        *media_worker.input_options(metadata.FORMATS['.m4b'][0]), '-i', source,
        '-map', '0:a:0', '-c', 'copy', '-f', 'streamhash', '-hash', 'sha256', '-']).stdout)

    frame = desktop_app.DesktopFrame(library, ui_language=ui_language)
    frame.SetSize((1220, 1000))
    frame.Show()
    gui.SetTopWindow(frame)
    desktop_executor = frame.executor
    actual_submit = desktop_executor.submit
    def submit(*args, **kwargs):
        value = actual_submit(*args, **kwargs)
        futures.append(value)
        return value
    desktop_executor.submit = submit
    frame._open_workspace(workspace)
    gui_thread = threading.get_ident()
    def observed_after(action, *args, **kwargs):
        if (threading.get_ident() != gui_thread
                and 'DesktopFrame.run_job.<locals>.finish.<locals>.apply'
                in getattr(action, '__qualname__', '')):
            callbacks.append((action, args, kwargs))
        return original_call_after(action, *args, **kwargs)
    wx.CallAfter = observed_after

    def observed_factory(parent, **options):
        view = original_factory(parent, **options)
        state.view, state.returned = view, False
        view._probe_ready = False
        native_id = view.dialog.GetId()
        def destroyed(event):
            if event.GetId() == native_id:
                state.deaths.append(native_id)
            event.Skip()
        view.dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        views.append(view)
        actual_show = view.show
        def show(**kwargs):
            # SetupScrolling's real deferred layout must settle before native
            # full-viewport focus checks begin.
            wx.CallAfter(lambda: setattr(view, '_probe_ready', True))
            try:
                return actual_show(**kwargs)
            finally:
                state.returned = True
        view.show = show
        return view
    metadata_ui.MediaMetadataDialog = observed_factory

    def hold_actual(kind, result):
        if hold.mode == kind:
            hold.mode = None
            hold.result = result
            hold.ready.set()
            if not hold.release.wait(30):
                raise TimeoutError('The genuine metadata result hold was not released.')
        return result

    def observed_review(self, *args, **kwargs):
        result = original_review(self, *args, **kwargs)
        reviews.append(N(service=self, result=result, thread=threading.get_ident()))
        return hold_actual('review', result)

    def observed_publish(self, *args, **kwargs):
        result = original_publish(self, *args, **kwargs)
        published.append(N(service=self, result=result, thread=threading.get_ident()))
        return hold_actual('export', result)

    media_conversion.MediaConversionService.review_metadata = observed_review
    media_conversion.MediaConversionService.publish_metadata = observed_publish

    def menu_open(event):
        menu = event.GetMenu()
        if menu is not None:
            state.menu_open.append(tuple(item.GetId() for item in menu.GetMenuItems()
                                         if not item.IsSeparator()))
        event.Skip()
    def menu_highlight(event):
        state.menu_highlight.append(event.GetId())
        event.Skip()
    frame.Bind(wx.EVT_MENU_OPEN, menu_open)
    frame.Bind(wx.EVT_MENU_HIGHLIGHT, menu_highlight)

    def open_metadata():
        count = frame.menu_bar.GetMenuCount()
        check('native metadata menu inventory is finite', 1 <= count <= 64)
        binding = frame.keyboard_commands.bindings.get('conversion.metadata')
        check('the semantic metadata menu binding exists', binding is not None)
        index = binding.top_index
        check('the metadata menu index is valid', 0 <= index < count)
        menu = frame.menu_bar.GetMenu(index)
        items = [item for item in menu.GetMenuItems() if not item.IsSeparator()]
        selected = [i for i, item in enumerate(items)
                    if item.GetId() == binding.item.GetId()]
        expected_caption = ('Теги й обкладинка аудіофайла...' if ui_language == 'uk'
                            else 'Review audio metadata and cover...')
        check('actual metadata menu has the selected language',
              binding.item.GetItemLabelText() == expected_caption)
        check('the real metadata command is unique', len(selected) == 1 and len(items) <= 128)
        frame.Raise()
        user32.SetForegroundWindow(frame.GetHandle())
        before_open = len(state.menu_open)
        raw_key(wx.WXK_F10)
        raw_key(wx.WXK_HOME)
        for _ in range(index):
            raw_key(wx.WXK_RIGHT)
        raw_key(wx.WXK_DOWN)
        yield waiting(lambda: len(state.menu_open) > before_open
            and state.menu_open[-1] == tuple(item.GetId() for item in items),
            'The actual Tools menu did not open.', 8)
        raw_key(wx.WXK_HOME)
        for _ in range(selected[0]):
            raw_key(wx.WXK_DOWN)
        yield waiting(lambda: state.menu_highlight
            and state.menu_highlight[-1] == items[selected[0]].GetId(),
            'The exact metadata command was not highlighted.', 8)
        raw_key(wx.WXK_RETURN)

    def ready():
        return (state.view is not None and state.view.dialog and state.view.dialog.IsModal()
                and state.view._probe_ready and not state.view.session.busy and not frame.working)

    tags = {'title': 'Reviewed native book', 'artist': 'Native narrator',
            'album': 'Native book album', 'album_artist': 'Native author'}
    def fill(view, name):
        enter(view.fields['source'], str(source))
        enter(view.fields['parent'], str(exports))
        enter(view.fields['folder'], name)
        for key, value in tags.items():
            press(view.selected[key])
            pump(lambda k=key: view.selected[k].GetValue() and view.fields[k].IsEnabled(),
                 'The exact metadata field selection was not acknowledged.')
            enter(view.fields[key], value)
        choose(view.fields['cover_mode'], 1)
        pump(lambda: view.fields['cover'].IsEnabled(), 'The explicit replacement cover was not enabled.')
        enter(view.fields['cover'], str(cover))
        enter(view.fields['work_mib'], '32')
        enter(view.fields['timeout'], '120')

    def unchanged():
        return source.read_bytes() == source_bytes and cover.read_bytes() == cover_bytes

    def complete(result):
        if type(result) is not metadata.MetadataResult:
            return False
        directory = result.output.parent
        return (directory.parent == exports
                and set(path.name for path in directory.iterdir()) == {result.output.name, 'metadata.json'}
                and result.receipt_path.read_bytes() == metadata.encode(result.receipt)
                and result.receipt['output']['size'] == result.output.stat().st_size
                and result.receipt['output']['sha256'] == sha256(result.output.read_bytes()).hexdigest()
                and result.receipt['source']['sha256'] == sha256(source_bytes).hexdigest()
                and result.receipt['audio_packet_sha256'] == packet
                and result.receipt['audio_reencoded'] is False
                and not list(exports.glob('.media-metadata-*')))

    def prepare(name):
        count = len(views)
        yield from open_metadata()
        yield waiting(lambda: len(views) == count + 1 and ready(),
                      'The actual Tools command did not open metadata controls.')
        view = state.view
        fill(view, name)
        press(view.buttons['review'])
        yield waiting(lambda: view.plan is not None and not view.session.busy and not frame.working,
                      'The genuine current metadata review did not return.')
        check('actual readonly preview matches the complete typed review',
              not view.review_text.IsEditable()
              and view.review_text.GetValue() == metadata_ui.preview(view.plan, view._t)
              and view.plan.destination.target == exports / name
              and not (exports / name).exists() and not view.buttons['export'].IsEnabled())
        return view

    def acknowledge(view):
        press(view.ack)
        pump(lambda: view.ack.GetValue() and view.buttons['export'].IsEnabled(),
             'The explicit reviewed metadata acknowledgement was not accepted.')

    def close_view(view):
        native_id = view._native_id
        press(view.buttons['close'])
        yield waiting(lambda: state.returned and not view.dialog
                      and state.deaths.count(native_id) == 1,
                      'The metadata modal and its actual native peer did not close.')

    def scenario():
        yield waiting(lambda: frame.active is not None and frame.active[0] == workspace
                      and not frame.working, 'The actual Desktop did not finish opening its workspace.')
        first = yield from prepare('native-reviewed')
        criterion('current_tools_command', first.frame is frame
                  and frame.media_metadata_actions.frame is frame)
        criterion('typed_review_and_explicit_accept', first.plan.changes ==
                  metadata.MetadataChanges(tags, 'replace', str(cover))
                  and first.plan.snapshot.source.sha256 == sha256(source_bytes).hexdigest())
        acknowledge(first)
        press(first.buttons['export'])
        yield waiting(lambda: first.result is not None and not first.session.busy and not frame.working,
                      'The actual current metadata export did not finish.')
        result = first.result
        after = service.inspect_metadata(result.output, budget=budget)
        actual_packet = metadata._parse_stream_hash(run([
            *media_worker.input_options(metadata.FORMATS['.m4b'][0]), '-i', result.output,
            '-map', '0:a:0', '-c', 'copy', '-f', 'streamhash', '-hash', 'sha256', '-']).stdout)
        criterion('actual_packets_tags_cover_chapters', complete(result)
                  and dict(after.tags) == tags and after.chapters == snapshot.chapters
                  and after.cover is not None
                  and (after.cover.width, after.cover.height, after.cover.sha256) ==
                      (32, 24, sha256(cover_bytes).hexdigest())
                  and (after.audio.codec, after.audio.sample_rate, after.audio.channels) ==
                      (snapshot.audio.codec, snapshot.audio.sample_rate, snapshot.audio.channels)
                  and actual_packet == packet
                  and not first.review_text.IsEditable()
                  and first.review_text.GetValue() == '\n'.join((
                      first._t('Exported audio: {path}', path=result.output),
                      first._t('Verification report: {path}', path=result.receipt_path),
                      first._t('Original audio and cover are unchanged.'))))
        criterion('exact_sources_unchanged', unchanged())
        criterion('one_current_executor', frame.executor is desktop_executor
                  and reviews and published
                  and all(row.thread != gui_thread for row in reviews + published))
        yield from close_view(first)

        count = len(views)
        yield from open_metadata()
        yield waiting(lambda: len(views) == count + 1 and ready(),
                      'The actual cancelled-review controls did not open.')
        cancelled = state.view
        fill(cancelled, 'native-cancelled')
        hold.ready.clear()
        hold.release.clear()
        hold.result = None
        hold.mode = 'review'
        press(cancelled.buttons['review'])
        yield waiting(hold.ready.is_set, 'The genuine completed review did not reach its hold.')
        active = futures[-1]
        press(cancelled.buttons['cancel'])
        yield waiting(cancelled.session.cancel.is_set,
                      'The actual metadata Cancel event was not acknowledged.')
        check('real Cancel precedes release of genuine review result',
              cancelled.session.busy and cancelled.plan is None and not active.done())
        hold.release.set()
        yield waiting(lambda: active.done() and not cancelled.session.busy and not frame.working,
                      'The actual cancelled metadata worker did not settle.')
        criterion('cancelled_genuine_review_no_grant', active.result() is hold.result
                  and type(hold.result) is metadata.MetadataPlan and cancelled.plan is None
                  and cancelled.result is None and not (exports / 'native-cancelled').exists()
                  and not cancelled.buttons['export'].IsEnabled() and unchanged())
        yield from close_view(cancelled)

        closed = yield from prepare('native-closed-export')
        acknowledge(closed)
        hold.ready.clear()
        hold.release.clear()
        hold.result = None
        hold.mode = 'export'
        press(closed.buttons['export'])
        yield waiting(hold.ready.is_set, 'The genuine committed metadata result did not reach its hold.')
        active = futures[-1]
        committed = hold.result
        check('actual completed export is durable before closing its observer',
              complete(committed) and not active.done() and closed.session.busy)
        native_id = closed._native_id
        press(closed.buttons['close'])
        yield waiting(lambda: closed.session.close_requested and closed.session.cancel.is_set(),
                      'Actual metadata Close did not request its own cancellation.')
        check('actual Close retains the pending real worker and native peer',
              closed.session.busy and not active.done() and bool(closed.dialog)
              and state.deaths.count(native_id) == 0 and frame.executor is desktop_executor)
        hold.release.set()
        yield waiting(lambda: active.done() and not frame.working and state.returned
                      and not closed.dialog and state.deaths.count(native_id) == 1,
                      'The committed metadata worker and requested native close did not settle.')
        criterion('closed_observer_committed_export', active.result() is committed
                  and complete(committed) and closed.session.closed and unchanged())

        dead = yield from prepare('native-deleted-export')
        acknowledge(dead)
        hold.ready.clear()
        hold.release.clear()
        hold.result = None
        hold.mode = 'export'
        before_callbacks = len(callbacks)
        press(dead.buttons['export'])
        yield waiting(hold.ready.is_set, 'The second genuine committed metadata result did not reach its hold.')
        active = futures[-1]
        committed = hold.result
        native_id = dead._native_id
        dead.dialog.Destroy()
        check('direct destruction synchronously withdraws metadata authority',
              dead._withdrawn and dead.session.closed and dead.session.cancel.is_set()
              and not active.done() and complete(committed))
        yield waiting(lambda: state.returned and not dead.dialog
                      and state.deaths.count(native_id) == 1,
                      'The actual metadata native peer did not die before worker release.')
        check('native death retains the accepted Desktop future',
              frame.working and not active.done() and frame.executor is desktop_executor)
        hold.release.set()
        yield waiting(lambda: active.done() and not frame.working
                      and len(callbacks) > before_callbacks,
                      'The real metadata worker and captured callback did not settle after native death.')
        criterion('native_death_committed_export', active.result() is committed
                  and complete(committed) and not dead.dialog and dead._withdrawn and unchanged())
        delivered = []
        def replay():
            for action, args, kwargs in tuple(callbacks[before_callbacks:]):
                action(*args, **kwargs)
            dead.dialog.Destroy()
            delivered.append(True)
        wx.CallAfter(replay)
        yield waiting(lambda: delivered == [True], 'The real withdrawn metadata callback replay did not return.')
        criterion('genuine_late_callbacks_withdrawn', state.deaths.count(native_id) == 1
                  and not dead.dialog and len(published) == 3 and complete(committed))
        criterion('current_resource_cleanup', all(future.done() for future in futures)
                  and all(view.session.closed for view in views)
                  and len(state.deaths) == len(views) == 4
                  and all(state.deaths.count(view._native_id) == 1 for view in views)
                  and not service._broker.snapshot()['leases']
                  and all(not view.service._broker.snapshot()['leases'] for view in views)
                  and not list(exports.glob('.media-metadata-*')) and unchanged())
        state.finished = True

    sequence = scenario()
    timer = wx.Timer(gui)
    def drive(event=None):
        if state.entered or state.finished:
            return
        state.entered = True
        try:
            if monotonic() - state.started > 270:
                raise TimeoutError('The current metadata native scenario exceeded its finite bound.')
            if state.waiting is not None:
                predicate, state.description, deadline = state.waiting
                if not predicate():
                    if monotonic() > deadline:
                        raise TimeoutError(state.description)
                    return
                state.waiting = None
            try:
                state.waiting = next(sequence)
            except StopIteration:
                if not state.finished:
                    raise AssertionError('Native metadata controls ended before every criterion.')
                timer.Stop()
                gui.ExitMainLoop()
        except (Exception, KeyboardInterrupt):
            status = ''
            if state.view is not None and state.view.dialog:
                status = state.view.status.GetValue()[:1500]
            failed(traceback.format_exc() + '\nWaiting: ' + state.description + '\nStatus: ' + status)
            timer.Stop()
            hold.release.set()
            abort.request()
        finally:
            state.entered = False

    gui.Bind(wx.EVT_TIMER, drive, timer)
    successful = False
    try:
        timer.Start(30)
        gui.MainLoop()
        if errors or not state.finished:
            raise RuntimeError('Native metadata acceptance failed; see retained records.')
        criterion('bindings_before_after', helpers.source_bindings(project, source_commit, *modules) == identities
                  and {str(path): sha256(path.read_bytes()).hexdigest() for path in scripts} == script_hashes
                  and {str(path): sha256(path.read_bytes()).hexdigest()
                       for path in (selected_ffmpeg, selected_probe)} == processor_identity)
        successful = True
    finally:
        timer.Stop()
        timer.SetOwner(None)
        abort.stop()
        hold.release.set()
        media_conversion.MediaConversionService.review_metadata = original_review
        media_conversion.MediaConversionService.publish_metadata = original_publish
        metadata_ui.MediaMetadataDialog = original_factory
        wx.CallAfter = original_call_after
        for view in views:
            view._withdraw()
        if frame:
            frame._closing = True
            frame.cancel_event.set()
        desktop_executor.shutdown(wait=True, cancel_futures=False)
        close_search = getattr(library, 'close_search', None)
        if close_search is not None and not close_search():
            raise RuntimeError('The actual metadata library search owner has not confirmed closure.')
        if frame:
            frame.operation_progress.close()
            frame.Destroy()
        gui.Yield()
        if successful:
            shutil.rmtree(root)
        else:
            print('RETAINED_FAILED_NATIVE_FIXTURE ' + str(root), file=sys.stderr, flush=True)
    print(json.dumps({'result': 'PASS', 'source_commit': source_commit,
        'mode': 'source', 'ui_language': ui_language, 'application_build': 'NOT_RUN',
        'application_installed': False, 'checks': criteria, 'native_key_checks': len(checks),
        'actual_native_metadata': 'PASS', 'current_service': 'PASS',
        'exact_packet_hashes': 'PASS', 'source_preserved': 'PASS',
        'source_identity': identities, 'script_identity': script_hashes,
        'processor_identity': processor_identity,
        'physical_audio': 'NOT_RUN', 'native_file_picker': 'NOT_RUN', 'NVDA': 'NOT_RUN',
        'controlled_seams': ['authored audio, chapter metadata and cover pixels',
                            'hold after genuine review and committed export results']},
        ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
