"""Prepare audible gain only on this hosted CI attempt's new virtual endpoint.

No default route or other endpoint/session is changed. The separately owned
driver cleanup removes this endpoint. Non-silent native capture is still an
independent mandatory acceptance result.

Primary ABI: Microsoft endpointvolume.h IAudioEndpointVolume and audiopolicy.h
IAudioSessionManager2 / IAudioSessionControl2 / ISimpleAudioVolume.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys


CHECKOUT = Path(__file__).resolve().parents[1]
INPUTS = ('scripts/prepare_owned_audio_gain.py', 'scripts/windows_wasapi_capture.py',
          'scripts/windows_render_endpoints.py', 'scripts/nvda_render_capture.py',
          'scripts/windows_nvda_reader_smoke.py')


def require(value, message):
    if not value:
        raise RuntimeError(message)


def load(name):
    require(name in ('windows_nvda_reader_smoke', 'windows_wasapi_capture',
                     'windows_render_endpoints', 'nvda_render_capture'),
            'Only exact source audio-admission helpers may be loaded.')
    path = CHECKOUT / 'scripts' / (name + '.py')
    module_name = '_owned_gain_' + name
    spec = importlib.util.spec_from_file_location(module_name, path)
    require(spec is not None and spec.loader is not None, 'Audio admission helper is absent.')
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    require(Path(module.__file__).resolve() == path.resolve(), 'Audio helper origin changed.')
    return module


def admit_source(commit):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
            and os.environ.get('RUNNER_OS') == 'Windows'
            and sys.flags.isolated and sys.dont_write_bytecode,
            'Owned gain preparation requires isolated Python on a disposable hosted Windows runner.')
    require(type(commit) is str and re.fullmatch('[0-9a-f]{40}', commit) is not None
            and commit == os.environ.get('GITHUB_SHA'), 'Use the exact source of this runner attempt.')
    actual = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                    cwd=CHECKOUT, text=True, timeout=10).strip()
    require(actual == commit, 'Audio gain preparation source changed.')
    for args in (['ls-files', '--error-unmatch', '--', *INPUTS],
                 ['diff', '--no-ext-diff', '--exit-code', 'HEAD', '--', *INPUTS]):
        result = subprocess.run(['git', '--no-replace-objects', *args], cwd=CHECKOUT,
                                capture_output=True, timeout=10, check=False)
        require(result.returncode == 0, 'Use only unchanged committed audio admission helpers.')


def admit_owned_endpoint(audio, observation, *, runner_temp, run_id, run_attempt):
    require(type(audio) is dict and audio.get('schema') == 2
            and audio.get('preparation') == 'ordinary_signed_vbcable_pack46_win10_x64'
            and audio.get('status') == 'PASS' and audio.get('initial_state') == 'ABSENT'
            and audio.get('installation_started') is True
            and audio.get('run_id') == run_id and audio.get('run_attempt') == run_attempt,
            'Only this exact attempt\'s newly installed owned virtual adapter may be changed.')
    work = Path(audio['work_directory']).resolve(strict=True)
    require(work.is_dir() and work != runner_temp and work.is_relative_to(runner_temp),
            'The owned audio preparation must be inside RUNNER_TEMP.')
    require(type(observation) is dict and observation.get('status') == 'PASS'
            and observation.get('kind') == 'carr-render-endpoint-inventory'
            and observation.get('actual_native') == 'MMDEVICE_TOPOLOGY_OBSERVED'
            and observation.get('observation_passes') == 2
            and observation.get('requested_form_factor') == 1,
            'A complete exact native Speakers observation is required.')
    runtime = dict(audio_endpoint=audio, run_id=run_id, run_attempt=run_attempt,
                   executable=str(work / 'portable' / 'nvda.exe'),
                   render_capture=dict(schema=1, backend='wasapi-loopback',
                                       endpoint=observation.get('selected_endpoint')))
    load('windows_nvda_reader_smoke').validate_audio_receipt(audio, runtime)
    endpoint = load('nvda_render_capture').receipt_endpoint(runtime)
    require(endpoint in observation.get('endpoints', [])
            and observation.get('requested_adapter_instance_id') == endpoint['adapter_instance_id'],
            'The selected endpoint is outside the original owned observation.')
    return endpoint


def prepare(endpoint, *, endpoints, capture):
    def observe():
        rows = endpoints.observe_endpoints(timeout=10.0)
        selected = endpoints.select_endpoint(rows, endpoint['adapter_instance_id'], form_factor=1)
        matches = [row for row in rows if row['endpoint_id'] == selected]
        require(matches == [endpoint], 'The complete owned endpoint topology changed.')
    observe()
    with capture._NativeWasapi(endpoint['endpoint_id']) as native:
        before = native.render_levels()
        require(before['endpoint_id'] == endpoint['endpoint_id'], 'Native gain read another endpoint.')
        native.prepare_owned_endpoint_gain()
        after = native.render_levels()
        require(after['endpoint_id'] == endpoint['endpoint_id']
                and after['muted'] is False and after['volume'] == 1.0,
                'The owned endpoint did not retain the requested audible gain.')
    observe()
    return dict(schema=1, status='PREPARED', endpoint=endpoint, before=before, after=after,
                changed_scope='NEW_OWNED_VIRTUAL_ENDPOINT_ONLY',
                default_routing_changed=False, session_gain_changed=False,
                non_silent_acceptance='NOT_RUN', cleanup='OWNED_COM_REFERENCES_CLOSED')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio-receipt', type=Path, required=True)
    parser.add_argument('--render-receipt', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args(argv)
    admit_source(args.source_commit)
    require(not args.output.exists(), 'Gain evidence must be a new absent file.')
    for path in (args.audio_receipt, args.render_receipt):
        require(path.is_file() and 0 < path.stat().st_size <= 4 * 1024**2,
                'Owned prerequisite evidence is absent or unbounded.')
    audio = json.loads(args.audio_receipt.read_text(encoding='utf-8-sig'))
    observation = json.loads(args.render_receipt.read_text(encoding='utf-8-sig'))
    run_id, run_attempt = os.environ['GITHUB_RUN_ID'], os.environ['GITHUB_RUN_ATTEMPT']
    endpoint = admit_owned_endpoint(audio, observation,
        runner_temp=Path(os.environ['RUNNER_TEMP']).resolve(strict=True),
        run_id=run_id, run_attempt=run_attempt)
    result = prepare(endpoint, endpoints=load('windows_render_endpoints'),
                     capture=load('windows_wasapi_capture'))
    result.update(source_commit=args.source_commit, run_id=run_id, run_attempt=run_attempt)
    raw = (json.dumps(result, ensure_ascii=True, indent=2) + '\n').encode('ascii')
    require(len(raw) <= 1024 * 1024, 'Gain evidence exceeded its finite allowance.')
    with args.output.open('xb') as stream:
        stream.write(raw)
    print(json.dumps(result), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
