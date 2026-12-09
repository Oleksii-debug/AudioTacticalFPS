"""Owned Windows/NVDA provider-plan and history acceptance.

Reuse the admitted API journey's native input, UIA/MSAA observer, owned NVDA,
WASAPI capture and cleanup. Only the scenario is new. A constructor injection
supplies the real ProviderJobs/Gateway with a declared transport fixture: its
one synthetic external account is mapped to the same owned numeric-loopback
HTTP peer. Vendor quality and remote TLS acceptance are explicitly NOT_RUN.
"""
from argparse import ArgumentParser
from dataclasses import replace
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

CHECKOUT = Path(__file__).resolve().parents[2]
JOURNEY = 'resonance-provider-plans-history/1'
UNRESOLVED = 'A previous step has an unresolved or reconciled request. Review its history; no request was repeated.'
INACTIVE = 'This plan was moved or restored. Its saved outputs are available, but its permission is inactive.'
ACCOUNT_REFUSAL = 'A reviewed account changed or was disconnected. Review a new plan; no fallback was selected.'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_hybrid_result(context, translate):
    """Read the completed value even when the status already has focus."""
    c = context
    expected = translate('Provider plan: {completed}/{total} completed; {status}. '
        'Results and costs remain in provider history.').format(
            completed=2, total=2, status=translate('Completed'))
    yield from c.wait(lambda: c.frame.status.GetValue() == expected,
        'Exact whole HYBRID completion status is available')
    yield from c.focus(c.frame.status)
    started = c.mark()
    # SetFocus on an already-focused edit does not request another NVDA read.
    # Select the actual complete value using the same owned native input path.
    c.press(ord('A'), c.wx.MOD_CONTROL)
    yield from c.wait(lambda: c.frame.status.GetStringSelection() == expected,
        'Native full selection covers the whole HYBRID result')
    # The pinned NVDA symbol dictionaries speak '/' as slash / слеш.
    # Keep both numbers and the complete outcome; literal '2/2' is not synth text.
    parts = (['План запитів', 'завершено 2 слеш 2',
              'Результати й витрати залишаються в історії запитів']
             if c.args.ui_language == 'uk' else
             ['Provider plan', '2 slash 2 completed', 'Results and costs remain in provider history'])
    yield from c.speech(started, parts, 'whole HYBRID result')


def read_restored_plan_refusal(context, dialog, translate):
    """The current policy refuses an unavailable restored account before consent."""
    c, expected = context, translate(ACCOUNT_REFUSAL)
    yield from c.wait(lambda: not c.frame.working and dialog.details.GetValue() == expected,
        'Restored plan policy refuses before any spending confirmation')
    yield from c.focus(dialog.details)
    started = c.mark()
    c.press(ord('A'), c.wx.MOD_CONTROL)
    yield from c.wait(lambda: dialog.details.GetStringSelection() == expected,
        'Native full selection covers the restored permission refusal')
    yield from c.speech(started, [expected], 'restored plan permission refusal')


def read_inactive_history_notice(context, control, notice):
    """Use the admitted native reader within the original speech deadline.

    Selecting the entire long history field makes NVDA announce only its
    character count. Seek the exact notice with ordinary caret keys, then
    request real NVDA speech without changing the text or selection threshold.
    """
    c = SimpleNamespace(**context)
    yield from c.focus(control)
    support = load('provider_jobs_owned_native_reader',
                   CHECKOUT / 'scripts/windows_nvda_reader_smoke.py')
    native = support.native_functions()
    reader = support.NativeReadAll(c.wx, c.wx.UIActionSimulator(), native.GetForegroundWindow,
        c.report.setdefault('history_notice_keyboard', []), control, notice, True)
    started, completed = c.mark(), False
    def read_next():
        if support.window_pid(native, control.GetHandle()) != os.getpid():
            raise AssertionError('The history notice no longer belongs to the owned application.')
        return reader()
    try:
        # The existing speech generator records only fresh synth events from
        # this NVDA/application pair. Navigation shares that same 15 seconds.
        for predicate, label, timeout in c.speech(started, [notice], 'restored inactive history'):
            yield lambda predicate=predicate: read_next() and predicate(), label, timeout
        completed = True
    finally:
        reader.close(suppress_errors=not completed)


def configure(context):
    from carr_library.provider_jobs import ProviderJobs
    from carr_library.providers import (BudgetLedger, DirectTransport, ProfileStore,
        ProviderGateway, ProviderProfile, WindowsCredentialVault)
    from carr_library.ui import provider_jobs_dialog
    c = SimpleNamespace(**context)
    store = ProfileStore(c.library.root / 'api-connections.json', WindowsCredentialVault())
    profiles = {}
    if c.prior is None:
        local = store.save(ProviderProfile('plan-local', 'Synthetic local plan account', 'openai-compatible',
            c.endpoint_url, 'synthetic-protocol-fixture', ('llm',), local=True))
        remote = store.save(ProviderProfile('plan-remote', 'Synthetic external plan account', 'openai-compatible',
            'https://owned-provider.invalid/v1', 'synthetic-protocol-fixture', ('llm',)), secret=c.secret)
        c.vault_entries.add((remote.credential_ref, remote.credential_binding))
        profiles = {p.id: p for p in (local, remote)}
        c.report['original_profiles'] = {p.id: p.fingerprint for p in (local, remote)}
        c.check('synthetic profile setup sends no provider request', not c.fixture.rows)
    else:
        c.check('restored plan component has no saved provider account', not store.profiles())

    class OwnedTransport:
        def post(self, profile, route, body, headers, **options):
            expected = profiles.get(profile.id)
            if expected is None or expected.fingerprint != profile.fingerprint:
                raise AssertionError('An unreviewed account reached the owned transport.')
            if route != '/chat/completions' or json.loads(body)['messages'][0]['content'] not in (c.TASK, c.STOP_TASK):
                raise AssertionError('The fixture received an unexpected operation.')
            c.report.setdefault('controlled_transport', []).append({
                'profile_id': profile.id, 'approved_remote': not profile.local,
                'request_sha256': sha256(body).hexdigest(), 'wire': 'owned numeric loopback HTTP',
                'remote_tls_acceptance': 'NOT_RUN'})
            local_wire = replace(profile, endpoint=c.endpoint_url, local=True)
            return DirectTransport().post(local_wire, route, body, headers, **options)

    transport = OwnedTransport()
    def factory(root):
        if Path(root).absolute() != c.library.root.absolute():
            raise AssertionError('The UI changed its synthetic library.')
        return ProviderJobs(root, store=store, gateway=ProviderGateway(
            BudgetLedger(Path(root) / 'api-operations.sqlite'), vault=store.vault, transport=transport))
    c.resources.enter_context(patch.object(provider_jobs_dialog, 'ProviderJobs', factory))
    context['provider_jobs'] = factory(c.library.root)
    c.report['journey'] = JOURNEY
    c.report['fixture_anchors'] += ['synthetic local/external account setup',
        'constructor-supplied transport mapping exact reviewed account to owned loopback',
        'full backup/restore APIs; restored dialogs use a fresh real process']
    c.report['remote_tls_acceptance'] = 'NOT_RUN; existing transport lane is independent'


def scenario(context):
    from carr_library.library_backup import create_backup, verify_backup
    from carr_library.provider_job_backup import state_paths
    from carr_library.ui.provider_job_labels import UK
    from carr_library.ui.studio_dialog_language import accessible_caption
    c = SimpleNamespace(**context)
    wx, service = c.wx, c.provider_jobs
    tr = lambda value: UK.get(value, value) if c.args.ui_language == 'uk' else value

    def activate(dialog, label):
        yield from c.activate(dialog, tr(label))

    def open_dialog(kind):
        settings = yield from c.open_connections()
        yield from c.activate(settings, 'Reviewed provider plans (&J)' if kind == 'plan' else '&History and costs')
        title = tr('Provider plans' if kind == 'plan' else 'Provider history and costs')
        yield from c.wait(lambda: c.modal(title) is not None, 'Ordinary API opener exposes ' + title)
        return c.modal(title)

    def close(dialog):
        yield from activate(dialog, 'Cl&ose')
        yield from c.wait(lambda: not c.alive(dialog) or not dialog.IsShown(), 'Provider dialog closed normally')

    def select(control, index, label):
        yield from c.focus(control)
        c.press(wx.WXK_HOME)
        yield from c.wait(lambda: control.GetSelection() == 0, label + ' Home observed')
        for target in range(1, index + 1):
            c.press(wx.WXK_DOWN)
            yield from c.wait(lambda target=target: control.GetSelection() == target, label + ' Down observed')

    def inspect(dialog, kind, phase):
        if kind == 'plan':
            expected = [('mode', dialog.mode, tr('Plan mode'), 'choice'),
                ('steps', dialog.steps_list, tr('Steps to review'), 'list'),
                ('details', dialog.details, tr('Plan details'), 'text'),
                ('saved', dialog.saved_list, tr('Saved plans'), 'list')]
            labels = ('&Add step', '&Remove step', 'Re&view and run', 'Review and &continue', '&History and costs', 'Cl&ose')
        else:
            expected = [('operations', dialog.operations, tr('Saved provider operations'), 'list'),
                        ('details', dialog.details, tr('Operation details'), 'text')]
            labels = ('&Refresh', '&Export retained result', 'Confirm &no charge', 'Cl&ose')
        buttons = [w for w in dialog.GetChildren() if isinstance(w, wx.Button)]
        c.check('exact actual ' + kind + ' button inventory', len(buttons) == len(labels))
        for index, label in enumerate(labels):
            matches = [w for w in buttons if w.GetName() == accessible_caption(tr(label))]
            c.check('one semantic ' + kind + ' button ' + label, len(matches) == 1)
            expected.append(('button_' + str(index), matches[0], tr(label).replace('&', ''), 'button'))
        c.inspect_native_controls(expected, phase, collection='job_stages')

    def add_step(dialog, *, profile, text, output):
        c.picker_paths.append((tr('Choose a new result file'), output))
        yield from activate(dialog, '&Add step')
        yield from c.choice(tr('Choose a saved connection'), profile)
        yield from c.choice(tr('Choose a task'), 0)
        yield from c.text_entry(tr('Task data'), text)
        if profile == 1:
            yield from c.text_entry(tr('Approved estimated cost'), '0.000100')
        yield from c.accept_file(tr('Choose a new result file'), output)
        yield from c.wait(lambda: any(step.output == output for step in dialog.steps), 'Exact step appears in the native plan list')

    def approve(dialog, *, resume=False, yes=True):
        yield from activate(dialog, 'Review and &continue' if resume else 'Re&view and run')
        yield from c.confirmation(tr('Approve the complete provider plan'), yes)

    def export(history, output):
        c.picker_paths.append((tr('Choose a new result file'), output))
        yield from activate(history, '&Export retained result')
        yield from c.accept_file(tr('Choose a new result file'), output)
        yield from c.wait(output.exists, 'Native export creates the retained result')
        c.check('native retained export has exact result bytes', output.read_text(encoding='utf-8') == c.RESULT)

    if c.prior is None:
        local_output, remote_output = c.private / 'plan-local.txt', c.private / 'plan-remote.txt'
        dialog = yield from open_dialog('plan')
        inspect(dialog, 'plan', 'initial-plan-empty')
        yield from select(dialog.mode, 2, 'HYBRID mode')
        yield from add_step(dialog, profile=0, text=c.TASK, output=local_output)
        yield from add_step(dialog, profile=1, text=c.TASK, output=remote_output)
        yield from approve(dialog, yes=False)
        c.check('native whole-plan No sends nothing and stores no authority', not c.fixture.rows and not service.summaries())
        inspect(dialog, 'plan', 'reviewed-hybrid-plan')
        c.check('native review contains both exact accounts, outputs and the bounded total',
            all(value in dialog.details.GetValue() for value in ('Synthetic local plan account',
                'Synthetic external plan account', str(local_output), str(remote_output), '0.000100')))
        yield from approve(dialog, yes=True)
        yield from c.wait(lambda: local_output.exists() and remote_output.exists() and not c.frame.working,
                          'Actual HYBRID plan completes both local and external reviewed steps', 30)
        yield from read_hybrid_result(c, tr)
        complete, = service.summaries()
        c.check('two independently reviewed real gateway operations completed', complete['mode'] == 'HYBRID'
            and complete['status'] == 'complete' and complete['completed'] == 2
            and complete['estimate_micros'] == 100 and len(c.fixture.rows) == 2
            and not c.fixture.rows[0]['credential_present'] and c.fixture.rows[1]['credential_matches']
            and local_output.read_text(encoding='utf-8') == remote_output.read_text(encoding='utf-8') == c.RESULT)
        history = yield from open_dialog('history')
        inspect(history, 'history', 'complete-history')
        c.check('history shows two exact saved results and unknown billing', len(history.rows) == 2
            and all(row['receipt'] and row['receipt']['billed_cost'] == 'unknown' for row in history.rows)
            and not history.reconcile_button.IsEnabled())
        yield from export(history, c.private / 'history-export.txt')
        yield from close(history)

        cancelled_output = c.private / 'uncertain-plan.txt'
        dialog = yield from open_dialog('plan')
        yield from select(dialog.mode, 1, 'External-only mode')
        yield from add_step(dialog, profile=1, text=c.STOP_TASK, output=cancelled_output)
        yield from approve(dialog)
        yield from c.wait(lambda: c.fixture.held.is_set() and c.frame.working, 'Owned request is in flight before native cancellation')
        yield from c.focus(c.frame.cancel_button)
        c.press(wx.WXK_SPACE)
        yield from c.wait(lambda: not c.frame.working, 'Native cancellation preserves its uncertain reservation', 15)
        c.fixture.release.set()
        uncertain = next(row for row in service.summaries() if row['id'] != complete['id'])
        uncertain_operation = uncertain['id'] + '_0'
        c.check('uncertain step has no accepted output and stops the plan', uncertain['status'] == 'attention'
            and uncertain['completed'] == 0 and not cancelled_output.exists()
            and service.history._operation(uncertain_operation)['state'] == 'uncertain' and len(c.fixture.rows) == 3)
        dialog = yield from open_dialog('plan')
        index = next(i for i, row in enumerate(dialog.saved) if row['id'] == uncertain['id'])
        yield from select(dialog.saved_list, index, 'Saved uncertain plan')
        yield from approve(dialog, resume=True)
        yield from c.wait(lambda: not c.frame.working and tr(UNRESOLVED) in c.frame.status.GetValue(),
                          'Ordinary continue refuses an uncertain step without resending')
        c.check('ordinary restart control did not repeat transport', len(c.fixture.rows) == 3)

        # Snapshot before reconciliation: the fresh restored process must show
        # the historical uncertain state with its authority still inactive.
        backup = c.args.output / 'library-backup'
        checksum = create_backup(c.library, backup)
        verify_backup(backup, checksum)
        c.report['backup'] = {'status': 'PASS', 'manifest_sha256': checksum, 'api_authority_exported': False}
        c.report['retained_component'] = {p.relative_to(c.library.root).as_posix(): sha256(p.read_bytes()).hexdigest()
                                           for p in state_paths(c.library.root)}
        c.report['plan_ids'] = {'complete': complete['id'], 'uncertain': uncertain['id']}
        c.report['original_operations'] = c.operations(c.library.root)

        history = yield from open_dialog('history')
        index = next(i for i, row in enumerate(history.rows) if row['context']['operation'] == uncertain_operation)
        yield from select(history.operations, index, 'Uncertain history row')
        yield from c.wait(lambda: history.reconcile_button.IsEnabled(), 'Original uncertain operation permits explicit billing review')
        inspect(history, 'history', 'uncertain-history')
        yield from activate(history, 'Confirm &no charge')
        yield from c.confirmation(tr('Confirm no charge'), False)
        c.check('native reconciliation No preserves uncertainty', service.history._operation(uncertain_operation)['state'] == 'uncertain')
        started = c.mark()
        yield from activate(history, 'Confirm &no charge')
        yield from c.confirmation(tr('Confirm no charge'), True)
        yield from c.wait(lambda: service.history._operation(uncertain_operation)['state'] == 'reconciled_no_charge',
                          'Native billing confirmation records no charge without resend')
        yield from c.focus(history.details)
        yield from c.speech(started, [tr('No charge confirmed. The operation remains in history; no request was sent.')],
                            'no-charge history result')
        c.check('native reconciliation preserves history and sends no request', len(c.fixture.rows) == 3
            and len(service.history.records()) == 3 and not history.reconcile_button.IsEnabled())
        yield from close(history)
        c.report['job_acceptance'] = {'hybrid': 'PASS', 'default_no': 'PASS', 'saved_output': 'PASS',
            'uncertain_no_replay': 'PASS', 'no_charge_reconciliation': 'PASS', 'actual_requests': 3}
    else:
        c.check('prior proof is this exact jobs/history journey', c.prior.get('journey') == JOURNEY)
        rows = service.history.records()
        c.check('fresh restored history keeps results and uncertainty without original authority', len(rows) == 3
            and all(not row['original_ledger'] and not row['can_reconcile'] for row in rows)
            and {row['state'] for row in rows} == {'complete', 'uncertain'} and not c.fixture.rows)
        before = service.history.path.read_bytes()
        c.check('all restored typed state bytes match the verified original snapshot', {
            p.relative_to(c.library.root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in state_paths(c.library.root)} == c.prior['retained_component'])
        dialog = yield from open_dialog('plan')
        inspect(dialog, 'plan', 'restored-plans')
        index = next(i for i, row in enumerate(dialog.saved) if row['id'] == c.prior['plan_ids']['uncertain'])
        yield from select(dialog.saved_list, index, 'Restored uncertain plan')
        # Elected TaskPolicy checks the unavailable account before asking for
        # consent. Observe that ordinary refusal; do not recreate old profiles.
        yield from activate(dialog, 'Review and &continue')
        yield from read_restored_plan_refusal(c, dialog, tr)
        retained = {p.relative_to(c.library.root).as_posix(): sha256(p.read_bytes()).hexdigest()
                    for p in state_paths(c.library.root)}
        operations, profiles = c.operations(c.library.root), service.store.profiles()
        c.check('restored policy refuses without confirmation, authority, mutation or transport',
            not c.report['consent_decisions'] and not operations and not profiles
            and retained == c.prior['retained_component'] and not c.fixture.rows)
        c.report['restored_plan_refusal'] = {'retained_component': retained,
            'ledger_operations': operations, 'profile_count': len(profiles)}
        yield from close(dialog)
        history = yield from open_dialog('history')
        operation = c.prior['plan_ids']['uncertain'] + '_0'
        index = next(i for i, row in enumerate(history.rows) if row['context']['operation'] == operation)
        yield from select(history.operations, index, 'Restored uncertain history')
        notice = tr('Historical copy: saved results are available; spending and reconciliation permissions are inactive.')
        yield from c.wait(lambda: notice in history.details.GetValue(), 'Actual restored history explains its inactive permission')
        inspect(history, 'history', 'restored-history-inactive')
        c.check('restored uncertain operation has disabled reconciliation and no result',
                not history.reconcile_button.IsEnabled() and not history.export_button.IsEnabled())
        yield from read_inactive_history_notice(context, history.details, notice)
        complete_operation = c.prior['plan_ids']['complete'] + '_1'
        index = next(i for i, row in enumerate(history.rows) if row['context']['operation'] == complete_operation)
        yield from select(history.operations, index, 'Restored completed history')
        yield from c.wait(lambda: history.export_button.IsEnabled(), 'Restored saved output remains exportable')
        yield from export(history, c.private / 'restored-history-result.txt')
        c.check('offline export did not change original history or create a request',
                service.history.path.read_bytes() == before and not c.fixture.rows)
        yield from close(history)
        c.report['job_acceptance'] = {'fresh_process_inert': 'PASS', 'restored_output': 'PASS',
            'restored_no_reconciliation': 'PASS', 'restored_no_send': 'PASS', 'actual_requests': 0}


def validate_journey_relationships(initial, restored):
    """Reject missing decisions, replay, changed transport provenance or reused process."""
    assert initial['job_acceptance'] == {'hybrid': 'PASS', 'default_no': 'PASS', 'saved_output': 'PASS',
        'uncertain_no_replay': 'PASS', 'no_charge_reconciliation': 'PASS', 'actual_requests': 3}
    assert restored['job_acceptance'] == {'fresh_process_inert': 'PASS', 'restored_output': 'PASS',
        'restored_no_reconciliation': 'PASS', 'restored_no_send': 'PASS', 'actual_requests': 0}
    assert len(initial['protocol_fixture']['requests']) == len(initial['controlled_transport']) == 3
    assert [r['approved_remote'] for r in initial['controlled_transport']] == [False, True, True]
    assert [r['task'] for r in initial['protocol_fixture']['requests']] == ['complete', 'complete', 'cancel']
    assert [r['request_sha256'] for r in initial['controlled_transport']] == [
        r['request_sha256'] for r in initial['protocol_fixture']['requests']]
    assert not restored['protocol_fixture']['requests'] and not restored.get('controlled_transport')
    assert [d['approved'] for d in initial['consent_decisions']] == [False, True, True, True, False, True]
    assert restored['consent_decisions'] == []
    assert restored['restored_plan_refusal'] == {
        'retained_component': initial['retained_component'], 'ledger_operations': [], 'profile_count': 0}
    assert all(d['default_no'] is True for r in (initial, restored) for d in r['consent_decisions'])
    assert restored['prior_product_pid'] == initial['product_pid'] != restored['product_pid']
    assert initial['backup']['status'] == 'PASS' and initial['backup']['api_authority_exported'] is False
    assert initial['retained_component'] and all(name.startswith('state/provider-jobs/') for name in initial['retained_component'])


def validate_reports(initial_path, restored_path, source_commit, language):
    """Independent terminal gate: retained receipts alone cannot invent a PASS."""
    reports = []
    for path, phase in ((Path(initial_path), 'initial'), (Path(restored_path), 'restored')):
        row = json.loads(path.read_bytes())
        assert row['schema'] == 'resonance-native-api-journey/1' and row['journey'] == JOURNEY
        assert row['status'] == 'PASS' and not row['failures'] and row['phase'] == phase
        assert row['source_commit'] == source_commit and row['ui_language'] == language
        assert row['mode'] == 'source' and row['source_uninstalled_required'] is True
        assert row['application_installed'] is False and Path(row['source_override']).resolve() == CHECKOUT
        assert row['source_tree'] == subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=CHECKOUT, text=True).strip()
        assert row['private_library_removed'] is True and row['owned_credential_cleanup'] == 'PASS'
        assert row['keyboard_events'] and all(e['owned_foreground'] for e in row['keyboard_events'])
        assert row['network_boundary'].startswith('Python sockets restricted')
        assert row['nvda_shutdown']['status'] == 'PASS' and row['nvda_shutdown']['exit_code'] == 0
        assert row['nvda_shutdown']['forced_termination'] is False
        assert row['nvda_shutdown']['owned_pid'] == row['nvda']['pid']
        assert row['speech_output'] == row['nvda']['synth'] == 'espeak'
        assert type(row['product_pid']) is int and row['product_pid'] > 0
        receipt = row['owned_source_runtime']
        assert receipt['run_id'] == os.environ['GITHUB_RUN_ID'] and receipt['run_attempt'] == os.environ['GITHUB_RUN_ATTEMPT']
        selected = receipt['render_capture']
        assert selected['schema'] == 1 and selected['backend'] == 'wasapi-loopback'
        endpoint = selected['endpoint']
        assert row['selected_render_endpoint'] == endpoint
        assert endpoint['adapter_instance_id'] == receipt['audio_endpoint']['device_ids'][0]
        assert row['nvda']['configured_output_device'] == endpoint['endpoint_id']
        for private in row['profile_isolation'].values():
            assert Path(private).is_relative_to(Path(os.environ['RUNNER_TEMP']).resolve())
        audio = row['loopback_render_audio']
        assert audio['status'] == 'PASS' and audio['actual_native'] == 'WASAPI_CAPTURED'
        assert audio['backend'] == 'wasapi-loopback' and audio['endpoint_id'] == endpoint['endpoint_id']
        assert audio['binding_status'] == 'PASS' and audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint
        assert audio['signal_packets'] >= 10 and audio['nonzero_samples'] > 0 and audio['nonzero_packets'] >= 10
        assert audio['packet_count'] == len(audio['packets']) >= 10
        assert audio['cleanup'] == 'OWNED_RESOURCES_CLOSED' and audio['ended_by'] == 'owner_stop'
        assert audio['capture_error'] is None and not audio['capture_errors']
        assert audio['physical_hearing'] == 'NOT_RUN' and audio['speaker_or_process_identity'] == 'NOT_ESTABLISHED'
        helpers = audio['source_helper_sha256']
        assert set(helpers) == {'nvda_render_capture.py', 'windows_render_endpoints.py', 'windows_wasapi_capture.py'}
        for name, digest in helpers.items():
            assert sha256((CHECKOUT / 'scripts' / name).read_bytes()).hexdigest() == digest
        wave = path.parent / 'synthetic-api-output.wav'
        assert wave.stat().st_size == audio['wav_bytes'] and sha256(wave.read_bytes()).hexdigest() == audio['wav_sha256']
        transcript = path.parent / 'profile/resonance-speech.jsonl'
        assert sha256(transcript.read_bytes()).hexdigest() == row['transcript_sha256']
        events = [json.loads(line) for line in transcript.read_text(encoding='utf-8').splitlines()]
        assert len(events) == row['transcript_records'] and [e['sequence'] for e in events] == list(range(1, len(events) + 1))
        assert events[-1]['kind'] == 'observer_stopped' and all(e['pid'] == row['nvda']['pid'] for e in events)
        assert events[-1]['configured_output_device'] == endpoint['endpoint_id']
        indexed = {e['sequence']: e for e in events}
        names = {a['name'] for a in row['speech_assertions']}
        assert names == ({'native confirmation decision', 'whole HYBRID result', 'no-charge history result'}
            if phase == 'initial' else {'restored plan permission refusal', 'restored inactive history'})
        assert len(row['speech_assertions']) == (8 if phase == 'initial' else 2)
        for assertion in row['speech_assertions']:
            actual = [indexed[sequence] for sequence in assertion['sequences']]
            assert actual and all(e['sequence'] > assertion['after_sequence'] and e['kind'] == 'synth_speech'
                and e['synth'] == 'espeak' and e['focus']['process_id'] == row['product_pid'] for e in actual)
            assert [e['text'] for e in actual] == assertion['actual_text']
            joined = ' '.join(' '.join(e['text'] for e in actual).split()).casefold()
            assert all(' '.join(part.split()).casefold() in joined for part in assertion['required_text'])
        phases = ['initial-plan-empty', 'reviewed-hybrid-plan', 'complete-history', 'uncertain-history'] if phase == 'initial' else ['restored-plans', 'restored-history-inactive']
        assert [s['phase'] for s in row['job_stages']] == phases
        for stage in row['job_stages']:
            count = 10 if 'plan' in stage['phase'] else 6
            assert stage['status'] == 'PASS' and len(stage['targets']) == len(stage['rows']) == count
            for target, observed in zip(stage['targets'], stage['rows'], strict=True):
                assert observed['hwnd'] == target['hwnd'] and observed['control'] == target['control']
                for layer in ('uia', 'msaa'):
                    result = observed[layer]
                    assert result['result'] == 'OBSERVED' and result['name'] == target['expected_name']
                    assert result['role'] == target['expected_' + layer + '_role']
                    if 'expected_value' in target:
                        value = result['value_observation']
                        assert value['result'] == 'OBSERVED' and value['complete'] is True
                        assert value['value'].replace('\r\n', '\n') == target['expected_value']
        for module, proof in row['source_modules'].items():
            source = CHECKOUT / proof['path']
            assert source.resolve().is_relative_to(CHECKOUT / 'src/carr_library')
            if proof['kind'] == 'python-source':
                assert sha256(source.read_bytes()).hexdigest() == proof['sha256']
                assert subprocess.check_output(['git', 'hash-object', str(source)], text=True).strip() == proof['git_blob']
            else:
                assert proof['kind'] == 'namespace-package' and source.is_dir()
        required = {'carr_library.application', 'carr_library.providers', 'carr_library.library_backup',
                    'carr_library.ui.desktop_app', 'carr_library.ui.api_connections', 'carr_library.provider_jobs',
                    'carr_library.provider_history', 'carr_library.provider_job_backup',
                    'carr_library.ui.provider_jobs_dialog', 'carr_library.ui.provider_history_dialog'}
        assert required <= set(row['source_modules'])
        for name, digest in row['source_helpers'].items():
            assert sha256((CHECKOUT / name).read_bytes()).hexdigest() == digest
        assert sha256(Path(__file__).read_bytes()).hexdigest() == row['scenario_sha256']
        assert sha256(Path(__file__).with_name('native_api_connections_smoke.py').read_bytes()).hexdigest() == row['probe_sha256']
        assert not row['protocol_fixture']['failures']
        for name in ('model_inference', 'live_remote_providers', 'paid_requests', 'physical_keyboard', 'manual_listening',
                     'application_build', 'application_install'):
            assert row[name] == 'NOT_RUN'
        reports.append(row)
    initial, restored = reports
    validate_journey_relationships(initial, restored)
    assert restored['prior_proof_sha256'] == sha256(Path(initial_path).read_bytes()).hexdigest()
    assert sha256((Path(initial_path).parent / 'library-backup/manifest.json').read_bytes()).hexdigest() == initial['backup']['manifest_sha256']
    return {'status': 'PASS', 'source_commit': source_commit, 'language': language,
            'native_phases': 2, 'actual_owned_http_requests': 3, 'remote_tls_vendor_acceptance': 'NOT_RUN'}


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--owned-source-receipt', type=Path, required=True)
    parser.add_argument('--nvda-root', type=Path, required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--restore-proof', type=Path)
    parser.add_argument('--timeout', type=int, default=540)
    args = parser.parse_args(argv)
    if not 60 <= args.timeout <= 600:
        parser.error('Use a bounded 60-600 second native journey.')
    args.settings = False
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    admission = load('provider_jobs_source_admission', CHECKOUT / 'scripts/windows_incremental_backup_smoke.py')
    context = admission.source_checkout(CHECKOUT / 'src', args.source_commit)
    relative = Path(__file__).resolve().relative_to(context['repository']).as_posix()
    if admission._blob(Path(__file__).read_bytes()) != context['inventory'].get(relative):
        raise AssertionError('The provider-jobs scenario differs from its committed bytes.')
    report = {'schema': 'resonance-native-api-journey/1', 'journey': JOURNEY, 'status': 'FAIL',
        'ui_language': args.ui_language, 'phase': 'restored' if args.restore_proof else 'initial',
        'checks': [], 'failures': [], 'keyboard_events': [], 'provider_stages': [], 'speech_assertions': [],
        'consent_decisions': [], 'network_connections': [], 'menu_routes': [],
        'application_build': 'NOT_RUN', 'application_install': 'NOT_RUN', 'model_inference': 'NOT_RUN',
        'live_remote_providers': 'NOT_RUN', 'paid_requests': 'NOT_RUN', 'manual_listening': 'NOT_RUN',
        'physical_keyboard': 'NOT_RUN', 'braille': 'NOT_RUN',
        'scenario_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
        'fixture_anchors': ['initial synthetic library and focus', 'system file-picker paths'],
        'network_boundary': 'Python sockets restricted to the owned numeric loopback fixture'}
    harness = load('provider_jobs_native_harness', Path(__file__).with_name('native_api_connections_smoke.py'))
    harness.run(args, report, configure=configure, scenario_factory=scenario)
    (args.output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'checks': len(report['checks']), 'failures': report['failures'],
                      'report': str(args.output / 'result.json')}, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
