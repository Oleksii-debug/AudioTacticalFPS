"""Actual OCR-selector NVDA speech on owned, uninstalled Windows source.

Reuses the native OCR keyboard journey, the existing passive NVDA synthesizer
observer and the admitted runtime/render/cleanup helpers. No application is
built or installed. Physical listening, manual NVDA and OCR quality are separate.
Run only on disposable GitHub-hosted Windows with Python -I -B -X utf8.
"""
from argparse import ArgumentParser
import faulthandler
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback
from types import SimpleNamespace


CHECKOUT = Path(__file__).resolve().parents[1]
STAGE_TIMEOUT = 15
EXPECTED_STAGES = {(cycle, stage) for cycle in range(3)
                   for stage in ('automatic-focus', 'automatic-state')} | {
                       (0, 'use-focus'), (1, 'use-focus')}
EXPECTED_KEYS = [(0, 'toggle'), (0, 'accept'), (1, 'toggle'),
                 (1, 'accept'), (2, 'toggle'), (2, 'escape')]


def load_helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def matching_speech(rows, *, after, nvda_pid, target_pid, handle, name,
                    checked=None, require_focus=True, native_caption=None):
    """Require fresh owned focus, actual eSpeak input and a later synth finish.

    App labels supply only the expected value. A label or a focus event alone
    never counts as speech. Text-mode/generated/queued events do not qualify.
    NVDA's interface is explicitly English while the product and voice may be
    Ukrainian; checkbox state words therefore use the existing English runtime.
    """
    if (type(after) is not int or after < 0 or type(name) is not str or not name
            or any(type(value) is not int or value <= 0
                   for value in (nvda_pid, target_pid, handle))
            or (checked is not None and type(checked) is not bool)
            or (native_caption is not None and (type(native_caption) is not str or not native_caption))
            or type(require_focus) is not bool):
        raise ValueError('Explicit speech boundary, identity and expected state are required.')
    role = 'BUTTON' if checked is None else 'CHECKBOX'
    admitted_names = (name,) if native_caption is None else (name, native_caption)

    def owned_focus(value):
        if (type(value) is not dict or value.get('process_id') != target_pid
                or value.get('window_handle') != handle or value.get('name') not in admitted_names
                or value.get('role') != role or type(value.get('states')) is not list
                or any(type(state) is not str for state in value['states'])
                or 'FOCUSED' not in value['states']):
            return False
        return checked is None or ('CHECKED' in value['states']) is checked

    fresh = [row for row in rows if type(row) is dict
             and type(row.get('sequence')) is int and row['sequence'] > after]
    focus_sequence, speech = None, []
    for row in fresh:
        kind = row.get('kind')
        if row.get('pid') != nvda_pid:
            focus_sequence, speech = None, []
            continue
        if kind == 'observer_stopped':
            return None
        if kind == 'focus':
            focus_sequence = row['sequence'] if owned_focus(row) else None
            speech = []
            continue
        if kind == 'synth_speech':
            if (row.get('synth') != 'espeak' or not owned_focus(row.get('focus'))
                    or type(row.get('text')) is not str
                    or (require_focus and (focus_sequence is None
                                            or focus_sequence >= row['sequence']))):
                speech = []
                continue
            speech.append(row)
        if kind != 'synth_done':
            continue
        if (row.get('synth') == 'espeak' and speech
                and all(item['sequence'] < row['sequence'] for item in speech)):
            normalized = ' '.join(' '.join(item['text'] for item in speech).split())
            name_spoken = not require_focus or name in normalized
            state_spoken = checked is None
            if checked is not None:
                lowered = normalized.casefold()
                negative = re.search(r'\bnot\s+checked\b', lowered) is not None
                positive = re.search(r'\bchecked\b', lowered) is not None and not negative
                state_spoken = positive if checked else negative
            if name_spoken and state_spoken:
                return dict(speech=speech[0], speech_records=list(speech),
                            spoken_text=normalized, completed=row['sequence'],
                            focus_sequence=focus_sequence)
        # A different focus, a different utterance or an already completed
        # nonmatching batch must never supply another action's completion.
        speech = []
    return None


class OcrSpeechObserver:
    """Passive, finite waits supplied to the existing native keyboard probe."""

    def __init__(self, support, events, nvda, native, report, *, clock=monotonic):
        self.support, self.events, self.nvda, self.native = support, events, nvda, native
        self.report, self.clock = report, clock
        self.boundaries, self.observed = {}, set()
        report['speech_assertions'] = []
        report['native_key_requests'] = []

    def _mark(self, cycle, stage):
        key = (cycle, stage)
        if key not in EXPECTED_STAGES:
            raise ValueError('Unknown OCR speech checkpoint.')
        if key not in self.boundaries:
            rows = self.support.read_events(self.events)
            self.boundaries[key] = (rows[-1]['sequence'] if rows else 0, self.clock())

    def before_focus(self, cycle, stage):
        self._mark(cycle, stage)

    def before_key(self, cycle, action, dialog):
        position = len(self.report['native_key_requests'])
        self.support.require(position < len(EXPECTED_KEYS)
                             and (cycle, action) == EXPECTED_KEYS[position],
                             'OCR native keyboard actions are missing or out of order.')
        handle = dialog.GetHandle()
        self.support.require(self.native.GetForegroundWindow() == handle
                             and self.support.window_pid(self.native, handle) == os.getpid(),
                             'Only the owned OCR dialog may receive native keyboard input.')
        if action == 'toggle':
            self._mark(cycle, 'automatic-state')
        self.report['native_key_requests'].append(dict(cycle=cycle, action=action, hwnd=handle))

    def wait_for_speech(self, cycle, stage, control, *, checked=None):
        key = (cycle, stage)
        if key in self.observed:
            return True
        self.support.require(key in self.boundaries, 'Speech must be bounded before native input.')
        self.support.require(self.nvda.poll() is None, 'The owned NVDA stopped during OCR selection.')
        after, started = self.boundaries[key]
        self.support.require(self.clock() - started <= STAGE_TIMEOUT,
                             'Actual NVDA OCR speech timed out: ' + stage + ' / ' + str(cycle))
        # Native MSAA may expose the visible Ukrainian mnemonic suffix "(L)"
        # while wx's explicit accessible Name omits it. Admit only these two
        # exact names from the same real control, never a generic "button".
        name = control.GetName() if checked is not None else control.GetLabelText()
        caption = control.GetLabelText() if checked is not None else None
        proof = matching_speech(self.support.read_events(self.events), after=after,
            nvda_pid=self.nvda.pid, target_pid=os.getpid(), handle=control.GetHandle(),
            name=name, native_caption=caption, checked=checked,
            require_focus=stage != 'automatic-state')
        if proof is None:
            return False
        self.observed.add(key)
        self.report['speech_assertions'].append(dict(cycle=cycle, stage=stage, after=after,
            expected_checked=checked, expected_name=name, native_caption=caption, **proof))
        return True

    def complete(self):
        self.support.require(self.observed == EXPECTED_STAGES
            and [(row['cycle'], row['action']) for row in self.report['native_key_requests']]
                == EXPECTED_KEYS, 'All eight actual speech checkpoints and six native keys are required.')


def run(args, report):
    support = load_helper('ocr_owned_nvda_support', CHECKOUT / 'scripts/windows_nvda_reader_smoke.py')
    research = load_helper('ocr_owned_nvda_launcher', CHECKOUT / 'tests/ui/native_nvda_research_smoke.py')
    keyboard = load_helper('ocr_existing_keyboard_probe', CHECKOUT / 'scripts/windows_automatic_ocr_smoke.py')
    receipt, runner_temp, executable = support.admit_owned_runtime(args.nvda_receipt, args.source_commit)
    endpoint = support.selected_render_endpoint(receipt)
    output_device = endpoint['endpoint_id'] if endpoint is not None else None
    report.update(support.application_identity('source', require_uninstalled=True),
        selected_render_endpoint=endpoint, nvda_runtime=receipt, product_pid=os.getpid(),
        helper_sha256={Path(module.__file__).name: sha256(Path(module.__file__).read_bytes()).hexdigest()
                       for module in (support, research, keyboard)})
    with TemporaryDirectory(prefix='resonance-nvda-ocr-', dir=runner_temp) as directory:
        private = Path(directory)
        with support.isolated_product_locations(private):
            report['initial_product_module_sha256'] = research.bind_owned_imports(support, 'source')
            native = support.native_functions()
            support.require_no_nvda(native)
            keyboard._seed_ci_ocr_environment(os.environ)
            from carr_library.native_runtime import activate_bundled_runtime
            activation = activate_bundled_runtime()
            nvda, sampler, primary = None, None, None
            events = private / 'profile/resonance-speech.jsonl'
            keyboard_report = dict(result='FAIL', failed_stage='incomplete', checks=[], errors=[],
                source_sha256={}, ui_language=args.ui_language, manual_nvda='NOT_RUN',
                ocr_accuracy_qualification='NOT_RUN')
            report['ocr_keyboard'] = keyboard_report
            try:
                nvda, events, ready = research.start_nvda(executable.parent, private / 'profile',
                    args.report.parent / 'nvda.log', 'espeak', event_reader=support.read_events,
                    output_device=output_device, ui_language=args.ui_language)
                report.update(nvda_startup=ready, nvda_pid=nvda.pid, automated_nvda='EXECUTED',
                    nvda_profile_sha256=sha256((private / 'profile/nvda.ini').read_bytes()).hexdigest(),
                    observer_sha256=sha256(Path(ready['observer_path']).read_bytes()).hexdigest())
                capture = support.create_render_capture(receipt, args.report.parent / 'synthetic-ocr-output.wav')
                try:
                    with capture:
                        support.record_capture_boundary(report, 'start')
                        try:
                            sampler = support.start_audio_sampler(nvda, output_device, private,
                                                                 args.report.parent, report)
                            observer = OcrSpeechObserver(support, events, nvda, native, report)
                            keyboard_args = SimpleNamespace(source=CHECKOUT / 'src',
                                ui_language=args.ui_language, report=args.report.parent / 'ocr-keyboard.json')
                            keyboard._run_probe(keyboard_args, keyboard_report, observer=observer)
                            observer.complete()
                            keyboard_report.update(result='PASS', failed_stage=None)
                        finally:
                            support.record_capture_boundary(report, 'end')
                finally:
                    report['loopback_render_audio'] = capture.evidence()
                support.require(capture.error is None and capture.packet_count >= 10
                    and capture.nonzero_packets >= 10 and capture.path.is_file(),
                    'The actual OCR/NVDA scenario did not produce non-silent loopback render PCM.')
                report['checks'].append('actual OCR controls, fresh eSpeak speech and loopback render PCM')
                report['product_module_sha256'] = support.module_origins('source', required_modules=(
                    'bootstrap', 'carr_library.ui.ocr_language_dialog', 'carr_library.ui.ocr_options',
                    'carr_library.extract.page_ocr', 'carr_library.extract.ocr_languages'))
            except BaseException as error:
                primary = error
                raise
            finally:
                try:
                    support.finish_owned_reader(nvda, native, events, report, args.report.parent,
                                                {}, primary, sampler=sampler)
                finally:
                    try:
                        if activation is not None:
                            activation.close()
                    finally:
                        keyboard._write_report(args.report.parent / 'ocr-keyboard.json', keyboard_report)
            transcript = support.read_events(events, complete=True)
            support.require(transcript and transcript[-1].get('kind') == 'observer_stopped'
                and all(row.get('pid') == nvda.pid for row in transcript),
                'The actual owned OCR/NVDA observer did not close its complete transcript.')
            support.require(output_device is None
                or transcript[-1].get('configured_output_device') == output_device,
                'NVDA changed the selected render endpoint.')
            support.validate_voice(transcript[-1], args.ui_language)
            support.application_identity('source', require_uninstalled=True)
            report.update(transcript_sha256=sha256(events.read_bytes()).hexdigest(),
                          transcript_records=len(transcript))
    report.update(status='PASS', automated_nvda='EXECUTED', speech_checkpoint_count=8)


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-receipt', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    args.report = args.report.resolve()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='FAIL', source_commit=args.source_commit, ui_language=args.ui_language,
        nvda_ui_language='en',
        mode='source', checks=[], automated_nvda='NOT_RUN', application_build='NOT_RUN',
        application_install='NOT_RUN', manual_nvda='NOT_RUN', physical_keyboard='NOT_RUN',
        physical_hearing='NOT_RUN', language_quality='NOT_RUN', ocr_accuracy_qualification='NOT_RUN',
        speech_scope='actual NVDA synthesizer input; aggregate loopback PCM during OCR controls')
    if sys.platform != 'win32':
        report.update(status='NOT_RUN', reason='Actual disposable GitHub-hosted Windows is required.')
        code = 77
    else:
        faulthandler.enable()
        faulthandler.dump_traceback_later(120, repeat=True)
        try:
            run(args, report)
        except Exception:
            report['error'] = traceback.format_exc()
        finally:
            faulthandler.cancel_dump_traceback_later()
        code = 0 if report['status'] == 'PASS' else 1
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
