"""Receipt rejection and real storage boundaries for the separate native lane.

These source cases deliberately do not claim Windows, input or NVDA acceptance.
"""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace


SCRIPT = Path(__file__).with_name('native_application_recovery_smoke.py')
SPEC = importlib.util.spec_from_file_location('application_recovery_contract', SCRIPT)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


class PhaseEvidence(unittest.TestCase):
    def evidence(self, phase='save-crash'):
        event = dict(kind='synth_speech', sequence=4, pid=80, synth='espeak',
                     text=probe.RECOVERY_NOTE, focus={'process_id': 90})
        row = dict(phase=phase, product_pid=90, source_commit='a' * 40,
                   status='READY_FOR_ABRUPT_EXIT' if phase == 'save-crash' else 'PASS',
                   failures=[], keyboard_events=[{'key': 83}], ordinary_close=True,
                   abrupt_exit=dict(code=73, frame_shown=True, close_handlers_run=False, pending_draft=True),
                   speech_assertions=[dict(sequences=[4], actual_text=[probe.RECOVERY_NOTE],
                                           required_text=[probe.RECOVERY_NOTE])])
        return row, [event]

    def check_receipt(self, row, events, phase='save-crash', exit_code=73):
        probe.validate_phase(row, phase=phase, pid=90, exit_code=exit_code,
                             source_commit='a' * 40, events=events, nvda_pid=80)

    def test_exact_application_death_receipt_and_fresh_normal_reopen(self):
        self.check_receipt(*self.evidence())
        self.check_receipt(*self.evidence('reopen'), phase='reopen', exit_code=0)

    def test_refuses_partial_or_wrong_application_death(self):
        changes = [dict(status='PASS'), dict(status='FAIL'), dict(phase='restore'),
                   dict(product_pid=91), dict(source_commit='b' * 40), dict(failures=['native error']),
                   dict(keyboard_events=[]), dict(speech_assertions=[]), dict(abrupt_exit={})]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(AssertionError):
                row, events = self.evidence()
                row.update(change)
                self.check_receipt(row, events)
        for code in (0, 1, -1073741819):
            with self.subTest(exit=code), self.assertRaises(AssertionError):
                self.check_receipt(*self.evidence(), exit_code=code)

    def test_refuses_other_process_reader_stale_text_and_duplicate_speech(self):
        for change in (dict(pid=81), dict(synth='silence'), dict(kind='generated_speech'),
                       dict(focus={'process_id': 91}), dict(text='A different draft')):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                row, events = self.evidence()
                events[0].update(change)
                self.check_receipt(row, events)
        row, events = self.evidence()
        with self.assertRaises(AssertionError):
            self.check_receipt(row, events + deepcopy(events))

    def test_new_process_must_finish_ordinary_close(self):
        row, events = self.evidence('restore')
        row['ordinary_close'] = False
        with self.assertRaises(AssertionError):
            self.check_receipt(row, events, phase='restore', exit_code=0)

    def test_abrupt_python_process_retains_exact_fsynced_phase_receipt(self):
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / 'receipt.json'
            child = """
import importlib.util, os
from pathlib import Path
import sys
spec = importlib.util.spec_from_file_location('phase', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.write_json(Path(sys.argv[2]), {'phase': 'before-exit', 'text': 'Український запис'})
os._exit(73)
"""
            done = subprocess.run([sys.executable, '-I', '-B', '-c', child, str(SCRIPT), str(target)],
                                  timeout=15, capture_output=True)
            self.assertEqual(done.returncode, 73, done.stderr.decode(errors='replace'))
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')),
                             {'phase': 'before-exit', 'text': 'Український запис'})
            self.assertEqual(list(Path(temporary).iterdir()), [target])


class RealDurability(unittest.TestCase):
    def test_parent_independently_rechecks_note_checkpoint_source_and_moved_authority(self):
        from carr_library.application import LibraryApp
        from carr_library.assistant import AssistantService
        from carr_library.evidence_drafts import EvidenceDrafts
        from carr_library.library_backup import restore_backup
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            data = probe.fixture(root)
            app = LibraryApp(Path(data['original_root']))
            with app.evidence_transaction(data['workspace']) as service:
                service.edit_note(data['topic'], data['evidence'], probe.SAVE_ALL_NOTE)
            row, = app.evidence(data['workspace'], data['topic'])
            draft = EvidenceDrafts(app.root).checkpoint(row, probe.RECOVERY_NOTE)
            self.assertTrue(probe.verify_durable(app.root, data, crashed=True)['checkpoint_present'])
            with self.assertRaises(AssertionError):
                probe.verify_durable(app.root, data, crashed=False)
            with app.evidence_transaction(data['workspace']) as service:
                service.edit_note(data['topic'], data['evidence'], probe.RECOVERY_NOTE)
            self.assertTrue(EvidenceDrafts(app.root).discard(draft))
            self.assertFalse(probe.verify_durable(app.root, data, crashed=False)['checkpoint_present'])
            backup = root / 'backup'
            checksum = app.backup(backup)
            app.root.rename(root / 'detached')
            shutil.rmtree(root / 'old-approved-output')
            recovered = restore_backup(backup, root / 'restored', checksum)
            result = probe.verify_durable(recovered, data, crashed=False)
            self.assertTrue(result['relocated'])
            self.assertEqual(result['old_permission_execution'], 'REFUSED')
            assistant = AssistantService(LibraryApp(recovered))
            self.assertEqual(sha256(assistant.store.path(data['assistant_job']).read_bytes()).hexdigest(),
                             data['assistant_sha256'])


class OwnedActorIdentity(unittest.TestCase):
    def owner(self, *, belongs=True, wait=0, code=73, launcher_code=73):
        class API:
            def IsProcessInJob(self, handle, job, value):
                value._obj.value = belongs
                return True
            def WaitForSingleObject(self, handle, milliseconds):
                return wait
            def GetExitCodeProcess(self, handle, value):
                value._obj.value = code
                return True
        return SimpleNamespace(pid=100, returncode=launcher_code, _job=200,
                               _members={100: 300, 101: 301}, _api=API())

    def test_virtualenv_redirector_is_separate_from_owned_gui_actor(self):
        value = probe.owned_actor_result(self.owner(), {'product_pid': 101, 'phase': 'save-crash'})
        self.assertEqual(value['product_pid'], 101)
        self.assertEqual(value['launcher_pid'], 100)
        self.assertEqual(value['exit_code'], 73)
        self.assertEqual(value['owned_family_pids'], [100, 101])

    def test_unobserved_foreign_live_or_wrongly_exited_actor_is_rejected(self):
        for kwargs in ({'belongs': False}, {'wait': 0x102}, {'code': 1}, {'launcher_code': 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(AssertionError):
                probe.owned_actor_result(self.owner(**kwargs), {'product_pid': 101, 'phase': 'save-crash'})
        for pid in (None, 102, True):
            with self.subTest(pid=pid), self.assertRaises(AssertionError):
                probe.owned_actor_result(self.owner(), {'product_pid': pid, 'phase': 'save-crash'})


class NativeChordOwnership(unittest.TestCase):
    def test_interrupted_chord_releases_only_attempted_keys(self):
        events = []
        simulator = SimpleNamespace(KeyDown=lambda key: events.append(('down', key)) or True,
                                    KeyUp=lambda key: events.append(('up', key)) or True)
        def wait(predicate, label):
            yield predicate, label, 1
        actions = []
        driver = probe.native_chord(simulator, (17, 18, 74), lambda: None, actions, wait)
        next(driver)
        self.assertEqual(events, [('down', 17)])
        next(driver)
        self.assertEqual(events, [('down', 17), ('down', 18)])
        driver.close()
        self.assertEqual(events, [('down', 17), ('down', 18), ('up', 18), ('up', 17)])
        self.assertTrue(all(row['cleanup'] for row in actions[-2:]))

    def test_foreground_loss_never_emits_the_unowned_next_key(self):
        events, calls = [], []
        simulator = SimpleNamespace(KeyDown=lambda key: events.append(('down', key)) or True,
                                    KeyUp=lambda key: events.append(('up', key)) or True)
        def wait(predicate, label):
            yield predicate, label, 1
        def guard():
            calls.append(True)
            if len(calls) > 1:
                raise RuntimeError('foreground moved')
        driver = probe.native_chord(simulator, (17, 18, 74), guard, [], wait)
        next(driver)
        with self.assertRaisesRegex(RuntimeError, 'foreground moved'):
            next(driver)
        self.assertEqual(events, [('down', 17), ('up', 17)])


if __name__ == '__main__':
    unittest.main()
