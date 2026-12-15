"""Check shipped CMD launchers against incomplete and completed Windows installs.

Run after installing the real bundle and enforcing its outbound firewall rules.
Only the two small CMD files are copied; no runtime or research data is copied.
The optional model-helper gate exercises explicit decline through the installed
CMD files and Python, without downloading or starting the model.
"""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic, sleep


LAUNCHERS = ('ResearchLibrary.cmd', 'CheckInstallation.cmd')
INCOMPLETE = ('Installation is incomplete. Extract a fresh package into a new '
              'folder and run Install.cmd.')
COMMAND_HELP = (
    (('books',), 'Reviewed retained books through the current managed audio producer'),
    (('backup-repository',), 'Readable local incremental storage'),
    (('sync',), 'Checked local portable snapshots of every library in a data folder'),
    (('operations',), 'Resonance tasks and resource allowances'),
    (('transcription',), 'Resonance retained local transcription'),
    (('translation',), 'Explicit document/batch translation CLI'),
    (('assistant',), 'Scoped local assistant: preview first'),
    (('import-large',), 'Preserve one large original'),
    (('import-text',), 'Import a selected UTF-8 text in bounded logical fragments'),
    (('assistant', 'schedule'), 'Explicit foreground schedules for the current approved assistant journal'),
)


def _run_launcher(cmd, folder, name, *arguments, timeout=120):
    # Fixed relative names avoid embedding a user-selected path in CMD syntax.
    # CreateProcess receives cwd separately, including spaces in the bundle path.
    return subprocess.run([str(cmd), '/d', '/c', '.\\' + name, *arguments],
                          cwd=folder, input='\n', text=True, encoding='utf-8',
                          errors='replace', capture_output=True, timeout=timeout)


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _reports(output):
    reports = []
    for line in output.splitlines():
        try:
            report = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(report, dict):
            reports.append(report)
    return reports


def _command_helps(cmd, bundle):
    """Require the real command parsers, including bundles with MiniLM defaults.

    Root help also exits successfully, so exit status alone cannot establish
    that the launcher kept the command name in the first argument position.
    Help does not open a library, load a model, or execute a user job.
    """
    checks = []
    marker = bundle / '.venv' / '.installation-complete'
    marker_bytes = marker.read_bytes()
    for arguments, expected in COMMAND_HELP:
        command = ' '.join(arguments)
        result = _run_launcher(cmd, bundle, 'ResearchLibrary.cmd', *arguments, '--help', timeout=30)
        output = result.stdout + result.stderr
        normalized = ' '.join(output.split())
        _require(result.returncode == 0 and expected in normalized,
                 f'ResearchLibrary.cmd {command} did not reach its command parser: '
                 f'exit={result.returncode}; {output[-4000:]}')
        _require(marker.read_bytes() == marker_bytes,
                 'Command help changed the installation completion marker.')
        checks.append(f'ResearchLibrary.cmd {command}: actual command help passed')
    return checks


MODEL_FILES = ('SetupLocalModel.cmd', 'StartLocalModel.cmd',
    'tools/qwen-setup/setup_local_model.py', 'tools/qwen-setup/source-lock.json',
    'tools/qwen-setup/LLAMA_LICENSE.txt', 'tools/qwen-setup/LLVM_LICENSE.txt',
    'tools/qwen-setup/QWEN_LICENSE.txt', 'tools/qwen-setup/QWEN_MODEL_CARD.md')


def _model_snapshot(bundle, names=MODEL_FILES):
    manifest_path = bundle / 'bundle-manifest.json'
    _require(manifest_path.stat().st_size <= 16 * 1024**2, 'The bundle manifest is too large.')
    manifest = json.loads(manifest_path.read_bytes())
    selected, remaining = {}, 8 * 1024**2
    for name in names:
        path = bundle / name
        size = path.stat().st_size
        _require(path.is_file() and not path.is_symlink() and 0 < size <= remaining,
                 'A sealed model helper is missing or oversized: ' + name)
        raw = path.read_bytes()
        _require(len(raw) == size and sha256(raw).hexdigest() == manifest['files'].get(name),
                 'A model helper differs from the sealed installation: ' + name)
        selected[name] = raw
        remaining -= size
    return selected


def _run_model_decline(cmd, bundle, name, input_text, environment, temporary):
    # Use the product's existing owned family for CMD and its Python child.
    # Keep input/output handles until the entire family is confirmed stopped.
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    with TemporaryDirectory(prefix='owned child input ', dir=temporary) as input_directory:
        input_path = Path(input_directory) / 'responses.txt'
        with input_path.open('xb') as outgoing:
            outgoing.write(input_text.encode('utf-8'))
        # Close the writer before admitting a genuinely read-only child input.
        with input_path.open('rb') as source, TemporaryFile(dir=temporary) as captured:
            process = start_owned_process([str(cmd), '/d', '/c', '.\\' + name],
                cwd=bundle, env=environment, stdin_file=source, stdout=captured, stderr=captured)
            try:
                deadline = monotonic() + 30
                while process.poll() is None:
                    _require(os.fstat(captured.fileno()).st_size <= 65536,
                             'The decline helper exceeded its output limit.')
                    if monotonic() >= deadline:
                        raise TimeoutError('The model decline helper did not finish within 30 seconds.')
                    sleep(.05)
                code = process.poll()
            finally:
                stop_owned_process(process)
            captured.seek(0)
            raw = captured.read(65537)
            _require(len(raw) <= 65536, 'The decline helper exceeded its output limit.')
            return code, raw.decode('utf-8', 'replace')


def _model_declines(cmd, bundle):
    import carr_library
    environment = (bundle / '.venv').resolve(strict=True)
    _require(Path(sys.prefix).resolve(strict=True) == environment
             and Path(sys.base_prefix).resolve(strict=True) == (bundle / 'runtime').resolve(strict=True)
             and Path(sys.executable).resolve(strict=True) == (environment / 'Scripts/python.exe').resolve(strict=True),
             'Use the selected bundle installed Python for the model CMD decline gate.')
    _require(Path(carr_library.__file__).resolve(strict=True).is_relative_to(environment / 'Lib/site-packages'),
             'The model CMD gate imported a source checkout instead of the installed application.')
    sealed = _model_snapshot(bundle)
    marker = bundle / '.venv/.installation-complete'
    marker_bytes = marker.read_bytes()
    checks = []
    with TemporaryDirectory(prefix='carr model decline ') as temporary:
        root = Path(temporary)
        selected = root / 'Selected model' / 'qwen-runtime.json'
        selected.parent.mkdir()
        selected.write_bytes(b'{"synthetic_decline_fixture":true}\n')
        keep = root / 'keep.bin'
        keep.write_bytes(b'Synthetic separate data; declining must keep these exact bytes.\0')
        def snapshot():
            return {path.relative_to(root).as_posix(): None if path.is_dir() else path.read_bytes()
                    for path in root.rglob('*')}
        before = snapshot()
        child_environment = dict(os.environ, LOCALAPPDATA=str(root / 'Unused local data'),
                                 APPDATA=str(root / 'Unused roaming data'))
        for name, choice, prompt in (
                ('SetupLocalModel.cmd', root / 'Uncreated model', 'Accept licenses and download? Enter YES:'),
                ('StartLocalModel.cmd', selected, 'Start? Enter YES:')):
            code, output = _run_model_decline(cmd, bundle, name, str(choice) + '\nNO\n\n',
                                              child_environment, root)
            _require(code == 0 and prompt in output,
                     f'{name} did not reach and accept explicit decline: exit={code}; {output[-4000:]}')
            _require(snapshot() == before, 'Declining a model helper changed the private test tree.')
            _require(_model_snapshot(bundle) == sealed and marker.read_bytes() == marker_bytes,
                     'Declining a model helper changed the sealed installation.')
            checks.append(name + ': installed interactive decline left all selected files unchanged')
    return checks



TRANSLATOR_FILES = ('SetupLocalTranslator.cmd', 'StartLocalTranslator.cmd',
    'tools/hymt3-setup/setup_local_translation.py', 'tools/hymt3-setup/source-lock.json',
    'tools/hymt3-setup/resonance_hymt3_protocol.py',
    'tools/hymt3-setup/resonance_hymt3_bridge.py', 'tools/hymt3-setup/NOTICES.txt')


def _translator_declines(cmd, bundle):
    import carr_library
    environment = (bundle / '.venv').resolve(strict=True)
    _require(Path(sys.prefix).resolve(strict=True) == environment
             and Path(sys.base_prefix).resolve(strict=True) == (bundle / 'runtime').resolve(strict=True)
             and Path(sys.executable).resolve(strict=True) == (environment / 'Scripts/python.exe').resolve(strict=True),
             'Use the selected bundle installed Python for the translator CMD decline gate.')
    _require(Path(carr_library.__file__).resolve(strict=True).is_relative_to(environment / 'Lib/site-packages'),
             'The translator CMD gate imported a source checkout instead of the installed application.')
    sealed = _model_snapshot(bundle, TRANSLATOR_FILES)
    marker = bundle / '.venv/.installation-complete'
    marker_bytes = marker.read_bytes()
    checks = []
    with TemporaryDirectory(prefix='carr translator decline ') as temporary:
        root = Path(temporary)
        selected = root / 'Selected translator' / 'local-translator-runtime.json'
        selected.parent.mkdir()
        # Start shows this endpoint before consent; no runtime/model is admitted.
        selected.write_bytes(b'{"port":18090}\n')
        keep = root / 'keep.bin'
        keep.write_bytes(b'Separate retained data; no consent means no mutation.\0')

        def snapshot():
            return {path.relative_to(root).as_posix(): None if path.is_dir() else path.read_bytes()
                    for path in root.rglob('*')}

        before = snapshot()
        child_environment = dict(os.environ, LOCALAPPDATA=str(root / 'Unused local data'),
                                 APPDATA=str(root / 'Unused roaming data'))
        cases = (
            ('SetupLocalTranslator.cmd', str(root / 'Uncreated translator') + '\n\n\nNO\n\n',
             'Accept licenses and prepare? Enter YES:'),
            ('StartLocalTranslator.cmd', str(selected) + '\nNO\n\n', 'Start? Enter YES:'),
        )
        for name, answers, prompt in cases:
            code, output = _run_model_decline(cmd, bundle, name, answers, child_environment, root)
            _require(code == 0 and prompt in output,
                     f'{name} did not reach explicit decline: exit={code}; {output[-4000:]}')
            _require(snapshot() == before, 'Declining a translator changed its private test tree.')
            _require(_model_snapshot(bundle, TRANSLATOR_FILES) == sealed and marker.read_bytes() == marker_bytes,
                     'Declining a translator changed the sealed installation.')
            checks.append(name + ': installed interactive decline left all selected files unchanged')
    return checks

RETRIEVAL_FILES = (
    'SetupRetrievalResource.cmd', 'LOCAL_RETRIEVAL_RESOURCE_SETUP_UK_EN.txt',
    *('tools/p8-setup/' + name for name in (
        'packaging/prepare_p8_windows.py', 'packaging/p8-setup/source-lock.json',
        'packaging/wheel-notices/flatbuffers-LICENSE.txt',
        'scripts/prepare_p8_qwen3_scoring_head.py',
        'src/carr_library/__init__.py', 'src/carr_library/installation_lease.py',
        'src/carr_library/offline_policy.py', 'src/carr_library/p8_resource_transform.py',
        'src/carr_library/semantic_p8_registry.py', 'src/carr_library/file_publication.py',
        'src/carr_library/audio/__init__.py', 'src/carr_library/audio/windows_job.py',
        'src/carr_library/audio/cleanup.py', 'src/carr_library/audio/capture_types.py')),
)


def _decline_tree(root):
    """Compare every name and file byte, including files outside the sealed helper."""
    pending, snapshot = [root], {}
    while pending:
        for path in pending.pop().iterdir():
            _require(not path.is_symlink() and not getattr(path.lstat(), 'st_file_attributes', 0) & 0x400,
                     'A decline check encountered a link or reparse point.')
            name = path.relative_to(root).as_posix()
            if path.is_dir():
                snapshot[name] = None
                pending.append(path)
            else:
                _require(path.is_file(), 'A decline check encountered an unexpected file type.')
                with path.open('rb') as stream:
                    snapshot[name] = file_digest(stream, 'sha256').digest()
    return snapshot


def _retrieval_resource_decline(cmd, bundle):
    import carr_library
    environment = (bundle / '.venv').resolve(strict=True)
    _require(Path(sys.prefix).resolve(strict=True) == environment
             and Path(sys.base_prefix).resolve(strict=True) == (bundle / 'runtime').resolve(strict=True)
             and Path(sys.executable).resolve(strict=True) == (environment / 'Scripts/python.exe').resolve(strict=True)
             and Path(carr_library.__file__).resolve(strict=True).is_relative_to(environment / 'Lib/site-packages'),
             'Retrieval decline requires the installed bundled interpreter and wheel.')
    _model_snapshot(bundle, RETRIEVAL_FILES)
    installed = _decline_tree(bundle)
    with TemporaryDirectory(prefix='carr retrieval decline ') as temporary:
        root = Path(temporary).resolve(strict=True)
        _require(not root.is_relative_to(bundle), 'Retrieval selections must be external.')
        resources, evidence = root / 'Ресурси пошуку', root / 'Ліцензії та докази'
        (root / 'keep.bin').write_bytes(b'Unrelated data must remain unchanged.\x00')
        before = _decline_tree(root)
        child_environment = dict(os.environ, LOCALAPPDATA=str(root / 'Unused local data'),
                                 APPDATA=str(root / 'Unused roaming data'))
        answers = f'{resources}\n{evidence}\nNO\n\n'
        code, output = _run_model_decline(cmd, bundle, 'SetupRetrievalResource.cmd',
                                          answers, child_environment, root)
        _require(code == 0, f'Retrieval consent decline failed: exit={code}.')
        _require('"execution_status"' not in output, 'Retrieval setup continued past decline.')
        output = output.replace('\r\n', '\n')
        for prompt in ('New external resource folder;', 'New external evidence and license folder;',
                       f'Resources: {resources}\n', f'Evidence and licenses: {evidence}\n',
                       'Accept Apache-2.0 and prepare? Enter YES:', 'Скасовано / Cancelled.'):
            _, found, output = output.partition(prompt)
            _require(found, 'Retrieval setup did not confirm both folders and cancel in order.')
        _require(_decline_tree(root) == before, 'Retrieval decline changed the external test tree.')
    _require(_decline_tree(bundle) == installed, 'Retrieval decline changed the installation.')
    return ['SetupRetrievalResource.cmd: declined; installation and both external selections unchanged']


CPU_VOICE_FILES = ('SetupCpuVoice.cmd',
    'tools/omnivoice-cpu-setup/setup_omnivoice_cpu.py',
    'tools/omnivoice-cpu-setup/omnivoice-cpu-runtime.json',
    'tools/omnivoice-cpu-setup/README_UK.txt')


def _cpu_voice_decline(cmd, bundle):
    import carr_library
    environment = (bundle / '.venv').resolve(strict=True)
    _require(Path(sys.prefix).resolve(strict=True) == environment
             and Path(sys.base_prefix).resolve(strict=True) == (bundle / 'runtime').resolve(strict=True)
             and Path(sys.executable).resolve(strict=True) == (environment / 'Scripts/python.exe').resolve(strict=True),
             'Use the selected installed Python for the CPU voice CMD decline gate.')
    _require(Path(carr_library.__file__).resolve(strict=True).is_relative_to(environment / 'Lib/site-packages'),
             'The CPU voice CMD gate imported source instead of the installed application.')
    sealed = _model_snapshot(bundle, CPU_VOICE_FILES)
    marker = bundle / '.venv/.installation-complete'
    marker_bytes = marker.read_bytes()
    with TemporaryDirectory(prefix='carr CPU voice decline ') as temporary:
        root = Path(temporary)
        keep = root / 'keep.bin'
        keep.write_bytes(b'Separate retained data; no consent means no mutation.\0')

        def snapshot():
            return {path.relative_to(root).as_posix(): None if path.is_dir() else path.read_bytes()
                    for path in root.rglob('*')}

        before = snapshot()
        child_environment = dict(os.environ, LOCALAPPDATA=str(root / 'Unused local data'),
                                 APPDATA=str(root / 'Unused roaming data'))
        code, output = _run_model_decline(cmd, bundle, 'SetupCpuVoice.cmd', 'NO\n\n',
                                         child_environment, root)
        _require(code == 0 and 'personal noncommercial use [yes/no]:' in output
                 and 'Preparation was cancelled. No runtime was installed.' in output,
                 f'CPU voice setup did not reach explicit decline: exit={code}; {output[-4000:]}')
        _require('Path to the delivered OmniVoice CPU ZIP:' not in output,
                 'CPU voice setup requested an asset before consent.')
        _require(snapshot() == before, 'Declining CPU voice setup changed its private test tree.')
        _require(_model_snapshot(bundle, CPU_VOICE_FILES) == sealed and marker.read_bytes() == marker_bytes,
                 'Declining CPU voice setup changed the sealed installation.')
    return ['SetupCpuVoice.cmd: installed interactive decline left all selected files unchanged']


RESEARCH_MODEL_FILES = (
    'SetupLocalResearchModel.cmd', 'StartLocalResearchModel.cmd',
    'tools/research-model-setup/setup_local_research_model.py',
    'tools/research-model-setup/source-lock.json',
    'tools/research-model-setup/LLAMA_LICENSE.txt',
    'tools/research-model-setup/LLVM_LICENSE.txt',
    'tools/research-model-setup/QWEN3_LICENSE.txt',
    'tools/research-model-setup/QWEN3_MODEL_CARD.md',
    'tools/research-model-setup/QUANT_MODEL_CARD.md',
)


def _research_declines(cmd, bundle):
    import carr_library
    installed = bundle / '.venv'
    _require(Path(sys.prefix).resolve() == installed.resolve()
             and Path(sys.base_prefix).resolve() == (bundle / 'runtime').resolve()
             and Path(sys.executable).resolve() == (installed / 'Scripts' / 'python.exe').resolve()
             and Path(carr_library.__file__).resolve().is_relative_to(
                 (installed / 'Lib' / 'site-packages').resolve()),
             'Research model decline checks require the installed bundled interpreter and wheel.')
    sealed = _model_snapshot(bundle, RESEARCH_MODEL_FILES)
    marker = installed / '.installation-complete'
    marker_bytes = marker.read_bytes()
    checks = []
    with TemporaryDirectory(prefix='carr research model decline ') as temporary:
        root = Path(temporary)
        selected = root / 'Selected research model' / 'research-model-runtime.json'
        selected.parent.mkdir()
        # Decline must not parse, verify or start this deliberately invalid model.
        selected.write_bytes(b'Synthetic decline sentinel, not a model manifest.\n')
        (root / 'keep.bin').write_bytes(b'Unrelated research data must remain unchanged.\x00')

        def snapshot():
            return {path.relative_to(root).as_posix():
                    None if path.is_dir() else path.read_bytes()
                    for path in root.rglob('*')}

        before = snapshot()
        environment = dict(os.environ, LOCALAPPDATA=str(root / 'Unused local data'),
                           APPDATA=str(root / 'Unused roaming data'))
        for name, answers, prompt in (
                ('SetupLocalResearchModel.cmd', str(root / 'Uncreated research model') + '\nNO\n\n',
                 'Accept licenses and download? Enter YES:'),
                ('StartLocalResearchModel.cmd', str(selected) + '\nNO\n\n',
                 'Start? Enter YES:')):
            code, output = _run_model_decline(cmd, bundle, name, answers, environment, temporary)
            _require(code == 0 and prompt in output,
                     f'{name} did not complete its installed consent decline: exit={code}; {output[-4000:]}')
            _require('Verifying files and starting' not in output and '"status": "PREPARED"' not in output,
                     name + ' continued past the declined research-model consent.')
            _require(snapshot() == before, name + ' changed its private decline fixture.')
            _require(_model_snapshot(bundle, RESEARCH_MODEL_FILES) == sealed
                     and marker.read_bytes() == marker_bytes,
                     name + ' changed the sealed installation after decline.')
            checks.append(name + ': installed interactive decline left all selected files unchanged')
    return checks


def exercise(bundle, *, retrieval_resource_helper=False, local_model_helpers=False, local_translator_helpers=False,
             cpu_voice_helper=False, local_research_helpers=False):
    system_root = os.environ.get('SystemRoot')
    _require(system_root, 'Windows did not provide SystemRoot.')
    cmd = Path(system_root) / 'System32' / 'cmd.exe'
    _require(cmd.is_file(), 'The native Windows command interpreter is missing.')
    bundle = bundle.resolve(strict=True)
    marker = bundle / '.venv' / '.installation-complete'
    _require(marker.is_file(), 'The real bundle has no installation completion marker.')
    _require((bundle / '.venv' / 'Scripts' / 'python.exe').is_file(),
             'The installed bundle interpreter is missing.')
    for name in LAUNCHERS:
        _require((bundle / name).is_file(), 'The shipped launcher is missing: ' + name)

    checks = []
    with TemporaryDirectory(prefix='carr launcher smoke ') as temporary:
        root = Path(temporary)
        incomplete = root / 'Program with spaces'
        python = incomplete / '.venv' / 'Scripts' / 'python.exe'
        python.parent.mkdir(parents=True)
        python.write_bytes(b'Synthetic interpreter sentinel; must not be executed.\n')
        data = root / 'Separate research data' / 'keep.bin'
        data.parent.mkdir()
        data.write_bytes(b'Synthetic research data must remain unchanged.\x00')
        sentinels = {python: python.read_bytes(), data: data.read_bytes()}
        for name in LAUNCHERS:
            copied = incomplete / name
            copied.write_bytes((bundle / name).read_bytes())
            sentinels[copied] = copied.read_bytes()
        absent_marker = incomplete / '.venv' / '.installation-complete'
        for name in LAUNCHERS:
            result = _run_launcher(cmd, incomplete, name, timeout=20)
            output = result.stdout + result.stderr
            _require(result.returncode == 1 and INCOMPLETE in output,
                     f'{name} did not reject an incomplete installation: '
                     f'exit={result.returncode}; {output[-4000:]}')
            _require(not absent_marker.exists(), 'A launcher created a completion marker.')
            for path, contents in sentinels.items():
                _require(path.read_bytes() == contents, 'An incomplete-install sentinel changed.')
            checks.append(name + ': incomplete install rejected')

    for name in LAUNCHERS:
        arguments = ('--self-test',) if name == 'ResearchLibrary.cmd' else ()
        result = _run_launcher(cmd, bundle, name, *arguments)
        _require(result.returncode == 0,
                 f'{name} failed on the completed bundle: exit={result.returncode}; '
                 f'{(result.stdout + result.stderr)[-4000:]}')
        reports = _reports(result.stdout)
        _require(any(report.get('status') == 'PASS' and report.get('checks')
                     for report in reports), name + ' did not run the application self-test.')
        if name == 'CheckInstallation.cmd':
            _require(any(report.get('status') == 'PASS'
                         and report.get('windows_execution') == 'PASS' for report in reports),
                     'CheckInstallation.cmd did not complete its native dependency checks.')
        _require(marker.is_file(), 'The real installation completion marker disappeared.')
        checks.append(name + ': completed install passed')
    checks.extend(_command_helps(cmd, bundle))
    if retrieval_resource_helper:
        checks.extend(_retrieval_resource_decline(cmd, bundle))
    if local_model_helpers:
        checks.extend(_model_declines(cmd, bundle))
    if local_translator_helpers:
        checks.extend(_translator_declines(cmd, bundle))
    if cpu_voice_helper:
        checks.extend(_cpu_voice_decline(cmd, bundle))
    if local_research_helpers:
        checks.extend(_research_declines(cmd, bundle))
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--retrieval-resource-helper', action='store_true',
                        help='Decline installed retrieval setup after both folder selections; no download or inference')
    parser.add_argument('--local-model-helpers', action='store_true',
                        help='Also run both installed model CMD consent-decline paths; no downloads or inference')
    parser.add_argument('--local-translator-helpers', action='store_true',
                        help='Also run both installed translator CMD consent-decline paths; no model or network')
    parser.add_argument('--cpu-voice-helper', action='store_true',
                        help='Also run the installed CPU voice CMD consent-decline path; no package or model')
    parser.add_argument('--local-research-helpers', action='store_true',
                        help='Also run both installed research model CMD consent-decline paths; no download or inference')
    arguments = parser.parse_args(argv)
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows is required.',
                          'nvda': 'NOT_RUN'}, separators=(',', ':')), flush=True)
        return 77
    try:
        checks = exercise(arguments.bundle, retrieval_resource_helper=arguments.retrieval_resource_helper,
                          local_model_helpers=arguments.local_model_helpers,
                          local_translator_helpers=arguments.local_translator_helpers,
                          cpu_voice_helper=arguments.cpu_voice_helper,
                          local_research_helpers=arguments.local_research_helpers)
    except Exception as error:
        print(json.dumps({'status': 'FAIL', 'error': str(error), 'nvda': 'NOT_RUN'},
                         separators=(',', ':')), flush=True)
        return 1
    print(json.dumps({'status': 'PASS', 'checks': len(checks), 'cases': checks,
                      'retrieval_resource_helper': 'DECLINE_CHECKED' if arguments.retrieval_resource_helper else 'NOT_RUN',
                      'local_model_helpers': 'DECLINE_CHECKED' if arguments.local_model_helpers else 'NOT_RUN',
                      'local_translator_helpers': 'DECLINE_CHECKED' if arguments.local_translator_helpers else 'NOT_RUN',
                      'cpu_voice_helper': 'DECLINE_CHECKED' if arguments.cpu_voice_helper else 'NOT_RUN',
                      'local_research_helpers': 'DECLINE_CHECKED' if arguments.local_research_helpers else 'NOT_RUN',
                      'model_inference': 'NOT_RUN', 'nvda': 'NOT_RUN'}, separators=(',', ':')), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
