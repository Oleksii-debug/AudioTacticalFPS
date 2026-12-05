"""Probe fixtures and native-input failure boundaries, not NVDA acceptance.

No synthesizer, window, keyboard, executable, or audio device runs here. Actual
speech and nonzero endpoint PCM remain separate Windows acceptance requirements.
"""
from configparser import ConfigParser
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from carr_library.audio import capture_process
from carr_library.ui.reader_labels import reader_translator


ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reader = load("nvda_native_fixture_reader", "scripts/windows_nvda_reader_smoke.py")
research = load("nvda_native_fixture_research", "tests/ui/native_nvda_research_smoke.py")


class SourceFixtureTests(unittest.TestCase):
    def test_marker_retains_all_uuid_nibbles_without_letter_digit_boundaries(self):
        value = "0123456789abcdef0123456789abcdef"
        with patch.object(reader, "uuid4", return_value=SimpleNamespace(hex=value)):
            nonce, first, second, source = reader.reader_source_fixture()
        self.assertEqual(nonce, "ghijklmnopabcdefghijklmnopabcdef")
        self.assertEqual(len(set(nonce)), 16)
        self.assertEqual(first, "First exact source " + nonce)
        self.assertEqual(second, "Second exact source " + nonce)
        self.assertEqual(source.split("\f"),
                         [first + ". Україна.", second + ". Slovenská citácia."])

    def test_each_fixture_requests_a_new_full_nonce(self):
        with patch.object(reader, "uuid4", side_effect=[
                SimpleNamespace(hex="a" * 32), SimpleNamespace(hex="b" * 32)]) as fresh:
            first = reader.reader_source_fixture()
            second = reader.reader_source_fixture()
        self.assertEqual(fresh.call_count, 2)
        self.assertNotEqual(first, second)
        self.assertTrue(all(nonce.isalpha() and nonce.islower() and len(nonce) == 32
                            for nonce in (first[0], second[0])))

    def test_independent_names_match_the_explicit_product_locale(self):
        from carr_library.ui import keyboard_settings, reading_shortcuts

        translate = reader_translator(SimpleNamespace(ui_language=reader.READER_LANGUAGE))
        messages = dict(source="Full source page or text segment",
                        location="Current source location and verification status")
        self.assertEqual(reader.READER_LANGUAGE, "uk")
        for key, message in messages.items():
            with self.subTest(control=key):
                self.assertEqual(reader.READER_NAMES[key], translate(message))
                self.assertNotEqual(reader.READER_NAMES[key], message)

        # The real Reader installs its keyboard adapter after creating the
        # buttons. Its effective command name supersedes the initial label.
        initial = translate("Previous source location")
        self.assertEqual(initial, "Попереднє місце в джерелі")
        button = SimpleNamespace(name=initial, label=initial)
        button.GetName = lambda: button.name
        button.SetName = lambda value: setattr(button, "name", value)
        button.SetLabel = lambda value: setattr(button, "label", value)
        manager = keyboard_settings.KeyboardManager(
            SimpleNamespace(ui_language=reader.READER_LANGUAGE))
        adapter = reading_shortcuts.ReaderKeyboardAdapter.__new__(
            reading_shortcuts.ReaderKeyboardAdapter)
        adapter.manager = manager
        adapter.reader = SimpleNamespace(closed=False,
            dialog=SimpleNamespace(SetAcceleratorTable=Mock()),
            command_buttons={"reader.previous": (button, Mock())})
        adapter._disposed = False
        adapter._button_captions = {}
        adapter._ids = {command.command_id: index for index, command in
                        enumerate(manager.registry.commands("reader"), 1)}
        with patch.dict("sys.modules", wx=SimpleNamespace(AcceleratorTable=tuple)), \
             patch.object(reading_shortcuts, "accelerator_tuple",
                          side_effect=lambda shortcut, identity: (shortcut, 0, identity)):
            adapter.refresh()
        self.assertEqual(button.name, reader.READER_NAMES["previous"])
        self.assertEqual(button.label, reader.READER_PREVIOUS_NATIVE_NAME)
        self.assertNotEqual(button.name, initial)

    def test_native_previous_button_caption_and_verbalized_shortcut_are_bound_separately(self):
        name = reader.READER_PREVIOUS_NATIVE_NAME
        self.assertEqual(name, "Попередня позиція джерела (Ctrl+PageUp)")
        focus = dict(process_id=17, hwnd=0x100000001, role="BUTTON", name=name,
                     states=["FOCUSABLE", "FOCUSED"])
        event = dict(kind="focus", sequence=9, nvda_pid=19, target_pid=17, focus=focus)
        args = dict(nvda_pid=19, hwnd=focus["hwnd"], name=name)
        self.assertIs(reader.owned_button_event([event], 8, 17, kind="focus", **args), event)
        speech = dict(event, kind="speech", sequence=10,
                      text=["Попередня позиція джерела (Ctrl плюс Page Up)  ", "button  "])
        self.assertIs(reader.spoken([speech], 8, 17,
                                    text=reader.READER_NAMES["previous"], name=name), speech)
        self.assertIs(reader.owned_button_event([speech], 8, 17, kind="speech", **args), speech)
        self.assertIsNone(reader.owned_button_event([speech], 8, 17, kind="focus", **args))
        for changed in ({**event, "sequence": 8}, {**event, "nvda_pid": 20},
                        {**event, "target_pid": 18}, {**event, "focus": None}):
            with self.subTest(event=changed):
                self.assertIsNone(reader.owned_button_event([changed], 8, 17, kind="focus", **args))
        for field, value in (("process_id", 18), ("hwnd", 1), ("role", "STATICTEXT"),
                             ("name", reader.READER_NAMES["previous"]),
                             ("name", "Попередня позиція джерела (Ctrl+PageDown)"),
                             ("states", ["FOCUSABLE"]), ("states", ["FOCUSED"]),
                             ("states", ["FOCUSABLE", "FOCUSED", "UNAVAILABLE"]),
                             ("states", "FOCUSED FOCUSABLE")):
            with self.subTest(field=field, value=value):
                altered = dict(event, focus={**focus, field: value})
                self.assertIsNone(reader.owned_button_event([altered], 8, 17, kind="focus", **args))

    def test_queued_speech_still_requires_owned_fresh_exact_source_and_locale(self):
        _, first, _, _ = reader.reader_source_fixture()
        name = reader.READER_NAMES["source"]
        row = dict(kind="speech", sequence=9, target_pid=17,
                   focus=dict(process_id=17, name=name), text=[first])
        self.assertIs(reader.spoken([row], 8, 17, text=first, name=name), row)
        for changed in (
                {**row, "sequence": 8}, {**row, "target_pid": 18},
                {**row, "focus": dict(process_id=18, name=name)},
                {**row, "focus": dict(process_id=17, name="Full source page or text segment")},
                {**row, "text": [first[:-1] + "z"]}):
            with self.subTest(row=changed):
                self.assertIsNone(reader.spoken([changed], 8, 17, text=first, name=name))

    def test_provider_equality_preserves_every_source_character_except_native_crlf(self):
        _, _, _, source = reader.reader_source_fixture()
        self.assertTrue(reader.native_text_matches(source + "\r\n", source + "\n"))
        self.assertFalse(reader.native_text_matches(source.replace("Україна", "Украина"), source))
        self.assertFalse(reader.native_text_matches(source.replace("\f", "\n"), source))
        self.assertFalse(reader.native_text_matches(source + " ", source))

    def test_library_name_must_belong_to_exact_owned_focused_combo_provider(self):
        name = reader.READER_NAMES['library']
        focus = dict(process_id=17, hwnd=0x100000001, role='COMBOBOX', name=name,
                     value='Original library {literal} &', states=['COLLAPSED', 'FOCUSABLE', 'FOCUSED'])
        row = dict(kind='focus', sequence=9, target_pid=17, focus=focus)
        args = dict(hwnd=focus['hwnd'], name=name, value=focus['value'])
        self.assertIs(reader.owned_choice_focus([row], 8, 17, **args), row)
        for changed in ({**row, 'kind': 'speech'}, {**row, 'sequence': 8},
                        {**row, 'target_pid': 18}, {**row, 'focus': None}):
            with self.subTest(row=changed):
                self.assertIsNone(reader.owned_choice_focus([changed], 8, 17, **args))
        for field, value in (('process_id', 18), ('hwnd', 1), ('role', 'STATICTEXT'),
                             ('name', 'Citation processor attribution'), ('value', 'Other library'),
                             ('states', ['FOCUSABLE', 'COLLAPSED']),
                             ('states', ['FOCUSED', 'FOCUSABLE', 'COLLAPSED', 'UNAVAILABLE']),
                             ('states', 'FOCUSED FOCUSABLE COLLAPSED')):
            with self.subTest(field=field, value=value):
                self.assertIsNone(reader.owned_choice_focus(
                    [{**row, 'focus': {**focus, field: value}}], 8, 17, **args))


class PrivateVoiceTests(unittest.TestCase):
    def test_reader_profiles_explicitly_select_each_bundled_voice(self):
        for voice in ("en", "uk"):
            with self.subTest(voice=voice), TemporaryDirectory() as temporary:
                root = Path(temporary)
                profile, _, _ = reader.isolated_profile(root, root / "events", voice=voice)
                config = ConfigParser()
                config.read(profile / "nvda.ini", encoding="utf-8")
                self.assertEqual(config.get("[espeak]", "voice"), voice)
                self.assertEqual(config.get("speech", "synth"), "espeak")
                self.assertFalse(config.getboolean("general", "saveConfigurationOnExit"))

    def test_reader_refuses_unsupported_voice_before_creating_profile(self):
        for voice in ("en-gb", "default", "uk\nvolume = 0", True):
            with self.subTest(voice=voice), TemporaryDirectory() as temporary:
                root = Path(temporary)
                with self.assertRaisesRegex(AssertionError, "exact bundled eSpeak voice"):
                    reader.isolated_profile(root, root / "events", voice=voice)
                self.assertEqual(list(root.iterdir()), [])

    def test_reader_ready_requires_actual_voice_in_addition_to_original_identity(self):
        with TemporaryDirectory() as temporary:
            profile = Path(temporary)
            observer = profile / "observer.py"
            row = dict(kind="ready", nvda_pid=71, target_pid=72, version=reader.VERSION,
                       synthesizer="espeak", config_path=str(profile),
                       observer_path=str(observer), voice="uk")
            args = dict(pid=71, target_pid=72, profile=profile, observer=observer, voice="uk")
            reader.validate_ready(row, **args)
            for value in (None, "en", "uk-UA", 1):
                with self.subTest(voice=value), self.assertRaisesRegex(AssertionError, "voice"):
                    reader.validate_ready({**row, "voice": value}, **args)
            for key, value in (("nvda_pid", 73), ("target_pid", 73), ("version", "latest"),
                               ("synthesizer", "silence"), ("config_path", str(profile / "other"))):
                with self.subTest(identity=key), self.assertRaises(AssertionError):
                    reader.validate_ready({**row, key: value}, **args)

    def test_research_invalid_voice_or_driver_is_refused_before_any_process_or_write(self):
        for synth, voice in (("espeak", "en-gb"), ("espeak", "uk\nvolume = 0"),
                             ("silence", "uk"), ("oneCore", "en")):
            with self.subTest(synth=synth, voice=voice), TemporaryDirectory() as temporary:
                root = Path(temporary)
                with patch.object(research.subprocess, "run") as running, \
                     patch.object(capture_process, "start_owned_process") as launch, \
                     self.assertRaisesRegex(ValueError, "exact bundled eSpeak voice"):
                    research.start_nvda(root, root / "profile", root / "log", synth, voice=voice)
                running.assert_not_called()
                launch.assert_not_called()
                self.assertEqual(list(root.iterdir()), [])

    def test_research_profile_voice_precedes_launch_and_is_read_from_actual_observer(self):
        for voice in ("en", "uk"):
            with self.subTest(voice=voice), TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / "nvda.exe").write_bytes(b"Non-executable fixture; never run")
                profile = root / "profile"
                process = SimpleNamespace(pid=81, poll=lambda: None)
                observer = profile / "scratchpad/globalPlugins/resonanceAcceptance.py"
                ready = dict(kind="ready", nvda_version=research.NVDA_VERSION, pid=81,
                             executable_path=str(root / "nvda.exe"), config_path=str(profile),
                             observer_path=str(observer), synth="espeak", voice=voice)

                def launch(command, **kwargs):
                    config = ConfigParser()
                    config.read(profile / "nvda.ini", encoding="utf-8")
                    self.assertEqual(config.get("[espeak]", "voice"), voice)
                    self.assertEqual(config.get("speech", "synth"), "espeak")
                    self.assertIn("--config-path=" + str(profile), command)
                    return process

                with patch.object(research.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                     patch.object(capture_process, "start_owned_process", side_effect=launch), \
                     patch.object(capture_process, "stop_owned_process") as stop:
                    actual, _, receipt = research.start_nvda(root, profile, root / "log", "espeak",
                                                            voice=voice, event_reader=lambda _: [ready])
                self.assertIs(actual, process)
                self.assertIs(receipt, ready)
                stop.assert_not_called()

    def test_research_wrong_or_missing_voice_settles_only_owned_family(self):
        for voice in (None, "en", True):
            with self.subTest(observed_voice=voice), TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / "nvda.exe").write_bytes(b"Non-executable fixture; never run")
                profile = root / "profile"
                process = SimpleNamespace(pid=81, poll=lambda: None)
                ready = dict(kind="ready", nvda_version=research.NVDA_VERSION, pid=81,
                             executable_path=str(root / "nvda.exe"), config_path=str(profile),
                             observer_path=str(profile / "scratchpad/globalPlugins/resonanceAcceptance.py"),
                             synth="espeak")
                if voice is not None:
                    ready["voice"] = voice
                with patch.object(research.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                     patch.object(capture_process, "start_owned_process", return_value=process), \
                     patch.object(capture_process, "stop_owned_process", side_effect=OSError("settlement failure")) as stop, \
                     self.assertRaisesRegex(RuntimeError, "private eSpeak voice") as caught:
                    research.start_nvda(root, profile, root / "log", "espeak", voice="uk",
                                        event_reader=lambda _: [ready])
                stop.assert_called_once_with(process)
                self.assertIn("settlement failure", " ".join(caught.exception.__notes__))


class NativeQuotationFixtureTests(unittest.TestCase):
    def test_native_short_result_and_verified_copy_are_bound_to_actual_search_options(self):
        from carr_library.application import LibraryApp
        from carr_library.search.federated import FederatedSearch
        from carr_library.ui.federated_search import SearchOptions

        with TemporaryDirectory() as temporary:
            library = LibraryApp(Path(temporary) / 'library')
            workspace = library.create_workspace('Native quotation fixture')
            imported = library.add_text(workspace, 'Source title', research.RAW_SOURCE,
                                        authors=('Source author',), language='en')
            match_hit, = library.search(workspace, 'Railway')
            expected = research.expected_short_quotation(library, workspace, imported)
            self.assertEqual(expected.quote, research.QUOTE)
            self.assertEqual(match_hit.quote, 'Railway')
            self.assertNotEqual(match_hit.quote, expected.quote)
            self.assertIn(match_hit.quote, expected.quote)
            options = SearchOptions((workspace,), 'Railway')
            service = FederatedSearch(library)
            session = service.search(options.workspaces, options.query,
                                     mode=options.mode, result_mode=options.result_mode)
            actual, = session.hits
            self.assertEqual(actual.result.quote, expected.quote)
            self.assertEqual(actual.result.revision, imported['id'])
            self.assertEqual(service.copy(actual, 'quote'), research.QUOTE)


class OwnedSpeechProgressTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.rows = []

    def event(self, sequence, text='Real metadata', kind='synth_speech', **changes):
        row = dict(sequence=sequence, pid=81, synth='espeak', kind=kind,
                   focus=dict(process_id=17), text=text)
        row.update(changes)
        return row

    def waiter(self, after=0):
        return research.OwnedSpeechWait(lambda: self.rows, after=after, nvda_pid=81,
            target_pid=17, synth='espeak', kind='synth_speech', required=[research.QUOTE],
            label='exact source quotation', deadline=180, clock=lambda: self.now)

    def test_real_owned_synth_progress_can_reach_later_exact_text_without_longer_idle_allowance(self):
        waiting = self.waiter()
        self.now = 11
        self.rows.append(self.event(1))
        self.assertFalse(waiting())
        self.now = 22
        self.rows.append(self.event(2, kind='synth_done'))
        self.assertFalse(waiting())
        self.now = 33
        self.rows.append(self.event(3, research.QUOTE))
        self.assertTrue(waiting())
        self.assertEqual([row['sequence'] for row in waiting.rows], [1, 3])

    def test_replayed_unchanged_delivery_does_not_extend_twelve_second_inactivity(self):
        waiting = self.waiter()
        self.rows.append(self.event(1))
        self.assertFalse(waiting())
        self.now = 11.9
        self.assertFalse(waiting())
        self.now = 12
        with self.assertRaisesRegex(TimeoutError, 'no owned progress for 12 seconds'):
            waiting()

    def test_generated_quote_alone_cannot_qualify_or_keep_the_actual_synth_wait_alive(self):
        waiting = self.waiter()
        self.now = 11
        self.rows.append(self.event(1, research.QUOTE, kind='generated_speech'))
        self.assertFalse(waiting())
        self.now = 12
        with self.assertRaisesRegex(TimeoutError, 'no owned progress'):
            waiting()

    def test_foreign_process_focus_driver_and_unowned_completions_cannot_renew_or_pass(self):
        for change in (dict(pid=82), dict(focus=dict(process_id=18)), dict(synth='silence'),
                       dict(kind='synth_done'), dict(focus=None)):
            with self.subTest(change=change):
                self.now, self.rows = 0, []
                waiting = self.waiter()
                self.now = 11
                self.rows.append(self.event(1, research.QUOTE, **change))
                self.assertFalse(waiting())
                self.now = 12
                with self.assertRaisesRegex(TimeoutError, 'no owned progress'):
                    waiting()

    def test_exact_quote_before_phase_marker_cannot_satisfy_new_native_reading(self):
        self.rows.append(self.event(1, research.QUOTE))
        waiting = self.waiter(after=1)
        self.assertFalse(waiting())
        self.now = 11
        self.rows.append(self.event(2))
        self.assertFalse(waiting())
        self.now = 13
        self.rows.append(self.event(3, research.QUOTE))
        self.assertTrue(waiting())
        self.assertEqual([row['sequence'] for row in waiting.rows], [2, 3])

    def test_intervening_foreign_delivery_withdraws_completion_progress_eligibility(self):
        for change in (dict(focus=dict(process_id=18)), dict(synth='silence'), dict(focus=None)):
            with self.subTest(change=change):
                self.now, self.rows = 0, [self.event(1)]
                waiting = self.waiter()
                self.assertFalse(waiting())
                self.now = 11
                self.rows.append(self.event(2, **change))
                self.assertFalse(waiting())
                self.now = 11.5
                self.rows.append(self.event(3, kind='synth_done'))
                self.assertFalse(waiting())
                self.now = 12
                with self.assertRaisesRegex(TimeoutError, 'no owned progress'):
                    waiting()

    def test_one_owned_delivery_cannot_authorize_repeated_fresh_completions(self):
        waiting = self.waiter()
        self.rows.append(self.event(1))
        self.assertFalse(waiting())
        self.now = 10
        self.rows.append(self.event(2, kind='synth_done'))
        self.assertFalse(waiting())
        self.now = 21
        self.rows.append(self.event(3, kind='synth_done'))
        self.assertFalse(waiting())
        self.now = 22
        with self.assertRaisesRegex(TimeoutError, 'no owned progress'):
            waiting()

    def test_progress_never_extends_the_original_absolute_native_deadline(self):
        waiting = self.waiter()
        for sequence in range(1, 18):
            self.now = sequence * 10
            self.rows.append(self.event(sequence))
            self.assertFalse(waiting())
        self.now = 180
        self.rows.append(self.event(18, research.QUOTE))
        with self.assertRaisesRegex(TimeoutError, 'absolute deadline'):
            waiting()

    def test_changed_or_partial_text_still_cannot_satisfy_exact_quotation(self):
        waiting = self.waiter()
        self.rows = [self.event(1, research.QUOTE[:-1]), self.event(2, 'Unrelated source')]
        self.assertFalse(waiting())
        self.now = 12
        with self.assertRaisesRegex(TimeoutError, 'no owned progress'):
            waiting()


class NativeSayAllTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.simulator = SimpleNamespace(**{
            name: Mock(side_effect=lambda key, name=name: self.events.append((name, key)) or True)
            for name in ("KeyDown", "KeyUp")})
        self.foreground = Mock(side_effect=lambda: self.events.append(("foreground", None)))
        self.actions = []
        self.chord = research.NativeKeyChord(self.simulator, (45, 40), self.foreground, self.actions)

    def send(self):
        for _ in range(5):
            if self.chord():
                return
        self.fail("Native gesture did not settle after its four edges and observation tick")

    def test_native_modifier_and_down_are_sent_only_between_owned_foreground_checks(self):
        self.send()
        self.assertEqual(self.events, [("foreground", None), ("KeyDown", 45),
                                       ("foreground", None), ("KeyDown", 40),
                                       ("foreground", None), ("KeyUp", 40),
                                       ("foreground", None), ("KeyUp", 45), ("foreground", None)])
        self.assertEqual([row["tick"] for row in self.actions], [1, 2, 3, 4])
        self.assertTrue(all(row["wx_accepted"] and not row["cleanup"] for row in self.actions))
        self.assertEqual(self.chord.held, [])

    def test_native_reinjection_cannot_hide_a_same_tick_modifier_release(self):
        latest_injection = [-1]
        ignored = []
        down, up = self.simulator.KeyDown.side_effect, self.simulator.KeyUp.side_effect

        def inject(key):
            if key == 40:
                latest_injection[0] = self.chord.tick
            return down(key)

        def release(key):
            if self.chord.tick == latest_injection[0]:
                ignored.append(key)
            return up(key)

        self.simulator.KeyDown.side_effect = inject
        self.simulator.KeyUp.side_effect = release
        self.send()
        self.assertEqual(ignored, [])

    def test_foreign_foreground_receives_no_keys(self):
        primary = RuntimeError("Another process owns foreground")
        self.foreground.side_effect = primary
        with self.assertRaises(RuntimeError) as caught:
            self.send()
        self.assertIs(caught.exception, primary)
        for call in vars(self.simulator).values():
            call.assert_not_called()

    def test_foreground_loss_after_modifier_still_releases_without_sending_command(self):
        primary = RuntimeError("Focus changed while modifier was down")
        self.foreground.side_effect = [None, primary]
        with self.assertRaises(RuntimeError) as caught:
            self.send()
        self.assertIs(caught.exception, primary)
        self.simulator.KeyDown.assert_called_once_with(45)
        self.simulator.KeyUp.assert_called_once_with(45)

    def test_rejected_modifier_is_failure_and_release_is_still_attempted(self):
        self.simulator.KeyDown.side_effect = None
        self.simulator.KeyDown.return_value = False
        with self.assertRaisesRegex(RuntimeError, "key down edge"):
            self.send()
        self.simulator.KeyDown.assert_called_once_with(45)
        self.simulator.KeyUp.assert_called_once_with(45)

    def test_rejected_command_is_failure_and_modifier_is_released(self):
        self.simulator.KeyDown.side_effect = [True, False]
        with self.assertRaisesRegex(RuntimeError, "key down edge"):
            self.send()
        self.assertEqual([call.args for call in self.simulator.KeyUp.call_args_list], [(40,), (45,)])

    def test_rejected_release_after_success_is_not_reported_as_success(self):
        self.simulator.KeyUp.side_effect = None
        self.simulator.KeyUp.return_value = False
        with self.assertRaisesRegex(RuntimeError, "key up edge") as caught:
            self.send()
        self.assertEqual(self.simulator.KeyDown.call_count, 2)
        self.assertEqual([call.args for call in self.simulator.KeyUp.call_args_list],
                         [(40,), (40,), (45,)])
        self.assertTrue(caught.exception.__notes__)

    def test_primary_interrupt_survives_failed_modifier_release(self):
        primary = KeyboardInterrupt("Original Stop during native send")
        self.simulator.KeyDown.side_effect = [True, primary]
        self.simulator.KeyUp.side_effect = OSError("Native release failed")
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.send()
        self.assertIs(caught.exception, primary)
        self.assertIn("Native release failed", " ".join(primary.__notes__))

    def test_explicit_close_releases_only_attempted_keys_and_never_resumes_gesture(self):
        self.assertFalse(self.chord())
        self.chord.close()
        self.simulator.KeyUp.assert_called_once_with(45)
        with self.assertRaisesRegex(RuntimeError, "already closed"):
            self.chord()
        self.simulator.KeyDown.assert_called_once_with(45)
        self.simulator.KeyUp.assert_called_once_with(45)


class ModalFailureTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        events = self.events

        class Dialog:
            def __init__(self, modal=True):
                self.modal = modal
                self.ended = []

            def IsModal(self):
                return self.modal

            def EndModal(self, value):
                self.ended.append(value)
                self.modal = False
                events.append("modal ended")

        self.dialog = Dialog()
        self.nonmodal = Dialog(False)
        self.frame = SimpleNamespace(EndModal=Mock())
        self.queued = []
        self.wx = SimpleNamespace(Dialog=Dialog, ID_CANCEL=5101,
                                  GetTopLevelWindows=lambda: [self.frame, self.nonmodal, self.dialog],
                                  CallAfter=lambda action: self.queued.append(action))
        self.gui = SimpleNamespace(ExitMainLoop=Mock(side_effect=lambda: events.append("outer exited")))
        def schedule_outer_exit():
            events.append("outer scheduled")
            self.queued.append(self.gui.ExitMainLoop)
        self.outer = SimpleNamespace(ScheduleExit=Mock(side_effect=schedule_outer_exit))
        self.gui.GetMainLoop = Mock(return_value=self.outer)
        self.timers = [SimpleNamespace(Stop=Mock(side_effect=lambda: events.append("timer stopped")))
                       for _ in range(2)]
        self.failures = []

    def fail(self, reason="Original failed native speech assertion"):
        research.fail_native_sequence(self.wx, self.gui, self.timers, self.failures, reason)

    def test_failure_unwinds_owned_modal_before_queued_outer_exit(self):
        self.fail()
        self.assertEqual(self.failures, ["Original failed native speech assertion"])
        self.assertEqual(self.events, ["timer stopped", "timer stopped", "outer scheduled", "modal ended"])
        self.gui.ExitMainLoop.assert_not_called()
        self.gui.GetMainLoop.assert_called_once()
        self.outer.ScheduleExit.assert_called_once()
        self.assertEqual(self.dialog.ended, [5101])
        self.assertEqual(self.nonmodal.ended, [])
        self.frame.EndModal.assert_not_called()
        self.assertEqual(self.queued, [self.gui.ExitMainLoop])
        self.queued.pop()()
        self.assertEqual(self.events[-1], "outer exited")

    def test_cleanup_errors_preserve_first_failure_and_still_queue_outer_exit(self):
        self.timers[0].Stop.side_effect = RuntimeError("timer failure")
        self.dialog.EndModal = Mock(side_effect=RuntimeError("modal failure"))
        self.fail()
        self.assertEqual(self.failures[0], "Original failed native speech assertion")
        self.assertIn("timer failure", self.failures[1])
        self.assertIn("modal failure", self.failures[2])
        self.timers[1].Stop.assert_called_once()
        self.assertEqual(self.queued, [self.gui.ExitMainLoop])

    def test_repeated_watchdog_cannot_replace_primary_or_schedule_second_exit(self):
        self.fail("Original exact quotation failure")
        self.fail("Later watchdog timeout")
        self.assertEqual(self.failures, ["Original exact quotation failure"])
        self.assertEqual(len(self.queued), 1)
        for timer in self.timers:
            timer.Stop.assert_called_once()

    def test_watchdog_releases_pending_owned_modifier_before_modal_shutdown(self):
        keys = SimpleNamespace(close=Mock(side_effect=lambda: self.events.append("keys released")))
        research.fail_native_sequence(self.wx, self.gui, self.timers, self.failures,
                                      "Original timeout", owned_keys=keys)
        self.assertEqual(self.events, ["timer stopped", "timer stopped", "keys released",
                                       "outer scheduled", "modal ended"])
        self.assertEqual(self.failures, ["Original timeout"])
        self.assertEqual(self.queued, [self.gui.ExitMainLoop])

    def test_key_cleanup_failure_cannot_mask_primary_or_prevent_modal_exit(self):
        keys = SimpleNamespace(close=Mock(side_effect=RuntimeError("release failure")))
        research.fail_native_sequence(self.wx, self.gui, self.timers, self.failures,
                                      "Original timeout", owned_keys=keys)
        self.assertEqual(self.failures[0], "Original timeout")
        self.assertIn("release failure", self.failures[1])
        self.assertEqual(self.dialog.ended, [5101])
        self.assertEqual(self.queued, [self.gui.ExitMainLoop])

    def test_outer_loop_cleanup_failure_preserves_primary_and_still_closes_modals(self):
        self.outer.ScheduleExit.side_effect = RuntimeError("outer schedule failure")
        self.fail()
        self.assertEqual(self.failures[0], "Original failed native speech assertion")
        self.assertIn("outer schedule failure", self.failures[1])
        self.assertEqual(self.dialog.ended, [5101])
        self.gui.ExitMainLoop.assert_not_called()


if __name__ == "__main__":
    unittest.main()
