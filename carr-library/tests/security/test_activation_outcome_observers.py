"""Post-transaction outcome observers over the actual current maintenance entry.

The portable Windows platform/installed-host admission and already-completed
native exit wait are disclosed substitutes. Full real package/helper inventories,
TUF, filesystem setup fixture, native locks, backup, rollback and source proof
are delegated. Actual Windows host/launcher admission has a separate native gate.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

import carr_library
from carr_library.security import activation
from carr_library.security import maintenance as entry
from carr_library.security._files import TrustError
from .test_managed_maintenance_entry import configured
from .test_managed_installation import managed, maintenance, _assert_original

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def wrapper_case(configured, tmp_path, monkeypatch, capsys):
    path = ROOT / 'packaging/windows_installer/managed_update.py'
    spec = importlib.util.spec_from_file_location('_actual_activation_outcome_wrapper', path)
    wrapper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wrapper)
    # Only admission platform/context are replaced; do not modify global os/sys.
    wrapper.os = SimpleNamespace(**{**vars(os), 'name': 'nt'})
    class AdmissionSys:
        flags = SimpleNamespace(isolated=1)
        def __getattr__(self, name):
            # pytest changes capture streams between fixture setup and the call.
            return getattr(sys, name)
    wrapper.sys = AdmissionSys()
    package = Path(carr_library.__file__).resolve().parent
    paths = {key: Path(value).absolute() for key, value in maintenance.HELPERS.items()}
    checks = []

    def actual_inventory(owners):
        assert owners == (configured.data.root, configured.data.app.root, configured.data.tx.work)
        values = {'package': wrapper._inventory(package),
                  'helpers': {name: wrapper._file(file)[1] for name, file in paths.items()}}
        values['helpers']['managed_update.py'] = wrapper._file(path)[1]
        checks.append(values)
        return package, paths, values
    monkeypatch.setattr(wrapper, '_host', actual_inventory)
    def adapter(owner):
        assert Path(owner.__file__).resolve() == Path(maintenance.__file__).resolve()
        assert {name: Path(value).absolute() for name, value in owner.HELPERS.items()} == paths
        return configured.data.adapter
    monkeypatch.setattr(entry, 'WindowsManagedSetupAdapter', adapter)
    handoff = tmp_path / 'already-exited-handoff'
    handoff.mkdir()
    request = handoff / 'request.json'
    request.write_text('{"scope":"post-exit observer test"}\n', encoding='utf-8')
    request_sha = sha256(request.read_bytes()).hexdigest()
    waits = []
    def already_exited(path, expected, *, options, host_sha256):
        assert Path(path) == request and expected == request_sha
        assert options['configuration_sha256'] == configured.options['configuration_sha256']
        assert options['package_sha256'] == configured.data.package.release.sha256
        assert host_sha256 == sha256(json.dumps(checks[0], sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()
        waits.append(options)
        return handoff
    monkeypatch.setattr(activation, 'await_application_exit', already_exited)
    args = ['apply']
    for name, value in configured.options.items():
        if name != 'maintenance':
            args.extend(['--' + name.replace('_', '-'), str(value)])
    args.extend(['--application-handoff', str(request), '--handoff-sha256', request_sha])
    return SimpleNamespace(wrapper=wrapper, configured=configured, args=args,
                           handoff=handoff, checks=checks, waits=waits)


@pytest.mark.parametrize('error', [OSError, KeyboardInterrupt, SystemExit])
def test_outcome_dialog_failure_preserves_actual_committed_result_and_success_return(
        wrapper_case, monkeypatch, capsys, error):
    c, seen = wrapper_case, []
    def interrupted(**value):
        seen.append(value)
        raise error('actual result observer interrupted')
    monkeypatch.setattr(activation, 'show_handoff_outcome', interrupted)
    assert c.wrapper.main(c.args) == 0
    d = c.configured.data
    assert d.anchor.load().sequence == 2 and (d.root / 'app/version.txt').read_text() == '3.2.0'
    report = json.loads((c.handoff / 'result.json').read_bytes())
    assert report['result']['status'] == 'complete'
    assert report['application_and_launcher_exited'] is True  # The explicitly disclosed admission seam.
    assert len(c.waits) == 1 and len(c.checks) == 3 and c.checks[0] == c.checks[1] == c.checks[2]
    assert seen == [{'complete': True, 'log': c.handoff / 'host.log', 'report_saved': True}]
    output = capsys.readouterr()
    records = [json.loads(line) for line in output.out.splitlines() if line.startswith('{')]
    assert any(row.get('schema') == 'carr-managed-maintenance/1' and row['status'] == 'complete' for row in records)
    assert any(row.get('schema') == 'carr-maintenance-host-proof/1'
               and row['source_and_installed_unchanged'] is True for row in records)
    assert 'Activation completed; its outcome dialog could not be displayed' in output.err


@pytest.mark.parametrize('error', [OSError, KeyboardInterrupt, SystemExit])
def test_failed_outcome_dialog_does_not_mask_the_original_real_health_rollback(
        wrapper_case, monkeypatch, error):
    c = wrapper_case
    c.configured.data.adapter.failure = 'health'
    original = []
    def interrupted(**value):
        original.append(value)
        raise error('secondary display error')
    monkeypatch.setattr(activation, 'show_handoff_outcome', interrupted)
    with pytest.raises(TrustError, match='health'):
        c.wrapper.main(c.args)
    _assert_original(c.configured.data)
    assert json.loads(c.configured.data.tx.journal.read_bytes())['phase'] == 'rolled-back'
    assert not (c.handoff / 'result.json').exists()
    assert original == [{'complete': False, 'log': c.handoff / 'host.log'}]
    assert len(c.waits) == 1 and len(c.checks) == 3 and c.checks[0] == c.checks[-1]
